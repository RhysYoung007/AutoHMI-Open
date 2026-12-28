# -*- coding: utf-8 -*-
"""P7-E 动态参数化原生样式引擎（严格分工：结构区走 CBaseObjectData，前缀区只做等长替换）。

设计原则：
  1. 只读保护：绝不修改 *.bin 原始母本，全部在内存中派生修改。
  2. 严格分工：
     - 字体（font_name）、字号（font_size）、粗斜体（style_flags，默认强制去斜体 bit 0x2）、
       背景/表头/边框色（state_colors）、字色（state_labels[i].text_color）及坐标平移（rect + label_x/y）
       全部由 superebpro venv 的 emtp_toolkit.objects.CBaseObjectData.read_from/write_to 完成；
     - 前缀区（raw[:base_off]）仅做严格等长替换（4B COLORREF、1B use_label_lib 开关 0x01->0x00、
       定长 7B Caption ASCII），严禁任何不等长替换，断言 len(out) == len(prefix)。
  3. 尾部与 MFC 类表原样保留：pt=38/48 为 1B 尾，pt=57/41 为 13B 尾，trend_display 内部 CTrendLimit 完整保留。
"""
from __future__ import annotations

import struct
from typing import Any

# 已实证的 4 类原生 Profile base_off（= rect_offset - 31）
NATIVE_PROFILE_BASE_OFFSETS: dict[str, int] = {
    "alarm_display": 874,         # pt=38, rect@905, end=1356/1357 (tail 1B)
    "history_data_display": 382,  # pt=57, rect@413, end=15490/15503 (tail 13B)
    "event_display": 341,         # pt=50 (P7-F2 独立真原生归位, 786B, tail 1B)
    "trend_display": 2580,        # pt=41, rect@2611, end=6922/6935 (tail 13B, CTrendLimit)
    "recipe_view": 336,           # pt=67 (P7-F4 真 PART_RECIPE_VIEW, 637B, tail 1B)
    "alarm_bar_pt48": 337,        # pt=48 (P7-F4 正名报警条/滚动栏, 1150B, tail 1B)
    "option_list": 398,           # pt=64 (P7-F2 HmiTest 提取, 5259B, 需 0x8019 重映射)
}

NATIVE_THEME_PRESETS: dict[str, dict[str, Any]] = {
    "weintek_blue": {
        "theme_id": "weintek_blue",
        "label": "威纶通蓝",
        "canvas_bg": "#EEF2F7",
        "topbar_bg": "#0F294A",
        "topbar_fg": "#FFFFFF",
        "card_bg": "#FFFFFF",
        "card_title_bg": "#E2EBF6",
        "card_title_fg": "#0F294A",
        "nav_bg": "#005BAC",
        "nav_fg": "#FFFFFF",
        "header_bg": "#005BAC",
        "header_fg": "#FFFFFF",
        "bg_color": "#FFFFFF",
        "alt_bg_color": "#F8FAFC",
        "text_color": "#0F172A",
        "border_color": "#CBD5E1",
        "grid_color": "#E2E8F0",
        "accent_color": "#0A74DA",
        "axis_color": "#475569",
        "font_name": "微软雅黑",
        "font_name_cmt": "Droid Sans Fallback",
        "font_size": 12,
        "header_font_size": 13,
        "bold": False,
        "italic": False,
        "header_bold": True,
    },
    "dark_industrial": {
        "theme_id": "dark_industrial",
        "label": "深色大屏",
        "canvas_bg": "#0B1220",
        "topbar_bg": "#111C30",
        "topbar_fg": "#F8FAFC",
        "card_bg": "#152238",
        "card_title_bg": "#1E293B",
        "card_title_fg": "#38BDF8",
        "nav_bg": "#0284C7",
        "nav_fg": "#FFFFFF",
        "header_bg": "#1E293B",
        "header_fg": "#F8FAFC",
        "bg_color": "#0F172A",
        "alt_bg_color": "#1E293B",
        "text_color": "#E2E8F0",
        "border_color": "#334155",
        "grid_color": "#334155",
        "accent_color": "#38BDF8",
        "axis_color": "#94A3B8",
        "font_name": "微软雅黑",
        "font_name_cmt": "Droid Sans Fallback",
        "font_size": 12,
        "header_font_size": 13,
        "bold": False,
        "italic": False,
        "header_bold": True,
    },
    "light_minimal": {
        "theme_id": "light_minimal",
        "label": "极简浅灰",
        "canvas_bg": "#F8FAFC",
        "topbar_bg": "#1E293B",
        "topbar_fg": "#FFFFFF",
        "card_bg": "#FFFFFF",
        "card_title_bg": "#F1F5F9",
        "card_title_fg": "#0F172A",
        "nav_bg": "#2563EB",
        "nav_fg": "#FFFFFF",
        "header_bg": "#F1F5F9",
        "header_fg": "#0F172A",
        "bg_color": "#FFFFFF",
        "alt_bg_color": "#F8FAFC",
        "text_color": "#1E293B",
        "border_color": "#CBD5E1",
        "grid_color": "#E2E8F0",
        "accent_color": "#2563EB",
        "axis_color": "#64748B",
        "font_name": "微软雅黑",
        "font_name_cmt": "Droid Sans Fallback",
        "font_size": 12,
        "header_font_size": 13,
        "bold": False,
        "italic": False,
        "header_bold": True,
    },
}

