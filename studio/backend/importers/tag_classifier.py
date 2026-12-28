# -*- coding: utf-8 -*-
"""点表自动分组（specs/05 第 4 节）与多页初始 IR 生成器。"""
from __future__ import annotations

import re
from typing import Any

from ..ir_schema import compute_anchor, make_empty_ir

TREND_KW = ("temp", "press", "flow", "speed", "pv", "温度", "压力", "产量")
ALARM_KW = ("alm", "err", "fault", "trip", "报警", "故障", "急停")
PARAM_KW = ("sp", "set", "limit", "设定", "参数")


def _match_kw(text: str, keywords: tuple[str, ...]) -> bool:
    tokens = [
        t.lower()
        for t in re.findall(r"[A-Z]+(?=[A-Z][a-z]|[^a-zA-Z]|$)|[A-Z]?[a-z]+|[0-9]+|[\u4e00-\u9fff]+", text)
    ]
    low = text.lower()
    for kw in keywords:
        if any("\u4e00" <= ch <= "\u9fff" for ch in kw):
            if kw in low:
                return True
        elif len(kw) <= 3:
            if kw in tokens:
                return True
        else:
            if kw in low:
                return True
    return False


def classify_tag_group(name: str, data_type: str, access: str) -> str:
    """按 specs/05 第 4 节将变量归入 trend / alarm / param / manual。"""
    dt = data_type.upper()
    acc = access.lower()
    if _match_kw(name, ALARM_KW):
        return "alarm"
    if _match_kw(name, PARAM_KW):
        return "param"
    if _match_kw(name, TREND_KW):
        return "trend"
    if acc == "rw" and dt not in ("BOOL", "BIT"):
        return "param"
    return "manual"


def _assign_default_address(data_type: str, lw_idx: int, lb_idx: int) -> tuple[str, int, int]:
    dt = data_type.upper()
    if dt in ("BOOL", "BIT"):
        return f"LB{lb_idx}", lw_idx, lb_idx + 1
    return f"LW{lw_idx}", lw_idx + 2, lb_idx


def _short_label(name: str) -> str:
    return name.split(".")[-1][:18]


