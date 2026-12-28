# -*- coding: utf-8 -*-
"""MFC CArchive 二进制流 Clean-Room 读写器（EBPro 子集）。

原理参考：Apache-2.0 许可公开文档（langsisi/ebpro_hmi_mcp）。
零依赖 superebpro-mcp-main。
"""
from __future__ import annotations

import struct
from typing import Any, Callable

U16_MAX = 0xFFFF
NULL_TAG = 0x0000
NEW_CLASS_TAG = 0xFFFF
CLASS_TAG_MASK = 0x8000
BIG_OBJECT_TAG = 0x7FFF
BIG_CLASS_MASK = 0x80000000


class CArchiveError(ValueError):
    """CArchive 流越界或格式错误。"""


class Reader:
    """顺序读取器，维护 MFC m_pLoadArray 类/对象索引表。"""

    def __init__(self, data: bytes, archive_version: int) -> None:
        self._buf = memoryview(data)
        self._len = len(self._buf)
        self.pos = 0
        self.archive_version = int(archive_version)
        self.is_cmt_model = True
        self.load_array: list[Any] = [None]

    @property
    def size(self) -> int:
        return self._len

    @property
    def remaining(self) -> int:
        return self._len - self.pos

    def at_eof(self) -> bool:
        return self.pos >= self._len

    def _need(self, n: int, what: str) -> None:
        if n < 0 or self.pos + n > self._len:
            raise CArchiveError(f"{what}: 偏移 0x{self.pos:X} 越界 (需要 {n}, 总长 0x{self._len:X})")

    def peek(self, n: int) -> bytes:
        self._need(n, "peek")
        return bytes(self._buf[self.pos : self.pos + n])

    def peek_at(self, offset: int, n: int) -> bytes:
        if offset < 0 or offset + n > self._len:
            return b""
        return bytes(self._buf[offset : offset + n])

    def read_bytes(self, n: int) -> bytes:
        self._need(n, "read_bytes")
        out = bytes(self._buf[self.pos : self.pos + n])
        self.pos += n
        return out

    def skip(self, n: int) -> None:
        self._need(n, "skip")
        self.pos += n

    def read_u8(self) -> int:
        self._need(1, "u8")
        v = self._buf[self.pos]
        self.pos += 1
        return v

    def read_i8(self) -> int:
        v = self.read_u8()
        return v - 256 if v >= 128 else v

    def read_u16(self) -> int:
        self._need(2, "u16")
        v = struct.unpack_from("<H", self._buf, self.pos)[0]
        self.pos += 2
        return v

    def read_i16(self) -> int:
        self._need(2, "i16")
        v = struct.unpack_from("<h", self._buf, self.pos)[0]
        self.pos += 2
        return v

    def read_u32(self) -> int:
        self._need(4, "u32")
        v = struct.unpack_from("<I", self._buf, self.pos)[0]
        self.pos += 4
        return v

    def read_i32(self) -> int:
        self._need(4, "i32")
        v = struct.unpack_from("<i", self._buf, self.pos)[0]
        self.pos += 4
        return v

    def read_u64(self) -> int:
        self._need(8, "u64")
        v = struct.unpack_from("<Q", self._buf, self.pos)[0]
        self.pos += 8
        return v

    def read_f32(self) -> float:
        self._need(4, "f32")
        v = struct.unpack_from("<f", self._buf, self.pos)[0]
        self.pos += 4
        return v

    def read_f64(self) -> float:
        self._need(8, "f64")
        v = struct.unpack_from("<d", self._buf, self.pos)[0]
        self.pos += 8
        return v

    def read_guid(self) -> bytes:
        return self.read_bytes(16)

    def read_count(self) -> int:
        w = self.read_u16()
        return self.read_u32() if w == U16_MAX else w

    def _read_afx_string_length(self) -> tuple[int, int]:
        char_size = 1
        n = self.read_u8()
        if n < 0xFF:
            return n, char_size
        w = self.read_u16()
        if w == 0xFFFE:
            char_size = 2
            n2 = self.read_u8()
            if n2 < 0xFF:
                return n2, char_size
            w = self.read_u16()
        if w < U16_MAX:
            return w, char_size
        dw = self.read_u32()
        if dw < 0xFFFFFFFF:
            return dw, char_size
        return self.read_u64(), char_size

    def read_cstring(self) -> str:
        """读取 MFC CStringW/CStringA（支持短串与长串）。"""
        n, cs = self._read_afx_string_length()
        if n == 0:
            return ""
        raw = self.read_bytes(n * cs)
        return raw.decode("utf-16-le", errors="surrogatepass") if cs == 2 else raw.decode("latin1")

    def read_std_string_bytes(self) -> bytes:
        n = self.read_u16()
        return self.read_bytes(n) if n else b""

    def read_std_wstring(self) -> str:
        """读取 EBPro std::wstring（u16 UTF-8 字节长度 + UTF-8 字节）。"""
        return self.read_std_string_bytes().decode("utf-8", errors="surrogateescape")

    def read_byte_vec(self) -> bytes:
        n = self.read_u32()
        return self.read_bytes(n) if n else b""

    def read_class(self) -> tuple[str, int]:
        w = self.read_u16()
        if w == NEW_CLASS_TAG:
            schema = self.read_u16()
            n = self.read_u16()
            name = self.read_bytes(n).decode("ascii")
            self.load_array.append(("class", name, schema))
            return name, schema
        idx = (self.read_u32() & 0x7FFFFFFF) if w == BIG_OBJECT_TAG else (w & 0x7FFF)
        entry = self.load_array[idx]
        return entry[1], entry[2]

    def read_object(self, factory: Callable[[str, int, "Reader"], Any]) -> Any:
        w = self.read_u16()
        if w == NULL_TAG:
            return None
        if w == NEW_CLASS_TAG:
            schema = self.read_u16()
            n = self.read_u16()
            cls_name = self.read_bytes(n).decode("ascii")
            self.load_array.append(("class", cls_name, schema))
        elif w == BIG_OBJECT_TAG:
            tag = self.read_u32()
            if not (tag & BIG_CLASS_MASK):
                return self.load_array[tag]
            cls_name, schema = self.load_array[tag & 0x7FFFFFFF][1:]
        elif not (w & CLASS_TAG_MASK):
            return self.load_array[w]
        else:
            cls_name, schema = self.load_array[w & 0x7FFF][1:]
        obj = factory(cls_name, schema, self)
        self.load_array.append(obj)
        obj.read_from(self)
        return obj


