# -*- coding: utf-8 -*-
"""P1-A 回归单测：Clean-Room driver_reg_table 真值表、纯编号格式化与多驱动路由。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio.backend.plugins.weintek_ebpro import _map_ir_subsystems_to_superebpro
from studio.backend.weintek_codec.driver_reg_table import (
    DRIVER_SPECS,
    format_address_str,
    get_driver_spec,
    match_driver_spec,
)


def test_driver_ids_match_ebpro_497_devicetype_def() -> None:
    expected = {
        "local_hmi": 255,
        "modbus_tcp": 58,
        "siemens_s7_1200_1500": 477,
        "mitsubishi_fx5u_eth": 278,
        "mitsubishi_q_eth": 122,
        "mitsubishi_melsec_q": 500,
        "siemens_s7_200_smart": 427,  # 非 emtp_toolkit 的错误值 381
        "omron_cj_fins": 157,
        "inovance_h5u_modbus_tcp": 582,
        "inovance_h3u_eth": 299,
        "delta_as300_modbus_tcp": 394,
        "xinje_xd_eth": 573,
        "xinje_xd_modbus_tcp": 574,
    }
    for key, did in expected.items():
        spec = get_driver_spec(key)
        assert spec is not None, f"缺少驱动 {key}"
        assert spec.driver_id == did, f"{key} driver_id={spec.driver_id} != {did}"
    assert len(DRIVER_SPECS) >= len(expected)


def test_format_address_str_all_high_freq_plcs() -> None:
    cases = [
        # (driver, raw, expect_bit, exp_code, exp_pure)
        ("mitsubishi_fx5u_eth", "X7", True, 0x9C, "7"),
        ("mitsubishi_fx5u_eth", "Y17", True, 0x9D, "17"),
        ("mitsubishi_fx5u_eth", "M100", True, 0x90, "100"),
        ("mitsubishi_fx5u_eth", "D200", False, 0xA8, "200"),
        ("mitsubishi_q_eth", "X1A", True, 0x9C, "1A"),
        ("mitsubishi_q_eth", "B1F", True, 0xA0, "1F"),
        ("mitsubishi_q_eth", "W0A", False, 0xB4, "0A"),
        ("siemens_s7_200_smart", "I0.3", True, 0x01, "03"),
        ("siemens_s7_200_smart", "Q1.7", True, 0x02, "17"),
        ("siemens_s7_200_smart", "M0.1", True, 0x03, "01"),
        ("siemens_s7_200_smart", "V2.5", True, 0x04, "25"),
        ("siemens_s7_200_smart", "VW100", False, 0x0E, "100"),
        ("siemens_s7_200_smart", "VD200", False, 0x22, "200"),
        ("siemens_s7_200_smart", "MW10", False, 0x0D, "10"),
        ("omron_cj_fins", "CIO0", False, 0x19, "0"),
        ("omron_cj_fins", "CIO_Bit0.05", True, 0x01, "005"),
        ("omron_cj_fins", "W_Bit10.15", True, 0x05, "1015"),
        ("omron_cj_fins", "W10", False, 0x1B, "10"),
        ("omron_cj_fins", "D100", False, 0x0B, "100"),
        ("inovance_h5u_modbus_tcp", "X7", True, 0x04, "7"),
        ("inovance_h5u_modbus_tcp", "M10", True, 0x01, "10"),
        ("inovance_h5u_modbus_tcp", "D50", False, 0x06, "50"),
        ("delta_as300_modbus_tcp", "M20", True, 0x03, "20"),
        ("delta_as300_modbus_tcp", "D100", False, 0x0C, "100"),
        ("xinje_xd_eth", "X7", True, 0x02, "7"),
        ("xinje_xd_eth", "HD10", False, 0x16, "10"),
        ("xinje_xd_modbus_tcp", "HD10", False, 0x40, "10"),
        ("modbus_tcp", "0x-1", True, 0x02, "1"),
        ("modbus_tcp", "4x-100", False, 0x0B, "100"),
        ("siemens_s7_1200_1500", "M0.0", True, 0x03, "00"),
        ("siemens_s7_1200_1500", "MW10", False, 0x6C, "10"),
        ("siemens_s7_1200_1500", "DB1.DBW2", False, 0x05, "2"),
    ]
    for drv, raw, is_bit, exp_code, exp_pure in cases:
        area, pure, err = format_address_str(drv, raw, expect_bit=is_bit)
        assert err is None and area is not None, f"{drv} {raw} 失败: {err}"
        assert area.code == exp_code, f"{drv} {raw} code=0x{area.code:02X} != 0x{exp_code:02X}"
        assert pure == exp_pure, f"{drv} {raw} pure={pure!r} != {exp_pure!r}"


def test_octal_hex_readonly_guards() -> None:
    # 八进制非法拦截
    for drv, bad in (
        ("mitsubishi_fx5u_eth", "X8"),
        ("mitsubishi_fx5u_eth", "Y9"),
        ("inovance_h5u_modbus_tcp", "X8"),
        ("xinje_xd_eth", "Y18"),
    ):
        _, _, err = format_address_str(drv, bad, expect_bit=True)
        assert err and "OCTAL_INVALID" in err, f"{drv} {bad} 应拦截八进制非法: {err}"

    # 只读区写入拦截
    for drv, ro in (
        ("modbus_tcp", "1x-1"),
        ("modbus_tcp", "3x-1"),
        ("mitsubishi_fx5u_eth", "X0"),
        ("siemens_s7_200_smart", "I0.0"),
        ("omron_cj_fins", "CIO0"),  # CIO 非只读，不应被误拦
    ):
        _, _, err = format_address_str(drv, ro, for_write=True)
        if drv == "omron_cj_fins":
            assert err is None
        else:
            assert err and "READONLY_AREA" in err, f"{drv} {ro} 应拦截只读写入: {err}"

    # 类型不匹配拦截
    _, _, err = format_address_str("mitsubishi_fx5u_eth", "D0", expect_bit=True)
    assert err and "TYPE_MISMATCH" in err


def test_weintek_ebpro_routes_all_p1a_drivers() -> None:
    ir = {
        "devices": [
            {"id": "d1", "name": "FX5U", "driver": "mitsubishi_fx5u_eth", "ip": "192.168.10.11"},
            {"id": "d2", "name": "SMART", "driver": "siemens_s7_200_smart", "ip": "192.168.10.13"},
            {"id": "d3", "name": "OMRON", "driver": "omron_cj_fins", "ip": "192.168.10.14"},
            {"id": "d4", "name": "H5U", "driver": "inovance_h5u_modbus_tcp", "ip": "192.168.10.15"},
            {"id": "d5", "name": "DELTA", "driver": "delta_as300_modbus_tcp", "ip": "192.168.10.16"},
            {"id": "d6", "name": "XINJE", "driver": "xinje_xd_modbus_tcp", "ip": "192.168.10.18"},
        ],
        "tags": [
            {"name": "t_fx", "device": "FX5U", "address": "D10"},
            {"name": "t_sm", "device": "SMART", "address": "VW100"},
            {"name": "t_om", "device": "OMRON", "address": "D100"},
            {"name": "t_h5", "device": "H5U", "address": "D50"},
            {"name": "t_dl", "device": "DELTA", "address": "D20"},
            {"name": "t_xj", "device": "XINJE", "address": "HD10"},
        ],
        "subsystems": {
            "alarms": [
                {"kind": "bit", "device": "FX5U", "address": "M1", "message": "FX5U alarm"},
                {"kind": "bit", "device": "SMART", "address": "M0.1", "message": "SMART alarm"},
                {"kind": "bit", "device": "XINJE", "address": "M1", "message": "XINJE alarm"},
            ],
            "sampling": [
                {"name": "DL_FX", "device": "FX5U", "address": "D10", "interval_sec": 1.0},
                {"name": "DL_SM", "device": "SMART", "address": "VW10", "interval_sec": 1.0},
                {"name": "DL_XJ", "device": "XINJE", "address": "HD10", "interval_sec": 1.0},
            ],
        },
    }
    mapped, warnings = _map_ir_subsystems_to_superebpro(ir)
    assert len(mapped["ports"]) == 6
    assert {match_driver_spec(p["driver"]).driver_id for p in mapped["ports"]} == {278, 427, 157, 582, 394, 574}
    assert len(mapped["tags"]) == 6
    assert len(mapped["alarms"]) == 3
    assert len(mapped["datalogs"]) == 3
    assert warnings == [], f"不应出现告警: {warnings}"
    assert match_driver_spec("S7-200 SMART").driver_id == 427
