# -*- coding: utf-8 -*-
"""V2-Phase3B-Fix 高级子系统从零二进制写入 + 前台检视控件注入 worker（由 SUPEREBPRO_PY 子进程调用）。

写入对象：
  1. 配方数据库 (CEBRecipeContainerS)：多表支持、列定义与初始记录；
  2. 全局操作日志 (Section17.a)：结构化写入 a_enabled、a_u32 (max_records)、可选 a_b1 与控制寄存器 a_addr；
  3. 事件/报警登录 (CEventLog)：位触发 (Bit) 与 6 种字条件/阈值触发 (==/!=/</>/<=/>=)；
  4. 资料取样 (CDataLog + CDataFormat)：支持周期式 (make_periodic) 与触发式 (make_triggered)；
  5. 可选前台检视控件（pt=67 配方检视、pt=50 事件显示、pt=41 趋势图、pt=57 历史数据、pt=69 操作记录检视），
     空白底包直接落在 W10，已有控件的真实 PLC 工程自动新建空槽窗口（如 W22）并加 W10 跳转键。
"""
from __future__ import annotations

import copy
import json
import struct
import sys
import uuid
from contextlib import nullcontext
from pathlib import Path
from types import MethodType
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_RECIPE_DT_MAP = {
    "int16": 5,
    "uint16": 6,
    "int32": 7,
    "uint32": 8,
    "float32": 10,
    "ascii": 11,
    "unicode": 11,
    "string": 11,
}

_ALARM_COND_MAP = {
    "==": 2, "eq": 2,
    "!=": 3, "ne": 3,
    ">": 4, "gt": 4,
    "<": 5, "lt": 5,
    ">=": 6, "ge": 6,
    "<=": 7, "le": 7,
}

_DATALOG_FMT_MAP = {
    "bcd16": 0,
    "bcd32": 1,
    "uint16": 2,
    "uint32": 3,
    "int16": 4,
    "int32": 5,
    "float32": 6,
    "ascii": 7,
}

_OV0_PROFILE_BIN = ROOT / "studio" / "backend" / "data" / "native_profiles" / "operation_log_view_flat_492.bin"
_EV50_PROFILE_BIN = ROOT / "studio" / "backend" / "data" / "native_profiles" / "event_display_pt50_flat_492.bin"
_HD57_PROFILE_BIN = ROOT / "studio" / "backend" / "data" / "native_profiles" / "event_display_flat_492.bin"


def _compat_ctx(driver_id: int | None):
    if driver_id == 535:
        from studio.backend.weintek_codec.siemens_535_compat import siemens_535_compat
        return siemens_535_compat()
    if driver_id == 277:
        from studio.backend.weintek_codec.codesys_277_compat import codesys_277_compat
        return codesys_277_compat()
    if driver_id == 627:
        from studio.backend.weintek_codec.inovance_627_compat import inovance_627_compat
        return inovance_627_compat()
    if driver_id == 445:
        from studio.backend.weintek_codec.omron_445_compat import omron_445_compat
        return omron_445_compat()
    if driver_id == 121:
        from studio.backend.weintek_codec.rockwell_121_compat import rockwell_121_compat
        return rockwell_121_compat()
    return nullcontext()


def _build_ov0_object(rect: tuple[int, int, int, int], CPartObject, *, font_name: str = "Droid Sans Fallback"):
    """基于已标定 546B 无嵌套 MFC 类的 pt=69 母本构造 PID 安全的操作记录检视控件（rect 为 <4H uint16，并替换内置 Arial 消警告）。"""
    if not _OV0_PROFILE_BIN.is_file():
        return None
    raw = bytearray(_OV0_PROFILE_BIN.read_bytes())
    x1, y1, x2, y2 = [int(v) for v in rect]
    struct.pack_into("<4H", raw, 44, x1, y1, x2, y2)
    needle = b"\x05\x00Arial"
    idx_f = bytes(raw).find(needle)
    if idx_f >= 0 and font_name and font_name != "Arial":
        fb = font_name.encode("ascii", errors="ignore") or b"Droid Sans Fallback"
        raw = bytearray(bytes(raw[:idx_f]) + struct.pack("<H", len(fb)) + fb + bytes(raw[idx_f + len(needle):]))
    payload = bytes(raw)
    obj = CPartObject()
    obj.part_type = 69
    obj.is_wtk_object = False
    obj._raw_payload = payload
    obj._raw_nested_cobjects = []
    obj.rect = (x1, y1, x2, y2)
    obj.serialize_to = MethodType(lambda _s, w, b=payload: w.write_bytes(b), obj)
    return obj


def _hex_cr(color: str) -> int:
    s = str(color or "#FFFFFF").strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    return int(s[0:2], 16) | (int(s[2:4], 16) << 8) | (int(s[4:6], 16) << 16)


def _apply_cjk_zero_warning_fonts(doc: Any, ui_font: str) -> None:
    """将全工程默认字体（Section11 全部语种 + Port 描述字体 + 既有 EventLog）统一为 CJK 安全字体，彻底清零 Arial 中文警告。"""
    if hasattr(doc, "sec11") and getattr(doc.sec11, "fonts_primary", None):
        doc.sec11.fonts_primary = [ui_font] * len(doc.sec11.fonts_primary)
    for port in getattr(doc, "ports", None) or []:
        if str(getattr(port, "font_or_desc_800", "") or "").strip().lower() == "arial":
            port.font_or_desc_800 = ui_font
    for ev in getattr(doc, "eventlogs", None) or []:
        ev.font_name = ui_font


