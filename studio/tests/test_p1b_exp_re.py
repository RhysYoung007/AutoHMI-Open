# -*- coding: utf-8 -*-
"""P1-B 回归单测：EXP-RE-01 (window_insert_compat) 与 EXP-RE-02 (原图提取 + underlay)。"""
from __future__ import annotations

import struct
import pytest
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio.backend.weintek_codec.archive_reader import read_weintek_archive
from studio.backend.weintek_codec.container import unpack_file
from studio.backend.weintek_codec.picture_library import extract_picture_library
from studio.backend.weintek_codec.window_insert_compat import (
    extract_native_pt45_safe,
    insert_window_slot_compat,
    locate_pt45_rect_offset,
    patch_pt45_safe,
)
from studio.backend.weintek_codec.window_slots import parse_project_layout

TPL_1920 = ROOT / "assets" / "templates" / "template_1920x1080.cmtp"
COATER_CMTP = next((ROOT / "demo").rglob("*.cmtp"), None) if (ROOT / "demo").is_dir() else None
HAS_P1B_SAMPLES = TPL_1920.is_file() and COATER_CMTP is not None and COATER_CMTP.is_file()


@pytest.mark.skipif(not HAS_P1B_SAMPLES, reason="requires user-supplied local .cmtp samples")
def test_exp_re_01_pt45_dynamic_offset_fmt492_vs_493() -> None:
    tpl_ly = parse_project_layout(unpack_file(TPL_1920).stream, archive_version=492, is_cmt_model=True)
    coat_ly = parse_project_layout(unpack_file(COATER_CMTP).stream, archive_version=492, is_cmt_model=True)

    tpl_pt = extract_native_pt45_safe(tpl_ly)
    coat_pt = extract_native_pt45_safe(coat_ly)
    assert tpl_pt is not None and coat_pt is not None

    t_raw, tw, th = tpl_pt
    c_raw, cw, ch = coat_pt
    t_off = locate_pt45_rect_offset(t_raw, tw, th)
    c_off = locate_pt45_rect_offset(c_raw, cw, ch)
    assert t_off is not None and c_off is not None
    # format2=493 相比 format2=492 矩形偏移精确多 2B
    assert t_off - c_off == 2

    patched = patch_pt45_safe(t_raw, tw, th, 1280, 720, bg_color=0x00112233)
    assert len(patched) == len(t_raw)
    assert struct.unpack_from("<4I", patched, t_off) == (0, 0, 1279, 719)
    assert patched[t_off + 16 : t_off + 20] == bytes([0x00, 0x11, 0x22, 0x33])


@pytest.mark.skipif(not HAS_P1B_SAMPLES, reason="requires user-supplied local .cmtp samples")
def test_exp_re_01_insert_window_slot_compat_roundtrip() -> None:
    for path, include_bg in ((TPL_1920, False), (TPL_1920, True), (COATER_CMTP, False), (COATER_CMTP, True)):
        cf = unpack_file(path)
        before = parse_project_layout(cf.stream, archive_version=492, is_cmt_model=True)
        new_stream = insert_window_slot_compat(
            cf.stream,
            slot_id=17,
            title="P1B_W17",
            archive_version=492,
            include_bg_object=include_bg,
            is_cmt_model=True,
        )
        after = parse_project_layout(new_stream, archive_version=492, is_cmt_model=True)
        assert 17 in after.windows
        assert after.windows[17].title == "P1B_W17"
        assert after.windows[17].widget_count == (1 if include_bg else 0)
        assert len(after.business_window_ids) == len(before.business_window_ids) + 1


@pytest.mark.skipif(not HAS_P1B_SAMPLES, reason="requires user-supplied local .cmtp samples")
def test_exp_re_02_coater_pictures_and_underlay() -> None:
    cf = unpack_file(COATER_CMTP)
    arch = read_weintek_archive(COATER_CMTP)
    aver = int(arch["native"]["archive_version"])
    pic_res = extract_picture_library(cf.stream, aver)

    assert len(pic_res.raw_images) == 261
    assert len(pic_res.picture_groups) == 177
    assert len(pic_res.frame_lookup) == 263
    assert pic_res.warnings == []

    scene = arch["scene"]
    biz_wins = scene["windows"]
    assert [w["id"] for w in biz_wins] == [10, 11, 12, 13, 14, 15, 16]
    assert len(scene["system_windows"]) == 43

    ul_map = {w["id"]: w["underlay_slots"] for w in biz_wins}
    assert ul_map[10] == []
    for wid in (11, 12, 13, 14, 15):
        assert ul_map[wid] == [10]
    assert ul_map[16] == []

    pic_refs = 0
    pic_hits = 0
    for w in biz_wins:
        for obj in w["objects"]:
            if obj.get("kind") == "picture":
                pic_refs += 1
                if pic_res.resolve_image(str(obj.get("preview_image") or "")):
                    pic_hits += 1
    assert pic_refs == 49 and pic_hits == 49
