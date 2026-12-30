# -*- coding: utf-8 -*-
"""whmi/2 保真档与原位补丁回写通道（独立模块，避免 weintek_ebpro.py 继续膨胀）。

核心能力：
  1. 保真导入：保留原件 .cmtp 的 gzip 快照与 SHA-256 指纹，标记 mode="whmi/2"；
     （新建自由工程标记为 mode="whmi/3"）。
  2. 修改清单 ops[] 白名单校验：text / label / rect / x / y / w / h / address /
     color / bg_color / font_name / font_size，其中 address 修改过 driver_reg_table.py。
  3. 原位外科手术回写：委派给 weintek_codec/archive_patcher.py，100% 保护原厂未解析字节。
  4. 绑定守恒闸门 (Fail-Closed)：diff_bindings() 拦截未授权将外部 PLC 地址静默降级为 LW/LB。
"""
from __future__ import annotations

from collections import Counter
import gzip
import hashlib
import re
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from .weintek_codec import SYMBOLIC_COMPAT_DRIVERS, symbolic_compat_for_drivers
from .weintek_codec.archive_patcher import PatchValidationError, patch_archive_bytes
from .weintek_codec.archive_reader import read_weintek_archive
from .weintek_codec.driver_reg_table import format_address_str, match_driver_spec

WHMI_MODE_FIDELITY = "whmi/2"
WHMI_MODE_FREE = "whmi/3"


def detect_symbolic_drivers(archive_or_ir: dict[str, Any]) -> list[int]:
    """识别工程中使用的标签型 PLC 驱动 ID（{277, 445, 535, 121, 627}）。"""
    found: set[int] = set()
    scene = archive_or_ir.get("scene") if isinstance(archive_or_ir.get("scene"), dict) else {}
    sub = archive_or_ir.get("subsystems") if isinstance(archive_or_ir.get("subsystems"), dict) else {}
    for dev_list in (
        archive_or_ir.get("devices") or [],
        scene.get("devices") or [],
        sub.get("devices") or [],
    ):
        for d in dev_list:
            if not isinstance(d, dict):
                continue
            did = d.get("driver_id")
            if did is not None and int(did) in SYMBOLIC_COMPAT_DRIVERS:
                found.add(int(did))
    if isinstance(archive_or_ir.get("ports"), list):
        for p in archive_or_ir["ports"]:
            did = p.get("driver_id") if isinstance(p, dict) else getattr(p, "driver_id", None)
            if did is not None and int(did) in SYMBOLIC_COMPAT_DRIVERS:
                found.add(int(did))
    return sorted(found)

ALLOWED_OP_FIELDS = {
    "text",
    "label",
    "x",
    "y",
    "w",
    "h",
    "rect",
    "address",
    "bg_color",
    "color",
    "font_name",
    "font_size",
}

_LOCAL_FAKE_RE = re.compile(r"^(?:LW|LB|PLW|PLB)-?\d+$", re.IGNORECASE)
_EXTERNAL_PLC_RE = re.compile(
    r"^(?:[0134][xX]-?\d+|DB\d+\.DB[XBWD]\d+(?:\.\d+)?|[IQM][BWD]?\d+(?:\.\d+)?|V[BWD]?\d+(?:\.\d+)?|CIO\d+|Application\..+|[XYDMRBWH]\d+)$",
    re.IGNORECASE,
)


@dataclass
class WhmiFidelitySession:
    session_id: str
    mode: str
    source_name: str
    source_sha256: str
    source_bytes_len: int
    gzip_snapshot: bytes
    scene_summary: dict[str, Any]
    created_at: float = field(default_factory=time.time)
    ops: list[dict[str, Any]] = field(default_factory=list)

    def raw_bytes(self) -> bytes:
        return gzip.decompress(self.gzip_snapshot)

    def to_meta(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "mode": self.mode,
            "source_name": self.source_name,
            "source_sha256": self.source_sha256,
            "source_bytes_len": self.source_bytes_len,
            "gzip_bytes_len": len(self.gzip_snapshot),
            "ops_count": len(self.ops),
            "ops": self.ops,
            "scene_summary": self.scene_summary,
        }


_SESSION_STORE: dict[str, WhmiFidelitySession] = {}
_MAX_SESSIONS = 8


def _is_local_addr(addr: str) -> bool:
    return bool(_LOCAL_FAKE_RE.fullmatch(str(addr or "").replace(" ", "")))


def _is_external_addr(addr: str) -> bool:
    s = str(addr or "").replace(" ", "")
    if not s or _is_local_addr(s):
        return False
    return bool(_EXTERNAL_PLC_RE.fullmatch(s))


