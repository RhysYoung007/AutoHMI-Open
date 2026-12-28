# -*- coding: utf-8 -*-
"""EasyBuilder Pro (.cmtp/.emtp) 容器层 Clean-Room 编解码器。

原理参考：Apache-2.0 许可公开文档（langsisi/ebpro_hmi_mcp）。
零依赖 superebpro-mcp-main；AES-128-ECB 密钥仅从环境变量 WEINVIEW_CMTP_AES_KEY 读取。

容器头结构：
  <u32 format>             主格式码（如 0x1D7 / 0x1EC 等）
  b"\\xff\\xfe\\xff"       CStringW 魔数
  <u8 ver_len>             版本字符串字符数
  <utf-16-le version>      版本字符串（2 * ver_len 字节）
  <u32 format2>            次格式码
  <u32 blob_len>           密文长度（仅 format >= 0xEC）
  <blob>                   AES-128-ECB 密文（format >= 0xEC）或明文流
"""
from __future__ import annotations

import os
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from Crypto.Cipher import AES

MAGIC = b"\xff\xfe\xff"
TAIL_MARKER = 0x54  # 'T'
ENCRYPTED_MIN_FORMAT = 0xEC
AES_KEY_ENV = "WEINVIEW_CMTP_AES_KEY"


class ContainerError(ValueError):
    """容器头、填充或加解密校验失败。"""


