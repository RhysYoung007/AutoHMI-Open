# -*- coding: utf-8 -*-
"""P7-G4：多品牌 PLC 变量语义解析、协议合法性校验与跨品牌一键迁移引擎。

支持 7 大工业主流寻址体系：
1. Local HMI (15 类内部寄存器: 位 LB/PLB/LW_Bit/PLW_Bit/RW_Bit/RW_A_Bit/PRW_Bit/RBI; 字 LW/PLW/RW/RW_A/PRW/RWI/EM0~EM15)
2. 西门子 S7-1200/1500 (I/Q/M 位、MW/MD 字节重叠检测、DBn.DBX/DBB/DBW/DBD)
3. 三菱 FX 系列 (X/Y 严格八进制校验拦截 X8/Y9、M/D 十进制)
4. 三菱 Q/iQ-R 系列 (X/Y/B/W 十六进制、M/D/R 十进制)
5. Modbus RTU/TCP (0x/1x/3x/4x，拦截 1x/3x 只读区绑定写按钮)
6. 欧姆龙 FINS (CIO/W/H/D，校验 .00~.15 位号)
7. CODESYS / 符号寻址 (Application.GVL.xxx 纯符号变量)
"""
from __future__ import annotations

import copy
import re
from collections import defaultdict
from typing import Any

_WRITE_KINDS = {"bit_switch", "word_set", "numeric_input", "ascii_input", "toggle_switch", "set_bit", "set_word", "multi_state_switch"}

_RE_SIEMENS_DB = re.compile(r"^DB(\d+)\.(DBX|DBB|DBW|DBD)(\d+)(?:\.(\d+))?$", re.I)
_RE_SIEMENS_MEM = re.compile(r"^([IQM])([BWD])?(\d+)(?:\.(\d+))?$", re.I)
_RE_MODBUS = re.compile(r"^([0134]x)-?(\d+)(?:\.(\d+))?$", re.I)
_RE_OMRON = re.compile(r"^(CIO|W|H|D)(\d+)(?:\.(\d+))?$", re.I)
_RE_MITSUBISHI = re.compile(r"^([XYMDFBLR])([0-9A-Fa-f]+)$", re.I)
_RE_LOCAL_HMI = re.compile(
    r"^(RW_A_Bit|PLW_Bit|PRW_Bit|LW_Bit|RW_Bit|RW_A|PLB|PLW|PRW|RBI|RWI|EM(?:1[0-5]|[0-9])|LB|LW|RW)-?([0-9A-Fa-f]+)(?:\.(\d+))?$",
    re.I,
)
_LOCAL_HMI_BIT_AREAS = {"LB", "PLB", "LW_BIT", "PLW_BIT", "RW_BIT", "RW_A_BIT", "PRW_BIT", "RBI"}
_LOCAL_HMI_HEX_BIT_AREAS = {"RW_BIT", "RW_A_BIT", "RBI"}
_LOCAL_HMI_DEC_BIT_AREAS = {"LW_BIT", "PLW_BIT", "PRW_BIT"}
_RE_SYMBOLIC = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)+$")


