# -*- coding: utf-8 -*-
"""Clean-Room Section 1..11 与 2000 窗口槽精确解析与空槽新增窗口模块。

原理参考：Apache-2.0 许可公开文档（langsisi/ebpro_hmi_mcp）。
零依赖 superebpro-mcp-main；不修改任何原件，纯字节流变换。

EXP-RE-01 实证结论（EBPro 6.10.02.497 真机编译 errors=0 验证）：
  - 空槽（present=0）在 Section 9 占 4 字节 0x00000000；
  - Section 10（256×u32）在模板与实机涂布机样本中均为全 0，无额外窗口计数位图；
  - R5 早期"克隆窗口报文件损坏"的真正根因是复用旧窗口内对象/MFC 类表索引或重复层 GUID；
  - 写入干净空窗口记录（present=1 + CStringW title + w/h + 5×u16 attrs + layer_count=1
    + fresh uuid4 layer_guid + std::wstring layer_name + obj_count=0）即可被 EBPro 零错打开与编译。
"""
from __future__ import annotations

import struct
import uuid
from dataclasses import dataclass, field
from typing import Any, Sequence

from .carchive import CArchiveError, Reader, Writer

MAGIC_112233 = 112233
WINDOW_AUX_TABLE_LEN = 256
SYSTEM_CORE_IDS = range(3, 10)   # 3..9
SYSTEM_EXT_IDS = range(50, 100)  # 50..99


@dataclass
class WindowSlotInfo:
    index: int
    present: int
    start_offset: int
    end_offset: int
    title: str = ""
    width: int = 0
    height: int = 0
    bg_color: int = 0
    fill_enabled: bool = False
    underlay_slots: list[int] = field(default_factory=list)
    layer_count: int = 0
    layer_name: str = ""
    layer_guid: bytes = b""
    widget_count: int = 0
    attrs: tuple[int, int, int, int, int] = (0, 0, 0, 0, 0)
    raw_bytes: bytes = b""

    @property
    def is_system(self) -> bool:
        return (self.index in SYSTEM_CORE_IDS) or (self.index in SYSTEM_EXT_IDS)

    @property
    def is_business(self) -> bool:
        return (10 <= self.index <= 49) or (self.index >= 100)


@dataclass
class ProjectLayout:
    archive_version: int
    win_slots: int
    screen_w: int
    screen_h: int
    model_id: int
    startup_win: int
    sec9_start: int
    sec9_end: int
    sec10_start: int
    sec10_end: int
    sec11_start: int
    project_title: str
    windows: dict[int, WindowSlotInfo] = field(default_factory=dict)
    business_window_ids: list[int] = field(default_factory=list)
    system_window_ids: list[int] = field(default_factory=list)
    empty_slot_offsets: dict[int, int] = field(default_factory=dict)


