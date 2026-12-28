# -*- coding: utf-8 -*-
"""P8-B 端到端单测：西门子 DB/UDT 嵌套解析、控件目录校准与跳过归因、5 大标签驱动自动挂载、FAQ 规则接入 hmi_doctor。"""
from __future__ import annotations

import os

import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FAQ_DIR = Path(os.environ.get("WEINVIEW_FAQ_DIR", "C:/Path/To/FAQ"))
NEST_AP21 = Path(os.environ.get("WEINVIEW_SAMPLE_PATH", "C:/Path/To/Sample"))
PLC17_AP20 = Path(os.environ.get("WEINVIEW_SAMPLE_PATH", "C:/Path/To/Sample"))


def test_widget_catalog_497_aligned_and_reasons() -> None:
    data = json.loads((ROOT / "studio" / "backend" / "data" / "widget_catalog_497.json").read_text(encoding="utf-8"))
    assert data["mapping_aligned_with"].startswith("archive_reader.py PART_TYPE_MAP")
    assert data["scanned_projects_ok"] + data["scanned_projects_failed"] == data["scanned_projects_total"]
    assert sum(data["failed_reason_summary"].values()) == data["scanned_projects_failed"]
    by_pt = {it["part_type"]: it for it in data["items"]}
    assert "functionKey" in by_pt[33]["label"]
    assert "text" in by_pt[21]["label"]
    assert "bitSwitch" in by_pt[23]["label"]
    assert "alarmDisplay" in by_pt[38]["label"]
    assert "optionList" in by_pt[64]["label"]
    assert "jsObject" in by_pt[104]["label"]


@pytest.mark.skipif(not NEST_AP21.is_file(), reason="external 嵌套标签测试.ap21 not mounted")
def test_siemens_nested_db_interface_expansion() -> None:
    from studio.backend.plc_tag_importers import import_plc_tags

    rn = import_plc_tags(NEST_AP21)
    assert rn["ok"] is True
    assert rn["tag_count"] >= 20
    assert rn["live_idx_records"] > 0
    assert rn["unresolved_struct_count"] >= 10
    names = {t["tag_name"] for t in rn["tags"]}
    assert "M1正常数组0到10" in names
    assert not any(n.startswith("HMI显示.") for n in names)

    if PLC17_AP20.is_file():
        r20 = import_plc_tags(PLC17_AP20)
        assert r20["ok"] is True and r20["tag_count"] >= 1500
        assert r20["live_idx_records"] > 5000
        assert r20["unresolved_struct_count"] >= 400


def test_whmi_fidelity_symbolic_driver_routing() -> None:
    from studio.backend.weintek_codec import SYMBOLIC_COMPAT_DRIVERS
    from studio.backend.whmi_fidelity import detect_symbolic_drivers

    assert set(SYMBOLIC_COMPAT_DRIVERS.keys()) == {277, 445, 535, 121, 627}
    found = detect_symbolic_drivers({
        "devices": [
            {"name": "Local HMI", "driver_id": 255},
            {"name": "PLC_S7", "driver_id": 535},
            {"name": "PLC_INOV", "driver_id": 627},
            {"name": "PLC_AB", "driver_id": 121},
            {"name": "PLC_OMR", "driver_id": 445},
            {"name": "PLC_CDS", "driver_id": 277},
        ]
    })
    assert found == [121, 277, 445, 535, 627]


def test_whmi_roundtrip_all_5_symbolic_drivers(tmp_path: Path) -> None:
    py_emb = ROOT / "research_refs" / "superebpro-mcp-main" / ".venv" / "Scripts" / "python.exe"
    if not py_emb.is_file():
        return
    samples = [
        ("277", ROOT / "experiments/out/prod_3169x/cmt3169x_25d_twin.cmtp"),
        ("535", ROOT / "experiments/samples_public_plc/siemens_tia/sorting_ap21/EBProject1.cmtp"),
        ("445", ROOT / "experiments/samples_public_plc/omron_smc2/EBProject1.cmtp"),
        ("121", ROOT / "experiments/samples_public_plc/rockwell_l5x/EBProject1.cmtp"),
        ("627", Path(os.environ.get("WEINVIEW_SAMPLE_PATH", "C:/Path/To/Sample"))),
    ]
    for did, src in samples:
        if not src.is_file():
            continue
        dst = tmp_path / f"rt_{did}.cmtp"
        code = (
            f"import sys\n"
            f"sys.path.insert(0, {str(ROOT)!r})\n"
            f"from pathlib import Path\n"
            f"from studio.backend.weintek_codec import symbolic_compat_for_drivers\n"
            f"from emtp_toolkit import EmtpDocument\n"
            f"with symbolic_compat_for_drivers([{did}]):\n"
            f"    d = EmtpDocument.load({str(src)!r})\n"
            f"    d.save({str(dst)!r})\n"
        )
        subprocess.run([str(py_emb), "-c", code], check=True)
        assert dst.stat().st_size == src.stat().st_size, f"driver {did} delta != 0"
        assert dst.read_bytes() == src.read_bytes(), f"driver {did} not byte-exact"


def test_faq_rules_schema_and_hmi_doctor_hits() -> None:
    from studio.backend.hmi_doctor import diagnose_project, load_faq_rules

    rules = load_faq_rules()
    assert 25 <= len(rules) <= 35
    for r in rules:
        assert {"rule_id", "category", "severity", "source_faq_file", "check_condition", "fix_advice"}.issubset(r.keys())
        if FAQ_DIR.is_dir():
            assert (FAQ_DIR / r["source_faq_file"]).is_file(), f"Missing FAQ file: {r['source_faq_file']}"

    ir = {
        "project": {"model": "cMT3169X", "resolution": {"width": 1920, "height": 1080}},
        "windows": [
            {
                "id": 10,
                "widgets": [
                    {"id": "w1", "kind": "bit_switch", "rect": [10, 10, 120, 60], "binding": {"address": "LB0"}, "props": {}},
                ],
            }
        ],
        "subsystems": {
            "devices": [{"name": "S7_1500", "driver_id": 535}],
            "tags": [],
            "alarms": [{"id": "a1", "address": "LB1"}],
            "datalogs": [{"id": "dl1", "address": "LW0"}],
            "recipes": [{"id": "rc1", "name": "R1"}],
            "macros": [{"id": "m1", "code": "macro_command main()\nif x == 1 then\n  return\nelse if x == 2 then\nend if\nend macro_command"}],
            "operation_log": {"enabled": False},
        },
    }
    res = diagnose_project(ir)
    hit_map = {h["rule_id"]: h for h in res["faq_hits"]}
    assert "FAQ-SIEMENS-001" in hit_map and hit_map["FAQ-SIEMENS-001"]["kind"] == "advisory"
    assert hit_map["FAQ-SIEMENS-001"]["severity"] != "error"
    assert "FAQ-SIEMENS-002" in hit_map and hit_map["FAQ-SIEMENS-002"]["kind"] == "defect"
    assert "FAQ-MACRO-001" in hit_map and hit_map["FAQ-MACRO-001"]["kind"] == "defect"
    assert "FAQ-ALARM-001" in hit_map
    assert "FAQ-DATALOG-001" in hit_map
    assert "FAQ-SECURITY-001" in hit_map
    assert "FAQ-INTERLOCK-001" in hit_map
    assert "FAQ-OPLOG-001" in hit_map
    assert res["summary"]["faq_hit_count"] == len(res["faq_hits"])
    assert res["summary"]["faq_defect_count"] + res["summary"]["faq_advisory_count"] == len(res["faq_hits"])
