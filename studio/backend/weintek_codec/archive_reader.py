# -*- coding: utf-8 -*-
"""Clean-Room `whmi/2` 保真档案读取器。

组合 container.py + window_slots.py + picture_library.py：
  - 零依赖 superebpro-mcp-main；
  - 输出真实业务窗、系统窗摘要、Section 6/7 原图索引与每页控件几何/文字/GUID:frame 引用；
  - 所有可读字符串严格过滤控制字符与 U+FFFD（替换字符）。
"""
from __future__ import annotations

import hashlib
import struct
from pathlib import Path
from typing import Any

from . import container
from .datalog_codec import parse_datalogs, read_widget_datalog_index
from .ebpro_advanced_codec import (
    extract_index_register_usage,
    parse_global_plc_controls_and_transfers,
    parse_uac_accounts,
)
from .event_log_codec import parse_alarms
from .macro_codec import parse_macros
from .picture_library import PictureLibraryResult, extract_picture_library
from .recipe_codec import parse_recipes
from .symbol_tag_codec import parse_devices_and_tags
from .window_slots import ProjectLayout, WindowSlotInfo, parse_project_layout

# 威纶通 CPartObject part_type -> whmi/2 语义类型映射
PART_TYPE_MAP: dict[int, str] = {
    0x14: "lamp",             # 20: bit lamp
    0x15: "text",             # 21: text / label
    0x16: "picture",          # 22: picture
    0x17: "bitSwitch",        # 23: set bit
    0x18: "wordLamp",         # 24: word lamp
    0x19: "wordSwitch",       # 25: set word
    0x1A: "button",           # 26: toggle / combo
    0x1B: "comboButton",      # 27: combo button
    0x1D: "input",            # 29: numeric input (PART_NUMERIC_INPUT)
    0x1E: "number",           # 30: numeric display (PART_NUMERIC_DISPLAY)
    0x1F: "asciiInput",       # 31: ascii input
    0x20: "asciiDisplay",     # 32: ascii display
    0x21: "functionKey",      # 33: function key / nav
    0x24: "virtualKeypad",    # 36: built-in ASCII/Unicode virtual keypad container
    0x26: "alarmDisplay",     # 38: alarm display
    0x29: "trendDisplay",     # 41: trend display
    0x2B: "nav",              # 43: direct/indirect window
    0x2D: "background",       # 45: window background
    0x2E: "dateTime",         # 46: date/time
    0x30: "alarmBar",         # 48: alarm bar
    0x32: "eventDisplay",     # 50: event display
    0x39: "historyDisplay",   # 57: history data display
    0x40: "optionList",       # 64: option list / user dropdown
    0x43: "recipeView",       # 67: recipe view
    0x45: "operationLogView", # 69: operation log view
    0x68: "jsObject",         # 104: JS object
}

_OBJ_TAG = b"\x01\x80"
_FIRST_DEF = b"\xff\xff\x01\x00\x0b\x00CPartObject"


def _clean_text(s: str) -> str:
    if not s:
        return ""
    out = [ch for ch in s if ch.isprintable() and ch != "\ufffd" and not (0xE000 <= ord(ch) <= 0xF8FF)]
    return "".join(out).strip()


