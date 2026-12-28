# -*- coding: utf-8 -*-
"""V2-Phase2.5 端到端闭环验收测试：doctor_service 归一/真实错误码/评分门禁、5 驱动正向符号与死标签负例、FTS5 snippet/doc/系统寄存器/踩坑文档。"""
from __future__ import annotations

import os

import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
COATER = next((ROOT / "demo").rglob("*涂布机*.cmtp"), None)
INOV_CMTP = Path(os.environ.get("WEINVIEW_SAMPLE_PATH", "C:/Path/To/Sample"))
INOV_CSV = Path(os.environ.get("WEINVIEW_SAMPLE_PATH", "C:/Path/To/Sample"))
S7_SORT_CMTP = ROOT / "experiments/samples_public_plc/siemens_tia/sorting_ap21/EBProject1.cmtp"
S7_SORT_AP21 = ROOT / "experiments/samples_public_plc/siemens_tia/sorting_ap21/基于西门子 S7-1500 的大小包光电分拣虚拟仿真系统.ap21"
S7_PLC10_CMTP = ROOT / "experiments/samples_public_plc/siemens_tia/PLC_10/EBProject1.cmtp"
S7_PLC10_AP18 = ROOT / "experiments/samples_public_plc/siemens_tia/PLC_10/SJ-3溶剂阳极PLC_2025.12.18.ap18"
OMRON_CMTP = ROOT / "experiments/samples_public_plc/omron_smc2/EBProject1.cmtp"
ROCKWELL_CMTP = ROOT / "experiments/samples_public_plc/rockwell_l5x/EBProject1.cmtp"
CODESYS_CMTP = ROOT / "experiments/out/prod_3169x/cmt3169x_25d_twin.cmtp"


