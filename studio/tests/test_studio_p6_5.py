# -*- coding: utf-8 -*-
"""Stage 2.6.5（P6.5）单元测试：7 大子系统直写 .cmtp、依赖防呆自动补建、诚实控件分级报告、零 CDN。"""
from __future__ import annotations

from pathlib import Path
import sys

STUDIO_ROOT = Path(r"C:/Path/To/AutoHMI-Open\studio")
if str(STUDIO_ROOT.parent) not in sys.path:
    sys.path.insert(0, str(STUDIO_ROOT.parent))

from studio.backend.ir_schema import audit_ir, make_empty_ir
from studio.backend.plugins.weintek_ebpro import WeintekEbproPlugin
from studio.backend.subsystems_manager import auto_populate_subsystems


def _make_full_p65_ir():
    ir = make_empty_ir("P65七大子系统校验")
    ir["devices"] = [
        {"id": "local", "name": "Local HMI", "driver": "LOCAL_HMI", "protocol": "internal"},
        {"id": "plc_m", "name": "MainPLC", "driver": "modbus_tcp", "ip": "192.0.2.10", "port": 502, "station_no": 1},
    ]
    ir["tags"] = [
        {"name": "TempPV", "address": "LW100", "comment": "烘箱温度"},
    ]
    ir["subsystems"] = {
        "strings": [
            {"key": "lbl_start", "zh_CN": "启动", "en_US": "Start", "ko_KR": "시작", "ja_JP": "開始"},
        ],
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
                "columns": [{"name": "TargetTemp", "type": "uint16"}, {"name": "Speed", "type": "float32"}],
                "records": [{"TargetTemp": 100, "Speed": 12.5}],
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
        {"id": "w_alm", "kind": "alarm_display", "rect": [20, 90, 460, 250], "props": {}},
        {"id": "w_trd", "kind": "trend_display", "rect": [480, 90, 920, 250], "address": "LW100", "props": {"title": "温度趋势"}},
        {"id": "w_evt", "kind": "event_display", "rect": [20, 270, 460, 420], "props": {"title": "事件记录"}},
        {"id": "w_his", "kind": "history_data_display", "rect": [480, 270, 920, 420], "address": "LW100", "props": {"title": "历史数据"}},
        {"id": "w_bar", "kind": "bar_graph", "rect": [20, 440, 120, 560], "address": "LW102", "props": {"label": "液位"}},
        {"id": "w_mtr", "kind": "meter", "rect": [150, 440, 310, 560], "address": "LW104", "props": {"label": "压力"}},
    ]
    return ir


def test_p65_dependency_audit_and_auto_populate():
    ir = make_empty_ir("依赖防呆")
    ir["windows"][0]["widgets"] = [
        {"id": "t1", "kind": "trend_display", "rect": [20, 20, 320, 180], "address": "LW120", "props": {"title": "温度"}},
        {"id": "a1", "kind": "event_display", "rect": [340, 20, 640, 180], "address": "LB210", "props": {"title": "事件"}},
    ]
    res = audit_ir(ir)
    kinds = {d["kind"] for d in res["dependency_issues"]}
    assert "missing_datalog_dependency" in kinds
    assert "missing_alarm_dependency" in kinds

    pop = auto_populate_subsystems(ir)
    assert pop["added_sampling_count"] >= 1
    assert pop["added_alarms_count"] >= 1
    after = audit_ir(pop["ir"])
    assert len(after["dependency_issues"]) == 0


def test_p65_seven_subsystems_written_into_cmtp_and_honest_report(tmp_path: Path):
    ir = _make_full_p65_ir()
    plugin = WeintekEbproPlugin()
    out_cmtp = tmp_path / "p65_full.cmtp"
    res = plugin.export_editable(ir, out_cmtp)

    assert res["ok"] is True
    assert out_cmtp.is_file() and res["output_bytes"] > 100000

    # 7 大子系统真实回读非空
    sub = res["subsystems_summary"]
    assert sub["ports"] >= 1
    assert sub["tags"] >= 1
    assert sub["labels"] >= 1
    assert sub["alarms"] >= 2
    assert sub["datalogs"] >= 1
    assert sub["recipes"] >= 1
    assert sub["macros"] >= 1

    # 诚实控件分级报告（P7-B: alarm_display + event_display 均为 100% 离线真原生直写，其余 4/5 类诚实归入 pending_offline_profiles）
    rep = res["widget_export_report"]
    assert rep["fake_placeholder_count"] == 0
    assert rep["native_offline_count"] >= 5  # bit_switch + alarm + event/history + trend
    assert rep["pending_offline_profiles_count"] >= 2  # bar/meter
    pend_map = {x["kind"]: x for x in rep["pending_offline_profiles"]}
    assert "trend_display" not in pend_map
    assert "history_data_display" not in pend_map
    assert "bar_graph" in pend_map


def test_p65_zero_cdn_frontend():
    fe_dir = STUDIO_ROOT / "frontend"
    for p in fe_dir.iterdir():
        if p.suffix.lower() in (".html", ".js", ".css"):
            txt = p.read_text(encoding="utf-8", errors="ignore").lower()
            assert "http://" not in txt and "https://" not in txt, f"发现外链: {p.name}"