def _build_trend_display_cmt(
    rect: tuple[int, int, int, int],
    CPartObject: Any,
    rgb: Any,
    *,
    datalog_index: int = 0,
    channel_count: int = 2,
    channel_ranges: list[tuple[float, float]] | None = None,
    min_val: float = 0.0,
    max_val: float = 100.0,
    time_span_sec: int = 60,
    font_name: str = "Droid Sans Fallback",
    x_axis_font_size: int = 9,
    bg_color: int | None = None,
    grid_color: int | None = None,
    border_color: int | None = None,
    axis_color: int | None = None,
    pen_colors: list[int] | None = None,
) -> Any:
    """构造支持分通道独立 (y_min, y_max) 量程且零 Arial 警告的 pt=41 趋势图控件（经 EBPro 497 0错误0警告实证）。"""
    n_ch = max(1, min(64, int(channel_count)))
    t_obj = CPartObject.make_trend_display(
        rect,
        datalog_index=datalog_index,
        channel_count=n_ch,
        min_val=min_val,
        max_val=max_val,
        time_span_sec=time_span_sec,
        bg_color=bg_color,
        grid_color=grid_color,
        border_color=border_color,
        axis_color=axis_color,
        pen_colors=pen_colors,
    )
    if getattr(t_obj, "slots", None) and len(t_obj.slots) >= 2:
        t_obj.slots[1].device_name = font_name
    if getattr(t_obj, "base", None) is not None:
        for lb in t_obj.base.state_labels:
            lb.font_name = font_name
            if int(getattr(lb, "font_size", 10) or 10) >= 14:
                lb.font_size = int(x_axis_font_size)

    # 构造带每通道独立 (y_min, y_max) 与 CJK 安全 X 轴字体的完整 raw_0x29 块（含末尾双 datalog_index 校验）
    dl_idx = int(datalog_index) & 0xFF
    ranges = list(channel_ranges or [(min_val, max_val)] * n_ch)
    buf = bytearray()
    buf += struct.pack("<ddII", float(min_val), 1.0, 17891338, 5)
    buf.append(64)
    for ci in range(64):
        if ci < n_ch:
            cmin, cmax = ranges[ci] if ci < len(ranges) else (min_val, max_val)
            buf += bytes([2, 0, 0]) + struct.pack("<dddd", float(cmin), float(cmin), 1.0, float(cmax))
        else:
            buf += bytes([1, 0, 0]) + struct.pack("<dddd", 0.0, 0.0, 1.0, 100.0)
    buf += bytes([dl_idx, 1, 1])
    buf += bytes([0]) + b"\xff\xfe\xff\x01" + "0".encode("utf-16-le") + bytes([2, 1]) + struct.pack("<I", 0) + b"\xff\xfe\xff\x00"
    fb = font_name.encode("utf-8")
    buf += struct.pack("<HHH", 11, 128, 1) + struct.pack("<H", len(fb)) + fb + struct.pack("<BIHHHH", int(x_axis_font_size), 0, 0, 0, 16, dl_idx)
    t_obj.type_params["raw_0x29"] = bytes(buf)
    return t_obj


def _build_event_display_cmt(
    rect: tuple[int, int, int, int],
    CPartObject,
    CArchiveReader,
    rgb,
    *,
    font_name: str = "Droid Sans Fallback",
    theme: dict[str, Any] | None = None,
    hide_gear: bool = True,
    msg_col_width: float | None = None,
):
    """基于 P7-F3 真 cMT 492 母本 (event_display_pt50_flat_492.bin) 构造零编译错误、无齿轮遮挡且列宽自适应的 pt=50 事件显示控件。"""
    if not _EV50_PROFILE_BIN.is_file():
        return CPartObject.make_event_display(rect, font_name=font_name, font_size=12)
    raw = _EV50_PROFILE_BIN.read_bytes()
    r = CArchiveReader(raw, archive_version=492)
    r.is_cmt_model = True
    p = CPartObject()
    p.deserialize_from(r)
    old_rc = tuple(p.base.rect)
    dx, dy = int(rect[0]) - int(old_rc[0]), int(rect[1]) - int(old_rc[1])
    p.base.rect = tuple(int(v) for v in rect)
    if hide_gear:
        # 清除 ctrl_flags[0] bit7 (0x80)，隐藏右下角遮挡时间列的浮动设置齿轮按钮
        cf = tuple(p.ctrl_flags)
        p.ctrl_flags = (int(cf[0]) & ~0x80, cf[1], cf[2])
    th = theme or {}
    bg = _hex_cr(th.get("bg_color", "#FFFFFF"))
    alt = _hex_cr(th.get("alt_bg_color", "#F8FAFC"))
    border = _hex_cr(th.get("border_color", "#94A3B8"))
    grid = _hex_cr(th.get("grid_color", "#E2E8F0"))
    fg = _hex_cr(th.get("text_color", "#0F172A"))
    if p.base.state_colors:
        p.base.state_colors = [
            (bg if i in (0, 1) else alt, border if i == 0 else grid)
            for i in range(len(p.base.state_colors))
        ]
    for i, lb in enumerate(p.base.state_labels):
        lb.label_x = int(lb.label_x) + dx
        lb.label_y = int(lb.label_y) + dy
        lb.font_name = font_name
        lb.font_size = 13 if i == 0 else 12
        lb.text_color = bg if i == 1 else (grid if i == 6 else fg)
    raw_al = p.type_params.get("raw_alarm")
    if isinstance(raw_al, (bytes, bytearray)):
        ra = bytearray(raw_al)
        box_w = max(200, int(rect[2]) - int(rect[0]))
        eff_col_w = float(msg_col_width) if msg_col_width is not None else max(240.0, float(box_w - 118))
        if len(ra) >= 8:
            struct.pack_into("<d", ra, 0, eff_col_w)
        needle = b"\x05\x00Arial"
        idx_f = bytes(ra).find(needle)
        if idx_f >= 0:
            fb = font_name.encode("ascii", errors="ignore") or b"Droid Sans Fallback"
            ra = bytearray(bytes(ra[:idx_f]) + struct.pack("<H", len(fb)) + fb + bytes(ra[idx_f + len(needle):]))
        p.type_params["raw_alarm"] = bytes(ra)
    return p


