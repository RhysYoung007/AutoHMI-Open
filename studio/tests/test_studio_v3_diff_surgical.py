# -*- coding: utf-8 -*-
"""V3 单测：双工程 6 维全量 Diff + 离线 Ctrl+K 外科手术指令栏 + 离线比对报告 HTML 零外链。"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from studio.backend.archive_diff import diff_archives, generate_diff_report_html
from studio.backend.surgical_ops import parse_and_preview_surgical_command
from studio.backend.weintek_codec import patch_archive_file, read_weintek_archive

ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIR = ROOT / "studio" / "frontend"
COAT = ROOT / "demo/锂电行业涂布机-UI模板/锂电行业涂布机-UI模板/锂电行业涂布机-UI模板/锂电行业涂布机.cmtp"
HAS_AES_KEY = bool(os.environ.get("WEINVIEW_CMTP_AES_KEY"))


def test_v3_frontend_contracts_and_zero_cdn() -> None:
    html = (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")
    js = (FRONTEND_DIR / "app.js").read_text(encoding="utf-8")
    for needle in ('data-tab="diff"', 'id="surgical-modal"', 'id="btn-open-surgical"', 'id="surgical-input"'):
        assert needle in html, f"缺少 V3 HTML 契约: {needle}"
    assert "/diff-upload" in js
    assert "/surgical-preview" in js
    assert "http://" not in js and "https://" not in js


def test_v3_surgical_ops_4_commands_and_fail_closed() -> None:
    scene = {
        "windows": [
            {
                "id": 11,
                "name": "操作监控",
                "objects": [
                    {"id": "w11_obj3", "part_type": 21, "kind": "text", "x": 100, "y": 90, "w": 90, "h": 18, "text": "当前机器速度"},
                    {"id": "w11_obj4", "part_type": 30, "kind": "input", "x": 147, "y": 118, "w": 50, "h": 39, "address": "LW16"},
                    {"id": "w11_obj6", "part_type": 30, "kind": "input", "x": 305, "y": 118, "w": 50, "h": 39, "address": "LW18"},
                    {"id": "w11_obj10", "part_type": 23, "kind": "bitSwitch", "x": 389, "y": 123, "w": 34, "h": 34, "address": "LB10"},
                ],
            }
        ]
    }
    # 1. 地址区间偏移
    r1 = parse_and_preview_surgical_command(scene, "窗口11 LW10..LW20 偏移 +100")
    assert r1["ok"] is True and r1["cmd_type"] == "address_range_offset"
    assert r1["summary"]["valid"] == 2
    assert {op["newVal"] for op in r1["ops"]} == {"LW116", "LW118"}

    # 2. 文本批量替换
    r2 = parse_and_preview_surgical_command(scene, "全工程 替换 速度 为 线速度")
    assert r2["ok"] is True and r2["cmd_type"] == "text_replace"
    assert r2["ops"][0]["newVal"] == "当前机器线速度"

    # 3. 精确地址替换 + Fail-Closed 拦截
    r3 = parse_and_preview_surgical_command(scene, "窗口11 LW16 改为 LW200")
    assert r3["ok"] is True and r3["ops"][0]["newVal"] == "LW200"
    r3_bad = parse_and_preview_surgical_command(scene, "窗口11 LW16 改为 LB10")
    assert r3_bad["ok"] is False and r3_bad["summary"]["blocked"] == 1
    r3_sys = parse_and_preview_surgical_command(scene, "窗口11 LW16 改为 LW-9050")
    assert r3_sys["ok"] is False and r3_sys["summary"]["blocked"] == 1

    # 4. 批量坐标微调
    r4 = parse_and_preview_surgical_command(scene, "窗口11 坐标 x +4")
    assert r4["ok"] is True and r4["summary"]["valid"] == 4


@pytest.mark.skipif(not (HAS_AES_KEY and COAT.exists()), reason="缺少 AES 密钥或涂布机样本")
def test_v3_archive_diff_coating_vs_patched_exact_zero_png_false_positive(tmp_path: Path) -> None:
    base_raw = read_weintek_archive(COAT)
    base_state = {"file_name": COAT.name, **base_raw}
    patched_path = tmp_path / "coat_v3_diff_target.cmtp"
    patch_archive_file(
        COAT,
        patched_path,
        [
            {"target": "obj", "winId": 11, "objId": "w11_obj3", "field": "text", "oldVal": "当前机器速度", "newVal": "主线实时速度"},
            {"target": "obj", "winId": 11, "objId": "w11_obj4", "field": "x", "oldVal": 147, "newVal": 152},
            {"target": "obj", "winId": 11, "objId": "w11_obj4", "field": "address", "oldVal": "LW16", "newVal": "LW200"},
        ],
    )
    tgt_state = {"file_name": patched_path.name, **read_weintek_archive(patched_path)}
    diff = diff_archives(base_state, tgt_state)
    s = diff["summary"]
    assert s["png_total_base"] == 261
    assert s["png_identical"] == 261
    assert s["png_added"] == 0 and s["png_removed"] == 0 and s["png_changed"] == 0
    assert s["control_changes"] >= 2
    changed_ids = {c["objId"] for c in diff["controls"]}
    assert "w11_obj3" in changed_ids
    assert "w11_obj4" in changed_ids

    # 离线 HTML 报告零外链
    html_doc = generate_diff_report_html(diff)
    assert "http://" not in html_doc and "https://" not in html_doc
    assert "HMI 双版本变更比对报告" in html_doc
    assert "261/261" in html_doc
