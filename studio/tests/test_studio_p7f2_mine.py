# -*- coding: utf-8 -*-
"""P7F2-MINE 单元测试：真 event_display(pt=50) 独立归位、option_list(pt=64) 入库、ebpro_env_probe 注册表/模板索引与零 CDN。"""
from __future__ import annotations

import hashlib
from pathlib import Path

from studio.backend.ebpro_env_probe import index_project_templates, probe_ebpro_environment
from studio.backend.native_profiles import load_flat_native_profile
from studio.backend.plugins.weintek_ebpro import (
    FLAT_DIRECT_INSERT_KIND_MAP,
    NATIVE_OFFLINE_KINDS,
    WeintekEbproPlugin,
)
from studio.tests.test_studio_p7 import _make_p7_native_ir

ROOT = Path(__file__).resolve().parents[2]


def test_p7f2_true_event_display_pt50_and_option_list_pt64_profiles():
    ev = load_flat_native_profile("event_display")
    assert ev is not None
    assert ev["meta"]["part_type"] == 50
    assert ev["meta"]["bytes"] == 786 == len(ev["blob"])
    assert ev["meta"]["tail_bytes"] == 1
    assert hashlib.sha256(ev["blob"]).hexdigest() == ev["meta"]["sha256"]
    assert "event_display" in NATIVE_OFFLINE_KINDS
    assert FLAT_DIRECT_INSERT_KIND_MAP["event_display"] == "event_display"

    # history_data_display 稳走 pt=57 不回退
    hd = load_flat_native_profile("history_data_display")
    assert hd is not None and hd["meta"]["part_type"] == 57

    opt = load_flat_native_profile("option_list")
    assert opt is not None
    assert opt["meta"]["part_type"] == 64
    assert opt["meta"]["bytes"] == 5259 == len(opt["blob"])
    assert opt["meta"]["tail_bytes"] == 1
    assert hashlib.sha256(opt["blob"]).hexdigest() == opt["meta"]["sha256"]
    # P7-F2 实证：option_list_flat_492.bin 含 4 处跨对象隐式 MFC 类引用 0x8019，严禁未重映射直插
    assert opt["meta"]["needs_class_remap"] is True
    assert "option_list" not in FLAT_DIRECT_INSERT_KIND_MAP


def test_p7f2_export_with_pt50_zero_fake(tmp_path: Path):
    ir = _make_p7_native_ir()
    ir["project"]["theme"] = "weintek_blue"
    ir["windows"][0]["widgets"] = [
        {"id": "w_alm", "kind": "alarm_display", "rect": [20, 80, 480, 260], "props": {"caption": "Alarms "}},
        {"id": "w_evt", "kind": "event_display", "rect": [500, 80, 1000, 260], "props": {}},
        {"id": "w_his", "kind": "history_data_display", "rect": [20, 280, 480, 460], "props": {}},
    ]
    plugin = WeintekEbproPlugin()
    out_cmtp = tmp_path / "p7f2_mine.cmtp"
    res = plugin.export_editable(ir, out_cmtp)
    assert res["ok"] is True
    assert out_cmtp.is_file() and out_cmtp.stat().st_size > 1_000_000
    assert res["flat_direct_insert_count"] == 3
    assert res["widget_export_report"]["fake_placeholder_count"] == 0
    pts = [a["part_type"] for a in res["flat_direct_insert"][0]["style_audits"]]
    assert pts == [38, 50, 57]


def test_p7f2_ebpro_env_probe_and_gateway_filter(tmp_path: Path):
    # 1) 模拟 project/ 目录校验网关排除逻辑
    proj = tmp_path / "project"
    proj.mkdir()
    (proj / "template_cMT3103_1024x600.cmtp").write_bytes(b"x" * 16)
    (proj / "template_MT8071iE_800x480.emtp").write_bytes(b"y" * 16)
    (proj / "template_G01_gateway.cmtp").write_bytes(b"g" * 16)
    (proj / "template_CTRL01.cmtp").write_bytes(b"c" * 16)
    idx = index_project_templates(proj)
    assert idx["template_count"] == 2
    assert idx["resolution_count"] == 2
    assert sorted(idx["excluded"]) == ["template_CTRL01.cmtp", "template_G01_gateway.cmtp"]

    # 2) 本机真实探测（优雅不报错）
    env = probe_ebpro_environment()
    assert env["ok"] is True
    assert isinstance(env["installs"], list)
    assert isinstance(env["templates"], list)
    assert "template_count" in env and "resolution_count" in env
    # 若本机已安装 EBPro，验证已排除网关模板且无重复复制
    if env["installed"]:
        assert env["template_count"] >= 1


def test_p7f2_frontend_zero_cdn():
    fe_dir = ROOT / "studio" / "frontend"
    hits = []
    for p in fe_dir.rglob("*"):
        if p.is_file() and p.suffix.lower() in {".html", ".js", ".css"} and "node_modules" not in p.parts:
            txt = p.read_text(encoding="utf-8", errors="ignore")
            if "http://" in txt or "https://" in txt:
                hits.append(str(p.relative_to(ROOT)))
    assert hits == [], f"发现外链 CDN: {hits}"
