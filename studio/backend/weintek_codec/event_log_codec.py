# -*- coding: utf-8 -*-
"""Clean-Room 事件/报警 (CEventLog) 解析与伯途同款能力门禁模块。

设计说明：
  - 100% Clean-Room 自研，零依赖 superebpro-mcp-main；
  - 未获单变量 A/B 样本完全证实的二进制子字段诚实标记为 "uncalibrated"。
"""
from __future__ import annotations

import re
import struct
from dataclasses import asdict, dataclass
from typing import Any, Sequence

_CEVENTLOG_TAG = b"\xff\xff\x01\x00\x09\x00CEventLog"
_BIT_CONDITIONS = frozenset({"ON", "OFF"})
_WORD_CONDITIONS = frozenset({"<", ">", "==", "!=", ">=", "<=", "lt", "gt", "eq", "ne", "ge", "le"})
_SYMBOLIC_ADDR_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\.[A-Za-z0-9_]")

_OP_BYTE_TO_COND: dict[int, str] = {
    0: "<",
    1: ">",
    2: "==",
    3: "!=",
    4: "<=",
    5: ">=",
}

EVENT_LOG_CALIBRATION_META: dict[str, Any] = {
    "ceventlog_record": {
        "class_rva_497": "0x3A24A64",
        "object_size_497": 520,
        "status": "calibrated_verified_497",
        "header_offsets_before_plc_name": {
            "category_u8": -15,
            "priority_u32": -14,
            "enable_beep_u8": -10,
            "alarm_mode_u8": -9,
            "condition_pack_u32": -8,
            "word_value_pack_u32": -4,
        },
        "word_condition_enum": _OP_BYTE_TO_COND,
        "exact_threshold_offset": "calibrated_verified_497",
        "threshold_format": "IEEE-754 f64 limits_or_delays[0] immediately after flags_94_97[4]",
    }
}


@dataclass
class AlarmInfo:
    event_id: int
    mode: str = "bit"  # "bit" | "word"
    condition: str = "ON"
    threshold: float | None = None
    category: int = 0
    device_name: str = "Local HMI"
    address: str = ""
    area: str = ""
    message: str = ""
    start_offset: int = 0
    end_offset: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _read_cstring_at(buf: bytes, pos: int) -> tuple[str, int] | None:
    if pos + 4 > len(buf) or buf[pos : pos + 3] != b"\xff\xfe\xff":
        return None
    n = buf[pos + 3]
    end = pos + 4 + n * 2
    if n == 0xFF or end > len(buf):
        return None
    try:
        s = buf[pos + 4 : end].decode("utf-16-le")
    except UnicodeDecodeError:
        return None
    return s, end


def _clean_text(s: str) -> str:
    return "".join(ch for ch in (s or "") if ch.isprintable() and ch != "\ufffd").strip()


def _parse_ceventlog_structured(stream: bytes, plc_str_off: int, archive_version: int = 492) -> dict[str, Any] | None:
    """按 EBPro 497 实证 CEventLog 序列化布局精确解析 alarm_mode、condition、threshold、category 与 font_name。"""
    n = len(stream)
    if plc_str_off < 15 or plc_str_off + 24 >= n:
        return None
    cat_raw = stream[plc_str_off - 15]
    alarm_mode = stream[plc_str_off - 9]
    if alarm_mode not in (0, 1):
        return None
    cond_pack = struct.unpack_from("<I", stream, plc_str_off - 8)[0]

    # 顺序跳过 read_plc_name, ack_plc_name, trigger_reg_mode(u8), 2 x EventAddrPair
    r1 = _read_cstring_at(stream, plc_str_off)
    if r1 is None:
        return None
    plc_name, p = r1
    r2 = _read_cstring_at(stream, p)
    if r2 is None:
        return None
    _, p = r2
    if p + 1 >= n:
        return None
    p += 1  # trigger_reg_mode

    pair0_reg = None
    pair0_addr = ""
    for pi in range(2):
        if p + 1 >= n:
            return None
        rc = stream[p]
        p += 1
        ra = _read_cstring_at(stream, p)
        if ra is None:
            return None
        astr, p = ra
        if pi == 0:
            pair0_reg = rc
            pair0_addr = _clean_text(astr)
        if p + 1 >= n:
            return None
        p += 1  # flag_41
        rt = _read_cstring_at(stream, p)
        if rt is None:
            return None
        _, p = rt
        ext_len = 2 if archive_version >= 120 else 0
        if p + ext_len + 2 >= n:
            return None
        p += ext_len + 2  # ext_u16 + b56 + b58

    # flags_94_97 (4B) + limits_or_delays (3 x f64)
    if p + 28 >= n:
        return None
    flags_94_97 = stream[p : p + 4]
    op_byte = flags_94_97[3]
    th0 = struct.unpack_from("<d", stream, p + 4)[0]
    p += 28

    rf = _read_cstring_at(stream, p)
    font_name = ""
    message = ""
    if rf is not None:
        font_name, p = rf
        if p + 5 < n:
            p += 5  # text_color(u32) + font_size(u8)
            rm = _read_cstring_at(stream, p)
            if rm is not None:
                message = _clean_text(rm[0])

    is_word = alarm_mode == 1
    if is_word:
        cond_str = _OP_BYTE_TO_COND.get(op_byte, ">")
        th_val: float | None = float(th0)
    else:
        cond_str = "OFF" if cond_pack == 131071 else "ON"
        th_val = None

    # 还原分类索引（EBPro 类别 0 存储为 51）
    cat_norm = 0 if cat_raw == 51 else int(cat_raw)
    return {
        "mode": "word" if is_word else "bit",
        "condition": cond_str,
        "threshold": th_val,
        "category": cat_norm,
        "device_name": _clean_text(plc_name) or "Local HMI",
        "reg_code": pair0_reg,
        "addr_num": pair0_addr,
        "font_name": _clean_text(font_name),
        "message": message,
    }