_THEME_ALIASES: dict[str, str] = {
    "weintek_blue": "weintek_blue",
    "weintek_light": "weintek_blue",
    "light": "weintek_blue",
    "blue": "weintek_blue",
    "default": "weintek_blue",
    "dark_industrial": "dark_industrial",
    "industrial_dark": "dark_industrial",
    "dark": "dark_industrial",
    "light_minimal": "light_minimal",
    "minimal": "light_minimal",
    "gray": "light_minimal",
}


def hex_to_colorref(color: str | int) -> int:
    """将 '#RRGGBB' 转为 Windows COLORREF (<I: R | G<<8 | B<<16)。"""
    if isinstance(color, int):
        return int(color) & 0x00FFFFFF
    s = str(color or "").strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6:
        raise ValueError(f"非法颜色值: {color!r}")
    r = int(s[0:2], 16)
    g = int(s[2:4], 16)
    b = int(s[4:6], 16)
    return r | (g << 8) | (b << 16)


def hex_to_colorref_bytes(color: str | int) -> bytes:
    return struct.pack("<I", hex_to_colorref(color))


def resolve_native_style(theme_id: str | None = None, widget_style: dict[str, Any] | None = None) -> dict[str, Any]:
    """合并主题预设与单控件自定义样式覆写，输出归一化样式字典（默认微软雅黑、无斜体）。"""
    raw_tid = str(theme_id or "weintek_blue").strip().lower()
    canonical_tid = _THEME_ALIASES.get(raw_tid, "weintek_blue")
    out = dict(NATIVE_THEME_PRESETS[canonical_tid])
    if widget_style and isinstance(widget_style, dict):
        # 兼容别名键名
        alias_map = {
            "header_bg_color": "header_bg",
            "header_text_color": "header_fg",
            "caption": "caption_text",
        }
        for k, v in widget_style.items():
            if v is None or v == "":
                continue
            target_k = alias_map.get(k, k)
            if target_k in (
                "header_bg", "header_fg", "bg_color", "alt_bg_color",
                "text_color", "border_color", "grid_color", "accent_color", "axis_color",
            ):
                s = str(v).strip()
                if s.startswith("#") and len(s) in (4, 7):
                    out[target_k] = s.upper()
            elif target_k in ("font_name", "caption_text"):
                out[target_k] = str(v)
            elif target_k in ("font_size", "header_font_size"):
                try:
                    out[target_k] = max(8, min(48, int(v)))
                except (TypeError, ValueError):
                    pass
            elif target_k in ("bold", "italic", "header_bold"):
                out[target_k] = bool(v)
    return out


def _replace_aligned_colorref(buf: bytearray, target: bytes, repl: bytes, *, skip_utf16_marker: bool = True) -> int:
    """安全等长替换 4B COLORREF，避开 b'\\xff\\xfe' UTF-16LE 空字符串前缀标记。"""
    count = 0
    pos = 0
    n = len(buf)
    while pos <= n - 4:
        idx = buf.find(target, pos)
        if idx < 0:
            break
        if skip_utf16_marker and idx >= 2 and bytes(buf[idx - 2 : idx]) == b"\xff\xfe":
            pos = idx + 1
            continue
        buf[idx : idx + 4] = repl
        count += 1
        pos = idx + 4
    return count


