# -*- coding: utf-8 -*-
"""P3-3 / EXP-RE-02 单元测试：Clean-Room 内嵌原图提取、whmi/2 保真读取与 pt=45 结构校验。"""
from __future__ import annotations

import ast
import io
import json
import os
import struct
from pathlib import Path

import pytest
from PIL import Image

from studio.backend.weintek_codec import (
    build_pt45_background_object,
    container,
    export_extracted_pngs,
    extract_picture_library,
    insert_empty_window_slot,
    parse_project_layout,
    read_weintek_archive,
)

ROOT = Path(__file__).resolve().parents[2]
TPL_1024 = ROOT / "assets" / "templates" / "template_1024x600.cmtp"
COAT_DEMO = ROOT / "demo" / "锂电行业涂布机-UI模板" / "锂电行业涂布机-UI模板" / "锂电行业涂布机-UI模板" / "锂电行业涂布机.cmtp"


def _has_aes_key() -> bool:
    return len(os.environ.get("WEINVIEW_CMTP_AES_KEY", "")) == 16


def test_p33_clean_room_zero_superebpro_dependency() -> None:
    """确认 weintek_codec 全目录零依赖 superebpro。"""
    codec_dir = ROOT / "studio" / "backend" / "weintek_codec"
    py_files = sorted(codec_dir.glob("*.py"))
    assert len(py_files) >= 6
    for p in py_files:
        tree = ast.parse(p.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert "superebpro" not in alias.name
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert "superebpro" not in node.module


def test_p33_pt45_background_object_structure() -> None:
    blob = build_pt45_background_object(1024, 600, bg_color=0x00EDE1DA, obj_serial=0x0011)
    assert len(blob) == 380
    assert blob[:3] == b"\x01\x80\x2d"
    assert struct.unpack_from("<H", blob, 230)[0] == 0x0011
    assert struct.unpack_from("<4I", blob, 234) == (0, 0, 1023, 599)
    assert blob[250:254] == b"\x00\xed\xe1\xda"


def test_p33_picture_library_graceful_on_short_stream() -> None:
    lib = extract_picture_library(b"\x00" * 16, archive_version=0x10)
    assert lib.raw_images == {}
    assert lib.picture_groups == {}
    assert len(lib.warnings) == 1


@pytest.mark.skipif(not _has_aes_key(), reason="WEINVIEW_CMTP_AES_KEY 未设置")
def test_p33_picture_library_template_1024_extract() -> None:
    cf = container.unpack_file(TPL_1024)
    lib = extract_picture_library(cf.stream, cf.info.archive_version)
    assert len(lib.raw_images) > 50
    sample = next(iter(lib.raw_images.values()))
    with Image.open(io.BytesIO(sample.png_bytes)) as im:
        im.verify()
    assert sample.width > 0 and sample.height > 0


@pytest.mark.skipif(not (_has_aes_key() and COAT_DEMO.is_file()), reason="涂布机样本或密钥不可用")
def test_p33_picture_library_coating_demo_all_pngs_valid(tmp_path: Path) -> None:
    cf = container.unpack_file(COAT_DEMO)
    lib = extract_picture_library(cf.stream, cf.info.archive_version)
    assert len(lib.raw_images) == 261
    assert len(lib.picture_groups) == 177
    assert len(lib.frame_lookup) == 263
    assert lib.warnings == []
    # GUID:frame 与纯 img_guid 双键检索
    fkey, iguid = next(iter(lib.frame_lookup.items()))
    assert lib.resolve_image(fkey) is not None
    assert lib.resolve_image(iguid) is not None
    summary = export_extracted_pngs(lib, tmp_path / "coater_pngs")
    assert summary["written_pngs"] == 261
    assert summary["verified_pngs"] == 261


@pytest.mark.skipif(not (_has_aes_key() and COAT_DEMO.is_file()), reason="涂布机样本或密钥不可用")
def test_p33_archive_reader_coating_demo_whmi2() -> None:
    doc = read_weintek_archive(COAT_DEMO)
    assert doc["format"] == "whmi/2"
    sc = doc["scene"]
    assert [w["id"] for w in sc["windows"]] == [10, 11, 12, 13, 14, 15, 16]
    assert len(sc["system_windows"]) == 43
    w11 = next(w for w in sc["windows"] if w["id"] == 11)
    assert w11["name"] == "操作监控"
    assert w11["underlay_slots"] == [10]
    assert w11["fill_enabled"] is True

    # picture 引用命中率校验（实测 49/49 = 100%）
    total_pics = 0
    hit_pics = 0
    for w in sc["windows"]:
        for o in w["objects"]:
            if o["kind"] == "picture":
                total_pics += 1
                if o.get("preview_image"):
                    hit_pics += 1
    assert total_pics > 0
    assert hit_pics == total_pics

    # 零乱码（无 U+FFFD）
    assert "\ufffd" not in json.dumps(doc, ensure_ascii=False)
    assert sc["warnings"] == []


@pytest.mark.skipif(not _has_aes_key(), reason="WEINVIEW_CMTP_AES_KEY 未设置")
def test_p33_insert_empty_window_slot_opt_in_pt45_readback() -> None:
    cf = container.unpack_file(TPL_1024)
    new_s = insert_empty_window_slot(
        cf.stream,
        17,
        "P32_TestWin17",
        1024,
        600,
        archive_version=cf.info.archive_version,
        include_bg_object=True,
    )
    lay = parse_project_layout(new_s, cf.info.archive_version)
    assert lay.business_window_ids == [10, 17]
    assert lay.windows[17].widget_count == 1
    assert b"\x01\x80\x2d" in lay.windows[17].raw_bytes