def _extract_rect_near(chunk: bytes, win_w: int, win_h: int, pt: int = 0) -> tuple[int, int, int, int]:
    """在控件对象字节块内精准定位 (x, y, w, h)（EBPro 为 8B 全零前导 + <4i x1,y1,x2,y2）。"""
    max_w = max(win_w, 1920)
    max_h = max(win_h, 1080)
    if pt == 45:
        return 0, 0, win_w, win_h
    if pt == 0x68 and len(chunk) >= 54 and chunk[3:5] in (b"\x03\x00", b"\x04\x00", b"\x05\x00", b"\x06\x00"):
        x1, y1, x2, y2 = struct.unpack_from("<4H", chunk, 46)
        if 0 <= x1 < x2 <= max_w and 0 <= y1 < y2 <= max_h:
            return x1, y1, x2 - x1 + 1, y2 - y1 + 1

    def _valid(off: int) -> tuple[int, int, int, int] | None:
        if off < 0 or off + 16 > len(chunk):
            return None
        x1, y1, x2, y2 = struct.unpack_from("<4i", chunk, off)
        if 0 <= x1 < x2 <= max_w and 0 <= y1 < y2 <= max_h:
            w = x2 - x1 + 1
            h = y2 - y1 + 1
            if 4 <= w <= max_w and 4 <= h <= max_h:
                return x1, y1, w, h
        return None

    # EBPro CPartObject 常见于 <u32..> 零填充后的 <4i x1,y1,x2,y2>；遇到 (0,0,x1,y1) 时优先后移到真实 (x1,y1,x2,y2)
    scan_start = 180
    scan_end = min(len(chunk) - 16, 1024)
    windows = ((440, 560), (260, 380), (scan_start, scan_end)) if pt in (29, 30, 31, 32) else ((260, 380), (440, 560), (scan_start, scan_end))
    # V4.7 实证：高置信度 CRect + COLORREF 签名 (00 R G B 00 00 00 FF) 优先命中真实屏幕坐标
    if pt != 26:
        sig_best: tuple[int, int, int, int] | None = None
        for off in range(scan_start, min(len(chunk) - 24, 760)):
            r = _valid(off)
            if r is None:
                continue
            after = chunk[off + 16 : off + 24]
            if len(after) == 8 and after[0] == 0 and after[4] == 0 and after[7] == 0xFF:
                if r[0] > 0 or r[1] > 0:
                    return r
                if sig_best is None:
                    sig_best = r
        if sig_best is not None:
            return sig_best

    # pt=29/30 数值框：EBPro 常先写模板复制偏移矩形(前导 00000100 00000000)，+20B 后才是真实屏幕 CRect；
    # 因此优先取 [480..560] 内前导全零的合法矩形，若无再回退其他窗口。
    if pt in (29, 30, 31, 32):
        lo_c = max(scan_start, 476)
        hi_c = min(scan_end, 560)
        best: tuple[int, int, int, int] | None = None
        for off in range(lo_c, hi_c):
            r = _valid(off)
            if r is None or r[0] == 0:
                continue
            if off >= 4 and chunk[off - 4 : off] == b"\x00\x00\x00\x00":
                best = r
        if best is not None:
            return best

    # pt=26 (button / 初始值设定) 等触发对象若无 8B 全零前导合法矩形，返回 (0,0,0,0) 避免伪竖条误绘
    if pt == 26:
        for off in range(scan_start, min(scan_end, 520)):
            r = _valid(off)
            if r is not None and off >= 8 and chunk[off - 8 : off] == b"\x00" * 8:
                if not (r[2] <= 12 and r[3] >= 100):
                    return r
        return 0, 0, 0, 0

    for lo, hi in windows:
        lo_c = max(scan_start, lo)
        hi_c = min(scan_end, hi)
        for off in range(lo_c, hi_c):
            r = _valid(off)
            if r is None:
                continue
            # 若为 (0,0,x1,y1) 或 (0,x1,y1,x2) 伪矩形，优先取 +8 / +4 后的真实 CRect
            if r[0] == 0:
                if r[1] == 0:
                    r8 = _valid(off + 8)
                    if r8 is not None and r8[0] > 0:
                        return r8
                    r4 = _valid(off + 4)
                    if r4 is not None and r4[0] == 0 and r4[1] > 0:
                        r8b = _valid(off + 8)
                        if r8b is not None:
                            return r8b
                        return r4
                    if off >= 8 and chunk[off - 8 : off] == b"\x00" * 8:
                        return r
                    continue
                r4 = _valid(off + 4)
                if r4 is not None and r4[0] > 0 and r4[1] > 0:
                    return r4
            if off >= 8 and chunk[off - 8 : off] == b"\x00" * 8:
                return r
    # 次选：宽松扫描，但仍跳过前移的 (0, 0, x1, y1) 伪矩形
    for off in range(16, max(16, scan_end)):
        r = _valid(off)
        if r is not None:
            if r[0] == 0 and r[1] == 0:
                r8 = _valid(off + 8)
                if r8 is not None:
                    return r8
            return r
    # 回退 <4H（严格限制在当前窗口画布内，避免误拾 header 字节如 (256, 512, 513, 513)）
    for off in range(20, min(len(chunk) - 8, 256)):
        x1, y1, x2, y2 = struct.unpack_from("<4H", chunk, off)
        if 0 <= x1 < x2 <= win_w and 0 <= y1 < y2 <= win_h:
            w = x2 - x1 + 1
            h = y2 - y1 + 1
            if 4 <= w <= win_w and 4 <= h <= win_h:
                return x1, y1, w, h
    return 0, 0, 0, 0


_KNOWN_FONT_NAMES = (
    "Microsoft YaHei UI",
    "Microsoft YaHei",
    "微软雅黑",
    "黑体",
    "宋体",
    "仿宋",
    "楷体",
    "SimSun",
    "SimHei",
    "Arial",
    "Arial Bold",
    "Arial Narrow",
    "Droid Sans Fallback",
    "Droid Sans",
    "Droid Sans Bold",
    "Tahoma",
    "Tahoma Bold",
    "Segoe UI",
    "Segoe UI Semibold",
    "Calibri",
    "Calibri Bold",
    "Verdana",
    "MiSans",
    "MiSans Medium",
    "MiSans Regular",
    "Dubai",
    "Dubai Medium",
)
_KNOWN_FONT_SET = frozenset(_KNOWN_FONT_NAMES)


