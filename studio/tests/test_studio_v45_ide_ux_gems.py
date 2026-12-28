# -*- coding: utf-8 -*-
"""V4.5 单元与接口测试：4 颗威纶通宝石、revision 乐观锁/20版快照、拼音检索、runtime.json 与 MAX_PATH 门禁。"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.gate_check import check_max_path_length
from studio.backend.app import app
from studio.backend.v45_gems import (
    SessionRevisionStore,
    allocate_free_local_addresses,
    audit_font_substitution,
    build_four_level_preflight,
    remove_runtime_json,
    split_numeric_unit_object,
    write_runtime_json,
)


def _sample_scene() -> dict:
    return {
        "windows": [
            {
                "id": 11,
                "name": "涂布监控",
                "objects": [
                    {"id": "o1", "kind": "numericDisplay", "address": "LW1000", "font_name": "Microsoft YaHei UI"},
                    {"id": "o2", "kind": "numericDisplay", "address": "LW1001", "font_name": "FakeNonExistFontXYZ"},
                    {"id": "o3", "kind": "bitSwitch", "address": "LB1000"},
                    {"id": "o4", "kind": "bitLamp", "address": "LB1001"},
                    {"id": "o5", "kind": "numericDisplay", "address": "LW_Bit100201"},
                ],
            }
        ],
        "tags": [{"name": "t1", "address": "LW1003"}],
        "subsystems": {"alarms": [{"address": "LB1002"}]},
    }


def test_allocate_free_local_addresses_no_collision() -> None:
    scene = _sample_scene()
    res_lw = allocate_free_local_addresses(scene, bank="LW", count=3, start=1000, end=1020)
    assert res_lw["ok"] is True
    assert res_lw["disposition"] == "native"
    # LW1000, LW1001, LW1002(from LW_Bit100201), LW1003(from tags) 全部被避开
    assert res_lw["allocated"] == ["LW1004", "LW1005", "LW1006"]

    res_lw32 = allocate_free_local_addresses(scene, bank="LW", count=2, start=1000, end=1020, words_per_slot=2)
    assert res_lw32["ok"] is True
    assert res_lw32["allocated"] == ["LW1004", "LW1006"]

    res_lb = allocate_free_local_addresses(scene, bank="LB", count=2, start=1000, end=1010)
    assert res_lb["ok"] is True
    assert res_lb["allocated"] == ["LB1003", "LB1004"]

    # 范围不足返回 blocked
    res_full = allocate_free_local_addresses(scene, bank="LB", count=10, start=1000, end=1003)
    assert res_full["ok"] is False
    assert res_full["disposition"] == "blocked"


def test_split_numeric_unit_object() -> None:
    num = {"id": "n1", "kind": "numericDisplay", "x": 100, "y": 80, "w": 140, "h": 36, "font_size": 16, "unit": "m/min"}
    r = split_numeric_unit_object(num)
    assert r["ok"] is True
    assert r["split"] is True
    assert r["disposition"] == "converted"
    assert len(r["objects"]) == 2
    n_obj, u_obj = r["objects"]
    assert n_obj["w"] < 140
    assert u_obj["kind"] == "text"
    assert u_obj["text"] == "m/min"
    assert u_obj["x"] == n_obj["x"] + n_obj["w"] + 4

    # 过窄控件优雅提示 manual
    narrow = {"id": "n2", "kind": "numericDisplay", "x": 0, "y": 0, "w": 36, "h": 28, "unit": "MPa"}
    r2 = split_numeric_unit_object(narrow)
    assert r2["ok"] is False
    assert r2["disposition"] == "manual"


def test_font_substitution_detection() -> None:
    scene = _sample_scene()
    res = audit_font_substitution(scene, installed_fonts=["Microsoft YaHei UI", "Arial"])
    assert res["ok"] is True
    assert res["missing_count"] == 1
    assert res["findings"][0]["rule"] == "font_substitution_risk"
    assert res["findings"][0]["font_name"] == "FakeNonExistFontXYZ"
    assert res["findings"][0]["disposition"] == "manual"


def test_four_level_preflight_and_skip_incompatible() -> None:
    raw = [
        {"id": "SA-001", "severity": "critical", "rule": "SAFETY_UNBOUND", "winId": 11, "objId": "o9", "message": "急停未绑定"},
        {"id": "SA-002", "severity": "warning", "rule": "font_substitution_risk", "winId": 11, "objId": "o2", "message": "字体缺失"},
        {"id": "SA-003", "disposition": "converted", "rule": "UNIT_SPLIT", "winId": 11, "objId": "o1", "message": "单位已拆分"},
        {"id": "SA-004", "disposition": "native", "rule": "OK", "winId": 11, "objId": "o3", "message": "原生"},
    ]
    strict = build_four_level_preflight(raw, skip_incompatible=False)
    assert strict["export_ready"] is False
    assert strict["counts"] == {"native": 1, "converted": 1, "manual": 1, "blocked": 1}

    tolerant = build_four_level_preflight(raw, skip_incompatible=True)
    assert tolerant["export_ready"] is True
    assert tolerant["skipped_count"] == 1
    assert tolerant["skipped_items"][0]["id"] == "SA-001"


def test_session_revision_optimistic_lock_and_rollback() -> None:
    store = SessionRevisionStore(max_snapshots=20)
    assert store.get_revision("s1") == 1
    c1 = store.commit("s1", {"step": 1}, expected_revision=1, note="init")
    assert c1["revision"] == 2

    # 过期 expected_revision 抛冲突
    try:
        store.commit("s1", {"step": 999}, expected_revision=1, note="stale")
        raise AssertionError("expected RevisionConflictError")
    except Exception as exc:
        assert exc.__class__.__name__ == "RevisionConflictError"

    # 超过 20 版只保留最近 20 版
    for i in range(2, 26):
        store.commit("s1", {"step": i}, note=f"s{i}")
    snaps = store.list_snapshots("s1")
    assert len(snaps["snapshots"]) == 20

    target_rev = snaps["snapshots"][-1]["revision"]
    rb = store.rollback("s1", target_rev)
    assert rb["ok"] is True
    assert rb["rolled_back_to"] == target_rev


def test_session_http_409_and_v45_endpoints() -> None:
    client = TestClient(app)
    sid = "pytest_v45_http"
    r0 = client.get(f"/api/session/{sid}/revision")
    assert r0.status_code == 200
    rev = r0.json()["revision"]

    r1 = client.post(f"/api/session/{sid}/commit", json={"state": {"a": 1}, "expected_revision": rev, "note": "first"})
    assert r1.status_code == 200
    new_rev = r1.json()["revision"]
    assert new_rev == rev + 1

    r_conflict = client.post(f"/api/session/{sid}/commit", json={"state": {"a": 2}, "expected_revision": rev, "note": "stale"})
    assert r_conflict.status_code == 409
    assert r_conflict.json()["detail"]["code"] == "revision_conflict"

    r_unit = client.post(
        "/api/v45/split-unit",
        json={"obj": {"id": "u1", "x": 10, "y": 10, "w": 120, "h": 32, "unit": "℃"}},
    )
    assert r_unit.status_code == 200
    assert r_unit.json()["split"] is True

    r_fonts = client.get("/api/v45/fonts/check")
    assert r_fonts.status_code == 200
    assert r_fonts.json()["count"] > 0


def test_runtime_json_lifecycle(tmp_path: Path) -> None:
    old = os.environ.get("WVS_DATA_DIR")
    os.environ["WVS_DATA_DIR"] = str(tmp_path)
    try:
        p = write_runtime_json(port=18660, version="4.5.0")
        assert p.is_file()
        assert "18660" in p.read_text(encoding="utf-8")
        remove_runtime_json(p)
        assert not p.exists()
    finally:
        if old is None:
            os.environ.pop("WVS_DATA_DIR", None)
        else:
            os.environ["WVS_DATA_DIR"] = old


def test_max_path_gate_passes() -> None:
    res = check_max_path_length(120)
    assert res["ok"] is True, f"MAX_PATH violations: {res.get('violations')}"


def test_pinyin_initials_in_js() -> None:
    js = ROOT / "studio" / "frontend" / "v45_ide_ux.js"
    code = (
        "global.window = {}; global.document = { readyState: 'loading', addEventListener: () => {}, getElementById: () => null };"
        f"require({str(js)!r});"
        "const m = window.WVS_PINYIN.matches;"
        "if (!m('涂布监控', 'tb')) process.exit(2);"
        "if (!m('急停按钮', 'jt')) process.exit(3);"
        "if (!m('加热参数', 'jr')) process.exit(4);"
        "if (m('涂布监控', 'zz')) process.exit(5);"
        "console.log('PINYIN_OK');"
    )
    proc = subprocess.run(["node", "-e", code], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr or proc.stdout
    assert "PINYIN_OK" in proc.stdout
