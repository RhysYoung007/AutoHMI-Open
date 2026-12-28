# -*- coding: utf-8 -*-
"""P7-G3 单元测试：HMI 工控体检医生、寄存器端子排热力图与一键自愈引擎。"""
from __future__ import annotations

import copy
from pathlib import Path

from fastapi.testclient import TestClient

from studio.backend.app import app

ROOT = Path(__file__).resolve().parents[2]


def _make_sick_ir() -> dict:
    return {
        "schema": "hmi.canonical_ir.v1",
        "project": {
            "id": "p7g3_sick",
            "title": "P7G3体检测试",
            "model": "cMT3169X",
            "model_id": 158,
            "resolution": {"width": 1024, "height": 600},
        },
        "windows": [
            {
                "id": 10,
                "title": "主控",
                "window_group": "normal",
                "width": 1024,
                "height": 600,
                "widgets": [
                    # 双写撞车 LW100
                    {"id": "w_wr1", "kind": "word_set", "rect": [20, 20, 140, 68], "address": "LW100", "props": {"label": "主轴启动"}},
                    {"id": "w_wr2", "kind": "numeric_input", "rect": [160, 20, 280, 68], "address": "LW100", "props": {"label": "设定值"}},
                    # 32-bit Float 占用 LW200..LW201，跨字踩踏 LW201
                    {"id": "w_f32", "kind": "numeric_display", "rect": [20, 100, 180, 150], "address": "LW200", "props": {"data_type": "32-bit Float"}},
                    {"id": "w_hit", "kind": "numeric_display", "rect": [200, 100, 340, 150], "address": "LW201", "props": {"data_type": "16-bit"}},
                    # 坐标越界
                    {"id": "w_oob", "kind": "bit_switch", "rect": [960, 560, 1180, 650], "address": "LB10", "props": {"label": "急停"}},
                    # OV_0 但未开全局操作记录开关
                    {"id": "w_ov0", "kind": "operation_log_view", "rect": [20, 300, 500, 540], "props": {}},
                ],
            }
        ],
        "subsystems": {
            "strings": [],
            "operation_log": {"enabled": False},
        },
    }


def test_p7g3_diagnose_detects_all_five_issues():
    client = TestClient(app)
    ir = _make_sick_ir()
    r = client.post("/api/project/diagnose", json={"ir": ir})
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert 0 <= body["score"] < 100
    issues = body["issues"]
    blob = " | ".join(f"{i['category']}:{i['title']}:{i['detail']}" for i in issues)

    # 双写撞车 LW100
    assert "LW100" in blob and ("撞车" in blob or "冲突" in blob or "双写" in blob or "多写" in blob)
    # 32-bit 跨字踩踏 LW200/LW201
    assert "LW201" in blob and ("踩踏" in blob or "32-bit" in blob or "跨字" in blob or "冲突" in blob)
    # 坐标越界
    assert any(i["category"] == "bounds" and i["widget_id"] == "w_oob" for i in issues)
    # 硬编码中文未绑 2D 文字库
    assert any(i["category"] == "multilang" for i in issues)
    # OV_0 但未开全局操作记录开关
    assert any(i["category"] == "oplog" and i["severity"] == "error" for i in issues)


def test_p7g3_register_map_stats_and_next_free_aligned():
    client = TestClient(app)
    ir = _make_sick_ir()
    r = client.post("/api/project/diagnose", json={"ir": ir})
    assert r.status_code == 200
    rmap = r.json()["register_map"]
    assert "LW" in rmap and "LB" in rmap
    assert rmap["LW"]["used_count"] >= 3
    assert rmap["LW"]["conflict_count"] >= 1
    assert rmap["LB"]["used_count"] >= 1
    assert rmap["LW"].get("next_free_aligned")
    assert rmap["LB"].get("next_free_aligned")


def test_p7g3_auto_heal_improves_score_and_fixes_ir():
    client = TestClient(app)
    ir = _make_sick_ir()
    r = client.post("/api/project/auto-heal", json={"ir": ir})
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["fixed_count"] >= 3
    assert body["after_score"] > body["before_score"]

    healed = body["ir"]
    assert healed["subsystems"]["operation_log"]["enabled"] is True

    win10 = healed["windows"][0]
    by_id = {w["id"]: w for w in win10["widgets"]}
    x1, y1, x2, y2 = by_id["w_oob"]["rect"]
    assert 0 <= x1 < x2 <= 1024 and 0 <= y1 < y2 <= 600

    # 硬编码中文按钮已自动绑定 use_label_lib=True 且生成含 en_US 的 2D 词条
    wr1 = by_id["w_wr1"]
    assert wr1["props"].get("use_label_lib") is True
    lkey = str(wr1["props"].get("label_key") or "")
    assert lkey
    lkey_clean = lkey[9:] if lkey.startswith("String://") else lkey
    strings = healed["subsystems"]["strings"]
    matched = [s for s in strings if s.get("key") == lkey_clean]
    assert len(matched) == 1 and bool(str(matched[0].get("en_US") or "").strip())


def test_p7g3_auto_heal_is_pure_no_input_mutation():
    client = TestClient(app)
    ir = _make_sick_ir()
    snap = copy.deepcopy(ir)
    r = client.post("/api/project/auto-heal", json={"ir": ir})
    assert r.status_code == 200
    assert ir == snap
    # 同时确认零外链 CDN
    fe_dir = ROOT / "studio" / "frontend"
    hits = [
        str(p.relative_to(ROOT))
        for p in fe_dir.rglob("*")
        if p.is_file() and p.suffix.lower() in {".html", ".js", ".css"} and "node_modules" not in p.parts
        and ("http://" in p.read_text(encoding="utf-8", errors="ignore") or "https://" in p.read_text(encoding="utf-8", errors="ignore"))
    ]
    assert hits == []
