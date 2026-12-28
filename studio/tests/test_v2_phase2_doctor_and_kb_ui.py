# -*- coding: utf-8 -*-
"""V2-Phase2 单测：统一体检 doctor_service、knowledge 路由、MCP kb_query/cross-check 与前端抽屉。"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]


def test_doctor_service_and_knowledge_routes() -> None:
    from studio.backend.app import app

    client = TestClient(app)

    r_kb = client.get("/api/kb/query", params={"q": "cMT3169X", "limit": 3})
    assert r_kb.status_code == 200
    d_kb = r_kb.json()
    assert d_kb["ok"] is True and len(d_kb["hits"]) >= 1

    r_doc = client.post(
        "/api/project/doctor",
        json={
            "ir": {
                "project": {"model": "cMT3169X", "model_id": 158, "resolution": {"width": 1920, "height": 1080}},
                "windows": [
                    {
                        "id": 10,
                        "widgets": [
                            {"id": "w1", "kind": "bit_switch", "rect": [10, 10, 120, 60], "binding": {"address": "LB0"}, "props": {}},
                        ],
                    }
                ],
                "subsystems": {
                    "devices": [{"name": "S7_1500", "driver_id": 535}],
                    "tags": [{"tag_name": "Start"}],
                    "operation_log": {"enabled": True},
                },
            }
        },
    )
    assert r_doc.status_code == 200
    d_doc = r_doc.json()
    assert "defects" in d_doc and "advisories" in d_doc
    # 西门子带按钮不再常亮报错（应归入 advisories，不应在 defects）
    assert not any(x["code"] == "FAQ-SIEMENS-001" for x in d_doc["defects"])
    assert any(x["code"] == "FAQ-SIEMENS-001" for x in d_doc["advisories"])


def test_mcp_kb_query_tool() -> None:
    msgs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "kb_query", "arguments": {"query": "cMT3169X", "limit": 2}}},
    ]
    proc = subprocess.run(
        [sys.executable, str(ROOT / "studio" / "mcp_server" / "server.py")],
        input="\n".join(json.dumps(m) for m in msgs) + "\n",
        text=True,
        encoding="utf-8",
        capture_output=True,
        timeout=20,
        check=True,
    )
    by_id = {r["id"]: r for r in (json.loads(ln) for ln in proc.stdout.splitlines() if ln.strip())}
    payload = json.loads(by_id[2]["result"]["content"][0]["text"])
    assert payload["ok"] is True and len(payload["hits"]) >= 1


def test_frontend_kb_drawer_and_zero_cdn() -> None:
    html = (ROOT / "studio" / "frontend" / "index.html").read_text(encoding="utf-8")
    js = (ROOT / "studio" / "frontend" / "app.js").read_text(encoding="utf-8")
    assert 'id="btn-open-kb"' in html
    assert 'id="kb-drawer"' in html
    assert 'id="btn-kb-search"' in html
    assert 'id="btn-kb-run-doctor"' in html
    assert 'id="btn-kb-cross-check"' in html
    assert "wb-drawer-hd" not in html and "wb-drawer-bd" not in html
    assert "/api/kb/query" in js
    assert "/api/kb/doc" in js
    assert "/api/kb/recall" in js
    assert "/api/project/doctor" in js
    assert "/api/project/cross-check" in js
