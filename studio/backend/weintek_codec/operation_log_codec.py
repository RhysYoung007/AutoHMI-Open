# -*- coding: utf-8 -*-
"""Clean-Room 全局操作日志 (Operation Log / Section17.a) 结构化读写编解码器（V2-Phase3B-Fix）。

单变量 A/B 与全量语料实证（pure_oplog_off.cmtp vs pure_oplog_on.cmtp + 42 官方模板 + 93 实机工程）：
  - 位置：紧跟 MacroSlotTable（256/513 槽）末尾之后的 Section17.a 结构；
  - 字段语义（与 emtp_toolkit Section17CloudAndFonts.a_* 100% 对齐）：
      [+0..+1]  u16 a_ver            (版本 1..6；老 .emtp 常见 2/3，cMT X 常见 5)
      [+2]      u8  a_v1_b           (仅 a_ver == 1 存在)
      [+p]      u8  a_enabled        (0=关闭, 1=启用；pure_oplog_off/on 0x3BD046 实证单字节变化)
      [+p+1..4] u32 max_records      (最大保存条数上限，如 1000 / 1200 / 5000 / 10000)
      [+p+5]    u8  flags_b1         (扩展/存储标志位，0 或 1)
      [+p+6]    u8  flags_b2         (仅 a_ver >= 2，常为 0xFF)
      [+q..]    WtkPlcAddress a_addr (控制/通知寄存器地址，如 Local HMI LW-0 / LW-200 或 本机屏 LW-510)
"""
from __future__ import annotations

import struct
from dataclasses import asdict, dataclass
from typing import Any

# 向后兼容保留常量名（不再依赖硬编码单版本签名）
OPLOG_SIG_PRE = bytes.fromhex("fffeff0130000500")
OPLOG_SIG_POST = bytes.fromhex("e803000000ff09004c6f63616c20484d49")

_MACRO_SLOT_TAIL_0 = b"\xff\xfe\xff\x01\x30\x00"
_MACRO_SLOT_TAIL_EMPTY = b"\xff\xfe\xff\x00"
_UTC_SIG = "(UTC".encode("utf-16-le")

_STORAGE_CODE_TO_NAME: dict[int, str] = {
    0xFF: "hmi_memory",
    0: "usb1",
    1: "usb2",
    2: "sd_card",
}
_STORAGE_NAME_TO_CODE: dict[str, int] = {v: k for k, v in _STORAGE_CODE_TO_NAME.items()}

OPLOG_CALIBRATION_META: dict[str, Any] = {
    "section": "Section17.a (immediately after MacroSlotTable)",
    "a_ver_supported": [1, 2, 3, 4, 5, 6],
    "fields": {
        "a_enabled": "u8 (0=disabled, 1=enabled; verified by pure_oplog_off vs pure_oplog_on @0x3BD046)",
        "max_records": "u32 (e.g. 1000/1200/5000/10000; Section17.a_u32)",
        "flags_b1": "u8 (0 or 1; Section17.a_b1)",
        "flags_b2": "u8 (a_ver>=2; 0xFF=hmi_memory, 0=usb1, 1=usb2, 2=sd_card; verified by PLC1_EC102 vs 历史资料.cmtp)",
        "control_addr": "WtkPlcAddress (e.g. Local HMI LW-0/LW-200 or 本机屏 LW-510; Section17.a_addr)",
    },
    "corpus_coverage_verified": "42/42 official templates + 93/93 real projects",
}


@dataclass
class OperationLogSettings:
    enabled: bool
    max_records: int = 1000
    flags_b1: int = 0
    flags_b2: int | None = 255
    control_device: str = "Local HMI"
    control_reg_code: int = 8
    control_address: str = "0"
    a_ver: int = 5
    offset: int = 0
    storage_location: str = "hmi_memory"

    @property
    def retention_limit(self) -> str:
        """向后兼容别名：返回真实 max_records 字符串（不再误读 LW 控制地址）。"""
        return str(self.max_records)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["retention_limit"] = self.retention_limit
        return d


def _is_valid_utf8_label(raw: bytes) -> str | None:
    if not raw:
        return None
    try:
        txt = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if not txt or any(ord(ch) < 32 or ord(ch) == 127 for ch in txt):
        return None
    return txt


