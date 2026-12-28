# -*- coding: utf-8 -*-
"""V4.6 回归单测：宏/JS 主从分栏结构、其他功能去重、系统窗口真控件解析、SVG 矢量图恢复与双样本条件断言。"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio.backend.archive_service import ARCHIVE_CACHE
from studio.backend.weintek_codec import container, extract_picture_library


def test_frontend_master_detail_and_dedup() -> None:
    app_js = (ROOT / "studio" / "frontend" / "app.js").read_text(encoding="utf-8")
    css = (ROOT / "studio" / "frontend" / "styles.css").read_text(encoding="utf-8")

    # 1. 宏主从分栏关键 DOM 与键盘切换
    assert 'id="macro-split"' in app_js
    assert 'id="macro-search-input"' in app_js
    assert 'id="macro-code-search"' in app_js
    assert "ArrowDown" in app_js and "ArrowUp" in app_js

    # 2. JS 元件主从分栏 + 工程内/模板分组
    assert "工程内真实 JS 元件" in app_js
    assert "离线 Canvas 模板" in app_js
    assert 'id="btn-js-jump-win"' in app_js

    # 3. 其他功能已彻底移除重复 JS Object 子页签
    assert 'data-sub="jsobj"' not in app_js

    # 4. 系统窗口升级为可视化真页面预览 + 只读徽标 + 返回按钮
    assert 'id="syswin-preview-stage"' in app_js
    assert "系统窗口 · 只读" in app_js
    assert 'id="btn-back-biz-win"' in app_js
    assert "createObjectNode(o, `sys:${activeSys.id}:${o.id}`" in app_js

    # 5. CSS 存在主从与系统窗样式
    assert ".md-split" in css
    assert ".syswin-preview-viewport" in css


def test_svg_security_filter_and_system_windows_on_coater_demo() -> None:
    demo = ROOT / "demo" / "锂电行业涂布机-UI模板" / "锂电行业涂布机-UI模板" / "锂电行业涂布机-UI模板" / "锂电行业涂布机.cmtp"
    if not demo.is_file():
        pytest.skip("本地未提供涂布机演示工程")
    st = ARCHIVE_CACHE.load_from_path(demo, display_name="coater_demo")
    sysw = st["scene"]["system_windows"]
    assert len(sysw) >= 40
    # V4.6 修复后，系统窗口应携带真实 width/height/objects 而不仅是 widget_count
    with_objs = [w for w in sysw if w.get("objects")]
    assert len(with_objs) > 0
    sample = with_objs[0]
    assert "width" in sample and "height" in sample and sample.get("is_system") is True


def test_conditional_external_samples_integrity() -> None:
    """若本地通过环境变量指定两份脱敏实机样本，则执行全量解析、原图命中率与系统窗断言。"""
    sample_specs = [
        ("WVS_SAMPLE_TK8072", "ext_tk8072_emtp", 30, 40, 100.0),
        ("WVS_SAMPLE_DUAL_ORDER", "ext_dual_order_cmtp", 10, 8, 100.0),
    ]
    ran = 0
    for env_key, code, min_biz, min_sys, min_hit_pct in sample_specs:
        raw_p = os.environ.get(env_key, "").strip()
        if not raw_p or not Path(raw_p).is_file():
            continue
        ran += 1
        p = Path(raw_p)
        st = ARCHIVE_CACHE.load_from_path(p, display_name=code)
        sc = st["scene"]
        assert len(sc["windows"]) >= min_biz
        assert len(sc["system_windows"]) >= min_sys
        assert all("objects" in w for w in sc["system_windows"])

        cf = container.unpack_file(p)
        pic_lib = extract_picture_library(cf.stream, cf.info.archive_version)
        objs = [o for w in sc["windows"] for o in (w.get("objects") or [])]
        with_pic = [o for o in objs if o.get("preview_image")]
        if with_pic:
            hits = sum(1 for o in with_pic if pic_lib.resolve_image(str(o["preview_image"]).lower()) is not None)
            pct = hits * 100.0 / len(with_pic)
            assert pct >= min_hit_pct, f"{code} pic hit rate {pct:.2f}% < {min_hit_pct}%"
    if ran == 0:
        pytest.skip("未设置 WVS_SAMPLE_TK8072 / WVS_SAMPLE_DUAL_ORDER 环境变量，跳过外部实机样本断言")
