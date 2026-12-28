# -*- coding: utf-8 -*-
"""Clean-Room 原位保真回写引擎（微创 byte-level patcher + Fail-Closed 地址防呆 + PNG 哈希守恒核验）。

设计红线：
  - 100% Clean-Room 自研，零依赖 superebpro-mcp-main；
  - 绝不修改源工程文件，绝不整包重建丢弃未解析字节；
  - 变长 CStringW（变短/等长/变长中英文）精确重算长度头，按流偏移降序应用避免多处修改互串；
  - 回写前执行 Fail-Closed PLC 地址互锁（拦截位/字错配、系统保留区误写与非法语法）。
"""
from __future__ import annotations

import hashlib
import re
import struct
from pathlib import Path
from typing import Any

from . import container
from .archive_reader import (
    _FIRST_DEF,
    _OBJ_TAG,
    _clean_text,
    _extract_address_hint,
    _extract_readable_label,
    _extract_rect_near,
    read_weintek_archive,
)
from .event_log_codec import parse_alarms
from .picture_library import extract_picture_library
from .window_slots import parse_project_layout

_BIT_PART_TYPES = {20, 23}          # bit lamp / bit switch
_WORD_PART_TYPES = {24, 25, 29, 30} # word lamp / word switch / numeric display / numeric input
_ADDR_RE = re.compile(r"^(LB|LW|RW|RW_A|EM\d+|M|D|X|Y|R|B|W)(-?)(\d+)$", re.IGNORECASE)
_BIT_PREFIXES = {"LB", "X", "Y", "M", "B"}
_WORD_PREFIXES = {"LW", "RW", "RW_A", "D", "W", "R"}
_SKIP_LABELS = {
    "0",
    "Local HMI",
    "Arial",
    "Microsoft YaHei",
    "微软雅黑",
    "宋体",
    "黑体",
    "SimSun",
    "SimHei",
    "MiSans",
    "MiSans Medium",
    "MiSans Regular",
    "Dubai",
    "Dubai Medium",
    "Layer 1",
    "阶层 1",
    "#.#",
    "##.#",
    "###.#",
}


class PatchValidationError(Exception):
    """回写参数或 Fail-Closed 地址互锁异常。"""


def validate_plc_address_edit(part_type: int, new_addr: str) -> tuple[bool, str]:
    """Fail-Closed PLC 地址防呆校验，返回 (ok, reason)。"""
    raw = (new_addr or "").strip()
    if not raw:
        return False, "ADDR_EMPTY: 地址不能为空"
    if any(ch.isspace() for ch in raw):
        return False, f"ADDR_SYNTAX_INVALID: 地址包含非法空白字符 ({raw!r})"
    m = _ADDR_RE.match(raw)
    if not m:
        return False, f"ADDR_SYNTAX_INVALID: 无法识别的地址格式 ({raw!r})"

    prefix = m.group(1).upper()
    has_dash = bool(m.group(2))
    idx = int(m.group(3))

    # 系统保留区误写拦截（LW-9000..9999 / LB-9000..9999）
    if prefix in ("LW", "LB") and (has_dash or 9000 <= idx <= 9999):
        if 9000 <= idx <= 9999:
            return False, f"ADDR_SYSTEM_RESERVED: 禁止写入系统保留区地址 ({raw})"

    # 位/字类型错配拦截
    is_bit = prefix in _BIT_PREFIXES
    is_word = prefix in _WORD_PREFIXES or prefix.startswith("EM")
    if part_type in _BIT_PART_TYPES and not is_bit:
        return False, f"ADDR_TYPE_MISMATCH: 位控件 (pt={part_type}) 不能绑定字地址 ({raw})"
    if part_type in _WORD_PART_TYPES and not is_word:
        return False, f"ADDR_TYPE_MISMATCH: 字/数值控件 (pt={part_type}) 不能绑定位地址 ({raw})"

    return True, ""


def _encode_cstr_w(text: str) -> bytes:
    """编码 MFC CStringW（兼容短串 <0xFF 与长串 0xFF+u16）。"""
    enc = text.encode("utf-16-le")
    n_chars = len(enc) // 2
    if n_chars < 0xFF:
        return b"\xff\xfe\xff" + bytes([n_chars]) + enc
    if n_chars <= 0xFFFF:
        return b"\xff\xfe\xff\xff" + struct.pack("<H", n_chars) + enc
    raise PatchValidationError(f"CStringW 超长 ({n_chars} chars)")


