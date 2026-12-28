# -*- coding: utf-8 -*-
"""P7B-1：离线原生对象模板修补与直写库（彻底去青色 alarm_display + 真原生 event_display）。

严格只读读取：
  - superebpro-mcp-main/src/superebpro/data/alarm_display_492.bin
  - superebpro-mcp-main/src/superebpro/vendor/pro_full_hmi_learning_20261126/eventdisplay1510.bin
绝不修改上述原文件！
"""
from __future__ import annotations

import hashlib
import struct
from pathlib import Path
from typing import Any

from .paths import ROOT, resolve_superebpro_root

_SUPEREBPRO_ROOT = resolve_superebpro_root()
ALARM_BIN_PATH = _SUPEREBPRO_ROOT / "src" / "superebpro" / "data" / "alarm_display_492.bin"
EVENT_BIN_PATH = (
    _SUPEREBPRO_ROOT
    / "src"
    / "superebpro"
    / "vendor"
    / "pro_full_hmi_learning_20261126"
    / "eventdisplay1510.bin"
)

# 经 P7B-1 实测字节确认的 492 签名（同时兼容 blob_encoders.py 的变体）
CYAN_SIG_V1 = b"\x01\x01\x01\x00\xae\xef\x00\x01\x02\x00"  # alarm_display_492.bin @321 / eventdisplay1510.bin @438
CYAN_SIG_V2 = b"\x01\x01\x02\x00\xae\xef\x00\x01\x02\x00"  # blob_encoders.py tid=50 变体
CAP_SIG = b"\x00\x07\x00Caption\x00\x00\x10\xff\xff\xff\x00\x00\x00\xff\x00\xc0\xd0\xe0\x00"
CAP_SIG_V2 = b"\x00\x07\x00Caption\x00\x00\x10\xff\xff\xff\x00\xff\x00\x00\x00\xc0\xd0\xe0\x00"
HDR_SIG_ARIAL = b"\x05\x00Arial\x0c\xff\x00\x00\x00"
HDR_SIG_YAHEI = b"\xe8\xbd\xaf\xe9\x9b\x85\xe9\xbb\x91\x0d\xff\x00\x00\x00"  # "...软雅黑" + 0d ff 00 00 00


def hex_to_colorref_bytes(hex_color: str) -> bytes:
    h = str(hex_color or "#005BAC").strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return struct.pack("<I", (r) | (g << 8) | (b << 16))


def patch_cyan_caption_inplace(
    buf: bytearray,
    *,
    caption_bg_color: str = "#005BAC",
    caption_text_color: str = "#FFFFFF",
    header_text_color: str = "#0F172A",
    grid_color: str = "#CBD5E1",
    caption_text: str = "Alarms ",
    start: int = 0,
    end: int | None = None,
) -> dict[str, int]:
    """
    外科手术式原地修补亮青色 (#00AEEF) 条、表头亮红字色与 Caption 撞色块。
    严格等长替换，绝不改变字节流长度！
    """
    limit = len(buf) if end is None else min(len(buf), end)
    bg_cr = hex_to_colorref_bytes(caption_bg_color)
    fg_cr = hex_to_colorref_bytes(caption_text_color)
    hdr_cr = hex_to_colorref_bytes(header_text_color)
    grid_cr = hex_to_colorref_bytes(grid_color)
    cap_fixed = str(caption_text or "Alarms ").encode("ascii", errors="ignore")[:7].ljust(7, b" ")

    hits = {"hdr_patched": 0, "cyan_patched": 0, "cap_patched": 0}

    # 1) 修补表头亮红字色
    for sig, color_off in ((HDR_SIG_ARIAL, 8), (HDR_SIG_YAHEI, 10)):
        pos = start
        while True:
            idx = buf.find(sig, pos, limit)
            if idx < 0:
                break
            buf[idx + color_off : idx + color_off + 4] = hdr_cr
            hits["hdr_patched"] += 1
            pos = idx + len(sig)

    # 2) 修补亮青底色 (#00AEEF) -> caption_bg_color
    for sig in (CYAN_SIG_V1, CYAN_SIG_V2):
        pos = start
        while True:
            idx = buf.find(sig, pos, limit)
            if idx < 0:
                break
            buf[idx + 3 : idx + 7] = bg_cr
            hits["cyan_patched"] += 1
            pos = idx + len(sig)

    # 3) 修补 Caption 撞色块与定长 7 字节标题文本
    for sig in (CAP_SIG, CAP_SIG_V2):
        pos = start
        while True:
            idx = buf.find(sig, pos, limit)
            if idx < 0:
                break
            buf[idx + 3 : idx + 10] = cap_fixed
            buf[idx + 13 : idx + 17] = fg_cr
            buf[idx + 17 : idx + 21] = bg_cr
            buf[idx + 21 : idx + 25] = grid_cr
            hits["cap_patched"] += 1
            pos = idx + len(sig)

    return hits


