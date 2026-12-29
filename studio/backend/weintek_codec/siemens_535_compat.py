# -*- coding: utf-8 -*-
"""driver_id=535 (Siemens S7-1200/S7-1500 S7CommPlus, Symbolic Addressing) 符号树 PID 安全透传兼容层。

实证样本（EBPro 6.10.02.497）：
  - siemens_tia/evaluation_ap19/EBProject1.cmtp (205 B, 2×stABStructInfo)
  - siemens_tia/sorting_ap21/EBProject1.cmtp    (704 B, 3×stABStructInfo)
  - siemens_tia/PLC_10/EBProject1.cmtp          (257,365 B, 345×stABStructInfo + CDataLog 11B 扩展头 + 2×CEventLog)

核心二进制原理：
  1. 535 符号树内部包含 N 个 MFC CArchive `stABStructInfo` 块，每个块以 2B 类标签 `0x8000 | pid(stABStructInfo)`
     开头（如 `0x84a2` / `0x84a4` / `0x84aa`）；增量新增窗口后 `stABStructInfo` 的 PID 会平移，
     回写时必须将全部 N 个块头的 2B 类标签同步重定位至 `0x8000 | aw.class_map["stABStructInfo"]`。
  2. `CDataLog` 尾部 11B 扩展头必须在 `CDataLog` 自身内截留并交还 `CDataFormat` 与 `CEventLog` 给原生解析器，
     确保 `CEventLog` 内部 MFC PID 随增量窗口自动重排。
"""
from __future__ import annotations

import struct
from contextlib import contextmanager
from types import MethodType

SIEMENS_535_DRIVER_ID = 535
SIEMENS_535_DEV_NAME = "Siemens S7-1200/S7-1500 (S7CommPlus, Symbolic Addressing) (Ethernet)"
_UTC_SIG = "(UTC".encode("utf-16le")
_DF_CLASS_SIG = b"\xff\xff\x01\x00\x0b\x00CDataFormat"


def _find_st_ab_pid_in_reader(ar) -> int | None:
    """在 CArchiveReader.load_array 中查出 stABStructInfo 的原始类 PID。"""
    for idx, item in enumerate(getattr(ar, "load_array", None) or ()):
        if getattr(item, "class_name", None) == "stABStructInfo":
            return idx
    return None


def _locate_st_ab_tag_offsets(blob: bytes, orig_tag_u16: int) -> list[int]:
    """精确定位 535/277/121/445/627 符号树中全部 `stABStructInfo` 块头 2B 类标签偏移（校验块结构，防误改数据区）。"""
    tag_bytes = struct.pack("<H", orig_tag_u16)
    n = len(blob)

    def _is_valid_struct_hdr(hit: int) -> tuple[bool, int]:
        if hit < 0 or hit + 8 >= n:
            return False, hit + 2
        nlen = blob[hit + 2]
        if nlen == 0xFF and hit + 5 < n:
            nlen = struct.unpack_from("<H", blob, hit + 3)[0]
            after_name = hit + 5 + nlen
        else:
            after_name = hit + 3 + nlen
        if 1 <= nlen <= 255 and after_name + 5 <= n and blob[after_name] == 0x00:
            ecnt = struct.unpack_from("<I", blob, after_name + 1)[0]
            if ecnt <= 50000:
                return True, after_name + 5
        return False, hit + 2

    # 全块查找首个合法 stABStructInfo 块头（其前 4 字节为 <u32 expected_cnt>）
    first_off = -1
    expected_cnt = 0
    scan = 4
    while scan < n - 8:
        cand = blob.find(tag_bytes, scan)
        if cand < 4:
            break
        ok_hdr, _ = _is_valid_struct_hdr(cand)
        if ok_hdr:
            ec = struct.unpack_from("<I", blob, cand - 4)[0]
            if 1 <= ec <= 100000:
                first_off = cand
                expected_cnt = ec
                break
        scan = cand + 2

    if first_off < 4 or expected_cnt <= 0:
        return []

    # 按精确块结构扫描：<u16 tag><u8 len (or ff u16 len)><bname><u8 0><u32 entry_cnt>
    offsets: list[int] = []
    pos = first_off
    while pos < n - 8:
        hit = blob.find(tag_bytes, pos)
        if hit < 0 or hit + 8 >= n:
            break
        ok_hdr, nxt = _is_valid_struct_hdr(hit)
        if ok_hdr:
            offsets.append(hit)
            pos = nxt
            continue
        pos = hit + 2

    if len(offsets) == expected_cnt:
        return offsets
    raw_all: list[int] = []
    p = first_off
    while True:
        idx = blob.find(tag_bytes, p)
        if idx < 0:
            break
        raw_all.append(idx)
        p = idx + 2
    if len(raw_all) == expected_cnt:
        return raw_all
    return offsets


def capture_st_ab_reloc_meta(ar, blob: bytes) -> tuple[int | None, list[int]]:
    """记录符号块中原始 stABStructInfo 类标签及其全部块头偏移，供增量改窗后重定位。"""
    orig_pid = _find_st_ab_pid_in_reader(ar)
    if orig_pid is None or not blob:
        return None, []
    orig_tag = 0x8000 | int(orig_pid)
    return orig_tag, _locate_st_ab_tag_offsets(blob, orig_tag)