def extract_binding_map(archive_or_ir: dict[str, Any]) -> dict[str, str]:
    """从 whmi/2 archive 或 Studio IR 中提取 {obj_id: address} 绑定快照。"""
    out: dict[str, str] = {}
    scene = archive_or_ir.get("scene") if isinstance(archive_or_ir.get("scene"), dict) else archive_or_ir
    for win in scene.get("windows") or []:
        wid = win.get("id")
        items = win.get("objects") or win.get("widgets") or []
        for obj in items:
            oid = str(obj.get("id") or "")
            addr = str(obj.get("address") or obj.get("addr") or "").strip()
            if oid and addr:
                out[f"w{wid}:{oid}" if not oid.startswith("w") else oid] = addr
    return out


def _extract_win_key(binding_key: str) -> str:
    s = str(binding_key or "")
    if "_obj" in s:
        return s.split("_obj", 1)[0]
    if ":" in s:
        return s.split(":", 1)[0]
    return s


def _norm_local_cmp(addr: str) -> str:
    s = str(addr or "").strip().upper()
    if s.startswith(("LW-", "LB-", "RW-", "PLW-", "PLB-")):
        return s.replace("-", "", 1)
    return s


def diff_bindings(
    before_map: dict[str, str],
    after_map: dict[str, str],
    *,
    authorized_keys: set[str] | None = None,
    mode: Literal["index", "multiset"] = "index",
    authorized_added: set[tuple[str, str]] | None = None,
) -> dict[str, Any]:
    """绑定守恒闸门（Fail-Closed）：拦截未授权的外部 PLC 地址被替换成 LW/LB 假地址或丢失。

    - ``mode="index"``（默认，保持向后兼容）：按控件 key 逐项精确比对，适合原位不增删控件的 whmi/2 微创修改。
    - ``mode="multiset"``：按 ``(window_key, address)`` 逐窗多重集比对，兼容插入零绑定静态底图导致的控件序号平移，
      同时支持通过 ``authorized_added`` 显式放行授权新增的只读 Local HMI 展示地址（如 ``("w32", "LW500")``）。
    """
    auth = authorized_keys or set()
    changed: list[dict[str, Any]] = []
    illegal_downgrades: list[dict[str, Any]] = []
    missing_external: list[dict[str, Any]] = []

    if mode == "multiset":
        auth_pairs = {(_extract_win_key(wk), _norm_local_cmp(ad)) for wk, ad in (authorized_added or set())}
        c_before: Counter[tuple[str, str]] = Counter()
        c_after: Counter[tuple[str, str]] = Counter()
        for k, ad in before_map.items():
            c_before[(_extract_win_key(k), str(ad).strip())] += 1
        for k, ad in after_map.items():
            c_after[(_extract_win_key(k), str(ad).strip())] += 1

        missing_c = c_before - c_after
        added_c = c_after - c_before

        missing_list: list[dict[str, Any]] = []
        added_list: list[dict[str, Any]] = []
        unauthorized_added: list[dict[str, Any]] = []
        missing_by_win: dict[str, list[str]] = {}

        for (wk, old_addr), cnt in sorted(missing_c.items()):
            rec = {"window": wk, "old": old_addr, "count": cnt}
            missing_list.append(rec)
            if _is_external_addr(old_addr):
                missing_external.append({"key": f"{wk}:{old_addr}", "old": old_addr, "count": cnt, "reason": "EXTERNAL_BINDING_DROPPED"})
                missing_by_win.setdefault(wk, []).append(old_addr)
            changed.append({"key": f"{wk}:{old_addr}", "old": old_addr, "new": None, "authorized": False})

        for (wk, new_addr), cnt in sorted(added_c.items()):
            is_auth = (wk, _norm_local_cmp(new_addr)) in auth_pairs
            rec = {"window": wk, "new": new_addr, "count": cnt, "authorized": is_auth}
            added_list.append(rec)
            if not is_auth:
                unauthorized_added.append(rec)
                if _is_local_addr(new_addr) and missing_by_win.get(wk):
                    illegal_downgrades.append(
                        {
                            "key": f"{wk}:{new_addr}",
                            "old": missing_by_win[wk][0],
                            "new": new_addr,
                            "authorized": False,
                            "reason": "EXTERNAL_DOWNGRADED_TO_LOCAL_FAKE",
                        }
                    )
            changed.append({"key": f"{wk}:{new_addr}", "old": None, "new": new_addr, "authorized": is_auth})

        ok = (
            len(illegal_downgrades) == 0
            and len(missing_external) == 0
            and len(missing_list) == 0
            and len(unauthorized_added) == 0
        )
        return {
            "ok": ok,
            "mode": "multiset",
            "before_count": len(before_map),
            "after_count": len(after_map),
            "changed_count": len(changed),
            "changed": changed,
            "illegal_downgrades": illegal_downgrades,
            "missing_external": missing_external,
            "missing": missing_list,
            "added": added_list,
            "unauthorized_added": unauthorized_added,
        }

    for key, old_addr in before_map.items():
        new_addr = after_map.get(key)
        if new_addr is None:
            if _is_external_addr(old_addr) and key not in auth:
                missing_external.append({"key": key, "old": old_addr, "reason": "EXTERNAL_BINDING_DROPPED"})
            continue
        if old_addr != new_addr:
            entry = {"key": key, "old": old_addr, "new": new_addr, "authorized": key in auth}
            changed.append(entry)
            if _is_external_addr(old_addr) and _is_local_addr(new_addr) and key not in auth:
                illegal_downgrades.append({**entry, "reason": "EXTERNAL_DOWNGRADED_TO_LOCAL_FAKE"})

    ok = (len(illegal_downgrades) == 0) and (len(missing_external) == 0)
    return {
        "ok": ok,
        "before_count": len(before_map),
        "after_count": len(after_map),
        "changed_count": len(changed),
        "changed": changed,
        "illegal_downgrades": illegal_downgrades,
        "missing_external": missing_external,
    }


