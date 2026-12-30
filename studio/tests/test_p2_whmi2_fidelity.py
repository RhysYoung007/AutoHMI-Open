# -*- coding: utf-8 -*-
"""P2 回归单测：whmi/2 保真导入、gzip 快照、ops[] 白名单、Fail-Closed diff_bindings 与原位回写。"""
from __future__ import annotations

import sys
import pytest
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio.backend.app import app
from studio.backend.whmi_fidelity import (
    WHMI_MODE_FIDELITY,
    create_fidelity_session_from_file,
    diff_bindings,
    export_fidelity_session,
    validate_fidelity_ops,
)

COATER = next((ROOT / "demo").rglob("*.cmtp"), None) if (ROOT / "demo").is_dir() else None
FRONTEND = ROOT / "studio" / "frontend"


def test_p2_diff_bindings_fail_closed() -> None:
    before = {"w10:obj1": "4x-100", "w10:obj2": "DB1.DBW2", "w10:obj3": "LW10"}
    # 未授权将外部 PLC 地址偷换为 LW 假地址 -> 必须拦截
    after_bad = {"w10:obj1": "LW100", "w10:obj2": "DB1.DBW2", "w10:obj3": "LW10"}
    r_bad = diff_bindings(before, after_bad)
    assert r_bad["ok"] is False
    assert len(r_bad["illegal_downgrades"]) == 1
    assert r_bad["illegal_downgrades"][0]["old"] == "4x-100"
    assert r_bad["illegal_downgrades"][0]["new"] == "LW100"

    # 外部 PLC 地址被悄悄丢弃 -> 必须拦截
    after_drop = {"w10:obj2": "DB1.DBW2", "w10:obj3": "LW10"}
    r_drop = diff_bindings(before, after_drop)
    assert r_drop["ok"] is False
    assert len(r_drop["missing_external"]) == 1

    # 显式授权修改 -> 允许通过
    r_ok = diff_bindings(before, {"w10:obj1": "4x-102", "w10:obj2": "DB1.DBW2", "w10:obj3": "LW10"}, authorized_keys={"w10:obj1"})
    assert r_ok["ok"] is True


def test_p2_validate_fidelity_ops_whitelist_and_driver_guard() -> None:
    ops = [
        {"winId": 11, "objId": "w11_obj1", "field": "text", "value": "温度"},
        {"winId": 11, "objId": "w11_obj2", "field": "x", "value": 100},
        {"winId": 11, "objId": "w11_obj3", "field": "address", "driver": "mitsubishi_fx5u_eth", "value": "X7"},
        {"winId": 11, "objId": "w11_obj4", "field": "address", "driver": "mitsubishi_fx5u_eth", "value": "X8"},  # 非法八进制
        {"winId": 11, "objId": "w11_obj5", "field": "raw_shell", "value": "nope"},  # 非白名单
    ]
    valid, rejected = validate_fidelity_ops(ops)
    assert len(valid) == 3
    assert len(rejected) == 2
    reasons = " ".join(r["reason"] for r in rejected)
    assert "OCTAL_INVALID" in reasons
    assert "FIELD_NOT_WHITELISTED" in reasons


@pytest.mark.skipif(COATER is None or not COATER.is_file(), reason="requires user-supplied local .cmtp sample")
def test_p2_whmi2_session_api_and_in_place_export(tmp_path: Path) -> None:
    sess = create_fidelity_session_from_file(COATER)
    assert sess.mode == WHMI_MODE_FIDELITY
    assert sess.source_bytes_len == COATER.stat().st_size
    assert sess.gzip_snapshot and len(sess.gzip_snapshot) < sess.source_bytes_len
    assert sess.scene_summary["business_window_count"] == 7
    assert sess.scene_summary["underlay_map"]["11"] == [10]

    # 空 ops 导出验证 PNG 与绑定完全守恒
    out_cmtp = tmp_path / "coater_p2_noop.cmtp"
    exp = export_fidelity_session(sess, out_cmtp, ops=[])
    assert exp["ok"] is True
    assert exp["audit"]["png_hash_match"] is True
    assert exp["diff_bindings"]["ok"] is True
    assert out_cmtp.is_file()

    # FastAPI 路由检查
    client = TestClient(app)
    r_imp = client.post("/api/whmi/import", json={"path": str(COATER)})
    assert r_imp.status_code == 200
    body = r_imp.json()
    assert body["mode"] == "whmi/2"
    sid = body["session_id"]

    r_get = client.get(f"/api/whmi/sessions/{sid}")
    assert r_get.status_code == 200
    assert r_get.json()["source_sha256"] == sess.source_sha256

    r_diff = client.post("/api/whmi/diff-bindings", json={"before": {"a": "4x-1"}, "after": {"a": "LW1"}})
    assert r_diff.status_code == 200
    assert r_diff.json()["ok"] is False


def test_p2_frontend_mode_badge_and_export_button() -> None:
    html = (FRONTEND / "index.html").read_text(encoding="utf-8")
    assert 'id="mode-badge"' in html
    assert 'id="btn-export-whmi2"' in html
    assert "whmi/2" in html
    assert "http://" not in html and "https://" not in html
