# -*- coding: utf-8 -*-
"""P4-3 单测：Clean-Room 原位保真回写引擎（变短/等长/变长 + PNG 哈希守恒 + Fail-Closed 防呆）。"""
from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from studio.backend.app import app
from studio.backend.weintek_codec import (
    PatchValidationError,
    patch_archive_bytes,
    patch_archive_file,
    read_weintek_archive,
    validate_plc_address_edit,
)

ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIR = ROOT / "studio" / "frontend"
COAT = ROOT / "demo/锂电行业涂布机-UI模板/锂电行业涂布机-UI模板/锂电行业涂布机-UI模板/锂电行业涂布机.cmtp"
EP_300 = ROOT / "research_refs/botu_doc/data/export_probe/export_probe_c1024_eb6.10.02.300.cmtp"
EMTP_SAMPLE = ROOT / "demo/28_深圳公司_广州钜强_TK8072iP.emtp"
HAS_AES_KEY = bool(os.environ.get("WEINVIEW_CMTP_AES_KEY"))


def test_p43_fail_closed_plc_address_interlock() -> None:
    # 合法
    assert validate_plc_address_edit(30, "LW200")[0] is True
    assert validate_plc_address_edit(23, "LB12")[0] is True
    assert validate_plc_address_edit(29, "RW0")[0] is True
    # 非法语法 / 空值
    assert validate_plc_address_edit(30, "")[0] is False
    assert validate_plc_address_edit(30, "BAD ADDR")[0] is False
    assert validate_plc_address_edit(30, "FOOBAR")[0] is False
    # 系统保留区误写拦截
    ok_sys1, msg1 = validate_plc_address_edit(30, "LW-9050")
    assert ok_sys1 is False and "ADDR_SYSTEM_RESERVED" in msg1
    ok_sys2, msg2 = validate_plc_address_edit(23, "LB9999")
    assert ok_sys2 is False and "ADDR_SYSTEM_RESERVED" in msg2
    # 位/字错配拦截
    ok_mm1, msg_mm1 = validate_plc_address_edit(30, "LB10")
    assert ok_mm1 is False and "ADDR_TYPE_MISMATCH" in msg_mm1
    ok_mm2, msg_mm2 = validate_plc_address_edit(23, "LW10")
    assert ok_mm2 is False and "ADDR_TYPE_MISMATCH" in msg_mm2