class Writer:
    """顺序写入器，维护 MFC m_pStoreMap 类/对象索引表。"""

    def __init__(self, archive_version: int) -> None:
        self._buf = bytearray()
        self.archive_version = int(archive_version)
        self.store_array: list[Any] = [None]
        self._class_index: dict[str, int] = {}

    @property
    def pos(self) -> int:
        return len(self._buf)

    def to_bytes(self) -> bytes:
        return bytes(self._buf)

    def write_bytes(self, data: bytes) -> None:
        self._buf += data

    def write_u8(self, v: int) -> None:
        self._buf.append(v & 0xFF)

    def write_u16(self, v: int) -> None:
        self._buf += struct.pack("<H", v & 0xFFFF)

    def write_u32(self, v: int) -> None:
        self._buf += struct.pack("<I", v & 0xFFFFFFFF)

    def write_i32(self, v: int) -> None:
        self._buf += struct.pack("<i", v)

    def write_f64(self, v: float) -> None:
        self._buf += struct.pack("<d", v)

    def write_guid(self, g: bytes) -> None:
        if len(g) != 16:
            raise CArchiveError(f"GUID 长度必须为 16 字节，实际 {len(g)}")
        self._buf += g

    def write_count(self, n: int) -> None:
        if n < U16_MAX:
            self.write_u16(n)
        else:
            self.write_u16(U16_MAX)
            self.write_u32(n)

    def write_cstring(self, s: str) -> None:
        """写入 MFC CStringW（空串为单字节 0x00，支持短/长串）。"""
        if not s:
            self.write_u8(0)
            return
        raw = s.encode("utf-16-le", errors="surrogatepass")
        n_chars = len(raw) // 2
        self.write_bytes(b"\xff\xfe\xff")
        if n_chars < 0xFF:
            self.write_u8(n_chars)
        elif n_chars < U16_MAX:
            self.write_u8(0xFF)
            self.write_u16(n_chars)
        else:
            self.write_u8(0xFF)
            self.write_u16(U16_MAX)
            self.write_u32(n_chars)
        self.write_bytes(raw)

    def write_std_wstring(self, s: str) -> None:
        raw = s.encode("utf-8", errors="surrogateescape") if s else b""
        self.write_u16(len(raw))
        self.write_bytes(raw)

    def write_byte_vec(self, data: bytes) -> None:
        self.write_u32(len(data))
        self.write_bytes(data)

    def write_class(self, cls_name: str, schema: int) -> None:
        if cls_name not in self._class_index:
            self.write_u16(NEW_CLASS_TAG)
            self.write_u16(schema)
            raw = cls_name.encode("ascii")
            self.write_u16(len(raw))
            self.write_bytes(raw)
            self.store_array.append(("class", cls_name, schema))
            self._class_index[cls_name] = len(self.store_array) - 1
        else:
            self.write_u16(CLASS_TAG_MASK | self._class_index[cls_name])

    def write_object(self, obj: Any) -> None:
        for idx, entry in enumerate(self.store_array):
            if entry is obj:
                self.write_u16(idx)
                return
        self.write_class(obj.class_name, obj.schema)
        self.store_array.append(obj)
        obj.write_to(self)
