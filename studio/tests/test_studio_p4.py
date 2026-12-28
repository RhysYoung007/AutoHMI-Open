# -*- coding: utf-8 -*-
"""Stage 2.4 (P4) 全套离线单元测试。"""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from studio.backend.app import app
from studio.backend.ir_schema import audit_ir, detect_english_overflow
from studio.backend.plugins.weintek_ebpro import _map_ir_to_superebpro_spec
from studio.backend.subsystems_manager import export_all_subsystems
from studio.backend.template_catalog import generate_template_ir

client = TestClient(app)


def test_p4_44_system_windows_and_popup_40_safe_range() -> None:
    ir = generate_template_ir("tpl_lithium_coater", project_name="P4系统窗口测试", width=1024, height=600)
    sys_wins = [w for w in ir["windows"] if w["window_group"] == "system"]
    assert len(sys_wins) == 44
    assert len([w for w in sys_wins if w["sys_group"] == "core"]) == 7
    assert len([w for w in sys_wins if w["sys_group"] == "keypad"]) == 19
    assert len([w for w in sys_wins if w["sys_group"] == "auth_std"]) == 18

    pop_wins = [w for w in ir["windows"] if w["window_group"] == "popup"]
    assert len(pop_wins) == 1
    assert 10 <= pop_wins[0]["id"] <= 49
    assert pop_wins[0]["id"] == 40

    # 导出时跳过 44 系统窗口，仅扁平输出 6 普通页 + 1 弹窗页
    spec, _ = _map_ir_to_superebpro_spec(ir)
    assert [p["id"] for p in spec["pages"]] == [10, 11, 12, 13, 14, 15, 40]


def test_p4_subsystems_lbl_roundtrip_and_sampling_csv(tmp_path: Path) -> None:
    ir = generate_template_ir("tpl_lithium_coater", width=1024, height=600)
    res = export_all_subsystems(ir, tmp_path)
    assert res["ok"] is True
    assert res["lbl"]["bytes"] > 0
    assert res["lbl"]["readback_count"] == res["lbl"]["entry_count"]
    assert res["sampling_csv"]["bytes"] > 0
    assert Path(res["lbl"]["path"]).is_file()
    assert Path(res["sampling_csv"]["path"]).is_file()


def test_p4_multi_plc_conflict_and_alarm_truncation_audit() -> None:
    ir = generate_template_ir("tpl_lithium_coater", width=1024, height=600)
    ir["devices"].extend(
        [
            {"id": "plc_a", "name": "PLC_A", "driver": "MODBUS_TCP", "protocol": "modbus", "ip": "192.168.1.10", "port": 502, "station_no": 1},
            {"id": "plc_b", "name": "PLC_B", "driver": "MODBUS_TCP", "protocol": "modbus", "ip": "192.168.1.10", "port": 502, "station_no": 1},
        ]
    )
    ir["subsystems"]["alarms"].append(
        {"id": "alm_long", "address": "LB205", "level": "warning", "message": "这是一条明显超过十二个汉字长度的测试报警文案", "color": "#DC2626"}
    )
    audit = audit_ir(ir)
    assert audit["ok"] is False
    kinds = {c["kind"] for c in audit["plc_conflicts"]}
    assert "duplicate_ip" in kinds
    assert "duplicate_station" in kinds
    assert len(audit["alarm_truncation_warnings"]) >= 1


def test_p4_english_overflow_detection() -> None:
    ir = generate_template_ir("tpl_lithium_coater", width=1024, height=600)
    ir["subsystems"]["strings"].append(
        {"key": "very_long_en", "zh_CN": "启", "en_US": "Extremely Long English Button Label Overflow"}
    )
    # 绑定到一个窄按钮上
    w10 = next(w for w in ir["windows"] if w["id"] == 10)
    w10["widgets"].append(
        {"id": "narrow_btn", "kind": "bit_switch", "rect": [700, 520, 780, 570], "address": "LB199", "props": {"label_key": "String://very_long_en", "font_size": 16}}
    )
    ovs = detect_english_overflow(ir)
    assert any(o["widget_id"] == "narrow_btn" for o in ovs)


def test_p4_single_file_html_demo_zero_cdn(tmp_path: Path) -> None:
    ir = generate_template_ir("tpl_lithium_coater", width=1024, height=600)
    out_html = tmp_path / "demo.html"
    r = client.post("/api/export/html-demo", json={"ir": ir, "out_path": str(out_html)})
    assert r.status_code == 200
    d = r.json()
    assert d["ok"] is True
    assert d["zero_cdn"] is True
    assert d["bytes"] > 1000
    html_text = out_html.read_text(encoding="utf-8")
    assert "http://" not in html_text.lower()
    assert "https://" not in html_text.lower()
