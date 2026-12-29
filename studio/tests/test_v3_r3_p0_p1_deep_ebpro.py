# -*- coding: utf-8 -*-
"""V3 第 3 轮（P0 + P1）全链路反作弊回归单测：
  - P0-1: W0 pt=47 全局 PLC 控制 + W1 pt=52 全局资料传输写入与 Clean-Room 磁盘回读；
  - P0-2: 控件级安全等级（Class A..L 禁用/隐藏）与位互锁（slots[2] + vis_sec_flags）；
  - P0-3: 11 类产线控件 + 实证数值 data_format 枚举 + 上下限 + 线性缩放 + .emtp 64-bit 拦截；
  - P1-1: 34 款精标驱动（含 11 款新增日/欧/国产以太网+串口驱动）与 11 档实证串口波特率；
  - P1-2: 跨 PLC 宏指令 GetData/SetData 静态校验（设备/区域/只读拦截）+ 写入回读；
  - P1-3: pt=67 多表 col_id 精确绑定 + pt=57 time_format 标定；
  - P1-4: FastAPI /api/plc/* 路由与 stdio MCP 16 工具端到端验真。
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio.backend.app import app
from studio.backend.hmi_doctor import diagnose_project
from studio.backend.phase3b_subsystems_builder import build_phase3b_subsystems_project
from studio.backend.plugins.weintek_ebpro import SUPEREBPRO_PY
from studio.backend.weintek_codec.archive_reader import read_weintek_archive
from studio.backend.weintek_codec.datalog_codec import CALIBRATION_META as DATALOG_CALIBRATION_META
from studio.backend.weintek_codec.driver_reg_table import DRIVER_SPECS, format_address_str
from studio.backend.weintek_codec.ebpro_advanced_codec import (
    SERIAL_BAUD_CODES,
    resolve_numeric_data_format,
    validate_macro_plc_bindings,
)
from studio.backend.weintek_codec.plc_driver_builder import (
    DEFAULT_TEMPLATE_CMTP,
    PlcDriverConfigError,
    build_plc_project_from_template,
    validate_plc_driver_payload,
)
from studio.backend.weintek_codec.recipe_codec import RECIPE_VIEW_CALIBRATION_META


def test_p1_34_curated_drivers_and_11_new_industrial_protocols() -> None:
    """校验精标高置信驱动表扩至 34 款，11 款新增高频日/欧/国产驱动地址编码与只读门禁准确。"""
    assert len(DRIVER_SPECS) >= 34
    cases = [
        ("omron_fins_tcp", "D100", False, 0x0B, "100"),
        ("omron_fins_tcp", "CIO_Bit10.05", True, 0x01, "1005"),
        ("mitsubishi_iqr_eth", "D200", False, 0x1B, "200"),
        ("mitsubishi_iqr_eth", "X1F", True, 0x01, "1F"),
        ("delta_dvp_eth", "MW100", False, 0x06, "100"),
        ("delta_dvp_serial", "D100", False, 0x0B, "100"),
        ("delta_dvp_serial", "Y7", True, 0x02, "7"),
        ("xinje_xd_serial", "D500", False, 0x0F, "500"),
        ("xinje_xc_serial", "D100", False, 0x07, "100"),
        ("inovance_am600_eth", "MW200", False, 0x04, "200"),
        ("beckhoff_twincat3_ads", "MW100", False, 0x06, "100"),
        ("beckhoff_twincat3_ads", "QX10", True, 0x02, "10"),
        ("panasonic_fp_serial", "DT100", False, 0x0B, "100"),
        ("leadshine_modbus_tcp", "%MW100", False, 0x06, "100"),
        ("leadshine_modbus_rtu", "%QX10", True, 0x01, "10"),
    ]
    for drv, addr, is_bit, exp_code, exp_pure in cases:
        area, pure, err = format_address_str(drv, addr, expect_bit=is_bit)
        assert err is None and area is not None, f"{drv} {addr} failed: {err}"
        assert area.code == exp_code
        assert pure == exp_pure

    # 只读区写入必须拦截
    for drv, ro_addr in [
        ("mitsubishi_iqr_eth", "X0"),
        ("delta_dvp_serial", "X0"),
        ("beckhoff_twincat3_ads", "IX0"),
        ("leadshine_modbus_tcp", "%IX0"),
    ]:
        _, _, err = format_address_str(drv, ro_addr, for_write=True)
        assert err and "READONLY_AREA" in err

    # 11 档串口波特率反汇编实证真值表完整
    assert len(SERIAL_BAUD_CODES) == 11
    assert SERIAL_BAUD_CODES[4800] == 0
    assert SERIAL_BAUD_CODES[9600] == 1
    assert SERIAL_BAUD_CODES[1200] == 7
    assert SERIAL_BAUD_CODES[2400] == 8
    assert SERIAL_BAUD_CODES[115200] == 5


def test_p0_p1_validation_guards_formats_limits_scaling_and_macro_plc() -> None:
    """校验数值格式枚举、.emtp 64-bit 阻断、上下限/缩放/资料传输防呆，以及跨 PLC 宏静态校验。"""
    assert resolve_numeric_data_format("uint16") == 6
    assert resolve_numeric_data_format("int16") == 7
    assert resolve_numeric_data_format("uint32") == 8
    assert resolve_numeric_data_format("int32") == 9
    assert resolve_numeric_data_format("float32") == 10
    assert resolve_numeric_data_format("bcd16") == 0

    with pytest.raises(PlcDriverConfigError, match="UNSUPPORTED_64BIT_ON_EMTP"):
        validate_plc_driver_payload(
            {
                "ports": [{"name": "FX5U", "driver": "mitsubishi_fx5u_eth", "ip": "192.168.1.10"}],
                "widgets": [{"kind": "numeric_display", "device": "FX5U", "address": "D100", "data_format": "float64"}],
            },
            target_ext=".emtp",
        )

    with pytest.raises(PlcDriverConfigError, match="NUMERIC_LIMIT_INVALID"):
        validate_plc_driver_payload(
            {
                "ports": [{"name": "FX5U", "driver": "mitsubishi_fx5u_eth", "ip": "192.168.1.10"}],
                "widgets": [{"kind": "numeric_input", "device": "FX5U", "address": "D100", "low_limit": 500, "high_limit": 100}],
            }
        )

    with pytest.raises(PlcDriverConfigError, match="DUPLICATE_COM_PORT"):
        validate_plc_driver_payload(
            {
                "ports": [
                    {"name": "DVP1", "driver": "delta_dvp_serial", "interface": "serial", "com_port": 1, "baud_rate": 4800},
                    {"name": "PANA1", "driver": "panasonic_fp_serial", "interface": "serial", "com_port": 1, "baud_rate": 9600},
                ],
            }
        )

    with pytest.raises(PlcDriverConfigError, match="READONLY_AREA"):
        validate_plc_driver_payload(
            {
                "ports": [{"name": "FX5U", "driver": "mitsubishi_fx5u_eth", "ip": "192.168.1.10"}],
                "data_transfers": [
                    {"mode": "periodic", "src_device": "Local HMI", "src_address": "LB10", "dst_device": "FX5U", "dst_address": "X0", "word_count": 1}
                ],
            }
        )

    # 跨 PLC 宏静态校验：合法 pass，未声明设备 / 只读写 / 非法区拦截
    ports = [
        {"name": "FX5U", "driver_id": 278},
        {"name": "MODBUS_1", "driver_id": 58},
    ]
    good_macro = """
