# -*- coding: utf-8 -*-
"""P6 端到端测试：零硬件交互联调台 API、默认 cMT3169X 出厂点检报告与前端 DOM 契约。"""
from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio.backend.app import app

FRONTEND = ROOT / "studio" / "frontend"


def test_p6_commissioning_report_default_cmt3169x() -> None:
    client = TestClient(app)
    macro = """
macro_command main()
unsigned short v0
bool alarm_bit
GetData(v0, "PLC", 3x, 1, 1)
if v0 > 3000 then
  alarm_bit = true
else
  alarm_bit = false
end if
SetData(alarm_bit, "Local HMI", LB, 1, 1)
end macro_command
"""
    r = client.post(
        "/api/commissioning/report",
        json={
            "ir": {
                "project": {"model": "cMT3169X", "model_id": 158, "resolution": {"width": 1920, "height": 1080}},
                "windows": [],
                "subsystems": {"macros": []},
            },
            "macro_source": macro,
            "scenarios": [
                {"name": "正常电压", "inputs": {0: 2400}, "expect_inputs": {0: 2400}, "expect_local": {"LB1": 0}},
                {"name": "超压报警", "inputs": {0: 3500}, "expect_inputs": {0: 3500}, "expect_local": {"LB1": 1}},
            ],
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["model_check"]["model_id"] == 158
    assert body["model_check"]["is_default_cmt3169x"] is True
    assert body["model_check"]["resolution"] == "1920x1080"
    assert body["commissioning"]["passed"] == 2
    assert body["race_audit"]["ok"] is True
    assert "出厂点检报告" in body["markdown"]


def test_p6_frontend_commissioning_drawer_zero_cdn() -> None:
    html = (FRONTEND / "index.html").read_text(encoding="utf-8")
    js = (FRONTEND / "app.js").read_text(encoding="utf-8")
    for needle in (
        'id="btn-open-commissioning"',
        'id="commissioning-drawer"',
        'id="btn-vplc-start"',
        'id="btn-vplc-stop"',
        'id="btn-comm-run-macro"',
        'id="btn-comm-factory-check"',
        "cMT3169X",
    ):
        assert needle in html, f"缺少 P6 DOM: {needle}"
    assert "/api/commissioning/report" in js
    assert "/api/virtual-plc/start" in js
    assert "http://" not in html and "https://" not in html
    assert "http://" not in js and "https://" not in js
