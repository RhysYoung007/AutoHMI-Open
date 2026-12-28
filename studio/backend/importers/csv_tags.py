# -*- coding: utf-8 -*-
"""通用 CSV 点表导入器。"""
from __future__ import annotations

import csv
import io
import re
from typing import Any

from .tag_classifier import _assign_default_address, build_ir_from_tags, classify_tag_group


def parse_csv_tags(content: bytes, *, title: str = "CSV 点表工程") -> dict[str, Any]:
    """解析通用 CSV 点表（自动兼容 UTF-8 / UTF-8-SIG / GBK）。"""
    text = None
    for enc in ("utf-8-sig", "utf-8", "gbk"):
        try:
            text = content.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise ValueError("无法识别 CSV 文件编码")

    reader = csv.DictReader(io.StringIO(text))
    tags: list[dict[str, Any]] = []
    lw_idx, lb_idx = 200, 200
    for idx, row in enumerate(reader):
        norm = {str(k).strip().lower(): str(v).strip() for k, v in row.items() if k is not None}
        name = norm.get("name") or norm.get("tag") or norm.get("变量名") or f"Tag_{idx}"
        dt = (norm.get("data_type") or norm.get("type") or norm.get("数据类型") or "INT16").upper()
        access = (norm.get("access") or norm.get("读写") or "rw").lower()
        if access in ("只读", "r", "read", "readonly"):
            access = "ro"
        else:
            access = "rw"
        addr = norm.get("address") or norm.get("addr") or norm.get("地址") or ""
        if not addr:
            addr, lw_idx, lb_idx = _assign_default_address(dt, lw_idx, lb_idx)
        group = classify_tag_group(name, dt, access)
        safe_id = re.sub(r"[^a-zA-Z0-9_]", "_", name).lower()[:40] or f"csv_{idx}"
        tags.append(
            {
                "id": f"csv_{idx}_{safe_id}",
                "name": name,
                "device_id": "plc_1",
                "address": addr,
                "data_type": dt,
                "access": access,
                "unit": norm.get("unit") or norm.get("单位") or "",
                "min": float(norm.get("min") or 0),
                "max": float(norm.get("max") or 9999),
                "decimals": int(norm.get("decimals") or (1 if dt in ("REAL", "FLOAT") else 0)),
                "group": group,
                "source": "csv_tags",
            }
        )

    ir = build_ir_from_tags(tags, title=title)
    summary = {g: sum(1 for t in tags if t["group"] == g) for g in ("trend", "alarm", "param", "manual")}
    return {"source": "csv_tags", "tag_count": len(tags), "group_summary": summary, "tags": tags, "ir": ir}
