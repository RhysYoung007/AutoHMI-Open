# -*- coding: utf-8 -*-
"""P7 端到端单测：四大标签型 PLC 工程直读引擎（真实 GitHub/本地多样本 + FastAPI + MCP）。"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
SAMPLES = ROOT / "experiments" / "samples_public_plc"

REQUIRED_KEYS = {
    "brand",
    "protocol",
    "source_file",
    "project_version",
    "tag_name",
    "data_type",
    "is_bit",
    "word_size",
    "array_dims",
    "struct_path",
    "access",
    "comment",
    "ebpro_driver_id",
}


def _has_sample(rel: str) -> bool:
    return (SAMPLES / rel).is_file()


def test_siemens_missing_system_dir_raises(tmp_path: Path) -> None:
    from studio.backend.plc_tag_importers import import_plc_tags

    orphan = tmp_path / "orphan.ap18"
    orphan.write_text("<Project />", encoding="utf-8")
    with pytest.raises(FileNotFoundError, match="PEData.plf"):
        import_plc_tags(orphan)


@pytest.mark.skipif(
    not _has_sample("siemens_tia/sorting_ap21/基于西门子 S7-1500 的大小包光电分拣虚拟仿真系统.ap21"),
    reason="Siemens ap21 public sample not downloaded",
)
def test_siemens_tia_ap21_and_ap19_real_samples() -> None:
    from studio.backend.plc_tag_importers import import_plc_tags

    r21 = import_plc_tags(SAMPLES / "siemens_tia/sorting_ap21/基于西门子 S7-1500 的大小包光电分拣虚拟仿真系统.ap21")
    assert r21["ok"] is True
    assert r21["brand"] == "Siemens"
    assert r21["ebpro_driver_id"] == 535
    assert r21["project_version"].startswith("ap21")
    assert r21["tag_count"] >= 10
    names = {t["tag_name"]: t for t in r21["tags"]}
    assert "启动按钮" in names and names["启动按钮"]["data_type"] == "BOOL"
    assert "传送带" in names and names["传送带"]["is_bit"] is True
    assert REQUIRED_KEYS.issubset(r21["tags"][0].keys())

    if _has_sample("siemens_tia/evaluation_ap19/evaluation.ap19"):
        r19 = import_plc_tags(SAMPLES / "siemens_tia/evaluation_ap19/evaluation.ap19")
        assert r19["ok"] is True
        assert r19["project_version"].startswith("ap19")
        assert "1511" in r19["cpu_model"]


@pytest.mark.skipif(
    not _has_sample("omron_smc2/MD5LibExample.smc2"),
    reason="Omron smc2 public samples not downloaded",
)
def test_omron_smc2_real_samples() -> None:
    from studio.backend.plc_tag_importers import import_plc_tags

    for rel, min_cnt in [
        ("omron_smc2/LineProtocolLibExample.smc2", 40),
        ("omron_smc2/MD5LibExample.smc2", 60),
        ("omron_smc2/SHA1LibExample.smc2", 60),
    ]:
        res = import_plc_tags(SAMPLES / rel)
        assert res["ok"] is True
        assert res["brand"] == "Omron"
        assert res["ebpro_driver_id"] == 445
        assert res["slwd_file_count"] >= 1
        assert res["tag_count"] >= min_cnt
        assert REQUIRED_KEYS.issubset(res["tags"][0].keys())


@pytest.mark.skipif(
    not _has_sample("rockwell_l5x/Unit1_EM01_Buffertank_Program.L5X"),
    reason="Rockwell L5X public samples not downloaded",
)
def test_rockwell_l5x_real_samples_and_udt_expansion() -> None:
    from studio.backend.plc_tag_importers import import_plc_tags

    r_buf = import_plc_tags(SAMPLES / "rockwell_l5x/Unit1_EM01_Buffertank_Program.L5X")
    assert r_buf["ok"] is True
    assert r_buf["brand"] == "Rockwell"
    assert r_buf["ebpro_driver_id"] == 121
    assert r_buf["tag_count"] >= 1000
    buf_names = {t["tag_name"] for t in r_buf["tags"]}
    assert "EquipmentModule.Selected" in buf_names
    assert "EquipmentModule.Request_SC.Execute_to_Completing" in buf_names

    r_srv = import_plc_tags(SAMPLES / "rockwell_l5x/Servo_Object_AOI.L5X")
    assert r_srv["ok"] is True and r_srv["tag_count"] >= 100
    assert any(t["tag_name"].startswith("PackML.Cmd.") for t in r_srv["tags"])

    r_rec = import_plc_tags(SAMPLES / "rockwell_l5x/Unit1_Recipe_Manager_Program.L5X")
    assert r_rec["ok"] is True and r_rec["tag_count"] >= 50


@pytest.mark.skipif(
    not _has_sample("codesys_xml/MachineArm_20250828.Device.Application.xml"),
    reason="CODESYS XML samples not present",
)
def test_codesys_symbol_xml_nested_struct_array() -> None:
    from studio.backend.plc_tag_importers import export_tags_to_ebpro_csv, import_plc_tags

    r_arm = import_plc_tags(SAMPLES / "codesys_xml/MachineArm_20250828.Device.Application.xml")
    assert r_arm["ok"] is True
    assert r_arm["brand"] == "CODESYS"
    assert r_arm["ebpro_driver_id"] == 277
    assert r_arm["tag_count"] >= 1500
    arm_names = {t["tag_name"]: t for t in r_arm["tags"]}
    assert "Application.PLC.aAxisControl[0].fbPower.Axis.bRegulatorOn" in arm_names
    assert arm_names["Application.PLC.aAxisControl[0].fbPower.Axis.bRegulatorOn"]["data_type"] == "BOOL"

    csv_text = export_tags_to_ebpro_csv(r_arm["tags"][:10], device_name="CODESYS_V3")
    assert "Tag Name,Device,Data Type,Address,Comment" in csv_text
    assert "CODESYS_V3" in csv_text

    if _has_sample("codesys_xml/demo_456.xml"):
        r456 = import_plc_tags(SAMPLES / "codesys_xml/demo_456.xml")
        assert r456["ok"] is True and r456["tag_count"] >= 1500


@pytest.mark.skipif(
    not _has_sample("omron_smc2/LineProtocolLibExample.smc2"),
    reason="Omron sample not present",
)
def test_api_plc_tags_import_and_mcp() -> None:
    from studio.backend.app import app

    sample_path = str((SAMPLES / "omron_smc2/LineProtocolLibExample.smc2").resolve())
    client = TestClient(app)
    resp = client.post(
        "/api/plc-tags/import",
        json={"path": sample_path, "preview_limit": 10, "device_name": "OMRON_NJ"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    assert data["brand"] == "Omron"
    assert data["tag_count"] >= 40
    assert data["preview_count"] == 10
    assert "OMRON_NJ" in data["ebpro_csv"]

    # Also test MCP import_plc_tags tool via stdio
    msgs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "import_plc_tags", "arguments": {"path": sample_path, "preview_limit": 5}},
        },
    ]
    proc = subprocess.run(
        [sys.executable, str(ROOT / "studio" / "mcp_server" / "server.py")],
        input="\n".join(json.dumps(m) for m in msgs) + "\n",
        text=True,
        encoding="utf-8",
        capture_output=True,
        timeout=20,
        check=True,
    )
    out_lines = [json.loads(ln) for ln in proc.stdout.splitlines() if ln.strip()]
    by_id = {r["id"]: r for r in out_lines}
    payload = json.loads(by_id[2]["result"]["content"][0]["text"])
    assert payload["ok"] is True and payload["tag_count"] >= 40 and payload["preview_count"] == 5


@pytest.mark.skipif(
    not _has_sample("siemens_tia/PLC_10/SJ-3溶剂阳极PLC_2025.12.18.ap18"),
    reason="Siemens ap18 factory sample PLC_10 not present",
)
def test_siemens_plc10_ap18_factory_sample() -> None:
    from studio.backend.plc_tag_importers import import_plc_tags

    r18 = import_plc_tags(SAMPLES / "siemens_tia/PLC_10/SJ-3溶剂阳极PLC_2025.12.18.ap18")
    assert r18["ok"] is True
    assert r18["brand"] == "Siemens"
    assert r18["ebpro_driver_id"] == 535
    assert r18["project_version"].startswith("ap18")
    assert "1510SP" in r18["cpu_model"]
    assert r18["tag_count"] >= 500
    assert REQUIRED_KEYS.issubset(r18["tags"][0].keys())


def test_p75_compat_exports_and_byte_exact_roundtrip(tmp_path: Path) -> None:
    from studio.backend.weintek_codec import (
        OMRON_445_DRIVER_ID,
        ROCKWELL_121_DRIVER_ID,
        SIEMENS_535_DRIVER_ID,
        omron_445_compat,
        rockwell_121_compat,
        siemens_535_compat,
    )

    assert SIEMENS_535_DRIVER_ID == 535
    assert OMRON_445_DRIVER_ID == 445
    assert ROCKWELL_121_DRIVER_ID == 121
    assert callable(siemens_535_compat)
    assert callable(omron_445_compat)
    assert callable(rockwell_121_compat)

    py_emb = ROOT / "research_refs" / "superebpro-mcp-main" / ".venv" / "Scripts" / "python.exe"
    if not py_emb.is_file():
        return
    cases = [
        ("siemens_tia/evaluation_ap19/EBProject1.cmtp", "siemens_535_compat"),
        ("siemens_tia/sorting_ap21/EBProject1.cmtp", "siemens_535_compat"),
        ("siemens_tia/PLC_10/EBProject1.cmtp", "siemens_535_compat"),
        ("omron_smc2/EBProject1.cmtp", "omron_445_compat"),
        ("rockwell_l5x/EBProject1.cmtp", "rockwell_121_compat"),
    ]
    for rel, fn_name in cases:
        src = SAMPLES / rel
        if not src.is_file():
            continue
        dst = tmp_path / f"rt_{fn_name}_{src.parent.name}.cmtp"
        code = (
            f"import sys\n"
            f"sys.path.insert(0, {str(ROOT)!r})\n"
            f"from emtp_toolkit import EmtpDocument\n"
            f"from studio.backend.weintek_codec import {fn_name}\n"
            f"with {fn_name}():\n"
            f"    d = EmtpDocument.load({str(src)!r})\n"
            f"    d.save({str(dst)!r})\n"
        )
        subprocess.run([str(py_emb), "-c", code], check=True)
        assert dst.stat().st_size == src.stat().st_size, f"{rel}: delta != 0"
        assert dst.read_bytes() == src.read_bytes(), f"{rel}: not byte-exact"