def infer_driver_family(driver_name: str | None, raw_addr: str = "") -> str:
    d = str(driver_name or "").upper()
    s = str(raw_addr or "").strip()
    if any(k in d for k in ("LOCAL", "HMI")):
        return "LOCAL_HMI"
    if any(k in d for k in ("CODESYS", "TAG", "SYMBOLIC", "ETHIP", "LOGIX", "INOVANCE", "AUTOSHOP", "ROCKWELL")):
        return "CODESYS_SYMBOLIC"
    if any(k in d for k in ("SIEMENS", "S7", "TIA")):
        # 西门子 535 S7CommPlus 符号寻址（PLC.Blocks.* / PLC.Tags.* / PLC.UDTs.*）归入符号家族
        if s.startswith(("PLC.", '"PLC.')) or "S7COMMPLUS" in d:
            return "CODESYS_SYMBOLIC"
        return "SIEMENS_S7"
    if "FX" in d and any(k in d for k in ("MITSUBISHI", "FX")):
        return "MITSUBISHI_FX"
    if any(k in d for k in ("MITSUBISHI", "MELSEC", "IQR", "Q_SERIES")):
        return "MITSUBISHI_Q"
    if "MODBUS" in d:
        return "MODBUS"
    if any(k in d for k in ("OMRON", "FINS")):
        if s.startswith("VAR://"):
            return "CODESYS_SYMBOLIC"
        return "OMRON_FINS"

    # 无显式驱动名时按地址形态智能推断
    if s.startswith(("PLC.", "VAR://", "Application.")):
        return "CODESYS_SYMBOLIC"
    if _RE_LOCAL_HMI.match(s):
        return "LOCAL_HMI"
    if _RE_SIEMENS_DB.match(s) or re.match(r"^[IQM][BWD]\d+$", s, re.I) or re.match(r"^[IQM]\d+\.\d+$", s, re.I):
        return "SIEMENS_S7"
    if _RE_MODBUS.match(s):
        return "MODBUS"
    if re.match(r"^CIO\d+", s, re.I):
        return "OMRON_FINS"
    if _RE_SYMBOLIC.match(s):
        return "CODESYS_SYMBOLIC"
    return "GENERIC"


