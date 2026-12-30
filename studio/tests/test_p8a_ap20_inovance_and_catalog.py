# -*- coding: utf-8 -*-
"""P8-A 端到端单测：西门子 .ap20/嵌套标签、汇川 AutoShop CSV 与 627 无损兼容层、控件指纹表与 .rgignore。"""
from __future__ import annotations

import os

import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

AP20_PATH = Path(os.environ.get("WEINVIEW_SAMPLE_PATH", "C:/Path/To/Sample"))
AP21_V21_PATH = Path(os.environ.get("WEINVIEW_SAMPLE_PATH", "C:/Path/To/Sample"))
AP21_NEST_PATH = Path(os.environ.get("WEINVIEW_SAMPLE_PATH", "C:/Path/To/Sample"))
INOVANCE_VAR1 = Path(os.environ.get("WEINVIEW_SAMPLE_PATH", "C:/Path/To/Sample"))
INOVANCE_VAR2 = Path(os.environ.get("WEINVIEW_SAMPLE_PATH", "C:/Path/To/Sample"))
INOVANCE_SIMPLE = Path(os.environ.get("WEINVIEW_SAMPLE_PATH", "C:/Path/To/Sample"))
INOVANCE_CMTP = Path(os.environ.get("WEINVIEW_SAMPLE_PATH", "C:/Path/To/Sample"))
INOVANCE_EB1 = Path(os.environ.get("WEINVIEW_SAMPLE_PATH", "C:/Path/To/Sample"))


def test_rgignore_and_gitignore_rules() -> None:
    rg = (ROOT / ".rgignore").read_text(encoding="utf-8")
    gi = (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert ".cache/" in rg and ".archive/" in rg
    assert ".cache/" in gi and ".archive/" in gi


def test_widget_catalog_497_schema() -> None:
    cat_p = ROOT / "studio" / "backend" / "data" / "widget_catalog_497.json"
    assert cat_p.is_file()
    data = json.loads(cat_p.read_text(encoding="utf-8"))
    assert data["scanned_projects_ok"] >= 30
    assert data["unique_part_types"] >= 50
    assert data["total_widget_instances"] >= 30000
    pts = {it["part_type"] for it in data["items"]}
    assert {33, 21, 23, 38, 41, 45, 48, 64, 104}.issubset(pts)


@pytest.mark.skipif(not AP20_PATH.is_file(), reason="external PLC17 .ap20 sample not mounted")
def test_siemens_plc17_ap20_and_v21_in_place() -> None:
    from studio.backend.plc_tag_importers import import_plc_tags

    r20 = import_plc_tags(AP20_PATH)
    assert r20["ok"] is True
    assert r20["project_version"].startswith("ap20")
    assert "1515" in r20["cpu_model"]
    assert r20["tag_count"] >= 1000

    if AP21_V21_PATH.is_file():
        r21 = import_plc_tags(AP21_V21_PATH)
        assert r21["ok"] is True and r21["tag_count"] >= 1000

    if AP21_NEST_PATH.is_file():
        rn = import_plc_tags(AP21_NEST_PATH)
        assert rn["ok"] is True and rn["tag_count"] >= 8


@pytest.mark.skipif(not INOVANCE_VAR1.is_file(), reason="external Inovance AutoShop CSV not mounted")
def test_inovance_autoshop_csv_importers() -> None:
    from studio.backend.plc_tag_importers import import_plc_tags

    r1 = import_plc_tags(INOVANCE_VAR1)
    assert r1["ok"] is True
    assert r1["brand"] == "Inovance"
    assert r1["ebpro_driver_id"] == 627
    assert r1["tag_count"] >= 400
    assert any(t["tag_name"] == "Pre_PLC.自动运行" for t in r1["tags"])

    if INOVANCE_VAR2.is_file():
        r2 = import_plc_tags(INOVANCE_VAR2)
        assert r2["ok"] is True and r2["tag_count"] >= 5000
        assert any(t["tag_name"] == "HMI_启动条件[0]" for t in r2["tags"])

    if INOVANCE_SIMPLE.is_file():
        r3 = import_plc_tags(INOVANCE_SIMPLE)
        assert r3["ok"] is True and r3["tag_count"] == 5
        assert any("[X0]" in t["comment"] for t in r3["tags"])


@pytest.mark.skipif(not INOVANCE_CMTP.is_file(), reason="external Inovance 627 .cmtp not mounted")
def test_inovance_627_byte_exact_roundtrip(tmp_path: Path) -> None:
    from studio.backend.weintek_codec import INOVANCE_627_DRIVER_ID, inovance_627_compat

    assert INOVANCE_627_DRIVER_ID == 627
    assert callable(inovance_627_compat)

    from studio.backend.paths import resolve_superebpro_python
    py_emb = resolve_superebpro_python()
    if not py_emb.is_file():
        return
    for src in (INOVANCE_CMTP, INOVANCE_EB1):
        if not src.is_file():
            continue
        dst = tmp_path / f"rt_627_{src.name}"
        code = (
            f"import sys\n"
            f"sys.path.insert(0, {str(ROOT)!r})\n"
            f"from emtp_toolkit import EmtpDocument\n"
            f"from studio.backend.weintek_codec import inovance_627_compat\n"
            f"with inovance_627_compat():\n"
            f"    d = EmtpDocument.load({str(src)!r})\n"
            f"    d.save({str(dst)!r})\n"
        )
        subprocess.run([str(py_emb), "-c", code], check=True)
        assert dst.stat().st_size == src.stat().st_size
        assert dst.read_bytes() == src.read_bytes()
