# -*- coding: utf-8 -*-
"""driver_id=121 (Rockwell EtherNet/IP (CompactLogix) - Free Tag Names) 符号表原字节透传兼容层。

适用范围：Rockwell EtherNet/IP (CompactLogix) Free Tag Names (driver_id=121) 符号表工程（兼容 aver=471/492）。
"""
from __future__ import annotations

from contextlib import contextmanager
from types import MethodType

from .emtp_safe_loader import resolve_section20_start
from .siemens_535_compat import capture_st_ab_reloc_meta, relocate_st_ab_blob

ROCKWELL_121_DRIVER_ID = 121
ROCKWELL_121_DEV_NAME = "Rockwell EtherNet/IP (CompactLogix) - Free Tag Names"
_UTC_SIG = "(UTC".encode("utf-16le")


@contextmanager
def rockwell_121_compat():
    """允许 emtp_toolkit 无损加载并原样回写含 driver_id=121 符号表的 .cmtp（delta == 0）。"""
    from emtp_toolkit.carchive import CArchiveError
    from emtp_toolkit.subsystems import CPortObject

    orig_read = CPortObject.deserialize_from
    orig_write = CPortObject.serialize_to

    def _read_port(obj, ar):
        try:
            return orig_read(obj, ar)
        except CArchiveError as exc:
            if getattr(obj, "driver_id", None) != ROCKWELL_121_DRIVER_ID:
                raise
            # read_coblist 已读完 u16(count) + u16(0) + u16(0) 共 6 字节，回退至符号表起点（含 count）
            sym_start = ar.pos - 6
            buf = bytes(ar._buf)
            utc_idx = buf.find(_UTC_SIG, sym_start)
            if utc_idx < 0:
                raise RuntimeError("Rockwell 121 符号表后未找到 (UTC 锚点") from exc
            sym_end, s20_start = resolve_section20_start(buf, utc_idx)
            # 0x04 00 (count) 位于 sym_start 本身，无需再回退 2B
            raw_start = sym_start
            blob = bytes(buf[raw_start:sym_end])
            obj._compat_rockwell_121_blob = blob
            obj._compat_rockwell_121_tail = bytes(buf[sym_end:s20_start])
            obj._compat_rockwell_121_orig_tag, obj._compat_rockwell_121_tag_offsets = capture_st_ab_reloc_meta(ar, blob)
            obj.data_blocks = []
            ar.pos = s20_start
            obj.serialize_to = MethodType(_write_port, obj)

    def _write_port(obj, ar):
        blob = getattr(obj, "_compat_rockwell_121_blob", None)
        if blob is None:
            return orig_write(obj, ar)
        blocks = obj.data_blocks
        try:
            obj.data_blocks = []
            orig_write(obj, ar)
        finally:
            obj.data_blocks = blocks
        if bytes(ar._buf[-2:]) != b"\x00\x00":
            raise CArchiveError("Unexpected Rockwell 121 port serializer tail")
        del ar._buf[-2:]
        out_blob = relocate_st_ab_blob(
            ar,
            blob,
            getattr(obj, "_compat_rockwell_121_orig_tag", None),
            getattr(obj, "_compat_rockwell_121_tag_offsets", None),
        )
        ar.write_bytes(out_blob)
        ar.write_bytes(getattr(obj, "_compat_rockwell_121_tail", b"\x00\x00"))

    CPortObject.deserialize_from = _read_port
    try:
        yield
    finally:
        CPortObject.deserialize_from = orig_read


__all__ = [
    "ROCKWELL_121_DEV_NAME",
    "ROCKWELL_121_DRIVER_ID",
    "rockwell_121_compat",
]
