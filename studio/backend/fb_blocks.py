# -*- coding: utf-8 -*-
"""P5-4：4 大一键拖出标准工艺 FB 组合块（Ignition UDT 思路）。"""
from __future__ import annotations

import re
from typing import Any

FB_CATALOG: list[dict[str, Any]] = [
    {"id": "fb_cylinder", "name": "双作用气缸", "desc": "伸出/缩回 + 原位/动位灯 + 超时报警占位"},
    {"id": "fb_servo", "name": "伺服轴面板", "desc": "使能/回零/点动 + 当前/目标位置数值"},
    {"id": "fb_motor", "name": "电机变频器", "desc": "启停 + 运行/故障灯 + 频率设定/电流"},
    {"id": "fb_pid", "name": "温控 PID", "desc": "PV/SV 数值 + 加热开关 + 手自动切换"},
]


def _parse_addr(addr: str, default_prefix: str, default_num: int) -> tuple[str, int]:
    m = re.fullmatch(r"([A-Za-z]+)(\d+)", str(addr or "").strip())
    if m:
        return m.group(1).upper(), int(m.group(2))
    return default_prefix, default_num


def expand_fb_block(
    fb_id: str,
    *,
    name: str = "工位1",
    bit_base: str = "LB200",
    word_base: str = "LW200",
    x: int = 180,
    y: int = 120,
) -> dict[str, Any]:
    """将标准工艺 FB 块展开为对齐、0 重叠且绑定连续地址的控件组与标签。"""
    bp, bn = _parse_addr(bit_base, "LB", 200)
    wp, wn = _parse_addr(word_base, "LW", 200)
    prefix = re.sub(r"[^a-zA-Z0-9_\u4e00-\u9fff]", "_", name.strip()) or "fb"

    widgets: list[dict[str, Any]] = []
    tags: list[dict[str, Any]] = []

    def _add_tag(suffix: str, addr: str, dt: str, acc: str) -> str:
        tid = f"tag_{prefix}_{suffix}"
        tags.append(
            {"id": tid, "name": f"{name}.{suffix}", "device_id": "plc_1", "address": addr, "data_type": dt, "access": acc, "group": "manual", "source": "fb_block"}
        )
        return tid

    # 统一外框（width=340, height=210）
    widgets.append(
        {
            "id": f"{prefix}_frame",
            "kind": "rectangle",
            "rect": [x, y, x + 340, y + 210],
            "props": {"fill_color": "#FFFFFF", "border_color": "#005BAC", "line_width": 2, "corner_radius": 6},
        }
    )
    widgets.append(
        {
            "id": f"{prefix}_title",
            "kind": "text",
            "rect": [x + 12, y + 8, x + 328, y + 38],
            "props": {"text": f"{name} · {dict((c['id'], c['name']) for c in FB_CATALOG).get(fb_id, fb_id)}", "font_size": 15, "text_color": "#005BAC", "bold": True},
        }
    )

    if fb_id == "fb_cylinder":
        b0, b1, b2, b3, b4 = [f"{bp}{bn + i}" for i in range(5)]
        widgets.extend([
            {"id": f"{prefix}_ext", "kind": "bit_switch", "rect": [x + 16, y + 50, x + 160, y + 100], "address": b0, "tag_id": _add_tag("伸出CMD", b0, "BOOL", "rw"), "props": {"off_text": "伸出", "on_text": "伸出中", "off_color": "#16A34A", "on_color": "#0A74DA", "text_color": "#FFFFFF", "font_size": 14}},
            {"id": f"{prefix}_ret", "kind": "bit_switch", "rect": [x + 180, y + 50, x + 324, y + 100], "address": b1, "tag_id": _add_tag("缩回CMD", b1, "BOOL", "rw"), "props": {"off_text": "缩回", "on_text": "缩回中", "off_color": "#475569", "on_color": "#DC2626", "text_color": "#FFFFFF", "font_size": 14}},
            {"id": f"{prefix}_home", "kind": "bit_lamp", "rect": [x + 16, y + 114, x + 160, y + 158], "address": b2, "tag_id": _add_tag("原位", b2, "BOOL", "ro"), "props": {"off_text": "原位 OFF", "on_text": "原位 ON", "off_color": "#94A3B8", "on_color": "#22C55E", "text_color": "#FFFFFF", "font_size": 13}},
            {"id": f"{prefix}_work", "kind": "bit_lamp", "rect": [x + 180, y + 114, x + 324, y + 158], "address": b3, "tag_id": _add_tag("动位", b3, "BOOL", "ro"), "props": {"off_text": "动位 OFF", "on_text": "动位 ON", "off_color": "#94A3B8", "on_color": "#22C55E", "text_color": "#FFFFFF", "font_size": 13}},
            {"id": f"{prefix}_alm", "kind": "bit_lamp", "rect": [x + 16, y + 166, x + 324, y + 200], "address": b4, "tag_id": _add_tag("超时报警", b4, "BOOL", "ro"), "props": {"off_text": "气缸正常", "on_text": "动作超时", "off_color": "#16A34A", "on_color": "#DC2626", "text_color": "#FFFFFF", "font_size": 13}},
        ])
    elif fb_id == "fb_servo":
        b0, b1, b2, b3 = [f"{bp}{bn + i}" for i in range(4)]
        w0, w1 = f"{wp}{wn}", f"{wp}{wn + 2}"
        widgets.extend([
            {"id": f"{prefix}_en", "kind": "bit_switch", "rect": [x + 16, y + 48, x + 160, y + 96], "address": b0, "tag_id": _add_tag("使能", b0, "BOOL", "rw"), "props": {"off_text": "使能", "on_text": "已使能", "off_color": "#005BAC", "on_color": "#16A34A", "text_color": "#FFFFFF", "font_size": 14}},
            {"id": f"{prefix}_home", "kind": "bit_switch", "rect": [x + 180, y + 48, x + 324, y + 96], "address": b1, "tag_id": _add_tag("回零", b1, "BOOL", "rw"), "props": {"off_text": "回零", "on_text": "回零中", "off_color": "#475569", "on_color": "#D97706", "text_color": "#FFFFFF", "font_size": 14}},
            {"id": f"{prefix}_jogp", "kind": "bit_switch", "rect": [x + 16, y + 104, x + 160, y + 148], "address": b2, "tag_id": _add_tag("点动+", b2, "BOOL", "rw"), "props": {"off_text": "点动 +", "on_text": "正转", "off_color": "#0A74DA", "on_color": "#16A34A", "text_color": "#FFFFFF", "font_size": 13}},
            {"id": f"{prefix}_jogn", "kind": "bit_switch", "rect": [x + 180, y + 104, x + 324, y + 148], "address": b3, "tag_id": _add_tag("点动-", b3, "BOOL", "rw"), "props": {"off_text": "点动 -", "on_text": "反转", "off_color": "#0A74DA", "on_color": "#DC2626", "text_color": "#FFFFFF", "font_size": 13}},
            {"id": f"{prefix}_pos", "kind": "numeric_display", "rect": [x + 16, y + 156, x + 160, y + 200], "address": w0, "tag_id": _add_tag("当前位置", w0, "REAL", "ro"), "props": {"bg_color": "#E2E8F0", "text_color": "#005BAC", "font_size": 16, "int_digits": 5, "frac_digits": 2}},
            {"id": f"{prefix}_tgt", "kind": "numeric_input", "rect": [x + 180, y + 156, x + 324, y + 200], "address": w1, "tag_id": _add_tag("目标位置", w1, "REAL", "rw"), "props": {"bg_color": "#FFFFFF", "text_color": "#0F172A", "font_size": 16, "int_digits": 5, "frac_digits": 2}},
        ])
    elif fb_id == "fb_motor":
        b0, b1, b2 = [f"{bp}{bn + i}" for i in range(3)]
        w0, w1 = f"{wp}{wn}", f"{wp}{wn + 2}"
        widgets.extend([
            {"id": f"{prefix}_run", "kind": "bit_switch", "rect": [x + 16, y + 48, x + 160, y + 98], "address": b0, "tag_id": _add_tag("启停", b0, "BOOL", "rw"), "props": {"off_text": "启动", "on_text": "停止", "off_color": "#16A34A", "on_color": "#DC2626", "text_color": "#FFFFFF", "font_size": 15}},
            {"id": f"{prefix}_sts", "kind": "bit_lamp", "rect": [x + 180, y + 48, x + 324, y + 98], "address": b1, "tag_id": _add_tag("运行灯", b1, "BOOL", "ro"), "props": {"off_text": "停机", "on_text": "运行中", "off_color": "#64748B", "on_color": "#22C55E", "text_color": "#FFFFFF", "font_size": 14}},
            {"id": f"{prefix}_flt", "kind": "bit_lamp", "rect": [x + 16, y + 106, x + 324, y + 144], "address": b2, "tag_id": _add_tag("故障灯", b2, "BOOL", "ro"), "props": {"off_text": "电机正常", "on_text": "变频故障", "off_color": "#16A34A", "on_color": "#DC2626", "text_color": "#FFFFFF", "font_size": 13}},
            {"id": f"{prefix}_hz", "kind": "numeric_input", "rect": [x + 16, y + 154, x + 160, y + 200], "address": w0, "tag_id": _add_tag("频率设定", w0, "REAL", "rw"), "props": {"bg_color": "#FFFFFF", "text_color": "#0F172A", "font_size": 16, "int_digits": 3, "frac_digits": 1}},
            {"id": f"{prefix}_amp", "kind": "numeric_display", "rect": [x + 180, y + 154, x + 324, y + 200], "address": w1, "tag_id": _add_tag("电流显示", w1, "REAL", "ro"), "props": {"bg_color": "#E2E8F0", "text_color": "#005BAC", "font_size": 16, "int_digits": 3, "frac_digits": 1}},
        ])
    else:  # fb_pid
        b0, b1 = f"{bp}{bn}", f"{bp}{bn + 1}"
        w0, w1 = f"{wp}{wn}", f"{wp}{wn + 2}"
        widgets.extend([
            {"id": f"{prefix}_pv", "kind": "numeric_display", "rect": [x + 16, y + 50, x + 160, y + 110], "address": w0, "tag_id": _add_tag("PV", w0, "REAL", "ro"), "props": {"bg_color": "#E2E8F0", "text_color": "#005BAC", "font_size": 20, "int_digits": 4, "frac_digits": 1}},
            {"id": f"{prefix}_sv", "kind": "numeric_input", "rect": [x + 180, y + 50, x + 324, y + 110], "address": w1, "tag_id": _add_tag("SV", w1, "REAL", "rw"), "props": {"bg_color": "#FFFFFF", "text_color": "#0F172A", "font_size": 20, "int_digits": 4, "frac_digits": 1}},
            {"id": f"{prefix}_heat", "kind": "bit_switch", "rect": [x + 16, y + 128, x + 160, y + 186], "address": b0, "tag_id": _add_tag("加热开关", b0, "BOOL", "rw"), "props": {"off_text": "加热开", "on_text": "加热中", "off_color": "#D97706", "on_color": "#DC2626", "text_color": "#FFFFFF", "font_size": 14}},
            {"id": f"{prefix}_mode", "kind": "bit_switch", "rect": [x + 180, y + 128, x + 324, y + 186], "address": b1, "tag_id": _add_tag("手自动", b1, "BOOL", "rw"), "props": {"off_text": "手动", "on_text": "自动PID", "off_color": "#475569", "on_color": "#005BAC", "text_color": "#FFFFFF", "font_size": 14}},
        ])

    return {"fb_id": fb_id, "name": name, "widgets": widgets, "tags": tags}
