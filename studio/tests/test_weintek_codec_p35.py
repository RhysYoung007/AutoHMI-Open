# -*- coding: utf-8 -*-
"""P3-5 / EXP-RE-04 单元测试：Clean-Room 报警/配方编解码器、全门禁与 archive_reader 集成。"""
from __future__ import annotations

import ast
import os
from pathlib import Path

import pytest

from studio.backend.weintek_codec import (
    EVENT_LOG_CALIBRATION_META,
    RECIPE_VIEW_CALIBRATION_META,
    parse_alarms,
    parse_recipes,
    read_recipe_view_table_name,
    read_weintek_archive,
    validate_alarms,
    validate_recipes,
)

ROOT = Path(__file__).resolve().parents[2]
EXPORT_PROBE = ROOT / "research_refs" / "botu_doc" / "data" / "export_probe" / "export_probe_c1024.cmtp"
HMITEST = ROOT / "demo" / "anli" / "HmiTest.cmtp"


def _has_aes_key() -> bool:
    return len(os.environ.get("WEINVIEW_CMTP_AES_KEY", "")) == 16


def test_p35_clean_room_zero_superebpro_dependency() -> None:
    codec_dir = ROOT / "studio" / "backend" / "weintek_codec"
    py_files = sorted(codec_dir.glob("*.py"))
    assert len(py_files) >= 9
    for p in py_files:
        tree = ast.parse(p.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert "superebpro" not in alias.name
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert "superebpro" not in node.module


def test_p35_empty_streams_and_honest_uncalibrated() -> None:
    assert parse_alarms(b"\x00" * 64) == []
    assert parse_recipes(b"\x00" * 64) == []
    assert read_recipe_view_table_name(b"\x00" * 32) is None
    assert RECIPE_VIEW_CALIBRATION_META["pt67_recipe_view"]["recipe_name"] == "uncalibrated"
    assert EVENT_LOG_CALIBRATION_META["ceventlog_record"]["exact_threshold_offset"] == "calibrated_verified_497"


def test_p35_validate_alarms_all_gates() -> None:
    # 1) 位报警非 ON/OFF 报错
    r_bit = validate_alarms([{"event_id": 1, "mode": "bit", "condition": ">", "message": "故障"}])
    assert not r_bit["ok"]
    assert any(e["code"] == "ALARM_BIT_CONDITION_INVALID" for e in r_bit["errors"])

    # 2) 字报警 6 种比较符全通过，缺 threshold 报错
    word_ok = [
        {"event_id": i, "mode": "word", "condition": c, "threshold": 50, "message": "超限"}
        for i, c in enumerate(("<", ">", "==", "!=", ">=", "<="))
    ]
    assert validate_alarms(word_ok)["ok"]
    r_th = validate_alarms([{"event_id": 1, "mode": "word", "condition": ">", "threshold": None, "message": "超限"}])
    assert any(e["code"] == "ALARM_WORD_THRESHOLD_REQUIRED" for e in r_th["errors"])

    # 3) 重复 event_id + 超 12 汉字截断告警 + .emtp 符号地址阻断 vs .cmtp 放行
    r_dup = validate_alarms([
        {"event_id": 7, "mode": "bit", "condition": "ON", "message": "一二三四五六七八九十甲乙丙"},
        {"event_id": 7, "mode": "bit", "condition": "OFF", "message": "正常", "address": "PLC.DB1.Alarm"},
    ], target_ext=".emtp")
    assert not r_dup["ok"]
    codes = {e["code"] for e in r_dup["errors"]}
    assert "ALARM_DUPLICATE_EVENT_ID" in codes
    assert "CAP_ALARM_EMTP_SYMBOLIC_UNSUPPORTED" in codes
    assert any(w["code"] == "ALARM_MESSAGE_TRUNCATION_RISK" for w in r_dup["warnings"])

    r_cmtp = validate_alarms([
        {"event_id": 1, "mode": "bit", "condition": "ON", "message": "告警", "address": "PLC.DB1.Alarm"}
    ], target_ext=".cmtp")
    assert r_cmtp["ok"]


def test_p35_validate_recipes_all_gates() -> None:
    # 1) ascii 列含中文阻断，unicode 列放行
    bad_ascii = [{
        "name": "T1",
        "fields": [{"name": "Name", "data_type": "ascii", "storage_size": 20}],
        "rows": [{"Name": "标准配方"}],
    }]
    r_bad = validate_recipes(bad_ascii)
    assert not r_bad["ok"]
    assert any(e["code"] == "RECIPE_ASCII_NON_ASCII_FORBIDDEN" for e in r_bad["errors"])

    ok_uni = [{
        "name": "T1",
        "fields": [{"name": "Name", "data_type": "unicode", "storage_size": 40, "min_value": 0, "max_value": 10}],
        "rows": [{"Name": "标准配方"}],
    }]
    assert validate_recipes(ok_uni)["ok"]

    # 2) 列数 > 32 & 重名表拦截
    too_many = [
        {"name": "Dup", "fields": [{"name": f"C{i}", "data_type": "uint16", "storage_size": 2} for i in range(33)], "rows": []},
        {"name": "Dup", "fields": [{"name": "A", "data_type": "uint16", "storage_size": 2}], "rows": []},
    ]
    r_tm = validate_recipes(too_many)
    codes = {e["code"] for e in r_tm["errors"]}
    assert "RECIPE_COLUMNS_EXCEED_LIMIT" in codes
    assert "RECIPE_DUPLICATE_TABLE_NAME" in codes


@pytest.mark.skipif(not (_has_aes_key() and EXPORT_PROBE.is_file()), reason="export_probe 或密钥不可用")
def test_p35_archive_reader_export_probe_alarms_and_recipes() -> None:
    doc = read_weintek_archive(EXPORT_PROBE)
    sc = doc["scene"]
    assert len(sc["alarms"]) == 3
    assert sc["alarms"][0]["address"] == "LB7911"
    assert len(sc["recipes"]) == 1
    rcp = sc["recipes"][0]
    assert rcp["name"] == "ProcessPreset"
    assert rcp["row_count"] == 2
    assert rcp["rows"][0]["PresetName"] == "Standard"
    assert rcp["rows"][0]["TargetSpeed"] == "60"
    assert rcp["rows"][0]["LimitHigh"] == "85"
    assert rcp["rows"][1]["PresetName"] == "HighSpeed"
    assert rcp["rows"][1]["TargetSpeed"] == "90"
    assert rcp["rows"][1]["LimitHigh"] == "95"


@pytest.mark.skipif(not (_has_aes_key() and HMITEST.is_file()), reason="HmiTest 或密钥不可用")
def test_p35_archive_reader_hmitest_alarms_and_recipes() -> None:
    doc = read_weintek_archive(HMITEST)
    sc = doc["scene"]
    assert len(sc["alarms"]) == 2
    assert len(sc["recipes"]) >= 1
    assert sc["recipes"][0]["name"] == "recipe"
    assert sc["recipes"][0]["row_count"] == 5