def _skip_sections_1_to_8(ar: Reader) -> tuple[int, int, int, int, int]:
    """顺序跳过 Section 1..8，返回 (win_slots, screen_w, screen_h, model_id, startup_win)。"""
    aver = ar.archive_version
    # Section 1
    if aver >= 0xDF:
        ar.read_u16()
    win_slots = ar.read_u32() if aver >= 0xD8 else 2000
    if aver >= 0x7C:
        ar.read_u32()
        screen_w = ar.read_u16()
        screen_h = ar.read_u16()
    else:
        screen_w = screen_h = 0
    if aver >= 0x1C9:
        ar.read_u32()
    if aver >= 0x87:
        ar.read_u32()
    # Section 2
    if aver >= 0x80:
        ar.read_u16()
        has_entry = ar.read_u32()
        if has_entry != 0:
            # 实证：含 ProjectLib 条目时每项为 <u16><u16><u16 name_len><name><u32><u16>
            if has_entry > 256:
                raise CArchiveError(f"Section 2 条目数异常: {has_entry} (0x{ar.pos - 4:X})")
            for _ in range(has_entry):
                ar.read_u16()
                ar.read_u16()
                name_len = ar.read_u16()
                ar.read_bytes(name_len)
                ar.read_u32()
                ar.read_u16()
    # Section 3
    startup_win = ar.read_u16()
    if aver >= 0xDD:
        ar.read_u8()
    for _ in range(12):
        ar.read_u16()
    magic = ar.read_u32()
    if magic != MAGIC_112233:
        raise CArchiveError(f"Section 3 magic 异常: 期望 {MAGIC_112233}, 实际 {magic}")
    for _ in range(10):
        ar.read_u16()
    ar.read_u32()
    ar.read_u16()
    # Section 4
    if aver >= 0xBD:
        ar.read_byte_vec()
    # Section 5
    ar.read_u16()
    ar.read_u32()
    model_id = ar.read_u16()
    for _ in range(6):
        ar.read_u16()
    for _ in range(12):
        ar.read_u32()
    for _ in range(12):
        ar.read_u16()
    ar.read_u16()
    ar.read_u32()
    for _ in range(20):
        ar.read_u16()
    ar.read_u16()
    ar.read_u32()
    ar.read_bytes(6)
    if (0x1A2 <= aver < 0x1AF) or (0x1B2 <= aver < 0x1C3) or (aver >= 0x1C4):
        ar.read_u8()
    ar.read_bytes(3)
    if aver >= 0x1B1:
        ar.read_u8()
        ar.read_byte_vec()
    ar.read_u8()
    if aver >= 0x16:
        ar.read_u8()
    ar.read_u32()
    # Section 6: raw image store
    if aver >= 0x38:
        ar.read_u32()
        img_cnt = ar.read_u32()
        for _ in range(img_cnt):
            if ar.read_u8() != 0:
                ar.read_guid()
                ar.read_byte_vec()
    # Section 7: two pic group libraries
    if aver >= 0x38:
        id_to_type: dict[int, str] = {}
        for _ in range(2):
            lib_ver = ar.read_u16()
            ar.read_u16()
            ar.read_std_wstring()
            gcnt = ar.read_u32()
            for _ in range(gcnt):
                _skip_wtk_poly_header(ar, id_to_type)
                ar.read_std_wstring()
                scnt = ar.read_u32()
                for _ in range(scnt):
                    stype = _skip_wtk_poly_header(ar, id_to_type)
                    if stype == "class BitmapPicture":
                        ar.read_u16()
                        ar.read_guid()
                        ar.read_u32()
                        ar.read_u32()
                        ar.read_u32()
                    else:
                        # 遇到非位图矢量图组（如 class ShapePicture），仅做安全边界定位至 Section 9 起点（严禁猜造内部字段）
                        if stype == "class ShapePicture":
                            return win_slots, screen_w, screen_h, model_id, startup_win, True
                        raise CArchiveError(f"暂不支持内嵌矢量图组状态: {stype!r} @0x{ar.pos:X}")
                ar.read_guid()
            if lib_ver >= 4:
                ar.read_std_wstring()
            ar.read_u16()
            bcnt = ar.read_u32()
            for _ in range(bcnt):
                if ar.read_u8() != 0:
                    ar.read_std_wstring()
                    ar.read_std_wstring()
    # Section 8: sound library
    if aver >= 0x5C:
        ar.read_u16()
        scnt = ar.read_u32()
        for _ in range(scnt):
            ar.read_u16()
            ar.read_std_wstring()
            ar.read_byte_vec()
            ar.read_guid()
        ar.read_u16()
        pcnt = ar.read_u32()
        for _ in range(pcnt):
            ar.read_std_wstring()
    return win_slots, screen_w, screen_h, model_id, startup_win, False


def _skip_wtk_poly_header(ar: Reader, id_to_type: dict[int, str]) -> str:
    tag = ar.read_u16()
    ar.read_u16()
    if tag == 0:
        return ""
    if tag == 1:
        n = ar.read_u16()
        tname = ar.read_bytes(n).decode("ascii")
        aid = ar.read_u16()
        id_to_type[aid] = tname
        return tname
    if tag not in id_to_type:
        raise CArchiveError(f"未知 wtk RTTI tag 0x{tag:04X} @0x{ar.pos - 4:X}")
    return id_to_type[tag]


def _is_printable_text(s: str) -> bool:
    return all(ch.isprintable() and not (0xE000 <= ord(ch) <= 0xF8FF) for ch in s)


