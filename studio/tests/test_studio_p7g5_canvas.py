# -*- coding: utf-8 -*-
"""P7-G5 单元测试：离线视觉回归引擎 + 三张黄金画布基线校验 + 五层量化报告断言。"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image

from studio.tests.visual_diff import BASELINE_DIR, DEFAULT_DIFF_OUT_DIR, compare_with_baseline

ROOT = Path(__file__).resolve().parents[2]
REPORT_PATH = ROOT / "experiments" / "out" / "p7g5_canvas_test" / "report.json"
GOLDEN_NAMES = (
    "canvas_design_1080p.png",
    "canvas_xray_1080p.png",
    "canvas_twin_1080p.png",
)


def test_p7g5_visual_diff_sha256_and_red_highlight(tmp_path: Path):
    base_dir = tmp_path / "base"
    diff_dir = tmp_path / "diff"
    img_a = tmp_path / "sample.png"

    arr = np.full((64, 64, 3), 240, dtype=np.uint8)
    arr[16:48, 16:48] = [0, 91, 172]
    Image.fromarray(arr, mode="RGB").save(img_a)

    # 1) 无基线自动建基线
    r1 = compare_with_baseline(img_a, "sample.png", baseline_dir=base_dir, diff_out_dir=diff_dir)
    assert r1["baseline_created"] is True
    assert r1["match"] is True and r1["diff_ratio"] == 0.0 and r1["ssim"] == 1.0

    # 2) 二次比对走 SHA256 秒过
    r2 = compare_with_baseline(img_a, "sample.png", baseline_dir=base_dir, diff_out_dir=diff_dir)
    assert r2["baseline_created"] is False
    assert r2["sha256_fast_path"] is True
    assert r2["match"] is True and r2["diff_ratio"] == 0.0 and r2["ssim"] == 1.0

    # 3) 注入大块显著改动后应触发 fail + 生成红色高亮差异图
    arr_bad = arr.copy()
    arr_bad[0:32, 0:32] = [255, 165, 0]
    img_bad = tmp_path / "sample_bad.png"
    Image.fromarray(arr_bad, mode="RGB").save(img_bad)

    r3 = compare_with_baseline(img_bad, "sample.png", baseline_dir=base_dir, diff_out_dir=diff_dir)
    assert r3["sha256_fast_path"] is False
    assert r3["match"] is False
    assert r3["diff_ratio"] > 0.015
    assert r3["diff_image_path"] is not None and Path(r3["diff_image_path"]).is_file()


def test_p7g5_golden_canvas_baselines_exist_and_match():
    for name in GOLDEN_NAMES:
        bpath = BASELINE_DIR / name
        assert bpath.is_file(), f"Missing committed baseline: {bpath}"
        with Image.open(bpath) as im:
            assert im.size == (1920, 1080), f"Unexpected baseline size for {name}: {im.size}"
        res = compare_with_baseline(
            bpath,
            name,
            baseline_dir=BASELINE_DIR,
            diff_out_dir=DEFAULT_DIFF_OUT_DIR,
            create_if_missing=False,
        )
        assert res["match"] is True and res["diff_ratio"] <= 0.015 and res["ssim"] >= 0.985


def test_p7g5_five_layer_report_invariants():
    assert REPORT_PATH.is_file(), f"Missing P7-G5 CDP report: {REPORT_PATH}"
    rep = json.loads(REPORT_PATH.read_text(encoding="utf-8"))

    assert rep["layer1"]["mode_switch"]["pass"] is True
    for z in ("0.60", "0.80", "1.20"):
        assert rep["layer1"]["zoom_hit_testing"][z]["hit"] is True
    assert rep["layer1"]["drag"]["pass"] is True
    assert rep["layer1"]["resize"]["pass"] is True
    assert rep["layer1"]["multi_align"]["pass"] is True

    assert rep["layer2"]["pass"] is True
    assert len(rep["layer2"]["userWindowOracle"]["violations"]) == 0
    assert rep["layer2"]["systemCentering"]["win_5"]["centerErrX"] <= 2
    assert rep["layer2"]["systemCentering"]["win_5"]["centerErrY"] <= 2
    assert rep["layer2"]["systemCentering"]["win_53"]["centerErrX"] <= 2
    assert rep["layer2"]["systemCentering"]["win_53"]["centerErrY"] <= 2

    assert rep["layer3"]["undoMatch"] is True and rep["layer3"]["redoMatch"] is True
    assert rep["layer4"]["stress_120"]["renderMs"] < 1000
    assert rep["layer4"]["stress_120"]["dragMs"] < 1000
    assert rep["consoleErrors"] == [] and rep["pageErrors"] == []