def test_doctor_service_real_coater_normalization_codes_and_grade_cap() -> None:
    from studio.backend.app import app
    from studio.backend.weintek_codec.archive_reader import read_weintek_archive

    assert COATER is not None and COATER.is_file(), "涂布机示例工程缺失"
    sc = read_weintek_archive(COATER)["scene"]
    client = TestClient(app)
    resp = client.post(
        "/api/project/doctor",
        json={
            "ir": {
                "project": {"model_id": sc.get("model_id") or 158, "resolution": {"width": sc.get("width") or 1024, "height": sc.get("height") or 600}},
                "windows": sc.get("windows") or [],
                "operation_log_enabled": bool(sc.get("operation_log_enabled", False)),
                "subsystems": {
                    "devices": sc.get("devices") or [],
                    "macros": sc.get("macros") or [],
                    "alarms": sc.get("alarms") or [],
                    "datalogs": sc.get("datalogs") or [],
                    "recipes": sc.get("recipes") or [],
                    "operation_log": {"enabled": bool(sc.get("operation_log_enabled", False))},
                },
            }
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    # 1. 双向归一化生效：涂布机全部非隐藏业务控件被扫描，不再漏扫为 0
    assert data["scanned_widget_count"] >= 300
    # 2. 存在 critical/error 硬缺陷时严禁评 A 级
    assert data["defect_count"] >= 3
    assert data["grade"] != "A"
    assert data["score"] <= 79
    # 3. 保留各子引擎真实错误码，严禁抹成 DOC_ISSUE / SAFETY
    all_codes = {x["code"] for x in data["defects"] + data["advisories"]}
    assert "DOC_ISSUE" not in all_codes
    assert "SAFETY" not in all_codes
    assert "SAFETY_UNBOUND" in {x["code"] for x in data["defects"]}
    assert "FAQ-MACRO-001" in {x["code"] for x in data["defects"]}
    assert "ADDR_WIDTH_OR_ZERO_TRAP" in all_codes
    assert data["race_issue_count"] >= 1


def test_doctor_service_whmi3_widgets_to_safety_audit_and_grade_cap() -> None:
    from studio.backend.doctor_service import run_unified_doctor

    ir = {
        "project": {"model": "cMT3169X", "model_id": 158, "resolution": {"width": 1920, "height": 1080}},
        "windows": [
            {
                "id": 10,
                "widgets": [
                    {"id": "estop_1", "kind": "bit_switch", "rect": [40, 40, 180, 90], "binding": {"address": ""}, "props": {"label": "急停按钮"}},
                ],
            }
        ],
        "subsystems": {"operation_log": {"enabled": True}},
    }
    res = run_unified_doctor(ir)
    assert res["scanned_widget_count"] == 1
    assert any(d["code"] == "SAFETY_UNBOUND" for d in res["defects"])
    assert res["grade"] != "A"
    assert res["score"] <= 79


def test_forward_symbol_extraction_all_5_drivers() -> None:
    from studio.backend.weintek_codec.archive_reader import read_weintek_archive

    cases = [
        (277, CODESYS_CMTP, 19),
        (535, S7_SORT_CMTP, 13),
        (535, S7_PLC10_CMTP, 1000),
        (445, OMRON_CMTP, 8),
        (121, ROCKWELL_CMTP, 15),
        (627, INOV_CMTP, 6),
    ]
    checked = 0
    for did, path, min_cnt in cases:
        if not path.is_file():
            continue
        checked += 1
        sc = read_weintek_archive(path)["scene"]
        dids = {d.get("driver_id") for d in sc.get("devices") or []}
        assert did in dids, f"driver {did} missing in {path.name}: {dids}"
        syms = sc.get("symbolic_tags") or []
        assert len(syms) >= min_cnt, f"driver {did} {path.name}: got {len(syms)} < {min_cnt}"
    assert checked >= 1


def test_cross_check_negative_dead_tag_detection(tmp_path: Path) -> None:
    """强制负例验收：人为改名 PLC 样本中的 1 个标签，必须精准检出 dead_in_hmi >= 1 并报出死标签名。"""
    from studio.backend.app import app
    from studio.backend.fae_knowledge import cross_check_hmi_and_plc

    ran_any = False

    # 1. 汇川 627 真实配对样本 + 临时改名 bStart2 -> bStart2_RENAMED 负例
    if INOV_CMTP.is_file() and INOV_CSV.is_file():
        ran_any = True
        pos = cross_check_hmi_and_plc(INOV_CMTP, INOV_CSV)
        assert pos["matched_count"] == 5
        assert "bStart2" in pos["matched_sample"]

        mut_csv = tmp_path / "变量表_renamed.csv"
        raw_text = INOV_CSV.read_bytes().decode("gb18030", errors="replace")
        assert "bStart2" in raw_text
        mut_csv.write_text(raw_text.replace("bStart2", "bStart2_RENAMED"), encoding="utf-8-sig")

        neg = cross_check_hmi_and_plc(INOV_CMTP, mut_csv)
        assert neg["matched_count"] == 4
        assert neg["dead_in_hmi_count"] >= 1
        assert "bStart2" in neg["dead_in_hmi_sample"]
        assert "bStart2_RENAMED" in neg["unbound_in_plc_sample"]

        # 同时验证 FastAPI 通过 archive_id 执行交叉核验（真实前端抽屉调用路径）
        client = TestClient(app)
        imp = client.post("/api/archive/import-path", json={"path": str(INOV_CMTP)})
        assert imp.status_code == 200
        aid = imp.json()["archive_id"]
        cc_api = client.post("/api/project/cross-check", json={"archive_id": aid, "plc_path": str(mut_csv)})
        assert cc_api.status_code == 200
        cc_body = cc_api.json()
        assert cc_body["dead_in_hmi_count"] >= 1
        assert "bStart2" in cc_body["dead_in_hmi_sample"]

    # 2. 西门子 535 sorting_ap21 & PLC_10 真实正向提取 + 死标签检出
    if S7_SORT_CMTP.is_file() and S7_SORT_AP21.is_file():
        ran_any = True
        cc_s7 = cross_check_hmi_and_plc(S7_SORT_CMTP, S7_SORT_AP21)
        # 13 条端口符号表 + 2 条真实控件全限定绑定（PLC.Tags.Table.启动灯 / 急停旋钮）
        assert cc_s7["hmi_symbol_count"] == 15
        assert cc_s7["matched_count"] == 12
        assert cc_s7["dead_in_hmi_count"] == 1
        assert "沿3" in cc_s7["dead_in_hmi_sample"]

    if S7_PLC10_CMTP.is_file() and S7_PLC10_AP18.is_file():
        ran_any = True
        cc_p10 = cross_check_hmi_and_plc(S7_PLC10_CMTP, S7_PLC10_AP18)
        assert cc_p10["hmi_symbol_count"] >= 1000
        assert cc_p10["matched_count"] >= 100
        assert cc_p10["dead_in_hmi_count"] >= 1

    if not ran_any:
        pytest.skip("no external paired PLC+HMI samples mounted")


def test_kb_fts5_snippet_doc_systag_deliverables_and_cli(tmp_path: Path) -> None:
    from studio.backend.app import app
    from studio.backend.fae_knowledge import (
        build_knowledge_base,
        get_knowledge_doc,
        query_knowledge_base,
    )

    db = tmp_path / "kb_v25.sqlite"
    stats = build_knowledge_base(db, force=True)
    assert stats["ok"] is True
    assert stats["systag_classes"] == 42
    assert stats["systag_tags"] == 1558
    assert stats["deliverables"] >= 4

    # 1. 系统寄存器检索（1,558 条 LB/LW-9xxx）
    r_sys = query_knowledge_base("LW9010", limit=3, source_filter="systag", db_path=db)
    assert r_sys["hits"] and "01. HMI 时间" in r_sys["hits"][0]["title"]
    assert "【" in r_sys["hits"][0]["snippet"]
    doc_sys = get_knowledge_doc(r_sys["hits"][0]["id"], db_path=db)
    assert doc_sys["ok"] is True and "LW9010" in doc_sys["content"]

    # 2. deliverables 实战踩坑文档检索
    r_del = query_knowledge_base("CODESYS 0xC1", limit=3, source_filter="deliverable", db_path=db)
    assert r_del["hits"] and "CODESYS" in r_del["hits"][0]["title"]
    assert "【" in r_del["hits"][0]["snippet"]

    # 3. FastAPI /api/kb/query + /api/kb/doc + /api/kb/recall
    client = TestClient(app)
    rq = client.get("/api/kb/query", params={"q": "cMT3169X", "limit": 3})
    assert rq.status_code == 200
    hits = rq.json()["hits"]
    assert hits and hits[0]["id"] >= 1 and "snippet" in hits[0]

    rd = client.get("/api/kb/doc", params={"id": hits[0]["id"]})
    assert rd.status_code == 200 and rd.json()["ok"] is True and len(rd.json()["content"]) > 40

    rr = client.get("/api/kb/recall", params={"model_id": 158, "driver_ids": "535,277", "limit": 2})
    assert rr.status_code == 200 and rr.json()["ok"] is True and len(rr.json()["topics"]) == 2

    # 4. wvs_cli kb doc <id>
    proc = subprocess.run(
        [sys.executable, "-m", "studio.wvs_cli", "kb", "doc", str(hits[0]["id"])],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    cli_doc = json.loads(proc.stdout)
    assert cli_doc["ok"] is True and cli_doc["id"] == hits[0]["id"] and len(cli_doc["content"]) > 40
