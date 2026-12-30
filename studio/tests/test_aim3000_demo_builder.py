# -*- coding: utf-8 -*-
"""医药级 GMP-3000 白色 GMP 3D 实体双语灯检机 cMT3169X 生成器与皮肤引擎反作弊单测。"""
from __future__ import annotations

from pathlib import Path

import pytest

import numpy as np
from PIL import Image

from studio.backend.aim3000_demo_builder import DEFAULT_CMT3169X_TEMPLATE, build_aim3000_demo_project
from studio.backend.paths import resolve_superebpro_python
from studio.backend.hmi_skin_assets import generate_aim3000_assets
from studio.backend.weintek_codec.archive_reader import PART_TYPE_MAP


def test_archive_reader_numeric_input_display_mapping_fixed() -> None:
    """回归：0x1D(29)=PART_NUMERIC_INPUT('input')，0x1E(30)=PART_NUMERIC_DISPLAY('number')，杜绝只读时钟误报。"""
    assert PART_TYPE_MAP[0x1D] == "input"
    assert PART_TYPE_MAP[0x1E] == "number"


def test_hmi_skin_assets_3d_frames_and_gauge(tmp_path: Path) -> None:
    res = generate_aim3000_assets(tmp_path / "assets")
    frames = res["stage_3d_frames"]
    gauges = res["gauge_frames"]
    assert len(frames) == 16
    assert len(gauges) == 11
    assert Path(res["stage_3d_gif"]).is_file()
    assert Path(res["topbar_bg"]).is_file()

    # 校验 3D 正常运转帧与故障红瓶剔废帧真实存在像素差异且尺寸精确 880x584
    im0 = Image.open(frames[0]).convert("RGB")
    im6 = Image.open(frames[6]).convert("RGB")
    im13 = Image.open(frames[13]).convert("RGB")
    assert im0.size == (880, 584)
    assert float(np.abs(np.asarray(im0, dtype=np.float32) - np.asarray(im6, dtype=np.float32)).mean()) > 1.0
    assert float(np.abs(np.asarray(im0, dtype=np.float32) - np.asarray(im13, dtype=np.float32)).mean()) > 2.0

    # 校验 11 帧圆形速度表尺寸精确 216x174 且首尾帧指针不同
    g0 = Image.open(gauges[0]).convert("RGB")
    g10 = Image.open(gauges[10]).convert("RGB")
    assert g0.size == (216, 174)
    assert float(np.abs(np.asarray(g0, dtype=np.float32) - np.asarray(g10, dtype=np.float32)).mean()) > 1.0


@pytest.mark.skipif(
    not DEFAULT_CMT3169X_TEMPLATE.is_file() or not resolve_superebpro_python().is_file(),
    reason="Tier-3 可选扩展：需用户自备空白模板与 emtp_toolkit 运行时",
)
def test_build_aim3000_demo_project_disk_readback(tmp_path: Path) -> None:
    out_cmtp = tmp_path / "gmp3000_demo_test.cmtp"
    res = build_aim3000_demo_project(out_cmtp, asset_dir=tmp_path / "assets")
    assert res["ok"] is True
    assert out_cmtp.is_file()
    assert 4.0 <= res["file_mb"] <= 20.0

    disk = res["disk_readback"]
    assert disk["user_windows"] == [10, 11, 12, 13]
    assert disk["js_0x68_count"] == 1
    assert disk["macros_count"] == 3
    assert disk["bilingual_labels_count"] >= 50
    assert any(r["name"] == "AIM3000_Recipes" and r["rows"] == 3 for r in disk["recipes"])
    assert disk["alarms_count"] >= 6
    assert any(d["name"] == "AIM3000_Telemetry" for d in disk["datalogs"])
    assert disk["operation_log"] is not None
    assert disk["operation_log"]["enabled"] is True
    assert disk["operation_log"]["max_records"] == 500
    assert res["doctor_summary"]["hard_errors"] == 0
