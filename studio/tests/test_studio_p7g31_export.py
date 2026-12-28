# -*- coding: utf-8 -*-
"""P7-G3.1 单元测试：工作台「编译 / 导出」全链路真导出、下载、路径穿越防护与子系统/HTML 导出。"""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from studio.backend.app import app
from studio.backend.template_catalog import generate_template_ir


def test_p7g31_export_editable_default_and_healed_plus_download(tmp_path: Path):
    client = TestClient(app)
    base_ir = generate_template_ir("lithium_coater", width=1024, height=600)
    created: list[Path] = []
    try:
        # 1) 默认初始 IR 导出 .cmtp（走默认受信任导出目录以便验证浏览器下载接口）
        r1 = client.post("/api/export/editable", json={"ir": base_ir})
        assert r1.status_code == 200, r1.text
        b1 = r1.json()
        assert b1.get("ok") is True
        p1 = Path(b1["output_path"])
        created.append(p1)
        assert p1.is_file() and p1.stat().st_size > 100_000

        # 2) 自愈后 IR 导出 .cmtp
        rh = client.post("/api/project/auto-heal", json={"ir": base_ir})
        assert rh.status_code == 200, rh.text
        healed_ir = rh.json()["ir"]
        out_cmtp_2 = tmp_path / "healed_export.cmtp"
        r2 = client.post("/api/export/editable", json={"ir": healed_ir, "out_path": str(out_cmtp_2)})
        assert r2.status_code == 200, r2.text
        b2 = r2.json()
        assert b2.get("ok") is True
        p2 = Path(b2["output_path"])
        assert p2.is_file() and p2.stat().st_size > 100_000

        # 3) 用返回的 output_path 调用下载接口
        rdl = client.get("/api/export/download", params={"path": str(p1)})
        assert rdl.status_code == 200, rdl.text
        assert len(rdl.content) == p1.stat().st_size
    finally:
        for p in created:
            if p.exists():
                p.unlink(missing_ok=True)


def test_p7g31_export_download_blocks_traversal():
    client = TestClient(app)
    for bad in (r"C:\Windows\win.ini", r"..\..\README.md"):
        r = client.get("/api/export/download", params={"path": bad})
        assert r.status_code == 403, f"Expected 403 for {bad}, got {r.status_code}: {r.text}"


def test_p7g31_export_html_demo_and_subsystems(tmp_path: Path):
    client = TestClient(app)
    ir = generate_template_ir("lithium_coater", width=1024, height=600)

    r_html = client.post("/api/export/html-demo", json={"ir": ir, "out_path": str(tmp_path / "demo.html")})
    assert r_html.status_code == 200, r_html.text
    hb = r_html.json()
    assert hb.get("ok") is True
    html_path = Path(hb.get("output_path") or hb.get("path") or "")
    assert html_path.is_file() and html_path.stat().st_size > 0

    sub_dir = tmp_path / "subs"
    r_sub = client.post("/api/export/subsystems", json={"ir": ir, "out_dir": str(sub_dir)})
    assert r_sub.status_code == 200, r_sub.text
    sb = r_sub.json()
    assert sb.get("ok") is True
    assert sub_dir.is_dir() and any(sub_dir.iterdir())
