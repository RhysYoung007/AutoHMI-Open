# -*- coding: utf-8 -*-
"""V2-Phase3A 单元测试：114 机型能力矩阵 + 202508 手册 FTS5 + 统一医生门禁 + PLC 直出多页真工程。"""
from __future__ import annotations

import os

from pathlib import Path

import pytest

from studio.backend.doctor_service import run_unified_doctor
from studio.backend.fae_knowledge import (
    DEFAULT_MANUAL_PATH,
    cross_check_hmi_and_plc,
    query_knowledge_base,
)
from studio.backend.model_capability import (
    check_feature_compatibility,
    get_model_capabilities,
    load_capability_matrix,
)
from studio.backend.model_catalog import query_models
from studio.backend.plc_to_hmi_builder import ThemeConfig, build_hmi_from_plc
from studio.backend.weintek_codec.archive_reader import read_weintek_archive

ROOT = Path(__file__).resolve().parents[2]
INOVANCE_CSV = Path(os.environ.get("WEINVIEW_SAMPLE_PATH", "C:/Path/To/Sample"))
INOVANCE_SEED = Path(os.environ.get("WEINVIEW_SAMPLE_PATH", "C:/Path/To/Sample"))
SIEMENS_AP18 = ROOT / "experiments" / "samples_public_plc" / "siemens_tia" / "PLC_10" / "SJ-3溶剂阳极PLC_2025.12.18.ap18"
SIEMENS_SEED = ROOT / "experiments" / "samples_public_plc" / "siemens_tia" / "PLC_10" / "EBProject1.cmtp"
CODESYS_XML = ROOT / "experiments" / "samples_public_plc" / "codesys_xml"


def _find_codesys_xml() -> Path | None:
    if not CODESYS_XML.is_dir():
        return None
    hits = sorted(CODESYS_XML.rglob("*.xml"))
    return hits[0] if hits else None


def test_capability_matrix_114_models_zero_omission() -> None:
    m = load_capability_matrix()
    assert m["total_models"] == 114
    assert len(m["models"]) == 114
    expected_tiers = {"T0", "T1", "T2", "T3", "T4", "T5a", "T5b", "T5c"}
    assert set(m["tier_counts"].keys()) == expected_tiers
    assert sum(m["tier_counts"].values()) == 114

    c3169 = get_model_capabilities(158)
    assert c3169["ebpro_name"] == "cMT3169X"
    assert c3169["tier"] == "T4"
    assert c3169["max_project_mb"] == 64.0
    assert c3169["capabilities"]["js_object"] is True
    assert c3169["capabilities"]["plc_web_browser"] is True
    assert c3169["capabilities"]["vibration"] is True

    c2167 = get_model_capabilities("cMT2167X")
    assert c2167["tier"] == "T3"
    assert c2167["capabilities"]["codesys"] is False
    assert c2167["capabilities"]["touch_gesture"] is True

    c1107 = get_model_capabilities("cMT1107X")
    assert c1107["tier"] == "T2"
    assert c1107["capabilities"]["js_object"] is False
    assert c1107["capabilities"]["action_trigger"] is False

    c8102 = get_model_capabilities("MT8102iE")
    assert c8102["tier"] == "T1"
    assert c8102["max_project_mb"] == 22.5
    assert c8102["capabilities"]["data_64bit"] is False

    cg01 = get_model_capabilities("cMT-G01")
    assert cg01["tier"] == "T5c"
    assert cg01["max_project_mb"] == 32.0
    assert cg01["capabilities"]["recipes"] is False


def test_capability_compatibility_rules_and_degradations() -> None:
    # 硬互斥：plc_web_browser + codesys
    r_mut = check_feature_compatibility(158, ["plc_web_browser", "codesys"])
    assert r_mut["ok"] is False
    assert any(e["code"] == "MUTUAL_EXCLUSION_WEB_CODESYS" for e in r_mut["errors"])

    # 64-bit：非 cMT 报硬错，cMT 给 ±2^48 预警
    r_t1 = check_feature_compatibility("MT8102iE", ["int64", "action_trigger"])
    assert r_t1["ok"] is False
    codes_t1 = {e["code"] for e in r_t1["errors"]}
    assert "UNSUPPORTED_64BIT" in codes_t1
    assert "FEATURE_NOT_SUPPORTED" in codes_t1
    assert len(r_t1["degradations"]) >= 2

    r_t4 = check_feature_compatibility(158, ["uint64", "pdf_viewer", "plc_web_browser"], runtime_targets=("hmi", "cmt_viewer", "pc_sim"))
    assert r_t4["ok"] is True
    wcodes = {w["code"] for w in r_t4["warnings"]}
    assert "DATA_64BIT_PRECISION_48BIT" in wcodes
    assert "CMT_VIEWER_LIMIT" in wcodes
    assert "PC_SIM_LIMIT" in wcodes


