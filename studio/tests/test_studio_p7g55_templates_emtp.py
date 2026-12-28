# -*- coding: utf-8 -*-
"""P7-G5.5 单元测试：模板页数口径统一、cMT/iE/TK 模板路由、非 cMT .emtp 离线导出护栏与真实 .emtp 导入。"""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from studio.backend.app import app
from studio.backend.plugins.weintek_ebpro import _resolve_template_for_resolution
from studio.backend.template_catalog import generate_template_ir, list_device_templates

ROOT = Path(__file__).resolve().parents[2]


def test_p7g55_template_page_label_and_popup_integrity():
    data = list_device_templates()
    assert data["count"] >= 12
    for tpl in data["templates"]:
        assert tpl["pages"] == 6
        assert tpl.get("popup_pages") == 1
        assert tpl.get("page_label") == "6 主页 + 1 弹窗"

    ir = generate_template_ir(
        "tpl_pv_compressor",
        width=1024,
        height=768,
        series="MT(iE)",
        container_ext=".emtp",
    )
    assert ir["project"]["file_ext"] == ".emtp"
    assert ir["project"]["resolution"] == {"width": 1024, "height": 768}

    biz = [w for w in ir["windows"] if w.get("window_group") != "system"]
    normals = [w for w in biz if w.get("window_group") != "popup"]
    popups = [w for w in biz if w.get("window_group") == "popup"]
    assert len(normals) == 6 and len(popups) == 1
    pop = popups[0]
    assert pop["start_x"] == (1024 - pop["width"]) // 2
    assert pop["start_y"] == (768 - pop["height"]) // 2
    texts = [str((wg.get("props") or {}).get("text") or "") for wg in pop["widgets"]]
    assert any("确认写入当前工艺参数到 PLC？" in t for t in texts)


def test_p7g55_template_routing_cmt_ie_ip_tk():
    p_cmt = _resolve_template_for_resolution(1024, 600, ext=".cmtp", series="cMT")
    assert p_cmt.suffix.lower() == ".cmtp" and p_cmt.is_file()

    p_ie = _resolve_template_for_resolution(1024, 768, ext=".emtp", series="iE")
    assert p_ie.name == "template_1024x768.emtp" and p_ie.is_file()

    p_ip = _resolve_template_for_resolution(1024, 600, ext=".emtp", series="MT(iP)")
    assert p_ip.name == "template_iP_1024x600.emtp" and p_ip.is_file()

    p_tk = _resolve_template_for_resolution(800, 480, ext=".emtp", series="TK")
    assert p_tk.name == "template_TK_800x480.emtp" and p_tk.is_file()


def test_p7g55_emtp_offline_export_with_cmt_guardrail(tmp_path: Path):
    client = TestClient(app)
    ir = generate_template_ir(
        "tpl_pv_compressor",
        width=1024,
        height=768,
        series="iE",
        container_ext=".emtp",
    )
    # 注入一个 cMT 专属 js_object (0x68)，验证非 cMT .emtp 自动跳过并给出明确警告
    win10 = next(w for w in ir["windows"] if w["id"] == 10)
    win10["widgets"].append(
        {
            "id": "cmt_only_js",
            "kind": "js_object",
            "rect": [40, 40, 240, 140],
            "address": "",
            "props": {"title": "JS Object"},
        }
    )

    out_emtp = tmp_path / "pv_ie_1024x768.emtp"
    r = client.post("/api/export/editable", json={"ir": ir, "out_path": str(out_emtp)})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["ok"] is True
    assert b["file_ext"] == ".emtp"
    assert Path(b["output_path"]).suffix.lower() == ".emtp"
    assert Path(b["output_path"]).stat().st_size > 100_000
    warns = " | ".join(b.get("warnings") or [])
    assert "js_object" in warns and ".emtp" in warns, warns
    assert b["flat_direct_insert_count"] == 0


def test_p7g55_import_real_emtp_demos_zero_dirty_addr():
    client = TestClient(app)
    for rel in ("assets/templates/mt_iE_demo_800x480.emtp", "assets/templates/mt_iP_demo_1024x600.emtp"):
        p = ROOT / rel
        assert p.is_file(), f"Missing demo template: {p}"
        r = client.post("/api/import/project", json={"path": str(p), "brand_id": "weintek_ebpro"})
        assert r.status_code == 200, r.text
        b = r.json()
        assert b["ir"]["project"]["brand"] == "weintek_ebpro"
        for w in b["ir"].get("windows") or []:
            for wg in w.get("widgets") or []:
                assert "{'device'" not in str(wg.get("address") or "")


def test_p7g55_export_api_auto_suffix_emtp():
    client = TestClient(app)
    ir = generate_template_ir(
        "tpl_pv_compressor",
        width=800,
        height=480,
        series="TK",
        container_ext=".emtp",
    )
    created: list[Path] = []
    try:
        r = client.post("/api/export/editable", json={"ir": ir})
        assert r.status_code == 200, r.text
        p = Path(r.json()["output_path"])
        created.append(p)
        assert p.suffix.lower() == ".emtp" and p.is_file() and p.stat().st_size > 100_000
    finally:
        for p in created:
            if p.exists():
                p.unlink(missing_ok=True)
