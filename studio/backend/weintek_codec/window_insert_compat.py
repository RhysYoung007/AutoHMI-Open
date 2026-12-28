# -*- coding: utf-8 -*-
"""Clean-Room EXP-RE-01 空槽新增窗口兼容层（修复 pt=45 跨版本偏移错位与 CArchive 损坏问题）。

实证根因总结（对比 template_1920x1080.cmtp fmt2=493 与 锂电行业涂布机.cmtp fmt2=492）：
  1. 空槽（present=0）在 Section 9 中占 4 字节 0x00000000；Section 10（256×u32）全为 0，
     不存在全局窗口计数位图。
  2. 早期 R5 克隆窗口报“文件已损坏”的原因：复用旧窗口内对象导致 MFC CArchive::m_pLoadArray
     类/对象索引表错位，或重复使用相同的 16B layer_guid。
  3. 早期 P3-3 开启 include_bg_object=True（插入 pt=45 背景对象）报“文件已损坏”的真正原因：
     `window_slots._patch_pt45_dims_and_color()` 硬编码了 `rect_off = base + 234` 与 `bg_off = base + 250`；
     但实测字节 diff 表明：
       - format2=492（涂布机 W14，380B）：x2=w-1 在 base+242、y2=h-1 在 base+246、bg_color 在 base+250；
       - format2=493（模板 W10，574B）：因前部新增 2B，x2=w-1 在 base+244、y2=h-1 在 base+248、
         bg_color 在 base+252（且尾部多出 194B 的 24 项索引表）。
     硬编码 base+234 直接写穿相邻 CArchive 字段，导致 EBPro 反序列化崩溃报损坏。
"""
from __future__ import annotations

import struct
import uuid
from typing import Sequence

from .carchive import CArchiveError, Writer
from .window_slots import ProjectLayout, parse_project_layout


def locate_pt45_rect_offset(pt45: bytes, expected_w: int, expected_h: int) -> int | None:
    """在原生 pt=45 字节块中动态定位 (0, 0, expected_w-1, expected_h-1) 矩形偏移（兼容 fmt2=492/493/495）。"""
    if expected_w < 16 or expected_h < 16:
        return None
    target = struct.pack("<4I", 0, 0, expected_w - 1, expected_h - 1)
    idx = pt45.find(target)
    if idx >= 0:
        return idx
    # 回退：在常见区间 200..280 搜索 (0, 0, x2, y2)
    for off in range(200, min(len(pt45) - 16, 280)):
        x1, y1, x2, y2 = struct.unpack_from("<4I", pt45, off)
        if x1 == 0 and y1 == 0 and 15 <= x2 <= 8191 and 15 <= y2 <= 8191:
            return off
    return None


def patch_pt45_safe(
    pt45: bytes,
    src_w: int,
    src_h: int,
    dst_w: int,
    dst_h: int,
    *,
    bg_color: int | None = None,
) -> bytes:
    """安全修补原生 pt=45 的宽高与背景色（动态定位偏移，严禁硬编码 base+234）。"""
    rect_off = locate_pt45_rect_offset(pt45, src_w, src_h)
    if rect_off is None or rect_off + 20 > len(pt45):
        raise CArchiveError(f"无法在 pt=45 ({len(pt45)}B) 中安全定位矩形偏移 (src={src_w}x{src_h})")
    buf = bytearray(pt45)
    struct.pack_into("<4I", buf, rect_off, 0, 0, max(0, int(dst_w) - 1), max(0, int(dst_h) - 1))
    if bg_color is not None:
        bg_off = rect_off + 16
        c = int(bg_color) & 0x00FFFFFF
        buf[bg_off] = 0x00
        buf[bg_off + 1] = (c >> 16) & 0xFF
        buf[bg_off + 2] = (c >> 8) & 0xFF
        buf[bg_off + 3] = c & 0xFF
    return bytes(buf)


