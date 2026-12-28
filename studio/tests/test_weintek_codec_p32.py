# -*- coding: utf-8 -*-
"""P3-2 / EXP-RE-01 单元测试：Clean-Room 容器、CArchive、2000 窗口槽解析与空槽新增窗口。"""
from __future__ import annotations

import ast
import os
import uuid
from pathlib import Path

import pytest

from studio.backend.weintek_codec import (
    CArchiveError,
    Reader,
    Writer,
    compute_archive_version,
    container,
    insert_empty_window_slot,
    parse_project_layout,
)

ROOT = Path(__file__).resolve().parents[2]
TPL_1024 = ROOT / "assets" / "templates" / "template_1024x600.cmtp"
TPL_1080 = ROOT / "assets" / "templates" / "template_1920x1080.cmtp"
TPL_EMTP = ROOT / "assets" / "templates" / "template_800x480.emtp"
COAT_DEMO = ROOT / "demo" / "锂电行业涂布机-UI模板" / "锂电行业涂布机-UI模板" / "锂电行业涂布机-UI模板" / "锂电行业涂布机.cmtp"


def _has_aes_key() -> bool:
    return len(os.environ.get("WEINVIEW_CMTP_AES_KEY", "")) == 16


def test_p32_clean_room_zero_superebpro_dependency() -> None:
    """确保 studio/backend/weintek_codec/ 100% Clean-Room，零依赖 superebpro。"""
    codec_dir = ROOT / "studio" / "backend" / "weintek_codec"
    py_files = sorted(codec_dir.glob("*.py"))
    assert len(py_files) >= 4
    for p in py_files:
        tree = ast.parse(p.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert "superebpro" not in alias.name
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert "superebpro" not in node.module


def test_p32_compute_archive_version_rules() -> None:
    assert compute_archive_version(60) == 43
    assert compute_archive_version(64) == 43
    assert compute_archive_version(316, 334) == 335
    assert compute_archive_version(471) == 471
    assert compute_archive_version(492) == 492
    assert compute_archive_version(294) == 294


def test_p32_carchive_reader_writer_roundtrip() -> None:
    w = Writer(archive_version=492)
    g = uuid.uuid4().bytes_le
    long_text = "威纶通长字符串测试_" * 30  # > 255 字符
    w.write_u8(0xAB)
    w.write_u16(0x1234)
    w.write_u32(0xDEADBEEF)
    w.write_i32(-123456)
    w.write_f64(3.1415926535)
    w.write_guid(g)
    w.write_cstring("")
    w.write_cstring("WINDOW_017")
    w.write_cstring(long_text)
    w.write_std_wstring("阶层 1")
    w.write_byte_vec(b"\x01\x02\x03\x04")

    r = Reader(w.to_bytes(), archive_version=492)
    assert r.read_u8() == 0xAB
    assert r.read_u16() == 0x1234
    assert r.read_u32() == 0xDEADBEEF
    assert r.read_i32() == -123456
    assert abs(r.read_f64() - 3.1415926535) < 1e-12
    assert r.read_guid() == g
    assert r.read_cstring() == ""
    assert r.read_cstring() == "WINDOW_017"
    assert r.read_cstring() == long_text
    assert r.read_std_wstring() == "阶层 1"
    assert r.read_byte_vec() == b"\x01\x02\x03\x04"
    assert r.at_eof()


@pytest.mark.skipif(not _has_aes_key(), reason="WEINVIEW_CMTP_AES_KEY 未设置")
@pytest.mark.parametrize("sample_path", [TPL_1024, TPL_1080, TPL_EMTP, COAT_DEMO])
def test_p32_container_roundtrip_byte_exact(sample_path: Path) -> None:
    if not sample_path.is_file():
        pytest.skip(f"样本不存在: {sample_path.name}")
    raw = sample_path.read_bytes()
    info = container.probe_file(sample_path)
    assert info["encrypted"] is True
    cf = container.unpack_file(sample_path)
    assert container.pack_bytes(cf) == raw


@pytest.mark.skipif(not _has_aes_key(), reason="WEINVIEW_CMTP_AES_KEY 未设置")
def test_p32_template_1024_layout_and_insert_win17() -> None:
    cf = container.unpack_file(TPL_1024)
    lay = parse_project_layout(cf.stream, cf.info.archive_version)
    assert lay.win_slots == 2000
    assert lay.business_window_ids == [10]
    assert len(lay.system_window_ids) == 44
    assert lay.project_title == "Local HMI"
    assert (lay.sec10_end - lay.sec10_start) == 1024
    assert cf.stream[lay.sec10_start : lay.sec10_end] == b"\x00" * 1024

    new_stream = insert_empty_window_slot(
        cf.stream,
        17,
        "P32_TestWin17",
        1024,
        600,
        archive_version=cf.info.archive_version,
    )
    repacked = container.pack_bytes(cf.with_stream(new_stream))
    cf2 = container.unpack_bytes(repacked)
    lay2 = parse_project_layout(cf2.stream, cf2.info.archive_version)
    assert lay2.business_window_ids == [10, 17]
    assert lay2.windows[17].title == "P32_TestWin17"
    assert lay2.windows[17].width == 1024
    assert lay2.windows[17].height == 600
    assert len(lay2.system_window_ids) == 44
    assert lay2.windows[17].layer_guid != lay2.windows[10].layer_guid

    # 重复占用槽位必须报错拒绝
    with pytest.raises(CArchiveError):
        insert_empty_window_slot(new_stream, 17, "Dup", 1024, 600, archive_version=cf.info.archive_version)


@pytest.mark.skipif(not (_has_aes_key() and COAT_DEMO.is_file()), reason="涂布机样本或密钥不可用")
def test_p32_coating_demo_7_biz_windows_and_underlay_10() -> None:
    cf = container.unpack_file(COAT_DEMO)
    lay = parse_project_layout(cf.stream, cf.info.archive_version)
    assert lay.business_window_ids == [10, 11, 12, 13, 14, 15, 16]
    # 实机涂布机 (6.10.02.231) 不含 Warning Message，实际含 43 个系统窗
    assert len(lay.system_window_ids) == 43
    assert lay.windows[10].title == "WINDOW_010"
    assert lay.windows[11].title == "操作监控"
    assert 10 in lay.windows[11].underlay_slots
    assert lay.windows[12].title == "加热参数"
    assert lay.windows[13].title == "供料系统"
    assert lay.windows[14].title == "穿带窗口"
    assert lay.windows[15].title == "配方窗口"
    assert lay.windows[16].title == "联锁明细>"

    new_stream = insert_empty_window_slot(
        cf.stream,
        17,
        "P32_TestWin17",
        1024,
        600,
        archive_version=cf.info.archive_version,
        layer_name="阶层 1",
    )
    lay2 = parse_project_layout(new_stream, cf.info.archive_version)
    assert lay2.business_window_ids == [10, 11, 12, 13, 14, 15, 16, 17]
    assert lay2.windows[17].title == "P32_TestWin17"
    assert 10 in lay2.windows[11].underlay_slots