def _try_parse_window_header(stream: bytes, pos: int) -> dict[str, Any] | None:
    """尝试在 pos 解析一个 present=1 的窗口槽头部（不消费对象体）。"""
    if pos + 28 > len(stream):
        return None
    if stream[pos : pos + 7] != b"\x01\x00\x00\x00\xff\xfe\xff":
        return None
    tlen = stream[pos + 7]
    if not (1 <= tlen <= 64):
        return None
    cur = pos + 8 + tlen * 2
    if cur + 42 > len(stream):
        return None
    try:
        title = stream[pos + 8 : cur].decode("utf-16-le")
    except UnicodeDecodeError:
        return None
    if not _is_printable_text(title):
        return None
    width, height = struct.unpack_from("<II", stream, cur)
    if not (16 <= width <= 8192 and 16 <= height <= 8192):
        return None
    attrs = struct.unpack_from("<5H", stream, cur + 8)
    layer_count = struct.unpack_from("<I", stream, cur + 18)[0]
    if not (1 <= layer_count <= 16):
        return None
    l_off = cur + 22
    layer_flags = struct.unpack_from("<H", stream, l_off)[0]
    if layer_flags > 0x0F:
        return None
    layer_guid = stream[l_off + 2 : l_off + 18]
    nlen = struct.unpack_from("<H", stream, l_off + 18)[0]
    if not (1 <= nlen <= 64) or l_off + 20 + nlen + 4 > len(stream):
        return None
    try:
        layer_name = stream[l_off + 20 : l_off + 20 + nlen].decode("utf-8")
    except UnicodeDecodeError:
        return None
    if not _is_printable_text(layer_name):
        return None
    widget_count = struct.unpack_from("<I", stream, l_off + 20 + nlen)[0]
    if widget_count > 5000:
        return None
    return {
        "offset": pos,
        "title": title,
        "width": int(width),
        "height": int(height),
        "attrs": tuple(int(x) for x in attrs),
        "layer_count": int(layer_count),
        "layer_name": layer_name,
        "layer_guid": layer_guid,
        "widget_count": int(widget_count),
        "header_end": l_off + 24 + nlen,
    }


def _scan_window_headers(stream: bytes, start: int, end: int) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    pos = start
    while pos < end:
        idx = stream.find(b"\x01\x00\x00\x00\xff\xfe\xff", pos, end)
        if idx < 0:
            break
        hdr = _try_parse_window_header(stream, idx)
        if hdr is not None:
            hits.append(hdr)
            pos = hdr["header_end"]
        else:
            pos = idx + 1
    return hits


def _locate_sec10_11(stream: bytes, search_from: int) -> tuple[int, int, int, str]:
    """定位 Section 10（256×u32 辅助表）与 Section 11 项目标题区。"""
    # Section 9 尾部为大量连续空槽（present=0），紧随 1024B Section 10 + 8B 头部 + CStringW 标题
    pos = search_from
    while pos < len(stream):
        z = stream.find(b"\x00" * 4000, pos)
        if z < 0:
            break
        ze = z
        while ze < len(stream) and stream[ze] == 0:
            ze += 1
        title_off = ze + 4
        if title_off + 4 <= len(stream) and stream[title_off : title_off + 3] == b"\xff\xfe\xff":
            tlen = stream[title_off + 3]
            if 1 <= tlen <= 64 and title_off + 4 + tlen * 2 <= len(stream):
                txt = stream[title_off + 4 : title_off + 4 + tlen * 2].decode("utf-16-le", errors="ignore")
                if txt and _is_printable_text(txt):
                    sec11_start = title_off - 8
                    sec10_end = sec11_start
                    sec10_start = sec10_end - WINDOW_AUX_TABLE_LEN * 4
                    return sec10_start, sec10_end, sec11_start, txt
        pos = ze + 1
    raise CArchiveError("未定位到 Section 10 / Section 11 边界")


def _count_leading_empty_slots_before(stream: bytes, limit_start: int, next_off: int, max_slots: int = 200) -> int:
    """从 next_off 向前按 4 字节步长统计紧邻的 0x00000000 空槽个数。"""
    cnt = 0
    cur = next_off
    while cnt < max_slots and cur - 4 >= limit_start and stream[cur - 4 : cur] == b"\x00\x00\x00\x00":
        cnt += 1
        cur -= 4
    return cnt


