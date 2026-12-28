# -*- coding: utf-8 -*-
"""EXP-25D 单元测试：2.5D 等轴测数字孪生演示页零外链与第 5 套 JS 元件模板可用性。"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio.backend.app import app

_CDN_RE = re.compile(r"""(?:src|href)\s*=\s*["']https?://""", re.IGNORECASE)


def test_demo_25d_factory_route_and_zero_cdn() -> None:
    client = TestClient(app)
    r = client.get("/demo/25d-factory")
    assert r.status_code == 200
    assert "text/html" in r.headers.get("content-type", "")
    html = r.text
    assert not _CDN_RE.search(html), "2.5D 演示页包含外部 CDN 引用！"
    assert "ctx.transform" in html
    assert "twin-canvas" in html
    assert "LW100" in html


def test_fifth_js_template_registered() -> None:
    app_js = (ROOT / "studio" / "frontend" / "app.js").read_text(encoding="utf-8")
    assert "js_iso_25d_factory" in app_js
    assert "2.5D 等轴测数字孪生产线" in app_js