def test_model_catalog_exposes_tier_and_capacity() -> None:
    res = query_models(q="cMT3169X")
    assert res["count"] >= 1
    m = res["models"][0]
    assert m["model_id"] == 158
    assert m["tier"] == "T4"
    assert m["max_project_mb"] == 64.0
    assert m["capabilities_summary"]["js_object"] is True


@pytest.mark.skipif(not DEFAULT_MANUAL_PATH.is_file(), reason="外部 202508 手册未挂载")
def test_manual_202508_fts5_queries() -> None:
    for q, expect_kw in [
        ("PLC 网页浏览器 CODESYS", "codesys"),
        ("64-bit 2^48", "48"),
        ("cMT Viewer 使用限制", "viewer"),
    ]:
        res = query_knowledge_base(q, limit=3, source_filter="manual_202508")
        assert res["ok"] is True
        assert res["hits"], f"未命中: {q}"
        joined = " ".join(f"{h['title']} {h['snippet']}" for h in res["hits"]).lower()
        assert expect_kw in joined


def test_doctor_phase3a_empty_shell_and_capacity_gates() -> None:
    ir = {
        "model_id": 98,  # MT8102iE (T1, 22.5 MB)
        "project_size_mb": 24.0,
        "windows": [
            {
                "id": 10,
                "window_group": "normal",
                "widgets": [
                    {"id": "w1", "kind": "operation_log_view", "part_type": 69, "rect": [10, 10, 200, 100]},
                    {"id": "w2", "kind": "recipe_view", "part_type": 67, "rect": [10, 120, 200, 200]},
                    {"id": "w3", "kind": "trend_display", "part_type": 41, "rect": [10, 220, 200, 300]},
                    {"id": "w4", "kind": "alarm_display", "rect": [10, 320, 200, 400]},
                    {"id": "w5", "kind": "js_object", "rect": [10, 420, 200, 500]},
                ],
            }
        ],
        "subsystems": {"operation_log": {"enabled": False}, "recipes": [], "datalogs": [], "alarms": []},
    }
    res = run_unified_doctor(ir)
    codes = {d["code"] for d in res["defects"]}
    assert "EMPTY_SHELL_OPERATION_LOG" in codes
    assert "EMPTY_SHELL_RECIPE_VIEW" in codes
    assert "EMPTY_SHELL_DATALOG_VIEW" in codes
    assert "EMPTY_SHELL_ALARM_VIEW" in codes
    assert "PROJECT_SIZE_OVER_LIMIT" in codes
    assert "FEATURE_NOT_SUPPORTED" in codes
    assert res["grade"] != "A"


