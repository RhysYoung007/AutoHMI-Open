# -*- coding: utf-8 -*-
"""P7-F 单元测试：alarm_bar 清零、ascii_display/input 真原生映射、绑定标定诚实标记、JS Object 缺口声明与 P7-E4 回归保护。"""
from __future__ import annotations

import json
from pathlib import Path

from studio.backend.js_object_generator import JS_OBJECT_MASTER_REQUIREMENTS
from studio.backend.native_profiles import load_flat_native_profile
from studio.backend.plugins.weintek_ebpro import (
    NATIVE_OFFLINE_KINDS,
    REMOVED_WIDGET_KINDS,
    WeintekEbproPlugin,
    _map_ir_to_superebpro_spec,
)
from studio.tests.test_studio_p7 import _make_p7_native_ir

ROOT = Path(__file__).resolve().parents[2]


def test_p7f_alarm_bar_removed_from_frontend_and_backend():
    assert "alarm_bar" in REMOVED_WIDGET_KINDS
    app_js = (ROOT / "studio" / "frontend" / "app.js").read_text(encoding="utf-8")
    assert 'if (it.kind === "alarm_bar")' not in app_js


def test_p7f_ascii_display_and_input_native_export(tmp_path: Path):
    assert "ascii_display" in NATIVE_OFFLINE_KINDS
    assert "ascii_input" in NATIVE_OFFLINE_KINDS

    ir = _make_p7_native_ir()
    ir["windows"][0]["widgets"] = [
        {"id": "w_asc_d", "kind": "ascii_display", "rect": [24, 20, 260, 68], "address": "LW120", "props": {"word_count": 10, "font_size": 14}},
        {"id": "w_asc_i", "kind": "ascii_input", "rect": [280, 20, 520, 68], "address": "LW140", "props": {"word_count": 8, "font_size": 14}},
        {"id": "w_alarm", "kind": "alarm_display", "rect": [24, 88, 496, 290], "props": {"caption": "Alarms "}, "style": {"theme_id": "weintek_blue", "italic": False}},
    ]
    plugin = WeintekEbproPlugin()
    out_cmtp = tmp_path / "p7f_ascii.cmtp"
    res = plugin.export_editable(ir, out_cmtp)
    assert res["ok"] is True
    assert out_cmtp.is_file() and out_cmtp.stat().st_size > 1_000_000
    assert res["widget_export_report"]["fake_placeholder_count"] == 0
    assert res["flat_direct_insert_count"] == 3  # ascii_display + ascii_input + alarm_display


def test_p7f_honest_uncalibrated_bindings_and_js_object_requirements():
    for kind, field in (
        ("alarm_display", "category_range"),
        ("history_data_display", "datalog_index"),
        ("trend_display", "datalog_index"),
        ("recipe_view", "recipe_name"),
    ):
        loaded = load_flat_native_profile(kind)
        assert loaded is not None
        hints = loaded["meta"]["binding_hints"]
        assert hints.get(field) == "uncalibrated"
        assert "required_diff_samples" in hints and len(hints["required_diff_samples"]) > 5

    assert JS_OBJECT_MASTER_REQUIREMENTS["part_type"] == 104
    assert JS_OBJECT_MASTER_REQUIREMENTS["samples_found"] >= 2
    assert JS_OBJECT_MASTER_REQUIREMENTS["binary_embed_supported"] is True
    assert JS_OBJECT_MASTER_REQUIREMENTS["object_header_sig"] == "0x0180680500"


def test_p7f_frontend_zero_cdn():
    fe_dir = ROOT / "studio" / "frontend"
    hits = []
    for p in fe_dir.rglob("*"):
        if p.is_file() and p.suffix.lower() in {".html", ".js", ".css"} and "node_modules" not in p.parts:
            txt = p.read_text(encoding="utf-8", errors="ignore")
            if "http://" in txt or "https://" in txt:
                hits.append(str(p.relative_to(ROOT)))
    assert hits == [], f"发现外链 CDN: {hits}"