def extract_native_pt45_safe(layout: ProjectLayout) -> tuple[bytes, int, int] | None:
    """从同工程现有业务窗中提取同版本原生 pt=45 对象及其源尺寸 (raw_bytes, width, height)。"""
    candidates = sorted(
        layout.business_window_ids,
        key=lambda wid: (0 if layout.windows[wid].widget_count == 1 else 1, wid),
    )
    for wid in candidates:
        win = layout.windows[wid]
        if win.widget_count != 1:
            continue
        raw = win.raw_bytes
        pos = raw.find(b"\x01\x80\x2d")
        if pos >= 0 and len(raw) - pos >= 300:
            pt45 = raw[pos:]
            if locate_pt45_rect_offset(pt45, win.width, win.height) is not None:
                return pt45, win.width, win.height
    return None


def insert_window_slot_compat(
    stream: bytes,
    slot_id: int,
    title: str,
    width: int | None = None,
    height: int | None = None,
    *,
    archive_version: int = 492,
    layer_name: str | None = None,
    underlay_slots: Sequence[int] = (),
    bg_color: int = 0x00F5F7FA,
    include_bg_object: bool = False,
    is_cmt_model: bool = True,
) -> bytes:
    """Clean-Room 空槽新增窗口（自动适配图层名，安全修补同版本 pt=45 背景对象）。"""
    layout = parse_project_layout(stream, archive_version=archive_version, is_cmt_model=is_cmt_model)
    sid = int(slot_id)
    if sid in layout.windows:
        raise CArchiveError(f"窗口槽 {sid} 已被占用 ({layout.windows[sid].title!r})")
    if sid not in layout.empty_slot_offsets:
        raise CArchiveError(f"未在空槽偏移表中找到槽位 {sid}")
    off = layout.empty_slot_offsets[sid]
    if stream[off : off + 4] != b"\x00\x00\x00\x00":
        raise CArchiveError(f"槽位 {sid} 偏移 0x{off:X} 并非空槽标记 00000000")

    w = int(width if width is not None else layout.screen_w)
    h = int(height if height is not None else layout.screen_h)
    if layer_name is None:
        # 自动复用同工程第一个业务窗的图层名（如 "Layer 1" 或 "阶层 1"）
        first_biz = layout.windows[layout.business_window_ids[0]] if layout.business_window_ids else None
        layer_name = (first_biz.layer_name if first_biz and first_biz.layer_name else "Layer 1")

    u = [int(x) & 0xFFFF for x in underlay_slots[:4]]
    u.extend([0] * (5 - len(u)))

    wr = Writer(archive_version=archive_version)
    wr.write_u32(1)
    wr.write_cstring(str(title))
    wr.write_u32(w)
    wr.write_u32(h)
    for v in u:
        wr.write_u16(v)
    wr.write_u32(1)
    wr.write_u16(0)
    wr.write_guid(uuid.uuid4().bytes_le)
    wr.write_std_wstring(str(layer_name))

    if include_bg_object:
        extracted = extract_native_pt45_safe(layout)
        if extracted is None:
            raise CArchiveError("同工程中未找到可安全提取的同版本原生 pt=45 背景对象")
        pt45_raw, src_w, src_h = extracted
        patched = patch_pt45_safe(pt45_raw, src_w, src_h, w, h, bg_color=bg_color)
        wr.write_u32(1)
        wr.write_bytes(patched)
    else:
        wr.write_u32(0)

    rec = wr.to_bytes()
    new_stream = stream[:off] + rec + stream[off + 4 :]

    # 回读自证
    verify = parse_project_layout(new_stream, archive_version=archive_version, is_cmt_model=is_cmt_model)
    if sid not in verify.windows or verify.windows[sid].title != title:
        raise CArchiveError(f"插入窗口 {sid} ({title!r}) 后回读校验失败")
    if len(verify.business_window_ids) != len(layout.business_window_ids) + 1:
        raise CArchiveError("插入窗口后业务窗口数量未精确 +1")
    return new_stream


