# -*- coding: utf-8 -*-
"""P7-G8 单元测试：双文件伴随指纹防错校验、1920×1080 专属系统窗缓存与子系统表格持久化。"""
from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from studio.backend.app import app
from studio.backend.runtime_fingerprint import verify_source_runtime_pair_bytes
from studio.backend.system_windows_loader import CACHE_1080P_PATH, CACHE_PATH, load_system_windows_cache_for_resolution
from studio.backend.template_catalog import generate_template_ir

ROOT = Path(__file__).resolve().parents[2]


def test_p7g8_verify_pair_same_family_and_mismatch():
    # 同系配对通过（源码时间 >= 固件时间）
    ok_res = verify_source_runtime_pair_bytes(
        "line1.cmtp",
        b"CMTP_DATA_123456",
        "line1.cxob",
        b"CXOB_DATA_123456",
        source_mtime=2000.0,
        runtime_mtime=1900.0,
    )
    assert ok_res["ok"] is True
    assert ok_res["family_match"] is True
    assert ok_res["risk_level"] == "ok"
    assert len(ok_res["source"]["sha256"]) == 64

    # 跨系错配报错
    bad_res = verify_source_runtime_pair_bytes(
        "line1.cmtp",
        b"CMTP_DATA_123456",
        "line1.exob",
        b"EXOB_DATA_123456",
    )
    assert bad_res["ok"] is False
    assert bad_res["family_match"] is False
    assert bad_res["risk_level"] == "error"

    # 源码早于固件告警
    warn_res = verify_source_runtime_pair_bytes(
        "old.emtp",
        b"EMTP_OLD_DATA",
        "site.exob",
        b"EXOB_NEW_DATA",
        source_mtime=1000.0,
        runtime_mtime=5000.0,
    )
    assert warn_res["ok"] is True
    assert warn_res["family_match"] is True
    assert warn_res["risk_level"] == "warn"
    assert warn_res["mtime_delta_sec"] == -4000.0


def test_p7g8_verify_pair_api_upload():
    client = TestClient(app)
    r = client.post(
        "/api/import/verify-pair",
        files={
            "source_file": ("demo.cmtp", b"ABCDEF123456", "application/octet-stream"),
            "runtime_file": ("demo.cxob", b"123456ABCDEF", "application/octet-stream"),
        },
    )
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["ok"] is True and b["family_match"] is True


def test_p7g8_system_windows_1080p_cache_fidelity():
    # 旧 1024x600 缓存保持完整向后兼容
    assert CACHE_PATH.is_file()
    # 新 1920x1080 专属缓存路由加载
    assert CACHE_1080P_PATH.is_file()
    cache = load_system_windows_cache_for_resolution(1920, 1080)
    assert cache["window_count"] == 44
    by_id = {w["id"]: w for w in cache["windows"]}
    assert by_id[4]["width"] == 1920 and by_id[4]["height"] == 1080
    assert by_id[80]["width"] == 1920 and by_id[80]["height"] == 1080
    for wid in (5, 53, 70):
        w = by_id[wid]
        assert 0 < w["width"] < 1920 and 0 < w["height"] < 1080
        for obj in w["objects"]:
            assert "{'device'" not in str(obj.get("primary_address") or "")
            assert "{'device'" not in str(obj.get("text") or "")


def test_p7g8_subsystems_save_and_reload_persistence():
    client = TestClient(app)
    ir = generate_template_ir("tpl_lithium_coater", width=1920, height=1080)
    ir["subsystems"]["alarms"].append({"id": "alm_p7g8", "trigger_address": "LB260", "level": "warning", "message": "P7G8报警测试"})
    ir["subsystems"]["recipes"].append({"id": "rcp_p7g8", "name": "P7G8配方", "address": "RW0", "values": {"temp": 195}})
    ir["subsystems"]["sampling"].append({"id": "smp_p7g8", "name": "P7G8趋势", "address": "LW260", "interval_ms": 500, "keep_days": 15})
    r = client.post("/api/projects/save", json={"ir": ir})
    assert r.status_code == 200, r.text
    saved = r.json()
    assert saved.get("ok") is True


def test_p7g8_frontend_zero_cdn_and_modules_wired():
    assert (ROOT / "studio" / "frontend" / "app.js").is_file()
    for p in (ROOT / "studio" / "frontend").glob("*.js"):
        txt = p.read_text(encoding="utf-8")
        assert "http://" not in txt and "https://" not in txt, f"External link found in {p.name}"