def parse_project_layout(
    stream: bytes,
    archive_version: int,
    *,
    is_cmt_model: bool = True,
) -> ProjectLayout:
    """解析 Section 1..11 布局与 2000 窗口槽映射，分离业务窗与系统窗。"""
    ar = Reader(stream, archive_version=archive_version)
    ar.is_cmt_model = is_cmt_model
    win_slots, screen_w, screen_h, model_id, startup_win, hit_shape_pic = _skip_sections_1_to_8(ar)
    sec9_start = ar.pos
    if hit_shape_pic:
        # 实证：含 class ShapePicture 的工程优先定位 Monitor Mode / Fast Selection / Common Window，
        # 若均未命中则从 ar.pos 直接扫描首个合法窗口头
        anchor_found = False
        for anchor_txt, back_bytes in (("Monitor Mode", 19), ("Fast Selection", 19), ("Common Window", 23)):
            enc = anchor_txt.encode("utf-16-le")
            sig = b"\xff\xfe\xff" + bytes([len(anchor_txt)]) + enc
            mm = stream.find(sig, ar.pos)
            if mm >= 32:
                sec9_start = max(ar.pos, mm - back_bytes + 4)
                anchor_found = True
                break
        if not anchor_found:
            sec9_start = ar.pos

    # 先全量扫描窗口头，再从最后一个真实窗口之后定位 Section 10/11（避免 45MB 大工程在中部空槽处截断）
    all_headers = _scan_window_headers(stream, sec9_start, len(stream))
    if not all_headers:
        raise CArchiveError("Section 9 中未发现任何窗口记录")

    last_hdr_end = all_headers[-1]["header_end"]
    try:
        sec10_start, sec10_end, sec11_start, project_title = _locate_sec10_11(stream, last_hdr_end)
        sec9_end = sec10_start
    except CArchiveError:
        # 500+ 窗大屏工程尾随空槽不足 4000B 时，优雅退回到流尾附近保证只读解析完整
        sec9_end = min(len(stream), last_hdr_end + 131072)
        sec10_start = sec10_end = sec11_start = sec9_end
        project_title = ""

    headers = [h for h in all_headers if h["offset"] < sec9_end]
    if not headers:
        raise CArchiveError("Section 9 中未发现任何窗口记录")

    # 若开头包含 slot 0/1/2（如 窗口_0 / 窗口_1），对齐到 Monitor Mode / Fast Selection (slot 3) 或 Common Window (slot 4)
    start_slot = 3
    for probe_i in range(min(5, len(headers))):
        t = headers[probe_i]["title"]
        if t in ("Monitor Mode", "Fast Selection"):
            headers = headers[probe_i:]
            start_slot = 3
            break
        if t == "Common Window":
            headers = headers[probe_i:]
            start_slot = 4
            break

    # 定位锚点：
    # - 槽 3..9 为 7 个核心系统窗（Monitor Mode .. Backup）
    # - 槽 50 为 Keypad 1（若存在）
    # - 槽 10..49 之间紧挨 Keypad 1 的空槽数量精确决定了最后一张业务窗槽号
    windows: dict[int, WindowSlotInfo] = {}
    empty_slot_offsets: dict[int, int] = {}

    kp1_pos = next((i for i, h in enumerate(headers) if h["title"].startswith("Keypad 1")), None)
    if kp1_pos is not None:
        core_and_biz = headers[:kp1_pos]
        ext_sys = headers[kp1_pos:]
    else:
        core_and_biz = headers
        ext_sys = []

    # 分配核心系统窗 3..9 与业务窗 10..49（支持中间存在空槽，如 W10 与 W17 之间）
    cur_slot = start_slot
    for i, h in enumerate(core_and_biz):
        if i > 0 and cur_slot >= 11:
            prev_end_hint = core_and_biz[i - 1]["header_end"]
            max_gap = max(0, (49 if ext_sys else win_slots - 1) - cur_slot)
            gap_zeros = _count_leading_empty_slots_before(stream, prev_end_hint, h["offset"], max_gap)
            # 真实窗口记录尾随零字节 <= 5B（最多 1 个 4B 零组），>= 2 组必为真实空槽
            if gap_zeros >= 2:
                for es_i in range(gap_zeros):
                    empty_slot_offsets[cur_slot + es_i] = h["offset"] - (gap_zeros - es_i) * 4
                cur_slot += gap_zeros
        slot_id = cur_slot
        cur_slot += 1
        if i + 1 < len(core_and_biz):
            next_h = core_and_biz[i + 1]
            max_gap = max(0, (49 if ext_sys else win_slots - 1) - cur_slot)
            gap_zeros = _count_leading_empty_slots_before(stream, h["header_end"], next_h["offset"], max_gap) if cur_slot >= 11 else 0
            end_off = (next_h["offset"] - gap_zeros * 4) if gap_zeros >= 2 else next_h["offset"]
        elif ext_sys:
            # 紧邻 ext_sys[0] (slot 50) 之前的全部连续 4B 零字节属于空槽（slot_id+1 .. 49）
            expected_empty = max(0, 49 - slot_id)
            actual_trailing = _count_leading_empty_slots_before(stream, h["header_end"], ext_sys[0]["offset"], expected_empty)
            end_off = ext_sys[0]["offset"] - actual_trailing * 4
            for es_i in range(actual_trailing):
                sid = 50 - actual_trailing + es_i
                empty_slot_offsets[sid] = ext_sys[0]["offset"] - (actual_trailing - es_i) * 4
        else:
            expected_empty = max(0, (win_slots - 1) - slot_id)
            actual_trailing = _count_leading_empty_slots_before(stream, h["header_end"], sec9_end, expected_empty)
            end_off = sec9_end - actual_trailing * 4
            for es_i in range(actual_trailing):
                sid = win_slots - actual_trailing + es_i
                empty_slot_offsets[sid] = sec9_end - (actual_trailing - es_i) * 4

        attrs = h["attrs"]
        underlay = [int(x) for x in attrs[:4] if 0 < int(x) < win_slots]
        windows[slot_id] = WindowSlotInfo(
            index=slot_id,
            present=1,
            start_offset=h["offset"],
            end_offset=end_off,
            title=h["title"],
            width=h["width"],
            height=h["height"],
            bg_color=0,
            fill_enabled=False,
            underlay_slots=underlay,
            layer_count=h["layer_count"],
            layer_name=h["layer_name"],
            layer_guid=h["layer_guid"],
            widget_count=h["widget_count"],
            attrs=attrs,
            raw_bytes=stream[h["offset"] : end_off],
        )

    # 分配扩展系统窗 50..99 及高编号业务窗 100..（如 500 窗工厂大屏）
    # 注意：窗口体末尾常带 2~16 个 u32(0) 字段，切勿在 50..99 系统窗区误按 gap_zeros 跳槽；
    # 仅处理标准空槽 69，并在末尾内置系统键盘窗 "System Flat NumPad" 之后的用户窗起跳至 100。
    cur_slot = 50
    for j, h in enumerate(ext_sys):
        if j > 0:
            prev_h = ext_sys[j - 1]
            prev_end_hint = prev_h["header_end"]
            gap_zeros = _count_leading_empty_slots_before(stream, prev_end_hint, h["offset"], 20)
            if cur_slot == 69 and h["title"].startswith("ASCII"):
                empty_slot_offsets[69] = h["offset"] - 4
                cur_slot = 70
            elif gap_zeros >= 1 and cur_slot == 69:
                empty_slot_offsets[69] = h["offset"] - 4
                cur_slot = 70
            elif cur_slot < 100 and prev_h["title"] == "System Flat NumPad":
                cur_slot = 100
        slot_id = cur_slot
        cur_slot += 1
        end_off = ext_sys[j + 1]["offset"] if (j + 1 < len(ext_sys)) else sec9_end
        if j + 1 == len(ext_sys):
            expected_empty = max(0, (win_slots - 1) - slot_id)
            actual_trailing = _count_leading_empty_slots_before(stream, h["header_end"], sec9_end, expected_empty)
            end_off = sec9_end - actual_trailing * 4
            for es_i in range(actual_trailing):
                sid = win_slots - actual_trailing + es_i
                empty_slot_offsets[sid] = sec9_end - (actual_trailing - es_i) * 4

        attrs = h["attrs"]
        underlay = [int(x) for x in attrs[:4] if 0 < int(x) < win_slots]
        windows[slot_id] = WindowSlotInfo(
            index=slot_id,
            present=1,
            start_offset=h["offset"],
            end_offset=end_off,
            title=h["title"],
            width=h["width"],
            height=h["height"],
            bg_color=0,
            fill_enabled=False,
            underlay_slots=underlay,
            layer_count=h["layer_count"],
            layer_name=h["layer_name"],
            layer_guid=h["layer_guid"],
            widget_count=h["widget_count"],
            attrs=attrs,
            raw_bytes=stream[h["offset"] : end_off],
        )

    business_ids = sorted(wid for wid, info in windows.items() if info.is_business)
    system_ids = sorted(wid for wid, info in windows.items() if info.is_system)

    if (screen_w <= 0 or screen_h <= 0) and windows:
        ref = windows.get(4) or (windows.get(business_ids[0]) if business_ids else next(iter(windows.values())))
        if ref is not None:
            screen_w, screen_h = ref.width, ref.height

    return ProjectLayout(
        archive_version=archive_version,
        win_slots=win_slots,
        screen_w=screen_w,
        screen_h=screen_h,
        model_id=model_id,
        startup_win=startup_win,
        sec9_start=sec9_start,
        sec9_end=sec9_end,
        sec10_start=sec10_start,
        sec10_end=sec10_end,
        sec11_start=sec11_start,
        project_title=project_title,
        windows=windows,
        business_window_ids=business_ids,
        system_window_ids=system_ids,
        empty_slot_offsets=empty_slot_offsets,
    )


