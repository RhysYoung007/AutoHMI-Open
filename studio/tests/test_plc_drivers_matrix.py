# -*- coding: utf-8 -*-
"""V3-R1 全品牌 PLC 驱动装配、多 PLC/串口/外部子系统与 5 符号驱动回归单测。"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio.backend.ebpro_env_probe import probe_ebpro_environment
from studio.backend.plc_to_hmi_builder import build_hmi_from_symbolic_seed
from studio.backend.plugins.weintek_ebpro import SUPEREBPRO_PY, WeintekEbproPlugin
from studio.backend.weintek_codec.archive_reader import read_weintek_archive
from studio.backend.weintek_codec.driver_reg_table import (
    DRIVER_SPECS,
    format_address_str,
    get_driver_spec,
    match_driver_spec,
    resolve_any_driver_area,
)
from studio.backend.weintek_codec.plc_driver_builder import (
    DEFAULT_TEMPLATE_CMTP,
    PlcDriverConfigError,
    build_plc_project_from_template,
    validate_plc_driver_payload,
)


def test_23_curated_drivers_and_corrected_ids() -> None:
    """确认 23 款高频驱动真值 ID（纠偏 S7-200 SMART=427、MODBUS RTU=4、MODBUS Server=54）。"""
    assert len(DRIVER_SPECS) >= 23
    must_match = {
        "local_hmi": (255, "internal"),
        "modbus_tcp": (58, "ethernet"),
        "modbus_tcp_0based": (49, "ethernet"),
        "modbus_rtu": (4, "serial"),
        "modbus_server": (54, "ethernet"),
        "siemens_s7_1200_1500": (477, "ethernet"),
        "siemens_s7_300": (139, "ethernet"),
        "siemens_s7_200_smart": (427, "ethernet"),
        "mitsubishi_fx5u_eth": (278, "ethernet"),
        "mitsubishi_fx3u_eth": (105, "ethernet"),
        "mitsubishi_q_eth": (122, "ethernet"),
        "mitsubishi_melsec_q": (500, "ethernet"),
        "omron_cj_fins": (157, "ethernet"),
        "inovance_h5u_modbus_tcp": (582, "ethernet"),
        "inovance_easy_eth": (615, "ethernet"),
        "inovance_h3u_eth": (299, "ethernet"),
        "delta_as300_modbus_tcp": (394, "ethernet"),
        "delta_as300_rtu": (531, "serial"),
        "xinje_xd_eth": (573, "ethernet"),
        "xinje_xd_modbus_tcp": (574, "ethernet"),
        "keyence_kv_eth": (164, "ethernet"),
        "panasonic_fp_eth": (38, "ethernet"),
        "fatek_fb_eth": (7, "ethernet"),
    }
    for key, (exp_id, exp_if) in must_match.items():
        spec = get_driver_spec(key)
        assert spec is not None, f"missing driver {key}"
        assert spec.driver_id == exp_id
        assert spec.interface == exp_if

    # 验证别名路由不会误匹配（modbus_rtu 不应命中 modbus_tcp）
    assert match_driver_spec("modbus rtu").driver_id == 4
    assert match_driver_spec("modbus server").driver_id == 54
    assert match_driver_spec("zero-based").driver_id == 49
    assert match_driver_spec("keyence kv-8000").driver_id == 164
    assert match_driver_spec("panasonic fp7").driver_id == 38
    assert match_driver_spec("delta_rtu").driver_id == 531


def test_new_drivers_address_formatting_and_94_harvested_fallback() -> None:
    cases = [
        ("modbus_tcp_0based", "4x-0", False, 0x0B, "0"),
        ("modbus_rtu", "4x-100", False, 0x0B, "100"),
        ("siemens_s7_300", "DB1.DBW2", False, 0x05, "2"),
        ("siemens_s7_300", "M1.5", True, 0x03, "15"),
        ("mitsubishi_fx3u_eth", "Y7", True, 0x02, "7"),
        ("mitsubishi_fx3u_eth", "D100", False, 0x0B, "100"),
        ("inovance_easy_eth", "R_Bit10.05", True, 0x11, "1005"),
        ("keyence_kv_eth", "DM100", False, 0x09, "100"),
        ("keyence_kv_eth", "MR12", True, 0x04, "12"),
        ("panasonic_fp_eth", "DT100", False, 0x0B, "100"),
        ("panasonic_fp_eth", "R10", True, 0x03, "10"),
        ("fatek_fb_eth", "D100", False, 0x0C, "100"),
        ("delta_as300_rtu", "D20", False, 0x0C, "20"),
    ]
    for drv, addr, is_bit, exp_code, exp_pure in cases:
        area, pure, err = format_address_str(drv, addr, expect_bit=is_bit)
        assert err is None and area is not None, f"{drv} {addr} failed: {err}"
        assert area.code == exp_code
        assert pure == exp_pure

    # 动态回退至 94 收割库（如 127 = Siemens S7-400, 109 = Panasonic FP2）
    info, pure, err = resolve_any_driver_area(109, "DT10", expect_bit=False)
    assert err is None and info is not None
    assert info["driver_id"] == 109 and info["reg_code"] == 0x0B and pure == "10"


def test_plc_driver_builder_fail_closed_guards() -> None:
    # 1. 引用未声明设备必须 Fail-Closed
    with pytest.raises(PlcDriverConfigError, match="UNDECLARED_DEVICE"):
        validate_plc_driver_payload(
            {
                "ports": [{"name": "FX5U", "driver": "mitsubishi_fx5u_eth", "ip": "192.168.1.10"}],
                "widgets": [{"kind": "numeric_display", "device": "GHOST_PLC", "address": "D10"}],
            }
        )

    # 2. 向只读区（FX5U X0 / Modbus 1x / S7-SMART I0.0）放写按钮必须 Fail-Closed
    with pytest.raises(PlcDriverConfigError, match="READONLY_AREA"):
        validate_plc_driver_payload(
            {
                "ports": [{"name": "FX5U", "driver": "mitsubishi_fx5u_eth", "ip": "192.168.1.10"}],
                "widgets": [{"kind": "bit_switch", "device": "FX5U", "address": "X0"}],
            }
        )

    # 3. 八进制非法地址必须 Fail-Closed
    with pytest.raises(PlcDriverConfigError, match="OCTAL_INVALID"):
        validate_plc_driver_payload(
            {
                "ports": [{"name": "FX3U", "driver": "mitsubishi_fx3u_eth", "ip": "192.168.1.10"}],
                "widgets": [{"kind": "bit_lamp", "device": "FX3U", "address": "X8"}],
            }
        )

    # 4. 串口 COM 越界与非法波特率 Fail-Closed 拦截；同时校验已反汇编实证的低波特率 1200/2400/4800 真值码
    with pytest.raises(PlcDriverConfigError, match="COM"):
        validate_plc_driver_payload(
            {
                "ports": [{"name": "RTU", "driver": "modbus_rtu", "interface": "serial", "com_port": 9}],
            }
        )
    for bad_baud in (0, 7777, 999999):
        with pytest.raises(PlcDriverConfigError, match="波特率"):
            validate_plc_driver_payload(
                {
                    "ports": [{"name": "RTU", "driver": "modbus_rtu", "interface": "serial", "com_port": 1, "baud_rate": bad_baud}],
                }
            )
    for baud, exp_code in ((1200, 7), (2400, 8), (4800, 0), (9600, 1), (19200, 2), (115200, 5)):
        norm = validate_plc_driver_payload(
            {"ports": [{"name": "RTU", "driver": "modbus_rtu", "interface": "serial", "com_port": 1, "baud_rate": baud}]}
        )
        assert norm["ports"][0]["baud_rate_code"] == exp_code


def test_generic_ebpro_discovery_no_hardcoded_kinco() -> None:
    src_probe = (ROOT / "studio" / "backend" / "ebpro_env_probe.py").read_text(encoding="utf-8")
    src_plugin = (ROOT / "studio" / "backend" / "plugins" / "weintek_ebpro.py").read_text(encoding="utf-8")
    src_kb = (ROOT / "studio" / "backend" / "fae_knowledge.py").read_text(encoding="utf-8")
    src_harv = (ROOT / "studio" / "tools" / "driver_harvester.py").read_text(encoding="utf-8")
    assert ("D:" + chr(92) + "Kinco") not in src_probe
    assert ("D:" + chr(92) + "Kinco") not in src_plugin
    assert ("D:" + chr(92) + "Kinco") not in src_kb
    assert ("D:" + chr(92) + "Kinco") not in src_harv
    res = probe_ebpro_environment()
    assert res["ok"] is True


@pytest.mark.skipif(
    not (SUPEREBPRO_PY.is_file() and (ROOT / "assets" / "templates" / "template_1024x600.emtp").is_file()),
    reason="requires local template_1024x600.emtp and superebpro runtime",
)
def test_emtp_classic_hmi_template_and_serial_build(tmp_path: Path) -> None:
    """验证 DEFAULT_TEMPLATE_EMTP 真实存在且经典屏 .emtp 多驱动/串口构建与落盘回读通过。"""
    from studio.backend.weintek_codec.plc_driver_builder import DEFAULT_TEMPLATE_EMTP

    assert DEFAULT_TEMPLATE_EMTP.is_file(), f"经典屏模板不存在: {DEFAULT_TEMPLATE_EMTP}"
    out_emtp = tmp_path / "classic_mt8102ie.emtp"
    res = build_plc_project_from_template(
        out_emtp,
        {
            "ports": [
                {"name": "FX5U", "driver": "mitsubishi_fx5u_eth", "ip": "192.168.1.20"},
                {"name": "RTU_1", "driver": "modbus_rtu", "interface": "serial", "com_port": 1, "baud_rate": 9600, "parity": "none", "station": 1},
            ],
            "widgets": [
                {"window_id": 10, "kind": "numeric_display", "device": "FX5U", "address": "D100", "rect": [40, 60, 200, 110]},
                {"window_id": 10, "kind": "numeric_display", "device": "RTU_1", "address": "4x-10", "rect": [240, 60, 400, 110]},
            ],
            "alarms": [
                {"kind": "bit", "device": "FX5U", "address": "M10", "message": "FX5U Fault"},
            ],
        },
    )
    assert res["ok"] is True and out_emtp.is_file()
    dids = set(res["readback"]["driver_ids_on_disk"])
    assert {255, 278, 4}.issubset(dids)
    assert 54 not in dids


@pytest.mark.skipif(
    not (SUPEREBPRO_PY.is_file() and DEFAULT_TEMPLATE_CMTP.is_file()),
    reason="requires local template_cmt3169x and superebpro runtime",
)
def test_export_editable_multi_plc_and_serial_disk_readback(tmp_path: Path) -> None:
    """验证原先会直接崩在 superebpro 的多品牌/串口/外部 PLC 报警取样工程现已全链路落盘闭环。"""
    ir = {
        "project": {
            "name": "MultiPLC_Verify",
            "model_id": 158,
            "model_name": "cMT3169X",
            "resolution": {"width": 1920, "height": 1080},
            "startup_window": 10,
        },
        "devices": [
            {"id": "d0", "name": "Local HMI", "driver": "local_hmi"},
            {"id": "d1", "name": "S7_SMART", "driver": "siemens_s7_200_smart", "ip": "192.168.10.11"},
            {"id": "d2", "name": "FX5U", "driver": "mitsubishi_fx5u_eth", "ip": "192.168.10.12"},
            {"id": "d3", "name": "KEYENCE", "driver": "keyence_kv_eth", "ip": "192.168.10.14"},
            {"id": "d4", "name": "RTU_COM1", "driver": "modbus_rtu", "interface": "serial", "com_port": 1, "baud_rate": 19200, "parity": "even", "station": 2},
        ],
        "tags": [
            {"name": "FX_D200", "device": "FX5U", "address": "D200"},
            {"name": "KV_DM10", "device": "KEYENCE", "address": "DM10"},
        ],
        "windows": [
            {
                "id": 10,
                "title": "Main",
                "window_group": "normal",
                "width": 1920,
                "height": 1080,
                "widgets": [
                    {"id": "w1", "kind": "numeric_display", "device": "S7_SMART", "address": "VW100", "rect": [40, 60, 220, 110]},
                    {"id": "w2", "kind": "bit_switch", "device": "FX5U", "address": "M10", "rect": [240, 60, 420, 110]},
                    {"id": "w3", "kind": "numeric_display", "device": "KEYENCE", "address": "DM100", "rect": [440, 60, 620, 110]},
                    {"id": "w4", "kind": "numeric_display", "device": "RTU_COM1", "address": "4x-100", "rect": [640, 60, 820, 110]},
                ],
            }
        ],
        "subsystems": {
            "alarms": [
                {"kind": "bit", "device": "FX5U", "address": "M20", "message": "FX5U Fault"},
                {"kind": "word", "device": "S7_SMART", "address": "VW200", "condition": "gt", "threshold": 90, "message": "SMART High"},
            ],
            "sampling": [
                {"name": "DL_FX", "device": "FX5U", "address": "D300", "interval_sec": 1.0, "channels": [{"name": "T1", "type": "uint16"}]},
            ],
        },
    }
    out_cmtp = tmp_path / "multi_plc_out.cmtp"
    exp = WeintekEbproPlugin().export_editable(ir, out_cmtp)
    assert exp["ok"] is True
    assert out_cmtp.is_file()
    arch = read_weintek_archive(out_cmtp)
    sc = arch["scene"]
    dids = {int(d["driver_id"]) for d in sc["devices"] if d.get("driver_id") is not None}
    assert {255, 427, 278, 164, 4}.issubset(dids), f"driver_ids mismatch: {dids}"
    assert 381 not in dids, "禁止生成错误的 S7-200 SMART 驱动号 381"
    assert 54 not in dids, "禁止把 MODBUS RTU(4) 错写成 MODBUS Server(54)"
    assert len(sc.get("datalogs") or []) >= 1
    assert len(sc.get("alarms") or []) >= 2


@pytest.mark.skipif(
    not (SUPEREBPRO_PY.is_file() and (ROOT / "experiments/samples_public_plc/omron_smc2/EBProject1.cmtp").is_file()),
    reason="requires symbolic seed samples and superebpro runtime",
)
def test_symbolic_seed_w20_builder_277_445_121(tmp_path: Path) -> None:
    """验证 CODESYS 277 / 欧姆龙 445 / 罗克韦尔 121 三大符号驱动均能安全生成 W20 并落盘回读通过。"""
    seeds = [
        (277, ROOT / "experiments/out/prod_3169x/cmt3169x_25d_twin.cmtp"),
        (445, ROOT / "experiments/samples_public_plc/omron_smc2/EBProject1.cmtp"),
        (121, ROOT / "experiments/samples_public_plc/rockwell_l5x/EBProject1.cmtp"),
    ]
    for exp_did, sp in seeds:
        if not sp.is_file():
            continue
        out_p = tmp_path / f"sym_{exp_did}.cmtp"
        res = build_hmi_from_symbolic_seed(sp, out_p, max_tags_per_page=4, max_pages=1)
        assert res["ok"] is True
        assert res["driver_id"] == exp_did
        assert res["created_window_ids"]
        assert res["new_widget_count"] >= 1
