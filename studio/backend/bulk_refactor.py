# -*- coding: utf-8 -*-
"""Stage 2.6（P6-2）：批量重构引擎（预演 + 执行，3 种模式）。"""
from __future__ import annotations

import copy
import re
from typing import Any

from .ir_schema import normalize_ir

THEME_PALETTES: dict[str, dict[str, str]] = {
    "weintek_blue": {
        "window_bg": "#F3F6FA",
        "card_bg": "#FFFFFF",
        "card_border": "#CBD5E1",
        "text_color": "#0F172A",
        "primary": "#005BAC",
        "accent": "#0A74DA",
        "value_bg": "#E2E8F0",
        "value_fg": "#005BAC",
    },
    "dark_screen": {
        "window_bg": "#0F172A",
        "card_bg": "#1E293B",
        "card_border": "#334155",
        "text_color": "#F8FAFC",
        "primary": "#0EA5E9",
        "accent": "#6366F1",
        "value_bg": "#0B1120",
        "value_fg": "#38BDF8",
    },
    "high_contrast": {
        "window_bg": "#000000",
        "card_bg": "#111827",
        "card_border": "#FACC15",
        "text_color": "#FFFFFF",
        "primary": "#2563EB",
        "accent": "#FACC15",
        "value_bg": "#000000",
        "value_fg": "#FACC15",
    },
}


def _target_windows(ir: dict[str, Any], scope: str, current_window_id: int | None) -> list[dict[str, Any]]:
    wins = [w for w in ir.get("windows") or [] if w.get("window_group") != "system"]
    if scope == "current_window" and current_window_id is not None:
        return [w for w in wins if int(w.get("id", -1)) == int(current_window_id)]
    return wins


def _replace_str(text: str, find_str: str, repl_str: str, case_sensitive: bool) -> tuple[str, bool]:
    if not text or not find_str:
        return text, False
    flags = 0 if case_sensitive else re.IGNORECASE
    pat = re.compile(re.escape(find_str), flags)
    new_text, count = pat.subn(lambda _m: repl_str, text)
    return new_text, count > 0