_PT45_BG_TEMPLATE_380 = bytes.fromhex(
    "01802dfffeff00000400000100000000000000fffeff00fffeff00fffeff000000000000000000000000000000000000000000000000"
    "fffeff013000fffeff013000fffeff013000020202010101000000004400ffff00000100000001000001000200000000fffeff000000"
    "00000000000000000000fffeff00fffeff00fffeff000000000000000000000000000000000000000000000000000000000a00000000"
    "0240000101000000000000000000000000000000000000000000000000ffff0000ffff0000fffeff002d000000000100000000000000"
    "00000000000000000000000000000e00ff000000000000000000ff0300005702000000dae1ed00c0c0c000f0f0f0000000ff00f0f0f0"
    "000000ff008080ff00008080ff00008080ff00008080ff00010000fffeff00fffeff0541007200690061006c00100000000000000000"
    "8080ff0001000000000000000000000000000000000000000000000000000000000000000000000000000001010000000000010000000000"
)


def build_pt45_background_object(
    width: int,
    height: int,
    *,
    bg_color: int = 0x00F5F7FA,
    obj_serial: int = 0x000E,
) -> bytes:
    """构造 EBPro 每张窗口必带的 pt=45 (0x2D) 背景 CPartObject（380B，引用已有类索引 0x8001）。

    实测结论（P3-3 / EXP-RE-02）：
      - 补齐此标准背景对象（rect_off=234, bg_off=250）后，零破坏 MFC m_pLoadArray，
        且 EBPro 左侧目录树真实显示 `17 : P32_TestWin17`。
    """
    buf = bytearray(_PT45_BG_TEMPLATE_380)
    struct.pack_into("<H", buf, 230, int(obj_serial) & 0xFFFF)
    struct.pack_into("<4I", buf, 234, 0, 0, max(0, int(width) - 1), max(0, int(height) - 1))
    # COLORREF 格式为 0x00BBGGRR（小端字节顺序 RR GG BB 00，但此处前导 1B 标志为 00，随后 3B 为 RR GG BB）
    c = int(bg_color) & 0x00FFFFFF
    buf[250] = 0x00
    buf[251] = (c >> 16) & 0xFF
    buf[252] = (c >> 8) & 0xFF
    buf[253] = c & 0xFF
    return bytes(buf)


