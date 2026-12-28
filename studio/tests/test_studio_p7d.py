# -*- coding: utf-8 -*-
"""P7-D 单元测试：5 套 v2 精确边界 Profile、坐标修补、EmtpDocument + _write_with_mfc_sync 离线直插与零假占位报告。"""
from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

import pytest

from studio.backend.native_object_inserter import (
    INSERTABLE_KINDS,
    insert_native_objects_into_cmtp,
    patch_object_rect,
)
from studio.backend.native_profiles import load_flat_native_profile
from studio.backend.plugins.weintek_ebpro import (
    FLAT_DIRECT_INSERT_KIND_MAP,
    NATIVE_OFFLINE_KINDS,
    PENDING_NATIVE_INJECTION_KINDS,
    WeintekEbproPlugin,
)
from studio.tests.test_studio_p7 import _make_p7_native_ir

ROOT = Path(__file__).resolve().parents[2]
PROFILE_DIR = ROOT / "studio" / "backend" / "data" / "native_profiles"

EXPECTED_PROFILES = {
    "alarm_display": (38, 1357, []),
    "event_display": (57, 15503, []),
    "trend_display": (41, 6935, ["CTrendLimit"]),
    "recipe_view": (48, 1150, []),
    "history_data_display": (67, 14375, []),
}


def test_p7d_exact_v2_profiles_contiguous_and_verified():
    metas = []
    for kind, (exp_pt, exp_len, exp_nested) in EXPECTED_PROFILES.items():
        # 直接校验磁盘原始母本 *.bin / *.json 首尾衔接（不受 P7-E pt=57 运行时归位别名影响）
        jp = PROFILE_DIR / f"{kind}_flat_492.json"
        bp = PROFILE_DIR / f"{kind}_flat_492.bin"
        assert jp.is_file() and bp.is_file(), f"缺少原始 Profile 文件: {kind}"
        meta = json.loads(jp.read_text(encoding="utf-8"))
        blob = bp.read_bytes()
        assert meta["schema"] == "studio.native_profile.v2"
        assert meta["part_type"] == exp_pt
        assert meta["bytes"] == exp_len == len(blob)
        assert hashlib.sha256(blob).hexdigest() == meta["sha256"]
        assert meta["nested_mfc_classes"] == exp_nested
        assert meta["end_offset"] - meta["start_offset"] == exp_len
        assert 0 <= meta["rect_offset"] <= exp_len - 16
        assert list(struct.unpack_from("<4i", blob, meta["rect_offset"])) == meta["default_rect"]
        metas.append(meta)

    # 严格首尾衔接、无重叠（相邻对象之间仅 2B 的 0x8001 CPartObject 标签）
    metas.sort(key=lambda m: m["start_offset"])
    for a, b in zip(metas, metas[1:]):
        assert a["end_offset"] + 2 == b["start_offset"], f"{a['kind']} 与 {b['kind']} 未严格衔接"


def test_p7d_patch_object_rect_preserves_untouched_bytes():
    loaded = load_flat_native_profile("alarm_display")
    assert loaded is not None
    blob = loaded["blob"]
    off = int(loaded["meta"]["rect_offset"])
    new_rect = [24, 88, 496, 290]
    patched = patch_object_rect(blob, off, new_rect)
    assert len(patched) == len(blob)
    assert list(struct.unpack_from("<4i", patched, off)) == new_rect
    assert patched[:off] == blob[:off]
    assert patched[off + 16 :] == blob[off + 16 :]


def test_p7d_inserter_writes_4_verified_native_objects_into_win10(tmp_path: Path):
    ir = _make_p7_native_ir()
    ir["windows"][0]["widgets"] = [
        {"id": "w_btn", "kind": "bit_switch", "rect": [24, 18, 156, 70], "address": "LB100", "props": {"label": "启停"}},
        {"id": "w_alarm", "kind": "alarm_display", "rect": [24, 88, 496, 290], "props": {"style": "flat", "italic": False}},
        {"id": "w_event", "kind": "event_display", "rect": [520, 88, 1000, 290], "props": {"style": "flat", "italic": False}},
        {"id": "w_trend", "kind": "trend_display", "rect": [24, 310, 560, 576], "address": "LW100", "props": {"title": "趋势"}},
        {"id": "w_recipe", "kind": "recipe_view", "rect": [584, 310, 1000, 440], "props": {"recipe_name": "CoatingRecipe"}},
    ]
    plugin = WeintekEbproPlugin()
    out_cmtp = tmp_path / "p7d_4native.cmtp"
    exp = plugin.export_editable(ir, out_cmtp)

    assert exp["ok"] is True
    assert out_cmtp.is_file() and out_cmtp.stat().st_size > 1_000_000
    assert exp["flat_direct_insert_count"] == 4
    ins = exp["flat_direct_insert"][0]
    assert ins["ok"] is True
    win10 = ins["windows"][0]
    assert win10["window_id"] == 10
    assert win10["new_count"] == win10["old_count"] + 4
    assert ins["format"] == 492 and ins["format2"] == 493

    rep = exp["widget_export_report"]
    assert rep["fake_placeholder_count"] == 0
    assert rep["native_offline_count"] == 5
    assert rep["pending_offline_profiles_count"] == 0
    assert all(k in NATIVE_OFFLINE_KINDS for k in FLAT_DIRECT_INSERT_KIND_MAP)
    assert "history_data_display" in NATIVE_OFFLINE_KINDS
    assert "history_data_display" in INSERTABLE_KINDS


def test_p7d_frontend_zero_cdn():
    fe_dir = ROOT / "studio" / "frontend"
    hits = []
    for p in fe_dir.rglob("*"):
        if p.is_file() and p.suffix.lower() in {".html", ".js", ".css"} and "node_modules" not in p.parts:
            txt = p.read_text(encoding="utf-8", errors="ignore")
            if "http://" in txt or "https://" in txt:
                hits.append(str(p.relative_to(ROOT)))
    assert hits == [], f"发现外链 CDN: {hits}"
