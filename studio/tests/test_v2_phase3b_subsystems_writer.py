# -*- coding: utf-8 -*-
"""V2-Phase3B-Fix 全量 5 场景 + 边界负例 + 语料覆盖率单元测试。

覆盖范围：
  - 场景 1：cMT3169X (T4, .cmtp) 4 大子系统 + 多表配方 + 6 种字报警条件 + 周期/触发双取样
            + 前台真实检视控件 (pt=67/50/41/57/69) + 落盘 doctor 诚实扫描 + pt=41/57 datalog_index 0/1/2 回读修补；
  - 场景 2：MT8102iE (T1, .emtp) 从零写入 4 大子系统 + a_ver=3 操作日志 + .emtp 连续地址/符号报警/64-bit 门禁；
  - 场景 3：真实西门子 535 (PLC_10) 叠加 4 大子系统 + 新建 W22 看板 + 保留原驱动与既有 DataLog_0；
  - 场景 4：真实汇川 627 (AutoShop) 叠加 4 大子系统 + 新建 W22 看板 + 保留原驱动；
  - 场景 5：边界负例矩阵 + parse_ebpro_compile_output 警告/分段错误解析 + 单变量 A/B 操作日志真值 + 42 模板/93 实机 >=95% 覆盖率。
"""
from __future__ import annotations

import os

import hashlib
from pathlib import Path

import pytest

from studio.backend.phase3b_subsystems_builder import (
    SubsystemCapabilityError,
    build_phase3b_subsystems_project,
    gate_subsystems_for_model,
)
from studio.backend.plugins.weintek_ebpro import parse_ebpro_compile_output
from studio.backend.weintek_codec import container
from studio.backend.weintek_codec.archive_patcher import _scan_win_markers
from studio.backend.weintek_codec.datalog_codec import (
    _find_datalog_index_offsets,
    parse_datalogs,
    patch_widget_datalog_index,
    read_widget_datalog_index,
    validate_datalogs,
)
from studio.backend.weintek_codec.event_log_codec import parse_alarms, validate_alarms
from studio.backend.weintek_codec.operation_log_codec import (
    patch_operation_log_settings,
    read_operation_log_settings,
)
from studio.backend.weintek_codec.recipe_codec import parse_recipes, validate_recipes
from studio.backend.weintek_codec.symbol_tag_codec import parse_devices_and_tags

REPO_ROOT = Path(__file__).resolve().parents[2]
TPL_3169X = REPO_ROOT / "assets" / "templates" / "template_cmt3169x_1920x1080.cmtp"
TPL_DIR = REPO_ROOT / "assets" / "templates"
OPLOG_AB_OFF = REPO_ROOT / "experiments" / "samples" / "oplog_ab_pair" / "pure_oplog_off.cmtp"
OPLOG_AB_ON = REPO_ROOT / "experiments" / "samples" / "oplog_ab_pair" / "pure_oplog_on.cmtp"
SIEMENS_535_SAMPLE = REPO_ROOT / "experiments" / "samples_public_plc" / "siemens_tia" / "PLC_10" / "EBProject1.cmtp"

EXT_DEMO_ROOT = Path(os.environ.get("WEINVIEW_SAMPLE_PATH", "C:/Path/To/Sample"))
OPLOG_SAMPLE = EXT_DEMO_ROOT / "PLC16_OP101#HMI0823.cmtp"
INOVANCE_627_SAMPLE = EXT_DEMO_ROOT / "2Inovance" / "sample_inovance_tags" / "sample_inovance_tags.cmtp"
DATALOG_TRIG_SAMPLE = EXT_DEMO_ROOT / "HMI-Case" / "历史资料" / "历史资料.cmtp"


def _sample_recipes() -> list[dict]:
    return [
        {
            "name": "ProcessRecipe",
            "fields": [
                {"name": "TempSP", "data_type": "float32", "decimals": 1, "default_value": "120.5"},
                {"name": "SpeedSP", "data_type": "uint16", "default_value": "800"},
                {"name": "RecipeLabel", "data_type": "unicode", "storage_size": 16, "default_value": "STD"},
            ],
            "rows": [
                {"TempSP": "120.5", "SpeedSP": "800", "RecipeLabel": "STD"},
                {"TempSP": "155.0", "SpeedSP": "1200", "RecipeLabel": "FAST"},
            ],
        },
        {
            "name": "CalibRecipe",
            "fields": [
                {"name": "OffsetX", "data_type": "int16", "default_value": "0"},
                {"name": "GainK", "data_type": "float32", "decimals": 2, "default_value": "1.00"},
            ],
            "rows": [{"OffsetX": "5", "GainK": "1.05"}],
        },
    ]


