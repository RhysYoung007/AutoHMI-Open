# -*- coding: utf-8 -*-
"""V3 第 2 轮回归单测：CEventLog 6 种字条件精确回读、OperationLog 存储介质、UAC/索引寄存器/全局控制、0 警告字体与 AIM-3000 视觉修复。"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio.backend.hmi_doctor import diagnose_project
from studio.backend.phase3b_subsystems_builder import build_phase3b_subsystems_project
from studio.backend.plugins.weintek_ebpro import SUPEREBPRO_PY
from studio.backend.weintek_codec import container
from studio.backend.weintek_codec.archive_reader import read_weintek_archive
from studio.backend.weintek_codec.ebpro_advanced_codec import (
    INDEX_REG_TO_LW,
    extract_index_register_usage,
    index_reg_to_sys_lw,
    parse_uac_accounts,
)
from studio.backend.weintek_codec.event_log_codec import EVENT_LOG_CALIBRATION_META, parse_alarms
from studio.backend.weintek_codec.operation_log_codec import (
    patch_operation_log_settings,
    read_operation_log_settings,
)
from studio.backend.weintek_codec.plc_driver_builder import (
    DEFAULT_TEMPLATE_CMTP,
    PlcDriverConfigError,
    build_plc_project_from_template,
    validate_plc_driver_payload,
)
from studio.backend.weintek_codec.recipe_codec import parse_recipes


def test_index_register_lw92xx_truth_table_and_doctor_guard() -> None:
    """校验 EBPro 索引寄存器真值表（Index 0..15 → LW-9200..9215 16位，Index 16..31 → LW-9230..9260 步长2 32位）。"""
    assert len(INDEX_REG_TO_LW) == 32
    assert index_reg_to_sys_lw(0) == "LW-9200"
    assert index_reg_to_sys_lw(15) == "LW-9215"
    assert index_reg_to_sys_lw(16) == "LW-9230"
    assert index_reg_to_sys_lw(17) == "LW-9232"
    assert index_reg_to_sys_lw(31) == "LW-9260"
    assert index_reg_to_sys_lw(32) is None

    # 索引寄存器越界必须被 plc_driver_builder 和 hmi_doctor 拦截
    with pytest.raises(PlcDriverConfigError, match="INDEX_REG_OUT_OF_RANGE"):
        validate_plc_driver_payload(
            {
                "ports": [{"name": "FX5U", "driver": "mitsubishi_fx5u_eth", "ip": "192.168.1.10"}],
                "widgets": [{"kind": "numeric_display", "device": "FX5U", "address": "D100", "index_reg": 40}],
            }
        )

    ir_bad = {
        "project": {"resolution": {"width": 1920, "height": 1080}},
        "windows": [
            {
                "id": 10,
                "widgets": [
                    {"id": "w_bad_idx", "kind": "numeric_display", "rect": [40, 40, 200, 90], "address": "LW100", "props": {"index_reg": 99}}
                ],
            }
        ],
        "subsystems": {"uac_accounts": {"duplicate_users": ["ops"]}},
    }
    diag = diagnose_project(ir_bad)
    cats = {i["category"] for i in diag["issues"]}
    assert "index_register" in cats
    assert "uac_security" in cats


@pytest.mark.skipif(not DEFAULT_TEMPLATE_CMTP.is_file(), reason="template_cmt3169x not present")
def test_operation_log_storage_medium_roundtrip() -> None:
    """校验 Section17.a 操作日志存储介质（hmi_memory / usb1 / usb2 / sd_card）原位切换与回读。"""
    raw = DEFAULT_TEMPLATE_CMTP.read_bytes()
    cf = container.unpack_bytes(raw)
    orig = read_operation_log_settings(cf.stream)
    assert orig is not None
    assert orig.storage_location == "hmi_memory"

    patched, ver_sd = patch_operation_log_settings(cf.stream, enabled=True, max_records=2500, storage_location="sd_card")
    assert ver_sd.enabled is True
    assert ver_sd.max_records == 2500
    assert ver_sd.storage_location == "sd_card"
    assert ver_sd.flags_b2 == 2

    reverted, ver_hmi = patch_operation_log_settings(patched, enabled=False, max_records=1000, storage_location="hmi_memory")
    assert ver_hmi.storage_location == "hmi_memory"
    assert ver_hmi.flags_b2 == 255
    assert len(reverted) == len(cf.stream)

    with pytest.raises(ValueError, match="OPLOG_STORAGE_INVALID"):
        patch_operation_log_settings(cf.stream, storage_location="floppy_disk")


@pytest.mark.skipif(not DEFAULT_TEMPLATE_CMTP.is_file(), reason="template_cmt3169x not present")
def test_uac_accounts_cleanroom_parse_no_plaintext_password() -> None:
    """校验 Clean-Room 读取 Section14 UAC 账户元数据且严禁返回明文密码字段。"""
    cf = container.unpack_bytes(DEFAULT_TEMPLATE_CMTP.read_bytes())
    uac = parse_uac_accounts(cf.stream)
    assert uac["found"] is True
    assert uac["account_count"] >= 1
    assert any(a["username"] == "admin" for a in uac["accounts"])
    for acct in uac["accounts"]:
        assert "password" not in acct, "安全红线：禁止返回明文密码字段"
        assert "is_weak_password" in acct


@pytest.mark.skipif(
    not (SUPEREBPRO_PY.is_file() and DEFAULT_TEMPLATE_CMTP.is_file()),
    reason="requires template_cmt3169x and superebpro runtime",
)
def test_ceventlog_all_6_word_conditions_and_2_bit_conditions_exact_readback(tmp_path: Path) -> None:
    """反作弊验证：写入 2 个位报警 (ON/OFF) + 全部 6 种字报警 (==/!=/</>/<=/>=) 与 IEEE-754 浮点阈值，磁盘二次回读 100% 精确一致。"""
    assert EVENT_LOG_CALIBRATION_META["ceventlog_record"]["status"] == "calibrated_verified_497"
    out_cmtp = tmp_path / "all6_word_alarms.cmtp"
    res = build_phase3b_subsystems_project(
        out_cmtp,
        model_id_or_name=158,
        recipes=[
            {"name": "Table_A", "columns": [{"name": "Speed", "data_type": "uint16"}], "rows": [{"Speed": 300}]},
            {"name": "Table_B", "columns": [{"name": "Temp", "data_type": "float32"}], "rows": [{"Temp": 88.5}]},
        ],
        alarms=[
            {"mode": "bit", "address": "LB10", "condition": "ON", "message": "急停触发"},
            {"mode": "bit", "address": "LB11", "condition": "OFF", "message": "安全门断开"},
            {"mode": "word", "address": "LW100", "condition": "==", "threshold": 12.5, "message": "等于阈值"},
            {"mode": "word", "address": "LW101", "condition": "!=", "threshold": 25.0, "message": "不等阈值"},
            {"mode": "word", "address": "LW102", "condition": ">", "threshold": 85.25, "message": "超上限"},
            {"mode": "word", "address": "LW103", "condition": "<", "threshold": 10.5, "message": "低于下限"},
            {"mode": "word", "address": "LW104", "condition": ">=", "threshold": 120.0, "message": "达警戒值"},
            {"mode": "word", "address": "LW105", "condition": "<=", "threshold": 5.25, "message": "低液位"},
        ],
        datalogs=[
            {
                "name": "MultiRangeLog",
                "address": "LW200",
                "interval_ms": 1000,
                "channels": [{"name": "HVLD", "data_type": "uint16"}, {"name": "BPM", "data_type": "uint16"}],
            }
        ],
        operation_log={"enabled": True, "max_records": 2000, "storage_location": "sd_card"},
    )
    assert res["ok"] is True
    assert res["disk_readback"]["operation_log"]["storage_location"] == "sd_card"
    assert res["disk_readback"]["operation_log"]["flags_b2"] == 2

    cf = container.unpack_bytes(out_cmtp.read_bytes())
    alarms = parse_alarms(cf.stream, cf.info.archive_version)
    by_msg = {a.message: a for a in alarms}
    assert by_msg["急停触发"].mode == "bit" and by_msg["急停触发"].condition == "ON" and by_msg["急停触发"].threshold is None
    assert by_msg["安全门断开"].mode == "bit" and by_msg["安全门断开"].condition == "OFF" and by_msg["安全门断开"].threshold is None
    for msg, exp_cond, exp_th in [
        ("等于阈值", "==", 12.5),
        ("不等阈值", "!=", 25.0),
        ("超上限", ">", 85.25),
        ("低于下限", "<", 10.5),
        ("达警戒值", ">=", 120.0),
        ("低液位", "<=", 5.25),
    ]:
        a = by_msg[msg]
        assert a.mode == "word", f"{msg} 应为 word"
        assert a.condition == exp_cond, f"{msg} condition={a.condition!r} != {exp_cond!r}"
        assert a.threshold == pytest.approx(exp_th, abs=1e-6), f"{msg} threshold={a.threshold} != {exp_th}"

    recs = parse_recipes(cf.stream, cf.info.archive_version)
    assert [(r.table_id, r.name) for r in recs] == [(1, "Table_A"), (2, "Table_B")]


@pytest.mark.skipif(
    not (SUPEREBPRO_PY.is_file() and DEFAULT_TEMPLATE_CMTP.is_file()),
    reason="requires template_cmt3169x and superebpro runtime",
)
def test_plc_driver_builder_index_reg_and_uac_users_write_readback(tmp_path: Path) -> None:
    """验证索引寄存器间接寻址与自定义 UAC 账户写入后磁盘回读完全一致。"""
    out_cmtp = tmp_path / "idx_uac.cmtp"
    res = build_plc_project_from_template(
        out_cmtp,
        {
            "ports": [{"name": "FX5U", "driver": "mitsubishi_fx5u_eth", "ip": "192.168.10.22"}],
            "widgets": [
                {"window_id": 10, "kind": "numeric_display", "device": "FX5U", "address": "D100", "index_reg": 3, "rect": [40, 40, 220, 90]},
            ],
            "uac_users": [
                {"username": "admin", "password": "StrongAdm#2026"},
                {"username": "QA_Engineer", "password": "GmpQa#2026"},
            ],
        },
    )
    assert res["ok"] is True
    arch = read_weintek_archive(out_cmtp)
    uac = arch["scene"]["uac_accounts"]
    assert uac["found"] is True
    names = {a["username"]: a for a in uac["accounts"]}
    assert "QA_Engineer" in names
    assert names["admin"]["is_weak_password"] is False
    assert names["QA_Engineer"]["is_weak_password"] is False