def validate_fidelity_ops(
    ops: list[dict[str, Any]],
    *,
    driver_key: str = "local_hmi",
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """白名单校验修改清单 ops[]；地址变更优先过 driver_reg_table.py。"""
    valid: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    spec = match_driver_spec(driver_key)

    for op in ops or []:
        if not isinstance(op, dict):
            rejected.append({"op": op, "reason": "INVALID_OP_OBJECT"})
            continue
        field_name = str(op.get("field") or "").strip()
        if field_name not in ALLOWED_OP_FIELDS:
            rejected.append({"op": op, "reason": f"FIELD_NOT_WHITELISTED:{field_name}"})
            continue
        if field_name == "address":
            val = str(op.get("value") if "value" in op else op.get("newVal") or "").strip()
            target_drv = str(op.get("driver") or (spec.key if spec else "local_hmi"))
            _area, _pure, err = format_address_str(target_drv, val, for_write=bool(op.get("for_write", False)))
            if err:
                rejected.append({"op": op, "reason": f"ADDR_GUARD_BLOCKED:{err}"})
                continue
        valid.append(op)
    return valid, rejected


def create_fidelity_session_from_file(src_path: str | Path) -> WhmiFidelitySession:
    """保真导入 .cmtp/.emtp：保留原件 gzip 快照 + SHA-256 指纹，标记 mode='whmi/2'。"""
    src = Path(src_path).resolve()
    raw = src.read_bytes()
    return create_fidelity_session_from_bytes(raw, source_name=src.name)


def _read_archive_from_bytes(raw: bytes) -> dict[str, Any]:
    import tempfile

    with tempfile.NamedTemporaryFile(suffix=".cmtp", delete=False) as tf:
        tf.write(raw)
        tmp_path = Path(tf.name)
    try:
        return read_weintek_archive(tmp_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def create_fidelity_session_from_bytes(raw: bytes, *, source_name: str) -> WhmiFidelitySession:
    sha = hashlib.sha256(raw).hexdigest()
    gz = gzip.compress(raw, compresslevel=6)
    arch = _read_archive_from_bytes(raw)
    scene = arch.get("scene") or {}
    biz_wins = scene.get("windows") or []
    summary = {
        "format": arch.get("format", "whmi/2"),
        "archive_version": (arch.get("native") or {}).get("archive_version"),
        "format2": (arch.get("native") or {}).get("format2"),
        "version_str": (arch.get("native") or {}).get("version_str"),
        "screen_w": scene.get("width"),
        "screen_h": scene.get("height"),
        "business_window_count": len(biz_wins),
        "system_window_count": len(scene.get("system_windows") or []),
        "business_window_ids": [w.get("id") for w in biz_wins],
        "underlay_map": {
            str(w.get("id")): w.get("underlay_slots") or []
            for w in biz_wins
            if w.get("underlay_slots")
        },
        "binding_count": len(extract_binding_map(arch)),
    }
    sid = f"wf_{sha[:12]}_{uuid.uuid4().hex[:6]}"
    sess = WhmiFidelitySession(
        session_id=sid,
        mode=WHMI_MODE_FIDELITY,
        source_name=source_name,
        source_sha256=sha,
        source_bytes_len=len(raw),
        gzip_snapshot=gz,
        scene_summary=summary,
    )
    if len(_SESSION_STORE) >= _MAX_SESSIONS:
        oldest = min(_SESSION_STORE.keys(), key=lambda k: _SESSION_STORE[k].created_at)
        _SESSION_STORE.pop(oldest, None)
    _SESSION_STORE[sid] = sess
    return sess


def get_fidelity_session(session_id: str) -> WhmiFidelitySession | None:
    return _SESSION_STORE.get(session_id)


def _ops_to_patcher_changes(ops: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """将统一 ops[] 转换为 archive_patcher.patch_archive_bytes() 输入契约。"""
    changes: list[dict[str, Any]] = []
    for op in ops:
        field_name = str(op.get("field") or "")
        val = op.get("value") if "value" in op else op.get("newVal")
        wid = op.get("winId", op.get("window_id"))
        oid = op.get("objId", op.get("object_id"))
        if field_name == "rect" and isinstance(val, (list, tuple)) and len(val) == 4:
            for k, v in zip(("x", "y", "w", "h"), val):
                changes.append({"target": "obj", "winId": wid, "objId": oid, "field": k, "newVal": int(v)})
        else:
            changes.append(
                {
                    "target": op.get("target", "obj"),
                    "winId": wid,
                    "objId": oid,
                    "field": "text" if field_name == "label" else field_name,
                    "newVal": val,
                }
            )
    return changes


def export_fidelity_session(
    session: WhmiFidelitySession,
    dst_path: str | Path,
    ops: list[dict[str, Any]] | None = None,
    *,
    driver_key: str = "local_hmi",
    strict_address_guard: bool = True,
) -> dict[str, Any]:
    """执行 whmi/2 原位回写 + Fail-Closed 绑定守恒闸门检查，严禁覆盖原件。"""
    active_ops = ops if ops is not None else session.ops
    valid_ops, rejected_ops = validate_fidelity_ops(active_ops, driver_key=driver_key)
    if rejected_ops and strict_address_guard:
        return {
            "ok": False,
            "mode": WHMI_MODE_FIDELITY,
            "error": "OPS_VALIDATION_FAILED",
            "rejected_ops": rejected_ops,
        }

    src_raw = session.raw_bytes()
    before_arch = _read_archive_from_bytes(src_raw)
    before_map = extract_binding_map(before_arch)

    changes = _ops_to_patcher_changes(valid_ops)
    try:
        res = patch_archive_bytes(src_raw, changes, strict_address_guard=strict_address_guard)
    except PatchValidationError as exc:
        return {
            "ok": False,
            "mode": WHMI_MODE_FIDELITY,
            "error": f"PATCH_VALIDATION_ERROR: {exc}",
        }

    patched_bytes: bytes = res["patched_bytes"]
    after_arch = _read_archive_from_bytes(patched_bytes)
    after_map = extract_binding_map(after_arch)

    authorized = {
        str(op.get("objId") or op.get("object_id") or "")
        for op in valid_ops
        if str(op.get("field") or "") == "address"
    }
    bind_diff = diff_bindings(before_map, after_map, authorized_keys=authorized)
    if not bind_diff["ok"]:
        return {
            "ok": False,
            "mode": WHMI_MODE_FIDELITY,
            "error": "BINDING_CONSERVATION_VIOLATED",
            "diff_bindings": bind_diff,
            "audit": res["audit"],
        }

    dst = Path(dst_path).resolve()
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(patched_bytes)

    return {
        "ok": bool(res["ok"]) and bool(bind_diff["ok"]),
        "mode": WHMI_MODE_FIDELITY,
        "out_path": str(dst),
        "out_bytes": len(patched_bytes),
        "source_sha256": session.source_sha256,
        "audit": res["audit"],
        "diff_bindings": bind_diff,
        "rejected_ops": rejected_ops,
    }


__all__ = [
    "ALLOWED_OP_FIELDS",
    "WHMI_MODE_FIDELITY",
    "WHMI_MODE_FREE",
    "WhmiFidelitySession",
    "create_fidelity_session_from_bytes",
    "create_fidelity_session_from_file",
    "diff_bindings",
    "export_fidelity_session",
    "extract_binding_map",
    "get_fidelity_session",
    "validate_fidelity_ops",
]
