# -*- coding: utf-8 -*-
"""driver_id=277 (CODESYS V3 Ethernet) 符号块原字节透传兼容层。

收编自 experiments/out/prod_3169x/codesys_277_compat.py。
实证 reg_type 常量来源：export_probe_cMT3105X.cmtp 与 cmt3169x_25d_twin.cmtp。
"""
from __future__ import annotations

from contextlib import contextmanager
from types import MethodType

from .siemens_535_compat import capture_st_ab_reloc_meta, relocate_st_ab_blob

CODESYS_DRIVER_ID = 277
CODESYS_DEV_NAME = "CODESYS V3 (Ethernet)"

# 已实证的 CODESYS V3 (Ethernet) 符号寄存器类型码
REG_BOOL = 0xC1       # scalar BOOL
REG_BOOL_ARR = 0xD3   # BOOL[...] element
REG_INT = 0xC3        # 16-bit Signed INT
REG_REAL = 0xCA       # 32-bit Float REAL

CODESYS_REG_TYPES: dict[str, int] = {
    "BOOL": REG_BOOL,
    "BOOL[]": REG_BOOL_ARR,
    "INT": REG_INT,
    "REAL": REG_REAL,
}


@contextmanager
def codesys_277_compat():
    """允许 emtp_toolkit 无损加载并原样回写含 CODESYS V3 (Ethernet) 符号块的 .cmtp。"""
    from emtp_toolkit.carchive import CArchiveError
    from emtp_toolkit.subsystems import CPortObject

    orig_read = CPortObject.deserialize_from
    orig_write = CPortObject.serialize_to

    def _read_port(obj, ar):
        try:
            return orig_read(obj, ar)
        except CArchiveError as exc:
            if getattr(obj, "driver_id", None) != CODESYS_DRIVER_ID:
                raise
            # orig_read 在 read_coblist 里已读完 u16(count=0x13) + u16(0) + u16(1)，共 6 字节，回退到符号块起点
            sym_start = ar.pos - 6
            buf = bytes(ar._buf)
            # 在 sym_start 之后查找紧接在 data_blocks=0 (u16=0x0000) 之后的 "(UTC" CString 头
            utc_sig = "(UTC".encode("utf-16le")
            utc_idx = buf.find(utc_sig, sym_start)
            if utc_idx < 0:
                raise RuntimeError("CODESYS 277 符号块后未找到 (UTC 锚点") from exc
            # "(UTC..." 前为 ff fe ff <len> (4B)，再往前 1B 为 s20.b_1864 (0x00)，再往前 2B 为 empty data_blocks count (0x0000)
            sym_end = utc_idx - 7
            blob = bytes(buf[sym_start:sym_end])
            obj._compat_codesys_blob = blob
            obj._compat_codesys_data_blocks_tail = bytes(buf[sym_end : utc_idx - 5])
            obj._compat_codesys_orig_tag, obj._compat_codesys_tag_offsets = capture_st_ab_reloc_meta(ar, blob)
            obj.data_blocks = []
            ar.pos = utc_idx - 5
            obj.serialize_to = MethodType(_write_port, obj)

    def _write_port(obj, ar):
        blob = getattr(obj, "_compat_codesys_blob", None)
        if blob is None:
            return orig_write(obj, ar)
        blocks = obj.data_blocks
        try:
            obj.data_blocks = []
            orig_write(obj, ar)
        finally:
            obj.data_blocks = blocks
        # 去掉 orig_write 写入的空 CObList u16(0)，替换为 PID 安全重定位后的 symbol blob + 原 tail (00 00)
        if bytes(ar._buf[-2:]) != b"\x00\x00":
            raise CArchiveError("Unexpected CODESYS 277 port serializer tail")
        del ar._buf[-2:]
        out_blob = relocate_st_ab_blob(
            ar,
            blob,
            getattr(obj, "_compat_codesys_orig_tag", None),
            getattr(obj, "_compat_codesys_tag_offsets", None),
        )
        ar.write_bytes(out_blob)
        ar.write_bytes(getattr(obj, "_compat_codesys_data_blocks_tail", b"\x00\x00"))

    CPortObject.deserialize_from = _read_port
    try:
        yield
    finally:
        CPortObject.deserialize_from = orig_read


def apply_cjk_zero_warning_fonts(doc, font_name: str = "Droid Sans Fallback") -> dict[str, int]:
    """统一将 Section11、端口、事件日志与全部控件文字字体切换为 CJK 安全字体，清零 EBPro Arial 中文警告。"""
    counts = {"sec11": 0, "ports": 0, "eventlogs": 0, "labels": 0}
    sec11 = getattr(doc, "sec11", None)
    if sec11 is not None and getattr(sec11, "fonts_primary", None):
        n = len(sec11.fonts_primary)
        sec11.fonts_primary = [font_name] * n
        counts["sec11"] = n
    for p in getattr(doc, "ports", None) or []:
        if getattr(p, "font_or_desc_800", "") == "Arial":
            p.font_or_desc_800 = font_name
            counts["ports"] += 1
    for ev in getattr(doc, "eventlogs", None) or []:
        if hasattr(ev, "font_name") and getattr(ev, "font_name", "") != font_name:
            ev.font_name = font_name
            counts["eventlogs"] += 1
    for win in (getattr(doc, "windows", None) or {}).values():
        for obj in getattr(win, "all_objects", None) or []:
            base = getattr(obj, "base", None)
            if base is None:
                continue
            for sl in getattr(base, "state_labels", None) or []:
                if hasattr(sl, "font_name") and getattr(sl, "font_name", "") in ("Arial", ""):
                    sl.font_name = font_name
                    counts["labels"] += 1
    return counts


def build_codesys_277_pro_project(
    out_path: str,
    *,
    seed_path: str | None = None,
    theme_id: str = "weintek_blue",
    timeout_s: int = 120,
) -> dict:
    """调用 SUPEREBPRO_PY 独立子进程构建真实 CODESYS V3 (277) 双页 Pro 工程（含 JS Object 0x68）。"""
    import json
    import subprocess
    from pathlib import Path

    from ..paths import ROOT, resolve_superebpro_python

    sup_py = resolve_superebpro_python()
    if not sup_py.is_file():
        raise FileNotFoundError(f"未找到 SUPEREBPRO_PY: {sup_py}")
    worker = Path(__file__).resolve().parent / "emtp_codesys_pro_worker.py"
    if seed_path is None:
        cand = ROOT / ".cache" / "v3_r1_verify" / "sym_277_codesys_w20_fixed.cmtp"
        seed_path = str(cand)
    payload = {
        "seed_path": str(Path(seed_path).resolve()),
        "out_path": str(Path(out_path).resolve()),
        "theme_id": theme_id,
    }
    proc = subprocess.run(
        [str(sup_py), str(worker), json.dumps(payload, ensure_ascii=False)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_s,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"emtp_codesys_pro_worker 失败 ({proc.returncode}): {proc.stderr or proc.stdout}")
    for line in reversed((proc.stdout or "").splitlines()):
        line = line.strip()
        if line.startswith("{") and line.endswith("}"):
            return json.loads(line)
    return {"ok": True, "out_path": str(out_path), "stdout": proc.stdout[-500:]}


__all__ = [
    "CODESYS_DEV_NAME",
    "CODESYS_DRIVER_ID",
    "CODESYS_REG_TYPES",
    "REG_BOOL",
    "REG_BOOL_ARR",
    "REG_INT",
    "REG_REAL",
    "apply_cjk_zero_warning_fonts",
    "build_codesys_277_pro_project",
    "codesys_277_compat",
]
