# -*- coding: utf-8 -*-
"""V1 单测：UDT 二级语义分页(≤24点/页) + 假竖条回归 + 真实同地址软仿真总线 + 缺失标签修复前端契约。"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from studio.backend.tag_remap_service import parse_multi_brand_tag_table
from studio.backend.udt_builder import build_cmt3169x_ir_from_udt, cluster_tags_by_udt
from studio.backend.weintek_codec import read_weintek_archive

ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIR = ROOT / "studio" / "frontend"
XML_456 = ROOT / "demo/456.xml"
WIND = ROOT / "demo/锂电行业自动卷绕机-UI模板/锂电行业自动卷绕机-UI模板/锂电行业自动卷绕机.cmtp"
HAS_AES_KEY = bool(os.environ.get("WEINVIEW_CMTP_AES_KEY"))


def test_v1_frontend_contracts_and_zero_cdn() -> None:
    js = (FRONTEND_DIR / "app.js").read_text(encoding="utf-8")
    for needle in (
        "simBus",
        "btn-missing-tag-scan",
        "btn-apply-missing-fixes",
        "btn-udt-build-preview",
        "setMissingTagResult",
        "setUdtBuildPreview",
        "setSimBusValue",
    ):
        assert needle in js, f"缺少 V1 前端契约: {needle}"
    assert "http://" not in js and "https://" not in js


@pytest.mark.skipif(not XML_456.exists(), reason="缺少 demo/456.xml")
def test_v1_udt_semantic_secondary_clustering_strict_24_per_page() -> None:
    parsed = parse_multi_brand_tag_table(XML_456.read_bytes(), XML_456.name)
    assert parsed["row_count"] == 1959

    clustered = cluster_tags_by_udt(parsed["rows"], page=1, page_size=20, max_per_group=24)
    assert clustered["total_tags"] == 1959
    # 987 + 972 BOOL 按 ≤24 分段后至少 80 页，绝不把 900 点糊在一页
    assert clustered["total_groups"] >= 80
    for grp in clustered["groups"]:
        assert 1 <= grp["count"] <= 24

    ir = build_cmt3169x_ir_from_udt(parsed["rows"], project_name="V1_UDT_456", max_windows=6, max_widgets_per_win=24)
    assert ir["project"]["model"] == "cMT3169X"
    assert len(ir["windows"]) == 6
    for w in ir["windows"]:
        assert 1 <= len(w["widgets"]) <= 24


def test_v1_udt_semantic_keywords_grouped() -> None:
    rows = [
        {"name": "Application.GVL.急停按钮", "data_type": "BOOL"},
        {"name": "Application.GVL.主阀_1", "data_type": "BOOL"},
        {"name": "Application.GVL.伺服报警", "data_type": "BOOL"},
        {"name": "Application.GVL.气缸1顶升", "data_type": "BOOL"},
    ]
    res = cluster_tags_by_udt(rows, max_per_group=24)
    gnames = " ".join(g["group"] for g in res["groups"])
    assert "安全联锁" in gnames
    assert "气阀控制" in gnames
    assert "报警故障" in gnames
    assert "气缸动作" in gnames


@pytest.mark.skipif(not (HAS_AES_KEY and WIND.exists()), reason="缺少 AES 密钥或卷绕机样本")
def test_v1_winding_demo_spike_regression_fixed() -> None:
    sc = read_weintek_archive(WIND)["scene"]
    spikes = [
        o
        for w in sc["windows"]
        for o in w["objects"]
        if not o.get("hidden") and o["part_type"] != 45 and ((o["w"] <= 12 and o["h"] >= 100) or (o["h"] <= 10 and o["w"] >= 200))
    ]
    # V1 修复前为 29 个异常伪竖条，修复后仅剩 <= 1 个真实细线条
    assert len(spikes) <= 1, f"异常伪竖条未收敛: {len(spikes)}"