def _sample_alarms_all_conds() -> list[dict]:
    return [
        {"event_id": 0, "mode": "bit", "condition": "ON", "address": "LB10", "category": 0, "message": "急停触发"},
        {"event_id": 1, "mode": "word", "condition": "==", "threshold": 99.0, "address": "LW100", "category": 1, "message": "故障码99"},
        {"event_id": 2, "mode": "word", "condition": "!=", "threshold": 0.0, "address": "LW101", "category": 1, "message": "状态异常"},
        {"event_id": 3, "mode": "word", "condition": "<", "threshold": 5.0, "address": "LW102", "category": 1, "message": "液位偏低"},
        {"event_id": 4, "mode": "word", "condition": ">", "threshold": 85.0, "address": "LW103", "category": 1, "message": "温度超限"},
        {"event_id": 5, "mode": "word", "condition": "<=", "threshold": 10.0, "address": "LW104", "category": 1, "message": "压力过低"},
        {"event_id": 6, "mode": "word", "condition": ">=", "threshold": 200.0, "address": "LW105", "category": 1, "message": "电流过载"},
    ]


def _sample_datalogs() -> list[dict]:
    return [
        {
            "name": "TempLog",
            "mode": "periodic",
            "address": "LW200",
            "interval_ms": 1000,
            "history_folder": "process_log",
            "retention_days": 7,
            "channels": [
                {"name": "TempA", "address": "LW200", "data_type": "uint16"},
                {"name": "TempB", "address": "LW201", "data_type": "float32"},
            ],
        },
        {
            "name": "BatchTrigLog",
            "mode": "bit_trigger",
            "address": "LW220",
            "trigger_address": "LB20",
            "history_folder": "trig_log",
            "max_records": 500,
            "channels": [{"name": "BatchCount", "address": "LW220", "data_type": "uint16"}],
        },
    ]


def test_phase3b_scenario1_cmt3169x_all4_and_dashboard_widgets(tmp_path: Path) -> None:
    """场景 1：cMT3169X (T4) 4 大子系统 + 真实前台看板 + pt=41/57 datalog_index 0/1/2 回读修补。"""
    out_p = tmp_path / "p3b_all4_3169x.cmtp"
    oplog = {"enabled": True, "max_records": 2000, "control_address": "LW-310"}

    res = build_phase3b_subsystems_project(
        out_p,
        model_id_or_name=158,
        recipes=_sample_recipes(),
        operation_log=oplog,
        alarms=_sample_alarms_all_conds(),
        datalogs=_sample_datalogs(),
    )
    assert res["ok"] is True
    assert res["model_id"] == 158 and res["model_name"] == "cMT3169X"
    assert res["doctor_source"] == "on_disk_archive"
    assert res["doctor_summary"]["hard_errors"] == 0
    assert (res["doctor_summary"]["scanned_widgets"] or 0) >= 5
    added_pts = {w["part_type"] for w in res["dashboard"]["widgets_added"]}
    assert {67, 50, 41, 57, 69}.issubset(added_pts)
    assert hashlib.sha256(out_p.read_bytes()).hexdigest() != hashlib.sha256(TPL_3169X.read_bytes()).hexdigest()

    # 独立磁盘回读核验
    cf = container.unpack_bytes(out_p.read_bytes())
    recs = parse_recipes(cf.stream, cf.info.archive_version)
    assert [r.name for r in recs] == ["ProcessRecipe", "CalibRecipe"]
    assert recs[0].row_count == 2 and len(recs[0].fields) == 7
    assert recs[1].row_count == 1 and len(recs[1].fields) == 6

    alms = parse_alarms(cf.stream, cf.info.archive_version)
    msgs = {a.message for a in alms}
    for exp in ("急停触发", "故障码99", "状态异常", "液位偏低", "温度超限", "压力过低", "电流过载"):
        assert exp in msgs

    dls = parse_datalogs(cf.stream, cf.info.archive_version)
    assert len(dls) == 2
    assert dls[0].name == "TempLog" and dls[0].mode == "periodic" and dls[0].interval_ms == 1000
    assert dls[1].name == "BatchTrigLog" and dls[1].mode == "bit_trigger"

    opl = read_operation_log_settings(cf.stream)
    assert opl is not None
    assert opl.enabled is True and opl.max_records == 2000 and opl.retention_limit == "2000"
    assert opl.control_address == "310"

    # 验证 pt=41 与 pt=57 的 datalog_index 0/1/2 精确回读与等长修补
    marks = _scan_win_markers(cf.stream)
    found_dl_pts: set[int] = set()
    for i, (mpos, mtype) in enumerate(marks):
        if mtype not in (41, 57):
            continue
        end_m = marks[i + 1][0] if i + 1 < len(marks) else min(len(cf.stream), mpos + 16000)
        blob = cf.stream[mpos:end_m]
        assert _find_datalog_index_offsets(blob, mtype)
        assert read_widget_datalog_index(blob, mtype) == 0
        for target_idx in (1, 2, 0):
            patched = patch_widget_datalog_index(blob, mtype, target_idx)
            assert len(patched) == len(blob)
            assert read_widget_datalog_index(patched, mtype) == target_idx
        found_dl_pts.add(mtype)
    assert found_dl_pts == {41, 57}


