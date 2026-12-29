# -*- coding: utf-8 -*-
"""P3-4 / EXP-RE-03 单元测试：Clean-Room CDataLog 解析、能力门禁与 pt=41/pt=57 动态索引标定。"""
from __future__ import annotations

import ast
import os
from pathlib import Path

import pytest

from studio.backend.weintek_codec import (
    DATALOG_CALIBRATION_META,
    parse_datalogs,
    patch_widget_datalog_index,
    read_weintek_archive,
    read_widget_datalog_index,
    validate_datalogs,
)

ROOT = Path(__file__).resolve().parents[2]
EXPORT_PROBE = ROOT / "research_refs" / "botu_doc" / "data" / "export_probe" / "export_probe_c1024.cmtp"
HMITEST = ROOT / "demo" / "anli" / "HmiTest.cmtp"
TREND_BIN = ROOT / "studio" / "backend" / "data" / "native_profiles" / "trend_display_flat_492.bin"
HIST_BIN = ROOT / "studio" / "backend" / "data" / "native_profiles" / "event_display_flat_492.bin"


def _has_aes_key() -> bool:
    return len(os.environ.get("WEINVIEW_CMTP_AES_KEY", "")) == 16


def test_p34_clean_room_zero_superebpro_dependency() -> None:
    codec_dir = ROOT / "studio" / "backend" / "weintek_codec"
    py_files = sorted(codec_dir.glob("*.py"))
    assert len(py_files) >= 7
    for p in py_files:
        tree = ast.parse(p.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert "superebpro" not in alias.name
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert "superebpro" not in node.module


def test_p34_parse_datalogs_empty_stream() -> None:
    assert parse_datalogs(b"\x00" * 64) == []


def test_p34_calibration_meta_honest_uncalibrated() -> None:
    assert DATALOG_CALIBRATION_META["pt41_trend_display"]["y_axis_min"] == "calibrated_verified_497"
    assert DATALOG_CALIBRATION_META["pt41_trend_display"]["y_axis_max"] == "calibrated_verified_497"
    assert DATALOG_CALIBRATION_META["pt41_trend_display"]["channel_colors"] == "calibrated_verified_497"
    assert DATALOG_CALIBRATION_META["pt57_history_data_display"]["column_widths"] == "uncalibrated"


def test_p34_validate_datalogs_all_gates() -> None:
    # 1) 超过 16 通道 -> TREND_CHANNELS_EXCEED_LIMIT
    over = [{"name": "G1", "interval_ms": 1000, "channels": [{"name": f"C{i}", "data_type": "uint16", "address": f"LW{i}"} for i in range(17)]}]
    r_over = validate_datalogs(over, target_ext=".cmtp")
    assert not r_over["ok"]
    assert any(e["code"] == "TREND_CHANNELS_EXCEED_LIMIT" for e in r_over["errors"])

    # 2) 非数值通道 Bool / String -> IR_TREND_TAG_NON_NUMERIC
    non_num = [{"name": "G1", "interval_ms": 1000, "channels": [{"name": "Flag", "data_type": "bool", "address": "LB0"}]}]
    r_nn = validate_datalogs(non_num, target_ext=".cmtp")
    assert not r_nn["ok"]
    assert any(e["code"] == "IR_TREND_TAG_NON_NUMERIC" for e in r_nn["errors"])

    # 3) 周期 < 100ms -> warning TREND_SAMPLING_MS_LOW
    fast = [{"name": "G1", "interval_ms": 50, "channels": [{"name": "T", "data_type": "uint16", "address": "LW10"}]}]
    r_fast = validate_datalogs(fast, target_ext=".cmtp")
    assert r_fast["ok"]
    assert any(w["code"] == "TREND_SAMPLING_MS_LOW" for w in r_fast["warnings"])

    # 4) 重名 -> DATALOG_DUPLICATE_NAME
    dup = [
        {"name": "LogA", "interval_ms": 1000, "channels": [{"name": "C0", "data_type": "uint16", "address": "LW0"}]},
        {"name": "LogA", "interval_ms": 1000, "channels": [{"name": "C1", "data_type": "uint16", "address": "LW2"}]},
    ]
    r_dup = validate_datalogs(dup, target_ext=".cmtp")
    assert not r_dup["ok"]
    assert any(e["code"] == "DATALOG_DUPLICATE_NAME" for e in r_dup["errors"])

    # 5) .emtp 严格连续字通过 (16b=+1, 32b=+2)
    emtp_ok = [{
        "name": "G_ok",
        "device_name": "Local HMI",
        "interval_ms": 1000,
        "channels": [
            {"name": "A", "data_type": "uint16", "address": "LW100", "device_name": "Local HMI"},
            {"name": "B", "data_type": "float32", "address": "LW101", "device_name": "Local HMI"},
            {"name": "C", "data_type": "uint16", "address": "LW103", "device_name": "Local HMI"},
        ],
    }]
    assert validate_datalogs(emtp_ok, target_ext=".emtp")["ok"]

    # 6) .emtp 非连续 / 符号地址阻断，.cmtp 放行
    non_contig = [{
        "name": "G_nc",
        "device_name": "PLC1",
        "interval_ms": 1000,
        "channels": [
            {"name": "A", "data_type": "float32", "address": "DB1.Temp", "device_name": "PLC1"},
            {"name": "B", "data_type": "float32", "address": "DB2.Press", "device_name": "PLC2"},
        ],
    }]
    r_emtp_bad = validate_datalogs(non_contig, target_ext=".emtp")
    assert not r_emtp_bad["ok"]
    assert any(e["code"] == "CAP_TREND_EMTP_NONCONTIGUOUS_UNSUPPORTED" for e in r_emtp_bad["errors"])
    assert validate_datalogs(non_contig, target_ext=".cmtp")["ok"]


def test_p34_widget_datalog_index_roundtrip_on_profile_bins() -> None:
    tb = TREND_BIN.read_bytes()
    assert read_widget_datalog_index(tb, 41) == 0
    tb_p = patch_widget_datalog_index(tb, 41, 4)
    assert len(tb_p) == len(tb)
    assert read_widget_datalog_index(tb_p, 41) == 4

    hb = HIST_BIN.read_bytes()
    # event_display_flat_492.bin (pt=57) 的真实 type_params.datalog_index (raw_0x39[4:8]) 为 5
    assert read_widget_datalog_index(hb, 57) == 5
    hb_p = patch_widget_datalog_index(hb, 57, 2)
    assert len(hb_p) == len(hb)
    assert read_widget_datalog_index(hb_p, 57) == 2

    with pytest.raises(ValueError):
        patch_widget_datalog_index(hb, 57, 300)


@pytest.mark.skipif(not (_has_aes_key() and EXPORT_PROBE.is_file()), reason="export_probe 或密钥不可用")
def test_p34_archive_reader_export_probe_datalog() -> None:
    doc = read_weintek_archive(EXPORT_PROBE)
    dls = doc["scene"]["datalogs"]
    assert len(dls) == 1
    assert dls[0]["name"] == "MainTrendLog"
    assert dls[0]["history_folder"] == "log_main"
    assert dls[0]["interval_ms"] == 1000


@pytest.mark.skipif(not (_has_aes_key() and HMITEST.is_file()), reason="HmiTest 或密钥不可用")
def test_p34_archive_reader_hmitest_two_datalogs_and_pt57() -> None:
    doc = read_weintek_archive(HMITEST)
    dls = doc["scene"]["datalogs"]
    assert len(dls) == 2
    assert dls[0]["history_folder"] == "log000"
    assert dls[1]["history_folder"] == "log001"
    w23 = next(w for w in doc["scene"]["windows"] if w["id"] == 23)
    pt57_idxs = [o.get("datalog_index") for o in w23["objects"] if o["part_type"] == 57]
    assert pt57_idxs == [0, 1]
