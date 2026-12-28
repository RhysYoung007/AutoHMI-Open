# -*- coding: utf-8 -*-
"""20 款主流 PLC 驱动深度地址规则引擎（100% Clean-Room，赋能换型映射与 Fail-Closed 校验）。"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class PlcDriverRule:
    id: str
    vendor: str
    name: str
    bit_areas: tuple[str, ...]
    word_areas: tuple[str, ...]
    octal_areas: tuple[str, ...] = ()
    hex_areas: tuple[str, ...] = ()
    supports_symbolic: bool = False
    reserved_pattern: str = ""
    examples: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


PLC_DRIVER_RULES: tuple[PlcDriverRule, ...] = (
    PlcDriverRule(
        "weintek_local",
        "Weintek",
        "Local HMI (内置寄存器)",
        ("LB", "PLB", "LW_BIT", "PLW_BIT", "RW_BIT", "RW_A_BIT", "PRW_BIT", "RBI"),
        ("LW", "PLW", "RW", "RW_A", "PRW", "RWI", *(f"EM{i}" for i in range(16)), "EM"),
        (),
        ("RW_BIT", "RW_A_BIT", "RBI"),
        False,
        r"^(LB|LW)-?9\d{3}$",
        ("LB10", "PLB10", "LW_Bit1000", "RW_Bit10a", "LW100", "PLW100", "RW0", "RW_A0", "PRW0", "RWI0", "EM0-10"),
    ),
    PlcDriverRule("siemens_s7_1200_1500", "Siemens", "S7-1200 / S7-1500", ("I", "Q", "M", "DBX"), ("IW", "QW", "MW", "MD", "DBW", "DBD", "DB"), (), (), True, "", ("M0.0", "MW10", "DB1.DBW2")),
    PlcDriverRule("siemens_s7_200_smart", "Siemens", "S7-200 SMART", ("I", "Q", "M", "V", "SM"), ("VB", "VW", "VD", "MW", "AIW"), (), (), False, r"^SM\d+", ("I0.0", "VW100", "VD200")),
    PlcDriverRule("mitsubishi_fx", "Mitsubishi", "MELSEC FX 系列 (X/Y 八进制)", ("X", "Y", "M", "S", "T", "C"), ("D", "R", "TV", "CV"), ("X", "Y"), (), False, "", ("X0", "Y7", "M100", "D200")),
    PlcDriverRule("mitsubishi_q_l_r", "Mitsubishi", "MELSEC Q / L / iQ-R", ("X", "Y", "M", "L", "B", "SM"), ("D", "W", "R", "ZR", "SD"), (), ("X", "Y", "B", "W"), False, r"^(SM|SD)\d+", ("X1A", "M100", "D500", "ZR100")),
    PlcDriverRule("inovance_h3u_h5u", "Inovance", "汇川 H3U / H5U (X/Y 八进制)", ("X", "Y", "M", "S"), ("D", "R", "SD"), ("X", "Y"), (), False, r"^SD\d+", ("X0", "Y7", "M10", "D100")),
    PlcDriverRule("inovance_am_easy", "Inovance", "汇川 AM / Easy (CODESYS)", ("IX", "QX", "MX", "LB"), ("IW", "QW", "MW", "MD", "LW"), (), (), True, "", ("MX0.0", "MW10", "Application.GVL.Speed")),
    PlcDriverRule("omron_nj_nx", "Omron", "Omron NJ / NX EtherNet/IP", ("CIO", "W", "H"), ("D", "EM", "W"), (), (), True, "", ("D100", "W0.0", "CIO10.1")),
    PlcDriverRule("omron_cp_cj", "Omron", "Omron CP / CJ 系列", ("CIO", "W", "H", "A"), ("D", "DM", "EM", "W"), (), (), False, r"^A\d+", ("CIO0.0", "DM100", "W10.1")),
    PlcDriverRule("schneider_m241_m251", "Schneider", "Schneider M241 / M251", ("%I", "%Q", "%M", "%IX", "%QX", "%MX"), ("%MW", "%MD", "%MF", "MW"), (), (), True, "", ("%M10", "%MW100", "%MD20")),
    PlcDriverRule("rockwell_ab_compact", "Rockwell AB", "CompactLogix / ControlLogix", ("B3", "I", "O"), ("N7", "F8", "DINT"), (), (), True, "", ("N7:0", "B3:0/1", "Main.Speed")),
    PlcDriverRule("codesys_v3", "CODESYS", "CODESYS V3 Symbolic", ("LB", "IX", "QX", "MX"), ("LW", "IW", "QW", "MW", "MD"), (), (), True, r"^(LB|LW)-?9\d{3}$", ("Application.HMI.bStart", "LW100")),
    PlcDriverRule("delta_dvp_as", "Delta", "台达 DVP / AS (X/Y 八进制)", ("X", "Y", "M", "S"), ("D", "R", "T", "C"), ("X", "Y"), (), False, "", ("X0", "Y17", "M20", "D100")),
    PlcDriverRule("xinje_xd_xl", "Xinje", "信捷 XD / XL (X/Y 八进制)", ("X", "Y", "M", "SM"), ("D", "HD", "SD"), ("X", "Y"), (), False, r"^(SM|SD)\d+", ("X0", "Y7", "M10", "HD100")),
    PlcDriverRule("panasonic_fp", "Panasonic", "松下 FP 系列 (X/Y 十六进制)", ("X", "Y", "R", "L"), ("DT", "LD", "WR", "WL"), (), ("X", "Y"), False, "", ("X0", "Y1F", "R10", "DT100")),
    PlcDriverRule("modbus_tcp", "Modbus", "Modbus TCP", ("0X", "1X"), ("3X", "4X"), (), (), False, "", ("0x1", "1x10", "4x100")),
    PlcDriverRule("modbus_rtu", "Modbus", "Modbus RTU", ("0X", "1X"), ("3X", "4X"), (), (), False, "", ("0x1", "3x20", "4x200")),
    PlcDriverRule("kinco_k5_k6", "Kinco", "步科 K5 / K6", ("I", "Q", "M", "SM"), ("V", "VW", "VD", "AIW"), (), (), False, r"^SM\d+", ("I0.0", "M0.1", "VW100")),
    PlcDriverRule("fatek_fbs", "Fatek", "永宏 FBs 系列", ("X", "Y", "M", "S"), ("R", "D", "T", "C"), (), (), False, "", ("X0", "Y5", "M10", "R100")),
    PlcDriverRule("beckhoff_twincat", "Beckhoff", "TwinCAT 3 ADS Symbolic", ("%IX", "%QX", "%MX"), ("%MW", "%MD", "%ML"), (), (), True, "", ("MAIN.bRun", "GVL.rTemp", "%MW100")),
)

_RULE_BY_ID: dict[str, PlcDriverRule] = {r.id: r for r in PLC_DRIVER_RULES}
_SPLIT_RE = re.compile(
    r"^(%[A-Za-z]+|[0134][Xx]|EM(?:1[0-5]|[0-9])|LW_Bit|PLW_Bit|RW_A_Bit|RW_Bit|PRW_Bit|RW_A|[A-Za-z]+)-?([0-9A-Fa-f]+(?:\.[0-9]+)?|:\d+(?:/\d+)?)$",
    re.IGNORECASE,
)
_SYM_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*(?:\[\d+\])?)+$")


def list_plc_drivers() -> list[dict[str, Any]]:
    """返回全部 20 款主流 PLC 驱动规则清单。"""
    return [r.to_dict() for r in PLC_DRIVER_RULES]


def validate_driver_address(
    driver_id: str,
    address: str,
    *,
    expect_bit: bool | None = None,
) -> tuple[bool, str]:
    """按指定 PLC 驱动规则执行 Fail-Closed 地址校验（含三菱/汇川/台达/信捷八进制 X/Y 拦截）。"""
    rule = _RULE_BY_ID.get(driver_id)
    if rule is None:
        return False, f"UNKNOWN_DRIVER: 未知驱动 {driver_id!r}"

    raw = (address or "").strip()
    if not raw or any(ch.isspace() for ch in raw):
        return False, f"ADDR_SYNTAX_INVALID: 空地址或含空白字符 ({raw!r})"

    if rule.reserved_pattern and re.match(rule.reserved_pattern, raw, re.IGNORECASE):
        return False, f"ADDR_SYSTEM_RESERVED: 禁止写入 {rule.name} 系统保留区 ({raw})"

    if rule.supports_symbolic and _SYM_RE.match(raw):
        return True, ""

    m = _SPLIT_RE.match(raw)
    if not m:
        return False, f"ADDR_SYNTAX_INVALID: 不符合 {rule.name} 地址格式 ({raw!r})"

    area = m.group(1).upper()
    num_part = m.group(2)

    # 八进制区域严格拦截（如三菱 FX / 汇川 H3U / 台达 DVP / 信捷 XD 的 X8/X9/Y8/Y9）
    if area in rule.octal_areas:
        if not re.fullmatch(r"[0-7]+", num_part):
            return False, f"ADDR_OCTAL_INVALID: {rule.name} 的 {area} 区必须为八进制 (0-7)，非法地址 ({raw})"
    elif area in rule.hex_areas:
        if not re.fullmatch(r"[0-9A-Fa-f]+", num_part):
            return False, f"ADDR_HEX_INVALID: {rule.name} 的 {area} 区必须为十六进制，非法地址 ({raw})"
    else:
        if not re.fullmatch(r"\d+(?:\.\d+)?|:\d+(?:/\d+)?", num_part):
            return False, f"ADDR_NUMBER_INVALID: {rule.name} 的 {area} 区编号非法 ({raw})"

    is_bit_area = area in rule.bit_areas
    is_word_area = area in rule.word_areas
    if not (is_bit_area or is_word_area):
        return False, f"ADDR_AREA_UNSUPPORTED: {rule.name} 不支持地址区 {area!r}"

    if expect_bit is True and not is_bit_area:
        return False, f"ADDR_TYPE_MISMATCH: 位元件不能绑定字地址 ({raw})"
    if expect_bit is False and not is_word_area:
        return False, f"ADDR_TYPE_MISMATCH: 字/数值元件不能绑定位地址 ({raw})"

    return True, ""
