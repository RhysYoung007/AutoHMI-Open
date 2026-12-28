# -*- coding: utf-8 -*-
"""P5-2 单测：20 款 PLC 驱动规则(含八进制 X8 拦截) + 456.xml UDT 聚类建屏 + 离线竣工报告 + 缺失标签模糊修复。"""
from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from studio.backend.app import app
from studio.backend.plc_driver_rules import list_plc_drivers, validate_driver_address
from studio.backend.tag_remap_service import parse_multi_brand_tag_table
from studio.backend.udt_builder import (
    build_cmt3169x_ir_from_udt,
    cluster_tags_by_udt,
    suggest_missing_tag_fixes,
)

ROOT = Path(__file__).resolve().parents[2]
XML_456 = ROOT / "demo/456.xml"
COAT = ROOT / "demo/锂电行业涂布机-UI模板/锂电行业涂布机-UI模板/锂电行业涂布机-UI模板/锂电行业涂布机.cmtp"
HAS_AES_KEY = bool(os.environ.get("WEINVIEW_CMTP_AES_KEY"))


def test_p52_twenty_plc_drivers_and_octal_interlock() -> None:
    drivers = list_plc_drivers()
    assert len(drivers) == 20

    # 三菱 FX / 汇川 H3U / 台达 DVP / 信捷 XD 八进制 X/Y 严格拦截 X8 / Y9
    for drv in ("mitsubishi_fx", "inovance_h3u_h5u", "delta_dvp_as", "xinje_xd_xl"):
        assert validate_driver_address(drv, "X7", expect_bit=True)[0] is True
        ok8, msg8 = validate_driver_address(drv, "X8", expect_bit=True)
        assert ok8 is False and "ADDR_OCTAL_INVALID" in msg8
        ok9, msg9 = validate_driver_address(drv, "Y9", expect_bit=True)
        assert ok9 is False and "ADDR_OCTAL_INVALID" in msg9

    # 西门子 S7-1200/1500 & 三菱 Q(十六进制) & Weintek 保留区拦截
    assert validate_driver_address("siemens_s7_1200_1500", "MW10", expect_bit=False)[0] is True
    assert validate_driver_address("mitsubishi_q_l_r", "X1A", expect_bit=True)[0] is True
    assert validate_driver_address("weintek_local", "LW-9050", expect_bit=False)[0] is False
    assert validate_driver_address("modbus_tcp", "4x100", expect_bit=False)[0] is True

    client = TestClient(app)
    r = client.get("/api/plc/drivers")
    assert r.status_code == 200 and r.json()["count"] == 20
    rv = client.post("/api/plc/validate-address", json={"driver_id": "mitsubishi_fx", "address": "X8", "expect_bit": True})
    assert rv.status_code == 200 and rv.json()["ok"] is False


@pytest.mark.skipif(not XML_456.exists(), reason="缺少 demo/456.xml")
def test_p52_codesys_456_udt_cluster_and_cmt3169x_build() -> None:
    parsed = parse_multi_brand_tag_table(XML_456.read_bytes(), XML_456.name)
    assert parsed["row_count"] == 1959

    clustered = cluster_tags_by_udt(parsed["rows"], page=1, page_size=20)
    assert clustered["ok"] is True
    assert clustered["total_tags"] == 1959
    assert clustered["total_groups"] >= 1
    assert len(clustered["groups"]) <= 20

    ir = build_cmt3169x_ir_from_udt(parsed["rows"], project_name="P52_UDT_456")
    assert ir["project"]["model"] == "cMT3169X"
    assert ir["project"]["resolution"] == {"width": 1920, "height": 1080}
    assert len(ir["windows"]) >= 1
    assert len(ir["windows"][0]["widgets"]) >= 1


def test_p52_missing_tag_fuzzy_suggest_top3() -> None:
    refs = [
        "Application.HMIwlt.stParam.rColInterval[0]",
        "Application.HMIwlt.stParam.rColInterval[1]",
        "Application.HMIwlt.stParam.rColInterval[2]",
        "Application.HMIwlt.bStart",
        "Application.HMIwlt.bStop",
    ]
    res = suggest_missing_tag_fixes(
        ["Application.HMIwlt.stParam.rColInterval[4]", "Application.HMIwlt.bStart"],
        refs,
        top_k=3,
    )
    assert res["ok"] is True
    assert res["missing_count"] == 1
    item = res["items"][0]
    assert item["missing_tag"] == "Application.HMIwlt.stParam.rColInterval[4]"
    assert len(item["candidates"]) == 3
    assert item["candidates"][0]["score"] > 0.9


@pytest.mark.skipif(not (HAS_AES_KEY and COAT.exists()), reason="缺少 AES 密钥或涂布机样本")
def test_p52_offline_completion_report_zero_cdn() -> None:
    client = TestClient(app)
    r_imp = client.post("/api/archive/import-path", json={"path": str(COAT)})
    assert r_imp.status_code == 200
    aid = r_imp.json()["archive_id"]

    r_rep = client.post(
        f"/api/archive/{aid}/completion-report",
        json={
            "changes": [{"ts": "11:00:00", "winId": 11, "objId": "w11_obj3", "field": "text", "oldVal": "当前机器速度", "newVal": "主线实时速度"}],
            "patch_audit": {"source_sha256": "abc123", "patched_sha256": "def456", "png_count_before": 261, "png_count_after": 261, "png_hash_match": True},
        },
    )
    assert r_rep.status_code == 200
    assert r_rep.headers["content-type"].startswith("text/html")
    html_txt = r_rep.text
    assert "http://" not in html_txt and "https://" not in html_txt
    assert "HMI 竣工体检与变更审计报告" in html_txt
    assert "竣工验收签字栏" in html_txt
    assert "def456" in html_txt
    assert "主线实时速度" in html_txt
