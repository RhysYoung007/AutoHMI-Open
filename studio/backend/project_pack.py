# -*- coding: utf-8 -*-
"""P7G1-4：input.json（设备点表/需求）与 pack.json（公司级页型/字体/主题样式包）解耦引擎。

核心理念：
  - 改地址/改设备/改报警阈值 → 只动 input.json；
  - 换整厂品牌配色/字号/页型模板 → 只换 pack.json；
  - 合并输出标准 Canonical HMI IR v1。
"""
from __future__ import annotations

import copy
from typing import Any

from .ir_schema import make_empty_ir, normalize_ir


DEFAULT_STYLE_PACK: dict[str, Any] = {
    "pack_id": "weintek_blue_std",
    "pack_name": "威纶通工业蓝标准包",
    "theme": "weintek_blue",
    "font_name": "微软雅黑",
    "font_size_body": 14,
    "font_size_header": 16,
    "window_bg": "#F3F6FA",
    "header_bg": "#005BAC",
    "accent_color": "#0A74DA",
    "card_bg": "#FFFFFF",
    "card_border": "#CBD5E1",
    "text_color": "#0F172A",
    "italic": False,
}


def apply_project_pack(input_spec: dict[str, Any], pack: dict[str, Any] | None = None) -> dict[str, Any]:
    """将设备点表/需求 input_spec 与公司级样式包 pack 解耦合并为标准 IR。"""
    p = copy.deepcopy(DEFAULT_STYLE_PACK)
    if isinstance(pack, dict):
        p.update({k: v for k, v in pack.items() if v is not None})

    proj_in = input_spec.get("project") if isinstance(input_spec.get("project"), dict) else input_spec
    res_in = proj_in.get("resolution") if isinstance(proj_in.get("resolution"), dict) else {}
    width = int(res_in.get("width") or proj_in.get("width") or 1920)
    height = int(res_in.get("height") or proj_in.get("height") or 1080)
    title = str(proj_in.get("title") or proj_in.get("name") or "PackProject")

    ir = make_empty_ir(title=title, width=width, height=height)
    ir["project"]["theme"] = str(p["theme"])
    if proj_in.get("model"):
        ir["project"]["model"] = str(proj_in["model"])
    if proj_in.get("model_id") is not None:
        ir["project"]["model_id"] = int(proj_in["model_id"])
    ir["project"]["pack_id"] = str(p["pack_id"])

    if isinstance(input_spec.get("devices"), list):
        ir["devices"] = copy.deepcopy(input_spec["devices"])
    if isinstance(input_spec.get("tags"), list):
        ir["tags"] = copy.deepcopy(input_spec["tags"])
    if isinstance(input_spec.get("subsystems"), dict):
        for k, v in input_spec["subsystems"].items():
            if isinstance(v, list):
                ir["subsystems"][k] = copy.deepcopy(v)

    in_windows = input_spec.get("windows")
    if isinstance(in_windows, list) and in_windows:
        merged_wins: list[dict[str, Any]] = []
        for idx, win in enumerate(in_windows):
            nw = copy.deepcopy(win)
            if nw.get("window_group") != "system":
                nw.setdefault("background", p["window_bg"])
                if p.get("override_window_bg"):
                    nw["background"] = p["window_bg"]
                for wg in nw.get("widgets") or []:
                    props = wg.setdefault("props", {})
                    st = wg.setdefault("style", {})
                    kind = str(wg.get("kind") or "")
                    props.setdefault("font_name", p["font_name"])
                    st.setdefault("font_name", p["font_name"])
                    st.setdefault("theme_id", p["theme"])
                    st.setdefault("italic", bool(p.get("italic", False)))
                    if kind in ("alarm_display", "event_display", "history_data_display", "trend_display", "recipe_view"):
                        st["header_bg"] = p["header_bg"]
                        st["bg_color"] = p["card_bg"]
                        st["border_color"] = p["card_border"]
                        st["text_color"] = p["text_color"]
                        st["font_name"] = p["font_name"]
                        st["font_size"] = int(p["font_size_body"])
                    elif kind in ("text", "numeric_display", "numeric_input", "ascii_display", "ascii_input"):
                        props.setdefault("font_size", int(p["font_size_body"]))
                        props.setdefault("text_color", p["text_color"])
                    elif kind in ("rectangle",):
                        props.setdefault("fill_color", p["card_bg"])
                        props.setdefault("border_color", p["card_border"])
                    elif kind in ("bit_switch", "word_set", "navigation", "language_switch_button"):
                        props.setdefault("font_size", int(p["font_size_header"]))
                        if p.get("override_accent"):
                            props["bg_color"] = p["accent_color"]
            merged_wins.append(nw)
        ir["windows"] = merged_wins

    norm = normalize_ir(ir)
    return {
        "ok": True,
        "pack_id": p["pack_id"],
        "pack_name": p["pack_name"],
        "theme": p["theme"],
        "window_count": len([w for w in norm.get("windows") or [] if w.get("window_group") != "system"]),
        "ir": norm,
    }