def _locate_macro_table_end(stream: bytes, hi: int) -> int:
    """定位 MacroSlotTable 尾部（4 连续固定步长空槽：13B 步长 '0' 或 11B 步长空串）。"""
    for sig, stride in ((_MACRO_SLOT_TAIL_0, 13), (_MACRO_SLOT_TAIL_EMPTY, 11)):
        pos = hi
        while True:
            i = stream.rfind(sig, 0, pos)
            if i < stride * 3:
                break
            if (
                stream[i - stride : i - stride + len(sig)] == sig
                and stream[i - stride * 2 : i - stride * 2 + len(sig)] == sig
                and stream[i - stride * 3 : i - stride * 3 + len(sig)] == sig
            ):
                return i + len(sig)
            pos = i
    return -1


def _try_parse_sec17_a_at(stream: bytes, off: int, hi: int) -> dict[str, Any] | None:
    if off < 0 or off + 22 >= hi:
        return None
    a_ver = struct.unpack_from("<H", stream, off)[0]
    if not (1 <= a_ver <= 6):
        return None
    p = off + 2 + (1 if a_ver == 1 else 0)
    if p + 8 >= hi:
        return None
    a_en = stream[p]
    if a_en not in (0, 1):
        return None
    a_u32 = struct.unpack_from("<I", stream, p + 1)[0]
    if not (0 <= a_u32 <= 10_000_000):
        return None
    a_b1 = stream[p + 5]
    if a_b1 > 15:
        return None
    a_b2 = stream[p + 6] if a_ver >= 2 else None
    q = p + 6 + (1 if a_ver >= 2 else 0)
    if q + 12 >= hi:
        return None

    # WtkPlcAddress: <u16 plc_len><utf8 plc_name><u8 reg_code><u16 addr_len><ascii addr><u8 is_tag>
    plen = struct.unpack_from("<H", stream, q)[0]
    if not (2 <= plen <= 64) or q + 2 + plen + 6 >= hi:
        return None
    pname = _is_valid_utf8_label(stream[q + 2 : q + 2 + plen])
    if pname is None:
        return None
    reg_code = stream[q + 2 + plen]
    alen = struct.unpack_from("<H", stream, q + 3 + plen)[0]
    if not (1 <= alen <= 64) or q + 5 + plen + alen + 6 >= hi:
        return None
    addr_raw = stream[q + 5 + plen : q + 5 + plen + alen]
    if not all(32 <= b < 127 for b in addr_raw):
        return None
    is_tag = stream[q + 5 + plen + alen]
    if is_tag not in (0, 1):
        return None

    return {
        "off": off,
        "a_ver": a_ver,
        "en_off": p,
        "u32_off": p + 1,
        "b1_off": p + 5,
        "b2_off": (p + 6) if a_ver >= 2 else -1,
        "addr_off": q,
        "addr_len_off": q + 3 + plen,
        "addr_str_off": q + 5 + plen,
        "addr_str_len": alen,
        "enabled": bool(a_en),
        "max_records": int(a_u32),
        "flags_b1": int(a_b1),
        "flags_b2": int(a_b2) if a_b2 is not None else None,
        "control_device": pname,
        "control_reg_code": int(reg_code),
        "control_address": addr_raw.decode("ascii"),
    }


def _find_sec17_a(stream: bytes) -> dict[str, Any] | None:
    utc = stream.find(_UTC_SIG)
    hi = utc if utc > 0 else len(stream)
    anchor = _locate_macro_table_end(stream, hi)
    if anchor > 0:
        # 优先紧邻 MacroSlotTable 尾部精准命中，其次在 16KB 窗口内搜索（兼容带密码宏槽后置串）
        direct = _try_parse_sec17_a_at(stream, anchor, hi)
        if direct is not None:
            return direct
        end_s = min(hi - 20, anchor + 16384)
        for off in range(anchor, end_s):
            hit = _try_parse_sec17_a_at(stream, off, hi)
            if hit is not None:
                return hit

    # 回退：在无 (UTC 锚点或非标准宏槽的极少数老工程中，反向扫描含已知设备名的 Section17.a
    for dev_sig in (b"\x09\x00Local HMI", "本机屏".encode("utf-8"), "本机HMI".encode("utf-8")):
        pos = hi
        while True:
            idx = stream.rfind(dev_sig, 0, pos)
            if idx < 16:
                break
            q = idx if dev_sig.startswith(b"\x09\x00") else (idx - 2)
            for back in (9, 8, 10):
                hit = _try_parse_sec17_a_at(stream, q - back, hi)
                if hit is not None and hit["addr_off"] == q:
                    return hit
            pos = idx
    return None


