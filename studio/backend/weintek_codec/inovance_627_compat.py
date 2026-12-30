# -*- coding: utf-8 -*-
"""driver_id=627 (Inovance Easy Tag (Ethernet)) 符号表原字节透传兼容层。

适用范围：Inovance Easy Tag (Ethernet) (driver_id=627) 符号表工程（兼容 aver=471 与 aver=492）。
"""
from __future__ import annotations

from contextlib import contextmanager
from types import MethodType

from .emtp_safe_loader import resolve_section20_start
from .siemens_535_compat import capture_st_ab_reloc_meta, relocate_st_ab_blob

INOVANCE_627_DRIVER_ID = 627
INOVANCE_627_DEV_NAME = "Inovance Easy Tag (Ethernet)"
_UTC_SIG = "(UTC".encode("utf-16le")


@contextmanager
def inovance_627_compat():
    """允许 emtp_toolkit 无损加载并原样回写含 driver_id=627 符号表的 .cmtp（delta == 0）。"""
    from emtp_toolkit.carchive import CArchiveError
    from emtp_toolkit.subsystems import CPortObject

    orig_read = CPortObject.deserialize_from
    orig_write = CPortObject.serialize_to

    def _read_port(obj, ar):
        try:
            return orig_read(obj, ar)
        except CArchiveError as exc:
            if getattr(obj, "driver_id", None) != INOVANCE_627_DRIVER_ID:
                raise
            # read_coblist 已读完 u16(count) + u16(0) + u16(0) 共 6 字节，回退至符号表起点
            sym_start = ar.pos - 6
            buf = bytes(ar._buf)
            utc_idx = buf.find(_UTC_SIG, sym_start)
            if utc_idx < 0:
                raise RuntimeError("Inovance 627 符号表后未找到 (UTC 锚点") from exc
            # 实证：06 00 (count) 位于 sym_start - 2；尾部自动兼容 aver=471 (13B) 与 aver=492 (5B)
            raw_start = sym_start - 2
            sym_end, s20_start = resolve_section20_start(buf, utc_idx)
            blob = bytes(buf[raw_start:sym_end])
            obj._compat_inovance_627_blob = blob
            obj._compat_inovance_627_tail = bytes(buf[sym_end:s20_start])
            obj._compat_inovance_627_orig_tag, obj._compat_inovance_627_tag_offsets = capture_st_ab_reloc_meta(ar, blob)
            obj.data_blocks = []
            ar.pos = s20_start
            obj.serialize_to = MethodType(_write_port, obj)

    def _write_port(obj, ar):
        blob = getattr(obj, "_compat_inovance_627_blob", None)
        if blob is None:
            return orig_write(obj, ar)
        blocks = obj.data_blocks
        try:
            obj.data_blocks = []
            orig_write(obj, ar)
        finally:
            obj.data_blocks = blocks
        if bytes(ar._buf[-2:]) != b"\x00\x00":
            raise CArchiveError("Unexpected Inovance 627 port serializer tail")
        del ar._buf[-2:]
        out_blob = relocate_st_ab_blob(
            ar,
            blob,
            getattr(obj, "_compat_inovance_627_orig_tag", None),
            getattr(obj, "_compat_inovance_627_tag_offsets", None),
        )
        ar.write_bytes(out_blob)
        ar.write_bytes(getattr(obj, "_compat_inovance_627_tail", b"\x00\x00"))

    CPortObject.deserialize_from = _read_port
    try:
        yield
    finally:
        CPortObject.deserialize_from = orig_read


__all__ = [
    "INOVANCE_627_DEV_NAME",
    "INOVANCE_627_DRIVER_ID",
    "inovance_627_compat",
]
