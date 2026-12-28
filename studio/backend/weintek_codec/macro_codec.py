# -*- coding: utf-8 -*-
"""Clean-Room 宏指令 (CMacroObject) 跨版本解析与门禁校验模块。

设计说明：
  - 100% Clean-Room 自研，零依赖 superebpro-mcp-main；
  - 兼容 0x1D7 (6.10.01.303) 与 0x1EC (6.10.02.x) 宏存储布局；
  - 未证实的调度触发/周期字节诚实返回 None，绝不编造。
"""
from __future__ import annotations

import re
import struct
from dataclasses import asdict, dataclass
from typing import Any, Sequence

_CMACRO_TAG = b"\xff\xff\x01\x00\x0c\x00CMacroObject"


@dataclass
class MacroInfo:
    sequence: int
    name: str
    source: str
    schedule: str | None = None
    periodic_ms: int | None = None
    start_offset: int = 0
    end_offset: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _read_afx_cstr_w(buf: bytes, pos: int) -> tuple[str, int] | None:
    """读取 MFC CStringW（兼容短串 <0xFF 与长串 0xFF + u16）。"""
    if pos + 4 > len(buf) or buf[pos : pos + 3] != b"\xff\xfe\xff":
        return None
    n = buf[pos + 3]
    cur = pos + 4
    if n == 0xFF:
        if cur + 2 > len(buf):
            return None
        n = struct.unpack_from("<H", buf, cur)[0]
        cur += 2
        if n == 0xFFFF:
            if cur + 4 > len(buf):
                return None
            n = struct.unpack_from("<I", buf, cur)[0]
            cur += 4
    end = cur + n * 2
    if end > len(buf):
        return None
    try:
        s = buf[cur:end].decode("utf-16-le", errors="replace")
    except Exception:
        return None
    return s, end


def _clean_source(s: str) -> str:
    return (s or "").replace("\r\n", "\n").replace("\r", "\n").replace("\ufffd", "").strip()


def _clean_name(s: str) -> str:
    return "".join(ch for ch in (s or "") if ch.isprintable() and ch != "\ufffd").strip()


def parse_macros(stream: bytes, archive_version: int = 492) -> list[MacroInfo]:
    """解析 .cmtp/.emtp 明文流中的全部 CMacroObject 宏指令。"""
    _ = archive_version
    tag_pos = stream.find(_CMACRO_TAG)
    if tag_pos < 2:
        return []
    expected_count = struct.unpack_from("<H", stream, tag_pos - 2)[0]
    if expected_count == 0 or expected_count > 513:
        return []

    macros: list[MacroInfo] = []
    pos = tag_pos + len(_CMACRO_TAG)
    end_limit = len(stream)
    seq = 0
    # 实测每个 CMacroObject 依次包含: 标志字节 + CStringW(name) + CStringW(source)
    while len(macros) < expected_count and pos < end_limit - 8:
        name_hdr = stream.find(b"\xff\xfe\xff", pos, min(end_limit, pos + 4096))
        if name_hdr < 0:
            break
        r_name = _read_afx_cstr_w(stream, name_hdr)
        if r_name is None:
            pos = name_hdr + 3
            continue
        name, after_name = r_name
        # 紧随 name 之后应为 source CStringW（含 "macro_command"）
        if after_name + 4 > end_limit or stream[after_name : after_name + 3] != b"\xff\xfe\xff":
            pos = name_hdr + 3
            continue
        r_src = _read_afx_cstr_w(stream, after_name)
        if r_src is None:
            pos = name_hdr + 3
            continue
        src, after_src = r_src
        if "macro_command" not in src:
            pos = name_hdr + 3
            continue
        macros.append(
            MacroInfo(
                sequence=seq,
                name=_clean_name(name) or f"Macro_{seq}",
                source=_clean_source(src),
                schedule=None,
                periodic_ms=None,
                start_offset=name_hdr,
                end_offset=after_src,
            )
        )
        seq += 1
        pos = after_src
    return macros


def validate_macros(macros: Sequence[dict[str, Any] | MacroInfo]) -> dict[str, Any]:
    """伯途同款宏指令门禁校验。"""
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    seen_slots: set[int] = set()

    for idx, raw_item in enumerate(macros):
        item = raw_item.to_dict() if isinstance(raw_item, MacroInfo) else dict(raw_item)
        seq = item.get("sequence", idx)
        try:
            seq_i = int(seq)
        except Exception:
            seq_i = -1
        if not (0 <= seq_i <= 512):
            errors.append({"code": "MACRO_SLOT_INVALID", "index": idx, "sequence": seq, "message": f"宏槽位须在 0..512，实际 {seq}"})
        elif seq_i in seen_slots:
            errors.append({"code": "MACRO_SLOT_DUPLICATE", "index": idx, "sequence": seq_i, "message": f"宏槽位重复: {seq_i}"})
        seen_slots.add(seq_i)

        src = str(item.get("source") or "").strip()
        if not src:
            errors.append({"code": "MACRO_EMPTY_SOURCE", "index": idx, "sequence": seq_i, "message": "宏源码为空"})
        else:
            starts = len(re.findall(r"(?im)^\s*macro_command\b", src))
            ends = len(re.findall(r"(?im)^\s*end\s+macro_command\b", src))
            if starts == 0 or ends == 0 or starts != ends:
                errors.append({
                    "code": "MACRO_SYNTAX_UNBALANCED",
                    "index": idx,
                    "sequence": seq_i,
                    "message": f"macro_command ({starts}) 与 end macro_command ({ends}) 未成对闭合",
                })

        p_ms = item.get("periodic_ms")
        if p_ms is not None:
            try:
                p_val = int(p_ms)
                if p_val < 100 or (p_val % 100 != 0):
                    warnings.append({
                        "code": "MACRO_PERIODIC_MS_WARN",
                        "index": idx,
                        "sequence": seq_i,
                        "periodic_ms": p_val,
                        "message": f"周期执行时间 {p_val}ms 建议 >=100ms 且为 100ms 整数倍",
                    })
            except Exception:
                warnings.append({"code": "MACRO_PERIODIC_MS_WARN", "index": idx, "sequence": seq_i, "message": f"非法周期值 {p_ms!r}"})

    return {
        "ok": len(errors) == 0,
        "macro_count": len(macros),
        "errors": errors,
        "warnings": warnings,
    }
