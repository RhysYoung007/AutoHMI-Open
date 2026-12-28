# -*- coding: utf-8 -*-
"""P7-G1.5 单元测试：操作记录 A/B 实证直写 + OV_0(pt=69) + 2D 文字库矩阵 + 工控缩写词典 + 文字库.xls 校验 + 零 CDN。"""
from __future__ import annotations

import hashlib
from pathlib import Path

from fastapi.testclient import TestClient

from studio.backend.app import app
from studio.backend.industrial_glossary import batch_auto_translate, load_industrial_glossary, translate_term
from studio.backend.native_profiles import load_flat_native_profile
from studio.backend.plugins.weintek_ebpro import FLAT_DIRECT_INSERT_KIND_MAP, NATIVE_OFFLINE_KINDS, WeintekEbproPlugin
from studio.backend.subsystems_manager import export_labels_ebpro_csv, inspect_ebpro_xls_structure
from studio.tests.test_studio_p7f3_subsystems import _make_p7f3_bulk_ir

ROOT = Path(__file__).resolve().parents[2]


def test_p7g15_ov0_profile_and_oplog_2d_labels_export(tmp_path: Path):
    ov = load_flat_native_profile("operation_log_view")
    assert ov is not None
    assert ov["meta"]["part_type"] == 69
    assert ov["meta"]["bytes"] == 546 == len(ov["blob"])
    assert ov["meta"]["implicit_mfc_refs"] == []
    assert ov["meta"]["needs_class_remap"] is False
    assert hashlib.sha256(ov["blob"]).hexdigest() == ov["meta"]["sha256"]
    assert "operation_log_view" in NATIVE_OFFLINE_KINDS
    assert FLAT_DIRECT_INSERT_KIND_MAP["operation_log_view"] == "operation_log_view"

    ir = _make_p7f3_bulk_ir()
    ir["project"]["model"] = "cMT3169X"
    ir["project"]["model_id"] = 158
    ir["project"]["resolution"] = {"width": 1920, "height": 1080}
    ir["subsystems"]["strings"] = [
        {
            "key": "lbl_run_stop",
            "zh_CN": "运行",
            "en_US": "RUN",
            "ko_KR": "운전",
            "ja_JP": "運転",
            "states": {
                "zh_CN": ["运行", "停止"],
                "en_US": ["RUN", "STOP"],
                "ko_KR": ["운전", "정지"],
                "ja_JP": ["運転", "停止"],
            },
        },
        {"key": "lbl_item_00", "zh_CN": "语言切换", "en_US": "LANG", "ko_KR": "언어", "ja_JP": "言語"},
    ]
    ir["windows"][0]["widgets"] = [
        {
            "id": "w_btn",
            "kind": "bit_switch",
            "rect": [30, 20, 210, 86],
            "address": "LB100",
            "props": {"label": "运行", "off_text": "运行", "on_text": "停止", "label_key": "String://lbl_run_stop"},
        },
        {
            "id": "w_sw0",
            "kind": "language_switch_button",
            "rect": [230, 20, 420, 86],
            "props": {"label": "英文", "lang_index": 1},
            "operation_log": {"enabled": True, "source": "label_lib", "label_name": "lbl_item_00", "description": "操作记录测试"},
        },
        {
            "id": "w_sw1",
            "kind": "language_switch_button",
            "rect": [440, 20, 620, 86],
            "props": {"label": "中文", "lang_index": 0},
            "operation_log": {"enabled": True, "source": "object_desc", "description": "切换中文"},
        },
        {"id": "w_ov0", "kind": "operation_log_view", "rect": [30, 650, 940, 930], "props": {}},
    ]

    plugin = WeintekEbproPlugin()
    out_cmtp = tmp_path / "p7g15_test.cmtp"
    res = plugin.export_editable(ir, out_cmtp)
    assert res["ok"] is True
    assert res["model_id"] == 158
    ins = res["flat_direct_insert"][0]

    # 1) 2D 文字库矩阵回读校验
    assert ins["labels_2d_written"] == 2
    lbl_rb = {r["name"]: r for r in ins["labels_2d_readback"]}
    assert lbl_rb["lbl_run_stop"]["state_count"] == 2
    assert lbl_rb["lbl_run_stop"]["lang_0_states"] == ["运行", "停止"]
    assert lbl_rb["lbl_run_stop"]["lang_1_states"] == ["RUN", "STOP"]

    # 2) 操作记录三档实证回读校验
    assert ins["oplog_written"] == 2
    op_by_rect = {tuple(r["rect"]): r for r in ins["oplog_readback"]}
    sw0 = op_by_rect[(230, 20, 420, 86)]
    assert sw0["b_420"] == 1 and sw0["security_flags"] == 5 and sw0["security_str1"] == "lbl_item_00"
    assert sw0["description"] == "操作记录测试"
    sw1 = op_by_rect[(440, 20, 620, 86)]
    assert sw1["b_420"] == 1 and sw1["security_flags"] == 4 and sw1["security_str1"] == ""

    # 3) EBPro 多状态×多语种 CSV 导出
    csv_res = export_labels_ebpro_csv(ir, tmp_path / "labels_ebpro.csv", max_states=2, num_langs=4)
    assert csv_res["ok"] is True and "Language 1, 状态 0" in csv_res["header"] and "Language 4, 状态 1" in csv_res["header"]


def test_p7g15_industrial_glossary_and_auto_translate_api():
    terms = load_industrial_glossary()
    assert len(terms) >= 120

    assert translate_term("急停")["en_abbr"] == "E-STOP"
    assert translate_term("主轴启动")["en_abbr"] == "SPDL START"
    assert translate_term("烘箱温度设定")["en_abbr"] == "OVEN TEMP SV"
    ph = translate_term("温度 %d LW-100")
    assert "%d" in ph["en_abbr"] and "LW-100" in ph["en_abbr"]

    batch = batch_auto_translate(["启动", "停止", "操作记录"], button_width_px=120)
    assert batch["ok"] is True and batch["count"] == 3

    client = TestClient(app)
    r = client.post("/api/labels/auto-translate", json={"items": ["急停", "主轴启动", "配方"], "button_width_px": 140})
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True and body["glossary_size"] >= 120
    assert [it["en_abbr"] for it in body["items"]] == ["E-STOP", "SPDL START", "RCP"]


def test_p7g15_official_xls_structure_verification():
    xls_path = ROOT / "experiments" / "samples" / "oplog_ab_pair" / "文字库.xls"
    assert xls_path.is_file()
    info = inspect_ebpro_xls_structure(xls_path)
    assert info["ok"] is True
    assert info["is_ole2_biff8"] is True
    assert info["column_count"] >= 24  # 双对齐 UTF-16LE 扫描检出完整 "Language X, 状态 Y" 表头
    assert info["label_keys_count"] >= 24


def test_p7g15_frontend_zero_cdn():
    fe_dir = ROOT / "studio" / "frontend"
    hits = []
    for p in fe_dir.rglob("*"):
        if p.is_file() and p.suffix.lower() in {".html", ".js", ".css"} and "node_modules" not in p.parts:
            txt = p.read_text(encoding="utf-8", errors="ignore")
            if "http://" in txt or "https://" in txt:
                hits.append(str(p.relative_to(ROOT)))
    assert hits == [], f"发现外链 CDN: {hits}"
