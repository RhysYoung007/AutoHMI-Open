# -*- coding: utf-8 -*-
"""Stage 2.5 (P5) 全套离线单元测试。"""
from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from studio.backend.app import app
from studio.backend.fb_blocks import FB_CATALOG, expand_fb_block
from studio.backend.ir_schema import audit_ir, make_empty_ir
from studio.backend.system_windows_loader import CACHE_PATH
from studio.backend.template_catalog import generate_template_ir

client = TestClient(app)


def test_p5_system_windows_cache_44_and_win53() -> None:
    assert CACHE_PATH.is_file()
    data = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    assert data["window_count"] == 44
    w53 = next(w for w in data["windows"] if w["id"] == 53)
    assert w53["object_count"] >= 20

    # IR 初始化后自动挂载真实系统窗控件
    ir = generate_template_ir("tpl_lithium_coater", width=1024, height=600)
    ir_w53 = next(w for w in ir["windows"] if w["id"] == 53)
    assert len(ir_w53["widgets"]) >= 20


def test_p5_default_model_cmt3103() -> None:
    r = client.get("/api/brands/weintek_ebpro/models")
    assert r.status_code == 200
    d = r.json()
    assert "cMT3169X" in d["default_model_name"]
    assert "cMT3169X" in d["models"][0]["name"]
    assert d["models"][0]["container_ext"] == ".cmtp"
    assert d["models"][0]["resolutions"][0] == [1920, 1080]


def test_p5_macro_templates_and_validate() -> None:
    r_tpl = client.get("/api/macros/templates")
    assert r_tpl.status_code == 200
    tpls = r_tpl.json()["templates"]
    assert len(tpls) == 4

    r_ok = client.post("/api/macros/validate", json={"code": tpls[0]["code"]})
    assert r_ok.status_code == 200
    assert r_ok.json().get("ok") is True

    r_bad = client.post("/api/macros/validate", json={"code": "macro_command main()\nSetData(1)"})
    assert r_bad.status_code == 200
    assert r_bad.json().get("ok") is False


def test_p5_png_library_categories_and_path_traversal_guard() -> None:
    r = client.get("/api/assets/library/categories")
    assert r.status_code == 200
    d = r.json()
    assert d["category_count"] >= 1
    assert d["total_pngs"] > 0

    # 正常读取首张 PNG
    first_rel = d["categories"][0]["files"][0]
    r_img = client.get(f"/api/assets/library/file?rel={first_rel}")
    assert r_img.status_code == 200
    assert r_img.headers["content-type"] == "image/png"

    # 拦截路径穿越
    r_bad = client.get("/api/assets/library/file?rel=../../GEMINI.md")
    assert r_bad.status_code == 403


def test_p5_four_fb_blocks_expand_zero_audit_defects() -> None:
    assert len(FB_CATALOG) == 4
    for fb in FB_CATALOG:
        ir = make_empty_ir(title="FB测试", width=1024, height=600)
        expanded = expand_fb_block(fb["id"], name=f"测_{fb['id']}", bit_base="LB300", word_base="LW300", x=100, y=100)
        ir["windows"][0]["widgets"] = expanded["widgets"]
        ir["tags"] = expanded["tags"]
        assert len(expanded["widgets"]) >= 5
        assert len(expanded["tags"]) >= 3
        audit = audit_ir(ir)
        assert audit["ok"] is True, f"{fb['id']} audit failed: {audit}"


def test_p5_new_controls_and_recipe_export(tmp_path: Path) -> None:
    ir = generate_template_ir("tpl_lithium_coater", width=1024, height=600)
    w10 = next(w for w in ir["windows"] if w["id"] == 10)
    w10["widgets"].extend([
        {"id": "p5_bar", "kind": "bar_graph", "rect": [166, 220, 260, 336], "address": "LW130", "props": {"title": "液位棒图"}},
        {"id": "p5_meter", "kind": "meter", "rect": [594, 220, 760, 336], "address": "LW132", "props": {"title": "压力表"}},
    ])
    ir["subsystems"]["recipes"] = [
        {"id": "rcp_1", "name": "标准配方A", "fields": [{"name": "temp", "type": "REAL", "unit": "℃"}], "rows": [{"temp": 180.5}]}
    ]
    r_sub = client.post("/api/export/subsystems", json={"ir": ir, "out_dir": str(tmp_path)})
    assert r_sub.status_code == 200
    assert r_sub.json()["recipes_csv"]["bytes"] > 0
    assert r_sub.json()["macros_json"]["bytes"] > 0
