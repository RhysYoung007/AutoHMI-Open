# -*- coding: utf-8 -*-
"""V4.5 Clean-Room 威纶通细节宝石、乐观锁快照与 runtime.json 生命周期（纯标准库）。"""
from __future__ import annotations

import atexit
import gzip
import json
import os
import re
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# 1. 空闲 LB / LW 防撞自动分配器（避开低地址与系统保留区 9000+）
# ---------------------------------------------------------------------------
_LOCAL_ADDR_RE = re.compile(r"^(?:local\s*hmi\s*:)?\s*(LB|LW|LW_BIT)[ -]?(\d{1,7})$", re.IGNORECASE)
_COMMON_UNIT_RE = re.compile(
    r"^(℃|°C|℉|MPa|kPa|Pa|bar|mbar|m/min|mm/s|m/s|mm|cm|m|rpm|r/min|Hz|kHz|kW|MW|W|mA|A|mV|V|%|kg/h|kg|g|L/min|L|m3/h|s|ms|min|h|pcs|张|米|度|次)$",
    re.IGNORECASE,
)


def _iter_scene_and_ir_addresses(doc: dict[str, Any]) -> list[str]:
    """同时兼容 whmi/2 scene 与 studio.hmi_ir.v1 的地址提取。"""
    addrs: list[str] = []
    for w in doc.get("windows") or []:
        for o in w.get("objects") or w.get("widgets") or []:
            a = str(o.get("address") or "").strip()
            if a:
                addrs.append(a)
            wa = str(o.get("write_address") or "").strip()
            if wa:
                addrs.append(wa)
    for t in doc.get("tags") or []:
        a = str(t.get("address") or "").strip()
        if a:
            addrs.append(a)
    for a_item in (doc.get("subsystems") or {}).get("alarms") or []:
        if isinstance(a_item, dict):
            a = str(a_item.get("address") or "").strip()
            if a:
                addrs.append(a)
    return addrs