def _parse_single_alarm(
    idx: int,
    chunk: bytes,
    start_off: int,
    end_off: int,
    *,
    full_stream: bytes | None = None,
    archive_version: int = 492,
) -> AlarmInfo:
    strs: list[tuple[int, str]] = []
    pos = 0
    while pos < len(chunk) - 4:
        i = chunk.find(b"\xff\xfe\xff", pos)
        if i < 0:
            break
        res = _read_cstring_at(chunk, i)
        if res is not None:
            txt, nxt = res
            strs.append((i, _clean_text(txt)))
            pos = nxt
        else:
            pos = i + 3

    # 优先用 EBPro 497 精确结构解析（拿到真实 alarm_mode / 6 种字比较符 / IEEE-754 threshold）
    structured = None
    if full_stream is not None and strs:
        structured = _parse_ceventlog_structured(full_stream, start_off + strs[0][0], archive_version=archive_version)

    device_name = (structured["device_name"] if structured else "") or (strs[0][1] if len(strs) >= 1 and strs[0][1] else "Local HMI")
    addr_pos = strs[2][0] if len(strs) >= 3 else -1
    addr_num = (structured["addr_num"] if structured and structured["addr_num"] else (strs[2][1] if len(strs) >= 3 else ""))
    area = strs[3][1] if len(strs) >= 4 else ""
    reg_code = structured["reg_code"] if (structured and structured["reg_code"] is not None) else (chunk[addr_pos - 1] if addr_pos >= 1 else None)
    if area in ("LB", "LW", "M", "I", "Q", "DB"):
        address = f"{area}{addr_num}" if addr_num else area
        inferred_mode = "bit" if area in ("LB", "M", "I", "Q") else "word"
    elif reg_code in (0, 1, 2, 3, 4, 5):
        inferred_area = "LB" if reg_code == 0 else ("RB" if reg_code == 1 else "")
        area = area if (area and len(area) <= 8 and area.isalnum()) else inferred_area
        address = f"{area}{addr_num}" if (area and addr_num) else addr_num
        inferred_mode = "bit"
    elif reg_code in (8, 9, 10, 11):
        inferred_area = "LW" if reg_code == 8 else ("RW" if reg_code == 9 else "")
        area = area if (area and len(area) <= 8 and area.isalnum()) else inferred_area
        address = f"{area}{addr_num}" if (area and addr_num) else addr_num
        inferred_mode = "word"
    else:
        address = addr_num
        inferred_mode = "word" if addr_num and not area else "bit"

    mode = structured["mode"] if structured else inferred_mode
    condition = structured["condition"] if structured else ("ON" if mode == "bit" else ">")
    threshold = structured["threshold"] if structured else (None if mode == "bit" else 0.0)
    category = structured["category"] if structured else 0

    # 报警消息优先取结构化字段，缺失时回退字体名后串
    message = structured["message"] if (structured and structured["message"]) else ""
    font_names = {"微软雅黑", "仿宋", "宋体", "Arial", "Droid Sans Fallback", "Microsoft YaHei", "SimSun"}
    if not message:
        for si, (_, txt) in enumerate(strs):
            if txt in font_names and si + 1 < len(strs) and strs[si + 1][1]:
                message = strs[si + 1][1]
                break
    if not message:
        cands = [t for _, t in strs if t and t not in font_names and t != device_name and not t.isdigit()]
        if cands:
            message = max(cands, key=len)

    return AlarmInfo(
        event_id=idx,
        mode=mode,
        condition=condition,
        threshold=threshold,
        category=category,
        device_name=device_name,
        address=address,
        area=area,
        message=message,
        start_offset=start_off,
        end_offset=end_off,
    )


