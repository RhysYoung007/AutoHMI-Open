# -*- coding: utf-8 -*-
"""Stage 2.2 (P2) 全套离线单元测试 + 零 CDN 校验。"""
from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

from studio.backend.app import app
from studio.backend.plugins.weintek_ebpro import _map_ir_to_superebpro_spec
from studio.backend.template_catalog import DEVICE_TEMPLATES, generate_template_ir

ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIR = ROOT / "studio" / "frontend"
DEMO_COATING = (
    ROOT
    / "demo"
    / "锂电行业涂布机-UI模板"
    / "锂电行业涂布机-UI模板"
    / "锂电行业涂布机-UI模板"
    / "锂电行业涂布机.cmtp"
)

client = TestClient(app)


def test_p2_project_upload_isolation_and_sha256() -> None:
    assert DEMO_COATING.is_file()
    raw = DEMO_COATING.read_bytes()
    r = client.post(
        "/api/import/project-upload",
        files={"file": ("coating_upload.cmtp", raw, "application/octet-stream")},
    )
    assert r.status_code == 200
    d = r.json()
    assert d["degraded"] is False
    assert len(d["sha256"]) == 64
    assert Path(d["isolated_path"]).is_file()
    assert "studio_imports" in d["isolated_path"]
    assert d["ir"]["schema"] == "studio.hmi_ir.v1"


def test_p2_fs_browse_shortcuts_and_demo() -> None:
    r = client.get("/api/fs/browse")
    assert r.status_code == 200
    d = r.json()
    assert len(d["shortcuts"]) >= 2
    assert len(d["dirs"]) >= 6  # demo/ 下至少 6 大行业目录


def test_p2_project_save_list_reload() -> None:
    ir = generate_template_ir("tpl_temp_oven", project_name="烘箱测试存档", width=1024, height=600, theme_id="weintek_blue")
    ir["project"]["id"] = "pytest_p2_save_check"
    r_save = client.post("/api/projects/save", json={"ir": ir})
    assert r_save.status_code == 200
    assert r_save.json()["ok"] is True

    r_list = client.get("/api/projects")
    assert r_list.status_code == 200
    ids = [p["project_id"] for p in r_list.json()["projects"]]
    assert "pytest_p2_save_check" in ids

    r_get = client.get("/api/projects/pytest_p2_save_check")
    assert r_get.status_code == 200
    assert r_get.json()["ir"]["project"]["title"] == "烘箱测试存档"


def test_p2_twelve_templates_six_pages_zero_audit_defects() -> None:
    r = client.get("/api/templates/devices")
    assert r.status_code == 200
    assert r.json()["count"] >= 12
    assert len(DEVICE_TEMPLATES) >= 12

    for tpl in DEVICE_TEMPLATES:
        res = client.post(
            "/api/templates/generate",
            json={
                "template_id": tpl["id"],
                "width": 1024,
                "height": 600,
                "nav_layout": "left",
                "theme_id": "weintek_blue",
            },
        )
        assert res.status_code == 200
        d = res.json()
        normal_wins = [w for w in d["ir"]["windows"] if w.get("window_group", "normal") == "normal"]
        assert len(normal_wins) == 6
        assert d["audit"]["ok"] is True, f"{tpl['id']} audit failed: {d['audit']}"


def test_p2_high_contrast_background_and_text_export() -> None:
    light_ir = generate_template_ir("tpl_lithium_coater", theme_id="weintek_blue", width=1024, height=600)
    spec_light, _ = _map_ir_to_superebpro_spec(light_ir)
    assert spec_light["pages"][0]["background"] == "#F3F6FA"
    # 浅底页面上的标题文字为深蓝顶栏白字，参数页标签为深色 #0F172A
    param_page = next(p for p in spec_light["pages"] if p["id"] == 12)
    lbl = next(o for o in param_page["objects"] if o["id"] == "param_lbl_0")
    assert lbl["text_color"] == "#0F172A"

    dark_ir = generate_template_ir("tpl_lithium_coater", theme_id="dark_screen", width=1024, height=600)
    spec_dark, _ = _map_ir_to_superebpro_spec(dark_ir)
    assert spec_dark["pages"][0]["background"] == "#0F172A"
    param_page_d = next(p for p in spec_dark["pages"] if p["id"] == 12)
    lbl_d = next(o for o in param_page_d["objects"] if o["id"] == "param_lbl_0")
    assert lbl_d["text_color"] == "#F8FAFC"


def test_p2_assets_library_index() -> None:
    r = client.get("/api/assets/library")
    assert r.status_code == 200
    d = r.json()
    assert d["category_count"] > 0
    assert d["total_asset_files"] > 0
    assert d["driver_count"] > 0


def test_p2_frontend_zero_cdn_links() -> None:
    hits: list[str] = []
    for ext in ("*.html", "*.css", "*.js"):
        for p in FRONTEND_DIR.glob(ext):
            text = p.read_text(encoding="utf-8")
            for m in re.finditer(r"https?://", text, flags=re.IGNORECASE):
                hits.append(f"{p.name}: {m.group(0)}")
    assert hits == [], f"发现禁止的外部 CDN 链接: {hits}"
