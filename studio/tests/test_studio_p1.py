# -*- coding: utf-8 -*-
"""Stage 2.1 (P1) 全套离线单元测试（不启动 EBPro）。"""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from studio.backend.app import app
from studio.backend.importers import parse_codesys_xml, parse_csv_tags
from studio.backend.ir_schema import audit_ir, make_empty_ir
from studio.backend.layout_resize import resize_preview
from studio.backend.plugins import build_default_registry

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).resolve().parent / "fixtures"
DEMO_COATING = (
    ROOT
    / "demo"
    / "锂电行业涂布机-UI模板"
    / "锂电行业涂布机-UI模板"
    / "锂电行业涂布机-UI模板"
    / "锂电行业涂布机.cmtp"
)

client = TestClient(app)


def test_health_brands_and_templates_api() -> None:
    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    health = r_health.json()
    assert health["ok"] is True
    assert "weintek_ebpro" in health["ready_brands"]
    assert len(health["ebpro_versions"]) >= 2

    r_brands = client.get("/api/brands")
    assert r_brands.status_code == 200
    brands = r_brands.json()["brands"]
    assert len(brands) == 6
    ready = [b["brand_id"] for b in brands if b["status"] == "ready"]
    planned = [b["brand_id"] for b in brands if b["status"] == "planned"]
    assert ready == ["weintek_ebpro"]
    assert len(planned) == 5

    # 占位卡返回 501
    r_stub = client.get("/api/brands/weintek_ebx/models")
    assert r_stub.status_code == 501
    assert "预留" in r_stub.json()["detail"]

    r_models = client.get("/api/brands/weintek_ebpro/models")
    assert r_models.status_code == 200
    assert r_models.json()["template_count"] == 48

    r_tpl = client.get("/api/templates")
    assert r_tpl.status_code == 200
    assert r_tpl.json()["demo_count"] >= 6
    assert r_tpl.json()["official_count"] == 48


def test_ir_audit_catches_all_four_defects() -> None:
    ir = make_empty_ir(title="防呆测试", width=800, height=480)
    ir["windows"][0]["widgets"] = [
        {"id": "a", "kind": "bit_switch", "rect": [50, 50, 200, 120], "address": "LB1", "props": {}},
        {"id": "b", "kind": "bit_switch", "rect": [100, 80, 250, 150], "address": "", "props": {}},  # 重叠 + 空地址
        {"id": "c", "kind": "navigation", "rect": [700, 400, 850, 470], "props": {"target_window": 99}},  # 越界 + 死跳转
    ]
    res = audit_ir(ir)
    assert res["ok"] is False
    assert len(res["overlaps"]) == 1
    assert len(res["empty_addresses"]) == 1
    assert len(res["out_of_bounds"]) == 1
    assert len(res["dead_navigations"]) == 1


def test_4c_resize_auto_reflow_constraints() -> None:
    ir = make_empty_ir(title="换尺寸测试", width=1024, height=600)
    ir["windows"][0]["widgets"] = [
        {"id": "btn1", "kind": "bit_switch", "rect": [50, 50, 120, 100], "address": "LB10", "props": {"font_size": 14}},
        {"id": "btn2", "kind": "bit_switch", "rect": [50, 110, 120, 160], "address": "LB11", "props": {"font_size": 14}},
        {"id": "far", "kind": "bit_switch", "rect": [860, 500, 990, 560], "address": "LB12", "props": {"font_size": 40}},
    ]
    res = resize_preview(ir, {"width": 480, "height": 272})
    assert len(res["audit"]["out_of_bounds"]) >= 1  # keep_origin 必定越界
    assert len(res["audit"]["auto_reflow_out_of_bounds"]) == 0  # auto_reflow 0 越界
    # 所有交互按钮 >= 44x44 且字体钳位 [12, 36]
    for w in res["auto_reflow"]["windows"][0]["widgets"]:
        x1, y1, x2, y2 = w["rect"]
        assert x2 - x1 >= 44
        assert y2 - y1 >= 44
        fs = w["props"]["font_size"]
        assert 12 <= fs <= 36
    # auto_reflow 再次静态体检应 0 重叠 0 越界
    auto_audit = audit_ir(res["auto_reflow"])
    assert len(auto_audit["overlaps"]) == 0
    assert len(auto_audit["out_of_bounds"]) == 0


def test_codesys_xml_and_csv_import_grouping() -> None:
    xml_bytes = (FIXTURES / "sample_codesys.xml").read_bytes()
    res_xml = parse_codesys_xml(xml_bytes, title="CODESYS测试")
    assert res_xml["tag_count"] == 8
    assert res_xml["group_summary"]["trend"] >= 2
    assert res_xml["group_summary"]["alarm"] >= 2
    assert res_xml["group_summary"]["param"] >= 2
    assert res_xml["group_summary"]["manual"] >= 2
    assert audit_ir(res_xml["ir"])["ok"] is True

    csv_bytes = (FIXTURES / "sample_tags.csv").read_bytes()
    res_csv = parse_csv_tags(csv_bytes, title="CSV测试")
    assert res_csv["tag_count"] == 7
    assert res_csv["group_summary"]["trend"] == 2
    assert res_csv["group_summary"]["alarm"] == 2
    assert audit_ir(res_csv["ir"])["ok"] is True

    # 通过 FastAPI /api/import/tags 上传验证
    r_up = client.post(
        "/api/import/tags",
        files={"file": ("sample_codesys.xml", xml_bytes, "application/xml")},
    )
    assert r_up.status_code == 200
    assert r_up.json()["tag_count"] == 8


def test_plugin_stubs_raise_not_implemented() -> None:
    reg = build_default_registry()
    for bid in ("weintek_ebx", "mcgs_pro", "inovance_inotouch", "siemens_wincc", "open_fuxa"):
        plugin = reg.get(bid)
        try:
            plugin.scan_models()
            assert False, f"{bid} should raise NotImplementedError"
        except NotImplementedError:
            pass


def test_coating_cmtp_graceful_degraded_import() -> None:
    assert DEMO_COATING.is_file()
    r = client.post("/api/import/project", json={"path": str(DEMO_COATING)})
    assert r.status_code == 200
    data = r.json()
    assert data["degraded"] is False
    assert data["ir"]["schema"] == "studio.hmi_ir.v1"
    sys_wins = [w for w in data["ir"]["windows"] if w.get("window_group") == "system"]
    usr_wins = [w for w in data["ir"]["windows"] if w.get("window_group") != "system"]
    assert len(sys_wins) == 44
    assert len(usr_wins) >= 1
    assert sum(len(w.get("widgets") or []) for w in usr_wins) >= 10


def test_offline_export_cmtp_roundtrip_verify(tmp_path: Path) -> None:
    xml_bytes = (FIXTURES / "sample_codesys.xml").read_bytes()
    parsed = parse_codesys_xml(xml_bytes, title="P1导出测试")
    out_cmtp = tmp_path / "p1_offline_export.cmtp"
    r = client.post("/api/export/editable", json={"ir": parsed["ir"], "out_path": str(out_cmtp)})
    assert r.status_code == 200
    data = r.json()
    assert data["ok"] is True
    assert out_cmtp.is_file() and out_cmtp.stat().st_size > 1_000_000
    assert data["full_parser_roundtrip_exact"] is True
    assert data["readback_object_count"] >= 5