def parse_alarms(stream: bytes, archive_version: int = 492) -> list[AlarmInfo]:
    """解析 .cmtp/.emtp 明文流中的全部 CEventLog 报警/事件记录。"""
    _ = archive_version
    first = stream.find(_CEVENTLOG_TAG)
    if first < 2:
        return []
    count = struct.unpack_from("<H", stream, first - 2)[0]
    if count == 0 or count > 2000:
        return []

    # 实证：CEventLog 记录间隔约 ~514..520 B（类大小 520 B），每条首串为 device_name（如 'Local HMI'）
    starts: list[int] = [first + len(_CEVENTLOG_TAG) + 1]
    if count > 1:
        search = starts[0]
        for _ in range(1, count):
            # 在 [search + 350, search + 1800] 内查找下一条含合法设备名的记录头
            found = -1
            lo = min(len(stream), search + 350)
            hi = min(len(stream) - 16, search + 1800)
            pos = lo
            while pos < hi:
                cand = stream.find(b"\xff\xfe\xff", pos, hi)
                if cand < 0:
                    break
                r = _read_cstring_at(stream, cand)
                if r is not None:
                    t1, _ = r
                    if t1 in ("Local HMI", "MainPLC") or ("HMI" in t1) or ("PLC" in t1):
                        # 排除末尾空槽串：检查前 2B/4B 或后续 80B 内有数字地址
                        sub = stream[cand : min(len(stream), cand + 100)]
                        if sub.count(b"\xff\xfe\xff") >= 3:
                            found = cand
                            break
                pos = cand + 3
            if found < 0:
                break
            starts.append(found)
            search = found

    alarms: list[AlarmInfo] = []
    for i, st in enumerate(starts):
        ed = starts[i + 1] if (i + 1 < len(starts)) else min(len(stream), st + 540)
        alarms.append(_parse_single_alarm(i, stream[st:ed], st, ed, full_stream=stream, archive_version=archive_version))
    return alarms


def validate_alarms(
    alarms: Sequence[dict[str, Any] | AlarmInfo],
    *,
    target_ext: str = ".cmtp",
) -> dict[str, Any]:
    """伯途同款事件/报警门禁校验。"""
    ext = str(target_ext or ".cmtp").strip().lower()
    if not ext.startswith("."):
        ext = "." + ext

    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    seen_ids: set[int] = set()

    for idx, raw_item in enumerate(alarms):
        item = raw_item.to_dict() if isinstance(raw_item, AlarmInfo) else dict(raw_item)
        ev_id = item.get("event_id", idx)
        try:
            ev_id_int = int(ev_id)
        except Exception:
            ev_id_int = idx
        if ev_id_int in seen_ids:
            errors.append({"code": "ALARM_DUPLICATE_EVENT_ID", "index": idx, "event_id": ev_id_int, "message": f"重复 event_id: {ev_id_int}"})
        seen_ids.add(ev_id_int)

        mode = str(item.get("mode") or "bit").strip().lower()
        cond = str(item.get("condition") or "").strip()
        threshold = item.get("threshold")
        category = item.get("category", 0)
        address = str(item.get("address") or "").strip()
        message = str(item.get("message") or "").strip()

        # 1) 位/字报警条件门禁
        if mode == "bit":
            if cond.upper() not in _BIT_CONDITIONS:
                errors.append({"code": "ALARM_BIT_CONDITION_INVALID", "index": idx, "condition": cond, "message": f"位报警仅允许 ON/OFF，实际 {cond!r}"})
        elif mode == "word":
            if cond not in _WORD_CONDITIONS:
                errors.append({"code": "ALARM_WORD_CONDITION_INVALID", "index": idx, "condition": cond, "message": f"字报警不支持比较符 {cond!r}"})
            if threshold is None or isinstance(threshold, bool) or not isinstance(threshold, (int, float)):
                errors.append({"code": "ALARM_WORD_THRESHOLD_REQUIRED", "index": idx, "message": "字报警必须提供数值 threshold"})
        else:
            errors.append({"code": "ALARM_MODE_INVALID", "index": idx, "mode": mode, "message": f"未知报警模式 {mode!r}"})

        # 2) category 合法范围 (0..255)
        try:
            cat_int = int(category)
            if not (0 <= cat_int <= 255):
                errors.append({"code": "ALARM_CATEGORY_OUT_OF_RANGE", "index": idx, "category": cat_int, "message": f"category 须在 0..255，实际 {cat_int}"})
        except Exception:
            errors.append({"code": "ALARM_CATEGORY_OUT_OF_RANGE", "index": idx, "category": category, "message": "category 须为整数"})

        # 3) message 非空与超 12 汉字防截断告警
        if not message:
            errors.append({"code": "ALARM_MESSAGE_EMPTY", "index": idx, "message": "报警文本 message 不可为空"})
        else:
            cjk_count = sum(1 for ch in message if "\u4e00" <= ch <= "\u9fff")
            if cjk_count > 12:
                warnings.append({
                    "code": "ALARM_MESSAGE_TRUNCATION_RISK",
                    "index": idx,
                    "cjk_count": cjk_count,
                    "message": f"报警文本含 {cjk_count} 个汉字 (>12)，小屏可能截断",
                })

        # 4) .emtp 符号地址阻断（.cmtp 放行）
        if ext == ".emtp" and address and _SYMBOLIC_ADDR_RE.search(address):
            errors.append({
                "code": "CAP_ALARM_EMTP_SYMBOLIC_UNSUPPORTED",
                "index": idx,
                "address": address,
                "message": f".emtp 目标机型不支持符号地址报警: {address}",
            })

    return {
        "ok": len(errors) == 0,
        "target_ext": ext,
        "alarm_count": len(alarms),
        "errors": errors,
        "warnings": warnings,
    }
