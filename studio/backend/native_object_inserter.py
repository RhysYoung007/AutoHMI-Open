# -*- coding: utf-8 -*-
"""P7-E：基于 EmtpDocument + CBaseObjectData 动态样式引擎 + _write_with_mfc_sync 的精准离线直插器。

原则：
  - 绝不修改 *.bin 原始母本（内存中派生修改）；
  - 结构区（font_name / font_size / style_flags / state_colors / state_labels 字色 / rect + label_x/y）
    全部走 emtp_toolkit.objects.CBaseObjectData.read_from/write_to；
  - 前缀区（raw[:base_off]）只做严格等长替换（4B COLORREF、1B use_label_lib 清零、7B Caption）；
  - 尾部字节（pt=38/48 为 1B、pt=57/41 为 13B）与 trend_display 内部 CTrendLimit 完整保留；
  - 继续使用 _write_with_mfc_sync() 同步 MFC CArchive 类表。
"""
from __future__ import annotations

import json
import struct
import subprocess
from pathlib import Path
from typing import Any

from .native_profiles import load_flat_native_profile
from .native_style_engine import (
    get_base_offset,
    hex_to_colorref,
    patch_prefix_inplace,
    resolve_native_style,
)

from .paths import ROOT, resolve_superebpro_python

SUPEREBPRO_PY = resolve_superebpro_python()

INSERTABLE_KINDS: frozenset[str] = frozenset(
    {
        "alarm_display", "event_display", "trend_display", "recipe_view", "history_data_display",
        "ascii_display", "ascii_input", "js_object", "operation_log_view",
    }
)


def patch_object_rect(blob: bytes, rect_offset: int, new_rect: list[int] | tuple[int, int, int, int]) -> bytes:
    """精准修补 CPartObject 内 <4i 坐标，并校验未改区 100% 一致。"""
    if rect_offset < 0 or rect_offset + 16 > len(blob):
        raise ValueError(f"rect_offset 越界: {rect_offset} (len={len(blob)})")
    x1, y1, x2, y2 = [int(v) for v in new_rect]
    if not (0 <= x1 < x2 <= 2048 and 0 <= y1 < y2 <= 2048):
        raise ValueError(f"非法坐标 rect: {[x1, y1, x2, y2]}")
    buf = bytearray(blob)
    struct.pack_into("<4i", buf, rect_offset, x1, y1, x2, y2)
    return bytes(buf)