def _extract_readable_label(chunk: bytes) -> str:
    """提取控件块内真实业务可见 CStringW 文本（兼容系统键盘数字键帽与常见字体过滤）。"""
    skip_base = {
        "Local HMI",
        "MainPLC",
        "Layer 1",
        "阶层 1",
        "#.#",
        "##.#",
        "###.#",
        *_KNOWN_FONT_NAMES,
    }
    pos = 0
    limit = min(len(chunk) - 8, 1536)
    dev_names: set[str] = set()
    all_tokens: list[tuple[int, str]] = []
    candidates: list[tuple[int, str]] = []
    while pos < limit:
        idx = chunk.find(b"\xff\xfe\xff", pos, limit)
        if idx < 0:
            break
        tlen = chunk[idx + 3]
        if 1 <= tlen <= 48 and idx + 4 + tlen * 2 <= len(chunk):
            raw = chunk[idx + 4 : idx + 4 + tlen * 2]
            try:
                txt = _clean_text(raw.decode("utf-16-le"))
                if txt:
                    all_tokens.append((idx, txt))
                if idx < 85:
                    # 实证：CPartObject 前部地址槽 (offset < 85) 为 read/write 设备名；pt=33 键帽可从 offset~94 起步
                    if txt and txt not in _KNOWN_FONT_SET and len(txt) > 1:
                        dev_names.add(txt)
                elif idx >= 150 and txt and txt not in skip_base and txt != "0" and len(txt) <= 40:
                    candidates.append((idx, txt))
            except UnicodeDecodeError:
                pass
        pos = idx + 4

    blocked = skip_base | dev_names
    # 优先匹配精确 StateLabel 序列：(可见文字, 紧邻字体名)，允许 '0'..'9' / '+' / '-' / '.' 等键盘键帽
    for k in range(len(all_tokens) - 1):
        off_t, txt = all_tokens[k]
        off_f, fnt = all_tokens[k + 1]
        if fnt in _KNOWN_FONT_SET and off_t >= 70 and 0 < (off_f - off_t) <= 84:
            if txt not in blocked and len(txt) <= 40:
                return txt

    # 回退：返回 offset >= 150 区的非纯数字、非设备名业务标签
    for _, c in candidates:
        if c not in blocked and not c.isdigit():
            return c
    return ""


def _extract_visual_props(chunk: bytes, pt: int, win_w: int, win_h: int) -> dict[str, Any]:
    """V4.7: 提取控件真实视觉属性（字体名、字号、主色/填充色/边框色、对齐）。"""
    props: dict[str, Any] = {}
    limit = min(len(chunk) - 8, 1536)

    # 1. 字体名（从已知字体表精确匹配 CStringW）
    pos = 150
    while pos < limit:
        idx = chunk.find(b"\xff\xfe\xff", pos, limit)
        if idx < 0:
            break
        tlen = chunk[idx + 3]
        if 2 <= tlen <= 32 and idx + 4 + tlen * 2 <= len(chunk):
            try:
                s = _clean_text(chunk[idx + 4 : idx + 4 + tlen * 2].decode("utf-16-le"))
                if s in _KNOWN_FONT_NAMES:
                    props["font_name"] = s
                    break
            except UnicodeDecodeError:
                pass
        pos = idx + 4

    # 2. 基于 CRect + COLORREF 签名定位颜色与字号
    for off in range(180, min(len(chunk) - 40, 760)):
        x1, y1, x2, y2 = struct.unpack_from("<4i", chunk, off)
        if not (0 <= x1 < x2 <= max(win_w, 1920) and 0 <= y1 < y2 <= max(win_h, 1080) and (x2 - x1) >= 4 and (y2 - y1) >= 4):
            continue
        after = chunk[off + 16 : off + 36]
        if len(after) >= 16 and after[0] == 0 and after[4] == 0 and after[7] == 0xFF:
            r1, g1, b1 = after[1], after[2], after[3]
            props["fill_color"] = f"#{r1:02X}{g1:02X}{b1:02X}"
            if len(after) >= 20:
                # 常见 text/fg 颜色槽位
                if after[8] == 0 and after[12] == 0:
                    props["border_color"] = f"#{after[9]:02X}{after[10]:02X}{after[11]:02X}"
            break

    # 3. 合理对齐推断（按钮/功能键/指示灯/地址占位居中，文本左对齐）
    if pt in (20, 23, 24, 25, 26, 27, 29, 30, 33, 43):
        props["align"] = "center"
    else:
        props["align"] = "left"

    return props