def relocate_st_ab_blob(aw, blob: bytes, orig_tag: int | None, tag_offsets: list[int] | None) -> bytes:
    """将符号块内的 stABStructInfo 类标签精确重定位至目标 CArchiveWriter 的新 PID（未平移时零改动返回原 blob）。"""
    if not blob or orig_tag is None or not tag_offsets:
        return blob
    new_pid = (getattr(aw, "class_map", None) or {}).get("stABStructInfo")
    if new_pid is None:
        return blob
    new_tag = 0x8000 | int(new_pid)
    if new_tag == orig_tag:
        return blob
    buf_mut = bytearray(blob)
    for off in tag_offsets:
        struct.pack_into("<H", buf_mut, off, new_tag)
    return bytes(buf_mut)


@contextmanager
def siemens_535_compat():
    """允许 emtp_toolkit 无损加载并 PID 安全回写含 driver_id=535 符号树的 .cmtp（零改动 delta == 0，增量改窗全文件 PID 自动重排）。"""
    from emtp_toolkit.carchive import CArchiveError
    from emtp_toolkit.sections import read_coblist, write_coblist
    from emtp_toolkit.subsystems import CDataFormat, CDataLog, CPortObject

    orig_read = CPortObject.deserialize_from
    orig_write = CPortObject.serialize_to
    orig_dl_read = CDataLog.deserialize_from
    orig_dl_write = CDataLog.serialize_to

    def _read_dl(obj, ar):
        orig_dl_read(obj, ar)
        if not obj.channels:
            buf = bytes(ar._buf)
            df_tag = buf.find(_DF_CLASS_SIG, ar.pos, min(len(buf), ar.pos + 40))
            if df_tag >= ar.pos + 2:
                list_pos = df_tag - 2
                back = 4 if ar.pos >= 4 and buf[ar.pos - 4 : ar.pos] == b"\x01\x00\x00\x00" else 2
                obj._compat_dl_extra = bytes(buf[ar.pos - back : list_pos])
                ar.pos = list_pos
                obj.channels = [c for c in read_coblist(ar) if isinstance(c, CDataFormat)]
                obj.serialize_to = MethodType(_write_dl, obj)

    def _write_dl(obj, aw):
        extra = getattr(obj, "_compat_dl_extra", None)
        if extra is None:
            return orig_dl_write(obj, aw)
        saved_ch = obj.channels
        try:
            obj.channels = []
            orig_dl_write(obj, aw)
        finally:
            obj.channels = saved_ch
        if bytes(aw._buf[-2:]) == b"\x00\x00":
            del aw._buf[-2:]
        aw.write_bytes(extra)
        write_coblist(aw, list(obj.channels))

    def _read_port(obj, ar):
        orig_read(obj, ar)
        if getattr(obj, "driver_id", None) != SIEMENS_535_DRIVER_ID:
            return
        sym_start = ar.pos
        buf = bytes(ar._buf)
        utc_idx = buf.find(_UTC_SIG, sym_start)
        if utc_idx < 0:
            raise RuntimeError("Siemens 535 符号树后未找到 (UTC 锚点")
        if sym_start + 7 > utc_idx:
            raise RuntimeError("Siemens 535 符号树边界异常（sym_start >= utc_idx - 7）")
        sym_end = utc_idx - 7
        raw_start = sym_start - 4
        blob = bytes(buf[raw_start:sym_end])
        obj._compat_siemens_535_blob = blob
        obj._compat_siemens_535_tail = bytes(buf[sym_end : utc_idx - 5])

        # 记录原始 stABStructInfo 类 PID 及其全部块头偏移，供增量改窗后精确重定位
        orig_pid = _find_st_ab_pid_in_reader(ar)
        if orig_pid is not None:
            orig_tag = 0x8000 | orig_pid
            obj._compat_siemens_535_orig_tag = orig_tag
            obj._compat_siemens_535_tag_offsets = _locate_st_ab_tag_offsets(blob, orig_tag)
        else:
            obj._compat_siemens_535_orig_tag = None
            obj._compat_siemens_535_tag_offsets = []

        ar.pos = utc_idx - 5
        obj.serialize_to = MethodType(_write_port, obj)

    def _write_port(obj, aw):
        blob = getattr(obj, "_compat_siemens_535_blob", None)
        if blob is None:
            return orig_write(obj, aw)
        orig_write(obj, aw)
        if bytes(aw._buf[-2:]) != b"\x00\x00":
            raise CArchiveError("Unexpected Siemens 535 port serializer tail")
        del aw._buf[-2:]
        if len(blob) == 0:
            raise CArchiveError("Siemens 535 符号树 blob 为空")

        out_blob = blob
        orig_tag = getattr(obj, "_compat_siemens_535_orig_tag", None)
        tag_offsets = getattr(obj, "_compat_siemens_535_tag_offsets", None) or []
        new_pid = (getattr(aw, "class_map", None) or {}).get("stABStructInfo")
        if orig_tag is not None and new_pid is not None and tag_offsets:
            new_tag = 0x8000 | int(new_pid)
            if new_tag != orig_tag:
                buf_mut = bytearray(blob)
                for off in tag_offsets:
                    struct.pack_into("<H", buf_mut, off, new_tag)
                out_blob = bytes(buf_mut)

        aw.write_bytes(out_blob)
        aw.write_bytes(getattr(obj, "_compat_siemens_535_tail", b"\x00\x00"))

    CPortObject.deserialize_from = _read_port
    CDataLog.deserialize_from = _read_dl
    try:
        yield
    finally:
        CPortObject.deserialize_from = orig_read
        CDataLog.deserialize_from = orig_dl_read


__all__ = [
    "SIEMENS_535_DEV_NAME",
    "SIEMENS_535_DRIVER_ID",
    "capture_st_ab_reloc_meta",
    "relocate_st_ab_blob",
    "siemens_535_compat",
]
