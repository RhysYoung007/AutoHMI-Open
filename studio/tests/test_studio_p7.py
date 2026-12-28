# -*- coding: utf-8 -*-
"""Stage 2.7（P7）单元测试：移除 alarm_bar、零 DW/TX 假占位框、WeinviewEbpro 原生模板队列与采集工具。"""
from __future__ import annotations

from pathlib import Path
import sys

STUDIO_ROOT = Path(r"C:/Path/To/AutoHMI-Open\studio")
if str(STUDIO_ROOT.parent) not in sys.path:
    sys.path.insert(0, str(STUDIO_ROOT.parent))

from studio.backend.ir_schema import WIDGET_CATALOG_7X35, audit_ir, make_empty_ir
from studio.backend.plugins.weintek_ebpro import _build_widget_export_report, _map_ir_to_superebpro_spec
from studio.backend.subsystems_manager import auto_populate_subsystems


def _make_p7_native_ir():
    ir = make_empty_ir("P7真原生注入工程")
    ir["devices"] = [
        {"id": "local", "name": "Local HMI", "driver": "LOCAL_HMI", "protocol": "internal"},
        {"id": "plc_m", "name": "MainPLC", "driver": "modbus_tcp", "ip": "192.0.2.10", "port": 502, "station_no": 1},
    ]
    ir["tags"] = [{"name": "TempPV", "address": "LW100", "comment": "烘箱温度"}]
    ir["subsystems"] = {
        "strings": [{"key": "lbl_start", "zh_CN": "启动", "en_US": "Start", "ko_KR": "시작", "ja_JP": "開始"}],
        "alarms": [
            {"id": "a1", "kind": "bit", "address": "LB110", "message": "急停触发", "ack_address": "LB111"},
            {"id": "a2", "kind": "word", "address": "LW100", "message": "温度超限", "threshold": 80, "condition": "gt"},
        ],
        "sampling": [
            {
                "id": "s1",
                "name": "ProcessLog",
                "address": "LW100",
                "interval_sec": 1,
                "channels": [{"name": "Temp", "type": "float32", "address": "LW100"}],
            }
        ],
        "recipes": [
            {
                "id": "r1",
                "name": "CoatingRecipe",
                "columns": [{"name": "TargetTemp", "type": "uint16"}],
                "records": [{"TargetTemp": 100}],
            }
        ],
        "macros": [
            {
                "id": "m1",
                "name": "InitMacro",
                "macro_id": 0,
                "code": 'short v = 7\nSetData(v, "Local HMI", LW, 100, 1)',
                "run_on_init": True,
            }
        ],
    }
    ir["windows"][0]["widgets"] = [
        {"id": "w_btn", "kind": "bit_switch", "rect": [20, 20, 140, 70], "address": "LB100", "props": {"label": "启停"}},
        {"id": "w_alm", "kind": "alarm_display", "rect": [20, 90, 460, 270], "props": {"title": "报警显示"}},
        {"id": "w_trd", "kind": "trend_display", "rect": [490, 90, 980, 290], "address": "LW100", "props": {"title": "温度趋势"}},
        {"id": "w_evt", "kind": "event_display", "rect": [20, 290, 460, 470], "props": {"title": "事件记录"}},
    ]
    return ir


def test_p7_alarm_bar_removed_from_catalog():
    all_kinds = {it["kind"] for grp in WIDGET_CATALOG_7X35 for it in grp["items"]}
    assert "alarm_bar" not in all_kinds


def test_p7_zero_fake_dw_tx_placeholders():
    ir = _make_p7_native_ir()
    ir["windows"][0]["widgets"].extend([
        {"id": "w_his", "kind": "history_data_display", "rect": [490, 310, 980, 470], "address": "LW100", "props": {"title": "历史数据"}},
        {"id": "w_bar", "kind": "bar_graph", "rect": [20, 490, 120, 580], "address": "LW102", "props": {"label": "液位"}},
        {"id": "w_mtr", "kind": "meter", "rect": [150, 490, 310, 580], "address": "LW104", "props": {"label": "压力"}},
        {"id": "w_rcp", "kind": "recipe_view", "rect": [340, 490, 700, 580], "props": {"title": "配方"}},
    ])
    spec, _ = _map_ir_to_superebpro_spec(ir)
    objs = spec["pages"][0]["objects"]
    # P7-D v16.2: alarm/event/trend/recipe 均由 EmtpDocument 后处理精准直插，superebpro spec 仅含基础真原生 w_btn，0 假占位框！
    assert [o["id"] for o in objs] == ["w_btn"]

    rep = _build_widget_export_report(ir)
    assert rep["fake_placeholder_count"] == 0
    pend = {x["kind"] for x in rep["pending_offline_profiles"]}
    assert {"bar_graph", "meter"}.issubset(pend)
    assert {"alarm_display", "event_display", "history_data_display", "trend_display", "recipe_view"}.isdisjoint(pend)


def test_p7_capture_tool_exists_and_zero_cdn():
    tool = STUDIO_ROOT / "tools" / "capture_native_template.py"
    assert tool.is_file()
    assert "EB_CLIPBOARD_FORMAT_NAME" in tool.read_text(encoding="utf-8")

    fe_dir = STUDIO_ROOT / "frontend"
    for p in fe_dir.iterdir():
        if p.suffix.lower() in (".html", ".js", ".css"):
            txt = p.read_text(encoding="utf-8", errors="ignore").lower()
            assert "http://" not in txt and "https://" not in txt, f"发现外链: {p.name}"