def _encode_cstr_w(text: str) -> bytes:
    enc = text.encode("utf-16-le")
    n_chars = len(enc) // 2
    if n_chars < 0xFF:
        return b"\xff\xfe\xff" + bytes([n_chars]) + enc
    if n_chars <= 0xFFFF:
        return b"\xff\xfe\xff\xff" + struct.pack("<H", n_chars) + enc
    raise CArchiveError(f"CStringW 超长: {n_chars}")


def _read_cstr_w_span(buf: bytes, pos: int) -> tuple[str, int] | None:
    if pos + 4 > len(buf) or buf[pos : pos + 3] != b"\xff\xfe\xff":
        return None
    n = buf[pos + 3]
    cur = pos + 4
    if n == 0xFF:
        if cur + 2 > len(buf):
            return None
        n = struct.unpack_from("<H", buf, cur)[0]
        cur += 2
    end = cur + n * 2
    if end > len(buf):
        return None
    try:
        return buf[cur:end].decode("utf-16-le"), end
    except UnicodeDecodeError:
        return None


def _extract_proto_addr_span(chunk: bytes) -> tuple[str, int, int, str] | None:
    """在 CPartObject 字节块中定位 (ext_device_name, addr_start, addr_end, addr_text)。"""
    pos = 12
    limit = min(len(chunk) - 6, 180)
    slots: list[tuple[str, int]] = []
    while pos < limit and len(slots) < 3:
        idx = chunk.find(b"\xff\xfe\xff", pos, limit)
        if idx < 0:
            break
        if idx < 18 and chunk[idx + 3] == 0:
            pos = idx + 4
            continue
        sp = _read_cstr_w_span(chunk, idx)
        if sp is None:
            pos = idx + 3
            continue
        slots.append((sp[0].strip(), sp[1]))
        pos = sp[1]
    if len(slots) < 2:
        return None
    ext_dev = next((d for d, _ in slots if d and d.lower() != "local hmi"), "")
    if not ext_dev:
        return None
    rt_off = slots[-1][1] + 20
    if rt_off + 7 >= len(chunk):
        return None
    addr_idx = chunk.find(b"\xff\xfe\xff", rt_off + 1, min(len(chunk) - 4, rt_off + 16))
    if addr_idx < 0:
        return None
    asp = _read_cstr_w_span(chunk, addr_idx)
    if asp is None or not asp[0].strip():
        return None
    return ext_dev, addr_idx, asp[1], asp[0].strip()


def extract_plc_widget_prototypes(
    layout: ProjectLayout,
) -> dict[str, tuple[bytes, int, int, int]]:
    """从种子工程业务窗中提取真实外部 PLC 控件母本：{kind_key: (raw_bytes, pt, win_w, win_h)}。

    实证（Inovance 627 AutoShop标签通讯测试.cmtp / Siemens 535 PLC_10 EBProject1.cmtp）：
      - 控件绑定采用变长 UTF-16LE CStringW 标签名（无独立 tag_id 整数索引），
        替换 CStringW 后其后字段统一按 delta_bytes 平移；
      - 主坐标 CRect 为 <4i x1,y1,x2,y2>，并存在若干 <2i x1,y1> 辅助锚点需同步更新。
    """
    from .archive_patcher import _locate_rect_offset, _scan_win_markers

    protos: dict[str, tuple[bytes, int, int, int]] = {}
    for wid in layout.business_window_ids:
        win = layout.windows[wid]
        raw = win.raw_bytes
        markers = _scan_win_markers(raw)
        for i, (off, pt) in enumerate(markers):
            if pt not in (23, 29):
                continue
            end = markers[i + 1][0] if i + 1 < len(markers) else len(raw)
            chunk = raw[off:end]
            if _extract_proto_addr_span(chunk) is None:
                continue
            if _locate_rect_offset(chunk, win.width, win.height, pt) is None:
                continue
            key = "bit" if pt == 23 else "word"
            if key not in protos:
                protos[key] = (chunk, pt, win.width, win.height)
            if "bit" in protos and "word" in protos:
                return protos
    return protos