def build_flat_alarm_prefix(
    *,
    caption_bg_color: str = "#005BAC",
    caption_text_color: str = "#FFFFFF",
    header_text_color: str = "#FFFFFF",
    grid_color: str = "#CBD5E1",
    caption_text: str = "Alarms ",
) -> tuple[bytes, dict[str, int]]:
    """基于只读 alarm_display_492.bin[:716] 生成去青色现代扁平前缀字节。"""
    raw = ALARM_BIN_PATH.read_bytes()
    prefix = bytearray(raw[:716])
    hits = patch_cyan_caption_inplace(
        prefix,
        caption_bg_color=caption_bg_color,
        caption_text_color=caption_text_color,
        header_text_color=header_text_color,
        grid_color=grid_color,
        caption_text=caption_text,
    )
    return bytes(prefix), hits


def get_event_display_info() -> dict[str, Any]:
    """核验 eventdisplay1510.bin 只读模板（零嵌套 MFC 类）。"""
    if not EVENT_BIN_PATH.is_file():
        return {"ok": False, "reason": "未找到 eventdisplay1510.bin"}
    raw = EVENT_BIN_PATH.read_bytes()
    return {
        "ok": True,
        "path": str(EVENT_BIN_PATH),
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "nested_mfc_count": raw.count(b"\xff\xff\x01\x00"),
    }


def build_flat_event_display_blob(
    *,
    caption_bg_color: str = "#005BAC",
    caption_text_color: str = "#FFFFFF",
    header_text_color: str = "#FFFFFF",
    grid_color: str = "#CBD5E1",
    caption_text: str = "Events ",
) -> tuple[bytes, dict[str, int]]:
    """生成去青色扁平化 eventdisplay1510.bin（用于离线校验与注入）。"""
    raw = EVENT_BIN_PATH.read_bytes()
    buf = bytearray(raw)
    hits = patch_cyan_caption_inplace(
        buf,
        caption_bg_color=caption_bg_color,
        caption_text_color=caption_text_color,
        header_text_color=header_text_color,
        grid_color=grid_color,
        caption_text=caption_text,
    )
    return bytes(buf), hits


# ---- P7C-2 & P7C-3：基于 flat_native_master.cmtp 标定的扁平无银边/无斜体 Profile 管理 ----
NATIVE_PROFILES_DIR = ROOT / "studio" / "backend" / "data" / "native_profiles"

CALIBRATED_FLAT_OFFSETS: dict[str, Any] = {
    "format": 492,
    "source_master": "experiments/samples/flat_native_master.cmtp",
    "fields": {
        "style": {"mode": "flat_vs_crystal", "default": "flat", "note": "通过去除 #00AEEF 亮青与 3D 银边签名实现扁平风格"},
        "italic": {"default": False, "note": "表头与数据字体默认关闭斜体"},
        "show_caption": {"sig_offset_in_cap": 1, "default": True, "note": "0x01 显示 / 0x00 隐藏标题栏"},
        "caption_text": {"sig_offset_in_cap": 3, "length": 7, "default": "Events "},
        "caption_fg_color": {"sig_offset_in_cap": 13, "encoding": "<I COLORREF"},
        "caption_bg_color": {"sig_offset_in_cap": 17, "encoding": "<I COLORREF"},
        "grid_color": {"sig_offset_in_cap": 21, "encoding": "<I COLORREF"},
        "category_min": {"default": 0, "range": [0, 255]},
        "category_max": {"default": 255, "range": [0, 255]},
        "message_chars": {"body_byte": 1033, "default": 50, "range": [1, 255]},
    },
}