def _read_cstr_w_at(chunk: bytes, pos: int) -> tuple[str, int] | None:
    if pos + 4 > len(chunk) or chunk[pos : pos + 3] != b"\xff\xfe\xff":
        return None
    n = chunk[pos + 3]
    cur = pos + 4
    if n == 0xFF:
        if cur + 2 > len(chunk):
            return None
        n = struct.unpack_from("<H", chunk, cur)[0]
        cur += 2
    end = cur + n * 2
    if end > len(chunk):
        return None
    try:
        return chunk[cur:end].decode("utf-16-le"), end
    except UnicodeDecodeError:
        return None


def _extract_device_and_address(chunk: bytes, pt: int) -> tuple[str, str, int | None]:
    """从 CPartObject 头部精确提取 (device_name, address_str, reg_type)。"""
    if pt in (21, 22, 45):
        return "", "", None
    pos = 12
    limit = min(len(chunk) - 6, 180)
    slots: list[tuple[str, int]] = []
    while pos < limit and len(slots) < 3:
        idx = chunk.find(b"\xff\xfe\xff", pos, limit)
        if idx < 0:
            break
        # 跳过头部占位符 (offset < 18 的空 ff fe ff 00)
        if idx < 18 and chunk[idx + 3] == 0:
            pos = idx + 4
            continue
        sp = _read_cstr_w_at(chunk, idx)
        if sp is None:
            pos = idx + 3
            continue
        txt, end = sp
        clean = _clean_text(txt)
        slots.append((clean, end))
        pos = end
    if len(slots) >= 2:
        devs = [d for d, _ in slots if d]
        ext_dev = next((d for d in devs if d.lower() != "local hmi"), "")
        last_end = slots[-1][1]
        # 跳过固定 20B 零填充，读 reg_type + 00 00 + addr CStringW
        rt_off = last_end + 20
        if rt_off + 7 < len(chunk):
            reg_type = int(chunk[rt_off])
            addr_idx = chunk.find(b"\xff\xfe\xff", rt_off + 1, min(len(chunk) - 4, rt_off + 16))
            if addr_idx >= 0:
                asp = _read_cstr_w_at(chunk, addr_idx)
                if asp is not None:
                    raw_addr = _clean_text(asp[0])
                    if ext_dev:
                        return ext_dev, raw_addr, reg_type
                    if raw_addr and raw_addr != "0":
                        if raw_addr.isdigit():
                            is_bit = (reg_type == 1) or (pt in (20, 23, 25, 27))
                            return "Local HMI", (f"LB{raw_addr}" if is_bit else f"LW{raw_addr}"), reg_type
                        return "Local HMI", raw_addr, reg_type
                    return "Local HMI", "", reg_type
        if ext_dev:
            return ext_dev, "", None
    return "", "", None


def _extract_address_hint(chunk: bytes, pt: int) -> str:
    """从控件块提取轻量地址线索（如 LW16 / LW-9222），用于同址高亮与检查器展示。"""
    if pt in (21, 22, 45):
        return ""
    idx = chunk.find(b"\xff\xfe\xff", 96, min(len(chunk) - 8, 180))
    if idx >= 0:
        tlen = chunk[idx + 3]
        if 1 <= tlen <= 24 and idx + 4 + tlen * 2 <= len(chunk):
            try:
                txt = _clean_text(chunk[idx + 4 : idx + 4 + tlen * 2].decode("utf-16-le"))
                if txt and txt != "0":
                    if txt.isdigit():
                        return f"LB{txt}" if pt in (20, 23, 25, 27) else f"LW{txt}"
                    if any(ch.isalpha() for ch in txt) and any(ch.isdigit() for ch in txt):
                        return txt
            except UnicodeDecodeError:
                pass
    return ""


def _find_preview_image_key(chunk: bytes, pic_lib: PictureLibraryResult) -> tuple[str, list[str]]:
    """在控件字节块中匹配 Section 7 图组 GUID（含全部多状态帧）或 Section 6 原始图 GUID。"""
    if not pic_lib.picture_groups and not pic_lib.raw_images:
        return "", []
    scan_bytes = chunk[: min(len(chunk), 4096)]
    for g_guid, grp in pic_lib.picture_groups.items():
        needle = bytes.fromhex(g_guid)
        if needle in scan_bytes:
            frames = [f"{g_guid}:{st.index}" for st in grp.states if f"{g_guid}:{st.index}" in pic_lib.frame_lookup]
            if frames:
                return frames[0], frames
            return g_guid, [g_guid]
    for i_guid in pic_lib.raw_images:
        needle = bytes.fromhex(i_guid)
        if needle in scan_bytes:
            return i_guid, [i_guid]
    return "", []