@dataclass(frozen=True)
class ContainerInfo:
    format: int
    format2: int
    version: str
    header_len: int
    blob_len: int
    encrypted: bool
    archive_version: int

    def build_header(self, blob_len: int | None = None) -> bytes:
        ver_bytes = self.version.encode("utf-16-le")
        head = (
            struct.pack("<I", self.format)
            + MAGIC
            + bytes([len(ver_bytes) // 2])
            + ver_bytes
            + struct.pack("<I", self.format2)
        )
        if self.encrypted:
            eff_len = self.blob_len if blob_len is None else int(blob_len)
            head += struct.pack("<I", eff_len)
        return head


@dataclass
class ContainerFile:
    info: ContainerInfo
    stream: bytes
    raw_len: int = 0
    trailing_zeros: int = 0

    def with_stream(self, new_stream: bytes) -> "ContainerFile":
        return ContainerFile(
            info=self.info,
            stream=bytes(new_stream),
            raw_len=self.raw_len,
            trailing_zeros=0,
        )


def _load_aes_key() -> bytes:
    raw = os.environ.get(AES_KEY_ENV, "")
    key = raw.encode("utf-8")
    if len(key) != 16:
        raise ContainerError(f"环境变量 {AES_KEY_ENV} 未设置或长度非 16 字节")
    return key


def compute_archive_version(fmt: int, fmt2: int = 0) -> int:
    """EBPro 格式码到内部 CArchive 版本的归一化规则。"""
    if 60 <= fmt <= 64:
        return 43
    if fmt == 316 and fmt2 == 334:
        return 335
    return fmt


def parse_header(raw: bytes) -> ContainerInfo:
    """解析 .cmtp/.emtp 文件头，不执行解密。"""
    if len(raw) < 12:
        raise ContainerError(f"容器过短: {len(raw)} bytes")
    fmt = struct.unpack_from("<I", raw, 0)[0]
    if raw[4:7] != MAGIC:
        raise ContainerError(f"容器魔数异常: {raw[4:8].hex()} (期望 fffeff<len>)")
    ver_chars = raw[7]
    ver_end = 8 + ver_chars * 2
    if ver_end + 4 > len(raw):
        raise ContainerError("容器版本字符串被截断")
    version = raw[8:ver_end].decode("utf-16-le")
    fmt2 = struct.unpack_from("<I", raw, ver_end)[0]
    encrypted = fmt >= ENCRYPTED_MIN_FORMAT
    if not encrypted:
        hdr_len = ver_end + 4
        return ContainerInfo(
            format=fmt,
            format2=fmt2,
            version=version,
            header_len=hdr_len,
            blob_len=len(raw) - hdr_len,
            encrypted=False,
            archive_version=compute_archive_version(fmt, fmt2),
        )
    if ver_end + 8 > len(raw):
        raise ContainerError("容器 blob_len 字段被截断")
    blob_len = struct.unpack_from("<I", raw, ver_end + 4)[0]
    return ContainerInfo(
        format=fmt,
        format2=fmt2,
        version=version,
        header_len=ver_end + 8,
        blob_len=blob_len,
        encrypted=True,
        archive_version=compute_archive_version(fmt, fmt2),
    )


def pad_stream(stream: bytes) -> bytes:
    """按 EBPro 规则追加 0x54('T') 并补 0x00 至 16 字节整数倍。"""
    rem = (len(stream) + 1) % 16
    zeros = (16 - rem) % 16
    return stream + bytes([TAIL_MARKER]) + (b"\x00" * zeros)


def unpad_stream(padded: bytes) -> tuple[bytes, int]:
    """去除尾部 0x54('T') + 0x00 填充，返回 (明文流, 尾部零字节数)。"""
    if not padded:
        return b"", 0
    idx = len(padded) - 1
    zeros = 0
    while idx >= 0 and padded[idx] == 0x00 and zeros < 15:
        idx -= 1
        zeros += 1
    if idx >= 0 and padded[idx] == TAIL_MARKER:
        return padded[:idx], zeros
    raise ContainerError(f"容器 AES 尾部填充非法: tail={padded[-16:].hex()}")


def probe_file(path: str | Path) -> dict[str, Any]:
    """仅读取容器头元信息（零解密、零修改）。"""
    p = Path(path)
    with p.open("rb") as f:
        head = f.read(128)
    size = p.stat().st_size
    if len(head) < 12:
        raise ContainerError(f"文件过短: {size} bytes")
    fmt = struct.unpack_from("<I", head, 0)[0]
    if head[4:7] != MAGIC:
        raise ContainerError(f"魔数异常: {head[4:8].hex()}")
    ver_chars = head[7]
    ver_end = 8 + ver_chars * 2
    version = head[8:ver_end].decode("utf-16-le")
    fmt2 = struct.unpack_from("<I", head, ver_end)[0]
    encrypted = fmt >= ENCRYPTED_MIN_FORMAT
    blob_len = struct.unpack_from("<I", head, ver_end + 4)[0] if encrypted else size - (ver_end + 4)
    hdr_len = ver_end + (8 if encrypted else 4)
    return {
        "path": str(p),
        "file_bytes": size,
        "format": fmt,
        "format_hex": f"0x{fmt:X}",
        "format2": fmt2,
        "version": version,
        "encrypted": encrypted,
        "header_len": hdr_len,
        "blob_len": blob_len,
        "archive_version": compute_archive_version(fmt, fmt2),
    }


def unpack_bytes(raw: bytes) -> ContainerFile:
    """解包 .cmtp/.emtp 原始字节为 ContainerFile。"""
    info = parse_header(raw)
    blob = raw[info.header_len:]
    if len(blob) != info.blob_len:
        raise ContainerError(f"blob_len={info.blob_len} 与实际密文长度 {len(blob)} 不符")
    if not info.encrypted:
        return ContainerFile(info=info, stream=blob, raw_len=len(raw), trailing_zeros=0)
    if len(blob) % 16 != 0:
        raise ContainerError(f"AES 密文长度非 16 字节对齐: {len(blob)}")
    cipher = AES.new(_load_aes_key(), AES.MODE_ECB)
    padded = cipher.decrypt(blob)
    stream, zeros = unpad_stream(padded)
    return ContainerFile(info=info, stream=stream, raw_len=len(raw), trailing_zeros=zeros)


def unpack_file(path: str | Path) -> ContainerFile:
    """读取并解包 .cmtp/.emtp 文件。"""
    return unpack_bytes(Path(path).read_bytes())


def pack_bytes(cf: ContainerFile) -> bytes:
    """将 ContainerFile 重打包为 .cmtp/.emtp 字节流。"""
    if not cf.info.encrypted:
        data = bytes(cf.stream)
        return cf.info.build_header(blob_len=len(data)) + data
    padded = pad_stream(bytes(cf.stream))
    cipher = AES.new(_load_aes_key(), AES.MODE_ECB)
    ct = cipher.encrypt(padded)
    return cf.info.build_header(blob_len=len(ct)) + ct


def save_file(cf: ContainerFile, out_path: str | Path) -> Path:
    """将 ContainerFile 写入目标路径。"""
    dst = Path(out_path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(pack_bytes(cf))
    return dst