def _build_history_display_cmt(
    rect: tuple[int, int, int, int],
    datalog_index: int,
    CPartObject,
    CArchiveReader,
    PartAddressSlot,
    rgb,
    *,
    font_name: str = "Droid Sans Fallback",
    theme: dict[str, Any] | None = None,
    show_time: bool = True,
    show_date: bool = True,
    time_format_flag: int = 1,
):
    """基于 P7-E4 真 cMT 492 母本 (event_display_flat_492.bin, 含 122B raw_0x39) 构造 PID 安全且适配深/浅皮肤的 pt=57 历史数据显示控件。"""
    if not _HD57_PROFILE_BIN.is_file():
        return None
    raw = _HD57_PROFILE_BIN.read_bytes()
    r = CArchiveReader(raw, archive_version=492)
    r.is_cmt_model = True
    p = CPartObject()
    p.deserialize_from(r)
    p.base.rect = tuple(int(v) for v in rect)
    p.slots[0] = PartAddressSlot(device_name="Local HMI", reg_type=8, address_str="300", data_width=2, addr_aux=1)
    dl_i = int(datalog_index)
    sm = tuple(p.sub_modes)
    p.sub_modes = (dl_i, sm[1] if len(sm) > 1 else 13, sm[2] if len(sm) > 2 else 5)
    p.type_params["datalog_index"] = dl_i
    raw39 = bytearray(p.type_params.get("raw_0x39") or b"")
    if len(raw39) >= 8:
        b4 = bytes([1 if show_time else 0, int(time_format_flag) & 1, 1 if show_date else 0, 1])
        raw39[0:4] = b4
        struct.pack_into("<I", raw39, 4, dl_i)
        p.type_params["b4_39"] = b4
        p.type_params["raw_0x39"] = bytes(raw39)
    th = theme or {}
    # pt=57 原厂表体采用浅色数据行渲染，始终锁定高对比深色正文与蓝灰表头确保 WCAG AAA 可读性
    hdr_bg = rgb(0, 91, 172)
    cell_bg = rgb(255, 255, 255)
    cell_alt = rgb(248, 250, 252)
    border = _hex_cr(th.get("border_color", "#94A3B8"))
    cell_fg = rgb(15, 23, 42)
    if p.base.state_colors:
        p.base.state_colors = [
            (hdr_bg if i == 0 else (cell_bg if i == 1 else cell_alt), border)
            for i in range(len(p.base.state_colors))
        ]
    for idx in (0, 1, 3, 4, 5):
        if idx < len(p.base.state_labels):
            p.base.state_labels[idx].font_name = font_name
            p.base.state_labels[idx].font_size = 12
            p.base.state_labels[idx].text_color = cell_fg if idx in (0, 1) else hdr_bg
    return p


def _find_free_nav_rect(win: Any, win_w: int, win_h: int) -> tuple[int, int, int, int]:
    bw, bh, margin = 196, 44, 16
    candidates = [
        (win_w - bw - margin, win_h - bh - margin, win_w - margin, win_h - margin),
        (win_w - bw - margin, margin, win_w - margin, margin + bh),
        (margin, win_h - bh - margin, margin + bw, win_h - margin),
    ]
    existing = [
        tuple(getattr(o, "rect", (0, 0, 0, 0)))
        for o in win.all_objects
        if getattr(o, "part_type", None) != 45
    ]
    for cand in candidates:
        cx1, cy1, cx2, cy2 = cand
        if cx1 < 0 or cy1 < 0:
            continue
        if not any(
            len(ex) == 4 and not (cx2 < ex[0] or cx1 > ex[2] or cy2 < ex[1] or cy1 > ex[3])
            for ex in existing
        ):
            return cand
    return candidates[0]