def test_phase3b_scenario2_mt8102ie_emtp_all4_and_gates(tmp_path: Path) -> None:
    """场景 2：MT8102iE (T1, .emtp) 经典屏从零写入 + a_ver=3 操作日志 + .emtp 专属门禁。"""
    out_p = tmp_path / "p3b_mt8102ie.emtp"
    res = build_phase3b_subsystems_project(
        out_p,
        model_id_or_name="MT8102iE",
        recipes=_sample_recipes(),
        operation_log={"enabled": True, "max_records": 1500, "control_address": "LW-310"},
        alarms=_sample_alarms_all_conds()[:3],
        datalogs=_sample_datalogs(),
    )
    assert res["ok"] is True
    assert Path(res["output_path"]).suffix.lower() == ".emtp"
    assert res["tier"] == "T1"
    assert res["doctor_summary"]["hard_errors"] == 0
    assert {67, 50, 41}.issubset({w["part_type"] for w in res["dashboard"]["widgets_added"]})

    cf = container.unpack_bytes(Path(res["output_path"]).read_bytes())
    opl = read_operation_log_settings(cf.stream)
    assert opl is not None and opl.enabled is True and opl.max_records == 1500 and opl.control_address == "310"

    # .emtp 专属负例门禁：非连续取样 & 符号报警 & 64-bit
    dv_bad = validate_datalogs(
        [{"name": "BadGap", "channels": [{"name": "A", "address": "LW10", "data_type": "uint16"}, {"name": "B", "address": "LW20", "data_type": "uint16"}]}],
        target_ext=".emtp",
    )
    assert dv_bad["ok"] is False and any(e["code"] == "CAP_TREND_EMTP_NONCONTIGUOUS_UNSUPPORTED" for e in dv_bad["errors"])

    av_bad = validate_alarms(
        [{"event_id": 0, "mode": "bit", "condition": "ON", "address": "DB1.AlarmBit", "message": "符号报警"}],
        target_ext=".emtp",
    )
    assert av_bad["ok"] is False and any(e["code"] == "CAP_ALARM_EMTP_SYMBOLIC_UNSUPPORTED" for e in av_bad["errors"])

    g_64 = gate_subsystems_for_model("MT8102iE", datalogs=[{"name": "L64", "channels": [{"name": "C", "data_type": "uint64"}]}])
    assert g_64["ok"] is False and any(e["code"] == "UNSUPPORTED_64BIT" for e in g_64["errors"])


@pytest.mark.skipif(not SIEMENS_535_SAMPLE.is_file(), reason="西门子 535 真实工程样本未就绪")
def test_phase3b_scenario3_siemens_535_real_overlay(tmp_path: Path) -> None:
    """场景 3：真实西门子 535 (PLC_10) 叠加 4 大子系统 + 新建 W22 看板 + 保留驱动 535。"""
    out_p = tmp_path / "p3b_s535_overlay.cmtp"
    res = build_phase3b_subsystems_project(
        out_p,
        model_id_or_name=158,
        template_path=SIEMENS_535_SAMPLE,
        driver_id=535,
        recipes=_sample_recipes(),
        operation_log={"enabled": True, "max_records": 2000, "control_address": "LW-310"},
        alarms=_sample_alarms_all_conds()[:2],
        datalogs=_sample_datalogs(),
    )
    assert res["ok"] is True
    assert res["dashboard"]["created_new_window"] is True and res["dashboard"]["window_id"] == 22
    assert res["doctor_summary"]["hard_errors"] == 0
    cf = container.unpack_bytes(out_p.read_bytes())
    devs = parse_devices_and_tags(cf.stream, cf.info.archive_version)["devices"]
    driver_ids = {int(d.get("driver_id") or 0) for d in devs}
    assert 535 in driver_ids
    # PLC_10 底包已有 DataLog_0，新增 TempLog 索引为 1
    assert any(w.get("datalog_index") == 1 for w in res["dashboard"]["widgets_added"] if w["part_type"] == 41)


