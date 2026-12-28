# -*- coding: utf-8 -*-
"""P7-G6 单元测试：系统保留区防撞墙、跨端字体溢出、4 大工具箱后端联调、双孪生视觉对拍与实机 TK8072iP.emtp 导入。"""
from __future__ import annotations

import glob
import os
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from studio.backend.app import app
from studio.backend.template_catalog import generate_template_ir
from studio.tests.visual_diff import compare_canvas_vs_sim

ROOT = Path(__file__).resolve().parents[2]


def test_p7g6_system_tag_reserved_guard():
    client = TestClient(app)
    ir = generate_template_ir("tpl_lithium_coater", width=1024, height=600)
    win10 = next(w for w in ir["windows"] if w["id"] == 10)
    # 注入写控件与只读控件分别命中官方系统保留区（LW9010 / LB11958）
    win10["widgets"].append(
        {"id": "sys_w", "kind": "numeric_input", "rect": [20, 20, 140, 60], "address": "LW9010", "props": {}}
    )
    win10["widgets"].append(
        {"id": "sys_r", "kind": "bit_lamp", "rect": [160, 20, 240, 60], "address": "LB11958", "props": {}}
    )
    r = client.post("/api/project/diagnose", json={"ir": ir})
    assert r.status_code == 200, r.text
    issues = [i for i in r.json().get("issues", []) if i.get("category") == "system_tag_reserved"]
    by_id = {i.get("widget_id"): i for i in issues}
    assert "sys_w" in by_id and by_id["sys_w"]["severity"] == "error", issues
    assert "sys_r" in by_id and by_id["sys_r"]["severity"] == "warn", issues


def test_p7g6_text_overflow_font_safety_margin():
    client = TestClient(app)
    ir = generate_template_ir("tpl_lithium_coater", width=1024, height=600)
    win10 = next(w for w in ir["windows"] if w["id"] == 10)
    win10["widgets"].append(
        {
            "id": "tiny_btn",
            "kind": "bit_switch",
            "rect": [40, 40, 88, 72],
            "address": "LB350",
            "props": {"off_text": "这是一段非常非常长的按钮文本", "font_size": 16},
        }
    )
    r = client.post("/api/project/diagnose", json={"ir": ir})
    assert r.status_code == 200, r.text
    hits = [i for i in r.json().get("issues", []) if i.get("category") == "text_overflow" and i.get("widget_id") == "tiny_btn"]
    assert hits and hits[0]["severity"] == "warn"


def test_p7g6_toolbox_four_backends_integration():
    client = TestClient(app)
    base_ir = generate_template_ir("tpl_lithium_coater", width=1024, height=600)

    # ① 一键换 PLC 品牌
    r_mig = client.post("/api/plc/migrate", json={"ir": base_ir, "target_driver": "SIEMENS_S7_1200_1500"})
    assert r_mig.status_code == 200 and r_mig.json()["ok"] is True
    assert r_mig.json()["migrated_count"] >= 2

    # ② 带地址偏移克隆窗口
    r_cl = client.post(
        "/api/windows/clone-batch",
        json={"ir": base_ir, "source_window_id": 10, "count": 2, "title_pattern": "工位_{i}", "bit_step": 10, "word_step": 10},
    )
    assert r_cl.status_code == 200, r_cl.text
    before_cnt = len(base_ir["windows"])
    after_cnt = len(r_cl.json()["ir"]["windows"])
    assert after_cnt == before_cnt + 2

    # ③ 批量地址/主题重构
    r_rp = client.post(
        "/api/refactor/preview",
        json={"ir": base_ir, "mode": "replace_address", "scope": "all_windows", "params": {"find": "LW10", "replace": "LW20"}},
    )
    assert r_rp.status_code == 200, r_rp.text
    r_ra = client.post(
        "/api/refactor/apply",
        json={"ir": base_ir, "mode": "batch_style", "scope": "all_windows", "params": {"theme_id": "industrial_dark"}},
    )
    assert r_ra.status_code == 200, r_ra.text

    # ④ 工控功能块目录与展开
    r_fbc = client.get("/api/fb/catalog")
    assert r_fbc.status_code == 200
    blocks = r_fbc.json().get("blocks") or []
    assert len(blocks) >= 1
    r_fbe = client.post(
        "/api/fb/expand",
        json={"fb_id": blocks[0]["id"], "name": "demo_fb", "bit_base": "LB300", "word_base": "LW300", "x": 60, "y": 80},
    )
    assert r_fbe.status_code == 200, r_fbe.text
    assert len(r_fbe.json().get("widgets") or []) >= 1


def test_p7g6_compare_canvas_vs_sim(tmp_path: Path):
    c_png = tmp_path / "c.png"
    s_png = tmp_path / "s.png"
    diff_png = tmp_path / "side_diff.png"
    arr = np.full((128, 128, 3), 245, dtype=np.uint8)
    arr[20:100, 20:100] = [0, 91, 172]
    Image.fromarray(arr).save(c_png)
    arr2 = arr.copy()
    arr2[20:100, 20:100] = [10, 116, 218]
    Image.fromarray(arr2).save(s_png)

    res = compare_canvas_vs_sim(c_png, s_png, diff_png)
    assert 0.0 <= res["ssim"] <= 1.0
    assert 0.0 <= res["edge_corr"] <= 1.0
    assert diff_png.is_file()
    with Image.open(diff_png) as im:
        assert im.size == (384, 128)


def test_p7g6_real_tk8072ip_emtp_high_fidelity_import():
    hits = glob.glob(str(ROOT / "demo" / "*TK8072iP*.emtp"))
    if not hits:
        pytest.skip("Real TK8072iP.emtp sample not present in demo/")
    client = TestClient(app)
    r = client.post("/api/import/project", json={"path": os.path.abspath(hits[0]), "brand_id": "weintek_ebpro"})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["degraded"] is False, f"Expected non-degraded TK8072iP.emtp import, got warnings={b.get('warnings')}"
    user_wins = [w for w in b["ir"]["windows"] if w.get("window_group") != "system"]
    assert len(user_wins) >= 10
    total_w = sum(len(w.get("widgets") or []) for w in user_wins)
    assert total_w >= 100
    for w in user_wins:
        for wg in w.get("widgets") or []:
            assert "{'device'" not in str(wg.get("address") or "")


def test_p7g6_frontend_topbar_and_toolbox_wired():
    html = (ROOT / "studio" / "frontend" / "index.html").read_text(encoding="utf-8")
    assert 'id="btn-topbar-import"' in html
    assert 'id="btn-open-toolbox"' in html
    assert (ROOT / "studio" / "frontend" / "app.js").is_file()
    for p in (ROOT / "studio" / "frontend").glob("*.js"):
        txt = p.read_text(encoding="utf-8")
        assert "http://" not in txt and "https://" not in txt, f"External link found in {p.name}"