@pytest.mark.skipif(not (INOVANCE_CSV.is_file() and INOVANCE_SEED.is_file()), reason="外部汇川样本或种子工程未挂载")
def test_plc_to_hmi_builder_inovance_and_degradation(tmp_path: Path) -> None:
    # 1. 反造假铁律：无 seed_cmtp 时必须 Fail-Closed 抛错，严禁静默洗白为 Local HMI LB0/LW0
    with pytest.raises(ValueError, match="FAIL_CLOSED_UNSUPPORTED_PLC_EXPORT"):
        build_hmi_from_plc(INOVANCE_CSV, tmp_path / "blocked.cmtp", model_id_or_name=158)

    # 2. 保真种子通道（真 627 CPortObject + 真符号表 + 真控件绑定）
    out1 = tmp_path / "inovance_3169x.cmtp"
    r1 = build_hmi_from_plc(
        INOVANCE_CSV,
        out1,
        model_id_or_name=158,
        requested_features=["js_object"],
        theme=ThemeConfig(theme_id="industrial_light"),
        seed_cmtp=INOVANCE_SEED,
        write_report=True,
    )
    assert r1["ok"] is True
    assert r1["export_mode"] == "seed_cloned_new_windows"
    assert r1["sha_changed"] is True
    assert r1["out_sha256"] != r1["seed_sha256"]
    assert 20 in r1["actual_window_ids"] and 20 not in r1["seed_window_ids"]
    assert r1["overlap_pairs"] == []
    assert r1["new_window_dead_tags"] == []
    assert r1["driver_id"] == 627
    assert r1["has_target_driver"] is True
    assert r1["layout_degraded"] is False
    assert r1["doctor_source"] == "on_disk_archive"
    assert r1["new_window_hard_defects"] == 0
    assert r1["actual_canvas_resolution"] == "1024x600"
    assert r1["nav_added_on_src"] is True
    assert r1["new_window_ui_widget_count"] >= 10
    assert len(r1["new_window_widgets"]) == 5

    # 直接对落盘 .cmtp 文件执行 read_weintek_archive + cross_check_hmi_and_plc
    arch = read_weintek_archive(out1)
    dids = {int(d["driver_id"]) for d in (arch["scene"].get("devices") or []) if d.get("driver_id") is not None}
    assert 627 in dids
    w20 = next((w for w in (arch["scene"].get("windows") or []) if int(w.get("id") or 0) == 20), None)
    assert w20 is not None
    w20_plc = [
        o for o in (w20.get("objects") or [])
        if int(o.get("part_type") or 0) != 45
        and str(o.get("device") or "").lower() not in ("", "local hmi")
        and o.get("address")
    ]
    assert len(w20_plc) == 5
    assert {o["address"] for o in w20_plc} == {"bStart", "bStart1", "bStart2", "dD10", "bY0"}

    cc = cross_check_hmi_and_plc(out1, INOVANCE_CSV)
    assert cc["matched_count"] == 5

    # 3. 跨机型自动降级检查（报告 degradations 完整保留）
    out2 = tmp_path / "inovance_8102ie.cmtp"
    r2 = build_hmi_from_plc(
        INOVANCE_CSV,
        out2,
        model_id_or_name="MT8102iE",
        requested_features=["js_object", "action_trigger"],
        seed_cmtp=INOVANCE_SEED,
        write_report=False,
    )
    assert r2["model_name"] == "MT8102iE"
    assert r2["tier"] == "T1"
    deg_feats = {d["feature"] for d in r2["degradations"]}
    assert "js_object" in deg_feats and "action_trigger" in deg_feats


@pytest.mark.skipif(not (SIEMENS_AP18.is_file() and SIEMENS_SEED.is_file()), reason="本地西门子 PLC_10 .ap18 或种子工程未挂载")
def test_plc_to_hmi_builder_siemens_ap18(tmp_path: Path) -> None:
    # 无种子必须 Fail-Closed
    with pytest.raises(ValueError, match="FAIL_CLOSED_UNSUPPORTED_PLC_EXPORT"):
        build_hmi_from_plc(SIEMENS_AP18, tmp_path / "s7_blocked.cmtp", model_id_or_name=158, max_pages=4)

    # 种子不匹配必须拦截
    if INOVANCE_CSV.is_file():
        with pytest.raises(ValueError, match="SEED_DRIVER_MISMATCH"):
            build_hmi_from_plc(INOVANCE_CSV, tmp_path / "mismatch.cmtp", seed_cmtp=SIEMENS_SEED)

    out_p = tmp_path / "siemens_plc10_3169x.cmtp"
    r = build_hmi_from_plc(SIEMENS_AP18, out_p, model_id_or_name=158, max_pages=2, max_tags_per_page=9, seed_cmtp=SIEMENS_SEED, write_report=False)
    assert r["ok"] is True
    assert r["driver_id"] == 535
    assert r["has_target_driver"] is True
    assert r["layout_degraded"] is False
    assert r["doctor_source"] == "on_disk_archive"
    assert r["new_window_hard_defects"] == 0
    assert r["actual_canvas_resolution"] == "1920x1080"
    assert r["overlap_pairs"] == []
    assert r["new_window_dead_tags"] == []
    assert r["nav_added_on_src"] is True
    assert r["plc_bound_widget_count"] > 0
    assert r["matched_tag_count"] > 0
    # 回归验证：按位/数值/字符串严格分桶，且 TIA 文件夹名 11-A-PRO / 1-A-HMI_DB 已剥离、无带双引号路径
    nw_pts = {w["part_type"] for w in r["new_window_widgets"]}
    assert 25 in nw_pts and 29 in nw_pts and 31 in nw_pts, f"expected BOOL+INT+STRING mix, got {nw_pts}"
    for w in r["new_window_widgets"]:
        addr = w["address"]
        assert addr.startswith("PLC.") and '"' not in addr
        assert "11-A-PRO" not in addr and "1-A-HMI_DB" not in addr


