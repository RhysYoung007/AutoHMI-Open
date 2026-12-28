# -*- coding: utf-8 -*-
"""离线外科手术批量改屏指令解析器（Ctrl+K 快捷命令栏，100% 离线确定性规则 + Fail-Closed 校验）。"""
from __future__ import annotations

import re
from typing import Any

from .weintek_codec.archive_patcher import validate_plc_address_edit

_ADDR_PARTS_RE = re.compile(r"^(LB|LW|RW|D|M)(\d+)$", re.IGNORECASE)
_RANGE_OFFSET_RE = re.compile(
    r"^(?:窗口\s*(\d+)|W\s*(\d+)|全工程)\s+(LB|LW|RW|D|M)(\d+)\s*(?:\.\.|~|-|至)\s*(?:LB|LW|RW|D|M)?(\d+)\s*(?:偏移)?\s*([+-]\d+)$",
    re.IGNORECASE,
)
_TEXT_REPLACE_RE = re.compile(
    r'^(?:窗口\s*(\d+)|W\s*(\d+)|全工程)\s+(?:替换|文本替换)\s+["\']?([^"\'\s>\-]+)["\']?\s*(?:为|->|=>)\s*["\']?([^"\']+)["\']?$',
    re.IGNORECASE,
)
_ADDR_REPLACE_RE = re.compile(
    r"^(?:窗口\s*(\d+)|W\s*(\d+)|全工程)\s+(?:地址\s+)?([A-Za-z]+-?\d+)\s*(?:改为|->|=>)\s*([A-Za-z]+-?\d+)$",
    re.IGNORECASE,
)
_RECT_SHIFT_RE = re.compile(
    r"^(?:窗口\s*(\d+)|W\s*(\d+)|全工程)\s+(?:坐标\s+|尺寸\s+)?(x|y|w|h)\s*([+-]\d+)$",
    re.IGNORECASE,
)


def _target_windows(scene: dict[str, Any], win_id_a: str | None, win_id_b: str | None) -> list[dict[str, Any]]:
    wid_str = win_id_a or win_id_b
    wins = scene.get("windows") or []
    if not wid_str:
        return wins
    wid = int(wid_str)
    return [w for w in wins if int(w.get("id", -1)) == wid]