def parse_plc_address(raw_addr: Any, driver_key: str = "AUTO") -> dict[str, Any]:
    """解析任意 PLC/HMI 地址为统一语义字典，并给出语法/协议合法性诊断。"""
    s = str(raw_addr or "").strip().replace(" ", "")
    if not s:
        return {"ok": False, "raw": "", "error": "空地址"}

    fam = infer_driver_family(driver_key, s) if driver_key in ("", "AUTO", None) else infer_driver_family(driver_key, s)

    # 1. Local HMI (全部 15 类内部寄存器，不含不存在的 RB)
    m = _RE_LOCAL_HMI.match(s)
    if fam == "LOCAL_HMI" or (fam == "GENERIC" and m):
        if not m:
            return {"ok": False, "family": "LOCAL_HMI", "raw": s, "error": f"非法的 Local HMI 地址: {s}"}
        area_raw, num_str, dot_bit = m.group(1), m.group(2), m.group(3)
        area = area_raw.upper()
        is_hex_bit = area in _LOCAL_HMI_HEX_BIT_AREAS
        is_dec_bit = area in _LOCAL_HMI_DEC_BIT_AREAS
        if is_hex_bit:
            if not re.fullmatch(r"[0-9A-Fa-f]+", num_str):
                return {"ok": False, "family": "LOCAL_HMI", "raw": s, "error": f"{area} 格式应为 DDDDDh (末位 0~f): {s}"}
            off = int(num_str, 16) if len(num_str) == 1 else int(num_str[:-1], 10)
            bit_val = int(num_str[-1], 16)
            norm = f"{area}-{num_str.lower()}"
        elif is_dec_bit:
            if not num_str.isdigit():
                return {"ok": False, "family": "LOCAL_HMI", "raw": s, "error": f"{area} 格式应为 DDDDDdd (末两位 00~15): {s}"}
            if dot_bit is not None:
                off, bit_val = int(num_str), int(dot_bit)
                if not (0 <= bit_val <= 15):
                    return {"ok": False, "family": "LOCAL_HMI", "raw": s, "error": f"{area} 位号必须在 00~15 之间: {s}"}
                norm = f"{area}-{off}{bit_val:02d}"
            elif len(num_str) >= 3:
                off, bit_val = int(num_str[:-2]), int(num_str[-2:])
                if not (0 <= bit_val <= 15):
                    return {"ok": False, "family": "LOCAL_HMI", "raw": s, "error": f"{area} 末两位 dd 必须在 00~15 之间: {s}"}
                norm = f"{area}-{num_str}"
            else:
                off, bit_val = 0, int(num_str)
                if not (0 <= bit_val <= 15):
                    return {"ok": False, "family": "LOCAL_HMI", "raw": s, "error": f"{area} 末两位 dd 必须在 00~15 之间: {s}"}
                norm = f"{area}-{num_str}"
        else:
            if not num_str.isdigit():
                return {"ok": False, "family": "LOCAL_HMI", "raw": s, "error": f"Local HMI {area} 区应为十进制编号: {s}"}
            off = int(num_str)
            bit_val = int(dot_bit) if dot_bit is not None else None
            if bit_val is not None and not (0 <= bit_val <= 15):
                return {"ok": False, "family": "LOCAL_HMI", "raw": s, "error": f"{area} 位号必须在 0~15 之间: {s}"}
            norm = f"{area}{off}" + (f".{bit_val}" if bit_val is not None else "")
        is_bit = (area in _LOCAL_HMI_BIT_AREAS) or (dot_bit is not None)
        return {
            "ok": True,
            "family": "LOCAL_HMI",
            "raw": s,
            "normalized": norm,
            "area": area,
            "offset": off,
            "bit": bit_val,
            "data_type": "BOOL" if is_bit else "WORD",
            "readonly": False,
            "byte_span": 0 if is_bit else 2,
            "symbolic": False,
        }

    # 2. 西门子 S7 (DB & I/Q/M)
    m_db = _RE_SIEMENS_DB.match(s)
    if m_db:
        db_no, sub, off, bit = int(m_db.group(1)), m_db.group(2).upper(), int(m_db.group(3)), m_db.group(4)
        if sub == "DBX":
            b_idx = int(bit) if bit is not None else -1
            if not (0 <= b_idx <= 7):
                return {"ok": False, "family": "SIEMENS_S7", "raw": s, "error": f"西门子位地址 {s} 的位号必须在 0~7 之间"}
            return {
                "ok": True, "family": "SIEMENS_S7", "raw": s, "normalized": f"DB{db_no}.DBX{off}.{b_idx}",
                "area": f"DB{db_no}", "offset": off, "bit": b_idx, "data_type": "BOOL",
                "readonly": False, "byte_span": 1, "symbolic": False,
            }
        span = {"DBB": 1, "DBW": 2, "DBD": 4}[sub]
        return {
            "ok": True, "family": "SIEMENS_S7", "raw": s, "normalized": f"DB{db_no}.{sub}{off}",
            "area": f"DB{db_no}", "offset": off, "bit": None, "data_type": "DWORD" if span == 4 else ("WORD" if span == 2 else "BYTE"),
            "readonly": False, "byte_span": span, "symbolic": False,
        }

    m_s7 = _RE_SIEMENS_MEM.match(s)
    if fam == "SIEMENS_S7" and m_s7:
        reg, size_ch, off, bit = m_s7.group(1).upper(), (m_s7.group(2) or "").upper(), int(m_s7.group(3)), m_s7.group(4)
        if not size_ch:
            if bit is None:
                return {"ok": False, "family": "SIEMENS_S7", "raw": s, "error": f"西门子位地址 {s} 缺少位号（如 {reg}{off}.0）"}
            b_idx = int(bit)
            if not (0 <= b_idx <= 7):
                return {"ok": False, "family": "SIEMENS_S7", "raw": s, "error": f"西门子位地址 {s} 位号超出 0~7"}
            return {
                "ok": True, "family": "SIEMENS_S7", "raw": s, "normalized": f"{reg}{off}.{b_idx}",
                "area": reg, "offset": off, "bit": b_idx, "data_type": "BOOL",
                "readonly": reg == "I", "byte_span": 1, "symbolic": False,
            }
        span = {"B": 1, "W": 2, "D": 4}[size_ch]
        return {
            "ok": True, "family": "SIEMENS_S7", "raw": s, "normalized": f"{reg}{size_ch}{off}",
            "area": reg, "offset": off, "bit": None, "data_type": "DWORD" if span == 4 else ("WORD" if span == 2 else "BYTE"),
            "readonly": reg == "I", "byte_span": span, "symbolic": False,
        }

    # 3. Modbus RTU/TCP
    m_mb = _RE_MODBUS.match(s)
    if fam == "MODBUS" or m_mb:
        if not m_mb:
            return {"ok": False, "family": "MODBUS", "raw": s, "error": f"非法 Modbus 地址: {s}（应为 0x/1x/3x/4x 开头）"}
        area, num = m_mb.group(1).lower(), int(m_mb.group(2))
        if num < 1:
            return {"ok": False, "family": "MODBUS", "raw": s, "error": f"Modbus 地址 {s} 编号应从 1 开始"}
        return {
            "ok": True, "family": "MODBUS", "raw": s, "normalized": f"{area}-{num}",
            "area": area, "offset": num, "bit": int(m_mb.group(3)) if m_mb.group(3) else None,
            "data_type": "BOOL" if area in ("0x", "1x") else "WORD",
            "readonly": area in ("1x", "3x"), "byte_span": 0 if area in ("0x", "1x") else 2, "symbolic": False,
        }

    # 4. 三菱 FX（X/Y 严格八进制！）
    m_mc = _RE_MITSUBISHI.match(s)
    if fam == "MITSUBISHI_FX" and m_mc:
        area, num_str = m_mc.group(1).upper(), m_mc.group(2)
        if area in ("X", "Y"):
            if any(ch not in "01234567" for ch in num_str):
                return {"ok": False, "family": "MITSUBISHI_FX", "raw": s, "error": f"三菱 FX 系列 {area} 区采用八进制，{s} 含非法数字 8/9 或字母"}
            off = int(num_str, 8)
            return {
                "ok": True, "family": "MITSUBISHI_FX", "raw": s, "normalized": f"{area}{num_str}",
                "area": area, "offset": off, "bit": None, "data_type": "BOOL",
                "readonly": area == "X", "byte_span": 0, "symbolic": False,
            }
        if not num_str.isdigit():
            return {"ok": False, "family": "MITSUBISHI_FX", "raw": s, "error": f"三菱 FX {area} 区应为十进制编号: {s}"}
        return {
            "ok": True, "family": "MITSUBISHI_FX", "raw": s, "normalized": f"{area}{int(num_str)}",
            "area": area, "offset": int(num_str), "bit": None, "data_type": "WORD" if area == "D" else "BOOL",
            "readonly": False, "byte_span": 2 if area == "D" else 0, "symbolic": False,
        }

    # 5. 三菱 Q / iQ-R（X/Y/B/W 十六进制）
    if fam == "MITSUBISHI_Q" and m_mc:
        area, num_str = m_mc.group(1).upper(), m_mc.group(2).upper()
        base = 16 if area in ("X", "Y", "B", "W") else 10
        try:
            off = int(num_str, base)
        except ValueError:
            return {"ok": False, "family": "MITSUBISHI_Q", "raw": s, "error": f"三菱 Q/iQ-R {area} 区进制非法: {s}"}
        return {
            "ok": True, "family": "MITSUBISHI_Q", "raw": s, "normalized": f"{area}{num_str}",
            "area": area, "offset": off, "bit": None, "data_type": "WORD" if area in ("D", "W", "R") else "BOOL",
            "readonly": area == "X", "byte_span": 2 if area in ("D", "W", "R") else 0, "symbolic": False,
        }

    # 6. 欧姆龙 FINS
    m_om = _RE_OMRON.match(s)
    if fam == "OMRON_FINS" and m_om:
        area, num, bit = m_om.group(1).upper(), int(m_om.group(2)), m_om.group(3)
        if bit is not None and not (0 <= int(bit) <= 15):
            return {"ok": False, "family": "OMRON_FINS", "raw": s, "error": f"欧姆龙 FINS 位号必须在 00~15 之间: {s}"}
        return {
            "ok": True, "family": "OMRON_FINS", "raw": s, "normalized": f"{area}{num}" + (f".{int(bit):02d}" if bit is not None else ""),
            "area": area, "offset": num, "bit": int(bit) if bit is not None else None,
            "data_type": "BOOL" if bit is not None else "WORD", "readonly": False, "byte_span": 0 if bit is not None else 2, "symbolic": False,
        }

    # 7. CODESYS / 符号标签
    if fam == "CODESYS_SYMBOLIC" or _RE_SYMBOLIC.match(s):
        return {
            "ok": True, "family": "CODESYS_SYMBOLIC", "raw": s, "normalized": s,
            "area": "SYMBOLIC", "offset": 0, "bit": None, "data_type": "TAG",
            "readonly": False, "byte_span": 0, "symbolic": True,
        }

    return {"ok": True, "family": fam, "raw": s, "normalized": s, "area": "UNKNOWN", "offset": 0, "bit": None, "data_type": "WORD", "readonly": False, "byte_span": 2, "symbolic": False}


