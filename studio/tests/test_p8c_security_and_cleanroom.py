# -*- coding: utf-8 -*-
"""P8-C 端到端安全止血与 Clean-Room 方案 A 验真测试。"""
from __future__ import annotations

import os

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]


def test_macro_sandbox_blocks_python_escape() -> None:
    from studio.backend.macro_sandbox import run_macro_cases

    src = """
macro_command main()
short x
x = ().__class__.__base__.__subclasses__().__len__()
end macro_command
"""
    res = run_macro_cases(src, [{"name": "escape_attempt", "initial_regs": {}, "expected_regs": {}}])
    assert res["ok"] is False
    assert res["failed"] == 1
    assert "安全拦截" in str(res["results"][0].get("error") or "")

    src_attr = "macro_command main()\nshort y\ny = a.b\nend macro_command"
    res2 = run_macro_cases(src_attr, [{"name": "attr_block", "initial_regs": {}, "expected_regs": {}}])
    assert res2["ok"] is False
    assert "Attribute" in str(res2["results"][0].get("error") or "")

    src_dos = "macro_command main()\nint z\nz = 1 << 999999\nend macro_command"
    res3 = run_macro_cases(src_dos, [{"name": "lshift_dos", "initial_regs": {}, "expected_regs": {}}])
    assert res3["ok"] is False
    assert "左移" in str(res3["results"][0].get("error") or "")

    src_ok = 'macro_command main()\nshort v\nGetData(v, "Local HMI", LW, 0, 1)\nv = v + 1\nSetData(v, "Local HMI", LW, 1, 1)\nend macro_command'
    res4 = run_macro_cases(src_ok, [{"name": "snap", "initial_regs": {"LW0": 41}, "expected_regs": {"LW1": 42}}])
    assert res4["ok"] is True
    assert res4["results"][0]["after_regs"]["LW1"] == 42


def test_race_detector_supports_objects_and_widgets() -> None:
    from studio.backend.race_detector import audit_project_races

    ir = {
        "windows": [
            {
                "id": 10,
                "objects": [
                    {"id": "o1", "binding": {"address": "LB1"}, "props": {"visibility_address": "LB4"}},
                ],
            }
        ],
        "subsystems": {
            "macros": [
                {"name": "M1", "periodic": True, "source": 'macro_command main()\nbool a\nSetData(a, "Local HMI", LB, 4, 1)\nend macro_command'},
                {"name": "M2", "periodic": True, "code": 'macro_command main()\nbool b\nSetData(b, "Local HMI", LB, 1, 1)\nend macro_command'},
            ]
        },
    }
    res = audit_project_races(ir)
    assert any(i["code"] == "ASYNC_VISIBILITY_RACE" for i in res["issues"])


def test_commissioning_report_rejects_unknown_model() -> None:
    from studio.backend.app import app

    client = TestClient(app)
    r = client.post(
        "/api/commissioning/report",
        json={"ir": {"project": {"model": "FakeModel-999", "model_id": 999999}, "windows": []}},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["model_check"]["ok"] is False
    assert data["ok"] is False
    assert any(it["code"] == "MODEL_UNKNOWN" for it in data["issues"])


@pytest.mark.parametrize(
    "expected_did,path",
    [
        (277, ROOT / "experiments/out/prod_3169x/cmt3169x_25d_twin.cmtp"),
        (535, ROOT / "experiments/samples_public_plc/siemens_tia/sorting_ap21/EBProject1.cmtp"),
        (445, ROOT / "experiments/samples_public_plc/omron_smc2/EBProject1.cmtp"),
        (121, ROOT / "experiments/samples_public_plc/rockwell_l5x/EBProject1.cmtp"),
        (627, Path(os.environ.get("WEINVIEW_SAMPLE_PATH", "C:/Path/To/Sample"))),
    ],
)
def test_single_process_cleanroom_detect_symbolic_drivers(expected_did: int, path: Path) -> None:
    if not path.is_file():
        pytest.skip(f"sample not present: {path}")
    from studio.backend.weintek_codec.archive_reader import read_weintek_archive
    from studio.backend.whmi_fidelity import detect_symbolic_drivers

    arch = read_weintek_archive(path)
    detected = detect_symbolic_drivers(arch)
    assert expected_did in detected, f"expected {expected_did} in {detected} for {path.name}"


def test_no_zombie_frontend_js_and_no_hardcoded_root() -> None:
    for name in ("p6_features.js", "p7g6_toolbox.js", "p7g7_js_studio.js", "p7g8_subsystems_table.js", "twin_xray.js", "ui_pro_studio.js"):
        assert not (ROOT / "studio" / "frontend" / name).exists()
    for mod in ("app.py", "model_catalog.py", "io_catalog.py"):
        txt = (ROOT / "studio" / "backend" / mod).read_text(encoding="utf-8")
        assert 'Path(r"C:/Path/To/AutoHMI-Open")' not in txt