def _resolve_recipe_view_col_id(doc: Any, table_index: int = 0) -> str:
    """根据已标定 CEBRecipeContainerS 列 ID 规律计算目标配方表的 pt=67 slots[0] 绑定列号（reg_type=125）。"""
    tables = list(getattr(getattr(doc, "recipes", None), "tables", None) or [])
    if not tables:
        return "4"
    idx = max(0, min(len(tables) - 1, int(table_index)))
    tbl = tables[idx]
    cols = list(getattr(tbl, "columns", None) or [])
    # 优先取该表首个非系统列的真实 col_id（与 配方数据库.emtp / sample_recipe_demo 实证完全一致）
    sys_names = {"Selection", "Count", "Command", "Result"}
    for c in cols:
        cname = str(getattr(c, "name", "") or "")
        cid = getattr(c, "col_id", None)
        if cname not in sys_names and cid is not None:
            return str(int(cid))
    if cols and getattr(cols[0], "col_id", None) is not None:
        return str(int(cols[0].col_id))
    return "4"


def _populate_subsystem_dashboard(
    doc: Any,
    *,
    has_recipes: bool,
    has_alarms: bool,
    datalog_indices: list[int],
    datalog_ch_counts: list[int],
    has_oplog: bool,
    is_cmtp: bool,
    title: str,
    theme: dict[str, Any],
    CPartObject,
    CDrawObject,
    CArchiveReader,
    PartAddressSlot,
    rgb,
    recipe_table_index: int = 0,
) -> dict[str, Any]:
    """在 W10（若空白）或新建空槽窗口（若 W10 已有 PLC 控件）按现代工业美学皮肤布置 4 象限真控件并绑定双语文字库。"""
    src_win = doc.windows.get(10)
    if src_win is None:
        return {"window_id": None, "widgets_added": []}

    bg_proto = next((o for o in src_win.all_objects if getattr(o, "part_type", None) == 45), None)
    if bg_proto is not None and len(getattr(bg_proto, "rect", ())) == 4:
        win_w = int(bg_proto.rect[2]) - int(bg_proto.rect[0]) + 1
        win_h = int(bg_proto.rect[3]) - int(bg_proto.rect[1]) + 1
    else:
        win_w = int(getattr(src_win, "width", 1024) or 1024)
        win_h = int(getattr(src_win, "height", 600) or 600)

    non_bg_on_w10 = [o for o in src_win.all_objects if getattr(o, "part_type", None) != 45]
    if not non_bg_on_w10:
        target_win = src_win
        target_wid = 10
        created_new = False
    else:
        slot_id = 22
        while slot_id in doc.windows:
            slot_id += 1
        new_win = copy.deepcopy(src_win)
        new_win.slot_index = slot_id
        new_win.title = title[:24]
        new_win.width = win_w
        new_win.height = win_h
        for lyr in new_win.layers:
            if hasattr(lyr, "guid"):
                lyr.guid = uuid.uuid4().bytes_le
            if hasattr(lyr, "objects"):
                lyr.objects.clear()
        if not new_win.layers:
            new_win.ensure_layer("Layer 1")
        if bg_proto is not None:
            bg_c = copy.deepcopy(bg_proto)
            bg_c.rect = (0, 0, win_w - 1, win_h - 1)
            if getattr(bg_c, "base", None) is not None:
                bg_c.base.rect = (0, 0, win_w - 1, win_h - 1)
            new_win.layers[0].objects.append(bg_c)
        doc.windows[slot_id] = new_win
        target_win = new_win
        target_wid = slot_id
        created_new = True

    if not target_win.layers:
        target_win.ensure_layer("Layer 1")
    lyr = target_win.layers[0]

    # 现代工业美学底色：同步刷写目标窗 pt=45 画布底色（深色 SCADA #0B1220 / 浅色工业 #EEF2F7 / 极简 #F8FAFC）
    canvas_cr = _hex_cr(theme.get("canvas_bg", "#EEF2F7"))
    border_cr = _hex_cr(theme.get("border_color", "#CBD5E1"))
    topbar_bg_cr = _hex_cr(theme.get("topbar_bg", "#0F294A"))
    topbar_fg_cr = _hex_cr(theme.get("topbar_fg", "#FFFFFF"))
    card_title_bg_cr = _hex_cr(theme.get("card_title_bg", "#E2EBF6"))
    card_title_fg_cr = _hex_cr(theme.get("card_title_fg", "#0F294A"))
    nav_bg_cr = _hex_cr(theme.get("nav_bg", "#005BAC"))
    nav_fg_cr = _hex_cr(theme.get("nav_fg", "#FFFFFF"))
    bg_cr = _hex_cr(theme.get("bg_color", "#FFFFFF"))
    alt_bg_cr = _hex_cr(theme.get("alt_bg_color", "#F8FAFC"))
    grid_cr = _hex_cr(theme.get("grid_color", "#E2E8F0"))
    axis_cr = _hex_cr(theme.get("axis_color", "#475569"))
    fg_cr = _hex_cr(theme.get("text_color", "#0F172A"))
    accent_cr = _hex_cr(theme.get("accent_color", "#0A74DA"))

    target_bg = next((o for o in target_win.all_objects if getattr(o, "part_type", None) == 45), None)
    if target_bg is not None and getattr(target_bg, "base", None) is not None and target_bg.base.state_colors:
        sc = list(target_bg.base.state_colors)
        sc[0] = (canvas_cr, border_cr)
        target_bg.base.state_colors = sc

    # 2x2 零重叠工业四象限布局（自适应 1920x1080 与 1024x600/800x480）
    pad = 24 if win_w >= 1400 else 14
    hdr_h = 64 if win_h >= 720 else 46
    gap = 20 if win_w >= 1400 else 12
    lbl_h = 34 if win_h >= 720 else 24
    col_w = (win_w - pad * 2 - gap) // 2
    row_h = (win_h - hdr_h - pad - gap - pad) // 2
    fs_hdr = 18 if win_h >= 720 else 14
    fs_lbl = 13 if win_h >= 720 else 11
    ui_font = str(theme.get("font_name_cmt") or "Droid Sans Fallback") if is_cmtp else str(theme.get("font_name") or "微软雅黑")
    is_cmt_492 = is_cmtp and int(getattr(doc, "archive_version", 492) or 492) >= 480

    labels_bound: list[str] = []

    def _bind_bilingual(obj: Any, key: str, zh: str, en: str) -> Any:
        try:
            doc.add_label(key, {0: [zh], 1: [en]})
            if hasattr(obj, "bind_label"):
                obj.bind_label(key)
                labels_bound.append(key)
        except Exception:
            pass
        return obj

    added: list[dict[str, Any]] = []

    # 顶部 64px 深色工业指挥栏（真实 CDrawObject 实心底条 + 3px 主题强调线 + 双语文字库绑定）
    hdr_right = (win_w - 180) if created_new else (win_w - 1)
    lyr.objects.append(
        CDrawObject.make_rect(0, 0, win_w - 1, hdr_h - 1, fill_color=topbar_bg_cr, border_color=topbar_bg_cr, filled=True, line_width=0)
    )
    lyr.objects.append(
        CDrawObject.make_rect(0, hdr_h - 3, win_w - 1, hdr_h - 1, fill_color=accent_cr, border_color=accent_cr, filled=True, line_width=0)
    )
    hdr_txt_zh = f"WeinviewStudio · {title} · W{target_wid} [{win_w}x{win_h}]"
    hdr_txt_en = f"WeinviewStudio | Line SCADA W{target_wid}"
    hdr_y1 = 14 if hdr_h >= 56 else 10
    hdr_obj = CPartObject.make_text(
        hdr_txt_zh,
        (pad, hdr_y1, hdr_right - pad, hdr_h - 8),
        font_name=ui_font,
        font_size=fs_hdr,
        text_color=topbar_fg_cr,
        align=0,
        bold=True,
    )
    lyr.objects.append(_bind_bilingual(hdr_obj, f"WVS_HDR_W{target_wid}", hdr_txt_zh, hdr_txt_en))

    if created_new:
        back_btn = CPartObject.make_function_key(
            (win_w - 178, 0, win_w - 1, hdr_h - 1),
            target_window=10,
            label="返回 W10",
            bg_color=nav_bg_cr,
            text_color=nav_fg_cr,
            font_name=ui_font,
            font_size=13,
            bold=True,
        )
        lyr.objects.append(_bind_bilingual(back_btn, f"WVS_BTN_BACK_W{target_wid}", "返回 W10", "Back W10"))
        if src_win.layers:
            nav_rc = _find_free_nav_rect(src_win, win_w, win_h)
            nav_btn = CPartObject.make_function_key(
                nav_rc,
                target_window=target_wid,
                label=f"子系统看板 W{target_wid}",
                bg_color=nav_bg_cr,
                text_color=nav_fg_cr,
                font_name=ui_font,
                font_size=13,
                bold=True,
            )
            src_win.layers[0].objects.append(
                _bind_bilingual(nav_btn, f"WVS_NAV_W{target_wid}", f"子系统看板 W{target_wid}", f"SCADA W{target_wid}")
            )

    def _quad(r: int, c: int) -> tuple[tuple[int, int, int, int], tuple[int, int, int, int]]:
        x1 = pad + c * (col_w + gap)
        y1 = hdr_h + pad // 2 + r * (row_h + gap)
        lbl_rc = (x1, y1, x1 + col_w - 1, y1 + lbl_h - 1)
        body_rc = (x1, y1 + lbl_h + 4, x1 + col_w - 1, y1 + row_h - 1)
        return lbl_rc, body_rc

    def _make_section_hdr(key: str, zh: str, en: str, rc: tuple[int, int, int, int]):
        lyr.objects.append(
            CDrawObject.make_rect(rc[0], rc[1], rc[2], rc[3], fill_color=card_title_bg_cr, border_color=border_cr, filled=True, line_width=1, corner_radius=4)
        )
        lyr.objects.append(
            CDrawObject.make_rect(rc[0], rc[1], rc[0] + 4, rc[3], fill_color=accent_cr, border_color=accent_cr, filled=True, line_width=0)
        )
        o = CPartObject.make_text(
            zh,
            (rc[0] + 12, rc[1] + 4, rc[2] - 8, rc[3] - 2),
            font_name=ui_font,
            font_size=fs_lbl,
            text_color=card_title_fg_cr,
            align=0,
            bold=True,
        )
        return _bind_bilingual(o, key, zh, en)

    def _make_trend_clean(rc: tuple[int, int, int, int], dl_idx: int, ch_cnt: int):
        if is_cmtp:
            return _build_trend_display_cmt(
                rc,
                CPartObject,
                rgb,
                datalog_index=dl_idx,
                channel_count=ch_cnt,
                font_name=ui_font,
                x_axis_font_size=9,
                bg_color=bg_cr,
                grid_color=grid_cr,
                border_color=border_cr,
                axis_color=axis_cr,
                pen_colors=[accent_cr, rgb(34, 197, 94), rgb(245, 158, 11), rgb(239, 68, 68)],
            )
        t_obj = CPartObject.make_trend_display(
            rc,
            datalog_index=dl_idx,
            channel_count=ch_cnt,
            bg_color=bg_cr,
            grid_color=grid_cr,
            border_color=border_cr,
            axis_color=axis_cr,
            pen_colors=[accent_cr, rgb(34, 197, 94), rgb(245, 158, 11), rgb(239, 68, 68)],
        )
        return t_obj

    def _make_recipe_clean(rc: tuple[int, int, int, int], table_idx: int = 0):
        rv = CPartObject.make_recipe_view(rc, selection_address="LW-500", font_name=ui_font, font_size=12)
        col_id_str = _resolve_recipe_view_col_id(doc, table_idx)
        rv.slots[0] = PartAddressSlot(device_name="Local HMI", reg_type=125, address_str=col_id_str, data_width=2, addr_aux=1)
        if getattr(rv, "base", None) is not None:
            rv.base.state_colors = [(bg_cr, border_cr), (alt_bg_cr, accent_cr), (bg_cr, border_cr)]
            for idx, lb in enumerate(rv.base.state_labels):
                lb.font_name = ui_font
                if idx == 0:
                    lb.text_color = fg_cr
                elif idx == 3:
                    lb.text_color = bg_cr
        return rv, col_id_str

    # 象限 (0,0)：配方检视 (pt=67，支持多表 col_id 精确绑定)
    if has_recipes:
        lrc, brc = _quad(0, 0)
        lyr.objects.append(_make_section_hdr(f"WVS_SEC_REC_W{target_wid}", "1. 配方数据库检视 (pt=67)", "1. Recipe View (pt=67)", lrc))
        rv_obj, rv_col_id = _make_recipe_clean(brc, recipe_table_index)
        lyr.objects.append(rv_obj)
        added.append({"kind": "recipe_view", "part_type": 67, "recipe_table_index": int(recipe_table_index), "bound_col_id": rv_col_id, "rect": list(brc)})

    # 象限 (0,1)：报警/事件显示 (pt=50 Event Display)
    if has_alarms:
        lrc, brc = _quad(0, 1)
        lyr.objects.append(_make_section_hdr(f"WVS_SEC_ALM_W{target_wid}", "2. 实时报警与事件显示 (pt=50)", "2. Event Display (pt=50)", lrc))
        if is_cmt_492:
            ev_obj = _build_event_display_cmt(brc, CPartObject, CArchiveReader, rgb, font_name=ui_font, theme=theme)
        else:
            ev_obj = CPartObject.make_event_display(
                brc,
                font_name=ui_font,
                font_size=12,
                bg_color=bg_cr,
                text_color=fg_cr,
                header_bg_color=card_title_bg_cr,
                grid_color=grid_cr,
            )
        lyr.objects.append(ev_obj)
        added.append({"kind": "event_display", "part_type": 50, "rect": list(brc)})

    # 象限 (1,0)：趋势图 (pt=41) + cMT 宽屏左右分栏展示历史数据 (pt=57)
    if datalog_indices:
        dl0 = datalog_indices[0]
        ch0 = max(1, datalog_ch_counts[0] if datalog_ch_counts else 2)
        lrc, brc = _quad(1, 0)
        if is_cmt_492 and col_w >= 600 and _HD57_PROFILE_BIN.is_file():
            half_w = (col_w - 12) // 2
            lrc1 = (lrc[0], lrc[1], lrc[0] + half_w - 1, lrc[3])
            brc1 = (brc[0], brc[1], brc[0] + half_w - 1, brc[3])
            lrc2 = (lrc[0] + half_w + 12, lrc[1], lrc[2], lrc[3])
            brc2 = (brc[0] + half_w + 12, brc[1], brc[2], brc[3])
            lyr.objects.append(_make_section_hdr(f"WVS_SEC_TRD_W{target_wid}", f"3A. 趋势图 (DL#{dl0})", f"3A. Trend (DL#{dl0})", lrc1))
            lyr.objects.append(_make_trend_clean(brc1, dl0, ch0))
            added.append({"kind": "trend_display", "part_type": 41, "datalog_index": dl0, "rect": list(brc1)})
            lyr.objects.append(_make_section_hdr(f"WVS_SEC_HIS_W{target_wid}", f"3B. 历史数据 (DL#{dl0})", f"3B. History (DL#{dl0})", lrc2))
            hd_obj = _build_history_display_cmt(brc2, dl0, CPartObject, CArchiveReader, PartAddressSlot, rgb, font_name=ui_font, theme=theme)
            if hd_obj is not None:
                lyr.objects.append(hd_obj)
                added.append({"kind": "history_data_display", "part_type": 57, "datalog_index": dl0, "rect": list(brc2)})
        else:
            lyr.objects.append(_make_section_hdr(f"WVS_SEC_TRD_W{target_wid}", f"3. 资料取样趋势图 (DL#{dl0})", f"3. Trend (DL#{dl0})", lrc))
            lyr.objects.append(_make_trend_clean(brc, dl0, ch0))
            added.append({"kind": "trend_display", "part_type": 41, "datalog_index": dl0, "rect": list(brc)})

    # 象限 (1,1)：操作记录检视 (pt=69 OV_0)
    if has_oplog:
        lrc, brc = _quad(1, 1)
        if is_cmt_492:
            ov0 = _build_ov0_object(brc, CPartObject, font_name=ui_font)
            if ov0 is not None:
                lyr.objects.append(_make_section_hdr(f"WVS_SEC_OPL_W{target_wid}", "4. 全局操作记录检视 (pt=69)", "4. Operation Log (pt=69)", lrc))
                lyr.objects.append(ov0)
                added.append({"kind": "operation_log_view", "part_type": 69, "rect": list(brc)})

    return {
        "window_id": target_wid,
        "created_new_window": created_new,
        "canvas": [win_w, win_h],
        "theme_id": theme.get("theme_id", "weintek_blue"),
        "canvas_bg": theme.get("canvas_bg", "#EEF2F7"),
        "labels_bound": labels_bound,
        "widgets_added": added,
    }