def validate_project_plc_addresses(ir: dict[str, Any]) -> dict[str, Any]:
    """跨品牌 PLC 变量专项校验：抓出八进制非法、Modbus 只读区写入、西门子字节重叠等真现场大坑。"""
    devices = {str(d.get("name") or d.get("id") or ""): str(d.get("driver") or d.get("name") or "") for d in (ir.get("devices") or [])}
    default_driver = next(iter(devices.values()), "LOCAL_HMI")
    user_wins = [w for w in (ir.get("windows") or []) if w.get("window_group") != "system"]

    issues: list[dict[str, Any]] = []
    # (family, area) -> byte_index -> list of widgets (用于西门子 MW100 vs MW101 字节重叠检测)
    s7_byte_claims: dict[tuple[str, str], dict[int, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))

    for win in user_wins:
        wid = int(win.get("id") or 10)
        for wg in win.get("widgets") or []:
            raw_addr = str(wg.get("address") or "").strip()
            if not raw_addr:
                continue
            oid = str(wg.get("id") or "")
            kind = str(wg.get("kind") or "")
            dev_name = str(wg.get("device") or (wg.get("props") or {}).get("device") or "")
            drv = devices.get(dev_name, dev_name or default_driver)
            parsed = parse_plc_address(raw_addr, drv)

            if not parsed.get("ok"):
                issues.append({
                    "severity": "error",
                    "category": "plc_address",
                    "title": f"PLC 地址语法非法：{raw_addr}",
                    "detail": f"W{wid}.{oid} ({drv})：{parsed.get('error')}",
                    "window_id": wid,
                    "widget_id": oid,
                    "address": raw_addr,
                    "auto_fixable": False,
                })
                continue

            if parsed.get("readonly") and kind in _WRITE_KINDS:
                issues.append({
                    "severity": "error",
                    "category": "plc_address",
                    "title": f"只读寄存器区禁止写入：{raw_addr}",
                    "detail": f"W{wid}.{oid} ({kind}) 为写操作控件，但 {parsed['family']} 的 {parsed['area']} 区为只读输入区",
                    "window_id": wid,
                    "widget_id": oid,
                    "address": raw_addr,
                    "auto_fixable": False,
                })

            if (
                parsed.get("family") == "SIEMENS_S7"
                and not parsed.get("symbolic")
                and str(parsed.get("area") or "") not in ("", "UNKNOWN", "SYMBOLIC")
                and parsed.get("byte_span", 0) >= 2
            ):
                area = str(parsed["area"])
                off = int(parsed["offset"])
                span = int(parsed["byte_span"])
                for b in range(off, off + span):
                    s7_byte_claims[(parsed["family"], area)][b].append({
                        "window_id": wid, "widget_id": oid, "address": parsed["normalized"], "span": span, "offset": off
                    })

    # 检测西门子字节跨界重叠（如 MW100 占 MB100+MB101，隔壁 MW101 占 MB101+MB102）
    reported_pairs: set[tuple[str, str]] = set()
    for (_, area), byte_map in s7_byte_claims.items():
        for b_idx, claims in sorted(byte_map.items()):
            distinct_addrs = {c["address"] for c in claims}
            if len(distinct_addrs) > 1:
                pair = tuple(sorted(distinct_addrs)[:2])
                if pair in reported_pairs:
                    continue
                reported_pairs.add(pair)
                first = claims[0]
                issues.append({
                    "severity": "error",
                    "category": "plc_address",
                    "title": f"西门子字节重叠：{pair[0]} ↔ {pair[1]}",
                    "detail": f"{area} 字节 {b_idx} 被 {pair[0]} 与 {pair[1]} 同时占用（西门子字地址应按 2 字节步进、双字按 4 字节步进）",
                    "window_id": first["window_id"],
                    "widget_id": first["widget_id"],
                    "address": first["address"],
                    "auto_fixable": False,
                })

    return {"ok": len(issues) == 0, "issue_count": len(issues), "issues": issues}