def _extract_bg_color_from_pt45(raw: bytes, win_w: int = 0, win_h: int = 0) -> tuple[str, bool]:
    """从窗口 pt=45 背景对象提取真实 state_colors[0].bg 背景色（兼容 .cmtp/.emtp 与系统窗，根治荧光蓝偏移）。"""
    pos = raw.find(b"\x2d\xff\xfe\xff", 0, min(len(raw), 512))
    if pos < 0:
        p0 = raw.find(b"\x01\x80\x2d", 0, min(len(raw), 512))
        pos = p0 + 2 if p0 >= 0 else -1
    if pos < 0:
        return "#F8FAFC", False
    sub = raw[pos : min(len(raw), pos + 360)]

    # 1. 优先精确锚定 CBaseObjectData.CRect(0, 0, w-1, h-1) + u8 fill_lock_flags + COLORREF(R,G,B,0)
    if win_w > 0 and win_h > 0:
        rect_sig = struct.pack("<4i", 0, 0, win_w - 1, win_h - 1)
        ri = sub.find(rect_sig, 180, min(len(sub), 300))
        if ri >= 0 and ri + 21 <= len(sub) and sub[ri + 20] == 0:
            r, g, b = sub[ri + 17], sub[ri + 18], sub[ri + 19]
            return f"#{r:02X}{g:02X}{b:02X}", True

    # 2. 次选：以 state_colors[1].bg (#F0F0F0 = f0 f0 f0 00) 反推 -8B 处 state_colors[0].bg
    f0 = sub.find(b"\xf0\xf0\xf0\x00", 210, min(len(sub), 330))
    if f0 >= 12 and sub[f0 - 5] == 0 and sub[f0 - 1] == 0:
        r, g, b = sub[f0 - 8], sub[f0 - 7], sub[f0 - 6]
        return f"#{r:02X}{g:02X}{b:02X}", True

    # 3. 回退：扫描全零 16B CRect (0,0,0,0) + fill_flag + COLORREF（如 W80/W60）
    z16 = sub.find(b"\x00" * 17, 210, min(len(sub), 280))
    if z16 >= 0 and z16 + 21 <= len(sub) and sub[z16 + 20] == 0:
        r, g, b = sub[z16 + 17], sub[z16 + 18], sub[z16 + 19]
        return f"#{r:02X}{g:02X}{b:02X}", True
    return "#F8FAFC", False


def _decrypt_js_envelopes(data: bytes) -> list[str]:
    """Clean-Room 解密 cMT JS Object / JS Action 的 co\\x01\\x00 AES-128-ECB 脚本信封。"""
    if b"co\x01\x00" not in data:
        return []
    try:
        from Crypto.Cipher import AES

        key = container._load_aes_key()
        aes = AES.new(key, AES.MODE_ECB)
    except Exception:  # noqa: BLE001 — 无环境变量密钥时静默降级
        return []

    scripts: list[str] = []
    seen: set[str] = set()
    pos = 0
    n = len(data)
    while True:
        i = data.find(b"co\x01\x00", pos)
        if i < 0 or i + 28 > n:
            break
        pos = i + 4
        klen = struct.unpack_from("<I", data, i + 4)[0]
        if klen != 16:
            continue
        ct_len = struct.unpack_from("<I", data, i + 24)[0]
        if ct_len <= 0 or ct_len > 500_000 or ct_len % 16 != 0 or i + 28 + ct_len > n:
            continue
        pt = aes.decrypt(data[i + 28 : i + 28 + ct_len]).rstrip(b"\x00")
        if pt.endswith(b"T"):
            pt = pt[:-1]
        try:
            code = pt.decode("utf-8").strip()
        except UnicodeDecodeError:
            continue
        if len(code) >= 8 and code not in seen and any(
            kw in code for kw in ("var ", "const ", "let ", "function", "this.", "driver", "Canvas", "console", "=>", "widget", "config")
        ):
            seen.add(code)
            scripts.append(code)
    return scripts


