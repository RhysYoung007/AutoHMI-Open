# -*- coding: utf-8 -*-
"""Clean-Room 威纶通 EBPro 绝对地址 PLC 驱动与寄存器真值表。

数据来源：
  1. 本机 EBPro 6.10.02.497 安装目录 devicetype.def 与 driver/win32/*.dll；
  2. P0/P1-A 实机 EBPro 6.10.02.497 编译校验（0 错误）结果。

重要勘误：
  - 西门子 S7-200 SMART (Ethernet) 的真实 driver_id 为 427（而非某些外部库里的 381，381 为 Crouzet M3）。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class RegAreaSpec:
    name: str
    code: int
    is_bit: bool
    radix: str = "D"           # "D"=十进制, "O"=八进制, "H"=十六进制
    fmt_kind: str = "NUM"      # "NUM" | "OCT_BIT"(DDDDDo) | "DEC_WORD_BIT"(DDDDDdd) | "HEX_WORD_BIT"(DDDDDh)
    min_addr: int = 0
    max_addr: int = 65535
    readonly: bool = False


@dataclass(frozen=True)
class DriverRegSpec:
    key: str
    display_name: str
    driver_id: int
    default_port: int
    default_station: int
    dll_name: str
    areas: dict[str, RegAreaSpec]
    aliases: tuple[str, ...] = ()

    def find_area(self, area_name: str) -> RegAreaSpec | None:
        up = area_name.strip().upper()
        for k, v in self.areas.items():
            if k.upper() == up:
                return v
        return None


# ── 1. Local HMI (driver_id=255) —— 全部 15 类内部寄存器真值码 ─────────────────
LOCAL_HMI_AREAS: dict[str, RegAreaSpec] = {
    # 位地址（8 类）
    "LB": RegAreaSpec("LB", 0x00, True, "D", "NUM", 0, 12895),
    "PLB": RegAreaSpec("PLB", 0x97, True, "D", "NUM", 0, 12399),
    "LW_Bit": RegAreaSpec("LW_Bit", 0x8F, True, "D", "DEC_WORD_BIT", 0, 1290015),
    "PLW_Bit": RegAreaSpec("PLW_Bit", 0x99, True, "D", "DEC_WORD_BIT", 0, 1230015),
    "RW_Bit": RegAreaSpec("RW_Bit", 0x8C, True, "H", "HEX_WORD_BIT", 0, 524287),
    "RW_A_Bit": RegAreaSpec("RW_A_Bit", 0x90, True, "H", "HEX_WORD_BIT", 0, 65535),
    "PRW_Bit": RegAreaSpec("PRW_Bit", 0x9B, True, "D", "DEC_WORD_BIT", 0, 52428715),
    "RBI": RegAreaSpec("RBI", 0x78, True, "H", "HEX_WORD_BIT", 0, 65535),
    # 字地址（7 类）
    "LW": RegAreaSpec("LW", 0x08, False, "D", "NUM", 0, 12900),
    "PLW": RegAreaSpec("PLW", 0x98, False, "D", "NUM", 0, 12300),
    "RW": RegAreaSpec("RW", 0x8D, False, "D", "NUM", 0, 524287),
    "RW_A": RegAreaSpec("RW_A", 0x8E, False, "D", "NUM", 0, 65535),
    "PRW": RegAreaSpec("PRW", 0x9A, False, "D", "NUM", 0, 524287),
    "RWI": RegAreaSpec("RWI", 0x79, False, "D", "NUM", 0, 65535),
    **{f"EM{i}": RegAreaSpec(f"EM{i}", 0x09 + i, False, "D", "NUM", 0, 1073741823) for i in range(16)},
}

# ── 2. Modbus TCP/IP (driver_id=58) ───────────────────────────────────────────
MODBUS_TCP_AREAS: dict[str, RegAreaSpec] = {
    "1x": RegAreaSpec("1x", 0x01, True, "D", "NUM", 1, 65535, readonly=True),
    "0x": RegAreaSpec("0x", 0x02, True, "D", "NUM", 1, 65535),
    "3x_Bit": RegAreaSpec("3x_Bit", 0x04, True, "D", "DEC_WORD_BIT", 1, 65535, readonly=True),
    "4x_Bit": RegAreaSpec("4x_Bit", 0x05, True, "D", "DEC_WORD_BIT", 1, 65535),
    "3x": RegAreaSpec("3x", 0x09, False, "D", "NUM", 1, 65535, readonly=True),
    "4x": RegAreaSpec("4x", 0x0B, False, "D", "NUM", 1, 65535),
}

# ── 3. Siemens S7-1200/S7-1500 Absolute (driver_id=477) ───────────────────────
S7_1200_1500_AREAS: dict[str, RegAreaSpec] = {
    "I": RegAreaSpec("I", 0x01, True, "D", "OCT_BIT", 0, 65535, readonly=True),
    "Q": RegAreaSpec("Q", 0x02, True, "D", "OCT_BIT", 0, 65535),
    "M": RegAreaSpec("M", 0x03, True, "D", "OCT_BIT", 0, 65535),
    "IB": RegAreaSpec("IB", 0xE6, False, "D", "NUM", 0, 65535, readonly=True),
    "IW": RegAreaSpec("IW", 0x6A, False, "D", "NUM", 0, 65533, readonly=True),
    "ID": RegAreaSpec("ID", 0xFD, False, "D", "NUM", 0, 65531, readonly=True),
    "QB": RegAreaSpec("QB", 0xE8, False, "D", "NUM", 0, 65535),
    "QW": RegAreaSpec("QW", 0x6B, False, "D", "NUM", 0, 65533),
    "QD": RegAreaSpec("QD", 0xFE, False, "D", "NUM", 0, 65531),
    "MB": RegAreaSpec("MB", 0x71, False, "D", "NUM", 0, 65535),
    "MW": RegAreaSpec("MW", 0x6C, False, "D", "NUM", 0, 65533),
    "MD": RegAreaSpec("MD", 0xE4, False, "D", "NUM", 0, 65531),
    **{f"DB{i}": RegAreaSpec(f"DB{i}", 0x04 + i, False, "D", "NUM", 0, 65535) for i in range(1, 21)},
}

# ── 4. Mitsubishi FX5U - Binary Mode (Ethernet, driver_id=278) ────────────────
MITSUBISHI_FX5U_AREAS: dict[str, RegAreaSpec] = {
    "D_Bit": RegAreaSpec("D_Bit", 0x01, True, "D", "DEC_WORD_BIT", 0, 7999),
    "M": RegAreaSpec("M", 0x90, True, "D", "NUM", 0, 32767),
    "SM": RegAreaSpec("SM", 0x91, True, "D", "NUM", 0, 9999, readonly=True),
    "X": RegAreaSpec("X", 0x9C, True, "O", "NUM", 0, 1023, readonly=True),
    "Y": RegAreaSpec("Y", 0x9D, True, "O", "NUM", 0, 1023),
    "B": RegAreaSpec("B", 0xA0, True, "H", "NUM", 0, 32767),
    "D": RegAreaSpec("D", 0xA8, False, "D", "NUM", 0, 7999),
    "SD": RegAreaSpec("SD", 0xA9, False, "D", "NUM", 0, 11999, readonly=True),
    "R": RegAreaSpec("R", 0xAF, False, "D", "NUM", 0, 32767),
    "W": RegAreaSpec("W", 0xB4, False, "H", "NUM", 0, 32767),
}

# ── 5. Mitsubishi QJ71E71 / MELSEC-Q (Ethernet, driver_id=122 / 500) ──────────
MITSUBISHI_Q_AREAS: dict[str, RegAreaSpec] = {
    "D_Bit": RegAreaSpec("D_Bit", 0x01, True, "D", "DEC_WORD_BIT", 0, 4212735),
    "M": RegAreaSpec("M", 0x90, True, "D", "NUM", 0, 61439),
    "SM": RegAreaSpec("SM", 0x91, True, "D", "NUM", 0, 2047, readonly=True),
    "X": RegAreaSpec("X", 0x9C, True, "H", "NUM", 0, 8191, readonly=True),
    "Y": RegAreaSpec("Y", 0x9D, True, "H", "NUM", 0, 8191),
    "B": RegAreaSpec("B", 0xA0, True, "H", "NUM", 0, 8191),
    "D": RegAreaSpec("D", 0xA8, False, "D", "NUM", 0, 4212735),
    "SD": RegAreaSpec("SD", 0xA9, False, "D", "NUM", 0, 2047, readonly=True),
    "R": RegAreaSpec("R", 0xAF, False, "D", "NUM", 0, 3132767),
    "W": RegAreaSpec("W", 0xB4, False, "H", "NUM", 0, 8191),
}

# ── 6. Siemens S7-200 SMART (Ethernet, driver_id=427) ─────────────────────────
S7_200_SMART_AREAS: dict[str, RegAreaSpec] = {
    "I": RegAreaSpec("I", 0x01, True, "D", "OCT_BIT", 0, 1279, readonly=True),
    "Q": RegAreaSpec("Q", 0x02, True, "D", "OCT_BIT", 0, 1279),
    "M": RegAreaSpec("M", 0x03, True, "D", "OCT_BIT", 0, 63),
    "V": RegAreaSpec("V", 0x04, True, "D", "OCT_BIT", 0, 102399),
    "SM": RegAreaSpec("SM", 0x07, True, "D", "OCT_BIT", 0, 2047, readonly=True),
    "MW": RegAreaSpec("MW", 0x0D, False, "D", "NUM", 0, 62),
    "VW": RegAreaSpec("VW", 0x0E, False, "D", "NUM", 0, 102398),
    "VD": RegAreaSpec("VD", 0x22, False, "D", "NUM", 0, 102396),
    "VB": RegAreaSpec("VB", 0x23, False, "D", "NUM", 0, 102399),
    "IB": RegAreaSpec("IB", 0x24, False, "D", "NUM", 0, 1279, readonly=True),
    "QB": RegAreaSpec("QB", 0x25, False, "D", "NUM", 0, 1279),
    "MB": RegAreaSpec("MB", 0x26, False, "D", "NUM", 0, 63),
    "IW": RegAreaSpec("IW", 0x29, False, "D", "NUM", 0, 1278, readonly=True),
    "QW": RegAreaSpec("QW", 0x2A, False, "D", "NUM", 0, 1278),
    "MD": RegAreaSpec("MD", 0x2E, False, "D", "NUM", 0, 60),
}

# ── 7. OMRON CJ/CS/CP (Ethernet - FINS/TCP, driver_id=157) ────────────────────
OMRON_CJ_AREAS: dict[str, RegAreaSpec] = {
    "CIO_Bit": RegAreaSpec("CIO_Bit", 0x01, True, "D", "DEC_WORD_BIT", 0, 32767),
    "H_Bit": RegAreaSpec("H_Bit", 0x02, True, "D", "DEC_WORD_BIT", 0, 32767),
    "A_Bit": RegAreaSpec("A_Bit", 0x03, True, "D", "DEC_WORD_BIT", 0, 32767),
    "D_Bit": RegAreaSpec("D_Bit", 0x04, True, "D", "DEC_WORD_BIT", 0, 32767),
    "W_Bit": RegAreaSpec("W_Bit", 0x05, True, "D", "DEC_WORD_BIT", 0, 32767),
    "H": RegAreaSpec("H", 0x0A, False, "D", "NUM", 0, 32767),
    "D": RegAreaSpec("D", 0x0B, False, "D", "NUM", 0, 32767),
    "CIO": RegAreaSpec("CIO", 0x19, False, "D", "NUM", 0, 32767),
    "A": RegAreaSpec("A", 0x1A, False, "D", "NUM", 0, 32767),
    "W": RegAreaSpec("W", 0x1B, False, "D", "NUM", 0, 32767),
}

# ── 8. Inovance H5U MODBUS TCP/IP (driver_id=582) & H3U Ethernet (299) ────────
INOVANCE_H5U_AREAS: dict[str, RegAreaSpec] = {
    "M": RegAreaSpec("M", 0x01, True, "D", "NUM", 0, 7999),
    "B": RegAreaSpec("B", 0x02, True, "D", "NUM", 0, 32767),
    "S": RegAreaSpec("S", 0x03, True, "D", "NUM", 0, 4096),
    "X": RegAreaSpec("X", 0x04, True, "O", "NUM", 0, 1023, readonly=True),
    "Y": RegAreaSpec("Y", 0x05, True, "O", "NUM", 0, 1023),
    "D": RegAreaSpec("D", 0x06, False, "D", "NUM", 0, 7999),
    "R": RegAreaSpec("R", 0x07, False, "D", "NUM", 0, 32767),
    "D_Bit": RegAreaSpec("D_Bit", 0x10, True, "D", "DEC_WORD_BIT", 0, 7999),
}

INOVANCE_H3U_AREAS: dict[str, RegAreaSpec] = {
    "M": RegAreaSpec("M", 0x01, True, "D", "NUM", 0, 7679),
    "SM": RegAreaSpec("SM", 0x03, True, "D", "NUM", 0, 1023, readonly=True),
    "X": RegAreaSpec("X", 0x07, True, "O", "NUM", 0, 255, readonly=True),
    "Y": RegAreaSpec("Y", 0x08, True, "O", "NUM", 0, 255),
    "D": RegAreaSpec("D", 0x09, False, "D", "NUM", 0, 8511),
    "SD": RegAreaSpec("SD", 0x0A, False, "D", "NUM", 0, 1023, readonly=True),
    "R": RegAreaSpec("R", 0x0B, False, "D", "NUM", 0, 32767),
}

# ── 9. DELTA AS300/DVP-ES3 MODBUS TCP/IP (driver_id=394) ──────────────────────
DELTA_AS300_AREAS: dict[str, RegAreaSpec] = {
    "M": RegAreaSpec("M", 0x03, True, "D", "NUM", 0, 8191),
    "SM": RegAreaSpec("SM", 0x04, True, "D", "NUM", 0, 4095, readonly=True),
    "X": RegAreaSpec("X", 0x09, False, "D", "NUM", 0, 63, readonly=True),
    "Y": RegAreaSpec("Y", 0x0A, False, "D", "NUM", 0, 63),
    "D": RegAreaSpec("D", 0x0C, False, "D", "NUM", 0, 29999),
    "D_Bit": RegAreaSpec("D_Bit", 0x11, True, "D", "DEC_WORD_BIT", 0, 29999),
}

# ── 10. XINJE XD Series (Ethernet driver_id=573 & MODBUS TCP/IP 574) ──────────
XINJE_XD_ETH_AREAS: dict[str, RegAreaSpec] = {
    "M": RegAreaSpec("M", 0x01, True, "D", "NUM", 0, 74999),
    "X": RegAreaSpec("X", 0x02, True, "O", "NUM", 0, 30077, readonly=True),
    "Y": RegAreaSpec("Y", 0x03, True, "O", "NUM", 0, 30077),
    "SM": RegAreaSpec("SM", 0x05, True, "D", "NUM", 0, 4999, readonly=True),
    "D": RegAreaSpec("D", 0x0F, False, "D", "NUM", 0, 69999),
    "SD": RegAreaSpec("SD", 0x12, False, "D", "NUM", 0, 4999, readonly=True),
    "HD": RegAreaSpec("HD", 0x16, False, "D", "NUM", 0, 24999),
}

XINJE_XD_MODBUS_AREAS: dict[str, RegAreaSpec] = {
    "M": RegAreaSpec("M", 0x01, True, "D", "NUM", 0, 20479),
    "X": RegAreaSpec("X", 0x02, True, "O", "NUM", 0, 7, readonly=True),
    "Y": RegAreaSpec("Y", 0x0B, True, "O", "NUM", 0, 7),
    "SM": RegAreaSpec("SM", 0x15, True, "D", "NUM", 0, 4095, readonly=True),
    "D": RegAreaSpec("D", 0x28, False, "D", "NUM", 0, 20479),
    "SD": RegAreaSpec("SD", 0x3C, False, "D", "NUM", 0, 4095, readonly=True),
    "HD": RegAreaSpec("HD", 0x40, False, "D", "NUM", 0, 6143),
}


DRIVER_SPECS: tuple[DriverRegSpec, ...] = (
    DriverRegSpec("local_hmi", "Local HMI", 255, 0, 0, "", LOCAL_HMI_AREAS, ("internal", "local", "local hmi")),
    DriverRegSpec("modbus_tcp", "MODBUS TCP/IP", 58, 502, 1, "MODBUS_TCPIP.so", MODBUS_TCP_AREAS, ("modbus", "modbus_tcp")),
    DriverRegSpec(
        "siemens_s7_1200_1500",
        "Siemens S7-1200/S7-1500 (Absolute Addressing) (Ethernet)",
        477,
        102,
        1,
        "SIEMENS_S7_1500_ETHERNET.so",
        S7_1200_1500_AREAS,
        ("siemens", "s7-1200", "s7-1500", "s7_1200", "s7_1500"),
    ),
    DriverRegSpec(
        "mitsubishi_fx5u_eth",
        "Mitsubishi FX5U - Binary Mode (Ethernet)",
        278,
        4999,
        255,
        "MITSUBISHI_FX5U_ETHERNET.so",
        MITSUBISHI_FX5U_AREAS,
        ("fx5u", "mitsubishi_fx5u", "slmp"),
    ),
    DriverRegSpec(
        "mitsubishi_q_eth",
        "Mitsubishi QJ71E71 (Ethernet)",
        122,
        5002,
        2,
        "MITSUBISHI_QJ71E71.so",
        MITSUBISHI_Q_AREAS,
        ("qj71e71", "mitsubishi_q", "melsec_q"),
    ),
    DriverRegSpec(
        "mitsubishi_melsec_q",
        "Mitsubishi MELSEC-Q/L - Binary Mode (Ethernet)",
        500,
        4999,
        255,
        "MITSUBISHI_MELSEC_Q.so",
        MITSUBISHI_Q_AREAS,
        ("melsec-q", "melsec_ql", "iq-r", "iqr"),
    ),
    DriverRegSpec(
        "siemens_s7_200_smart",
        "Siemens S7-200 SMART (Ethernet)",
        427,
        102,
        2,
        "SIEMENS_S7_200_SMART_ETHERNET.so",
        S7_200_SMART_AREAS,
        ("s7-200 smart", "s7_200_smart", "smart200", "200smart"),
    ),
    DriverRegSpec(
        "omron_cj_fins",
        "OMRON CJ/CS/CP (Ethernet - FINS/TCP)",
        157,
        9600,
        0,
        "OMRON_CJ1_ETHERNET.so",
        OMRON_CJ_AREAS,
        ("omron", "fins", "cj1", "cj2", "cs1", "cp1", "nj"),
    ),
    DriverRegSpec(
        "inovance_h5u_modbus_tcp",
        "Inovance H5U MODBUS TCP/IP",
        582,
        502,
        1,
        "INOVANCE_H5U_MODBUS_TCPIP.so",
        INOVANCE_H5U_AREAS,
        ("inovance_h5u", "h5u", "inovance"),
    ),
    DriverRegSpec(
        "inovance_h3u_eth",
        "Inovance H3U Series (Ethernet)",
        299,
        502,
        1,
        "INOVANCE_H3U_SERIES_ETHERNET.so",
        INOVANCE_H3U_AREAS,
        ("inovance_h3u", "h3u"),
    ),
    DriverRegSpec(
        "delta_as300_modbus_tcp",
        "DELTA AS300/DVP-ES3 MODBUS TCP/IP",
        394,
        502,
        1,
        "DELTA_AS300_MODBUS_TCPIP.so",
        DELTA_AS300_AREAS,
        ("delta_as", "as300", "dvp-es3", "delta"),
    ),
    DriverRegSpec(
        "xinje_xd_eth",
        "XINJE XD Series (Ethernet)",
        573,
        531,
        0,
        "THINGET_XD_ETHERNET.so",
        XINJE_XD_ETH_AREAS,
        ("xinje_xd_eth", "thinget_xd"),
    ),
    DriverRegSpec(
        "xinje_xd_modbus_tcp",
        "XINJE XD Series MODBUS TCP/IP",
        574,
        502,
        1,
        "THINGET_XD_ETHERNET_MODBUS_TCPIP.so",
        XINJE_XD_MODBUS_AREAS,
        ("xinje", "xinje_xd", "xinje_xl"),
    ),
)

_BY_KEY: dict[str, DriverRegSpec] = {d.key: d for d in DRIVER_SPECS}
_BY_ID: dict[int, DriverRegSpec] = {d.driver_id: d for d in DRIVER_SPECS}

_DB_RE = re.compile(r"^DB(\d+)\.(DBX|DBB|DBW|DBD)(\d+(?:\.[0-7])?)$", re.IGNORECASE)
_GEN_ADDR_RE = re.compile(
    r"^(RW_A_Bit|PLW_Bit|PRW_Bit|LW_Bit|RW_Bit|CIO_Bit|W_Bit|H_Bit|A_Bit|D_Bit|3x_Bit|4x_Bit|RW_A|CIO|PLB|PLW|PRW|RBI|RWI|EM(?:1[0-5]|[0-9])|[0134][xX]|MW|MD|MB|VW|VD|VB|IW|ID|IB|QW|QD|QB|SM|SD|HD|LB|LW|RW|[XYMDBWRSIQVAHEF])[-_]?([0-9A-Fa-f]+(?:\.[0-9]+)?)$",
    re.IGNORECASE,
)


def get_driver_spec(key_or_id: str | int) -> DriverRegSpec | None:
    if isinstance(key_or_id, int):
        return _BY_ID.get(key_or_id)
    s = str(key_or_id or "").strip().lower()
    if s.isdigit():
        return _BY_ID.get(int(s))
    return _BY_KEY.get(s)


def match_driver_spec(driver_text: str) -> DriverRegSpec | None:
    """按驱动名或协议关键词匹配已实证的 DriverRegSpec。"""
    s = str(driver_text or "").strip().lower()
    if not s:
        return _BY_KEY["local_hmi"]
    if s in _BY_KEY:
        return _BY_KEY[s]
    if s.isdigit() and int(s) in _BY_ID:
        return _BY_ID[int(s)]
    # 先匹配更具体的子串
    for spec in (
        _BY_KEY["siemens_s7_200_smart"],
        _BY_KEY["siemens_s7_1200_1500"],
        _BY_KEY["mitsubishi_fx5u_eth"],
        _BY_KEY["mitsubishi_melsec_q"],
        _BY_KEY["mitsubishi_q_eth"],
        _BY_KEY["inovance_h3u_eth"],
        _BY_KEY["inovance_h5u_modbus_tcp"],
        _BY_KEY["delta_as300_modbus_tcp"],
        _BY_KEY["xinje_xd_eth"],
        _BY_KEY["xinje_xd_modbus_tcp"],
        _BY_KEY["omron_cj_fins"],
        _BY_KEY["modbus_tcp"],
        _BY_KEY["local_hmi"],
    ):
        if any(a in s for a in spec.aliases):
            return spec
    return None


def format_address_str(
    driver_key_or_id: str | int,
    raw_addr: str,
    *,
    expect_bit: bool | None = None,
    for_write: bool = False,
) -> tuple[RegAreaSpec | None, str | None, str | None]:
    """将用户/IR 友好地址格式化为 EBPro 内部纯编号 address_str。

    返回 (RegAreaSpec, address_str, error_code)。
    """
    spec = get_driver_spec(driver_key_or_id) or match_driver_spec(str(driver_key_or_id))
    if spec is None:
        return None, None, f"UNSUPPORTED_DRIVER:{driver_key_or_id}"

    s = str(raw_addr or "").replace(" ", "").strip()
    if not s:
        return None, None, "EMPTY_ADDR"

    # 西门子 S7-1200/1500 DB 块语法特殊处理
    m_db = _DB_RE.fullmatch(s)
    if m_db and spec.driver_id == 477:
        db_no, sub, rest = int(m_db.group(1)), m_db.group(2).upper(), m_db.group(3)
        area_key = f"DB{db_no}"
        area = spec.find_area(area_key)
        if area is None:
            return None, None, f"UNSUPPORTED_DB:{area_key}"
        is_bit = sub == "DBX"
        if expect_bit is True and not is_bit:
            return None, None, f"TYPE_MISMATCH:{s}"
        if expect_bit is False and is_bit:
            return None, None, f"TYPE_MISMATCH:{s}"
        if is_bit:
            if "." not in rest:
                return None, None, f"S7_BIT_MISSING:{s}"
            byte_s, bit_s = rest.split(".", 1)
            b_idx = int(bit_s)
            if not (0 <= b_idx <= 7):
                return None, None, f"S7_BIT_RANGE:{s}"
            return area, f"{int(byte_s)}{b_idx}", None
        return area, str(int(rest)), None

    m = _GEN_ADDR_RE.fullmatch(s)
    if not m:
        return None, None, f"ADDR_SYNTAX_INVALID:{s}"

    area_raw, num_s = m.group(1), m.group(2)
    area = spec.find_area(area_raw)
    if area is None:
        return None, None, f"AREA_UNSUPPORTED:{spec.key}:{area_raw}"

    if expect_bit is True and not area.is_bit:
        return None, None, f"TYPE_MISMATCH:{s}"
    if expect_bit is False and area.is_bit:
        return None, None, f"TYPE_MISMATCH:{s}"
    if for_write and area.readonly:
        return None, None, f"READONLY_AREA:{spec.key}:{area.name}"

    if area.fmt_kind == "OCT_BIT":
        if "." in num_s:
            byte_s, bit_s = num_s.split(".", 1)
            if not byte_s.isdigit() or not bit_s.isdigit():
                return None, None, f"INVALID_BIT_NUM:{s}"
            byte_v, bit_v = int(byte_s), int(bit_s)
            if not (0 <= bit_v <= 7) or not (area.min_addr <= byte_v <= area.max_addr):
                return None, None, f"OUT_OF_RANGE:{s}"
            return area, f"{byte_v}{bit_v}", None
        if not num_s.isdigit():
            return None, None, f"INVALID_BIT_NUM:{s}"
        if len(num_s) < 2:
            return None, None, f"BIT_SUFFIX_MISSING:{s}"
        byte_v, bit_v = int(num_s[:-1]), int(num_s[-1])
        if not (0 <= bit_v <= 7) or not (area.min_addr <= byte_v <= area.max_addr):
            return None, None, f"OUT_OF_RANGE:{s}"
        return area, f"{byte_v}{bit_v}", None

    if area.fmt_kind == "DEC_WORD_BIT":
        if "." in num_s:
            w_s, b_s = num_s.split(".", 1)
            if not w_s.isdigit() or not b_s.isdigit():
                return None, None, f"INVALID_WORD_BIT:{s}"
            w_v, b_v = int(w_s), int(b_s)
            if not (0 <= b_v <= 15):
                return None, None, f"BIT_RANGE_0_15:{s}"
            return area, f"{w_v}{b_v:02d}", None
        if not num_s.isdigit():
            return None, None, f"INVALID_WORD_BIT:{s}"
        b_v = int(num_s[-2:]) if len(num_s) >= 2 else int(num_s)
        if not (0 <= b_v <= 15):
            return None, None, f"BIT_RANGE_0_15:{s}"
        return area, num_s, None

    if area.fmt_kind == "HEX_WORD_BIT":
        if not re.fullmatch(r"[0-9A-Fa-f]+", num_s):
            return None, None, f"INVALID_HEX_BIT:{s}"
        word_idx = 0 if len(num_s) == 1 else int(num_s[:-1], 10)
        if not (area.min_addr <= word_idx <= area.max_addr):
            return None, None, f"OUT_OF_RANGE:{s}"
        return area, num_s.lower(), None

    # 普通 NUM（十进制 / 八进制 / 十六进制）
    if "." in num_s:
        return None, None, f"UNEXPECTED_DOT:{s}"
    if area.radix == "O":
        if not re.fullmatch(r"[0-7]+", num_s):
            return None, None, f"OCTAL_INVALID:{spec.key}:{s}"
        val = int(num_s, 8)
        if not (area.min_addr <= val <= area.max_addr):
            return None, None, f"OUT_OF_RANGE:{s}"
        return area, num_s, None
    if area.radix == "H":
        if not re.fullmatch(r"[0-9A-Fa-f]+", num_s):
            return None, None, f"HEX_INVALID:{spec.key}:{s}"
        val = int(num_s, 16)
        if not (area.min_addr <= val <= area.max_addr):
            return None, None, f"OUT_OF_RANGE:{s}"
        return area, num_s.upper(), None
    if not num_s.isdigit():
        return None, None, f"DEC_INVALID:{spec.key}:{s}"
    val = int(num_s)
    if not (area.min_addr <= val <= area.max_addr):
        return None, None, f"OUT_OF_RANGE:{s}"
    return area, str(val), None


_HARVESTED_CACHE: dict[str, Any] | None = None


def _load_harvested_catalog() -> dict[str, Any]:
    global _HARVESTED_CACHE
    if _HARVESTED_CACHE is not None:
        return _HARVESTED_CACHE
    import json
    from pathlib import Path

    p = Path(__file__).resolve().parents[1] / "data" / "harvested_drivers_497.json"
    if p.is_file():
        try:
            _HARVESTED_CACHE = json.loads(p.read_text(encoding="utf-8"))
            return _HARVESTED_CACHE
        except Exception:
            pass
    _HARVESTED_CACHE = {"driver_count": 0, "total_area_count": 0, "drivers": []}
    return _HARVESTED_CACHE


def list_harvested_drivers() -> list[dict[str, Any]]:
    """返回全量自动收割的 EBPro 497 驱动元数据清单（优先保留已实机签收标记）。"""
    return list(_load_harvested_catalog().get("drivers") or [])


def query_harvested_driver(driver_id: int) -> dict[str, Any] | None:
    """按 driver_id 查询高置信实证表或收割库（优先返回已实机编译签收的高置信驱动）。"""
    spec = _BY_ID.get(int(driver_id))
    if spec is not None:
        return {
            "driver_id": spec.driver_id,
            "name": spec.display_name,
            "default_port": spec.default_port,
            "default_station": spec.default_station,
            "ebpro_verified": True,
            "source": "curated_verified",
            "areas": [
                {
                    "name": a.name,
                    "reg_type": a.code,
                    "reg_type_hex": f"0x{a.code:02X}",
                    "is_bit": a.is_bit,
                    "radix": a.radix,
                    "readonly": a.readonly,
                }
                for a in spec.areas.values()
            ],
        }
    for d in list_harvested_drivers():
        if int(d.get("driver_id", -1)) == int(driver_id):
            return {**d, "source": "harvested_497"}
    return None


__all__ = [
    "DRIVER_SPECS",
    "DriverRegSpec",
    "LOCAL_HMI_AREAS",
    "RegAreaSpec",
    "format_address_str",
    "get_driver_spec",
    "list_harvested_drivers",
    "match_driver_spec",
    "query_harvested_driver",
]