def run_bulk_refactor(
    raw_ir: dict[str, Any],
    *,
    mode: str,
    scope: str = "all_windows",
    current_window_id: int | None = None,
    params: dict[str, Any] | None = None,
    apply_changes: bool = False,
) -> dict[str, Any]:
    """
    批量重构 3 模式：
      - replace_address: {find, replace, case_sensitive, include_write_addr, include_comment, device_filter}
      - switch_device: {from_device, to_device}
      - batch_style: {font_delta, font_size, theme_id}
    """
    ir = normalize_ir(raw_ir)
    out_ir = copy.deepcopy(ir) if apply_changes else ir
    p = params or {}
    hits: list[dict[str, Any]] = []

    wins = _target_windows(out_ir, scope, current_window_id)

    if mode == "replace_address":
        find_s = str(p.get("find") or "").strip()
        repl_s = str(p.get("replace") or "")
        case_sens = bool(p.get("case_sensitive", False))
        inc_write = bool(p.get("include_write_addr", True))
        inc_comment = bool(p.get("include_comment", False))
        dev_filter = str(p.get("device_filter") or "").strip().lower()

        if find_s:
            for win in wins:
                wid = int(win["id"])
                for w in win.get("widgets") or []:
                    props = w.setdefault("props", {})
                    wdev = str(w.get("device") or props.get("device") or "").strip().lower()
                    if dev_filter and dev_filter not in wdev:
                        continue
                    addr = str(w.get("address") or "")
                    if addr:
                        new_addr, changed = _replace_str(addr, find_s, repl_s, case_sens)
                        if changed:
                            hits.append({
                                "window_id": wid,
                                "widget_id": str(w.get("id")),
                                "kind": str(w.get("kind")),
                                "field": "address",
                                "old_value": addr,
                                "new_value": new_addr,
                            })
                            if apply_changes:
                                w["address"] = new_addr
                    if inc_write and props.get("write_address"):
                        wa = str(props.get("write_address") or "")
                        new_wa, changed = _replace_str(wa, find_s, repl_s, case_sens)
                        if changed:
                            hits.append({
                                "window_id": wid,
                                "widget_id": str(w.get("id")),
                                "kind": str(w.get("kind")),
                                "field": "props.write_address",
                                "old_value": wa,
                                "new_value": new_wa,
                            })
                            if apply_changes:
                                props["write_address"] = new_wa
                    if inc_comment:
                        for ck in ("comment", "label", "text"):
                            val = str(props.get(ck) or "")
                            if not val:
                                continue
                            new_val, changed = _replace_str(val, find_s, repl_s, case_sens)
                            if changed:
                                hits.append({
                                    "window_id": wid,
                                    "widget_id": str(w.get("id")),
                                    "kind": str(w.get("kind")),
                                    "field": f"props.{ck}",
                                    "old_value": val,
                                    "new_value": new_val,
                                })
                                if apply_changes:
                                    props[ck] = new_val

    elif mode == "switch_device":
        from_dev = str(p.get("from_device") or "").strip()
        to_dev = str(p.get("to_device") or "").strip()
        if to_dev:
            for win in wins:
                wid = int(win["id"])
                for w in win.get("widgets") or []:
                    props = w.setdefault("props", {})
                    cur_dev = str(w.get("device") or props.get("device") or "").strip()
                    if from_dev and cur_dev.lower() != from_dev.lower():
                        continue
                    if cur_dev == to_dev:
                        continue
                    hits.append({
                        "window_id": wid,
                        "widget_id": str(w.get("id")),
                        "kind": str(w.get("kind")),
                        "field": "device",
                        "old_value": cur_dev or "(未指定)",
                        "new_value": to_dev,
                    })
                    if apply_changes:
                        w["device"] = to_dev
                        props["device"] = to_dev

    elif mode == "batch_style":
        font_delta = p.get("font_delta")
        abs_font = p.get("font_size")
        theme_id = str(p.get("theme_id") or "").strip()
        palette = THEME_PALETTES.get(theme_id) if theme_id else None

        for win in wins:
            wid = int(win["id"])
            if palette:
                old_bg = str(win.get("background") or "")
                new_bg = palette["window_bg"]
                if old_bg.lower() != new_bg.lower():
                    hits.append({
                        "window_id": wid,
                        "widget_id": f"WIN_{wid}",
                        "kind": "window",
                        "field": "background",
                        "old_value": old_bg,
                        "new_value": new_bg,
                    })
                    if apply_changes:
                        win["background"] = new_bg
            for w in win.get("widgets") or []:
                props = w.setdefault("props", {})
                kind = str(w.get("kind") or "")
                old_fs = int(props.get("font_size", 15))
                new_fs = old_fs
                if abs_font is not None and str(abs_font).strip() != "":
                    new_fs = max(10, min(48, int(abs_font)))
                elif font_delta is not None and str(font_delta).strip() != "" and int(font_delta) != 0:
                    new_fs = max(10, min(48, old_fs + int(font_delta)))
                if new_fs != old_fs:
                    hits.append({
                        "window_id": wid,
                        "widget_id": str(w.get("id")),
                        "kind": kind,
                        "field": "props.font_size",
                        "old_value": f"{old_fs}px",
                        "new_value": f"{new_fs}px",
                    })
                    if apply_changes:
                        props["font_size"] = new_fs
                if palette:
                    if kind in ("rectangle", "ellipse", "trend_card", "trend_display", "alarm_display", "recipe_view", "event_display", "history_data_display"):
                        old_c = str(props.get("fill_color") or props.get("bg_color") or "")
                        new_c = palette["card_bg"]
                        if old_c.lower() != new_c.lower():
                            hits.append({
                                "window_id": wid,
                                "widget_id": str(w.get("id")),
                                "kind": kind,
                                "field": "props.bg_color",
                                "old_value": old_c,
                                "new_value": new_c,
                            })
                            if apply_changes:
                                props["fill_color"] = new_c
                                props["bg_color"] = new_c
                                props["border_color"] = palette["card_border"]
                    elif kind in ("text", "ascii_display"):
                        old_t = str(props.get("text_color") or "")
                        new_t = palette["text_color"]
                        if old_t.lower() != new_t.lower():
                            hits.append({
                                "window_id": wid,
                                "widget_id": str(w.get("id")),
                                "kind": kind,
                                "field": "props.text_color",
                                "old_value": old_t,
                                "new_value": new_t,
                            })
                            if apply_changes:
                                props["text_color"] = new_t
                    elif kind in ("numeric_display", "numeric_input", "bar_graph", "bar_graph_h", "meter", "meter_display"):
                        if apply_changes:
                            props["bg_color"] = palette["value_bg"]
                            props["text_color"] = palette["value_fg"]
                        hits.append({
                            "window_id": wid,
                            "widget_id": str(w.get("id")),
                            "kind": kind,
                            "field": "props.value_theme",
                            "old_value": str(props.get("text_color") or ""),
                            "new_value": palette["value_fg"],
                        })
                    elif kind in ("navigation", "function_key", "login_button", "word_set", "set_word"):
                        if apply_changes:
                            props["bg_color"] = palette["primary"]
                        hits.append({
                            "window_id": wid,
                            "widget_id": str(w.get("id")),
                            "kind": kind,
                            "field": "props.bg_color",
                            "old_value": str(props.get("bg_color") or ""),
                            "new_value": palette["primary"],
                        })
    else:
        raise ValueError(f"不支持的重构模式: {mode!r}")

    res: dict[str, Any] = {
        "ok": True,
        "mode": mode,
        "scope": scope,
        "applied": bool(apply_changes),
        "hit_count": len(hits),
        "hits": hits[:300],
    }
    if apply_changes:
        res["ir"] = out_ir
    return res