def _parse_label_library(stream: bytes) -> list[dict[str, Any]]:
    """Clean-Room 读取 .cmtp/.emtp 中的 2D 多语言文字库 (CLabelObject)。"""
    tag = b"\xff\xff\x01\x00\x0c\x00CLabelObject"
    first = stream.find(tag)
    if first < 2:
        return []
    count = struct.unpack_from("<H", stream, first - 2)[0]
    if count == 0 or count > 4000:
        return []

    def _read_cs(buf: bytes, p: int) -> tuple[str, int] | None:
        if p + 4 > len(buf) or buf[p : p + 3] != b"\xff\xfe\xff":
            return None
        n = buf[p + 3]
        cur = p + 4
        if n == 0xFF:
            if cur + 2 > len(buf):
                return None
            n = struct.unpack_from("<H", buf, cur)[0]
            cur += 2
        end = cur + n * 2
        if end > len(buf):
            return None
        try:
            return buf[cur:end].decode("utf-16-le"), end
        except UnicodeDecodeError:
            return None

    labels: list[dict[str, Any]] = []
    pos = first + len(tag)
    n_len = len(stream)
    for idx in range(count):
        if idx > 0:
            # 后续 CLabelObject 以 2B MFC 类引用 (0x80xx) 开头
            if pos + 2 > n_len:
                break
            pos += 2
        r_name = _read_cs(stream, pos)
        if r_name is None:
            break
        key, pos = r_name
        if pos + 2 > n_len:
            break
        state_cnt = struct.unpack_from("<H", stream, pos)[0]
        pos += 2
        if not (1 <= state_cnt <= 256):
            break
        r_desc = _read_cs(stream, pos)
        if r_desc is None:
            break
        _, pos = r_desc
        lang_vals: list[str] = []
        # 威纶通文字库固定为 24 语种 x state_cnt（老版可能 8 语种），读取前 state_cnt 个状态的首批字符串
        ok_read = True
        for _ in range(24 * state_cnt):
            rv = _read_cs(stream, pos)
            if rv is None:
                ok_read = False
                break
            txt, pos = rv
            lang_vals.append(_clean_text(txt))
        if not ok_read and len(lang_vals) < 2:
            break
        zh = lang_vals[0] if len(lang_vals) >= 1 else ""
        en = lang_vals[state_cnt] if len(lang_vals) > state_cnt else (lang_vals[1] if len(lang_vals) >= 2 else "")
        if key:
            labels.append({"key": _clean_text(key), "zh_CN": zh, "en_US": en, "state_count": state_cnt})
    return labels