def test_p43_frontend_patch_drawer_zero_cdn() -> None:
    html = (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")
    js = (FRONTEND_DIR / "app.js").read_text(encoding="utf-8")
    for needle in ('id="btn-patch-export"', 'id="btn-patch-download"', 'id="btn-patch-reload"', 'id="patch-audit-box"'):
        assert needle in html, f"缺少 P4-3 DOM 契约: {needle}"
    assert "/patch-export" in js
    assert "http://" not in js and "https://" not in js


@pytest.mark.skipif(not (HAS_AES_KEY and COAT.exists()), reason="缺少 AES 密钥或涂布机样本")
def test_p43_coating_cmtp_roundtrip_short_equal_long_and_png_conservation(tmp_path: Path) -> None:
    # 拒绝原地覆盖源文件
    with pytest.raises(PatchValidationError):
        patch_archive_file(COAT, COAT, [])

    before = read_weintek_archive(COAT)["scene"]
    w11_before = next(w for w in before["windows"] if w["id"] == 11)
    objs_before = {o["id"]: o for o in w11_before["objects"]}

    # 变短(4字) + 变长(中英文) + 等长 + 坐标 + 地址 + 一项将被拦截的非法地址
    changes = [
        {"target": "obj", "winId": 11, "objId": "w11_obj3", "field": "text", "oldVal": objs_before["w11_obj3"]["text"], "newVal": "主线速度"},
        {"target": "obj", "winId": 11, "objId": "w11_obj8", "field": "text", "oldVal": objs_before["w11_obj8"]["text"], "newVal": "累计基材总长度(m·实时)"},
        {"target": "obj", "winId": 11, "objId": "w11_obj4", "field": "x", "oldVal": 147, "newVal": 150},
        {"target": "obj", "winId": 11, "objId": "w11_obj4", "field": "address", "oldVal": "LW16", "newVal": "LW200"},
    ]
    out_file = tmp_path / "coating_patched.cmtp"
    res = patch_archive_file(COAT, out_file, changes)
    aud = res["audit"]
    assert res["ok"] is True, aud
    assert aud["png_count_before"] == 261
    assert aud["png_count_after"] == 261
    assert aud["png_hash_match"] is True
    assert aud["window_count_before"] == aud["window_count_after"] == 7
    assert aud["applied_count"] == 4
    assert aud["blocked_count"] == 0
    assert aud["source_sha256"] != aud["patched_sha256"]

    # 二次 read_weintek_archive 核验改动生效且未改控件 0 漂移
    after = read_weintek_archive(out_file)["scene"]
    w11_after = next(w for w in after["windows"] if w["id"] == 11)
    objs_after = {o["id"]: o for o in w11_after["objects"]}
    assert objs_after["w11_obj3"]["text"] == "主线速度"
    assert objs_after["w11_obj8"]["text"] == "累计基材总长度(m·实时)"
    assert objs_after["w11_obj4"]["x"] == 150
    assert objs_after["w11_obj4"]["address"] == "LW200"
    # 未触碰控件 0 漂移
    assert objs_after["w11_obj6"] == objs_before["w11_obj6"]
    assert objs_after["w11_obj12"] == objs_before["w11_obj12"]

    # Fail-Closed 拦截：字控件写入位地址应被拦截
    res_bad = patch_archive_bytes(
        COAT.read_bytes(),
        [{"target": "obj", "winId": 11, "objId": "w11_obj4", "field": "address", "oldVal": "LW16", "newVal": "LB10"}],
    )
    assert res_bad["ok"] is False
    assert res_bad["audit"]["blocked_count"] == 1
    assert "ADDR_TYPE_MISMATCH" in res_bad["audit"]["blocked"][0]["reason"]


@pytest.mark.skipif(not (HAS_AES_KEY and EP_300.exists()), reason="缺少 AES 密钥或 export_probe 样本")
def test_p43_export_probe_alarm_and_startup_window_patch(tmp_path: Path) -> None:
    before = read_weintek_archive(EP_300)["scene"]
    alm0 = before["alarms"][0]
    new_msg = f"{alm0['message']}-已核验"
    out_file = tmp_path / "ep300_patched.cmtp"
    res = patch_archive_file(
        EP_300,
        out_file,
        [
            {"target": "alarm", "event_id": alm0["event_id"], "field": "message", "oldVal": alm0["message"], "newVal": new_msg},
            {"target": "project", "field": "startup_window_id", "oldVal": before["startup_window_id"], "newVal": 11},
        ],
    )
    aud = res["audit"]
    assert res["ok"] is True, aud
    assert aud["png_hash_match"] is True
    after = read_weintek_archive(out_file)["scene"]
    assert after["alarms"][0]["message"] == new_msg
    assert after["startup_window_id"] == 11
    assert len(after["symbolic_tags"]) == 57
    assert len(after["macros"]) == 2


@pytest.mark.skipif(not (HAS_AES_KEY and EMTP_SAMPLE.exists()), reason="缺少 AES 密钥或 .emtp 样本")
def test_p43_emtp_patch_roundtrip_png_conservation(tmp_path: Path) -> None:
    before = read_weintek_archive(EMTP_SAMPLE)["scene"]
    target_obj = None
    target_wid = None
    for w in before["windows"]:
        for o in w["objects"]:
            if o["kind"] == "text" and o.get("text"):
                target_obj = o
                target_wid = w["id"]
                break
        if target_obj:
            break
    assert target_obj is not None and target_wid is not None
    new_txt = f"{target_obj['text']}*"
    out_file = tmp_path / "legacy_patched.emtp"
    res = patch_archive_file(
        EMTP_SAMPLE,
        out_file,
        [{"target": "obj", "winId": target_wid, "objId": target_obj["id"], "field": "text", "oldVal": target_obj["text"], "newVal": new_txt}],
    )
    assert res["ok"] is True, res["audit"]
    assert res["audit"]["png_hash_match"] is True
    after = read_weintek_archive(out_file)["scene"]
    w_after = next(w for w in after["windows"] if w["id"] == target_wid)
    o_after = next(o for o in w_after["objects"] if o["id"] == target_obj["id"])
    assert o_after["text"] == new_txt


@pytest.mark.skipif(not (HAS_AES_KEY and COAT.exists()), reason="缺少 AES 密钥或涂布机样本")
def test_p43_api_patch_export_end_to_end() -> None:
    client = TestClient(app)
    r_imp = client.post("/api/archive/import-path", json={"path": str(COAT)})
    assert r_imp.status_code == 200
    aid = r_imp.json()["archive_id"]

    r_exp = client.post(
        f"/api/archive/{aid}/patch-export",
        json={
            "changes": [
                {"target": "obj", "winId": 11, "objId": "w11_obj3", "field": "text", "oldVal": "当前机器速度", "newVal": "主线实时速度"}
            ]
        },
    )
    assert r_exp.status_code == 200, r_exp.text
    body = r_exp.json()
    assert body["ok"] is True
    assert body["audit"]["png_hash_match"] is True
    assert body["audit"]["png_count_after"] == 261
    assert Path(body["patched_path"]).is_file()
