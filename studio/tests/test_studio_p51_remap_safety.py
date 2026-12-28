# -*- coding: utf-8 -*-
"""P5-1 单测：多品牌点表(GBK/UTF-8/TIA/GX/CODESYS XML) + Dry-Run 红黄绿 + 批量回写守恒 + 安全体检 + EBPro 真机编译结果。"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from studio.backend.app import app
from studio.backend.safety_audit import run_safety_audit
from studio.backend.tag_remap_service import build_remap_dry_run, parse_multi_brand_tag_table
from studio.backend.weintek_codec import patch_archive_file, read_weintek_archive

ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIR = ROOT / "studio" / "frontend"
COAT = ROOT / "demo/锂电行业涂布机-UI模板/锂电行业涂布机-UI模板/锂电行业涂布机-UI模板/锂电行业涂布机.cmtp"
XML_456 = ROOT / "demo/456.xml"
EBPRO_REPORT = ROOT / "experiments/out/p5_1_ebpro_verify/ebpro_compile_report.json"
HAS_AES_KEY = bool(os.environ.get("WEINVIEW_CMTP_AES_KEY"))


def test_p51_frontend_zero_cdn_and_tabs() -> None:
    html = (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")
    js = (FRONTEND_DIR / "app.js").read_text(encoding="utf-8")
    assert 'data-tab="remap"' in html
    assert 'data-tab="safety"' in html
    assert "/remap-dry-run" in js
    assert "/api/project/doctor" in js
    assert "http://" not in js and "https://" not in js


def test_p51_csv_gbk_and_utf8_and_brand_aliases() -> None:
    utf8_csv = "变量名,原地址,新地址,数据类型\n主线速度,LW16,LW210,INT16\n运行开关,LB99,LB199,BOOL\n".encode("utf-8-sig")
    r_u = parse_multi_brand_tag_table(utf8_csv, "siemens_tia.csv")
    assert r_u["ok"] is True
    assert r_u["encoding"] == "utf-8-sig"
    assert r_u["row_count"] == 2
    assert r_u["format"] == "siemens_tia_csv"

    gbk_csv = "变量名,旧地址,目标地址,类型\n张力设定,LW42,LW242,INT16\n".encode("gbk")
    r_g = parse_multi_brand_tag_table(gbk_csv, "mitsubishi_gx.csv")
    assert r_g["ok"] is True
    assert r_g["encoding"] in ("gb18030", "gbk")
    assert r_g["row_count"] == 1
    assert r_g["rows"][0]["old_address"] == "LW42"
    assert r_g["rows"][0]["new_address"] == "LW242"


@pytest.mark.skipif(not XML_456.exists(), reason="缺少 demo/456.xml")
def test_p51_codesys_xml_456_real_parse() -> None:
    res = parse_multi_brand_tag_table(XML_456.read_bytes(), XML_456.name)
    assert res["ok"] is True
    assert res["format"] == "codesys_xml"
    assert res["row_count"] > 0


def test_p51_safety_audit_rules() -> None:
    scene = {
        "symbolic_tags": [],
        "windows": [
            {
                "id": 10,
                "name": "主画面",
                "objects": [
                    {"id": "w10_obj1", "kind": "bitSwitch", "text": "急停按钮", "address": ""},
                    {"id": "w10_obj2", "kind": "input", "text": "写入系统区", "address": "LW-9050"},
                    {"id": "w10_obj3", "kind": "bitSwitch", "text": "启动A", "address": "LB10"},
                    {"id": "w10_obj4", "kind": "bitSwitch", "text": "启动B", "address": "LB10"},
                    {"id": "w10_obj5", "kind": "bitSwitch", "text": "启动C", "address": "LB10"},
                    {"id": "w10_obj6", "kind": "number", "text": "孤岛", "address": "LW555"},
                ],
            }
        ],
    }
    res = run_safety_audit(scene)
    assert res["ok"] is True
    rules = {f["rule"] for f in res["findings"]}
    assert "SAFETY_UNBOUND" in rules
    assert "ADDR_SYSTEM_RESERVED_WRITE" in rules
    assert "MULTI_SWITCH_WRITE_CONFLICT" in rules
    assert "ORPHAN_ADDRESS" in rules
    assert res["summary"]["pass"] is False


@pytest.mark.skipif(not (HAS_AES_KEY and COAT.exists()), reason="缺少 AES 密钥或涂布机样本")
def test_p51_remap_dry_run_traffic_light_and_batch_patch(tmp_path: Path) -> None:
    client = TestClient(app)
    r_imp = client.post("/api/archive/import-path", json={"path": str(COAT)})
    assert r_imp.status_code == 200
    aid = r_imp.json()["archive_id"]

    # 红黄绿预演：LW16->LW216(绿), LW18->LW218(绿), LW40->LB10(红·位字错配), 未知项(黄)
    r_dry = client.post(
        f"/api/archive/{aid}/remap-dry-run-json",
        json={
            "rows": [
                {"name": "机器速度", "old_address": "LW16", "new_address": "LW216"},
                {"name": "基材长度", "old_address": "LW18", "new_address": "LW218"},
                {"name": "错配测试", "old_address": "LW40", "new_address": "LB10"},
                {"name": "不存在的变量XYZ", "old_address": "LW998", "new_address": "LW999"},
            ]
        },
    )
    assert r_dry.status_code == 200, r_dry.text
    dry = r_dry.json()
    assert dry["summary"]["green"] >= 1
    assert dry["summary"]["red"] >= 1
    assert dry["summary"]["yellow"] >= 1
    assert len(dry["ops"]) >= 1

    # 将白名单 ops 批量原位回写并校验 PNG 261/261 守恒
    out_file = tmp_path / "coat_batch_remapped.cmtp"
    patched = patch_archive_file(COAT, out_file, dry["ops"])
    assert patched["ok"] is True, patched["audit"]
    assert patched["audit"]["png_count_after"] == 261
    assert patched["audit"]["png_hash_match"] is True

    # 安全体检 API
    r_sa = client.get(f"/api/archive/{aid}/safety-audit")
    assert r_sa.status_code == 200
    assert r_sa.json()["ok"] is True


@pytest.mark.skipif(not EBPRO_REPORT.exists(), reason="未生成本地 EBPro 编译报告")
def test_p51_ebpro_compile_report_coating_zero_errors() -> None:
    data = json.loads(EBPRO_REPORT.read_text(encoding="utf-8"))
    comp = data["coat"]["compile"]
    assert data["coat"]["png_hash_match"] is True
    assert comp["ok"] is True
    assert comp["errors"] == 0
    assert comp["warnings"] == 0
    assert comp["runtime_bytes"] > 10_000_000
