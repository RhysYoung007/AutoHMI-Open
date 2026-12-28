# -*- coding: utf-8 -*-
"""V2 单测：demo_06_semi 8/8 全通 + 多状态 preview_images + 图库索引 + L1~L4/S0~S5/JS 元件契约。"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from studio.backend.weintek_codec import read_weintek_archive

ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIR = ROOT / "studio" / "frontend"
COAT = ROOT / "demo/锂电行业涂布机-UI模板/锂电行业涂布机-UI模板/锂电行业涂布机-UI模板/锂电行业涂布机.cmtp"
SEMI = ROOT / "demo/半导体行业研磨抛光机-UI模板/半导体行业研磨抛光机-UI模板/半导体行业研磨抛光机.cmtp"
HAS_AES_KEY = bool(os.environ.get("WEINVIEW_CMTP_AES_KEY"))


def test_v2_frontend_native_ux_contracts_and_zero_cdn() -> None:
    html = (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")
    css = (FRONTEND_DIR / "styles.css").read_text(encoding="utf-8")
    js = (FRONTEND_DIR / "app.js").read_text(encoding="utf-8")

    for needle in (
        'data-tab="jsobj"',
        'data-tab="pictures"',
        'id="lang-switch-bar"',
        'id="state-switch-bar"',
        'id="btn-toggle-addr-overlay"',
        'id="btn-toggle-underlay"',
        'data-lang="L1"',
        'data-lang="L4"',
        'data-state="0"',
        'data-state="5"',
    ):
        assert needle in html, f"缺少 V2 HTML 契约: {needle}"

    for js_needle in ("LANG_PREVIEW_MAP", "JS_TEMPLATES", "resolvePicKeyForState", "addr-overlay-tag"):
        assert js_needle in js, f"缺少 V2 JS 契约: {js_needle}"

    for txt, name in ((html, "index.html"), (css, "styles.css"), (js, "app.js")):
        assert "http://" not in txt and "https://" not in txt, f"{name} 不得含外链"


@pytest.mark.skipif(not (HAS_AES_KEY and SEMI.exists()), reason="缺少 AES 密钥或半导体抛光机样本")
def test_v2_demo_06_semi_full_parse_no_degrade() -> None:
    sc = read_weintek_archive(SEMI)["scene"]
    assert len(sc["windows"]) == 10
    assert len(sc["system_windows"]) == 44
    assert sc["pictures_index"]["image_count"] == 245  # V4.6 恢复 2 张内嵌安全 SVG 矢量图（原 243）
    assert sum(len(w["objects"]) for w in sc["windows"]) >= 200
    assert len(sc["pictures_index"]["items"]) == 245


@pytest.mark.skipif(not (HAS_AES_KEY and COAT.exists()), reason="缺少 AES 密钥或涂布机样本")
def test_v2_coating_multistate_and_picture_catalog() -> None:
    sc = read_weintek_archive(COAT)["scene"]
    assert len(sc["pictures_index"]["items"]) == 261
    multi_objs = [
        o for w in sc["windows"] for o in w["objects"] if isinstance(o.get("preview_images"), list) and len(o["preview_images"]) > 1
    ]
    assert len(multi_objs) > 0, "涂布机应解析出多状态 preview_images 对象"