def clone_plc_widget_bytes(
    proto_raw: bytes,
    pt: int,
    src_w: int,
    src_h: int,
    new_tag: str,
    dst_rect: Sequence[int],
    seq_id: int,
) -> bytes:
    """克隆外部 PLC 控件母本：变长替换符号标签 CStringW，并同步更新 CRect 与 (x1,y1) 锚点。"""
    from .archive_patcher import _locate_rect_offset

    # 1. 在替换 CStringW 前先定位原始 rect 与 (x1,y1) 辅助锚点偏移
    orig_roff = _locate_rect_offset(proto_raw, src_w, src_h, pt)
    if orig_roff is None or orig_roff + 16 > len(proto_raw):
        raise CArchiveError(f"母本控件 (pt={pt}) 未定位到合法 CRect 偏移")
    old_x1, old_y1, _, _ = struct.unpack_from("<4i", proto_raw, orig_roff)
    old_xy = struct.pack("<2i", old_x1, old_y1)
    xy_offsets: list[int] = []
    pos = orig_roff
    while pos + 8 <= len(proto_raw):
        hit = proto_raw.find(old_xy, pos)
        if hit < 0:
            break
        xy_offsets.append(hit)
        pos = hit + 4

    # 2. 定位并变长替换符号标签 CStringW
    info = _extract_proto_addr_span(proto_raw)
    if info is None:
        raise CArchiveError(f"母本控件 (pt={pt}) 未找到外部 PLC 符号地址槽")
    _, a_start, a_end, _ = info
    new_cstr = _encode_cstr_w(new_tag)
    delta = len(new_cstr) - (a_end - a_start)
    buf = bytearray(proto_raw[:a_start] + new_cstr + proto_raw[a_end:])

    # 3. 更新主 CRect <4i> 与所有匹配的原 (x1,y1) 辅助锚点（按 delta 平移）
    nx1, ny1, nx2, ny2 = [int(v) for v in dst_rect[:4]]
    new_roff = orig_roff + (delta if orig_roff >= a_end else 0)
    struct.pack_into("<4i", buf, new_roff, nx1, ny1, nx2, ny2)
    for xyo in xy_offsets:
        shifted = xyo + (delta if xyo >= a_end else 0)
        if shifted != new_roff and shifted + 8 <= len(buf):
            struct.pack_into("<2i", buf, shifted, nx1, ny1)

    # 4. 更新控件内部序号（位于 rect 前 30B 处，Inovance 627 实证 off=331 vs roff=361）
    if pt == 23 and new_roff >= 32:
        seq_off = new_roff - 30
        if 0 <= buf[seq_off] <= 64 and buf[seq_off + 1 : seq_off + 4] == b"\x00\x00\x00":
            buf[seq_off] = int(seq_id) & 0xFF

    return bytes(buf)