def main() -> None:
    req = json.loads(sys.stdin.read())
    template_path = str(req["template_path"])
    out_path = str(req["out_path"])
    driver_id = req.get("driver_id")
    recipes = list(req.get("recipes") or [])
    alarms = list(req.get("alarms") or [])
    datalogs = list(req.get("datalogs") or [])
    operation_log = req.get("operation_log")
    add_view_widgets = bool(req.get("add_view_widgets", True))
    recipe_table_index = int(req.get("recipe_table_index") or 0)
    dashboard_title = str(req.get("dashboard_title") or "高级子系统产线看板")
    theme_id = str(req.get("theme_id") or "weintek_blue")
    from studio.backend.native_style_engine import resolve_native_style
    theme = resolve_native_style(theme_id)

    from emtp_toolkit import EmtpDocument
    from emtp_toolkit.carchive import CArchiveReader
    from emtp_toolkit.objects import CDrawObject, CPartObject, PartAddressSlot, rgb
    from emtp_toolkit.subsystems import CDataLog, CEventLog, WtkPlcAddress

    written: dict[str, Any] = {
        "recipes": 0,
        "alarms": 0,
        "datalogs": 0,
        "datalog_indices": [],
        "operation_log": None,
        "dashboard": None,
    }
    dl_ch_counts: list[int] = []

    with _compat_ctx(int(driver_id) if driver_id is not None else None):
        doc = EmtpDocument.load(template_path)
        is_cmtp = Path(out_path).suffix.lower() == ".cmtp"
        ui_font = "Droid Sans Fallback" if is_cmtp else "微软雅黑"
        # 将全工程默认字体（Section11 全部语种 + 端口描述 + 既有报警）统一为 CJK 安全字体，彻底清零 Arial 中文编译警告
        _apply_cjk_zero_warning_fonts(doc, ui_font)

        # 1. 配方数据库 (CEBRecipeContainerS)
        for tbl in recipes:
            tname = str(tbl["name"]).strip()
            rt = doc.create_recipe_table(tname)
            for col in tbl.get("fields") or tbl.get("columns") or []:
                cname = str(col["name"]).strip()
                dt_key = str(col.get("data_type") or "uint16").strip().lower()
                dt_code = _RECIPE_DT_MAP.get(dt_key, 6)
                sz = col.get("storage_size")
                if dt_code == 11 and (sz is None or int(sz) < 2):
                    sz = 16
                rt.add_column(
                    cname,
                    data_type=dt_code,
                    size=int(sz) if sz is not None else None,
                    decimals=int(col.get("decimals") or 0),
                    display_width=int(col.get("display_width") or 8),
                    default_value=col.get("default_value", "0"),
                )
            for row in tbl.get("rows") or tbl.get("records") or []:
                rt.add_record(row)
            written["recipes"] += 1

        # 全局单调重排全部配方表的 col_id（1, 2, 3...），避免 emtp_toolkit 多表列号冲突，
        # 确保 pt=67 slots[0] (reg_type=125) 可通过全局唯一 col_id 精确绑定任意第 N 张表！
        if getattr(doc, "recipes", None) and getattr(doc.recipes, "tables", None):
            global_cid = 1
            for rt_i in doc.recipes.tables:
                for col_i in getattr(rt_i, "columns", None) or []:
                    col_i.col_id = global_cid
                    global_cid += 1

        # 2. 事件 / 报警登录 (CEventLog)
        for alm in alarms:
            mode = str(alm.get("mode") or "bit").strip().lower()
            addr = str(alm.get("address") or "LB10").strip()
            msg = str(alm.get("message") or "").strip()
            if mode == "bit":
                trig_on = str(alm.get("condition") or "ON").strip().upper() != "OFF"
                ev = CEventLog.make_bit_alarm(
                    addr,
                    msg,
                    trigger_on=trig_on,
                    category=int(alm.get("category") or 0),
                    enable_beep=bool(alm.get("enable_beep", False)),
                    save_history=bool(alm.get("save_history", True)),
                )
            else:
                cond_key = str(alm.get("condition") or ">").strip().lower()
                cond_code = _ALARM_COND_MAP.get(cond_key, 4)
                ev = CEventLog.make_word_alarm(
                    addr,
                    msg,
                    condition=cond_code,
                    threshold=float(alm.get("threshold", 80.0)),
                    save_history=bool(alm.get("save_history", True)),
                )
            ev.font_name = ui_font
            doc.add_alarm(ev)
            written["alarms"] += 1

        # 3. 资料取样 (CDataLog + CDataFormat)：支持周期式与触发式
        for dl in datalogs:
            desc = str(dl.get("name") or "DataLog").strip()
            raddr = str(dl.get("address") or "LW200").strip()
            dl_mode = str(dl.get("mode") or "periodic").strip().lower()
            interval_ms = int(dl.get("interval_ms") or 1000)
            chs: list[tuple[str, int]] = []
            for ch in dl.get("channels") or []:
                ch_name = str(ch.get("name") or "CH").strip()
                ch_fmt_key = str(ch.get("data_type") or "uint16").strip().lower()
                chs.append((ch_name, _DATALOG_FMT_MAP.get(ch_fmt_key, 2)))
            if dl_mode in ("bit_trigger", "trigger", "triggered"):
                trig_addr = str(dl.get("trigger_address") or "LB20").strip()
                obj = CDataLog.make_triggered(
                    desc,
                    raddr,
                    trig_addr,
                    max_records=int(dl.get("max_records") or 500),
                    history_folder=str(dl.get("history_folder") or "trig_log"),
                    channels=chs or None,
                )
            else:
                obj = CDataLog.make_periodic(
                    desc,
                    raddr,
                    interval_sec=max(0.1, interval_ms / 1000.0),
                    max_records=int(dl.get("max_records") or 1000),
                    save_to_history=bool(dl.get("save_to_history", True)),
                    history_folder=str(dl.get("history_folder") or "process_log"),
                    retention_days=int(dl.get("retention_days") or 7),
                    channels=chs or None,
                )
            idx = doc.add_datalog(obj)
            written["datalogs"] += 1
            written["datalog_indices"].append(int(idx))
            dl_ch_counts.append(len(chs) or 1)

        # 4. 结构化写入全局操作日志 (Section17.a)：绝不将 LW 控制地址与 max_records 混淆！
        if isinstance(operation_log, dict):
            s17 = doc.sec17
            s17.a_enabled = 1 if bool(operation_log.get("enabled", True)) else 0
            max_rec = operation_log.get("max_records")
            if max_rec is None and operation_log.get("retention_limit") is not None:
                max_rec = int(str(operation_log["retention_limit"]).strip())
            if max_rec is not None:
                s17.a_u32 = max(1, min(10_000_000, int(max_rec)))
            if operation_log.get("flags_b1") is not None:
                s17.a_b1 = int(operation_log["flags_b1"])
            storage_loc = operation_log.get("storage_location")
            if storage_loc is not None:
                _loc_map = {"hmi_memory": 0xFF, "usb1": 0, "usb2": 1, "sd_card": 2}
                loc_key = str(storage_loc).strip().lower()
                if loc_key not in _loc_map:
                    raise ValueError(f"OPLOG_STORAGE_INVALID: 不支持的操作日志存储介质 '{storage_loc}'")
                s17.a_b2 = _loc_map[loc_key]
            ctrl_addr = operation_log.get("control_address")
            if ctrl_addr is not None:
                cstr = str(ctrl_addr).strip()
                if cstr.upper().startswith("LW"):
                    cstr = cstr[2:].lstrip("-")
                s17.a_addr = WtkPlcAddress(s17.a_addr.plc_name or "Local HMI", 8, cstr)
            written["operation_log"] = {
                "enabled": bool(s17.a_enabled),
                "max_records": int(s17.a_u32),
                "flags_b1": int(s17.a_b1),
                "flags_b2": int(getattr(s17, "a_b2", 255)),
                "storage_location": {0xFF: "hmi_memory", 0: "usb1", 1: "usb2", 2: "sd_card"}.get(
                    int(getattr(s17, "a_b2", 255)), "hmi_memory"
                ),
                "control_address": s17.a_addr.address,
            }

        # 5. 注入前台真实子系统检视控件（告别空白页刷分！）
        if add_view_widgets and (recipes or alarms or datalogs or (isinstance(operation_log, dict) and operation_log.get("enabled"))):
            written["dashboard"] = _populate_subsystem_dashboard(
                doc,
                has_recipes=bool(recipes),
                has_alarms=bool(alarms),
                datalog_indices=written["datalog_indices"],
                datalog_ch_counts=dl_ch_counts,
                has_oplog=bool(isinstance(operation_log, dict) and operation_log.get("enabled")),
                is_cmtp=is_cmtp,
                title=dashboard_title,
                theme=theme,
                CPartObject=CPartObject,
                CDrawObject=CDrawObject,
                CArchiveReader=CArchiveReader,
                PartAddressSlot=PartAddressSlot,
                rgb=rgb,
                recipe_table_index=recipe_table_index,
            )

        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        doc.save(out_path)

    print(json.dumps({"ok": True, "out_path": out_path, "written": written}, ensure_ascii=False))


if __name__ == "__main__":
    main()