@pytest.mark.skipif(not INOVANCE_627_SAMPLE.is_file(), reason="外部汇川 627 真实工程未挂载")
def test_phase3b_scenario4_inovance_627_real_overlay(tmp_path: Path) -> None:
    """场景 4：真实汇川 627 (AutoShop) 叠加 4 大子系统 + 新建 W22 看板 + 保留驱动 627。"""
    out_p = tmp_path / "p3b_i627_overlay.cmtp"
    res = build_phase3b_subsystems_project(
        out_p,
        model_id_or_name="cMT3105X (V2)",
        template_path=INOVANCE_627_SAMPLE,
        driver_id=627,
        recipes=_sample_recipes(),
        operation_log={"enabled": True, "max_records": 2000, "control_address": "LW-310"},
        alarms=_sample_alarms_all_conds()[:2],
        datalogs=_sample_datalogs(),
    )
    assert res["ok"] is True
    assert res["dashboard"]["created_new_window"] is True and res["dashboard"]["window_id"] == 22
    assert res["doctor_summary"]["hard_errors"] == 0
    cf = container.unpack_bytes(out_p.read_bytes())
    devs = parse_devices_and_tags(cf.stream, cf.info.archive_version)["devices"]
    driver_ids = {int(d.get("driver_id") or 0) for d in devs}
    assert 627 in driver_ids


def test_phase3b_scenario5_negative_gates_and_compile_parser(tmp_path: Path) -> None:
    """场景 5：机型能力门禁、配方边界负例、EBPro 编译日志警告/分段解析全校验。"""
    # 1. cMT-G01 (T5c 纯网关) 拦截 recipes + operation_log
    g_gw = gate_subsystems_for_model(
        "cMT-G01",
        recipes=[{"name": "R1", "fields": [{"name": "A", "data_type": "uint16"}]}],
        operation_log={"enabled": True},
    )
    assert g_gw["ok"] is False
    assert {e["feature"] for e in g_gw["errors"]} >= {"recipes", "operation_log"}
    with pytest.raises(SubsystemCapabilityError, match="CAPABILITY_BLOCKED"):
        build_phase3b_subsystems_project(
            tmp_path / "blocked_g01.cmtp",
            model_id_or_name="cMT-G01",
            recipes=[{"name": "R1", "fields": [{"name": "A", "data_type": "uint16"}]}],
        )

    # 2. TK6071iP (T0) 拦截 data_64bit
    g_tk = gate_subsystems_for_model(
        "TK6071iP",
        datalogs=[{"name": "L64", "channels": [{"name": "C1", "data_type": "uint64"}]}],
    )
    assert g_tk["ok"] is False
    assert any(e["code"] == "UNSUPPORTED_64BIT" for e in g_tk["errors"])

    # 3. 配方边界负例：重名、>32 列、ascii 含中文
    rv_dup = validate_recipes([
        {"name": "R1", "fields": [{"name": "A", "data_type": "uint16"}]},
        {"name": "r1", "fields": [{"name": "B", "data_type": "uint16"}]},
    ])
    assert rv_dup["ok"] is False and any(e["code"] == "RECIPE_DUPLICATE_TABLE_NAME" for e in rv_dup["errors"])

    rv_33 = validate_recipes([{"name": "TooWide", "fields": [{"name": f"C{i}", "data_type": "uint16"} for i in range(33)]}])
    assert rv_33["ok"] is False and any(e["code"] == "RECIPE_COLUMNS_EXCEED_LIMIT" for e in rv_33["errors"])

    rv_cn = validate_recipes([{
        "name": "AsciiCn",
        "fields": [{"name": "Code", "data_type": "ascii", "storage_size": 16}],
        "rows": [{"Code": "中文非法"}],
    }])
    assert rv_cn["ok"] is False and any(e["code"] == "RECIPE_ASCII_NON_ASCII_FORBIDDEN" for e in rv_cn["errors"])

    # 4. EBPro 编译输出解析器：防漏报 1 警告 & 防 '窗口 90\n错误 :' 跨行误判
    p_warn = parse_ebpro_compile_output("0 错误, 1 警告\n成功\n错误列表")
    assert p_warn["compile_ok"] is True and p_warn["error_count"] == 0 and p_warn["warning_count"] == 1

    p_zero = parse_ebpro_compile_output("0 错误, 0 警告\n成功")
    assert p_zero["compile_ok"] is True and p_zero["error_count"] == 0 and p_zero["warning_count"] == 0

    p_sec = parse_ebpro_compile_output(
        "窗口 89\n窗口 90\n错误 :\n1. [窗口 22] ED_0 : 事件讯息的显示文字不可为 0 .\n"
        "警告 :\n1. 某些文字可能无法使用 Arial 字体正确显示. 请考虑其他字体.\n失败\n错误列表"
    )
    assert p_sec["compile_ok"] is False
    assert p_sec["error_count"] == 1
    assert p_sec["warning_count"] == 1
    assert len(p_sec["error_details"]) == 1 and len(p_sec["warning_details"]) == 1


