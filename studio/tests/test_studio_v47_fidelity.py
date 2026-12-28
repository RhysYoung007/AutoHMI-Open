# -*- coding: utf-8 -*-
"""V4.7 二进制精准校准与视觉高保真回归单测（隐私脱敏：通过环境变量注入外部样本路径）。"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio.backend.weintek_codec import read_weintek_archive
from studio.backend.weintek_codec.archive_reader import PART_TYPE_MAP


def test_part_type_0x40_mapped() -> None:
    assert PART_TYPE_MAP.get(0x40) == "optionList"


def test_coater_demo_zero_regression_and_visual_attrs() -> None:
    demo = ROOT / "demo" / "锂电行业涂布机-UI模板" / "锂电行业涂布机-UI模板" / "锂电行业涂布机-UI模板" / "锂电行业涂布机.cmtp"
    if not demo.is_file():
        pytest.skip("本地未提供涂布机演示工程")
    sc = read_weintek_archive(demo)["scene"]
    w11 = next((w for w in sc["windows"] if w["id"] == 11), None)
    assert w11 is not None
    assert len(w11["objects"]) >= 100
    assert all("z_index" in o for o in w11["objects"])
    assert any(o.get("font_name") for o in w11["objects"])
    assert w11.get("bg_color", "").startswith("#")


def test_v47_external_samples_fidelity() -> None:
    """条件校验两份外部实机样本：0 驱动名误显、0 错位坐标、0 未映射 0x40、真实视觉属性提取。"""
    tk_path = os.environ.get("WVS_SAMPLE_TK8072", "").strip()
    du_path = os.environ.get("WVS_SAMPLE_DUAL_ORDER", "").strip()
    ran = 0

    if tk_path and Path(tk_path).is_file():
        ran += 1
        sc = read_weintek_archive(Path(tk_path))["scene"]
        # 1. 全工程 0 个控件误显 PLC 驱动名
        driver_hits = [
            (w["id"], o["id"], o.get("text"))
            for w in sc["windows"]
            for o in w["objects"]
            if "OMRON" in str(o.get("text") or "").upper()
        ]
        assert driver_hits == [], f"发现驱动名误显控件: {driver_hits[:5]}"

        # 2. W19 错位矩形清零且 part_type=0x40 映射为 optionList
        w19 = next(w for w in sc["windows"] if w["id"] == 19)
        for o in w19["objects"]:
            assert 0 <= int(o["x"]) <= w19["width"]
            assert 0 <= int(o["y"]) <= w19["height"]
        assert any(o["kind"] == "optionList" for o in w19["objects"])
        assert not any("未映射 part_type=0x40" in warn for warn in sc["warnings"])

        # 3. W32 真实可见文字与视觉属性
        w32 = next(w for w in sc["windows"] if w["id"] == 32)
        assert all("OMRON" not in str(o.get("text") or "").upper() for o in w32["objects"])
        assert any(o.get("text") == "料量" for o in w32["objects"])
        assert any(o.get("font_name") for o in w32["objects"])
        assert any(o.get("fill_color", "").startswith("#") for o in w32["objects"])
        assert all("z_index" in o for o in w32["objects"])

    if du_path and Path(du_path).is_file():
        ran += 1
        sc = read_weintek_archive(Path(du_path))["scene"]
        assert any(w.get("bg_color", "").startswith("#") for w in sc["windows"])
        assert any(o.get("font_name") for w in sc["windows"] for o in w["objects"])
        assert any(o.get("fill_color", "").startswith("#") for w in sc["windows"] for o in w["objects"])
        assert all("z_index" in o for w in sc["windows"] for o in w["objects"])

    if ran == 0:
        pytest.skip("未设置 WVS_SAMPLE_TK8072 / WVS_SAMPLE_DUAL_ORDER 环境变量")