def _read_cstr_w_span(buf: bytes, pos: int) -> tuple[str, int] | None:
    """返回 (decoded_text, end_offset) 或 None。"""
    if pos + 4 > len(buf) or buf[pos : pos + 3] != b"\xff\xfe\xff":
        return None
    n = buf[pos + 3]
    cur = pos + 4
    if n == 0xFF:
        if cur + 2 > len(buf):
            return None
        n = struct.unpack_from("<H", buf, cur)[0]
        cur += 2
    end = cur + n * 2
    if end > len(buf):
        return None
    try:
        return buf[cur:end].decode("utf-16-le"), end
    except UnicodeDecodeError:
        return None


def _scan_win_markers(raw: bytes) -> list[tuple[int, int]]:
    markers: list[tuple[int, int]] = []
    p_def = raw.find(_FIRST_DEF)
    if p_def >= 0 and p_def + len(_FIRST_DEF) < len(raw):
        pt = raw[p_def + len(_FIRST_DEF)]
        if 0x10 <= pt <= 0x75:
            markers.append((p_def, pt))
    pos = 0
    while pos < len(raw) - 6:
        idx = raw.find(_OBJ_TAG, pos)
        if idx < 0:
            break
        pt = raw[idx + 2]
        if 0x14 <= pt <= 0x75 and raw[idx + 3 : idx + 6] == b"\xff\xfe\xff":
            markers.append((idx, pt))
            pos = idx + 6
        else:
            pos = idx + 2
    markers.sort(key=lambda x: x[0])
    dedup: list[tuple[int, int]] = []
    for off, pt in markers:
        if dedup and off - dedup[-1][0] < 16:
            continue
        dedup.append((off, pt))
    return dedup


def _locate_rect_offset(chunk: bytes, win_w: int, win_h: int, pt: int) -> int | None:
    """定位与 _extract_rect_near 完全一致的 <4i 偏移。"""
    target = _extract_rect_near(chunk, win_w, win_h, pt=pt)
    if target == (0, 0, 0, 0) or pt == 45:
        return None
    tx1, ty1, tw, th = target
    tx2 = tx1 + tw - 1
    ty2 = ty1 + th - 1
    needle = struct.pack("<4i", tx1, ty1, tx2, ty2)
    # 优先在对应偏移窗口内查找，避免误命中复制模板矩形
    if pt in (29, 30, 31, 32):
        idx = chunk.find(needle, 476, min(len(chunk), 564))
        if idx >= 0:
            return idx
    idx = chunk.find(needle, 180, min(len(chunk), 1024))
    if idx >= 0:
        return idx
    idx = chunk.find(needle, 16)
    return idx if idx >= 0 else None


def _locate_label_span(chunk: bytes) -> tuple[int, int, str] | None:
    """定位与 _extract_readable_label 完全一致的 CStringW 字节区间（V4.7 动态跳过头部 3 个设备名槽位）。"""
    pos = 0
    limit = min(len(chunk) - 8, 1536)
    dev_names: set[str] = set()
    cands: list[tuple[int, int, str]] = []
    while pos < limit:
        idx = chunk.find(b"\xff\xfe\xff", pos, limit)
        if idx < 0:
            break
        sp = _read_cstr_w_span(chunk, idx)
        if sp is not None:
            raw_txt, end = sp
            cleaned = _clean_text(raw_txt)
            if idx < 115:
                if cleaned:
                    dev_names.add(cleaned)
            elif idx >= 150 and cleaned and cleaned not in _SKIP_LABELS and len(cleaned) <= 40:
                cands.append((idx, end, cleaned))
        pos = idx + 4
    blocked = _SKIP_LABELS | dev_names
    for c in cands:
        if c[2] not in blocked and not c[2].isdigit():
            return c
    return None


