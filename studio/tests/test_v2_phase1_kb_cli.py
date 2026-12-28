# -*- coding: utf-8 -*-
"""V2-Phase1 单测：wvs-knowledge (SQLite FTS5) + wvs_cli.py + 真实配对 PLC↔HMI 交叉核验。"""
from __future__ import annotations

import os

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def test_fae_knowledge_build_and_or_fallback(tmp_path: Path) -> None:
    from studio.backend.fae_knowledge import (
        build_knowledge_base,
        query_knowledge_base,
        recall_for_project,
    )

    db = tmp_path / "test_kb.sqlite"
    stats = build_knowledge_base(db, force=True)
    assert stats["ok"] is True and stats["rebuilt"] is True
    assert stats["total_docs"] >= 2000

    # 第二次应走增量命中不重建
    stats2 = build_knowledge_base(db)
    assert stats2["rebuilt"] is False

    # AND -> OR 自动降级验证：「信捷更新程序标签错乱」必须稳定命中 FAQ-0013（若外盘 FAQ 存在）
    faq_dir = Path(os.environ.get("WEINVIEW_FAQ_DIR", "C:/Path/To/FAQ"))
    if faq_dir.is_dir():
        r = query_knowledge_base("信捷更新程序标签错乱", limit=5, source_filter="faq", db_path=db)
        assert r["ok"] is True and len(r["hits"]) >= 1
        assert any("FAQ-0013" in h["title"] or "信捷" in h["title"] for h in r["hits"])

        rec = recall_for_project(model_id=158, driver_ids=[535, 277], db_path=db)
        assert rec["ok"] is True and len(rec["topics"]) == 2
        assert any(rec["recalled"].values())


def test_wvs_cli_kb_query() -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "studio.wvs_cli", "kb", "query", "cMT3169X", "--limit", "3"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    data = json.loads(proc.stdout)
    assert data["ok"] is True and len(data["hits"]) >= 1


@pytest.mark.skipif(
    not Path(os.environ.get("WEINVIEW_SAMPLE_PATH", "C:/Path/To/Sample")).is_file(),
    reason="external Inovance paired sample not mounted",
)
def test_paired_cross_check_inovance_and_siemens() -> None:
    from studio.backend.fae_knowledge import cross_check_hmi_and_plc

    cc_in = cross_check_hmi_and_plc(
        os.environ.get("WEINVIEW_SAMPLE_PATH", "C:/Path/To/Sample"),
        os.environ.get("WEINVIEW_SAMPLE_PATH", "C:/Path/To/Sample"),
    )
    assert cc_in["ok"] is True and cc_in["matched_count"] > 0

    s_cmtp = ROOT / "experiments/samples_public_plc/siemens_tia/PLC_10/EBProject1.cmtp"
    s_ap18 = ROOT / "experiments/samples_public_plc/siemens_tia/PLC_10/SJ-3溶剂阳极PLC_2025.12.18.ap18"
    if s_cmtp.is_file() and s_ap18.is_file():
        cc_s7 = cross_check_hmi_and_plc(s_cmtp, s_ap18)
        assert cc_s7["ok"] is True and cc_s7["matched_count"] > 0