def read_operation_log_settings(stream: bytes) -> OperationLogSettings | None:
    """从 Section17.a 结构化读取全局操作日志开关、最大条数上限与控制寄存器地址。"""
    rec = _find_sec17_a(stream)
    if rec is None:
        return None
    b2_val = rec["flags_b2"]
    storage_loc = _STORAGE_CODE_TO_NAME.get(b2_val, f"storage_code_{b2_val}") if b2_val is not None else "hmi_memory"
    return OperationLogSettings(
        enabled=rec["enabled"],
        max_records=rec["max_records"],
        flags_b1=rec["flags_b1"],
        flags_b2=b2_val,
        control_device=rec["control_device"],
        control_reg_code=rec["control_reg_code"],
        control_address=rec["control_address"],
        a_ver=rec["a_ver"],
        offset=rec["off"],
        storage_location=storage_loc,
    )


def patch_operation_log_settings(
    stream: bytes,
    *,
    enabled: bool = True,
    max_records: int | None = None,
    retention_limit: int | str | None = None,
    control_address: str | None = None,
    flags_b1: int | None = None,
    storage_location: str | None = None,
) -> tuple[bytes, OperationLogSettings]:
    """原位微创修补全局操作日志开关（a_enabled）、最大保存条数（a_u32）与可选控制地址（a_addr）。

    注意：retention_limit 作为 max_records 的兼容别名仅修改 u32 max_records（定长 4B，零字节偏移），
    不再错误篡改 WtkPlcAddress 控制寄存器地址。
    """
    rec = _find_sec17_a(stream)
    if rec is None:
        raise ValueError("OPLOG_SECTION17_NOT_FOUND: 未在流中定位到 Section17.a 全局操作日志结构")
    buf = bytearray(stream)
    buf[rec["en_off"]] = 1 if enabled else 0

    eff_max = max_records
    if eff_max is None and retention_limit is not None:
        rstr = str(retention_limit).strip()
        if not rstr.isdigit():
            raise ValueError(f"OPLOG_MAX_RECORDS_INVALID: 非法最大条数 {retention_limit!r}")
        eff_max = int(rstr)
    if eff_max is not None:
        val = int(eff_max)
        if not (1 <= val <= 10_000_000):
            raise ValueError(f"OPLOG_MAX_RECORDS_OUT_OF_RANGE: 最大条数需在 1..10000000 之间 ({val})")
        struct.pack_into("<I", buf, rec["u32_off"], val)

    if flags_b1 is not None:
        fb1 = int(flags_b1)
        if not (0 <= fb1 <= 15):
            raise ValueError(f"OPLOG_FLAGS_B1_INVALID: {fb1}")
        buf[rec["b1_off"]] = fb1

    if storage_location is not None:
        sl_key = str(storage_location).strip().lower()
        if sl_key not in _STORAGE_NAME_TO_CODE:
            raise ValueError(f"OPLOG_STORAGE_INVALID: 不支持的存储介质 {storage_location!r}（支持 hmi_memory/usb1/usb2/sd_card）")
        if rec["b2_off"] >= 0:
            buf[rec["b2_off"]] = _STORAGE_NAME_TO_CODE[sl_key]

    if control_address is not None:
        cstr = str(control_address).strip()
        # 允许传 "LW-310" / "LW310" / "310"（默认保持原 reg_code）
        if cstr.upper().startswith("LW"):
            cstr = cstr[2:].lstrip("-")
        if not cstr or len(cstr) > 32 or not all(32 <= ord(c) < 127 for c in cstr):
            raise ValueError(f"OPLOG_CTRL_ADDR_INVALID: 非法控制地址 {control_address!r}")
        new_ab = cstr.encode("ascii")
        old_start = rec["addr_str_off"]
        old_end = old_start + rec["addr_str_len"]
        struct.pack_into("<H", buf, rec["addr_len_off"], len(new_ab))
        buf[old_start:old_end] = new_ab

    new_stream = bytes(buf)
    verified = read_operation_log_settings(new_stream)
    if verified is None or verified.enabled != bool(enabled):
        raise RuntimeError("OPLOG_VERIFY_FAILED: 操作日志回读校验失败")
    if eff_max is not None and verified.max_records != int(eff_max):
        raise RuntimeError(f"OPLOG_VERIFY_FAILED: max_records 回读不符 ({verified.max_records} != {eff_max})")
    return new_stream, verified


__all__ = [
    "OPLOG_CALIBRATION_META",
    "OPLOG_SIG_POST",
    "OPLOG_SIG_PRE",
    "OperationLogSettings",
    "patch_operation_log_settings",
    "read_operation_log_settings",
]
