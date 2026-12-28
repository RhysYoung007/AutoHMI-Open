# -*- coding: utf-8 -*-
"""P4-1 单测：满屏原图纯净工作台 + /api/archive/* LRU 原图服务与防穿越拦截。"""
from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from studio.backend.app import app

ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIR = ROOT / "studio" / "frontend"
COAT = ROOT / "demo/锂电行业涂布机-UI模板/锂电行业涂布机-UI模板/锂电行业涂布机-UI模板/锂电行业涂布机.cmtp"
HAS_AES_KEY = bool(os.environ.get("WEINVIEW_CMTP_AES_KEY"))


def test_p41_frontend_minimal_zero_cdn_contract() -> None:
    html = (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")
    css = (FRONTEND_DIR / "styles.css").read_text(encoding="utf-8")
    js = (FRONTEND_DIR / "app.js").read_text(encoding="utf-8")

    # 8 域 Tab + 修改清单 + 极简顶栏 + 0秒试跑
    for needle in (
        'id="btn-topbar-import"',
        'id="btn-tryrun-toggle"',
        'data-tab="controls"',
        'data-tab="project"',
        'data-tab="devices"',
        'data-tab="tags"',
        'data-tab="alarms"',
        'data-tab="macros"',
        'data-tab="others"',
        'data-tab="notes"',
        'id="btn-open-changes"',
        'id="layer-underlay"',
        'id="layer-objects"',
    ):
        assert needle in html, f"缺少 P4-1 DOM 契约: {needle}"

    for txt, name in ((html, "index.html"), (css, "styles.css"), (js, "app.js")):
        assert "http://" not in txt and "https://" not in txt, f"{name} 不得含外链"


def test_p41_archive_routes_registered() -> None:
    paths = {getattr(r, "path", "") for r in app.routes}
    assert "/api/archive/import-upload" in paths
    assert "/api/archive/import-path" in paths
    assert "/api/archive/{archive_id}/state" in paths
    assert "/api/archive/{archive_id}/picture/{key:path}" in paths


def test_p41_archive_picture_traversal_guard() -> None:
    client = TestClient(app)
    for bad_key in ("../secret", "abc%2fdef", "not-a-guid", "0" * 31):
        r = client.get(f"/api/archive/arc_1234567890ab/picture/{bad_key}")
        assert r.status_code in (400, 404), f"应拦截非法图片键 {bad_key}: {r.status_code}"


@pytest.mark.skipif(not (HAS_AES_KEY and COAT.exists()), reason="缺少 AES 密钥或涂布机样本")
def test_p41_archive_import_path_upload_state_and_real_png() -> None:
    client = TestClient(app)

    # 1. import-path 只读导入
    r = client.post("/api/archive/import-path", json={"path": str(COAT)})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] is True
    assert body["format"] == "whmi/2"
    aid = body["archive_id"]
    assert body["picture_count"] > 100

    # 2. state 接口一致性
    rs = client.get(f"/api/archive/{aid}/state")
    assert rs.status_code == 200
    sc = rs.json()["scene"]
    w11 = next(w for w in sc["windows"] if w["id"] == 11)
    assert w11["underlay_slots"] == [10]
    pic_obj = next(o for o in w11["objects"] if o.get("preview_image"))
    pic_key = pic_obj["preview_image"]

    # 3. 真实 PNG 字节返回
    rp = client.get(f"/api/archive/{aid}/picture/{pic_key}")
    assert rp.status_code == 200
    assert rp.headers["content-type"].startswith("image/png")
    assert rp.content.startswith(b"\x89PNG\r\n\x1a\n")

    # 4. 真实防穿越（已存在 archive_id 下依然拦截）
    r_bad = client.get(f"/api/archive/{aid}/picture/../../etc/passwd")
    assert r_bad.status_code in (400, 404)

    # 5. import-upload
    with COAT.open("rb") as fh:
        ru = client.post(
            "/api/archive/import-upload",
            files={"file": (COAT.name, fh, "application/octet-stream")},
        )
    assert ru.status_code == 200
    assert ru.json()["archive_id"] == aid