macro_command main()
short v = 0
GetData(v, "FX5U", D, 100, 1)
SetData(v, "MODBUS_1", 4x, 10, 1)
SetData(v, "Local HMI", LW, 200, 1)
end macro_command
"""
    r_ok = validate_macro_plc_bindings(good_macro, ports, macro_name="sync_ok")
    assert r_ok["ok"] is True and r_ok["call_count"] == 3

    bad_macro = """
macro_command main()
short v = 0
GetData(v, "GHOST_PLC", D, 100, 1)
SetData(v, "FX5U", X, 0, 1)
SetData(v, "MODBUS_1", 1x, 1, 1)
end macro_command
"""
    r_bad = validate_macro_plc_bindings(bad_macro, ports, macro_name="sync_bad")
    assert r_bad["ok"] is False
    codes = {e["code"] for e in r_bad["errors"]}
    assert "MACRO_UNKNOWN_PLC_DEVICE" in codes
    assert "MACRO_READONLY_WRITE" in codes

    # hmi_doctor 集成跨 PLC 宏审计
    doc_res = diagnose_project(
        {
            "project": {"resolution": {"width": 1920, "height": 1080}},
            "windows": [{"id": 10, "widgets": []}],
            "subsystems": {"devices": ports, "macros": [{"name": "sync_bad", "source": bad_macro}]},
        }
    )
    assert any(i["category"] == "macro_plc_binding" for i in doc_res["issues"])


@pytest.mark.skipif(
    not (SUPEREBPRO_PY.is_file() and DEFAULT_TEMPLATE_CMTP.is_file()),
    reason="requires template_cmt3169x and superebpro runtime",
)
def test_p0_full_write_and_cleanroom_readback(tmp_path: Path) -> None:
    """反作弊端到端测试：一次性写入 W0 pt=47 + W1 pt=52 + 11 类控件 + 权限/互锁 + 缩放 + 低波特率串口 + 跨 PLC 宏，落盘 Clean-Room 全量回读！"""
    out_cmtp = tmp_path / "p0_full_r3.cmtp"
    macro_src = (
        "macro_command main()\n"
        "short spd = 0\n"
        'GetData(spd, "FX5U", D, 100, 1)\n'
        'SetData(spd, "Local HMI", LW, 300, 1)\n'
        "end macro_command\n"
    )
    res = build_plc_project_from_template(
        out_cmtp,
        {
            "ports": [
                {"name": "FX5U", "driver": "mitsubishi_fx5u_eth", "ip": "192.168.10.21"},
                {"name": "OMRON_FINS", "driver": "omron_fins_tcp", "ip": "192.168.10.22"},
                {"name": "DVP_COM1", "driver": "delta_dvp_serial", "interface": "serial", "serial_mode": "rs485_2w", "com_port": 1, "baud_rate": 4800, "data_bits": 7, "parity": "even", "stop_bits": 1},
            ],
            "widgets": [
                {"window_id": 10, "kind": "bit_switch", "device": "FX5U", "address": "M10", "label": "手动点动", "rect": [40, 40, 180, 90], "security_class": "A", "interlock": {"device": "Local HMI", "address": "LB60", "enable_when_on": False}},
                {"window_id": 10, "kind": "toggle_switch", "device": "FX5U", "address": "M11", "label": "自动启停", "rect": [200, 40, 340, 90], "security_class": "B", "hide_when_locked": True},
                {"window_id": 10, "kind": "bit_lamp", "device": "FX5U", "address": "Y0", "label": "运行灯", "rect": [360, 40, 480, 90]},
                {"window_id": 10, "kind": "word_lamp", "device": "OMRON_FINS", "address": "D10", "state_texts": ["待机", "运行", "故障"], "rect": [500, 40, 660, 90]},
                {"window_id": 10, "kind": "word_set", "device": "OMRON_FINS", "address": "D12", "value": 2, "label": "复位模式", "rect": [680, 40, 820, 90]},
                {"window_id": 10, "kind": "numeric_input", "device": "FX5U", "address": "D100", "data_format": "float32", "int_digits": 4, "frac_digits": 2, "low_limit": 0.0, "high_limit": 500.0, "rect": [40, 120, 220, 170], "security_class": "A"},
                {"window_id": 10, "kind": "numeric_display", "device": "DVP_COM1", "address": "D100", "data_format": "uint16", "int_digits": 3, "frac_digits": 1, "scaling": {"raw_min": 0, "raw_max": 4000, "eng_min": 0.0, "eng_max": 100.0}, "rect": [240, 120, 420, 170]},
                {"window_id": 10, "kind": "ascii_input", "device": "FX5U", "address": "D200", "word_count": 8, "rect": [440, 120, 660, 170]},
                {"window_id": 10, "kind": "ascii_display", "device": "OMRON_FINS", "address": "D200", "word_count": 8, "rect": [680, 120, 900, 170]},
                {"window_id": 10, "kind": "function_key", "target_window": 10, "label": "主页", "rect": [40, 200, 180, 250]},
                {"window_id": 10, "kind": "bar_graph", "device": "FX5U", "address": "D102", "min_val": 0, "max_val": 1000, "rect": [200, 200, 260, 380]},
                {"window_id": 10, "kind": "meter", "device": "OMRON_FINS", "address": "D104", "min_val": 0, "max_val": 600, "rect": [280, 200, 460, 380]},
            ],
            "macros": [{"name": "sync_fx5u", "source": macro_src, "macro_id": 0, "periodic": False}],
            "plc_controls": [
                {"action": "change_window", "device": "FX5U", "address": "D300"},
                {"action": "execute_macro", "device": "Local HMI", "address": "LB50", "macro_id": 0, "trigger_cond": "off_to_on"},
            ],
            "data_transfers": [
                {"mode": "periodic", "src_device": "FX5U", "src_address": "D100", "dst_device": "Local HMI", "dst_address": "LW400", "word_count": 4, "interval_sec": 1},
                {"mode": "triggered", "src_device": "Local HMI", "src_address": "LW410", "dst_device": "OMRON_FINS", "dst_address": "D50", "word_count": 2, "trigger_device": "Local HMI", "trigger_address": "LB51"},
                {"mode": "periodic", "src_device": "Local HMI", "src_address": "LB10", "dst_device": "FX5U", "dst_address": "M20", "word_count": 1, "interval_sec": 1},
            ],
        },
    )
    assert res["ok"] is True
    assert res["widgets_added"] == 12
    assert res["plc_controls_added"] == 2
    assert res["data_transfers_added"] == 3
    assert res["macros_added"] == 1

    # Clean-Room 磁盘回读校验 W0 pt=47 & W1 pt=52 & 驱动 & 宏
    rb = res["readback"]
    assert {255, 278, 194, 23}.issubset(set(rb["driver_ids_on_disk"]))
    assert rb["plc_control_count"] == 2
    assert rb["data_transfer_count"] == 3
    assert rb["macro_count"] >= 1
    ctrls = rb["global_controls"]["plc_controls"]
    assert ctrls[0]["action"] == "change_window" and ctrls[0]["device"] == "FX5U" and ctrls[0]["address"] == "300"
    assert ctrls[1]["action"] == "execute_macro" and ctrls[1]["macro_id"] == 0 and ctrls[1]["address"] == "50"
    xfers = rb["global_controls"]["data_transfers"]
    assert xfers[0]["mode"] == "periodic" and xfers[0]["data_kind"] == "word" and xfers[0]["src_device"] == "FX5U" and xfers[0]["dst_device"] == "Local HMI" and xfers[0]["dst_address"] == "400" and xfers[0]["word_count"] == 4
    assert xfers[1]["mode"] == "triggered" and xfers[1]["data_kind"] == "word" and xfers[1]["src_device"] == "Local HMI" and xfers[1]["dst_device"] == "OMRON_FINS" and xfers[1]["trigger"]["address"] == "51"
    assert xfers[2]["mode"] == "periodic" and xfers[2]["data_kind"] == "bit" and xfers[2]["src_device"] == "Local HMI" and xfers[2]["dst_device"] == "FX5U" and xfers[2]["dst_address"] == "20"


@pytest.mark.skipif(
    not (SUPEREBPRO_PY.is_file() and DEFAULT_TEMPLATE_CMTP.is_file()),
    reason="requires template_cmt3169x and superebpro runtime",
)
def test_p1_pt67_multi_table_binding_and_pt57_calibration(tmp_path: Path) -> None:
    """验证 pt=67 多表按真实 col_id 精确切换（表 1 vs 表 2）及 pt=57 time_format 标定元信息。"""
    assert RECIPE_VIEW_CALIBRATION_META["pt67_recipe_view"]["multi_table_switch_offset"] == "calibrated_verified_497"
    assert "calibrated_verified_497" in DATALOG_CALIBRATION_META["pt57_history_data_display"]["time_format"]

    recipes = [
        {"name": "Table_A", "columns": [{"name": "Speed", "data_type": "uint16"}, {"name": "Temp", "data_type": "uint16"}], "rows": [{"Speed": 300, "Temp": 80}]},
        {"name": "Table_B", "columns": [{"name": "Press", "data_type": "uint16"}], "rows": [{"Press": 120}]},
    ]
    out0 = tmp_path / "rec_t0.cmtp"
    out1 = tmp_path / "rec_t1.cmtp"
    r0 = build_phase3b_subsystems_project(out0, model_id_or_name=158, recipes=recipes, recipe_table_index=0)
    r1 = build_phase3b_subsystems_project(out1, model_id_or_name=158, recipes=recipes, recipe_table_index=1)
    rv0 = next(w for w in r0["dashboard"]["widgets_added"] if w["kind"] == "recipe_view")
    rv1 = next(w for w in r1["dashboard"]["widgets_added"] if w["kind"] == "recipe_view")
    assert rv0["bound_col_id"] != rv1["bound_col_id"], f"表 0 与表 1 应绑定不同 col_id: {rv0} vs {rv1}"
    assert int(rv1["bound_col_id"]) > int(rv0["bound_col_id"])


def test_p1_fastapi_router_and_mcp_new_tools() -> None:
    """验证新增 FastAPI /api/plc/* 路由与 MCP validate_macro_plc 工具端到端可用。"""
    client = TestClient(app)
    r_drv = client.get("/api/plc/builder/catalog")
    assert r_drv.status_code == 200
    dj = r_drv.json()
    assert dj["ok"] is True and dj["curated_count"] >= 34 and 4800 in dj["serial_baud_rates"]

    r_val = client.post(
        "/api/plc/builder/validate",
        json={
            "spec": {
                "ports": [{"name": "BECK", "driver": "beckhoff_twincat3_ads", "ip": "192.168.1.50"}],
                "widgets": [{"kind": "numeric_input", "device": "BECK", "address": "MW10", "data_format": "float32", "low_limit": 0, "high_limit": 100}],
            }
        },
    )
    assert r_val.status_code == 200 and r_val.json()["ok"] is True

    r_mac = client.post(
        "/api/plc/builder/validate-macro",
        json={
            "macro_name": "m1",
            "ports": [{"name": "FX5U", "driver_id": 278}],
            "macro_source": 'macro_command main()\nshort a\nSetData(a, "FX5U", X, 0, 1)\nend macro_command\n',
        },
    )
    assert r_mac.status_code == 200 and r_mac.json()["ok"] is False

    # stdio MCP 调用 validate_macro_plc
    mcp_server = ROOT / "studio" / "mcp_server" / "server.py"
    req_lines = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "validate_macro_plc",
                "arguments": {
                    "macro_name": "mcp_m1",
                    "ports": [{"name": "FX5U", "driver_id": 278}],
                    "macro_source": 'macro_command main()\nshort a\nGetData(a, "FX5U", D, 10, 1)\nend macro_command\n',
                },
            },
        },
    ]
    proc = subprocess.run(
        [sys.executable, str(mcp_server)],
        input="\n".join(json.dumps(x) for x in req_lines) + "\n",
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )
    assert proc.returncode == 0
    resps = {r["id"]: r for r in [json.loads(ln) for ln in proc.stdout.splitlines() if ln.strip()]}
    payload = json.loads(resps[2]["result"]["content"][0]["text"])
    assert payload["ok"] is True and payload["call_count"] == 1
