# -*- coding: utf-8 -*-
"""P0 回归单测：Local HMI 15 类寄存器、Modbus/S7 全链路映射与 3 条防呆红线。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio.backend.io_catalog import PLC_REGISTER_PROFILES
from studio.backend.plc_address_engine import parse_plc_address
from studio.backend.plc_driver_rules import validate_driver_address
from studio.backend.plugins.weintek_ebpro import (
    _map_ir_subsystems_to_superebpro,
    _norm_local_addr_strict,
    validate_macro_syntax_guard,
)

LOCAL_15_CASES: list[tuple[str, bool, str]] = [
    # 8 bit areas
    ("LB10", True, "LB10"),
    ("PLB10", True, "PLB10"),
    ("LW_Bit10000", True, "LW_Bit-10000"),
    ("PLW_Bit10000", True, "PLW_Bit-10000"),
    ("RW_Bit10a", True, "RW_Bit-10a"),
    ("RW_A_Bit10f", True, "RW_A_Bit-10f"),
    ("PRW_Bit1000", True, "PRW_Bit-1000"),
    ("RBI10a", True, "RBI-10a"),
    # 7 word areas (EM0~EM15 覆盖首尾)
    ("LW100", False, "LW100"),
    ("PLW100", False, "PLW100"),
    ("RW10", False, "RW10"),
    ("RW_A10", False, "RW_A10"),
    ("PRW10", False, "PRW10"),
    ("RWI10", False, "RWI10"),
    ("EM0-10", False, "EM0-10"),
    ("EM15-20", False, "EM15-20"),
]


def test_local_hmi_15_registers_all_layers() -> None:
    # 1) io_catalog.py: 含 15 类且无不存在的 RB
    local_prof = next(p for p in PLC_REGISTER_PROFILES if p["driver_key"] == "LOCAL_HMI")
    prefixes = [a["prefix"] for a in local_prof["areas"]]
    assert "RB" not in prefixes
    assert len(prefixes) == 15
    for expected in (
        "LB", "PLB", "LW_Bit", "PLW_Bit", "RW_Bit", "RW_A_Bit", "PRW_Bit", "RBI",
        "LW", "PLW", "RW", "RW_A", "PRW", "RWI", "EM0~EM15",
    ):
        assert expected in prefixes

    # 2) plc_driver_rules.py + plc_address_engine.py + _norm_local_addr_strict
    for raw, is_bit, expected_norm in LOCAL_15_CASES:
        ok, err = validate_driver_address("weintek_local", raw, expect_bit=is_bit)
        assert ok, f"plc_driver_rules failed for {raw}: {err}"

        parsed = parse_plc_address(raw, "LOCAL_HMI")
        assert parsed["ok"] is True, f"plc_address_engine failed for {raw}: {parsed}"
        assert parsed["data_type"] == ("BOOL" if is_bit else "WORD"), f"bad type for {raw}: {parsed}"

        norm = _norm_local_addr_strict(raw, expect_bit=is_bit)
        assert norm == expected_norm, f"_norm_local_addr_strict({raw}) -> {norm!r} != {expected_norm!r}"

    # 3) 不存在的 RB 必须被拦截
    ok_rb, _ = validate_driver_address("weintek_local", "RB0")
    assert ok_rb is False
    assert _norm_local_addr_strict("RB0") is None
    assert parse_plc_address("RB0", "LOCAL_HMI")["ok"] is False


def test_modbus_and_s7_subsystems_mapping_and_fail_closed() -> None:
    ir = {
        "devices": [
            {"id": "d_local", "name": "Local HMI", "driver": "internal"},
            {"id": "d_mb", "name": "PLC_MODBUS", "driver": "modbus_tcp", "ip": "192.168.1.50", "port": 502, "station": 1},
            {"id": "d_s7", "name": "PLC_S7", "driver": "siemens_s7_1200_1500", "ip": "192.168.1.60", "port": 102, "station": 1},
            {"id": "d_bad", "name": "PLC_UNKNOWN", "driver": "mystery_proto", "ip": "192.168.1.99"},
        ],
        "tags": [
            {"name": "t_local_rw", "address": "RW10", "device": "Local HMI"},
            {"name": "t_mb_4x", "address": "4x-100", "device": "PLC_MODBUS"},
            {"name": "t_s7_db", "address": "DB1.DBW0", "device": "PLC_S7"},
            {"name": "t_bad", "address": "Z99", "device": "PLC_UNKNOWN"},
        ],
        "subsystems": {
            "alarms": [
                {"kind": "bit", "address": "0x-2", "device": "PLC_MODBUS", "message": "MB coil alarm"},
                {"kind": "word", "address": "4x-102", "device": "PLC_MODBUS", "message": "MB word alarm"},
                {"kind": "bit", "address": "M0.1", "device": "PLC_S7", "message": "S7 M alarm"},
                {"kind": "word", "address": "MW12", "device": "PLC_S7", "message": "S7 MW alarm"},
                {"kind": "word", "address": "DB1.DBW2", "device": "PLC_S7", "message": "S7 DB alarm"},
                {"kind": "bit", "address": "Z1", "device": "PLC_UNKNOWN", "message": "Unsupported alarm"},
            ],
            "sampling": [
                {"name": "DL_MB", "address": "4x-110", "device": "PLC_MODBUS", "interval_sec": 1.0},
                {"name": "DL_S7_MW", "address": "MW20", "device": "PLC_S7", "interval_sec": 1.0},
                {"name": "DL_S7_DB", "address": "DB1.DBW4", "device": "PLC_S7", "interval_sec": 1.0},
                {"name": "DL_BAD", "address": "Z2", "device": "PLC_UNKNOWN", "interval_sec": 1.0},
            ],
            "macros": [
                {"name": "GoodMacro", "code": "macro_command main()\nshort x\nx = 1\nend macro_command"},
                {"name": "BadElseIf", "code": "macro_command main()\nif a == 1 then\nelse if a == 2 then\nend if\nend macro_command"},
                {"name": "BadReturn", "code": "macro_command main()\nreturn\nend macro_command"},
                {"name": "BadStep", "code": "macro_command main()\nshort step\nstep = 1\nend macro_command"},
                {"name": "BadBig", "code": "macro_command main()\n" + ("// " + "x" * 100 + "\n") * 40 + "end macro_command"},
            ],
        },
    }
    mapped, warnings = _map_ir_subsystems_to_superebpro(ir)

    assert len(mapped["ports"]) == 2
    assert {t["name"] for t in mapped["tags"]} == {"t_local_rw", "t_mb_4x", "t_s7_db"}
    assert len(mapped["alarms"]) == 5
    assert len(mapped["datalogs"]) == 3
    assert [m["name"] for m in mapped["macros"]] == ["GoodMacro"]

    # Fail-Closed: 不支持驱动被拦截且告警明确，绝不偷换成 LW/LB
    w_text = "\n".join(warnings)
    assert "BINDING_UNSUPPORTED" in w_text
    assert "MACRO_SYNTAX_ELSE_IF" in w_text
    assert "MACRO_TOPLEVEL_RETURN" in w_text
    assert "MACRO_RESERVED_STEP" in w_text
    assert "MACRO_SIZE_LIMIT" in w_text


def test_macro_syntax_guard_rules() -> None:
    assert validate_macro_syntax_guard("ok", "macro_command main()\nshort a\na = 1\nend macro_command") == []
    assert any("ELSE_IF" in e for e in validate_macro_syntax_guard("m", "else if x == 1 then"))
    assert any("TOPLEVEL_RETURN" in e for e in validate_macro_syntax_guard("m", "macro_command main()\n  return\nend macro_command"))
    assert any("STEP" in e for e in validate_macro_syntax_guard("m", "short step = 0"))
    assert any("SIZE_LIMIT" in e for e in validate_macro_syntax_guard("m", "a" * 3073))