def test_phase3b_operation_log_templates_coverage_and_ab_truth() -> None:
    """Operation Log 编解码器：42 套官方模板覆盖率 >=95% + 单变量 A/B 真值 byte_exact 验证。"""
    tpls = sorted(list(TPL_DIR.glob("template_*.cmtp")) + list(TPL_DIR.glob("template_*.emtp")))
    assert len(tpls) >= 40
    hits = 0
    for p in tpls:
        cf = container.unpack_bytes(p.read_bytes())
        if read_operation_log_settings(cf.stream) is not None:
            hits += 1
    assert hits / len(tpls) >= 0.95, f"官方模板操作日志识别覆盖率不足: {hits}/{len(tpls)}"

    if OPLOG_AB_OFF.is_file() and OPLOG_AB_ON.is_file():
        cf_off = container.unpack_bytes(OPLOG_AB_OFF.read_bytes())
        cf_on = container.unpack_bytes(OPLOG_AB_ON.read_bytes())
        s_off = read_operation_log_settings(cf_off.stream)
        s_on = read_operation_log_settings(cf_on.stream)
        assert s_off is not None and s_on is not None
        assert s_off.offset == s_on.offset
        assert s_off.enabled is False and s_on.enabled is True
        assert s_off.max_records == s_on.max_records == 1000
        patched_stream, after = patch_operation_log_settings(cf_off.stream, enabled=True)
        assert after.enabled is True
        # Section17.a 头部 (a_ver..a_addr 共 24B) 与单变量实机存档完全一致，且 off->on->off 全流 SHA-256 无损往返
        assert patched_stream[s_off.offset : s_off.offset + 24] == cf_on.stream[s_on.offset : s_on.offset + 24]
        restored_stream, restored = patch_operation_log_settings(patched_stream, enabled=False)
        assert restored.enabled is False
        assert hashlib.sha256(restored_stream).hexdigest() == hashlib.sha256(cf_off.stream).hexdigest()


@pytest.mark.skipif(not OPLOG_SAMPLE.is_file(), reason="外部 PLC16_OP101 样本未挂载")
def test_phase3b_operation_log_byte_exact_and_real_corpus_coverage() -> None:
    """外部真机语料：PLC16_OP101 byte_exact 回写 + 全量真机工程覆盖率 >=95%。"""
    cf = container.unpack_bytes(OPLOG_SAMPLE.read_bytes())
    before = read_operation_log_settings(cf.stream)
    assert before is not None and before.enabled is True and before.control_address == "200"
    new_stream, after = patch_operation_log_settings(
        cf.stream,
        enabled=before.enabled,
        max_records=before.max_records,
    )
    assert after.enabled == before.enabled and after.max_records == before.max_records
    assert len(new_stream) == len(cf.stream)
    assert hashlib.sha256(new_stream).hexdigest() == hashlib.sha256(cf.stream).hexdigest()

    # 全量真机覆盖率回归（原地只读，跳过异常容器）
    files = [p for p in EXT_DEMO_ROOT.rglob("*") if p.is_file() and p.suffix.lower() in (".cmtp", ".emtp")]
    valid = 0
    hits = 0
    for p in files:
        try:
            c = container.unpack_bytes(p.read_bytes())
        except Exception:
            continue
        valid += 1
        if read_operation_log_settings(c.stream) is not None:
            hits += 1
    assert valid >= 50
    assert hits / valid >= 0.95, f"真机语料操作日志覆盖率不足: {hits}/{valid}"


@pytest.mark.skipif(not DATALOG_TRIG_SAMPLE.is_file(), reason="外部 历史资料.cmtp 样本未挂载")
def test_phase3b_datalog_trigger_mode_real_sample() -> None:
    """真机 历史资料.cmtp 回归：准确区分 触发式取样 (bit_trigger) 与 周期式取样 (periodic)。"""
    cf = container.unpack_bytes(DATALOG_TRIG_SAMPLE.read_bytes())
    dls = parse_datalogs(cf.stream, cf.info.archive_version)
    by_name = {d.name: d.mode for d in dls}
    assert by_name.get("触发式取样") == "bit_trigger"
    assert by_name.get("周期式取样") == "periodic"
