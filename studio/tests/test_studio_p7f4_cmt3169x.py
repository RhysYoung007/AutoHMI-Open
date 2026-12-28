# -*- coding: utf-8 -*-
"""P7-F4 单元测试：cMT3169X (1920x1080) 机型适配、真 recipe_view(pt=67) 归位、alarm_bar_pt48 正名、JS Object(0x68) 档案与零 CDN。"""
from __future__ import annotations

import hashlib
import struct
from pathlib import Path

from studio.backend.model_catalog import load_all_models
from studio.backend.native_profiles import load_flat_native_profile
from studio.backend.plugins.weintek_ebpro import (
    FLAT_DIRECT_INSERT_KIND_MAP,
    NATIVE_OFFLINE_KINDS,
    WeintekEbproPlugin,
    _resolve_template_for_resolution,
)
from studio.tests.test_studio_p7f3_subsystems import _make_p7f3_bulk_ir

ROOT = Path(__file__).resolve().parents[2]


def test_p7f4_cmt3169x_catalog_and_1920x1080_template():
    matches = [m for m in load_all_models() if m.get("name") == "cMT3169X"]
    assert len(matches) == 1
    m = matches[0]
    assert m["model_id"] == 158
    assert m["series"] == "cMT X Series - Advanced"
    assert m["resolutions"] == [[1920, 1080]]
    assert m["container_ext"] == ".cmtp"

    tpl = _resolve_template_for_resolution(1920, 1080)
    assert tpl.is_file() and "1920x1080" in tpl.name and tpl.suffix.lower() == ".cmtp"


def test_p7f4_true_recipe_pt67_alarm_bar_pt48_and_js_0x68_profiles():
    rcp = load_flat_native_profile("recipe_view")
    assert rcp is not None
    assert rcp["meta"]["part_type"] == 67
    assert rcp["meta"]["bytes"] == 637 == len(rcp["blob"])
    assert rcp["meta"]["tail_bytes"] == 1
    assert rcp["meta"]["implicit_mfc_refs"] == []
    assert hashlib.sha256(rcp["blob"]).hexdigest() == rcp["meta"]["sha256"]

    bar = load_flat_native_profile("alarm_bar_pt48")
    assert bar is not None
    assert bar["meta"]["part_type"] == 48
    assert bar["meta"]["bytes"] == 1150

    js = load_flat_native_profile("js_object")
    assert js is not None
    assert js["meta"]["part_type"] == 104
    assert js["meta"]["object_header_sig"] == "0x0180680500"
    assert js["meta"]["bytes"] == 10002 == len(js["blob"])
    assert js["meta"]["implicit_mfc_refs"] == []
    assert list(struct.unpack_from("<4H", js["blob"], js["meta"]["rect_offset"])) == js["meta"]["default_rect"]
    assert hashlib.sha256(js["blob"]).hexdigest() == js["meta"]["sha256"]


def test_p7f4_cmt3169x_1920x1080_export_with_pt67(tmp_path: Path):
    ir = _make_p7f3_bulk_ir()
    ir["project"]["model"] = "cMT3169X"
    ir["project"]["resolution"] = {"width": 1920, "height": 1080}
    ir["windows"][0]["widgets"] = [
        {"id": "w_btn", "kind": "bit_switch", "rect": [30, 20, 210, 86], "address": "LB100", "props": {"label": "启停"}},
        {"id": "w_lang", "kind": "language_switch_button", "rect": [230, 20, 410, 86], "props": {"label": "English", "lang_index": 1}},
        {"id": "w_alm", "kind": "alarm_display", "rect": [30, 110, 940, 480], "props": {"caption": "Alarms "}},
        {"id": "w_evt", "kind": "event_display", "rect": [980, 110, 1890, 480], "props": {}},
        {"id": "w_his", "kind": "history_data_display", "rect": [980, 510, 1890, 800], "props": {}},
        {"id": "w_trd", "kind": "trend_display", "rect": [30, 510, 940, 1050], "props": {}},
        {"id": "w_rcp", "kind": "recipe_view", "rect": [980, 830, 1890, 1050], "props": {}},
    ]
    plugin = WeintekEbproPlugin()
    out_cmtp = tmp_path / "cmt3169x_p7f4.cmtp"
    res = plugin.export_editable(ir, out_cmtp)
    assert res["ok"] is True
    assert "1920x1080" in res["template"]
    assert res["model_id"] == 158
    assert res["flat_direct_insert_count"] == 5
    pts = [a["part_type"] for a in res["flat_direct_insert"][0]["style_audits"]]
    assert pts == [38, 50, 57, 41, 67]
    assert res["widget_export_report"]["fake_placeholder_count"] == 0
    assert "recipe_view" in NATIVE_OFFLINE_KINDS
    assert FLAT_DIRECT_INSERT_KIND_MAP["recipe_view"] == "recipe_view"


def test_p7f4_frontend_zero_cdn():
    fe_dir = ROOT / "studio" / "frontend"
    hits = []
    for p in fe_dir.rglob("*"):
        if p.is_file() and p.suffix.lower() in {".html", ".js", ".css"} and "node_modules" not in p.parts:
            txt = p.read_text(encoding="utf-8", errors="ignore")
            if "http://" in txt or "https://" in txt:
                hits.append(str(p.relative_to(ROOT)))
    assert hits == [], f"发现外链 CDN: {hits}"
