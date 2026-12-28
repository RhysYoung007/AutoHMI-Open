# -*- coding: utf-8 -*-
"""P3-6 / EXP-RE-05 单测：Clean-Room 宏与符号标签区 + 8 域闭环 + 10 样本压测。"""
from __future__ import annotations

import ast
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "studio" / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from weintek_codec import (  # noqa: E402
    MacroInfo,
    parse_macros,
    read_weintek_archive,
    validate_macros,
)

HAS_AES_KEY = bool(os.environ.get("WEINVIEW_CMTP_AES_KEY"))
EP_303 = ROOT / "research_refs/botu_doc/data/export_probe/export_probe_c1024.cmtp"
EP_300 = ROOT / "research_refs/botu_doc/data/export_probe/export_probe_c1024_eb6.10.02.300.cmtp"
COAT = ROOT / "demo/锂电行业涂布机-UI模板/锂电行业涂布机-UI模板/锂电行业涂布机-UI模板/锂电行业涂布机.cmtp"
DEMO_FILES = [
    ROOT / "demo/28_深圳公司_广州钜强_TK8072iP.emtp",
    ROOT / "demo/3C行业全自动组装机-UI模板/3C行业全自动组装机-UI模板/3C行业全自动组装机.cmtp",
    ROOT / "demo/anli/HmiTest.cmtp",
    ROOT / "demo/光伏行业空压机-UI模板/光伏行业空压机-UI模板/光伏行业空压机.cmtp",
    ROOT / "demo/包装行业封膜包装机-UI模板/包装行业封膜包装机-UI模板/包装行业封膜包装机.cmtp",
    ROOT / "demo/半导体行业研磨抛光机-UI模板/半导体行业研磨抛光机-UI模板/半导体行业研磨抛光机.cmtp",
    COAT,
    ROOT / "demo/锂电行业自动卷绕机-UI模板/锂电行业自动卷绕机-UI模板/锂电行业自动卷绕机.cmtp",
]


def _has_fffd(obj: object) -> bool:
    if isinstance(obj, str):
        return "\ufffd" in obj
    if isinstance(obj, dict):
        return any(_has_fffd(k) or _has_fffd(v) for k, v in obj.items())
    if isinstance(obj, list):
        return any(_has_fffd(x) for x in obj)
    return False


def test_clean_room_ast_zero_superebpro() -> None:
    codec_dir = BACKEND / "weintek_codec"
    py_files = sorted(codec_dir.glob("*.py"))
    assert py_files
    for py in py_files:
        tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert "superebpro" not in alias.name.lower(), f"{py.name} 导入了 superebpro"
            elif isinstance(node, ast.ImportFrom):
                mod = (node.module or "").lower()
                assert "superebpro" not in mod, f"{py.name} 从 superebpro 导入"


def test_validate_macros_all_gates() -> None:
    good = [
        MacroInfo(
            sequence=0,
            name="Init",
            source="macro_command main()\nend macro_command",
            periodic_ms=1000,
        )
    ]
    res_ok = validate_macros(good)
    assert res_ok["ok"] is True
    assert res_ok["errors"] == []

    bad = [
        MacroInfo(sequence=-1, name="BadSlot", source="macro_command main()\nend macro_command"),
        MacroInfo(sequence=1, name="DupA", source=""),
        MacroInfo(sequence=1, name="DupB", source="macro_command main()\n", periodic_ms=150),
    ]
    res_bad = validate_macros(bad)
    assert res_bad["ok"] is False
    codes = {e["code"] for e in res_bad["errors"]}
    warn_codes = {w["code"] for w in res_bad["warnings"]}
    assert "MACRO_SLOT_INVALID" in codes
    assert "MACRO_SLOT_DUPLICATE" in codes
    assert "MACRO_EMPTY_SOURCE" in codes
    assert "MACRO_SYNTAX_UNBALANCED" in codes
    assert "MACRO_PERIODIC_MS_WARN" in warn_codes


def test_parse_macros_empty_stream() -> None:
    assert parse_macros(b"no macro here", 0x1EC) == []


@pytest.mark.skipif(not (HAS_AES_KEY and EP_303.exists() and EP_300.exists()), reason="缺少 AES 密钥或 export_probe 双样本")
def test_export_probe_dual_version_8_domains() -> None:
    for p, expected_ver in ((EP_303, 0x1D7), (EP_300, 0x1EC)):
        data = read_weintek_archive(p)
        assert data["format"] == "whmi/2"
        assert data["native"]["archive_version"] == expected_ver
        sc = data["scene"]
        for key in (
            "windows",
            "system_windows",
            "pictures_index",
            "devices",
            "symbolic_tags",
            "binding_audit",
            "alarms",
            "macros",
            "datalogs",
            "recipes",
            "operation_log_enabled",
            "warnings",
        ):
            assert key in sc, f"缺少 8 域字段 {key}"
        assert len(sc["symbolic_tags"]) == 57
        assert len(sc["macros"]) == 2
        assert len(sc["alarms"]) == 3
        assert len(sc["datalogs"]) == 1
        assert len(sc["recipes"]) == 1
        assert sc["operation_log_enabled"] is False
        assert sc["binding_audit"]["algorithm"] == "SHA-256"
        assert sc["binding_audit"]["symbolic_tag_count"] == 57
        assert not _has_fffd(sc)


@pytest.mark.skipif(not (HAS_AES_KEY and COAT.exists()), reason="缺少 AES 密钥或涂布机样本")
def test_coating_demo_windows_pics_macros() -> None:
    sc = read_weintek_archive(COAT)["scene"]
    assert len(sc["windows"]) == 7
    assert len(sc["macros"]) == 4
    pic_hits = sum(1 for w in sc["windows"] for o in w["objects"] if o.get("preview_image"))
    assert pic_hits >= 49
    assert not _has_fffd(sc)


@pytest.mark.skipif(not HAS_AES_KEY, reason="缺少 AES 密钥")
def test_all_demo_samples_zero_crash_zero_fffd() -> None:
    present = [p for p in DEMO_FILES if p.exists()]
    assert present, "未找到任何 demo 样本"
    for p in present:
        data = read_weintek_archive(p)
        assert data["format"] == "whmi/2"
        assert not _has_fffd(data["scene"]), f"{p.name} 存在乱码字符 \\ufffd"