def list_flat_native_profiles() -> list[dict[str, Any]]:
    """列出 studio/backend/data/native_profiles/ 下所有已提取的扁平真原生 Profile。"""
    import json
    if not NATIVE_PROFILES_DIR.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for jp in sorted(NATIVE_PROFILES_DIR.glob("*_flat_492.json")):
        try:
            meta = json.loads(jp.read_text(encoding="utf-8"))
            bp = jp.with_suffix(".bin")
            meta["bin_exists"] = bp.is_file()
            meta["bin_bytes"] = bp.stat().st_size if bp.is_file() else 0
            out.append(meta)
        except Exception:
            continue
    return out


# P7-F4: 真 PART_RECIPE_VIEW (pt=67) 独立归位到 recipe_view_pt67_flat_492.bin；
# 旧 pt=48 诚实正名保留为 alarm_bar_pt48（不删除原 recipe_view_flat_492.bin 母本，保持历史单测兼容）；
# 新增真 JS Object (0x68) 研究/直插档案 js_object_0x68_flat_492.bin。
PROFILE_KIND_FILE_ALIAS: dict[str, str] = {
    "history_data_display": "event_display",
    "event_display": "event_display_pt50",
    "recipe_view": "recipe_view_pt67",
    "alarm_bar_pt48": "recipe_view",
    "js_object": "js_object_0x68",
    "operation_log_view": "operation_log_view",
    "option_list": "option_list",
}


def load_flat_native_profile(kind: str) -> dict[str, Any] | None:
    """加载指定 kind 的扁平真原生 Profile（.bin + .json），支持 P7-E/F2/F4 归位别名。"""
    import json
    file_stem = PROFILE_KIND_FILE_ALIAS.get(kind, kind)
    jp = NATIVE_PROFILES_DIR / f"{file_stem}_flat_492.json"
    bp = NATIVE_PROFILES_DIR / f"{file_stem}_flat_492.bin"
    if not (jp.is_file() and bp.is_file()):
        return None
    meta = json.loads(jp.read_text(encoding="utf-8"))
    if kind == "history_data_display" and file_stem == "event_display":
        meta = dict(meta)
        meta["kind"] = "history_data_display"
        meta["source_profile_alias"] = "event_display_flat_492.bin"
        meta["reclassified_in"] = "P7-E"
    elif kind == "event_display" and file_stem == "event_display_pt50":
        meta = dict(meta)
        meta["kind"] = "event_display"
        meta["source_profile_alias"] = "event_display_pt50_flat_492.bin"
        meta["reclassified_in"] = "P7-F2"
    elif kind == "recipe_view" and file_stem == "recipe_view_pt67":
        meta = dict(meta)
        meta["kind"] = "recipe_view"
        meta["source_profile_alias"] = "recipe_view_pt67_flat_492.bin"
        meta["reclassified_in"] = "P7-F4"
    elif kind == "alarm_bar_pt48" and file_stem == "recipe_view":
        meta = dict(meta)
        meta["kind"] = "alarm_bar_pt48"
        meta["source_profile_alias"] = "recipe_view_flat_492.bin"
        meta["reclassified_in"] = "P7-F4"
    return {"meta": meta, "blob": bp.read_bytes()}


def apply_flat_alarm_style_props(
    blob: bytes,
    *,
    style: str = "flat",
    italic: bool = False,
    show_caption: bool = True,
    caption: str = "Events ",
    bg_color: str = "#FFFFFF",
    header_bg_color: str = "#005BAC",
    text_color: str = "#0F172A",
    grid_color: str = "#CBD5E1",
) -> tuple[bytes, dict[str, Any]]:
    """按 P7C-2 标定规则对 alarm_display / event_display 字节执行扁平化、去斜体、标题与配色修补。"""
    buf = bytearray(blob)
    hits = patch_cyan_caption_inplace(
        buf,
        caption_bg_color=header_bg_color if style == "flat" else "#00AEEF",
        caption_text_color="#FFFFFF" if style == "flat" else "#FFFFFF",
        header_text_color=text_color,
        grid_color=grid_color,
        caption_text=caption if show_caption else "       ",
    )
    # P7D-2: 使用扁平无斜体真原生 Profile 时已天然去除斜体；如实报告实际改动字节数
    changed = sum(1 for a, b in zip(blob, buf) if a != b)
    return bytes(buf), {
        "style": style,
        "italic": bool(italic),
        "italic_mode": "profile_native_non_italic" if not italic else "unchanged",
        "show_caption": bool(show_caption),
        "caption": caption,
        "bg_color": bg_color,
        "header_bg_color": header_bg_color,
        "changed_bytes": changed,
        "hits": hits,
    }
