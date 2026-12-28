# -*- coding: utf-8 -*-
"""driver_id=277 (CODESYS V3 Ethernet) 符号块原字节透传兼容层。

收编自 experiments/out/prod_3169x/codesys_277_compat.py。
实证 reg_type 常量来源：export_probe_cMT3105X.cmtp 与 cmt3169x_25d_twin.cmtp。
"""
from __future__ import annotations

from contextlib import contextmanager
from types import MethodType

CODESYS_DRIVER_ID = 277
CODESYS_DEV_NAME = "CODESYS V3 (Ethernet)"

# 已实证的 CODESYS V3 (Ethernet) 符号寄存器类型码
REG_BOOL = 0xC1       # scalar BOOL
REG_BOOL_ARR = 0xD3   # BOOL[...] element
REG_INT = 0xC3        # 16-bit Signed INT
REG_REAL = 0xCA       # 32-bit Float REAL

CODESYS_REG_TYPES: dict[str, int] = {
    "BOOL": REG_BOOL,
    "BOOL[]": REG_BOOL_ARR,
    "INT": REG_INT,
    "REAL": REG_REAL,
}


@contextmanager
def codesys_277_compat():
    """允许 emtp_toolkit 无损加载并原样回写含 CODESYS V3 (Ethernet) 符号块的 .cmtp。"""
    from emtp_toolkit.carchive import CArchiveError
    from emtp_toolkit.subsystems import CPortObject

    orig_read = CPortObject.deserialize_from
    orig_write = CPortObject.serialize_to

    def _read_port(obj, ar):
        try:
            return orig_read(obj, ar)
        except CArchiveError as exc:
            if getattr(obj, "driver_id", None) != CODESYS_DRIVER_ID:
                raise
            # orig_read 在 read_coblist 里已读完 u16(count=0x13) + u16(0) + u16(1)，共 6 字节，回退到符号块起点
            sym_start = ar.pos - 6
            buf = bytes(ar._buf)
            # 在 sym_start 之后查找紧接在 data_blocks=0 (u16=0x0000) 之后的 "(UTC" CString 头
            utc_sig = "(UTC".encode("utf-16le")
            utc_idx = buf.find(utc_sig, sym_start)
            if utc_idx < 0:
                raise RuntimeError("CODESYS 277 符号块后未找到 (UTC 锚点") from exc
            # "(UTC..." 前为 ff fe ff <len> (4B)，再往前 1B 为 s20.b_1864 (0x00)，再往前 2B 为 empty data_blocks count (0x0000)
            sym_end = utc_idx - 7
            obj._compat_codesys_blob = bytes(buf[sym_start:sym_end])
            obj._compat_codesys_data_blocks_tail = bytes(buf[sym_end : utc_idx - 5])
            obj.data_blocks = []
            ar.pos = utc_idx - 5
            obj.serialize_to = MethodType(_write_port, obj)

    def _write_port(obj, ar):
        blob = getattr(obj, "_compat_codesys_blob", None)
        if blob is None:
            return orig_write(obj, ar)
        blocks = obj.data_blocks
        try:
            obj.data_blocks = []
            orig_write(obj, ar)
        finally:
            obj.data_blocks = blocks
        # 去掉 orig_write 写入的空 CObList u16(0)，替换为原字节 symbol blob + 原 tail (00 00)
        if bytes(ar._buf[-2:]) != b"\x00\x00":
            raise CArchiveError("Unexpected CODESYS 277 port serializer tail")
        del ar._buf[-2:]
        ar.write_bytes(blob)
        ar.write_bytes(getattr(obj, "_compat_codesys_data_blocks_tail", b"\x00\x00"))

    CPortObject.deserialize_from = _read_port
    try:
        yield
    finally:
        CPortObject.deserialize_from = orig_read


__all__ = [
    "CODESYS_DEV_NAME",
    "CODESYS_DRIVER_ID",
    "CODESYS_REG_TYPES",
    "REG_BOOL",
    "REG_BOOL_ARR",
    "REG_INT",
    "REG_REAL",
    "codesys_277_compat",
]
