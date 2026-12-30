# -*- coding: utf-8 -*-
"""Stage 2.7-B（P7-B）单元测试：去青色 alarm/event、自动差分标定机、cMT JS Object 轨、涂布机原地换肤。"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio.backend.inplace_reskin import inplace_reskin_cmtp, sha256_file
from studio.backend.ir_schema import make_empty_ir
from studio.backend.js_object_generator import export_js_objects
from studio.backend.native_profiles import (
    build_flat_alarm_prefix,
    build_flat_event_display_blob,
    get_event_display_info,
)
from studio.tools.auto_diff_calibrator import calibrate_bytes


def test_p7b_alarm_and_event_cyan_caption_patched():
    alm_prefix, alm_hits = build_flat_alarm_prefix(
        caption_bg_color="#005BAC",
        caption_text_color="#FFFFFF",
        header_text_color="#FFFFFF",
        grid_color="#CBD5E1",
        caption_text="Alarms ",
    )
    assert len(alm_prefix) == 716
    assert alm_hits["cyan_patched"] >= 1
    assert alm_hits["cap_patched"] >= 1
    assert b"\x00\xae\xef\x00" not in alm_prefix
    assert b"Caption" not in alm_prefix
    assert b"Alarms " in alm_prefix

    ev_info = get_event_display_info()
    assert ev_info["ok"] is True
    assert ev_info["nested_mfc_count"] <= 1  # 仅含自身 CPartObject，0 嵌套子类
    ev_blob, ev_hits = build_flat_event_display_blob(caption_bg_color="#005BAC", caption_text="Events ")
    assert len(ev_blob) == 1274
    assert ev_hits["hdr_patched"] >= 1
    assert ev_hits["cyan_patched"] >= 1
    assert ev_hits["cap_patched"] >= 1
    assert b"Events " in ev_blob


def test_p7b_auto_diff_calibrator_exact_offset_and_mfc():
    before = bytearray(b"\x00" * 64 + b"\xff\xff\x01\x00\x01\x00\x0b\x00CCharDouble" + b"\x00" * 64)
    struct.pack_into("<H", before, 20, 0x0100)
    after = bytearray(before)
    struct.pack_into("<H", after, 20, 0x0202)

    prof = calibrate_bytes(
        bytes(before),
        bytes(after),
        widget_kind="test_trend",
        window_id=10,
        field_name="address",
        save_profile=False,
    )
    assert prof["format"] == 492
    assert prof["roundtrip_verify"]["untouched_exact"] is True
    assert "CCharDouble" in prof["nested_mfc_classes"]
    assert prof["field_offsets"][0]["offset"] == 20
    assert "<H" in prof["field_offsets"][0]["inferred_type"]


def test_p7b_cmt_js_object_generator_sdk_compliance(tmp_path: Path):
    ir = make_empty_ir("P7B_JS图表测试")
    ir["windows"][0]["widgets"] = [
        {"id": "trd1", "kind": "trend_display", "rect": [20, 20, 420, 220], "address": "LW100", "props": {"title": "温度趋势"}},
        {"id": "mtr1", "kind": "meter", "rect": [440, 20, 620, 200], "address": "LW104", "props": {"label": "压力仪表"}},
    ]
    res = export_js_objects(ir, tmp_path / "js_objects")
    assert res["ok"] is True
    assert res["count"] == 2
    assert (tmp_path / "js_objects" / "js_objects_manifest.json").is_file()
    for obj in res["objects"]:
        code = (tmp_path / "js_objects" / obj["file"]).read_text(encoding="utf-8")
        assert "driver.promises.getData" in code
        assert "new Canvas()" in code
        assert "MouseArea" in code
        assert "http://" not in code.lower() and "https://" not in code.lower()
        assert "ui.canvas" not in code.lower()  # 严禁混用 EBX 语法


def test_p7b_inplace_reskin_coating_demo_preserves_sha_and_logic(tmp_path: Path):
    src = ROOT / "demo" / "锂电行业涂布机-UI模板" / "锂电行业涂布机-UI模板" / "锂电行业涂布机-UI模板" / "锂电行业涂布机.cmtp"
    assert src.is_file()
    orig_sha = sha256_file(src)
    dst = tmp_path / "coating_reskin.cmtp"
    res = inplace_reskin_cmtp(src, dst, theme_id="weintek_light")
    assert res["ok"] is True
    assert res["src_sha256_unchanged"] is True
    assert sha256_file(src) == orig_sha
    assert res["roundtrip_exact"] is True
    assert res["untouched_ratio_pct"] > 99.5
    assert dst.is_file() and dst.stat().st_size == src.stat().st_size