def collect_occupied_local_addrs(doc: dict[str, Any]) -> dict[str, set[int]]:
    """扫描工程内已占用的本机 LB/LW 槽位（LW 含保守双字防撞）。"""
    used_lb: set[int] = set()
    used_lw: set[int] = set()
    for raw in _iter_scene_and_ir_addresses(doc):
        m = _LOCAL_ADDR_RE.match(raw)
        if not m:
            continue
        bank = m.group(1).upper()
        offset = int(m.group(2))
        if bank == "LB":
            used_lb.add(offset)
        elif bank == "LW_BIT":
            used_lw.add(offset // 100)
        else:
            used_lw.add(offset)
    return {"LB": used_lb, "LW": used_lw}


def allocate_free_local_addresses(
    doc: dict[str, Any],
    bank: str = "LW",
    count: int = 1,
    *,
    start: int = 1000,
    end: int = 7999,
    words_per_slot: int = 1,
) -> dict[str, Any]:
    """从 LB/LW 用户安全区 [start..end] 分配无冲突槽位。"""
    norm_bank = bank.strip().upper()
    if norm_bank not in ("LB", "LW"):
        raise ValueError(f"仅支持 LB 或 LW 分配，收到: {bank}")
    count = max(1, min(200, int(count)))
    step = 1 if norm_bank == "LB" else max(1, min(4, int(words_per_slot)))
    start = max(0, int(start))
    end = min(12999 if norm_bank == "LB" else 65535, int(end))
    if start >= end:
        raise ValueError("起始地址必须小于结束地址")

    occupied_map = collect_occupied_local_addrs(doc)
    used = occupied_map[norm_bank]

    allocated: list[str] = []
    reserved_now: set[int] = set(used)
    cursor = start
    if step == 2 and cursor % 2 != 0:
        cursor += 1
    while len(allocated) < count and cursor + step - 1 <= end:
        if all((cursor + k) not in reserved_now for k in range(step)):
            allocated.append(f"{norm_bank}{cursor}")
            for k in range(step):
                reserved_now.add(cursor + k)
        cursor += step

    if len(allocated) < count:
        return {
            "ok": False,
            "bank": norm_bank,
            "requested": count,
            "allocated": allocated,
            "occupied_in_range": sum(1 for x in used if start <= x <= end),
            "range": [start, end],
            "disposition": "blocked",
            "detail": f"{norm_bank}{start}..{norm_bank}{end} 可用无冲突槽位不足（需要 {count}，仅找到 {len(allocated)}）。",
        }
    return {
        "ok": True,
        "bank": norm_bank,
        "requested": count,
        "words_per_slot": step,
        "allocated": allocated,
        "occupied_in_range": sum(1 for x in used if start <= x <= end),
        "range": [start, end],
        "disposition": "native",
    }


# ---------------------------------------------------------------------------
# 2. 数值单位自动拆分为独立右对齐原生文字对象
# ---------------------------------------------------------------------------
def split_numeric_unit_object(obj: dict[str, Any], unit: str | None = None) -> dict[str, Any]:
    """将带单位的数值控件拆分为「收缩数值框 + 右侧独立原生文字对象」，防止挤爆。"""
    u = str(unit if unit is not None else obj.get("unit") or "").strip()
    if not u:
        return {"ok": True, "split": False, "disposition": "native", "objects": [dict(obj)], "note": "无单位，保持原对象"}
    if len(u) > 24 or any(c in u for c in "\r\n\x00"):
        return {
            "ok": False,
            "split": False,
            "disposition": "blocked",
            "objects": [dict(obj)],
            "note": "单位字符串包含非法控制字符或超过 24 字符",
        }

    x = int(obj.get("x", 0))
    y = int(obj.get("y", 0))
    w = int(obj.get("w", obj.get("width", 120)))
    h = int(obj.get("h", obj.get("height", 36)))
    font_size = max(8, min(72, int(obj.get("font_size") or 16)))
    unit_font = max(8, int(round(font_size * 0.75)))
    ems = sum(1.0 if ord(ch) > 255 else 0.62 for ch in u)
    unit_w = max(16, int(round(ems * unit_font)) + 8)
    gap = 4

    if w - unit_w - gap < 28:
        return {
            "ok": False,
            "split": False,
            "disposition": "manual",
            "objects": [dict(obj)],
            "note": f"数值框宽度 ({w}px) 过窄，无法安全容纳单位「{u}」({unit_w}px)，请先加宽控件",
        }

    num_w = w - unit_w - gap
    num_obj = dict(obj)
    num_obj["w"] = num_w
    num_obj.pop("unit", None)
    num_obj["align"] = "right"

    unit_obj = {
        "id": f"{obj.get('id', 'num')}_unit",
        "kind": "text",
        "x": x + num_w + gap,
        "y": y,
        "w": unit_w,
        "h": h,
        "text": u,
        "font_size": unit_font,
        "font_name": obj.get("font_name") or obj.get("font_family") or "Microsoft YaHei UI",
        "color": obj.get("unit_color") or obj.get("color") or "#475569",
        "align": "left",
        "generated_from": str(obj.get("id") or ""),
    }
    is_common = bool(_COMMON_UNIT_RE.match(u))
    return {
        "ok": True,
        "split": True,
        "disposition": "converted",
        "common_unit": is_common,
        "objects": [num_obj, unit_obj],
        "note": f"已拆分单位「{u}」为独立原生文字对象（数值框 {w}→{num_w}px，单位框 {unit_w}px）",
    }


# ---------------------------------------------------------------------------
# 3. 本机已安装字体检测（Windows 注册表只读）
# ---------------------------------------------------------------------------
_SAFE_FALLBACK_FONTS = frozenset(
    {
        "microsoft yahei",
        "microsoft yahei ui",
        "simhei",
        "simsun",
        "nsimsun",
        "arial",
        "tahoma",
        "segoe ui",
        "calibri",
        "consolas",
        "cascadia mono",
        "courier new",
        "times new roman",
        "verdana",
        "sans-serif",
        "monospace",
        "system-ui",
    }
)


def list_installed_fonts() -> list[str]:
    """只读枚举本机已安装字体显示名（Windows 注册表，零外部进程）。"""
    names: set[str] = set()
    if os.name == "nt":
        try:
            import winreg

            roots = [
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts"),
                (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts"),
            ]
            for hive, subkey in roots:
                try:
                    with winreg.OpenKey(hive, subkey) as key:
                        idx = 0
                        while True:
                            try:
                                raw_name, _, _ = winreg.EnumValue(key, idx)
                                idx += 1
                            except OSError:
                                break
                            clean = re.sub(r"\s*\([^)]*\)\s*$", "", str(raw_name)).strip()
                            for part in clean.split("&"):
                                p = part.strip()
                                if p:
                                    names.add(p)
                except OSError:
                    continue
        except Exception:
            pass
    if not names:
        names.update({"Microsoft YaHei", "Microsoft YaHei UI", "SimHei", "SimSun", "Arial", "Segoe UI", "Consolas"})
    return sorted(names)


def _normalize_font_name(name: str) -> str:
    return re.sub(r"\s+", " ", str(name or "").strip()).lower()


def audit_font_substitution(doc: dict[str, Any], installed_fonts: list[str] | None = None) -> dict[str, Any]:
    """检查工程引用的字体是否存在于本机，标出 font_substitution_risk。"""
    installed = installed_fonts if installed_fonts is not None else list_installed_fonts()
    installed_norm = {_normalize_font_name(f) for f in installed}
    used: dict[str, int] = {}
    samples: dict[str, dict[str, Any]] = {}

    for w in doc.get("windows") or []:
        for o in w.get("objects") or w.get("widgets") or []:
            fn = str(o.get("font_name") or o.get("font_family") or (o.get("props") or {}).get("font_family") or "").strip()
            if not fn:
                continue
            used[fn] = used.get(fn, 0) + 1
            samples.setdefault(fn, {"winId": int(w.get("id", 0)), "objId": str(o.get("id") or "")})

    missing: list[dict[str, Any]] = []
    for fn, cnt in sorted(used.items()):
        nf = _normalize_font_name(fn)
        if nf in installed_norm or nf in _SAFE_FALLBACK_FONTS:
            continue
        # 宽松匹配前缀（如 "Microsoft YaHei Regular"）
        if any(f.startswith(nf) or nf.startswith(f) for f in installed_norm if len(f) >= 4):
            continue
        sample = samples[fn]
        missing.append(
            {
                "rule": "font_substitution_risk",
                "severity": "warning",
                "disposition": "manual",
                "skip_scope": "widget",
                "font_name": fn,
                "count": cnt,
                "winId": sample["winId"],
                "objId": sample["objId"],
                "suggested_fallback": "Microsoft YaHei UI",
                "message": f"本机未检测到字体「{fn}」（涉及 {cnt} 个控件），打开或导出时可能触发字体替换与文本宽度偏移。",
            }
        )

    return {
        "ok": True,
        "installed_count": len(installed),
        "used_fonts": [{"font_name": k, "count": v} for k, v in sorted(used.items())],
        "missing_count": len(missing),
        "findings": missing,
        "disposition": "manual" if missing else "native",
    }


# ---------------------------------------------------------------------------
# 4. 四级预检处置（native | converted | manual | blocked）+ skipIncompatible
# ---------------------------------------------------------------------------
VALID_DISPOSITIONS = ("native", "converted", "manual", "blocked")


def _infer_disposition(item: dict[str, Any]) -> str:
    explicit = str(item.get("disposition") or "").lower()
    if explicit in VALID_DISPOSITIONS:
        return explicit
    sev = str(item.get("severity") or "").lower()
    rule = str(item.get("rule") or "").upper()
    if sev in ("critical", "error") or "RESERVED_WRITE" in rule or "SAFETY_UNBOUND" in rule:
        return "blocked"
    if sev == "warning" or "FONT" in rule or "CONFLICT" in rule or "OVERFLOW" in rule:
        return "manual"
    if "UNIT" in rule or "CONVERT" in rule:
        return "converted"
    return "native"


def build_four_level_preflight(
    raw_findings: list[dict[str, Any]],
    *,
    skip_incompatible: bool = False,
) -> dict[str, Any]:
    """将任意安全体检/导出诊断统一映射为四级 disposition，并支持 skipIncompatible 容错。"""
    counts = {k: 0 for k in VALID_DISPOSITIONS}
    normalized: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []

    for f in raw_findings:
        disp = _infer_disposition(f)
        scope = str(f.get("skip_scope") or ("window" if f.get("objId") in ("", None) else "widget"))
        rec = dict(f)
        rec["disposition"] = disp
        rec["skip_scope"] = scope
        counts[disp] += 1
        if skip_incompatible and disp == "blocked":
            skipped.append(
                {
                    "id": rec.get("id") or rec.get("rule"),
                    "winId": rec.get("winId"),
                    "objId": rec.get("objId"),
                    "skip_scope": scope,
                    "reason": rec.get("message") or rec.get("rule"),
                }
            )
            rec["skipped"] = True
        else:
            rec["skipped"] = False
        normalized.append(rec)

    remaining_blocked = 0 if skip_incompatible else counts["blocked"]
    return {
        "ok": True,
        "skip_incompatible": bool(skip_incompatible),
        "export_ready": remaining_blocked == 0,
        "counts": counts,
        "remaining_blocked": remaining_blocked,
        "skipped_count": len(skipped),
        "skipped_items": skipped,
        "findings": normalized,
    }


# ---------------------------------------------------------------------------
# 5. 会话 revision 乐观锁 + 最近 20 版轻量 gzip 快照回滚
# ---------------------------------------------------------------------------
class RevisionConflictError(Exception):
    def __init__(self, expected: int, current: int, session_id: str) -> None:
        super().__init__(f"版本冲突（期望 revision={expected}，当前 revision={current}），请先刷新后再提交。")
        self.expected = expected
        self.current = current
        self.session_id = session_id


class SessionRevisionStore:
    """线程安全内存版 revision 乐观锁与最近 20 版 gzip 快照环形缓冲区。"""

    def __init__(self, max_snapshots: int = 20) -> None:
        self._lock = threading.Lock()
        self._max = max(1, int(max_snapshots))
        self._revisions: dict[str, int] = {}
        self._snapshots: dict[str, deque[dict[str, Any]]] = {}

    def get_revision(self, session_id: str) -> int:
        with self._lock:
            return self._revisions.get(session_id, 1)

    def commit(
        self,
        session_id: str,
        payload: dict[str, Any],
        *,
        expected_revision: int | None = None,
        note: str = "",
    ) -> dict[str, Any]:
        with self._lock:
            current = self._revisions.get(session_id, 1)
            if expected_revision is not None and int(expected_revision) != current:
                raise RevisionConflictError(int(expected_revision), current, session_id)
            next_rev = current + 1
            raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            blob = gzip.compress(raw, compresslevel=1)
            ring = self._snapshots.setdefault(session_id, deque(maxlen=self._max))
            ring.append(
                {
                    "revision": next_rev,
                    "ts": round(time.time(), 3),
                    "note": str(note or "")[:120],
                    "bytes_raw": len(raw),
                    "bytes_gz": len(blob),
                    "blob": blob,
                }
            )
            self._revisions[session_id] = next_rev
            return {
                "ok": True,
                "session_id": session_id,
                "revision": next_rev,
                "previous_revision": current,
                "snapshot_count": len(ring),
                "bytes_raw": len(raw),
                "bytes_gz": len(blob),
            }

    def list_snapshots(self, session_id: str) -> dict[str, Any]:
        with self._lock:
            current = self._revisions.get(session_id, 1)
            ring = self._snapshots.get(session_id) or deque()
            items = [
                {
                    "revision": s["revision"],
                    "ts": s["ts"],
                    "note": s["note"],
                    "bytes_raw": s["bytes_raw"],
                    "bytes_gz": s["bytes_gz"],
                }
                for s in reversed(ring)
            ]
            return {"ok": True, "session_id": session_id, "current_revision": current, "snapshots": items}

    def rollback(self, session_id: str, target_revision: int) -> dict[str, Any]:
        with self._lock:
            ring = self._snapshots.get(session_id)
            if not ring:
                raise KeyError(f"会话 {session_id} 暂无可回滚快照")
            hit = next((s for s in ring if s["revision"] == int(target_revision)), None)
            if hit is None:
                raise KeyError(f"未找到 revision={target_revision} 的快照")
            data = json.loads(gzip.decompress(hit["blob"]).decode("utf-8"))
            new_rev = self._revisions.get(session_id, 1) + 1
            self._revisions[session_id] = new_rev
            ring.append(
                {
                    "revision": new_rev,
                    "ts": round(time.time(), 3),
                    "note": f"rollback -> r{target_revision}",
                    "bytes_raw": hit["bytes_raw"],
                    "bytes_gz": hit["bytes_gz"],
                    "blob": hit["blob"],
                }
            )
            return {
                "ok": True,
                "session_id": session_id,
                "rolled_back_to": int(target_revision),
                "revision": new_rev,
                "state": data,
            }


SESSION_STORE = SessionRevisionStore(max_snapshots=20)


# ---------------------------------------------------------------------------
# 6. runtime.json 轻量进程发现文件（启动写，退出自动删）
# ---------------------------------------------------------------------------
_runtime_path_registered: Path | None = None


def resolve_runtime_json_path() -> Path:
    env_dir = os.environ.get("WVS_DATA_DIR", "").strip()
    if env_dir:
        base = Path(env_dir)
    elif os.name == "nt":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "WeinviewStudio" / "data"
    else:
        base = Path.home() / ".local" / "share" / "WeinviewStudio" / "data"
    return base / "runtime.json"


def write_runtime_json(port: int = 18660, version: str = "4.5.0", host: str = "127.0.0.1") -> Path:
    global _runtime_path_registered
    path = resolve_runtime_json_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "product": "WeinviewStudio",
        "version": version,
        "host": host,
        "port": int(port),
        "url": f"http://{host}:{int(port)}",
        "pid": os.getpid(),
        "started_at": round(time.time(), 3),
    }
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
    _runtime_path_registered = path
    return path


def remove_runtime_json(path: Path | None = None) -> None:
    target = path or _runtime_path_registered or resolve_runtime_json_path()
    try:
        if target.is_file():
            # 仅清理自身 PID 写入的 runtime.json，避免误删其他实例
            data = json.loads(target.read_text(encoding="utf-8"))
            if int(data.get("pid", -1)) == os.getpid():
                target.unlink(missing_ok=True)
    except Exception:
        pass


atexit.register(remove_runtime_json)