def insert_window_with_plc_widgets(
    stream: bytes,
    slot_id: int,
    title: str,
    widget_specs: Sequence[dict],
    *,
    width: int | None = None,
    height: int | None = None,
    archive_version: int = 492,
    layer_name: str | None = None,
    underlay_slots: Sequence[int] = (),
    bg_color: int = 0x00F5F7FA,
    is_cmt_model: bool = True,
) -> bytes:
    """在空槽新增真实业务窗口（如 W20）并注入克隆改写后的外部 PLC 符号控件。

    widget_specs 元素格式：{"tag": str, "is_bit": bool, "rect": [x1, y1, x2, y2]}
    """
    layout = parse_project_layout(stream, archive_version=archive_version, is_cmt_model=is_cmt_model)
    sid = int(slot_id)
    if sid in layout.windows:
        raise CArchiveError(f"窗口槽 {sid} 已被占用 ({layout.windows[sid].title!r})")
    if sid not in layout.empty_slot_offsets:
        raise CArchiveError(f"未在空槽偏移表中找到槽位 {sid}")
    off = layout.empty_slot_offsets[sid]
    if stream[off : off + 4] != b"\x00\x00\x00\x00":
        raise CArchiveError(f"槽位 {sid} 偏移 0x{off:X} 并非空槽标记 00000000")

    protos = extract_plc_widget_prototypes(layout)
    if not protos:
        raise CArchiveError("种子工程中未找到可克隆的外部 PLC 位/字控件母本 (pt=23/29)")

    w = int(width if width is not None else layout.screen_w)
    h = int(height if height is not None else layout.screen_h)
    if layer_name is None:
        first_biz = layout.windows[layout.business_window_ids[0]] if layout.business_window_ids else None
        layer_name = (first_biz.layer_name if first_biz and first_biz.layer_name else "Layer 1")

    u = [int(x) & 0xFFFF for x in underlay_slots[:4]]
    u.extend([0] * (5 - len(u)))

    extracted_bg = extract_native_pt45_safe(layout)
    if extracted_bg is None:
        # 从含多个控件的业务窗首段动态定位原生 pt=45 与紧邻下一任意控件边界
        from .archive_patcher import _scan_win_markers

        for bwid in layout.business_window_ids:
            braw = layout.windows[bwid].raw_bytes
            win_markers = _scan_win_markers(braw)
            p45_idx = next((i for i, (_, mpt) in enumerate(win_markers) if mpt == 45), -1)
            if p45_idx >= 0:
                p45 = win_markers[p45_idx][0]
                end_p45 = win_markers[p45_idx + 1][0] if p45_idx + 1 < len(win_markers) else len(braw)
                cand = braw[p45:end_p45]
                if locate_pt45_rect_offset(cand, layout.windows[bwid].width, layout.windows[bwid].height) is not None:
                    extracted_bg = (cand, layout.windows[bwid].width, layout.windows[bwid].height)
                    break

    cloned_chunks: list[bytes] = []
    if extracted_bg is not None:
        pt45_raw, bg_w, bg_h = extracted_bg
        cloned_chunks.append(patch_pt45_safe(pt45_raw, bg_w, bg_h, w, h, bg_color=bg_color))

    for seq_i, spec in enumerate(widget_specs, start=1):
        want_key = "bit" if spec.get("is_bit", True) else "word"
        proto = protos.get(want_key) or next(iter(protos.values()))
        p_raw, p_pt, p_w, p_h = proto
        cloned_chunks.append(
            clone_plc_widget_bytes(
                p_raw,
                p_pt,
                p_w,
                p_h,
                str(spec["tag"]),
                spec["rect"],
                seq_i,
            )
        )

    wr = Writer(archive_version=archive_version)
    wr.write_u32(1)
    wr.write_cstring(str(title))
    wr.write_u32(w)
    wr.write_u32(h)
    for v in u:
        wr.write_u16(v)
    wr.write_u32(1)
    wr.write_u16(0)
    wr.write_guid(uuid.uuid4().bytes_le)
    wr.write_std_wstring(str(layer_name))
    wr.write_u32(len(cloned_chunks))
    for ch in cloned_chunks:
        wr.write_bytes(ch)

    rec = wr.to_bytes()
    new_stream = stream[:off] + rec + stream[off + 4 :]

    verify = parse_project_layout(new_stream, archive_version=archive_version, is_cmt_model=is_cmt_model)
    if sid not in verify.windows or verify.windows[sid].title != title:
        raise CArchiveError(f"插入窗口 {sid} ({title!r}) 后回读校验失败")
    if len(verify.business_window_ids) != len(layout.business_window_ids) + 1:
        raise CArchiveError("插入窗口后业务窗口数量未精确 +1")
    return new_stream


__all__ = [
    "clone_plc_widget_bytes",
    "extract_native_pt45_safe",
    "extract_plc_widget_prototypes",
    "insert_window_slot_compat",
    "insert_window_with_plc_widgets",
    "locate_pt45_rect_offset",
    "patch_pt45_safe",
]