def build_ir_from_tags(
    tags: list[dict[str, Any]],
    *,
    title: str = "点表直出工程",
    brand: str = "weintek_ebpro",
    width: int = 1024,
    height: int = 600,
) -> dict[str, Any]:
    """根据分组后的标准 tags[] 自动排布 4 个不重叠页面（10 主监控 / 11 报警 / 12 参数 / 13 手动）。"""
    ir = make_empty_ir(title=title, brand=brand, width=width, height=height, startup_window=10)
    ir["tags"] = tags

    groups: dict[str, list[dict[str, Any]]] = {"trend": [], "alarm": [], "param": [], "manual": []}
    for t in tags:
        g = t.get("group") if t.get("group") in groups else "manual"
        groups[g].append(t)

    def _nav_bar(cur_win: int) -> list[dict[str, Any]]:
        items = [
            (10, "主监控"),
            (11, "报警信息"),
            (12, "参数设置"),
            (13, "手动控制"),
        ]
        bar = []
        btn_w = 180
        gap = 20
        start_x = 40
        y1 = height - 68
        y2 = height - 16
        for idx, (target_id, label) in enumerate(items):
            x1 = start_x + idx * (btn_w + gap)
            x2 = x1 + btn_w
            rect = [x1, y1, x2, y2]
            bar.append(
                {
                    "id": f"nav_{cur_win}_{target_id}",
                    "kind": "navigation",
                    "rect": rect,
                    "anchor": compute_anchor(rect, width, height, "navigation"),
                    "z_index": 80 + idx,
                    "props": {
                        "target_window": target_id,
                        "label": label,
                        "bg_color": "#2563EB" if target_id == cur_win else "#334155",
                        "font_size": 16,
                        "text_color": "#FFFFFF",
                    },
                }
            )
        return bar

    # --- 窗口 10：主监控（趋势图 + 快捷启停）---
    w10_widgets: list[dict[str, Any]] = [
        {
            "id": "w10_title",
            "kind": "text",
            "rect": [40, 18, 520, 56],
            "anchor": compute_anchor([40, 18, 520, 56], width, height, "text"),
            "z_index": 10,
            "props": {"text": f"{title} · 主监控", "font_size": 22, "text_color": "#F8FAFC", "bold": True},
        }
    ]
    trend_tags = groups["trend"] or [{"id": "fallback_pv", "name": "Temp_PV", "address": "LW100", "unit": "℃"}]
    tx, ty, tw, th = 40, 76, 620, 400
    for idx, t in enumerate(trend_tags[:2]):
        y1 = ty + idx * 204 if len(trend_tags) > 1 else ty
        y2 = y1 + 190 if len(trend_tags) > 1 else ty + th
        rect = [tx, y1, tx + tw, y2]
        w10_widgets.append(
            {
                "id": f"trend_{idx}",
                "kind": "trend_card",
                "rect": rect,
                "anchor": compute_anchor(rect, width, height, "trend_card"),
                "z_index": 20 + idx,
                "tag_id": t["id"],
                "address": t["address"],
                "props": {
                    "title": f"{_short_label(t['name'])} ({t.get('unit') or ''})".strip(),
                    "bg_color": "#0F172A",
                    "border_color": "#38BDF8",
                },
            }
        )
        ir["subsystems"]["sampling"].append(
            {"tag_id": t["id"], "address": t["address"], "window_id": 10, "period_ms": 1000}
        )

    # 右侧快捷控制按钮（最多 4 个）
    quick_manual = groups["manual"][:4]
    by = 76
    for idx, t in enumerate(quick_manual):
        rect = [690, by, 980, by + 68]
        is_ro = str(t.get("access", "rw")).lower() == "ro"
        kind = "bit_lamp" if is_ro else "bit_switch"
        w10_widgets.append(
            {
                "id": f"w10_q_{idx}",
                "kind": kind,
                "rect": rect,
                "anchor": compute_anchor(rect, width, height, kind),
                "z_index": 30 + idx,
                "tag_id": t["id"],
                "address": t["address"],
                "props": {
                    "off_text": _short_label(t["name"]),
                    "on_text": f"{_short_label(t['name'])} ON",
                    "off_color": "#16A34A" if not is_ro else "#475569",
                    "on_color": "#DC2626" if not is_ro else "#22C55E",
                    "font_size": 16,
                    "text_color": "#FFFFFF",
                },
            }
        )
        by += 84
    w10_widgets.extend(_nav_bar(10))

    # --- 窗口 11：报警信息 ---
    w11_widgets: list[dict[str, Any]] = [
        {
            "id": "w11_title",
            "kind": "text",
            "rect": [40, 18, 520, 56],
            "anchor": compute_anchor([40, 18, 520, 56], width, height, "text"),
            "z_index": 10,
            "props": {"text": "报警与故障监控", "font_size": 22, "text_color": "#F8FAFC", "bold": True},
        },
        {
            "id": "w11_alarm_table",
            "kind": "alarm_display",
            "rect": [40, 76, 980, 380],
            "anchor": compute_anchor([40, 76, 980, 380], width, height, "alarm_display"),
            "z_index": 20,
            "props": {
                "bg_color": "#0F172A",
                "header_bg_color": "#1E293B",
                "text_color": "#F8FAFC",
                "grid_color": "#334155",
                "message_chars": 50,
            },
        },
    ]
    ax = 40
    for idx, t in enumerate(groups["alarm"][:4]):
        rect = [ax, 404, ax + 220, 464]
        w11_widgets.append(
            {
                "id": f"w11_lamp_{idx}",
                "kind": "bit_lamp",
                "rect": rect,
                "anchor": compute_anchor(rect, width, height, "bit_lamp"),
                "z_index": 30 + idx,
                "tag_id": t["id"],
                "address": t["address"],
                "props": {
                    "off_text": f"{_short_label(t['name'])} 正常",
                    "on_text": f"{_short_label(t['name'])} 报警",
                    "off_color": "#16A34A",
                    "on_color": "#DC2626",
                    "font_size": 14,
                    "text_color": "#FFFFFF",
                },
            }
        )
        ir["subsystems"]["alarms"].append(
            {"tag_id": t["id"], "address": t["address"], "message": _short_label(t["name"])}
        )
        ax += 240
    w11_widgets.extend(_nav_bar(11))

    # --- 窗口 12：参数设置 ---
    w12_widgets: list[dict[str, Any]] = [
        {
            "id": "w12_title",
            "kind": "text",
            "rect": [40, 18, 520, 56],
            "anchor": compute_anchor([40, 18, 520, 56], width, height, "text"),
            "z_index": 10,
            "props": {"text": "工艺参数设置", "font_size": 22, "text_color": "#F8FAFC", "bold": True},
        }
    ]
    py = 84
    for idx, t in enumerate(groups["param"][:6]):
        row_label = [40, py, 360, py + 48]
        row_input = [380, py, 600, py + 48]
        w12_widgets.append(
            {
                "id": f"w12_lbl_{idx}",
                "kind": "text",
                "rect": row_label,
                "anchor": compute_anchor(row_label, width, height, "text"),
                "z_index": 20 + idx * 2,
                "props": {"text": _short_label(t["name"]), "font_size": 16, "text_color": "#E2E8F0"},
            }
        )
        w12_widgets.append(
            {
                "id": f"w12_in_{idx}",
                "kind": "numeric_input",
                "rect": row_input,
                "anchor": compute_anchor(row_input, width, height, "numeric_input"),
                "z_index": 21 + idx * 2,
                "tag_id": t["id"],
                "address": t["address"],
                "props": {
                    "int_digits": 4,
                    "frac_digits": int(t.get("decimals") or 1),
                    "low_limit": t.get("min", 0),
                    "high_limit": t.get("max", 9999),
                    "font_size": 18,
                    "text_color": "#F8FAFC",
                    "bg_color": "#1E293B",
                },
            }
        )
        py += 64
    w12_widgets.extend(_nav_bar(12))

    # --- 窗口 13：手动控制 ---
    w13_widgets: list[dict[str, Any]] = [
        {
            "id": "w13_title",
            "kind": "text",
            "rect": [40, 18, 520, 56],
            "anchor": compute_anchor([40, 18, 520, 56], width, height, "text"),
            "z_index": 10,
            "props": {"text": "手动设备控制", "font_size": 22, "text_color": "#F8FAFC", "bold": True},
        }
    ]
    for idx, t in enumerate(groups["manual"][:8]):
        col = idx % 2
        row = idx // 2
        x1 = 40 + col * 480
        y1 = 84 + row * 84
        rect = [x1, y1, x1 + 420, y1 + 60]
        w13_widgets.append(
            {
                "id": f"w13_btn_{idx}",
                "kind": "bit_switch",
                "rect": rect,
                "anchor": compute_anchor(rect, width, height, "bit_switch"),
                "z_index": 20 + idx,
                "tag_id": t["id"],
                "address": t["address"],
                "props": {
                    "off_text": f"{_short_label(t['name'])} 启动",
                    "on_text": f"{_short_label(t['name'])} 停止",
                    "off_color": "#16A34A",
                    "on_color": "#DC2626",
                    "font_size": 16,
                    "text_color": "#FFFFFF",
                },
            }
        )
    w13_widgets.extend(_nav_bar(13))

    ir["windows"] = [
        {"id": 10, "title": "主监控画面", "background": "#0F172A", "widgets": w10_widgets},
        {"id": 11, "title": "报警信息", "background": "#0F172A", "widgets": w11_widgets},
        {"id": 12, "title": "参数设置", "background": "#0F172A", "widgets": w12_widgets},
        {"id": 13, "title": "手动控制", "background": "#0F172A", "widgets": w13_widgets},
    ]
    return ir