def patch_prefix_inplace(kind: str, prefix: bytes, style: dict[str, Any]) -> tuple[bytes, dict[str, Any]]:
    """对原生对象前缀区（raw[:base_off]）执行严格等长修补。"""
    buf = bytearray(prefix)
    canon_kind = kind
    colors_replaced = 0
    label_lib_flags_cleared = 0
    caption_patched = False

    if canon_kind == "alarm_display":
        hdr_bg_b = hex_to_colorref_bytes(style["header_bg"])
        # 1) 荧光绿 #00FF00 (含 @347 标题栏底色) -> header_bg
        colors_replaced += _replace_aligned_colorref(buf, b"\x00\xff\x00\x00", hdr_bg_b)
        # 2) 兼容旧亮青 #00AEEF / #00FFFF -> header_bg
        colors_replaced += _replace_aligned_colorref(buf, hex_to_colorref_bytes("#00AEEF"), hdr_bg_b)
        # 3) 定长 7B ASCII Caption 替换（若传入 caption_text）
        cap_raw = style.get("caption_text")
        if cap_raw:
            cap_idx = buf.find(b"\x07\x00Events ")
            if cap_idx >= 0:
                cap_ascii = str(cap_raw).encode("ascii", errors="ignore")[:7].ljust(7, b" ")
                if len(cap_ascii) == 7:
                    buf[cap_idx + 2 : cap_idx + 9] = cap_ascii
                    caption_patched = True
        # 4) 清零所有紧邻 <u16 len><utf8 title>\x09\x00lbl_start 前的 use_label_lib=0x01 标志
        #    实测模式为: \x02\x00\x01 <u16 len> <utf8 bytes> \x09\x00lbl_start
        sig = b"\x09\x00lbl_start"
        pos = 0
        while True:
            idx = buf.find(sig, pos)
            if idx < 0:
                break
            # 从 idx 向前回溯寻找 \x02\x00\x01<u16 len> 且 (pos+5+len == idx)
            for back in range(1, 80):
                st = idx - back
                if st < 5:
                    break
                tlen = struct.unpack_from("<H", buf, st)[0]
                if st + 2 + tlen == idx and buf[st - 3 : st] == b"\x02\x00\x01":
                    buf[st - 1] = 0x00
                    label_lib_flags_cleared += 1
                    break
            pos = idx + len(sig)
    elif canon_kind == "trend_display":
        axis_b = hex_to_colorref_bytes(style["axis_color"])
        # 刺眼红 #FF0000 日期色 (避开 UTF-16LE \xff\xfe\xff\x00 空串标记)
        colors_replaced += _replace_aligned_colorref(buf, b"\xff\x00\x00\x00", axis_b, skip_utf16_marker=True)
        # 默认灰底 #F0F0F0 -> bg_color（如存在）
        colors_replaced += _replace_aligned_colorref(
            buf, b"\xf0\xf0\xf0\x00", hex_to_colorref_bytes(style["bg_color"]), skip_utf16_marker=True
        )
    elif canon_kind in ("history_data_display", "recipe_view"):
        # 仅做安全等长 4B 刺眼色替换（避开 \xff\xfe 字符串头），不改字节长度
        colors_replaced += _replace_aligned_colorref(
            buf, b"\x00\xff\x00\x00", hex_to_colorref_bytes(style["header_bg"]), skip_utf16_marker=True
        )

    out = bytes(buf)
    assert len(out) == len(prefix), f"前缀等长断言失败: {len(out)} != {len(prefix)}"
    return out, {
        "prefix_len": len(out),
        "prefix_len_unchanged": True,
        "prefix_colors_replaced": colors_replaced,
        "label_lib_flags_cleared": label_lib_flags_cleared,
        "caption_patched": caption_patched,
    }


def get_base_offset(kind: str) -> int:
    off = NATIVE_PROFILE_BASE_OFFSETS.get(kind)
    if off is None:
        raise KeyError(f"未知原生控件类型，无 base_off: {kind!r}")
    return int(off)
