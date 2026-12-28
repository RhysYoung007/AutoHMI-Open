# -*- coding: utf-8 -*-
"""P7-G4 单元测试：高保真 .cmtp 工程导入器 + 7 大品牌 PLC 变量语义校验与跨品牌迁移引擎。"""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from studio.backend.app import app
from studio.backend.plc_address_engine import parse_plc_address

ROOT = Path(__file__).resolve().parents[2]
SAMPLE_CMTP = ROOT / "experiments" / "out" / "p7g15_cmt3169x_verify" / "proj_default.cmtp"


def _make_base_ir(device_name: str, widgets: list[dict]) -> dict:
    return {
        "schema_version": "1.0.0",
        "project": {
            "id": "p7g4_test",
            "title": "P7G4 PLC Test",
            "brand": "weintek_ebpro",
            "resolution": {"width": 1024, "height": 600},
            "version_family": "6.10.02",
        },
        "devices": [{"id": "plc_1", "name": device_name, "driver": device_name, "protocol": "plc", "params": {}}],
        "windows": [
            {
                "id": 10,
                "name": "主画面",
                "window_group": "normal",
                "width": 1024,
                "height": 600,
                "widgets": widgets,
            }
        ],
        "subsystems": {},
    }


def test_p7g4_high_fidelity_cmtp_import():
    if not SAMPLE_CMTP.is_file():
        pytest.skip(f"Sample .cmtp not found: {SAMPLE_CMTP}")

    client = TestClient(app)
    r = client.post("/api/import/project", json={"path": str(SAMPLE_CMTP), "brand_id": "weintek_ebpro"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body.get("degraded") is False, f"Unexpected degraded import: {body.get('warnings')}"

    ir = body["ir"]
    user_wins = [w for w in ir.get("windows", []) if w.get("window_group") != "system"]
    assert len(user_wins) >= 1
    assert all(10 <= int(w["id"]) <= 49 for w in user_wins)

    kinds = set()
    for w in user_wins:
        for wg in w.get("widgets", []):
            kinds.add(wg.get("kind"))
            addr = str(wg.get("address") or "")
            assert "{'device'" not in addr, f"Dirty address leaked: {addr!r}"

    # 真实还原多种原生控件，而不是全退化为 rectangle
    expected_any = {"bit_switch", "numeric_display", "alarm_display", "js_object", "operation_log_view", "event_display", "history_data_display"}
    assert kinds & expected_any, f"Expected real widget kinds, got: {sorted(kinds)}"
    assert len(kinds - {"rectangle"}) >= 2, f"Too many rectangles only: {sorted(kinds)}"

    # P7-G5 Layer 5：断言 5 类原生直插控件全部恢复真实非兜底坐标（!= [0, 0, 100, 40]）
    native_by_kind = {wg["kind"]: wg["rect"] for w in user_wins for wg in w.get("widgets", [])}
    for k in ("alarm_display", "js_object", "trend_display", "operation_log_view", "recipe_view"):
        assert k in native_by_kind, f"Missing native widget {k}"
        assert native_by_kind[k] != [0, 0, 100, 40], f"Fallback rect leaked for {k}: {native_by_kind[k]}"

    devices = ir.get("devices") or []
    assert len(devices) >= 1 and any(d.get("name") for d in devices)


def test_p7g4_multi_brand_plc_address_validation_and_doctor():
    client = TestClient(app)

    # 1) 西门子 S7：MW100/MW101 字节重叠 + DB1.DBX0.8 位号越界
    ir_s7 = _make_base_ir(
        "SIEMENS_S7_1200_1500",
        [
            {"id": "w1", "kind": "numeric_display", "rect": [10, 10, 120, 50], "address": "MW100", "device": "SIEMENS_S7_1200_1500", "props": {}},
            {"id": "w2", "kind": "numeric_display", "rect": [140, 10, 260, 50], "address": "MW101", "device": "SIEMENS_S7_1200_1500", "props": {}},
            {"id": "w3", "kind": "bit_lamp", "rect": [280, 10, 360, 50], "address": "DB1.DBX0.8", "device": "SIEMENS_S7_1200_1500", "props": {}},
        ],
    )
    rs = client.post("/api/plc/validate-addresses", json={"ir": ir_s7})
    assert rs.status_code == 200, rs.text
    sb = rs.json()
    assert sb["ok"] is False
    titles_s7 = " | ".join(i["title"] + " " + i.get("detail", "") for i in sb["issues"])
    assert "西门子字节重叠" in titles_s7, titles_s7
    assert "DB1.DBX0.8" in titles_s7 and "0~7" in titles_s7, titles_s7

    # 联动 /api/project/diagnose 也能看到 plc_address 错误
    rd = client.post("/api/project/diagnose", json={"ir": ir_s7})
    assert rd.status_code == 200, rd.text
    diag_titles = " | ".join(i.get("title", "") + " " + i.get("detail", "") for i in rd.json().get("issues", []))
    assert "西门子字节重叠" in diag_titles or "DB1.DBX0.8" in diag_titles, diag_titles

    # 2) 三菱 FX：X8/Y9 八进制非法，X7/X10/D100 通过
    ir_fx = _make_base_ir(
        "MITSUBISHI_FX3U",
        [
            {"id": "fx1", "kind": "bit_lamp", "rect": [10, 10, 80, 50], "address": "X8", "device": "MITSUBISHI_FX3U", "props": {}},
            {"id": "fx2", "kind": "bit_lamp", "rect": [90, 10, 160, 50], "address": "Y9", "device": "MITSUBISHI_FX3U", "props": {}},
            {"id": "fx3", "kind": "bit_lamp", "rect": [170, 10, 240, 50], "address": "X7", "device": "MITSUBISHI_FX3U", "props": {}},
            {"id": "fx4", "kind": "bit_lamp", "rect": [250, 10, 320, 50], "address": "X10", "device": "MITSUBISHI_FX3U", "props": {}},
            {"id": "fx5", "kind": "numeric_display", "rect": [330, 10, 420, 50], "address": "D100", "device": "MITSUBISHI_FX3U", "props": {}},
        ],
    )
    rfx = client.post("/api/plc/validate-addresses", json={"ir": ir_fx}).json()
    assert rfx["ok"] is False
    fx_addrs = {i.get("address") for i in rfx["issues"]}
    assert {"X8", "Y9"}.issubset(fx_addrs), rfx["issues"]
    assert not ({"X7", "X10", "D100"} & fx_addrs), rfx["issues"]
    assert all("八进制" in i.get("detail", "") or "八进制" in i.get("title", "") for i in rfx["issues"])

    # 3) Modbus：1x-1 / 3x-1 只读区绑定写控件禁止写入
    ir_mb = _make_base_ir(
        "MODBUS_RTU_TCP",
        [
            {"id": "mb1", "kind": "bit_switch", "rect": [10, 10, 120, 50], "address": "1x-1", "device": "MODBUS_RTU_TCP", "props": {}},
            {"id": "mb2", "kind": "numeric_input", "rect": [130, 10, 240, 50], "address": "3x-1", "device": "MODBUS_RTU_TCP", "props": {}},
            {"id": "mb3", "kind": "bit_lamp", "rect": [250, 10, 330, 50], "address": "1x-2", "device": "MODBUS_RTU_TCP", "props": {}},
        ],
    )
    rmb = client.post("/api/plc/validate-addresses", json={"ir": ir_mb}).json()
    assert rmb["ok"] is False
    mb_text = " | ".join(i.get("title", "") + " " + i.get("detail", "") for i in rmb["issues"])
    assert "只读" in mb_text and rmb["issue_count"] == 2, rmb["issues"]

    # 4) 欧姆龙 FINS：CIO0.16 越界，CIO0.15 通过
    assert parse_plc_address("CIO0.16", "OMRON_FINS")["ok"] is False
    assert parse_plc_address("CIO0.15", "OMRON_FINS")["ok"] is True

    # 5) CODESYS：纯符号地址识别 symbolic=True 且通过
    cs = parse_plc_address("Application.GVL.Motor1.bRun", "CODESYS")
    assert cs["ok"] is True and cs.get("symbolic") is True


def test_p7g4_cross_brand_migration_s7_and_modbus():
    client = TestClient(app)
    ir_local = _make_base_ir(
        "Local HMI",
        [
            {"id": "l1", "kind": "bit_switch", "rect": [10, 10, 120, 50], "address": "LB100", "device": "Local HMI", "props": {}},
            {"id": "l2", "kind": "numeric_input", "rect": [130, 10, 250, 50], "address": "LW100", "device": "Local HMI", "props": {}},
        ],
    )

    # 迁移到西门子 S7-1200/1500
    r_s7 = client.post("/api/plc/migrate", json={"ir": ir_local, "target_driver": "SIEMENS_S7_1200_1500"})
    assert r_s7.status_code == 200, r_s7.text
    b_s7 = r_s7.json()
    assert b_s7["ok"] is True and b_s7["migrated_count"] >= 2
    s7_addrs = {m["old_address"]: m["new_address"] for m in b_s7["mappings"]}
    assert s7_addrs["LB100"] == "M0.0"
    assert s7_addrs["LW100"] == "DB1.DBW0"
    v_s7 = client.post("/api/plc/validate-addresses", json={"ir": b_s7["ir"]}).json()
    assert v_s7["ok"] is True, v_s7["issues"]

    # 迁移到 Modbus RTU/TCP
    r_mb = client.post("/api/plc/migrate", json={"ir": ir_local, "target_driver": "MODBUS_RTU_TCP"})
    assert r_mb.status_code == 200, r_mb.text
    b_mb = r_mb.json()
    assert b_mb["ok"] is True and b_mb["migrated_count"] >= 2
    mb_addrs = {m["old_address"]: m["new_address"] for m in b_mb["mappings"]}
    assert mb_addrs["LB100"] == "0x-1"
    assert mb_addrs["LW100"] == "4x-1"
    v_mb = client.post("/api/plc/validate-addresses", json={"ir": b_mb["ir"]}).json()
    assert v_mb["ok"] is True, v_mb["issues"]