def _locate_addr_span(chunk: bytes, pt: int) -> tuple[int, int, str] | None:
    """定位与 _extract_address_hint 完全一致的地址索引 CStringW 字节区间。"""
    if pt in (21, 22, 45):
        return None
    idx = chunk.find(b"\xff\xfe\xff", 96, min(len(chunk) - 8, 180))
    if idx < 0:
        return None
    sp = _read_cstr_w_span(chunk, idx)
    if sp is None:
        return None
    txt, end = sp
    cleaned = _clean_text(txt)
    if cleaned and cleaned != "0":
        return idx, end, cleaned
    return None


def _picture_hashes(stream: bytes, archive_version: int) -> dict[str, str]:
    try:
        lib = extract_picture_library(stream, archive_version)
        return {guid: entry.sha256 for guid, entry in lib.raw_images.items()}
    except Exception:
        return {}


def patch_archive_bytes(
    raw_bytes: bytes,
    changes: list[dict[str, Any]],
    *,
    strict_address_guard: bool = True,
) -> dict[str, Any]:
    """对 .cmtp/.emtp 原始字节执行微创原位回写，返回 (patched_bytes + 完整审计摘要)。"""
    src_sha = hashlib.sha256(raw_bytes).hexdigest()
    cf = container.unpack_bytes(raw_bytes)
    stream = cf.stream
    aver = cf.info.archive_version
    layout = parse_project_layout(stream, aver)
    pics_before = _picture_hashes(stream, aver)

    # 收集字节补丁：(start_off, end_off, replacement_bytes, change_meta)
    edits: list[tuple[int, int, bytes, dict[str, Any]]] = []
    blocked: list[dict[str, Any]] = []

    # 缓存窗口内对象坐标修改（支持同控件连续改 x/y/w/h 合并）
    rect_updates: dict[tuple[int, int], dict[str, int]] = {}
    win_markers_cache: dict[int, list[tuple[int, int]]] = {}

    def _get_markers(wid: int) -> list[tuple[int, int]]:
        if wid not in win_markers_cache:
            win_markers_cache[wid] = _scan_win_markers(layout.windows[wid].raw_bytes)
        return win_markers_cache[wid]

    for ch in changes or []:
        target = ch.get("target", "obj")
        field = str(ch.get("field") or "")
        new_val = ch.get("newVal")

        if target == "project" and field == "startup_window_id":
            try:
                next_wid = int(new_val)
            except (TypeError, ValueError):
                blocked.append({"change": ch, "reason": "INVALID_STARTUP_WINDOW"})
                continue
            if next_wid not in layout.windows:
                blocked.append({"change": ch, "reason": f"STARTUP_WINDOW_NOT_FOUND: W{next_wid}"})
                continue
            # Section 3 startup_win 偏移位于 Section 2 结束处；直接比对并精确定位 <u16>
            pos = stream.find(struct.pack("<I", 112233), 0, 256)
            if pos >= 27:
                sw_off = pos - 27
                old_sw = struct.unpack_from("<H", stream, sw_off)[0]
                if old_sw == layout.startup_win:
                    edits.append((sw_off, sw_off + 2, struct.pack("<H", next_wid), {"target": "project", "field": field, "oldVal": old_sw, "newVal": next_wid}))
                    continue
            blocked.append({"change": ch, "reason": "STARTUP_OFFSET_NOT_LOCATED"})
            continue

        if target == "alarm" and field == "message":
            alarms = parse_alarms(stream, aver)
            old_msg = str(ch.get("oldVal") or "")
            new_msg = str(new_val or "")
            if not new_msg:
                blocked.append({"change": ch, "reason": "ALARM_MESSAGE_EMPTY"})
                continue
            ev_id = ch.get("event_id")
            matched = next(
                (a for a in alarms if (ev_id is not None and a.event_id == int(ev_id)) or (old_msg and a.message == old_msg)),
                None,
            )
            if matched is None:
                blocked.append({"change": ch, "reason": "ALARM_NOT_FOUND"})
                continue
            needle = _encode_cstr_w(matched.message)
            # 在该报警条目附近精确定位（优先 start_offset..end_offset）
            search_lo = max(0, matched.start_offset)
            search_hi = min(len(stream), max(matched.end_offset + 64, matched.start_offset + 1024))
            hit = stream.find(needle, search_lo, search_hi)
            if hit < 0:
                hit = stream.find(needle)
            if hit < 0:
                blocked.append({"change": ch, "reason": "ALARM_CSTR_OFFSET_NOT_FOUND"})
                continue
            edits.append((hit, hit + len(needle), _encode_cstr_w(new_msg), {"target": "alarm", "event_id": matched.event_id, "field": "message", "oldVal": matched.message, "newVal": new_msg}))
            continue

        # 控件级修改 (target == "obj")
        try:
            wid = int(ch.get("winId"))
        except (TypeError, ValueError):
            blocked.append({"change": ch, "reason": "INVALID_WINDOW_ID"})
            continue
        if wid not in layout.windows:
            blocked.append({"change": ch, "reason": f"WINDOW_NOT_FOUND: W{wid}"})
            continue
        obj_id = str(ch.get("objId") or "")
        m_obj = re.match(r"^w(\d+)_obj(\d+)$", obj_id)
        if not m_obj:
            blocked.append({"change": ch, "reason": f"INVALID_OBJ_ID: {obj_id}"})
            continue
        obj_idx = int(m_obj.group(2))
        markers = _get_markers(wid)
        if obj_idx >= len(markers):
            blocked.append({"change": ch, "reason": f"OBJ_INDEX_OUT_OF_RANGE: {obj_id}"})
            continue

        win = layout.windows[wid]
        rel_off, pt = markers[obj_idx]
        rel_end = markers[obj_idx + 1][0] if obj_idx + 1 < len(markers) else len(win.raw_bytes)
        chunk = win.raw_bytes[rel_off:rel_end]
        abs_base = win.start_offset + rel_off

        if field in ("x", "y", "w", "h"):
            try:
                nv = int(round(float(new_val)))
            except (TypeError, ValueError):
                blocked.append({"change": ch, "reason": f"INVALID_RECT_VALUE: {new_val}"})
                continue
            if field in ("w", "h") and nv < 4:
                blocked.append({"change": ch, "reason": f"RECT_TOO_SMALL: {field}={nv}"})
                continue
            rect_updates.setdefault((wid, obj_idx), {})[field] = max(0, nv)
            continue

        if field == "text":
            new_txt = str(new_val or "")
            span = _locate_label_span(chunk)
            if span is None:
                blocked.append({"change": ch, "reason": f"LABEL_OFFSET_NOT_FOUND: {obj_id}"})
                continue
            s_rel, e_rel, old_txt = span
            edits.append(
                (
                    abs_base + s_rel,
                    abs_base + e_rel,
                    _encode_cstr_w(new_txt),
                    {"target": "obj", "winId": wid, "objId": obj_id, "field": "text", "oldVal": old_txt, "newVal": new_txt},
                )
            )
            continue

        if field == "address":
            new_addr = str(new_val or "").strip()
            if strict_address_guard:
                ok_addr, reason = validate_plc_address_edit(pt, new_addr)
                if not ok_addr:
                    blocked.append({"change": ch, "reason": reason})
                    continue
            span = _locate_addr_span(chunk, pt)
            if span is None:
                blocked.append({"change": ch, "reason": f"ADDR_OFFSET_NOT_FOUND: {obj_id}"})
                continue
            s_rel, e_rel, old_raw_idx = span
            # 保留纯数字索引格式（若原槽为 '16' 而用户输入 'LW16'，提取 '16' 保持原生二进制规范）
            m_addr = _ADDR_RE.match(new_addr)
            if old_raw_idx.isdigit() and m_addr:
                write_str = m_addr.group(3)
            else:
                write_str = new_addr
            edits.append(
                (
                    abs_base + s_rel,
                    abs_base + e_rel,
                    _encode_cstr_w(write_str),
                    {
                        "target": "obj",
                        "winId": wid,
                        "objId": obj_id,
                        "field": "address",
                        "oldVal": _extract_address_hint(chunk, pt) or old_raw_idx,
                        "newVal": new_addr,
                    },
                )
            )
            continue

        blocked.append({"change": ch, "reason": f"UNSUPPORTED_FIELD: {field}"})

    # 合并同控件的矩形更新（单次 16B 原位替换）
    for (wid, obj_idx), updates in rect_updates.items():
        win = layout.windows[wid]
        markers = _get_markers(wid)
        rel_off, pt = markers[obj_idx]
        rel_end = markers[obj_idx + 1][0] if obj_idx + 1 < len(markers) else len(win.raw_bytes)
        chunk = win.raw_bytes[rel_off:rel_end]
        r_off = _locate_rect_offset(chunk, win.width, win.height, pt)
        if r_off is None:
            blocked.append({"change": {"winId": wid, "objId": f"w{wid}_obj{obj_idx}", "field": "rect"}, "reason": "RECT_OFFSET_NOT_FOUND"})
            continue
        x1, y1, x2, y2 = struct.unpack_from("<4i", chunk, r_off)
        cur_x, cur_y, cur_w, cur_h = x1, y1, x2 - x1 + 1, y2 - y1 + 1
        nx = updates.get("x", cur_x)
        ny = updates.get("y", cur_y)
        nw = updates.get("w", cur_w)
        nh = updates.get("h", cur_h)
        nx2 = nx + nw - 1
        ny2 = ny + nh - 1
        abs_off = win.start_offset + rel_off + r_off
        edits.append(
            (
                abs_off,
                abs_off + 16,
                struct.pack("<4i", nx, ny, nx2, ny2),
                {
                    "target": "obj",
                    "winId": wid,
                    "objId": f"w{wid}_obj{obj_idx}",
                    "field": "rect",
                    "oldVal": [cur_x, cur_y, cur_w, cur_h],
                    "newVal": [nx, ny, nw, nh],
                },
            )
        )

    # 按流偏移降序执行微创原位替换，避免变长改动导致后续偏移失效
    edits.sort(key=lambda e: e[0], reverse=True)
    buf = bytearray(stream)
    applied: list[dict[str, Any]] = []
    last_start = len(buf) + 1
    for start, end, repl, meta in edits:
        if end > last_start:
            blocked.append({"change": meta, "reason": "OVERLAPPING_PATCH_SKIPPED"})
            continue
        buf[start:end] = repl
        last_start = start
        applied.append(meta)
    applied.reverse()

    patched_cf = container.ContainerFile(
        info=cf.info,
        stream=bytes(buf),
        raw_len=cf.raw_len,
        trailing_zeros=cf.trailing_zeros,
    )
    patched_bytes = container.pack_bytes(patched_cf)
    patched_sha = hashlib.sha256(patched_bytes).hexdigest()

    # 自动二次重读守恒核验（PNG SHA-256 + 窗口数）
    check_cf = container.unpack_bytes(patched_bytes)
    pics_after = _picture_hashes(check_cf.stream, check_cf.info.archive_version)
    png_hash_match = pics_before == pics_after
    layout_after = parse_project_layout(check_cf.stream, check_cf.info.archive_version)
    win_count_before = len(layout.business_window_ids)
    win_count_after = len(layout_after.business_window_ids)

    return {
        "ok": len(blocked) == 0 and png_hash_match and (win_count_before == win_count_after),
        "patched_bytes": patched_bytes,
        "audit": {
            "source_sha256": src_sha,
            "patched_sha256": patched_sha,
            "source_bytes": len(raw_bytes),
            "patched_bytes_len": len(patched_bytes),
            "stream_delta_bytes": len(buf) - len(stream),
            "png_count_before": len(pics_before),
            "png_count_after": len(pics_after),
            "png_hash_match": png_hash_match,
            "window_count_before": win_count_before,
            "window_count_after": win_count_after,
            "applied_count": len(applied),
            "blocked_count": len(blocked),
            "applied": applied,
            "blocked": blocked,
        },
    }


def patch_archive_file(
    src_path: str | Path,
    dst_path: str | Path,
    changes: list[dict[str, Any]],
    *,
    strict_address_guard: bool = True,
) -> dict[str, Any]:
    """只读读取 src_path，微创回写输出至 dst_path（严禁原地覆盖源工程）。"""
    src = Path(src_path).resolve()
    dst = Path(dst_path).resolve()
    if src == dst:
        raise PatchValidationError("严禁原地覆盖源工程文件")
    raw = src.read_bytes()
    res = patch_archive_bytes(raw, changes, strict_address_guard=strict_address_guard)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(res["patched_bytes"])
    # 附带二次文件级重读校验（确保落盘可读）
    _ = read_weintek_archive(dst)
    return {
        "ok": res["ok"],
        "out_path": str(dst),
        "audit": res["audit"],
    }