def _parse_window_objects(
    win: WindowSlotInfo,
    pic_lib: PictureLibraryResult,
    warnings: list[str],
    label_map: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    raw = win.raw_bytes
    # 动态识别本工程的 CPartObject MFC 类标签（无 ShapePicture 时为 01 80；含矢量图库时为 0e 80 / 2a 80 / 6a 81 等）
    obj_tag = _OBJ_TAG
    pt45_pos = raw.find(b"\x2d\xff\xfe\xff", 24, min(len(raw), 512))
    if pt45_pos >= 2 and (raw[pt45_pos - 1] & 0x80):
        obj_tag = raw[pt45_pos - 2 : pt45_pos]

    markers: list[tuple[int, int]] = []  # (offset, part_type)

    # 查找 CPartObject 首定义（若在本窗内）
    p_def = raw.find(_FIRST_DEF)
    if p_def >= 0 and p_def + len(_FIRST_DEF) < len(raw):
        pt = raw[p_def + len(_FIRST_DEF)]
        if 0x10 <= pt <= 0x75:
            markers.append((p_def, pt))

    pos = 0
    while pos < len(raw) - 6:
        idx = raw.find(obj_tag, pos)
        if idx < 0:
            break
        pt = raw[idx + 2]
        # 有效对象特征：pt 在已知范围且紧跟 CStringW 魔数 FF FE FF；或 JS Object (0x68) 特征头 03..06 00
        if (0x14 <= pt <= 0x75 and raw[idx + 3 : idx + 6] == b"\xff\xfe\xff") or (
            pt == 0x68 and raw[idx + 3 : idx + 5] in (b"\x03\x00", b"\x04\x00", b"\x05\x00", b"\x06\x00")
        ):
            markers.append((idx, pt))
            pos = idx + 6
        else:
            pos = idx + 2

    # 补充扫描 0x68 JS Object（无 MFC 类引用时前缀固定为 01 80 68）
    if obj_tag != _OBJ_TAG:
        jpos = 0
        while jpos < len(raw) - 6:
            jidx = raw.find(_OBJ_TAG, jpos)
            if jidx < 0:
                break
            if raw[jidx + 2] == 0x68 and raw[jidx + 3 : jidx + 5] in (b"\x03\x00", b"\x04\x00", b"\x05\x00", b"\x06\x00"):
                markers.append((jidx, 0x68))
                jpos = jidx + 6
            else:
                jpos = jidx + 2

    markers.sort(key=lambda x: x[0])
    # 过滤紧邻重复偏移
    dedup: list[tuple[int, int]] = []
    for off, pt in markers:
        if dedup and off - dedup[-1][0] < 16:
            continue
        dedup.append((off, pt))

    objects: list[dict[str, Any]] = []
    for i, (off, pt) in enumerate(dedup):
        end = dedup[i + 1][0] if (i + 1 < len(dedup)) else len(raw)
        chunk = raw[off:end]
        kind = PART_TYPE_MAP.get(pt, "other")
        x, y, w, h = _extract_rect_near(chunk, win.width, win.height, pt=pt)
        if pt == 36 and (w < 40 or h < 40) and win.width >= 120 and win.height >= 80:
            x, y, w, h = 8, 8, win.width - 16, win.height - 16
        text = _extract_readable_label(chunk)
        dev_name, dev_addr, reg_type = _extract_device_and_address(chunk, pt)
        addr_hint = dev_addr or _extract_address_hint(chunk, pt)
        vprops = _extract_visual_props(chunk, pt, win.width, win.height)
        obj_d: dict[str, Any] = {
            "id": f"w{win.index}_obj{i}",
            "part_type": pt,
            "kind": kind,
            "x": x,
            "y": y,
            "w": w,
            "h": h,
            "z_index": i,
            "text": text,
        }
        if dev_name:
            obj_d["device"] = dev_name
        if reg_type is not None and dev_name and dev_name.lower() != "local hmi":
            obj_d["reg_type"] = reg_type
        if vprops.get("font_name"):
            obj_d["font_name"] = vprops["font_name"]
        if vprops.get("fill_color"):
            obj_d["fill_color"] = vprops["fill_color"]
        if vprops.get("border_color"):
            obj_d["border_color"] = vprops["border_color"]
        if vprops.get("align"):
            obj_d["align"] = vprops["align"]
        if addr_hint:
            obj_d["address"] = addr_hint
        if label_map:
            for lk, linfo in label_map.items():
                if lk and lk.encode("utf-16-le") in chunk:
                    obj_d["use_label_lib"] = True
                    obj_d["label_key"] = lk
                    if obj_d.get("address") == lk:
                        obj_d.pop("address", None)
                    if (not obj_d["text"] or obj_d["text"] == lk) and linfo.get("zh_CN"):
                        obj_d["text"] = str(linfo["zh_CN"])
                    break
        if pt != 45 and (w <= 0 or h <= 0 or (w <= 12 and h >= 100)):
            obj_d["hidden"] = True
        if kind in ("picture", "bitSwitch", "wordLamp", "lamp", "wordSwitch", "button", "comboButton", "background"):
            img_key, frames = _find_preview_image_key(chunk, pic_lib)
            if img_key:
                obj_d["preview_image"] = img_key
                if len(frames) > 1:
                    obj_d["preview_images"] = frames
                    obj_d["state_count"] = len(frames)
        if pt == 0x68:
            dec_js = _decrypt_js_envelopes(chunk)
            obj_d["js_code"] = dec_js[0] if dec_js else (text or "// JS Object (0x68)")
        if pt in (41, 57):
            dl_idx = read_widget_datalog_index(chunk, pt)
            if dl_idx is not None:
                obj_d["datalog_index"] = dl_idx
        if kind == "other":
            warnings.append(f"W{win.index} obj[{i}] 未映射 part_type=0x{pt:02X}")
        objects.append(obj_d)
    return objects


def read_weintek_archive(path: str | Path) -> dict[str, Any]:
    """读取 .cmtp/.emtp 文件，输出 Clean-Room `whmi/2` 保真档案字典。"""
    p = Path(path)
    raw = p.read_bytes()
    sha256 = hashlib.sha256(raw).hexdigest()
    cf = container.unpack_bytes(raw)
    warnings: list[str] = []
    layout: ProjectLayout | None = None
    try:
        layout = parse_project_layout(cf.stream, cf.info.archive_version)
    except Exception as exc:  # noqa: BLE001 — 未映射矢量图组(如 class ShapePicture)诚实降级并保留流级解析域
        warnings.append(f"窗口槽结构解析降级: {exc}")

    pic_lib: PictureLibraryResult | None = None
    try:
        pic_lib = extract_picture_library(cf.stream, cf.info.archive_version)
        warnings.extend(pic_lib.warnings)
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"图库提取降级: {exc}")

    datalogs = [dl.to_dict() for dl in parse_datalogs(cf.stream, cf.info.archive_version)]
    alarms = [a.to_dict() for a in parse_alarms(cf.stream, cf.info.archive_version)]
    recipes = [r.to_dict() for r in parse_recipes(cf.stream, cf.info.archive_version)]
    macros = [m.to_dict() for m in parse_macros(cf.stream, cf.info.archive_version)]
    strings = _parse_label_library(cf.stream)
    label_map = {str(s["key"]): s for s in strings if s.get("key")}
    js_scripts = _decrypt_js_envelopes(cf.stream)

    biz_windows: list[dict[str, Any]] = []
    sys_windows: list[dict[str, Any]] = []
    if layout is not None:
        empty_pic = pic_lib or PictureLibraryResult(picture_groups=[], raw_images=[], frame_lookup={}, warnings=[])
        for wid in layout.business_window_ids:
            win = layout.windows[wid]
            bg_hex, fill_en = _extract_bg_color_from_pt45(win.raw_bytes, win.width, win.height)
            objs = _parse_window_objects(win, empty_pic, warnings, label_map=label_map)
            biz_windows.append(
                {
                    "id": win.index,
                    "name": _clean_text(win.title),
                    "width": win.width,
                    "height": win.height,
                    "underlay_slots": list(win.underlay_slots),
                    "bg_color": bg_hex,
                    "fill_enabled": fill_en,
                    "objects": objs,
                }
            )

        sys_windows = []
        for wid in layout.system_window_ids:
            swin = layout.windows[wid]
            s_bg, s_fill = _extract_bg_color_from_pt45(swin.raw_bytes, swin.width, swin.height)
            s_warns: list[str] = []
            try:
                s_objs = _parse_window_objects(swin, empty_pic, s_warns)
            except Exception:  # noqa: BLE001 — 个别老版本系统窗容错降级
                s_objs = []
            sys_windows.append(
                {
                    "id": wid,
                    "name": _clean_text(swin.title),
                    "widget_count": swin.widget_count,
                    "width": swin.width,
                    "height": swin.height,
                    "underlay_slots": list(swin.underlay_slots),
                    "bg_color": s_bg,
                    "fill_enabled": s_fill,
                    "is_system": True,
                    "objects": s_objs,
                }
            )

    total_controls = sum(len(w["objects"]) for w in biz_windows)
    dev_tag_info = parse_devices_and_tags(cf.stream, cf.info.archive_version, control_count=total_controls)
    uac_info = parse_uac_accounts(cf.stream)
    idx_reg_info = extract_index_register_usage(biz_windows, macros)
    w3_off = 0
    if layout is not None:
        w3_slot = layout.windows.get(3) or layout.windows.get(4)
        if w3_slot is not None:
            w3_off = int(w3_slot.start_offset)
    global_ctrl_info = parse_global_plc_controls_and_transfers(
        sys_windows,
        stream=cf.stream,
        archive_version=cf.info.archive_version,
        w3_offset=w3_off,
    )

    return {
        "format": "whmi/2",
        "native": {
            "ext": p.suffix.lower(),
            "bytes": len(raw),
            "sha256": sha256,
            "archive_version": cf.info.archive_version,
            "format": cf.info.format,
            "format2": cf.info.format2,
            "version_str": cf.info.version,
        },
        "scene": {
            "model_id": layout.model_id if layout is not None else 0,
            "width": layout.screen_w if layout is not None else 0,
            "height": layout.screen_h if layout is not None else 0,
            "startup_window_id": layout.startup_win if layout is not None else 0,
            "windows": biz_windows,
            "system_windows": sys_windows,
            "devices": dev_tag_info["devices"],
            "symbolic_tags": dev_tag_info["symbolic_tags"],
            "binding_audit": dev_tag_info["binding_audit"],
            "datalogs": datalogs,
            "alarms": alarms,
            "macros": macros,
            "js_scripts": js_scripts,
            "recipes": recipes,
            "strings": strings,
            "uac_accounts": uac_info,
            "index_registers": idx_reg_info,
            "global_controls": global_ctrl_info,
            "operation_log_enabled": dev_tag_info["operation_log_enabled"],
            "pictures_index": {
                "group_count": len(pic_lib.picture_groups) if pic_lib is not None else 0,
                "image_count": len(pic_lib.raw_images) if pic_lib is not None else 0,
                "frame_key_count": len(pic_lib.frame_lookup) if pic_lib is not None else 0,
                "keys_sample": sorted(pic_lib.frame_lookup.keys())[:12] if pic_lib is not None else [],
                "items": (
                    [
                        {
                            "guid": guid,
                            "width": entry.width,
                            "height": entry.height,
                            "raw_format": entry.raw_format,
                            "sha256": entry.sha256[:16],
                        }
                        for guid, entry in sorted(pic_lib.raw_images.items())
                    ]
                    if pic_lib is not None
                    else []
                ),
            },
            "warnings": warnings,
        },
    }
