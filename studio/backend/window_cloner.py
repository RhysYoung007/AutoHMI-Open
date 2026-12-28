# -*- coding: utf-8 -*-
"""Stage 2.6（P6-3）：多工位 / 多轴一键克隆向导（严格限制 10~49 窗口号安全区）。"""
from __future__ import annotations

import copy
import re
from typing import Any

from .ir_schema import normalize_ir

_ADDR_RE = re.compile(r"^(LB|LW|RB|RW|M|D|X|Y|W|MW)(\s*-?\s*)(\d+)$", re.IGNORECASE)


def _step_address(addr: str, step_index: int, bit_step: int, word_step: int) -> str:
    s = str(addr or "").strip()
    m = _ADDR_RE.match(s)
    if not m:
        return s
    prefix = m.group(1).upper()
    sep = m.group(2)
    num = int(m.group(3))
    is_bit = prefix in ("LB", "RB", "M", "X", "Y")
    delta = (bit_step if is_bit else word_step) * step_index
    return f"{prefix}{sep}{num + delta}"


def clone_windows_batch(
    raw_ir: dict[str, Any],
    *,
    source_window_id: int,
    count: int = 1,
    title_pattern: str = "工位_{i}",
    bit_step: int = 10,
    word_step: int = 10,
) -> dict[str, Any]:
    """
    批量克隆源业务窗口 count 次（1~20），严格分配在 10~49 安全业务区。
    自动按 bit_step / word_step 递增重绑页内所有 LB/LW/RB/RW/M/D 地址与唯一控件 ID。
    """
    ir = normalize_ir(raw_ir)
    if count < 1 or count > 20:
        raise ValueError("克隆数量 count 必须在 1~20 之间")

    src = next((w for w in ir["windows"] if int(w["id"]) == int(source_window_id)), None)
    if src is None:
        raise ValueError(f"未找到源窗口: {source_window_id}")
    if src.get("window_group") == "system":
        raise ValueError("禁止克隆只读系统窗口")

    used_ids = {int(w["id"]) for w in ir["windows"]}
    free_ids = [i for i in range(10, 50) if i not in used_ids]
    if len(free_ids) < count:
        raise ValueError(
            f"10~49 安全业务区剩余空闲窗口不足：需要 {count} 个，仅剩 {len(free_ids)} 个"
        )

    created_summary: list[dict[str, Any]] = []
    for k in range(1, count + 1):
        new_wid = free_ids[k - 1]
        new_win = copy.deepcopy(src)
        new_win["id"] = new_wid
        try:
            new_title = title_pattern.format(i=k, id=new_wid)
        except Exception:
            new_title = f"{title_pattern}_{k}"
        new_win["title"] = new_title[:80]
        new_win["readonly"] = False

        sample_addrs: list[dict[str, str]] = []
        for idx, w in enumerate(new_win.get("widgets") or []):
            w["id"] = f"w{new_wid}_{idx}_{w.get('kind', 'obj')}"
            old_addr = str(w.get("address") or "").strip()
            if old_addr:
                new_addr = _step_address(old_addr, k, int(bit_step), int(word_step))
                w["address"] = new_addr
                if len(sample_addrs) < 4 and new_addr != old_addr:
                    sample_addrs.append({"old": old_addr, "new": new_addr})
            props = w.setdefault("props", {})
            if props.get("write_address"):
                props["write_address"] = _step_address(
                    str(props["write_address"]), k, int(bit_step), int(word_step)
                )

        ir["windows"].append(new_win)
        created_summary.append(
            {
                "window_id": new_wid,
                "title": new_win["title"],
                "widget_count": len(new_win.get("widgets") or []),
                "sample_stepped_addrs": sample_addrs,
            }
        )

    return {
        "ok": True,
        "source_window_id": int(source_window_id),
        "created_count": len(created_summary),
        "created": created_summary,
        "ir": ir,
    }
