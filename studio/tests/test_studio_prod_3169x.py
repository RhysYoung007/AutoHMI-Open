# -*- coding: utf-8 -*-
"""PROD-3169X 回归单测：cMT3169X (1920×1080) 2.5D 数字孪生 7 窗 IR、纯净 JS 元件语法与模拟宏校验。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio.backend.prod_3169x_builder import CMT_JS_25D_TWIN_CODE, SIM_MACRO_CODE, build_cmt3169x_25d_ir


def test_build_cmt3169x_25d_ir_structure() -> None:
    ir = build_cmt3169x_25d_ir()
    proj = ir["project"]
    assert proj["model"] == "cMT3169X"
    assert proj["model_id"] == 158
    assert proj["resolution"] == {"width": 1920, "height": 1080}
    assert proj["startup_window"] == 10

    biz_wins = [w for w in ir["windows"] if w.get("window_group") != "system"]
    assert [w["id"] for w in biz_wins] == [10, 11, 12, 13, 14, 15, 40]

    # W10 必须包含原生 JS 元件 (0x68) 与核心点位控件
    w10 = next(w for w in biz_wins if w["id"] == 10)
    js_objs = [wg for wg in w10["widgets"] if wg["kind"] == "js_object"]
    assert len(js_objs) == 1
    addrs = {wg.get("address") for wg in w10["widgets"] if wg.get("address")}
    for expected in ("LW100", "LW120", "LW122", "LW124", "LB100", "LB101", "LB102", "LB103", "LB10"):
        assert expected in addrs

    # 1 条内置周期模拟宏
    macros = ir["subsystems"]["macros"]
    assert len(macros) == 1
    assert macros[0]["periodic_ms"] == 500


def test_cmt_js_25d_code_is_pure_cmt_sdk() -> None:
    # 威纶通 cMT X 原生 JS Object (0x68) 禁止依赖浏览器 DOM / window / requestAnimationFrame
    for forbidden in ("document.", "window.", "requestAnimationFrame"):
        assert forbidden not in CMT_JS_25D_TWIN_CODE
    assert "new Canvas()" in CMT_JS_25D_TWIN_CODE
    assert "this.widget.add(canvas)" in CMT_JS_25D_TWIN_CODE
    assert "setInterval" in CMT_JS_25D_TWIN_CODE

    # 模拟宏必须遵循 EBPro 宏语法骨架
    assert "macro_command main()" in SIM_MACRO_CODE
    assert "end macro_command" in SIM_MACRO_CODE
    assert 'GetData(run_flag, "Local HMI", LB, 10, 1)' in SIM_MACRO_CODE
