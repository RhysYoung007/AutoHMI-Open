# -*- coding: utf-8 -*-
"""driver_id=445 (OMRON EtherNet/IP (NJ/NX Series)) 符号表原字节透传兼容层。

适用范围：OMRON EtherNet/IP (NJ/NX Series) (driver_id=445) 符号表工程（兼容 aver=471/492）。
"""
from __future__ import annotations

from contextlib import contextmanager
from types import MethodType

from .emtp_safe_loader import resolve_section20_start
from .siemens_535_compat import capture_st_ab_reloc_meta, relocate_st_ab_blob

OMRON_445_DRIVER_ID = 445
OMRON_445_DEV_NAME = "OMRON EtherNet/IP (NJ/NX Series)"
_UTC_SIG = "(UTC".encode("utf-16le")


@contextmanager
def omron_445_compat():
    """允许 emtp_toolkit 无损加载并原样回写含 driver_id=445 符号表的 .cmtp（delta == 0）。"""
    from emtp_toolkit.carchive import CArchiveError
    from emtp_toolkit.subsystems import CPortObject

    orig_read = CPortObject.deserialize_from
    orig_write = CPortObject.serialize_to

    def _read_port(obj, ar):
        try:
            return orig_read(obj, ar)
        except CArchiveError as exc:
            if getattr(obj, "driver_id", None) != OMRON_445_DRIVER_ID:
                raise
            # read_coblist 已读完 u16(count) + u16(0) + u16(0) 共 6 字节，回退至符号表起点
            sym_start = ar.pos - 6
            buf = bytes(ar._buf)
            utc_idx = buf.find(_UTC_SIG, sym_start)
            if utc_idx < 0:
                raise RuntimeError("OMRON 445 符号表后未找到 (UTC 锚点") from exc
            sym_end, s20_start = resolve_section20_start(buf, utc_idx)
            # 往前包含 2B count 字节（位于 sym_start - 2）以便完整回写
            raw_start = sym_start - 2
            blob = bytes(buf[raw_start:sym_end])
            obj._compat_omron_445_blob = blob
            obj._compat_omron_445_tail = bytes(buf[sym_end:s20_start])
            obj._compat_omron_445_orig_tag, obj._compat_omron_445_tag_offsets = capture_st_ab_reloc_meta(ar, blob)
            obj.data_blocks = []
            ar.pos = s20_start
            obj.serialize_to = MethodType(_write_port, obj)

    def _write_port(obj, ar):
        blob = getattr(obj, "_compat_omron_445_blob", None)
        if blob is None:
            return orig_write(obj, ar)
        blocks = obj.data_blocks
        try:
            obj.data_blocks = []
            orig_write(obj, ar)
        finally:
            obj.data_blocks = blocks
        # 去掉 orig_write 写入的空 CObList u16(0)，替换为 PID 安全重定位后的 445 符号表 blob + 原 2B tail
        if bytes(ar._buf[-2:]) != b"\x00\x00":
            raise CArchiveError("Unexpected OMRON 445 port serializer tail")
        del ar._buf[-2:]
        out_blob = relocate_st_ab_blob(
            ar,
            blob,
            getattr(obj, "_compat_omron_445_orig_tag", None),
            getattr(obj, "_compat_omron_445_tag_offsets", None),
        )
        ar.write_bytes(out_blob)
        ar.write_bytes(getattr(obj, "_compat_omron_445_tail", b"\x00\x00"))

    CPortObject.deserialize_from = _read_port
    try:
        yield
    finally:
        CPortObject.deserialize_from = orig_read


__all__ = [
    "OMRON_445_DEV_NAME",
    "OMRON_445_DRIVER_ID",
    "omron_445_compat",
]