def parse_and_preview_surgical_command(scene: dict[str, Any], command_text: str) -> dict[str, Any]:
    """解析 4 类离线外科手术指令，返回 Dry-Run 预览表与可装入修改清单的白名单 ops[]。"""
    cmd = (command_text or "").strip()
    if not cmd:
        return {"ok": False, "error": "请输入指令，例如：窗口11 LW10..LW20 偏移 +100", "cmd_type": "empty", "ops": [], "blocked": [], "preview": []}

    ops: list[dict[str, Any]] = []
    blocked: list[dict[str, Any]] = []
    preview: list[dict[str, Any]] = []

    # 1. 地址区间偏移：窗口11 LW10..LW20 偏移 +100
    m = _RANGE_OFFSET_RE.match(cmd)
    if m:
        wins = _target_windows(scene, m.group(1), m.group(2))
        area = m.group(3).upper()
        lo, hi = int(m.group(4)), int(m.group(5))
        if lo > hi:
            lo, hi = hi, lo
        delta = int(m.group(6))
        for w in wins:
            for o in w.get("objects") or []:
                if o.get("hidden") or o.get("part_type") == 45:
                    continue
                addr = str(o.get("address") or "").strip().upper()
                ma = _ADDR_PARTS_RE.match(addr)
                if not ma or ma.group(1).upper() != area:
                    continue
                idx = int(ma.group(2))
                if not (lo <= idx <= hi):
                    continue
                new_idx = idx + delta
                new_addr = f"{area}{new_idx}" if new_idx >= 0 else f"{area}{new_idx}"
                ok_a, reason = validate_plc_address_edit(int(o.get("part_type") or 0), new_addr)
                if not ok_a:
                    blocked.append({"winId": w["id"], "objId": o["id"], "oldVal": addr, "newVal": new_addr, "reason": reason})
                    preview.append({"status": "red", "winId": w["id"], "objId": o["id"], "field": "address", "oldVal": addr, "newVal": new_addr, "reason": reason})
                else:
                    op = {"target": "obj", "winId": w["id"], "objId": o["id"], "field": "address", "oldVal": addr, "newVal": new_addr}
                    ops.append(op)
                    preview.append({"status": "green", "winId": w["id"], "objId": o["id"], "field": "address", "oldVal": addr, "newVal": new_addr, "reason": "通过互锁"})
        return {"ok": len(blocked) == 0, "cmd_type": "address_range_offset", "command": cmd, "summary": {"matched": len(preview), "valid": len(ops), "blocked": len(blocked)}, "ops": ops, "blocked": blocked, "preview": preview}

    # 2. 文本批量替换：全工程 替换 速度 为 线速度
    m = _TEXT_REPLACE_RE.match(cmd)
    if m:
        wins = _target_windows(scene, m.group(1), m.group(2))
        src_txt, dst_txt = m.group(3), m.group(4).strip()
        for w in wins:
            for o in w.get("objects") or []:
                old_txt = str(o.get("text") or "")
                if old_txt and src_txt in old_txt:
                    new_txt = old_txt.replace(src_txt, dst_txt)
                    op = {"target": "obj", "winId": w["id"], "objId": o["id"], "field": "text", "oldVal": old_txt, "newVal": new_txt}
                    ops.append(op)
                    preview.append({"status": "green", "winId": w["id"], "objId": o["id"], "field": "text", "oldVal": old_txt, "newVal": new_txt, "reason": "文本命中"})
        return {"ok": True, "cmd_type": "text_replace", "command": cmd, "summary": {"matched": len(preview), "valid": len(ops), "blocked": 0}, "ops": ops, "blocked": [], "preview": preview}

    # 3. 精确地址替换：窗口11 LW16 改为 LW200
    m = _ADDR_REPLACE_RE.match(cmd)
    if m:
        wins = _target_windows(scene, m.group(1), m.group(2))
        old_a, new_a = m.group(3).upper(), m.group(4).upper()
        for w in wins:
            for o in w.get("objects") or []:
                cur_a = str(o.get("address") or "").strip().upper()
                if cur_a != old_a:
                    continue
                ok_a, reason = validate_plc_address_edit(int(o.get("part_type") or 0), new_a)
                if not ok_a:
                    blocked.append({"winId": w["id"], "objId": o["id"], "oldVal": cur_a, "newVal": new_a, "reason": reason})
                    preview.append({"status": "red", "winId": w["id"], "objId": o["id"], "field": "address", "oldVal": cur_a, "newVal": new_a, "reason": reason})
                else:
                    op = {"target": "obj", "winId": w["id"], "objId": o["id"], "field": "address", "oldVal": cur_a, "newVal": new_a}
                    ops.append(op)
                    preview.append({"status": "green", "winId": w["id"], "objId": o["id"], "field": "address", "oldVal": cur_a, "newVal": new_a, "reason": "通过互锁"})
        return {"ok": len(blocked) == 0, "cmd_type": "address_replace", "command": cmd, "summary": {"matched": len(preview), "valid": len(ops), "blocked": len(blocked)}, "ops": ops, "blocked": blocked, "preview": preview}

    # 4. 批量坐标/尺寸微调：窗口11 坐标 x +10
    m = _RECT_SHIFT_RE.match(cmd)
    if m:
        wins = _target_windows(scene, m.group(1), m.group(2))
        fld = m.group(3).lower()
        delta = int(m.group(4))
        for w in wins:
            for o in w.get("objects") or []:
                if o.get("hidden") or o.get("part_type") == 45:
                    continue
                old_v = int(o.get(fld) or 0)
                new_v = old_v + delta
                if fld in ("w", "h") and new_v < 4:
                    blocked.append({"winId": w["id"], "objId": o["id"], "oldVal": old_v, "newVal": new_v, "reason": "RECT_TOO_SMALL"})
                    preview.append({"status": "red", "winId": w["id"], "objId": o["id"], "field": fld, "oldVal": old_v, "newVal": new_v, "reason": "RECT_TOO_SMALL"})
                elif fld in ("x", "y") and new_v < 0:
                    blocked.append({"winId": w["id"], "objId": o["id"], "oldVal": old_v, "newVal": new_v, "reason": "COORD_NEGATIVE"})
                    preview.append({"status": "red", "winId": w["id"], "objId": o["id"], "field": fld, "oldVal": old_v, "newVal": new_v, "reason": "COORD_NEGATIVE"})
                else:
                    ops.append({"target": "obj", "winId": w["id"], "objId": o["id"], "field": fld, "oldVal": old_v, "newVal": new_v})
                    preview.append({"status": "green", "winId": w["id"], "objId": o["id"], "field": fld, "oldVal": old_v, "newVal": new_v, "reason": "坐标微调"})
        return {"ok": len(blocked) == 0, "cmd_type": "rect_shift", "command": cmd, "summary": {"matched": len(preview), "valid": len(ops), "blocked": len(blocked)}, "ops": ops, "blocked": blocked, "preview": preview}

    return {
        "ok": False,
        "cmd_type": "unknown",
        "command": cmd,
        "error": "未识别指令格式。支持：窗口11 LW10..LW20 偏移 +100 ｜ 全工程 替换 旧文本 为 新文本 ｜ 窗口11 LW16 改为 LW200 ｜ 窗口11 坐标 x +10",
        "summary": {"matched": 0, "valid": 0, "blocked": 0},
        "ops": [],
        "blocked": [],
        "preview": [],
    }
