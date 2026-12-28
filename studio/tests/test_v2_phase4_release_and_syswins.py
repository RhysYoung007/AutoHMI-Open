# -*- coding: utf-8 -*-
"""V2-Phase4 验收测试：系统窗视觉修复、位报警校准、现代工业皮肤 90+/A 闭环与离线发布自检。"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from studio.backend.phase3b_subsystems_builder import build_phase3b_subsystems_project
from studio.backend.weintek_codec import container
from studio.backend.weintek_codec.archive_reader import read_weintek_archive
from studio.backend.weintek_codec.event_log_codec import parse_alarms

REPO_ROOT = Path(__file__).resolve().parents[2]
TPL_3169X = REPO_ROOT / "assets" / "templates" / "template_cmt3169x_1920x1080.cmtp"


def test_phase4_system_windows_bg_keycaps_and_pt36_fallback() -> None:
    """方案 B 主干修复 + pt=36 轻量兜底：底色零荧光蓝、W50/W51 还原 0..9 键帽、W60 标记 virtualKeypad。"""
    doc = read_weintek_archive(TPL_3169X)
    sw_by_id = {int(sw["id"]): sw for sw in doc["scene"]["system_windows"]}

    assert sw_by_id[5]["bg_color"] == "#BDE6F5"
    assert sw_by_id[50]["bg_color"] == "#FFFFFF"
    assert sw_by_id[51]["bg_color"] == "#FFFFFF"
    assert sw_by_id[70]["bg_color"] == "#DBE6EC"

    for wid in (50, 51):
        texts = {str(o.get("text") or "") for o in sw_by_id[wid]["objects"]}
        assert "Arial Bold" not in texts
        assert {"0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "Clr"}.issubset(texts)

    w60_vk = [o for o in sw_by_id[60]["objects"] if o.get("kind") == "virtualKeypad"]
    assert len(w60_vk) == 1
    assert not w60_vk[0].get("hidden")
    assert int(w60_vk[0]["w"]) >= 100 and int(w60_vk[0]["h"]) >= 60


def test_phase4_industrial_skins_cmt3169x_score_90_plus_grade_a(tmp_path: Path) -> None:
    """浅蓝工业风 & 深空 SCADA 暗黑双皮肤：落盘回读真实底色、2D 双语文字库、位报警准确、doctor >=90/A。"""
    recipes = [{
        "name": "ProcessRecipe",
        "fields": [
            {"name": "TempSP", "data_type": "float32", "decimals": 1, "default_value": "120.5"},
            {"name": "SpeedSP", "data_type": "uint16", "default_value": "800"},
        ],
        "rows": [{"TempSP": "120.5", "SpeedSP": "800"}],
    }]
    alarms = [
        {"event_id": 0, "mode": "bit", "condition": "ON", "address": "LB10", "category": 0, "message": "急停触发"},
        {"event_id": 1, "mode": "word", "condition": ">", "threshold": 85.0, "address": "LW100", "category": 1, "message": "温度超限"},
    ]
    datalogs = [{
        "name": "TempLog",
        "mode": "periodic",
        "address": "LW200",
        "interval_ms": 1000,
        "history_folder": "process_log",
        "retention_days": 7,
        "channels": [{"name": "TempA", "address": "LW200", "data_type": "uint16"}],
    }]
    oplog = {"enabled": True, "max_records": 2000, "control_address": "LW-310"}

    expected_bg = {"weintek_blue": "#EEF2F7", "dark_industrial": "#0B1220"}
    for theme_id, exp_bg in expected_bg.items():
        out_p = tmp_path / f"p4_{theme_id}.cmtp"
        res = build_phase3b_subsystems_project(
            out_p,
            model_id_or_name=158,
            recipes=recipes,
            operation_log=oplog,
            alarms=alarms,
            datalogs=datalogs,
            dashboard_title=f"cMT3169X {theme_id}",
            theme_id=theme_id,
        )
        assert res["ok"] is True
        assert res["doctor_source"] == "on_disk_archive"
        assert res["doctor_summary"]["hard_errors"] == 0
        assert res["doctor_summary"]["defect_count"] == 0
        assert int(res["doctor_summary"]["score"]) >= 90
        assert res["doctor_summary"]["grade"] == "A"

        arch = read_weintek_archive(out_p)
        sc = arch["scene"]
        w10 = next(w for w in sc["windows"] if w["id"] == 10)
        assert w10["bg_color"] == exp_bg
        assert len(sc.get("strings") or []) >= 6
        assert any(o.get("use_label_lib") and o.get("label_key") for o in w10["objects"])

        # 核验 event_log_codec 位/字报警精准区分
        cf = container.unpack_bytes(out_p.read_bytes())
        by_msg = {a.message: a for a in parse_alarms(cf.stream)}
        assert by_msg["急停触发"].mode == "bit" and by_msg["急停触发"].address == "LB10"
        assert by_msg["温度超限"].mode == "word" and by_msg["温度超限"].address == "LW100"


def test_phase4_desktop_launcher_check_only_and_release_docs() -> None:
    """离线启动入口自检 + GitHub v1.0.0 必备文档存在。"""
    assert (REPO_ROOT / "README.md").is_file()
    assert (REPO_ROOT / "CHANGELOG.md").is_file()
    assert (REPO_ROOT / "scripts" / "build_release.py").is_file()

    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "studio" / "desktop_launcher.py"), "--check-only"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    info = json.loads(proc.stdout.strip().splitlines()[-1])
    assert info["ok"] is True
    assert info["frontend_index"] is True
    assert info["kb_total_docs"] >= 100
