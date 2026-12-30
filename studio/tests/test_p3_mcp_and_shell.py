# -*- coding: utf-8 -*-
"""P3 端到端测试：标准 stdio MCP Server（8 工具 JSON-RPC）、前端 whmi/2 联动与极简桌面壳。"""
from __future__ import annotations

import json
import pytest
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MCP_SERVER = ROOT / "studio" / "mcp_server" / "server.py"
SHELL_EXE = ROOT / "dist" / "AutoHMI-Open" / "AutoHMI-Open.exe"
COATER = next((ROOT / "demo").rglob("*.cmtp"), None) if (ROOT / "demo").is_dir() else None
FRONTEND = ROOT / "studio" / "frontend"


def _rpc_session(messages: list[dict]) -> list[dict]:
    stdin_data = "\n".join(json.dumps(m, ensure_ascii=False) for m in messages) + "\n"
    proc = subprocess.run(
        [sys.executable, str(MCP_SERVER)],
        input=stdin_data,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )
    assert proc.returncode == 0, f"MCP stderr={proc.stderr}"
    return [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]


def test_p3_mcp_stdio_end_to_end() -> None:
    resps = _rpc_session(
        [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "list_drivers", "arguments": {}}},
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "validate_address", "arguments": {"driver": "siemens_s7_200_smart", "address": "M0.1"}},
            },
        ] + ([{
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {"name": "inspect_project", "arguments": {"path": str(COATER)}},
            }] if COATER and COATER.is_file() else [])
    )
    by_id = {r["id"]: r for r in resps}

    assert by_id[1]["result"]["serverInfo"]["name"] == "weinview-studio-mcp"
    tools = by_id[2]["result"]["tools"]
    assert len(tools) == 16
    assert {t["name"] for t in tools} == {
        "inspect_project",
        "import_whmi2",
        "patch_whmi2",
        "diff_bindings",
        "export_whmi2",
        "validate_address",
        "verify_ebpro",
        "list_drivers",
        "import_plc_tags",
        "kb_query",
        "plc_hmi_cross_check",
        "model_capabilities",
        "build_hmi_from_plc",
        "build_plc_project",
        "build_subsystems_project",
        "validate_macro_plc",
    }

    drivers_payload = json.loads(by_id[3]["result"]["content"][0]["text"])
    assert drivers_payload["ok"] is True and drivers_payload["count"] >= 34

    addr_payload = json.loads(by_id[4]["result"]["content"][0]["text"])
    assert addr_payload["ok"] is True
    assert addr_payload["reg_code"] == 3
    assert addr_payload["ebpro_address_str"] == "01"

    if 5 in by_id:
        insp_payload = json.loads(by_id[5]["result"]["content"][0]["text"])
        assert insp_payload["ok"] is True
        assert insp_payload["business_window_count"] >= 1


def test_p3_desktop_shell_size_and_frontend_wiring() -> None:
    if SHELL_EXE.is_file():
        assert SHELL_EXE.stat().st_size < 50 * 1024 * 1024

    app_js = (FRONTEND / "app.js").read_text(encoding="utf-8")
    assert "whmi/2 保真" in app_js
    assert "btn-export-whmi2" in app_js
    assert "exportPatchedArchive()" in app_js
