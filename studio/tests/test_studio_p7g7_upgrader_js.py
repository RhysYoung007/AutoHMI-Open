# -*- coding: utf-8 -*-
"""P7-G7 单元测试：一键老屏升旗舰流水线 + 点表 1920×1080 出图 + JS Object 0x68 脚本工坊模板。"""
from __future__ import annotations

import glob
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from studio.backend.app import app
from studio.backend.template_catalog import generate_template_ir

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "studio" / "tests" / "fixtures"
OUT_VERIFY = ROOT / "experiments" / "out" / "p7g7_verify"


def test_p7g7_upgrade_800x480_emtp_to_cmt3169x_and_s7():
    client = TestClient(app)
    old_ir = generate_template_ir(
        "tpl_pv_compressor",
        width=800,
        height=480,
        series="TK",
        container_ext=".emtp",
    )
    r = client.post(
        "/api/project/upgrade-pipeline",
        json={
            "ir": old_ir,
            "target_model": "cMT3169X",
            "target_resolution": [1920, 1080],
            "target_file_ext": ".cmtp",
            "target_model_id": 158,
            "target_plc_driver": "SIEMENS_S7_1200_1500",
            "apply_theme": "weintek_blue",
            "run_auto_heal": True,
        },
    )
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["ok"] is True
    s = b["summary"]
    assert s["from_res"] == "800x480" and s["to_res"] == "1920x1080"
    assert s["from_ext"] == ".emtp" and s["to_ext"] == ".cmtp"
    assert s["windows_upgraded"] >= 6
    assert s["widgets_scaled"] >= 20
    assert s["plc_migrated_count"] >= 2
    assert len(s["plc_mappings"]) == s["plc_migrated_count"]
    assert s["health_after"] >= s["health_before"]

    up_ir = b["ir"]
    assert up_ir["project"]["model"] == "cMT3169X"
    assert up_ir["project"]["resolution"] == {"width": 1920, "height": 1080}
    assert up_ir["project"]["file_ext"] == ".cmtp"
    for w in up_ir["windows"]:
        if w.get("window_group") == "system":
            continue
        for wg in w.get("widgets") or []:
            fs = (wg.get("props") or {}).get("font_size")
            if fs is not None:
                assert 12 <= int(fs) <= 36


def test_p7g7_real_tk8072ip_upgrade_and_export_cmtp():
    hits = glob.glob(str(ROOT / "demo" / "*TK8072iP*.emtp"))
    if not hits:
        pytest.skip("Real TK8072iP.emtp sample not present in demo/")
    client = TestClient(app)
    r_imp = client.post("/api/import/project", json={"path": os.path.abspath(hits[0]), "brand_id": "weintek_ebpro"})
    assert r_imp.status_code == 200, r_imp.text
    imp_body = r_imp.json()
    assert imp_body["degraded"] is False
    user_wins = [w for w in imp_body["ir"]["windows"] if w.get("window_group") != "system"]
    assert len(user_wins) >= 30

    r_up = client.post(
        "/api/project/upgrade-pipeline",
        json={
            "ir": imp_body["ir"],
            "target_model": "cMT3169X",
            "target_resolution": [1920, 1080],
            "target_file_ext": ".cmtp",
            "target_model_id": 158,
            "run_auto_heal": True,
        },
    )
    assert r_up.status_code == 200, r_up.text
    up_ir = r_up.json()["ir"]
    # 离线导出升级后的 .cmtp 至 experiments/out/p7g7_verify/
    OUT_VERIFY.mkdir(parents=True, exist_ok=True)
    out_cmtp = OUT_VERIFY / "upgraded_tk_to_cmt3169x.cmtp"
    r_exp = client.post("/api/export/editable", json={"ir": up_ir, "out_path": str(out_cmtp)})
    # V2-Phase3A-Fix Fail-Closed：含外部 PLC（OMRON CJ/CS/CP）绑定时严禁静默洗成 Local HMI LB0/LW0
    assert r_exp.status_code == 500, r_exp.text
    assert "FAIL_CLOSED_UNSUPPORTED_PLC_EXPORT" in r_exp.text


def test_p7g7_js_object_four_templates_api():
    client = TestClient(app)
    r = client.get("/api/js-object/templates")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["count"] == 4
    ids = {t["id"] for t in d["templates"]}
    assert ids == {"gauge_ring", "flow_arrow", "oee_board", "mes_status"}
    for t in d["templates"]:
        assert "new Canvas()" in t["code"]
        assert "http://" not in t["code"] and "https://" not in t["code"]


def test_p7g7_tags_csv_to_1920x1080_with_sys_windows():
    client = TestClient(app)
    p = FIXTURES / "sample_tags.csv"
    assert p.is_file()
    with open(p, "rb") as f:
        r = client.post(
            "/api/import/tags?width=1920&height=1080&target_model=cMT3169X&file_ext=.cmtp",
            files={"file": (p.name, f, "text/csv")},
        )
    assert r.status_code == 200, r.text
    ir = r.json()["ir"]
    assert ir["project"]["resolution"] == {"width": 1920, "height": 1080}
    assert ir["project"]["file_ext"] == ".cmtp"
    assert ir["project"]["model"] == "cMT3169X"
    sys_wins = [w for w in ir["windows"] if w.get("window_group") == "system"]
    assert len(sys_wins) == 44
    diag = client.post("/api/project/diagnose", json={"ir": ir}).json()
    oob = [i for i in diag.get("issues", []) if i.get("category") == "bounds"]
    assert len(oob) == 0, oob


def test_p7g7_tags_codesys_xml_to_1920x1080():
    client = TestClient(app)
    p = FIXTURES / "sample_codesys.xml"
    assert p.is_file()
    with open(p, "rb") as f:
        r = client.post(
            "/api/import/tags?width=1920&height=1080&target_model=cMT3169X&file_ext=.cmtp",
            files={"file": (p.name, f, "application/xml")},
        )
    assert r.status_code == 200, r.text
    ir = r.json()["ir"]
    assert ir["project"]["resolution"] == {"width": 1920, "height": 1080}
    assert len([w for w in ir["windows"] if w.get("window_group") != "system"]) >= 4


def test_p7g7_frontend_zero_cdn_and_studio_wired():
    assert (ROOT / "studio" / "frontend" / "app.js").is_file()
    for p in (ROOT / "studio" / "frontend").glob("*.js"):
        txt = p.read_text(encoding="utf-8")
        assert "http://" not in txt and "https://" not in txt, f"External link found in {p.name}"
