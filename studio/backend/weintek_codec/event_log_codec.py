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

EVENT_LOG_CALIBRATION_META: dict[str, Any] = {
    "ceventlog_record": {
        "class_rva_497": "0x3A24A64",
        "object_size_497": 520,
        "status": "parsed_header_and_strings",
        "exact_word_condition_enum": "uncalibrated",
        "exact_threshold_offset": "uncalibrated",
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


def _parse_single_alarm(idx: int, chunk: bytes, start_off: int, end_off: int) -> AlarmInfo:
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

    device_name = strs[0][1] if len(strs) >= 1 and strs[0][1] else "Local HMI"
    addr_pos = strs[2][0] if len(strs) >= 3 else -1
    addr_num = strs[2][1] if len(strs) >= 3 else ""
    area = strs[3][1] if len(strs) >= 4 else ""
    reg_code = chunk[addr_pos - 1] if addr_pos >= 1 else None
    if area in ("LB", "LW", "M", "I", "Q", "DB"):
        address = f"{area}{addr_num}" if addr_num else area
        mode = "bit" if area in ("LB", "M", "I", "Q") else "word"
    elif reg_code in (0, 1, 2, 3, 4, 5):
        # Local HMI / PLC 位寄存器码（0=LB, 1=RB, 2=RBI 等）
        inferred_area = "LB" if reg_code == 0 else ("RB" if reg_code == 1 else "")
        area = area if (area and len(area) <= 8 and area.isalnum()) else inferred_area
        address = f"{area}{addr_num}" if (area and addr_num) else addr_num
        mode = "bit"
    elif reg_code in (8, 9, 10, 11):
        # Local HMI 字寄存器码（8=LW, 9=RW, 10=RWI 等）
        inferred_area = "LW" if reg_code == 8 else ("RW" if reg_code == 9 else "")
        area = area if (area and len(area) <= 8 and area.isalnum()) else inferred_area
        address = f"{area}{addr_num}" if (area and addr_num) else addr_num
        mode = "word"
    else:
        address = addr_num
        mode = "word" if addr_num and not area else "bit"

    # 报警消息通常紧跟字体名（如 '微软雅黑' / '仿宋' / 'Arial' / 'Droid Sans Fallback'）
    font_names = {"微软雅黑", "仿宋", "宋体", "Arial", "Droid Sans Fallback", "Microsoft YaHei", "SimSun"}
    message = ""
    for si, (_, txt) in enumerate(strs):
        if txt in font_names and si + 1 < len(strs) and strs[si + 1][1]:
            message = strs[si + 1][1]
            break
    if not message:
        # 回退取最长的可读字符串
        cands = [t for _, t in strs if t and t not in font_names and t != device_name and not t.isdigit()]
        if cands:
            message = max(cands, key=len)

    return AlarmInfo(
        event_id=idx,
        mode=mode,
        condition="ON" if mode == "bit" else ">",
        threshold=None if mode == "bit" else 0.0,
        category=0,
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
        alarms.append(_parse_single_alarm(i, stream[st:ed], st, ed))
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
