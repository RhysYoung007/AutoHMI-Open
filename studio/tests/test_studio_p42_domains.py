# -*- coding: utf-8 -*-
"""P4-2 单测：pt=29/30 坐标精确归位 + 非可视 pt=26 隐藏 + 7 大高级域/跨页反查/CSV 契约。"""
from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from studio.backend.app import app

ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIR = ROOT / "studio" / "frontend"
COAT = ROOT / "demo/锂电行业涂布机-UI模板/锂电行业涂布机-UI模板/锂电行业涂布机-UI模板/锂电行业涂布机.cmtp"
EP_300 = ROOT / "research_refs/botu_doc/data/export_probe/export_probe_c1024_eb6.10.02.300.cmtp"
HAS_AES_KEY = bool(os.environ.get("WEINVIEW_CMTP_AES_KEY"))


def test_p42_frontend_domains_drawer_csv_zero_cdn() -> None:
    html = (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")
    css = (FRONTEND_DIR / "styles.css").read_text(encoding="utf-8")
    js = (FRONTEND_DIR / "app.js").read_text(encoding="utf-8")

    for needle in (
        'id="btn-open-changes"',
        'id="changes-drawer"',
        'id="changes-drawer-body"',
    ):
        assert needle in html, f"缺少 P4-2 HTML 契约: {needle}"

    for js_needle in (
        "findAddressAcrossProject",
        "jumpToWindowControl",
        "downloadCsv",
        "undoChange",
        "hmi-nav-rail",
        "isNonVisualObject",
        "symbolic_tags.csv",
        "control_bindings.csv",
        "alarms.csv",
        "datalogs.csv",
        "recipes.csv",
    ):
        assert js_needle in js, f"缺少 P4-2 JS 契约: {js_needle}"

    for txt, name in ((html, "index.html"), (css, "styles.css"), (js, "app.js")):
        assert "http://" not in txt and "https://" not in txt, f"{name} 不得含外链"


@pytest.mark.skipif(not (HAS_AES_KEY and COAT.exists()), reason="缺少 AES 密钥或涂布机样本")
def test_p42_coating_pt29_pt30_exact_rects_and_hidden_triggers() -> None:
    client = TestClient(app)
    r = client.post("/api/archive/import-path", json={"path": str(COAT)})
    assert r.status_code == 200, r.text
    w11 = next(w for w in r.json()["scene"]["windows"] if w["id"] == 11)
    objs = {o["id"]: o for o in w11["objects"]}

    # 3x2 左侧白卡数值框对齐（绝无阶梯斜排）
    assert (objs["w11_obj4"]["x"], objs["w11_obj4"]["y"]) == (147, 118)
    assert (objs["w11_obj6"]["x"], objs["w11_obj6"]["y"]) == (305, 118)
    assert (objs["w11_obj13"]["x"], objs["w11_obj13"]["y"]) == (147, 238)
    assert (objs["w11_obj17"]["x"], objs["w11_obj17"]["y"]) == (305, 238)
    assert (objs["w11_obj23"]["x"], objs["w11_obj23"]["y"]) == (147, 358)
    assert (objs["w11_obj25"]["x"], objs["w11_obj25"]["y"]) == (305, 358)

    # 实测数据表 4 个输入框精准对齐
    assert (objs["w11_obj36"]["x"], objs["w11_obj36"]["y"]) == (221, 512)
    assert (objs["w11_obj37"]["x"], objs["w11_obj37"]["y"]) == (221, 548)
    assert (objs["w11_obj38"]["x"], objs["w11_obj38"]["y"]) == (290, 512)
    assert (objs["w11_obj39"]["x"], objs["w11_obj39"]["y"]) == (291, 548)

    # 非可视 pt=26 "初始值设定" 不得形成伪纵向蓝条
    for oid in ("w11_obj94", "w11_obj95", "w11_obj96", "w11_obj97", "w11_obj98"):
        o = objs[oid]
        assert o.get("hidden") is True
        assert o["w"] == 0 and o["h"] == 0

    # W10 左侧栏底图存在
    w10 = next(w for w in r.json()["scene"]["windows"] if w["id"] == 10)
    assert any(o["x"] == 0 and o["y"] == 64 and o["w"] == 128 and o["h"] == 536 for o in w10["objects"])


@pytest.mark.skipif(not (HAS_AES_KEY and EP_300.exists()), reason="缺少 AES 密钥或 export_probe 样本")
def test_p42_export_probe_advanced_domains_api() -> None:
    client = TestClient(app)
    r = client.post("/api/archive/import-path", json={"path": str(EP_300)})
    assert r.status_code == 200, r.text
    sc = r.json()["scene"]
    assert len(sc["symbolic_tags"]) == 57
    assert len(sc["alarms"]) == 3
    assert len(sc["macros"]) == 2
    assert len(sc["datalogs"]) == 1
    assert len(sc["recipes"]) == 1
