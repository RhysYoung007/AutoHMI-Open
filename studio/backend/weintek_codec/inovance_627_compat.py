# -*- coding: utf-8 -*-
"""driver_id=627 (Inovance Easy Tag (Ethernet)) 符号表原字节透传兼容层。

适用样本（Inovance Easy Tag 符号表工程）：
  - AutoShop标签通讯测试.cmtp (7,383,206 B，含 bStart/bStart2 等标签)
  - AutoShop标签通讯测试/EBProject1.cmtp (7,483,558 B)
"""
from __future__ import annotations

from contextlib import contextmanager
from types import MethodType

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
            # 实证：06 00 (count) 位于 sym_start - 2；尾部为 ... 01 00 00 00 00 [ff fe ff 00] [e0 01 00 00] [ff fe ff 1f] "(UTC"
            raw_start = sym_start - 2
            utc_back = 15 if buf[utc_idx - 12 : utc_idx - 8] == b"\xff\xfe\xff\x00" else 7
            sym_end = utc_idx - utc_back
            blob = bytes(buf[raw_start:sym_end])
            obj._compat_inovance_627_blob = blob
            obj._compat_inovance_627_tail = bytes(buf[sym_end : sym_end + 2])
            obj._compat_inovance_627_orig_tag, obj._compat_inovance_627_tag_offsets = capture_st_ab_reloc_meta(ar, blob)
            obj.data_blocks = []
            ar.pos = sym_end + 2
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