def _extract_native_pt45_from_layout(layout: ProjectLayout) -> bytes | None:
    """从同工程现有业务窗（优先 W10 或 objs=1 的空业务窗）提取同版本原生 pt=45 背景对象。"""
    candidates = sorted(layout.business_window_ids, key=lambda wid: (0 if layout.windows[wid].widget_count == 1 else 1, wid))
    for wid in candidates:
        win = layout.windows[wid]
        if win.widget_count != 1:
            continue
        raw = win.raw_bytes
        pos = raw.find(b"\x01\x80\x2d")
        if pos >= 0 and len(raw) - pos >= 300:
            return raw[pos:]
    return None


def _patch_pt45_dims_and_color(pt45: bytes, width: int, height: int, bg_color: int, obj_serial: int) -> bytes:
    buf = bytearray(pt45)
    # 定位 rect (0, 0, x2, y2) 并更新为目标宽高
    pos = buf.find(b"\x01\x80\x2d")
    base = pos if pos >= 0 else 0
    if base + 254 <= len(buf):
        struct.pack_into("<H", buf, base + 230, int(obj_serial) & 0xFFFF)
        struct.pack_into("<4I", buf, base + 234, 0, 0, max(0, int(width) - 1), max(0, int(height) - 1))
        c = int(bg_color) & 0x00FFFFFF
        buf[base + 250] = 0x00
        buf[base + 251] = (c >> 16) & 0xFF
        buf[base + 252] = (c >> 8) & 0xFF
        buf[base + 253] = c & 0xFF
    return bytes(buf)


