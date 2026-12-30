# -*- coding: utf-8 -*-
"""Stage 2.7-C（P7-C）单元测试：flat_native_master 提取的扁平 Profile、属性修补、零 CDN。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio.backend.native_profiles import (
    CALIBRATED_FLAT_OFFSETS,
    apply_flat_alarm_style_props,
    list_flat_native_profiles,
    load_flat_native_profile,
)
from studio.backend.plugins.weintek_ebpro import _map_ir_to_superebpro_spec
from studio.backend.ir_schema import make_empty_ir


def test_p7c_extracted_flat_profiles_integrity():
    profiles = list_flat_native_profiles()
    assert len(profiles) >= 5
    kinds = {p["kind"] for p in profiles}
    assert {"alarm_display", "event_display", "trend_display", "history_data_display", "recipe_view"}.issubset(kinds)
    for p in profiles:
        assert p["format"] == 492
        assert p["bin_exists"] is True and p["bin_bytes"] >= 500
    assert "italic" in CALIBRATED_FLAT_OFFSETS["fields"]
    assert "category_min" in CALIBRATED_FLAT_OFFSETS["fields"]


def test_p7c_apply_flat_alarm_style_props():
    loaded = load_flat_native_profile("alarm_display")
    assert loaded is not None
    blob = loaded["blob"]
    patched, info = apply_flat_alarm_style_props(
        blob,
        style="flat",
        italic=False,
        show_caption=True,
        caption="Alarms ",
        bg_color="#FFFFFF",
        header_bg_color="#005BAC",
        text_color="#0F172A",
        grid_color="#CBD5E1",
    )
    assert len(patched) == len(blob)
    assert info["style"] == "flat"
    assert info["italic"] is False
    assert info["show_caption"] is True


def test_p7c_offline_mapping_and_zero_cdn():
    ir = make_empty_ir("P7C扁平直写")
    ir["windows"][0]["widgets"] = [
        {
            "id": "w_alm",
            "kind": "alarm_display",
            "rect": [20, 80, 460, 260],
            "props": {"style": "flat", "italic": False, "show_caption": True, "caption": "Alarms ", "category_min": 0, "category_max": 255},
        },
        {
            "id": "w_evt",
            "kind": "event_display",
            "rect": [20, 280, 460, 460],
            "props": {"style": "flat", "italic": False},
        },
    ]
    spec, _ = _map_ir_to_superebpro_spec(ir)
    ids = [o["id"] for o in spec["pages"][0]["objects"]]
    # P7-D v16.2: alarm_display / event_display 移至 EmtpDocument 后处理直插，不在旧 spec 中生成 3D 银边对象
    assert ids == []

    fe_dir = ROOT / "studio" / "frontend"
    for p in fe_dir.iterdir():
        if p.suffix.lower() in (".html", ".js", ".css"):
            txt = p.read_text(encoding="utf-8", errors="ignore").lower()
            assert "http://" not in txt and "https://" not in txt, f"发现外链: {p.name}"
