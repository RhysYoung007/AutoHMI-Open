# -*- coding: utf-8 -*-
"""V2-Phase2.8 验收回归测试：Clean-Room 大屏与 JS 解密、demo_code FTS5 检索与优雅降级、A/B 差分与大屏体检。"""
from __future__ import annotations

import os

import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
DEMO_ROOT = Path(os.environ.get("WEINVIEW_SAMPLE_PATH", "C:/Path/To/Sample"))
JS_DEMO = DEMO_ROOT / r"HMI-Case\JS_基础示例.cmtp"
PLC16_BIG = DEMO_ROOT / r"PLC16_OP101#HMI0823.cmtp"
HMI1_BIG = DEMO_ROOT / r"HMI1.cmtp"
SEC_OLD = DEMO_ROOT / r"HMI-Case\高级安全模式\高级安全demo(1)_6.09.02.315.cmtp"
SEC_NEW = DEMO_ROOT / r"HMI-Case\高级安全模式\高级安全demo(1).cmtp"


def test_demo_code_missing_dir_graceful_skip_and_synthetic_ebm(tmp_path: Path) -> None:
    """CI/无外盘目录环境必须优雅跳过不崩溃；提供独立 .ebm 时必须自动编入 source=demo_code。"""
    from studio.backend.fae_knowledge import (
        build_knowledge_base,
        get_knowledge_doc,
        query_knowledge_base,
    )

    # 1. 不存在的 demo_dir 优雅跳过，demo_code == 0 且不影响其余语料建库
    db_missing = tmp_path / "kb_no_demo.sqlite"
    stats_missing = build_knowledge_base(
        db_missing,
        force=True,
        demo_dir=tmp_path / "nonexistent_demo_dir",
    )
    assert stats_missing["ok"] is True
    assert stats_missing["demo_code"] == 0
    assert stats_missing["total_docs"] >= 2000

    # 2. 临时构造独立 .ebm 文件验证不依赖外盘的 demo_code 索引与高亮 snippet / 全文读取
    syn_dir = tmp_path / "syn_demos"
    syn_dir.mkdir()
    ebm_file = syn_dir / "动态修改IP测试宏.ebm"
    ebm_file.write_text(
        "macro_command main()\n"
        "short ip_seg = 192\n"
        "SetData(ip_seg, \"Local HMI\", LW, 9600, 1)\n"
        "end macro_command\n",
        encoding="utf-8",
    )
    db_syn = tmp_path / "kb_syn_demo.sqlite"
    stats_syn = build_knowledge_base(db_syn, force=True, demo_dir=syn_dir)
    assert stats_syn["ok"] is True
    assert stats_syn["demo_code"] == 1

    res = query_knowledge_base("LW 9600", limit=3, source_filter="demo_code", db_path=db_syn)
    assert res["ok"] is True and res["hits"]
    hit = res["hits"][0]
    assert hit["source"] == "demo_code"
    assert "动态修改IP测试宏.ebm" in hit["title"]
    assert "【" in hit["snippet"]
    assert str(ebm_file) == hit["ref_path"]

    doc = get_knowledge_doc(hit["id"], db_path=db_syn)
    assert doc["ok"] is True
    assert "SetData(ip_seg" in doc["content"]