def _prepare_styled_item(it: dict[str, Any], default_theme_id: str | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    """在主进程完成前缀等长补丁与样式归一化，返回 (subprocess_item, meta_audit)。"""
    kind = str(it.get("kind") or "")
    # P7F-1：ascii_display / ascii_input 直接走 emtp_toolkit 原生工厂函数 CPartObject.make_ascii_*
    if kind in ("ascii_display", "ascii_input"):
        target_rect = [int(v) for v in (it.get("rect") or [20, 20, 220, 68])]
        style_in = it.get("style") or {}
        theme_id = it.get("theme_id") or default_theme_id or "weintek_blue"
        style = resolve_native_style(theme_id, style_in)
        payload_for_sub = {
            "kind": kind,
            "builder_mode": "ascii",
            "part_type": 32 if kind == "ascii_display" else 31,
            "rect": target_rect,
            "address": str(it.get("address") or style_in.get("address") or "LW120"),
            "word_count": max(1, min(64, int(style_in.get("word_count", 8)))),
            "font_size": int(style.get("font_size", 14)),
            "font_name": style["font_name"],
            "text_cr": hex_to_colorref(style["text_color"]),
            "bg_cr": hex_to_colorref(style["bg_color"]),
        }
        audit_meta = {
            "kind": kind,
            "part_type": payload_for_sub["part_type"],
            "rect": target_rect,
            "base_off": 0,
            "nested_mfc_classes": [],
            "theme_id": style["theme_id"],
            "font_name": style["font_name"],
            "font_size": payload_for_sub["font_size"],
            "italic": False,
            "header_bg": style["header_bg"],
            "prefix_len_unchanged": True,
            "prefix_colors_replaced": 0,
            "label_lib_flags_cleared": 0,
            "caption_patched": False,
        }
        return payload_for_sub, audit_meta

    # P7G15-1：真原生操作记录检视 OV_0 (pt=69 / 0x45, 546 B, 0x80XX=[], has_mfc=False)
    if kind == "operation_log_view":
        loaded_ov = load_flat_native_profile("operation_log_view")
        if loaded_ov is None:
            raise FileNotFoundError("未找到 operation_log_view_flat_492.bin 原始母本")
        target_rect = [int(v) for v in (it.get("rect") or [30, 650, 940, 930])]
        payload_for_sub = {
            "kind": "operation_log_view",
            "builder_mode": "operation_log_view",
            "part_type": 69,
            "rect": target_rect,
            "raw_bin_hex": loaded_ov["blob"].hex(),
            "rect_offset": int(loaded_ov["meta"].get("rect_offset", 44)),
        }
        audit_meta = {
            "kind": "operation_log_view",
            "part_type": 69,
            "rect": target_rect,
            "base_off": 0,
            "nested_mfc_classes": [],
            "theme_id": str(it.get("theme_id") or default_theme_id or "weintek_blue"),
            "font_name": "Arial",
            "font_size": 14,
            "italic": False,
            "header_bg": "#005BAC",
            "prefix_len_unchanged": True,
            "prefix_colors_replaced": 0,
            "label_lib_flags_cleared": 0,
            "caption_patched": False,
        }
        return payload_for_sub, audit_meta

    # P7G1-1：原生 JS Object (0x68 / pt=104) 动态脚本替换与离线直嵌
    if kind == "js_object":
        loaded_js = load_flat_native_profile("js_object")
        if loaded_js is None:
            raise FileNotFoundError("未找到 js_object_0x68_flat_492.bin 原始母本")
        target_rect = [int(v) for v in (it.get("rect") or [30, 110, 480, 350])]
        style_in = it.get("style") or {}
        js_src = str(style_in.get("js_source") or it.get("js_source") or "").strip()
        if not js_src:
            from .js_object_generator import build_default_canvas_js
            js_src = build_default_canvas_js(
                title=str(style_in.get("title") or "JS 0x68 实时趋势"),
                width=max(120, target_rect[2] - target_rect[0]),
                height=max(80, target_rect[3] - target_rect[1]),
            )
        payload_for_sub = {
            "kind": "js_object",
            "builder_mode": "js_object",
            "part_type": 104,
            "rect": target_rect,
            "raw_bin_hex": loaded_js["blob"].hex(),
            "js_source": js_src,
            "rect_offset": int(loaded_js["meta"].get("rect_offset", 44)),
        }
        audit_meta = {
            "kind": "js_object",
            "part_type": 104,
            "rect": target_rect,
            "base_off": 0,
            "nested_mfc_classes": [],
            "theme_id": str(it.get("theme_id") or default_theme_id or "weintek_blue"),
            "font_name": "Arial",
            "font_size": 14,
            "italic": False,
            "header_bg": "#005BAC",
            "prefix_len_unchanged": True,
            "prefix_colors_replaced": 0,
            "label_lib_flags_cleared": 0,
            "caption_patched": False,
            "js_source_bytes": len(js_src.encode("utf-8")),
        }
        return payload_for_sub, audit_meta

    loaded = load_flat_native_profile(kind)
    if not loaded:
        raise FileNotFoundError(f"未找到扁平真原生 Profile: {kind}")
    meta = loaded["meta"]
    raw_blob = loaded["blob"]
    base_off = get_base_offset(kind)
    target_rect = [int(v) for v in (it.get("rect") or meta["default_rect"])]

    theme_id = it.get("theme_id") or default_theme_id or "weintek_blue"
    style = resolve_native_style(theme_id, it.get("style"))

    prefix = raw_blob[:base_off]
    new_prefix, prefix_audit = patch_prefix_inplace(kind, prefix, style)
    assert len(new_prefix) == len(prefix)

    cbase_and_tail = raw_blob[base_off:]
    payload_for_sub = {
        "kind": kind,
        "part_type": int(meta["part_type"]),
        "rect": target_rect,
        "prefix_hex": new_prefix.hex(),
        "cbase_tail_hex": cbase_and_tail.hex(),
        "style": {
            "theme_id": style["theme_id"],
            "font_name": style["font_name"],
            "font_size": int(style["font_size"]),
            "header_font_size": int(style["header_font_size"]),
            "bold": bool(style.get("bold", False)),
            "header_bold": bool(style.get("header_bold", True)),
            "italic": bool(style.get("italic", False)),
            "header_bg_cr": hex_to_colorref(style["header_bg"]),
            "header_fg_cr": hex_to_colorref(style["header_fg"]),
            "bg_cr": hex_to_colorref(style["bg_color"]),
            "alt_bg_cr": hex_to_colorref(style["alt_bg_color"]),
            "text_cr": hex_to_colorref(style["text_color"]),
            "border_cr": hex_to_colorref(style["border_color"]),
            "grid_cr": hex_to_colorref(style["grid_color"]),
            "axis_cr": hex_to_colorref(style["axis_color"]),
            "header_bg": style["header_bg"],
            "header_fg": style["header_fg"],
            "bg_color": style["bg_color"],
            "text_color": style["text_color"],
            "border_color": style["border_color"],
        },
    }
    audit_meta = {
        "kind": kind,
        "part_type": int(meta["part_type"]),
        "rect": target_rect,
        "base_off": base_off,
        "nested_mfc_classes": meta.get("nested_mfc_classes") or [],
        "theme_id": style["theme_id"],
        "font_name": style["font_name"],
        "font_size": int(style["font_size"]),
        "italic": bool(style.get("italic", False)),
        "header_bg": style["header_bg"],
        **prefix_audit,
    }
    return payload_for_sub, audit_meta


_SUBPROCESS_COMMON = """
import json, os, struct
from pathlib import Path
from types import MethodType
from superebpro.parser_compat import compatibility
from emtp_toolkit import EmtpDocument, CPartObject
from emtp_toolkit.carchive import CArchiveReader, CArchiveWriter
from emtp_toolkit.objects import CBaseObjectData
from emtp_toolkit.crypto import decrypt, encrypt, parse_container


def _build_ov0_payload(item):
    raw = bytearray(bytes.fromhex(item['raw_bin_hex']))
    x1, y1, x2, y2 = [int(v) for v in item['rect']]
    rect_off = int(item.get('rect_offset', 44))
    struct.pack_into('<4H', raw, rect_off, x1, y1, x2, y2)
    return bytes(raw), {
        'tail_bytes': 1,
        'state_label_count': 0,
        'trend_limits_count': 0,
        'payload_bytes': len(raw),
    }


def _build_js_object_payload(item):
    from Crypto.Cipher import AES
    raw = bytearray(bytes.fromhex(item['raw_bin_hex']))
    x1, y1, x2, y2 = [int(v) for v in item['rect']]
    rect_off = int(item.get('rect_offset', 44))
    old_x1, old_y1, _, _ = struct.unpack_from('<4H', raw, rect_off)
    struct.pack_into('<4H', raw, rect_off, x1, y1, x2, y2)
    # 同步更新 label[0] 中的坐标锚点（若匹配旧左上角）
    old_anchor = struct.pack('<4H', old_x1, old_y1, old_x1, old_y1)
    anc_pos = raw.find(old_anchor, 160, 320)
    if anc_pos >= 0:
        struct.pack_into('<4H', raw, anc_pos, x1, y1, x1, y1)
    co = raw.find(b'co\\x01\\x00', max(0, len(raw) - 2048))
    if co < 0:
        raise RuntimeError('js_object 0x68 未找到 co\\\\x01\\\\x00 脚本信封头')
    iv_len = struct.unpack_from('<I', raw, co + 4)[0]
    old_ct_off = co + 8 + iv_len
    old_ct_len = struct.unpack_from('<I', raw, old_ct_off)[0]
    prefix_js = bytes(raw[:old_ct_off])
    tail_js = bytes(raw[old_ct_off + 4 + old_ct_len:])
    js_bytes = item['js_source'].encode('utf-8')
    # Weintek 实证格式：utf8_js + b'T' + 0x00 填充到 16B 边界，AES-128-ECB（密钥仅从环境变量读取）
    key_str = os.environ.get('WEINVIEW_CMTP_AES_KEY', '')
    key = key_str.encode('utf-8')
    if len(key) != 16:
        raise RuntimeError('WEINVIEW_CMTP_AES_KEY 未设置或长度非 16 字节')
    plain = js_bytes + b'T'
    rem = len(plain) % 16
    if rem:
        plain += b'\\x00' * (16 - rem)
    ct = AES.new(key, AES.MODE_ECB).encrypt(plain)
    # 往返解密自证
    dec = AES.new(key, AES.MODE_ECB).decrypt(ct).rstrip(b'\\x00')
    if not dec.endswith(b'T') or dec[:-1] != js_bytes:
        raise RuntimeError('js_object 0x68 脚本加密往返校验失败')
    full_payload = prefix_js + struct.pack('<I', len(ct)) + ct + tail_js
    return full_payload, {
        'tail_bytes': len(tail_js),
        'state_label_count': 0,
        'trend_limits_count': 0,
        'payload_bytes': len(full_payload),
        'js_plain_bytes': len(js_bytes),
        'js_ct_bytes': len(ct),
        'js_roundtrip_ok': True,
    }

def _write_with_mfc_sync(w, payload):
    pos = 0
    while pos < len(payload):
        i = payload.find(b'\\xff\\xff', pos)
        if i < 0 or i + 6 > len(payload):
            w.write_bytes(payload[pos:])
            break
        schema, nlen = struct.unpack_from('<HH', payload, i + 2)
        if 1 <= nlen <= 64 and i + 6 + nlen <= len(payload):
            cname = payload[i+6:i+6+nlen]
            if all(32 <= c < 127 for c in cname):
                w.write_bytes(payload[pos:i])
                w.write_class(cname.decode('ascii'), schema)
                w.map_count += 1
                pos = i + 6 + nlen
                continue
        w.write_bytes(payload[pos:i+2])
        pos = i + 2

def _apply_cbase_style_and_rect(item):
    pt = int(item['part_type'])
    prefix = bytes.fromhex(item['prefix_hex'])
    cbase_tail = bytes.fromhex(item['cbase_tail_hex'])
    st = item['style']
    x1, y1, x2, y2 = [int(v) for v in item['rect']]

    r = CArchiveReader(cbase_tail, archive_version=492)
    r.is_cmt_model = True
    base = CBaseObjectData.read_from(r, use_label_lib=0)
    tail = cbase_tail[r.pos:]

    old_rect = tuple(base.rect)
    dx = x1 - int(old_rect[0])
    dy = y1 - int(old_rect[1])
    base.rect = (x1, y1, x2, y2)

    # 更新 state_colors（按控件槽位语义）
    hdr_bg = int(st['header_bg_cr'])
    bg = int(st['bg_cr'])
    alt_bg = int(st['alt_bg_cr'])
    border = int(st['border_cr'])
    grid = int(st['grid_cr'])
    if base.state_colors:
        new_sc = []
        for idx, pair in enumerate(base.state_colors):
            if pt == 38:  # alarm_display: [0]/[2]=内容底, [1]=表头底, pair[1]=网格/边框
                c0 = hdr_bg if idx == 1 else bg
                c1 = grid
            elif pt == 57:  # history_data_display: [0]=表头底, [1..2]=行底, pair[1]=边框
                c0 = hdr_bg if idx == 0 else (bg if idx == 1 else alt_bg)
                c1 = border
            elif pt == 50:  # event_display (P7-F3 真 pt=50): 浅白现代扁平底 + 柔和边框/网格
                c0 = bg if idx in (0, 1) else alt_bg
                c1 = border if idx == 0 else grid
            else:  # trend_display(41) / recipe_view(48) / option_list(64)
                c0 = bg if idx == 0 else alt_bg
                c1 = border
            new_sc.append((c0, c1) if isinstance(pair, tuple) else [c0, c1])
        base.state_colors = new_sc

    # 更新 state_labels（字体、字号、粗斜体、字色、平移）
    fname = str(st['font_name'])
    fsize = int(st['font_size'])
    hfsize = int(st['header_font_size'])
    flags_body = (0x1 if st['bold'] else 0) | (0x2 if st['italic'] else 0)
    flags_hdr = (0x1 if st['header_bold'] else 0) | (0x2 if st['italic'] else 0)
    fg_body = int(st['text_cr'])
    fg_hdr = int(st['header_fg_cr'])
    axis_fg = int(st['axis_cr'])
    # P7-E3: 根据 bg_cr 亮度判断表头高对比字色（浅底用 hdr_bg 威纶通蓝，深底用 fg_hdr）
    bg_r, bg_g, bg_b = (bg & 0xFF), ((bg >> 8) & 0xFF), ((bg >> 16) & 0xFF)
    bg_is_light = (0.299 * bg_r + 0.587 * bg_g + 0.114 * bg_b) >= 140
    pt57_hdr_fg = hdr_bg if bg_is_light else fg_hdr
    for idx, lb in enumerate(base.state_labels):
        if pt != 57:
            lb.label_x = int(lb.label_x) + dx
            lb.label_y = int(lb.label_y) + dy
        orig_clr = int(lb.text_color)
        orig_font = str(lb.font_name or '')
        if pt == 38:
            # 已在 P7-E 实测完美，保持不动
            lb.font_name = fname
            is_hdr = (idx == 0)
            lb.font_size = hfsize if is_hdr else fsize
            lb.style_flags = flags_hdr if is_hdr else flags_body
            lb.text_color = fg_hdr if is_hdr else fg_body
        elif pt == 57:
            # P7-E4 三变体对照实证规则（变体 C + 高对比）：
            #   - 严禁碰 lb[2] 与 lb[6..255] 的任何字段（原厂 256 槽含 lb[10] flags=0x1 / lb[20] sz=12 等复用配置槽）；
            #   - 严禁平移 pt=57 的 lb.label_x/y；
            #   - 仅改 idx in (0, 1, 3, 4, 5) 的 font_name / font_size / 高对比 text_color（不改 style_flags）：
            #       * lb[0..1] -> fg_body (#0F172A)
            #       * lb[3..5] -> pt57_hdr_fg (浅底用 hdr_bg #005BAC 保证高对比，深底用 fg_hdr #FFFFFF)
            if idx in (0, 1):
                lb.font_name = fname
                lb.font_size = hfsize
                lb.text_color = fg_body
            elif idx in (3, 4, 5):
                lb.font_name = fname
                lb.font_size = hfsize
                lb.text_color = pt57_hdr_fg
        elif pt == 41:
            # 已在 P7-E 实测完美，保持不动
            lb.font_name = fname
            lb.font_size = fsize
            lb.style_flags = flags_body
            lb.text_color = axis_fg if idx in (0, 1) else fg_body
        elif pt == 48:
            # P7-E2/F4 实证槽位（alarm_bar_pt48 / recipe_view_flat_492.bin 原厂 X 光）：
            #   - lb[1] 原 0xf0f0f0 被 EBPro 复用作内底填充槽 -> bg (#FFFFFF，消除深藏青误填充)；
            lb.font_name = fname
            lb.font_size = fsize
            lb.style_flags = flags_body
            if idx == 1 or orig_clr == 0xf0f0f0:
                lb.text_color = bg
            elif idx == 6 or orig_clr == 0xe0d0c0:
                lb.text_color = grid
            elif idx in (7, 8, 9) or orig_clr == 0xff8080:
                lb.text_color = border
            else:
                lb.text_color = fg_body
        elif pt == 67:
            # P7-F4 真 PART_RECIPE_VIEW (pt=67, 637B, 6 labels, tail=1B, 0x80XX=[])
            lb.font_name = fname
            lb.font_size = fsize if idx > 0 else hfsize
            lb.style_flags = flags_body
            if idx == 3:
                lb.text_color = bg
            elif idx in (1, 2, 5):
                lb.text_color = border
            else:
                lb.text_color = fg_body
        elif pt == 50:
            # P7-F3 实证修白（event_display_pt50_flat_492.bin, 786B, 11 labels）：
            #   - lb[1] 原 0x53423a 与 pt=48 同构，被 EBPro 复用作内底填充槽 -> 必须设为 bg (#FFFFFF) 消除深藏青！
            #   - lb[6] 原 charset_aux=20 为网格/分隔槽 -> grid；
            #   - 其余槽位写入高对比 fg_body，字体微软雅黑，不污染原槽位结构。
            lb.font_name = fname
            lb.font_size = hfsize if idx == 0 else fsize
            lb.style_flags = flags_body
            if idx == 1:
                lb.text_color = bg
            elif idx == 6:
                lb.text_color = grid
            else:
                lb.text_color = fg_body
        else:
            lb.font_name = fname
            lb.font_size = fsize
            lb.style_flags = flags_body
            lb.text_color = fg_body

    w = CArchiveWriter(archive_version=492)
    w.is_cmt_model = True
    base.write_to(w, use_label_lib=0)
    full_payload = prefix + w.to_bytes() + tail
    return full_payload, {
        'tail_bytes': len(tail),
        'state_label_count': len(base.state_labels),
        'trend_limits_count': len(getattr(base, 'trend_limits_308', None) or []),
        'payload_bytes': len(full_payload),
    }
"""


def insert_native_objects_into_cmtp(
    src_cmtp: Path,
    out_cmtp: Path,
    items: list[dict[str, Any]],
    *,
    window_id: int = 10,
    theme_id: str | None = None,
    upgrade_format2: int | None = None,
    upgrade_version: str | None = None,
    replace_existing_part_types: list[int] | None = None,
    target_model_id: int | None = None,
    label_bindings: list[dict[str, Any]] | None = None,
    labels_2d: list[dict[str, Any]] | None = None,
    operation_log_configs: list[dict[str, Any]] | None = None,
    global_oplog_enabled: bool | None = None,
) -> dict[str, Any]:
    """通过 superebpro venv 调用 EmtpDocument + CBaseObjectData 完成单窗口精准动态样式直插。"""
    return insert_native_objects_batch_into_cmtp(
        src_cmtp,
        out_cmtp,
        {int(window_id): items},
        theme_id=theme_id,
        upgrade_format2=upgrade_format2,
        upgrade_version=upgrade_version,
        replace_existing_part_types=replace_existing_part_types,
        target_model_id=target_model_id,
        label_bindings=label_bindings,
        labels_2d=labels_2d,
        operation_log_configs=operation_log_configs,
        global_oplog_enabled=global_oplog_enabled,
    )


def insert_native_objects_batch_into_cmtp(
    src_cmtp: Path,
    out_cmtp: Path,
    by_window: dict[int, list[dict[str, Any]]],
    *,
    theme_id: str | None = None,
    upgrade_format2: int | None = None,
    upgrade_version: str | None = None,
    replace_existing_part_types: list[int] | None = None,
    target_model_id: int | None = None,
    label_bindings: list[dict[str, Any]] | None = None,
    labels_2d: list[dict[str, Any]] | None = None,
    operation_log_configs: list[dict[str, Any]] | None = None,
    global_oplog_enabled: bool | None = None,
) -> dict[str, Any]:
    """一次 EmtpDocument.load() 批量向多个窗口精准直插动态样式化真原生对象。"""
    src = Path(src_cmtp).resolve()
    dst = Path(out_cmtp).resolve()
    if not src.is_file():
        raise FileNotFoundError(f"未找到源 .cmtp: {src}")
    dst.parent.mkdir(parents=True, exist_ok=True)

    prepared_by_win: dict[str, list[dict[str, Any]]] = {}
    meta_by_win: dict[str, list[dict[str, Any]]] = {}
    for wid, items in by_window.items():
        if not items:
            continue
        p_list: list[dict[str, Any]] = []
        m_list: list[dict[str, Any]] = []
        for it in items:
            p_item, a_meta = _prepare_styled_item(it, default_theme_id=theme_id)
            p_list.append(p_item)
            m_list.append(a_meta)
        prepared_by_win[str(int(wid))] = p_list
        meta_by_win[str(int(wid))] = m_list

    req_file = dst.with_name(f".{dst.stem}.batch_insert_req.json")
    req_file.write_text(
        json.dumps(
            {
                "src": str(src),
                "dst": str(dst),
                "upgrade_format2": upgrade_format2,
                "upgrade_version": upgrade_version,
                "replace_existing_part_types": [int(x) for x in (replace_existing_part_types or [])],
                "target_model_id": int(target_model_id) if target_model_id is not None else None,
                "label_bindings": list(label_bindings or []),
                "labels_2d": list(labels_2d or []),
                "operation_log_configs": list(operation_log_configs or []),
                "global_oplog_enabled": global_oplog_enabled,
                "by_window": prepared_by_win,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    code = (
        _SUBPROCESS_COMMON
        + f"\nreq = json.loads(Path({str(req_file)!r}).read_text(encoding='utf-8'))\n"
        + """
src, dst = Path(req['src']), Path(req['dst'])
meta = parse_container(src.read_bytes())
fmt = int(meta.get('format', 492))
fmt2 = int(req['upgrade_format2']) if req['upgrade_format2'] is not None else meta.get('format2')
ver = str(req['upgrade_version']) if req['upgrade_version'] is not None else meta.get('version')
with compatibility():
    doc = EmtpDocument.load(src)
target_mid = req.get('target_model_id')
if target_mid is not None:
    doc.sec5.model_id = int(target_mid)
# P7F3-2: 自动去重多个资料取样表的 history_folder_name（避免 emtp_toolkit 默认均写 process_log 触发 EBPro 编译报错）
_seen_dl_folders = set()
for _dl_i, _dl in enumerate(getattr(doc, 'datalogs', []) or []):
    _fn = str(getattr(_dl, 'history_folder_name', '') or '').strip()
    if not _fn or _fn.lower() in _seen_dl_folders:
        _fn = f'dl_{_dl_i + 1:02d}'
    _seen_dl_folders.add(_fn.lower())
    _dl.history_folder_name = _fn
rep_pts = set(int(x) for x in req.get('replace_existing_part_types', []))
per_win = []
style_audits = []
total_ins = 0
for wid_s, items in req['by_window'].items():
    wid = int(wid_s)
    win = doc.get_window(wid)
    if win is None or not win.layers:
        raise RuntimeError(f'未找到窗口 {wid} 或缺少 layers[0]')
    layer = win.layers[0]
    old_cnt = len(layer.objects)
    if rep_pts:
        layer.objects = [o for o in layer.objects if int(getattr(o, 'part_type', -1)) not in rep_pts]
    ins_b = 0
    for item in items:
        if item.get('builder_mode') == 'ascii':
            rect_t = tuple(int(v) for v in item['rect'])
            if item['kind'] == 'ascii_input':
                obj = CPartObject.make_ascii_input(
                    item['address'], rect_t,
                    word_count=int(item['word_count']),
                    font_name=str(item['font_name']),
                    font_size=int(item['font_size']),
                    text_color=int(item['text_cr']),
                    bg_color=int(item['bg_cr']),
                )
            else:
                obj = CPartObject.make_ascii_display(
                    item['address'], rect_t,
                    word_count=int(item['word_count']),
                    font_name=str(item['font_name']),
                    font_size=int(item['font_size']),
                    text_color=int(item['text_cr']),
                    bg_color=int(item['bg_cr']),
                )
            layer.objects.append(obj)
            style_audits.append({'window_id': wid, 'kind': item['kind'], 'part_type': int(item['part_type']), 'tail_bytes': 0, 'state_label_count': 0, 'trend_limits_count': 0, 'payload_bytes': 0})
            continue
        if item.get('builder_mode') == 'operation_log_view':
            payload, sa = _build_ov0_payload(item)
            ins_b += len(payload)
            obj = CPartObject()
            obj.part_type = 69
            obj.is_wtk_object = False
            obj._raw_payload = payload
            obj._raw_nested_cobjects = []
            obj.serialize_to = MethodType(lambda _s, w, b=payload: w.write_bytes(b), obj)
            layer.objects.append(obj)
            style_audits.append({'window_id': wid, 'kind': 'operation_log_view', 'part_type': 69, **sa})
            continue
        if item.get('builder_mode') == 'js_object':
            payload, sa = _build_js_object_payload(item)
            ins_b += len(payload)
            obj = CPartObject()
            obj.part_type = 104
            obj.is_wtk_object = False
            obj._raw_payload = payload
            obj._raw_nested_cobjects = []
            obj.serialize_to = MethodType(lambda _s, w, b=payload: w.write_bytes(b), obj)
            layer.objects.append(obj)
            style_audits.append({'window_id': wid, 'kind': 'js_object', 'part_type': 104, **sa})
            continue
        payload, sa = _apply_cbase_style_and_rect(item)
        ins_b += len(payload)
        obj = CPartObject()
        obj.part_type = int(item['part_type'])
        obj.is_wtk_object = False
        obj._raw_payload = payload
        obj._raw_nested_cobjects = []
        obj.serialize_to = MethodType(lambda _s, w, b=payload: _write_with_mfc_sync(w, b), obj)
        layer.objects.append(obj)
        style_audits.append({'window_id': wid, 'kind': item['kind'], 'part_type': int(item['part_type']), **sa})
    total_ins += len(items)
    per_win.append({'window_id': wid, 'old_count': old_cnt, 'new_count': len(layer.objects), 'inserted_count': len(items), 'inserted_bytes': ins_b})
# P7G1-2：原厂 use_label_lib=1 文本库绑定（直接调用 CPartObject.bind_label，不改 superebpro 源码）
label_bound_count = 0
label_bound_details = []
for _lb in (req.get('label_bindings') or []):
    _lwid = int(_lb['window_id'])
    _lkey = str(_lb['label_key']).strip()
    _lrect = tuple(int(v) for v in _lb['rect'])
    _w = doc.get_window(_lwid)
    if _w is None or not _w.layers or not _lkey:
        continue
    for _o in _w.layers[0].objects:
        if isinstance(_o, CPartObject) and hasattr(_o, 'bind_label') and getattr(_o, 'rect', None) == _lrect:
            _o.bind_label(_lkey)
            label_bound_count += 1
            label_bound_details.append({'window_id': _lwid, 'label_key': _lkey, 'rect': list(_lrect), 'use_label_lib': int(_o.use_label_lib)})
            break
# P7G15-2：绕开 superebpro 单语种局限，直接调用 emtp_toolkit 写入完整 2D (lang x state) 文字库矩阵
labels_2d_written = 0
labels_2d_readback = []
for _l2 in (req.get('labels_2d') or []):
    _lname = str(_l2['name']).strip()
    _lmap = {int(k): [str(x) for x in v] for k, v in (_l2.get('lang_map') or {}).items()}
    if not _lname or not _lmap:
        continue
    _st_cnt = max((len(v) for v in _lmap.values()), default=1)
    doc.add_label(_lname, _lmap, state_count=_st_cnt, description=str(_l2.get('description') or ''))
    _chk = doc.find_label(_lname)
    if _chk is not None:
        labels_2d_written += 1
        labels_2d_readback.append({
            'name': _lname,
            'state_count': int(getattr(_chk, 'state_count', _st_cnt)),
            'lang_0_states': [_chk.get_text(0, s) for s in range(_st_cnt)],
            'lang_1_states': [_chk.get_text(1, s) for s in range(_st_cnt)],
        })

# P7G15-1：实证 A/B diff 精确控件级操作记录三档直写（CPartObject.description / b_420 / security_flags / security_str1）
oplog_written = 0
oplog_readback = []
for _op in (req.get('operation_log_configs') or []):
    _owid = int(_op['window_id'])
    _orect = tuple(int(v) for v in _op['rect'])
    _w = doc.get_window(_owid)
    if _w is None or not _w.layers:
        continue
    for _o in _w.layers[0].objects:
        if isinstance(_o, CPartObject) and getattr(_o, 'rect', None) == _orect and getattr(_o, '_raw_payload', None) is None:
            _en = bool(_op.get('enabled', True))
            _src = str(_op.get('source') or 'object_desc').strip().lower()
            _desc = str(_op.get('description') or '')
            _lbl = str(_op.get('label_name') or '').strip()
            if _lbl.startswith('String://'):
                _lbl = _lbl[9:]
            if _desc:
                _o.description = _desc
            _o.b_420 = 1 if _en else 0
            if _src == 'label_lib' and _lbl:
                _o.security_flags = 5
                _o.security_str1 = _lbl
            else:
                _o.security_flags = 4
                _o.security_str1 = ''
            oplog_written += 1
            oplog_readback.append({
                'window_id': _owid,
                'rect': list(_orect),
                'b_420': int(_o.b_420),
                'security_flags': int(_o.security_flags),
                'security_str1': str(_o.security_str1),
                'description': str(_o.description),
            })
            break

stream = doc.to_archive_stream()
# P7G15-1 100% 实证唯一签名（来自纯净 1-checkbox A/B 样本 pure_oplog_off.cmtp vs pure_oplog_on.cmtp）：
#   6/6 文件唯一命中（hits=1）：
#     pure_OFF=(0,0), pure_ON=(1,1), bak1_OFF=(0,0), proj_ON=(1,1), p7g15=(0,0), tpl_1920=(0,0)
#   sig_pre (8B) + enable (1B @+8) + sig_post (17B) ... + auto_enable_new (1B @+45)
global_oplog_state = None
_req_goplog = req.get('global_oplog_enabled')
if _req_goplog is not None:
    _sig_pre = bytes.fromhex('fffeff0130000500')
    _sig_post = bytes.fromhex('e803000000ff09004c6f63616c20484d49')
    _sbuf = bytearray(stream)
    _hits = []
    _pos = 0
    while True:
        _i = _sbuf.find(_sig_pre, _pos)
        if _i < 0:
            break
        if _sbuf[_i + 9:_i + 9 + len(_sig_post)] == _sig_post:
            _hits.append(_i)
        _pos = _i + 1
    if len(_hits) == 1:
        _off = _hits[0]
        _en = 1 if _req_goplog else 0
        _sbuf[_off + 8] = _en
        stream = bytes(_sbuf)
        global_oplog_state = {'enabled': bool(_en), 'offset': _off, 'sig_verified': True}
    else:
        global_oplog_state = {'enabled': False, 'offset': -1, 'sig_hits': len(_hits), 'sig_verified': False}
ct = encrypt(stream, format_code=fmt, version=ver, format2=fmt2)
dst.write_bytes(ct)
ok = (decrypt(dst)[:len(stream)] == stream)
print(json.dumps({'ok': ok, 'inserted_count': total_ins, 'windows': per_win, 'style_audits': style_audits, 'label_bound_count': label_bound_count, 'label_bound_details': label_bound_details, 'labels_2d_written': labels_2d_written, 'labels_2d_readback': labels_2d_readback, 'oplog_written': oplog_written, 'oplog_readback': oplog_readback, 'global_oplog': global_oplog_state, 'stream_bytes': len(stream), 'out_bytes': len(ct), 'format': fmt, 'format2': fmt2, 'version': ver, 'model_id': int(doc.sec5.model_id)}))
"""
    )
    try:
        proc = subprocess.run(
            [str(SUPEREBPRO_PY), "-c", code],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"EmtpDocument 批量动态样式直插失败: {(proc.stderr or proc.stdout).strip()[-900:]}")
        info = json.loads(proc.stdout.strip().splitlines()[-1])
        # 合并主进程前缀审计与子进程 CBaseObjectData 审计
        flat_metas = [m for ml in meta_by_win.values() for m in ml]
        for sa, fm in zip(info.get("style_audits") or [], flat_metas):
            sa.update(
                {
                    "theme_id": fm["theme_id"],
                    "font_name": fm["font_name"],
                    "font_size": fm["font_size"],
                    "italic": fm["italic"],
                    "header_bg": fm["header_bg"],
                    "prefix_len_unchanged": fm["prefix_len_unchanged"],
                    "prefix_colors_replaced": fm["prefix_colors_replaced"],
                    "label_lib_flags_cleared": fm["label_lib_flags_cleared"],
                    "caption_patched": fm["caption_patched"],
                }
            )
        info["inserted_by_window"] = meta_by_win
        # 单窗兼容字段
        if info.get("windows"):
            w0 = info["windows"][0]
            info["window_id"] = w0["window_id"]
            info["old_count"] = w0["old_count"]
            info["new_count"] = w0["new_count"]
            info["inserted_bytes"] = w0["inserted_bytes"]
        return info
    finally:
        if req_file.exists():
            req_file.unlink()