def build_empty_window_record(
    title: str,
    width: int,
    height: int,
    *,
    archive_version: int = 492,
    layer_name: str = "Layer 1",
    underlay_slots: Sequence[int] = (),
    attrs: tuple[int, int, int, int, int] | None = None,
    layer_guid: bytes | None = None,
    bg_color: int = 0x00F5F7FA,
    include_bg_object: bool = True,
    native_pt45_template: bytes | None = None,
    obj_serial: int = 0x000E,
) -> bytes:
    """构造干净的空白窗口记录（默认含同版本 pt=45 背景对象，确保 EBPro 目录树可见）。"""
    if attrs is not None:
        final_attrs = tuple(int(v) & 0xFFFF for v in attrs[:5])
        if len(final_attrs) < 5:
            final_attrs = final_attrs + (0,) * (5 - len(final_attrs))
    else:
        u = [int(x) & 0xFFFF for x in underlay_slots[:4]]
        u.extend([0] * (5 - len(u)))
        final_attrs = tuple(u)  # type: ignore[assignment]

    guid = layer_guid if (layer_guid is not None and len(layer_guid) == 16) else uuid.uuid4().bytes_le
    w = Writer(archive_version=archive_version)
    w.write_u32(1)  # present = 1
    w.write_cstring(str(title))
    w.write_u32(int(width))
    w.write_u32(int(height))
    for v in final_attrs:
        w.write_u16(v)
    w.write_u32(1)  # layer_count = 1
    w.write_u16(0)  # layer_flags = 0
    w.write_guid(guid)
    w.write_std_wstring(str(layer_name))
    if include_bg_object:
        w.write_u32(1)  # obj_count = 1 (pt=45 background)
        if native_pt45_template is not None:
            w.write_bytes(_patch_pt45_dims_and_color(native_pt45_template, width, height, bg_color, obj_serial))
        else:
            w.write_bytes(build_pt45_background_object(width, height, bg_color=bg_color, obj_serial=obj_serial))
    else:
        w.write_u32(0)  # obj_count = 0
    return w.to_bytes()


def insert_empty_window_slot(
    stream: bytes,
    slot_id: int,
    title: str,
    width: int,
    height: int,
    *,
    archive_version: int = 492,
    layer_name: str = "Layer 1",
    underlay_slots: Sequence[int] = (),
    attrs: tuple[int, int, int, int, int] | None = None,
    bg_color: int = 0x00F5F7FA,
    include_bg_object: bool = False,
    is_cmt_model: bool = True,
) -> bytes:
    """在指定空窗口槽插入干净空白业务窗口，保持其余全部字节 100% 不变。"""
    layout = parse_project_layout(stream, archive_version=archive_version, is_cmt_model=is_cmt_model)
    sid = int(slot_id)
    if sid in layout.windows:
        raise CArchiveError(f"窗口槽 {sid} 已被占用 ({layout.windows[sid].title!r})")
    if sid not in layout.empty_slot_offsets:
        raise CArchiveError(f"未在空槽偏移表中找到槽位 {sid}（可用示例: {sorted(layout.empty_slot_offsets)[:10]}）")
    off = layout.empty_slot_offsets[sid]
    if stream[off : off + 4] != b"\x00\x00\x00\x00":
        raise CArchiveError(f"槽位 {sid} 偏移 0x{off:X} 并非空槽标记 00000000")

    native_pt45 = _extract_native_pt45_from_layout(layout) if include_bg_object else None
    rec = build_empty_window_record(
        title=title,
        width=width,
        height=height,
        archive_version=archive_version,
        layer_name=layer_name,
        underlay_slots=underlay_slots,
        attrs=attrs,
        bg_color=bg_color,
        include_bg_object=include_bg_object,
        native_pt45_template=native_pt45,
        obj_serial=sid & 0xFFFF,
    )
    new_stream = stream[:off] + rec + stream[off + 4 :]

    # 写后立即回读自证
    verify = parse_project_layout(new_stream, archive_version=archive_version, is_cmt_model=is_cmt_model)
    if sid not in verify.windows or verify.windows[sid].title != title:
        raise CArchiveError(f"插入窗口 {sid} ({title!r}) 后回读校验失败")
    if len(verify.business_window_ids) != len(layout.business_window_ids) + 1:
        raise CArchiveError("插入窗口后业务窗口数量未精确 +1")
    return new_stream