@pytest.mark.skipif(not DEMO_ROOT.is_dir(), reason="external C:/Path/To/Samples not mounted")
def test_demo_code_4_field_queries_api_and_cli() -> None:
    """实盘 87+6 工程 demo_code 语料：4 个现场实战查询 + FastAPI /api/kb/query + wvs_cli。"""
    from studio.backend.app import app
    from studio.backend.fae_knowledge import get_knowledge_doc, query_knowledge_base

    queries = [
        ("动态修改 PLC IP 宏", ("D39", "动态修改PLC IP", "9600", "多屏互锁")),
        ("索引寄存器 间接寻址", ("D23", "索引寄存器", "IO换页")),
        ("JS Object 读写寄存器", ("JS_基础示例", "高级安全demo", "JS#")),
        ("多屏互锁", ("多屏互锁", "互锁")),
    ]
    for q, expected_any in queries:
        res = query_knowledge_base(q, limit=3, source_filter="demo_code")
        assert res["ok"] is True, f"query failed: {q}"
        assert res["hits"], f"no demo_code hit for {q}"
        top = res["hits"][0]
        assert top["source"] == "demo_code"
        assert "【" in top["snippet"]
        assert top.get("ref_path")
        assert any(tok in top["title"] for tok in expected_any), f"unexpected top hit for {q}: {top['title']}"
        doc = get_knowledge_doc(top["id"])
        assert doc["ok"] is True and len(doc["content"]) >= 60

    # FastAPI 接口支持 source=demo_code
    client = TestClient(app)
    r_api = client.get("/api/kb/query", params={"q": "JS Object 读写寄存器", "source": "demo_code", "limit": 3})
    assert r_api.status_code == 200
    body = r_api.json()
    assert body["hits"] and body["hits"][0]["source"] == "demo_code"

    # CLI 支持 --source demo_code
    proc = subprocess.run(
        [sys.executable, "-m", "studio.wvs_cli", "kb", "query", "多屏互锁", "--source", "demo_code", "--limit", "2"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    cli_res = json.loads(proc.stdout)
    assert cli_res["hits"] and cli_res["hits"][0]["source"] == "demo_code"


@pytest.mark.skipif(not JS_DEMO.is_file(), reason="JS_基础示例.cmtp not mounted")
def test_cleanroom_js_object_v4_decrypt_and_dynamic_obj_tag() -> None:
    """回归：6.09.01 JS Object (0x68 + 04 00) 解密与动态 MFC obj_tag 控件解析。"""
    from studio.backend.weintek_codec.archive_reader import read_weintek_archive

    sc = read_weintek_archive(JS_DEMO)["scene"]
    assert sc["model_id"] == 152
    assert not any("布局解析降级" in w for w in sc.get("warnings") or [])
    total_ctrl = sum(len(w.get("objects") or []) for w in sc.get("windows") or [])
    assert total_ctrl >= 100
    js_objs = [
        o for w in sc.get("windows") or [] for o in (w.get("objects") or []) if o.get("part_type") == 104
    ]
    assert len(js_objs) >= 20
    decrypted = [o.get("js_code") for o in js_objs if o.get("js_code") and not o["js_code"].startswith("// JS Object")]
    assert len(decrypted) >= 15
    assert len(sc.get("js_scripts") or []) >= 5
    assert any("this.config" in c or "Canvas" in c or "driver" in c for c in decrypted)


@pytest.mark.skipif(
    not (PLC16_BIG.is_file() and HMI1_BIG.is_file()),
    reason="large factory .cmtp samples not mounted",
)
def test_cleanroom_large_factory_screens_and_doctor_no_crash() -> None:
    """回归：20MB–30MB 工厂大屏 Clean-Room 完整解窗解控件 + doctor_service 零崩溃体检。"""
    from studio.backend.doctor_service import run_unified_doctor
    from studio.backend.weintek_codec.archive_reader import read_weintek_archive

    for path, min_wins, min_ctrls in [(PLC16_BIG, 60, 1500), (HMI1_BIG, 400, 12000)]:
        sc = read_weintek_archive(path)["scene"]
        assert sc["model_id"] > 0
        assert not any("布局解析降级" in w for w in sc.get("warnings") or []), f"{path.name} unexpectedly layout_degraded"
        biz_wins = [w for w in sc.get("windows") or [] if int(w.get("id", 0)) >= 10]
        total_ctrl = sum(len(w.get("objects") or []) for w in sc.get("windows") or [])
        assert len(biz_wins) >= min_wins
        assert total_ctrl >= min_ctrls

        ir = {
            "project": {
                "model_id": sc.get("model_id") or 156,
                "resolution": {"width": sc.get("width") or 1024, "height": sc.get("height") or 768},
            },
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
        doc = run_unified_doctor(ir)
        assert doc["grade"] in ("A", "B", "C", "D")
        assert isinstance(doc["defects"], list)
        assert doc["scanned_widget_count"] >= min_ctrls - 1000


@pytest.mark.skipif(
    not (SEC_OLD.is_file() and SEC_NEW.is_file()),
    reason="version evolution pair not mounted",
)
def test_cross_version_archive_diff_no_crash() -> None:
    """回归：6.09.02 -> 6.10 版本演进样本 archive_diff 零崩溃并检出变更。"""
    from studio.backend.archive_diff import diff_archives
    from studio.backend.weintek_codec.archive_reader import read_weintek_archive

    base = read_weintek_archive(SEC_OLD)
    target = read_weintek_archive(SEC_NEW)
    diff = diff_archives(base, target)
    summary = diff["summary"]
    assert summary["total_changes"] >= 1
    assert summary["png_identical"] >= 100