def migrate_project_plc_driver(ir: dict[str, Any], target_driver: str) -> dict[str, Any]:
    """跨品牌一键迁移 PLC 寄存器地址（保留原映射台账以便现场核对）。"""
    target_fam = infer_driver_family(target_driver)
    migrated = copy.deepcopy(ir)
    mappings: list[dict[str, str]] = []
    addr_cache: dict[str, str] = {}

    bit_seq = 0
    word_seq = 0

    def _alloc(is_bit: bool) -> str:
        nonlocal bit_seq, word_seq
        if target_fam == "SIEMENS_S7":
            if is_bit:
                res = f"M{bit_seq // 8}.{bit_seq % 8}"
                bit_seq += 1
                return res
            res = f"DB1.DBW{word_seq * 2}"
            word_seq += 1
            return res
        if target_fam == "MODBUS":
            if is_bit:
                bit_seq += 1
                return f"0x-{bit_seq}"
            word_seq += 1
            return f"4x-{word_seq}"
        if target_fam in ("MITSUBISHI_FX", "MITSUBISHI_Q"):
            if is_bit:
                res = f"M{100 + bit_seq}"
                bit_seq += 1
                return res
            res = f"D{100 + word_seq}"
            word_seq += 1
            return res
        if target_fam == "OMRON_FINS":
            if is_bit:
                res = f"W{10 + bit_seq // 16}.{bit_seq % 16:02d}"
                bit_seq += 1
                return res
            res = f"D{100 + word_seq}"
            word_seq += 1
            return res
        # LOCAL_HMI 默认
        if is_bit:
            res = f"LB{100 + bit_seq}"
            bit_seq += 1
            return res
        res = f"LW{100 + word_seq}"
        word_seq += 1
        return res

    for win in migrated.get("windows") or []:
        if win.get("window_group") == "system":
            continue
        for wg in win.get("widgets") or []:
            old_addr = str(wg.get("address") or "").strip()
            if not old_addr:
                continue
            if old_addr not in addr_cache:
                parsed = parse_plc_address(old_addr)
                is_bit = parsed.get("data_type") == "BOOL" or wg.get("kind") in ("bit_switch", "bit_lamp", "toggle_switch", "set_bit")
                new_addr = _alloc(is_bit)
                addr_cache[old_addr] = new_addr
                mappings.append({"old_address": old_addr, "new_address": new_addr, "type": "BOOL" if is_bit else "WORD"})
            wg["address"] = addr_cache[old_addr]
            wg["device"] = target_driver

    migrated["devices"] = [{"id": "plc_1", "name": target_driver, "driver": target_driver, "protocol": target_fam, "params": {}}]
    return {
        "ok": True,
        "target_driver": target_driver,
        "target_family": target_fam,
        "migrated_count": len(mappings),
        "mappings": mappings,
        "ir": migrated,
    }
