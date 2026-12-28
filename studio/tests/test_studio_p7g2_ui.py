# -*- coding: utf-8 -*-
"""P7-G2 威纶通蓝白橙旗舰工作台 UI 契约、0 CDN 与后端联动回归测试。"""
from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

from studio.backend.app import app

REPO_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIR = REPO_ROOT / "studio" / "frontend"

CDN_RE = re.compile(r"https?://(?:cdn\.|unpkg\.com|cdnjs\.|fonts\.googleapis\.com)", re.I)


def test_p7g2_frontend_files_and_zero_cdn():
    expected = [
        "index.html",
        "styles.css",
        "app.js",
        "v45_ide_ux.js",
    ]
    for name in expected:
        p = FRONTEND_DIR / name
        assert p.exists(), f"Missing frontend file: {name}"
        text = p.read_text(encoding="utf-8")
        assert not CDN_RE.search(text), f"External CDN URL forbidden in {name}"


def test_p7g2_weintek_blue_white_orange_tokens_and_dom():
    """P4-1 已升级为清透白蓝伯途化工作台，同步更新旧 DOM 契约至新主干。"""
    css = (FRONTEND_DIR / "styles.css").read_text(encoding="utf-8")
    for token in ("#1668DC", "--bg-app", "--bg-panel", ".wb-topbar", ".wb-tabs", ".insp-card"):
        assert token in css, f"Missing P4-1 CSS token/rule: {token}"

    html = (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")
    for dom_id in (
        "btn-topbar-import",
        "btn-tryrun-toggle",
        "domain-tabs",
        "win-list",
        "canvas-stage",
        "layer-underlay",
        "layer-objects",
        "inspector-body",
        "app.js",
    ):
        assert dom_id in html, f"Missing P4-1 DOM element/script: {dom_id}"


def test_p7g2_backend_api_integrations():
    client = TestClient(app)

    r_env = client.get("/api/env/ebpro")
    assert r_env.status_code == 200
    assert isinstance(r_env.json(), dict)

    r_tr = client.post("/api/labels/auto-translate", json={"items": ["急停", "主轴启动"], "max_chars": 12})
    assert r_tr.status_code == 200
    body_tr = r_tr.json()
    items = body_tr.get("items") or body_tr.get("results") or []
    assert len(items) == 2

    sample_ir = {
        "project": {"name": "P7G2_UI_Test", "model": "cMT3169X", "model_id": 158, "width": 1920, "height": 1080},
        "windows": [
            {
                "id": 10,
                "title": "主控",
                "window_group": "normal",
                "widgets": [
                    {"id": "w1", "kind": "numeric_display", "rect": [10, 10, 120, 50], "address": "LW100", "props": {"label": "温度"}}
                ],
            }
        ],
        "subsystems": {},
    }
    r_xref = client.post("/api/project/address-uses", json={"ir": sample_ir, "address": "LW100"})
    assert r_xref.status_code == 200

    cmtp_sample = Path(__file__).resolve().parents[2] / "assets" / "templates" / "template_1920x1080.cmtp"
    r_ab = client.post("/api/project/as-built", json={"cmtp_path": str(cmtp_sample), "ir": sample_ir})
    assert r_ab.status_code == 200


def test_p7g21_as_built_live_ir_and_address_uses():
    client = TestClient(app)
    sample_ir = {
        "project": {"name": "P7G21_LiveIR", "model": "cMT3169X", "model_id": 158, "width": 1920, "height": 1080},
        "windows": [
            {
                "id": 10,
                "title": "主控",
                "window_group": "normal",
                "widgets": [
                    {"id": "w_num", "kind": "numeric_display", "rect": [20, 20, 180, 68], "address": "LW100", "props": {"label": "温度"}}
                ],
            }
        ],
        "subsystems": {},
    }
    r_ab = client.post("/api/project/as-built", json={"ir": sample_ir})
    assert r_ab.status_code == 200
    body = r_ab.json()
    assert body.get("ok") is True
    assert body.get("source") == "live_ir"
    xlsx_info = body.get("xlsx") or {}
    assert xlsx_info.get("ok") is True
    xlsx_path = Path(xlsx_info["xlsx_path"])
    assert xlsx_path.name == "as_built_latest.xlsx"
    assert xlsx_path.is_file() and xlsx_path.stat().st_size > 0

    r_uses = client.post("/api/project/address-uses", json={"ir": sample_ir, "address": "LW100"})
    assert r_uses.status_code == 200
    uses_body = r_uses.json()
    assert isinstance(uses_body.get("hits"), list) and len(uses_body["hits"]) >= 1


def test_p7g22_system_windows_fidelity_and_centering():
    from studio.backend.ir_schema import normalize_ir
    from studio.backend.template_catalog import generate_template_ir

    ir = normalize_ir(generate_template_ir("lithium_coater", width=1920, height=1080))
    sys_wins = {int(w["id"]): w for w in ir["windows"] if w.get("window_group") == "system"}
    assert len(sys_wins) == 44

    # (1) 遍历全部 44 个系统窗口的全部控件：不得包含 "{'device'"，bit_switch.off_text 不得为 "KEY"
    for wid, w in sys_wins.items():
        for wg in w.get("widgets") or []:
            props = wg.get("props") or {}
            addr = str(wg.get("address") or "")
            off_txt = str(props.get("off_text") or "")
            txt = str(props.get("text") or "")
            assert "{'device'" not in addr, f"Win {wid} {wg.get('id')} address 含原始 dict: {addr}"
            assert "{'device'" not in off_txt, f"Win {wid} {wg.get('id')} off_text 含原始 dict: {off_txt}"
            assert "{'device'" not in txt, f"Win {wid} {wg.get('id')} text 含原始 dict: {txt}"
            if wg.get("kind") == "bit_switch":
                assert off_txt != "KEY", f"Win {wid} {wg.get('id')} bit_switch.off_text 仍为占位符 KEY"

    # (2) Win 5 (Device Response) 精确居中于 1920×1080
    w5 = sys_wins[5]
    assert w5["width"] == 320
    assert w5["height"] == 100
    assert w5["start_x"] == 800
    assert w5["start_y"] == 490

    # (3) Win 53 (Keypad 4 - Integer) 控件数 >= 20 且居中弹窗尺寸
    w53 = sys_wins[53]
    assert len(w53.get("widgets") or []) >= 20
    assert w53["width"] < 1024
    assert w53["height"] < 600
    assert w53["start_x"] > 0
    assert w53["start_y"] > 0

    # (4) Win 4 (Common Window) 与 Win 80 (Screen Saver) 保持全屏 1920×1080
    for full_id in (4, 80):
        wf = sys_wins[full_id]
        assert wf["width"] == 1920 and wf["height"] == 1080, f"Win {full_id} 未保持全屏: {wf['width']}x{wf['height']}"