def test_plc_to_hmi_builder_codesys_if_present(tmp_path: Path) -> None:
    cxml = _find_codesys_xml()
    if cxml is None:
        pytest.skip("CODESYS XML 样本不存在")
    # 无种子必须 Fail-Closed（禁止洗白为 Local HMI LB0/LW0）
    with pytest.raises(ValueError, match="FAIL_CLOSED_UNSUPPORTED_PLC_EXPORT"):
        build_hmi_from_plc(cxml, tmp_path / "codesys_blocked.cmtp", model_id_or_name=158, max_pages=3)


def test_dynamic_24_languages_lbl_csv_overflow_and_doctor(tmp_path: Path) -> None:
    from studio.backend.ir_schema import detect_multilang_overflow, make_empty_ir, resolve_project_languages
    from studio.backend.subsystems_manager import (
        auto_fit_label_overflow,
        export_labels_csv_text,
        export_lbl_binary,
        import_labels_csv_text,
    )

    langs_8 = ["zh_CN", "en_US", "ko_KR", "ja_JP", "vi_VN", "id_ID", "de_DE", "th_TH"]
    ir = make_empty_ir("MultiLang8", width=1920, height=1080)
    ir["subsystems"]["languages"] = langs_8
    ir["subsystems"]["strings"] = [
        {
            "key": "btn_start",
            "zh_CN": "启动",
            "en_US": "Start Motor",
            "ko_KR": "시작",
            "ja_JP": "開始",
            "vi_VN": "Khởi động động cơ",
            "id_ID": "Mulai Motor",
            "de_DE": "Motor starten sofort",
            "th_TH": "เริ่มทำงานมอเตอร์",
        }
    ]
    ir["windows"][0]["widgets"] = [
        {
            "id": "w_btn",
            "kind": "bit_switch",
            "rect": [100, 100, 210, 150],
            "address": "LB10",
            "props": {"text": "启动", "label_key": "String://btn_start", "font_size": 16},
        }
    ]

    # 1) 8 语种 .lbl 导出 + 回读校验
    lbl_res = export_lbl_binary(ir, tmp_path / "labels_8.lbl")
    assert lbl_res["ok"] is True
    assert lbl_res["languages"] == langs_8
    assert lbl_res["entry_count"] == 1 and lbl_res["readback_count"] == 1

    # 2) CSV 导出 + 回导往返
    csv_exp = export_labels_csv_text(ir)
    assert csv_exp["ok"] is True and csv_exp["languages"] == langs_8
    blank_ir = make_empty_ir("Blank", width=1920, height=1080)
    csv_imp = import_labels_csv_text(blank_ir, csv_exp["csv_text"])
    assert csv_imp["ok"] is True and csv_imp["added"] == 1
    assert csv_imp["languages"] == langs_8
    assert csv_imp["ir"]["subsystems"]["strings"][0]["vi_VN"] == "Khởi động động cơ"
    assert csv_imp["ir"]["subsystems"]["strings"][0]["th_TH"] == "เริ่มทำงานมอเตอร์"

    # 3) 多语言爆框检测 + 自动缩字
    ov = detect_multilang_overflow(ir)
    assert any(x["lang"] == "de_DE" for x in ov)
    assert any(x["lang"] == "vi_VN" for x in ov)
    fit = auto_fit_label_overflow(ir, min_font_size=10)
    assert fit["adjusted_count"] == 1

    # 4) 超过 24 语种硬拦截
    too_many = [f"lang_{i:02d}" for i in range(25)]
    with pytest.raises(ValueError, match="LANGUAGE_LIMIT_EXCEEDED"):
        resolve_project_languages(languages=too_many)

    # 5) 医生体检识别非 OS 内置语系（vi_VN / th_TH）并预警「完整字体文件下载」
    doc = run_unified_doctor(ir)
    assert any(
        a["code"] == "FULL_FONT_DOWNLOAD_REQUIRED" and "vi_VN" in a["title"] and "th_TH" in a["title"]
        for a in doc["advisories"]
    )

