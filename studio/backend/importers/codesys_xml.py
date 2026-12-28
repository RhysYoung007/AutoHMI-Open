# -*- coding: utf-8 -*-
"""CODESYS V2/V3 符号表 .xml 导入器。"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from typing import Any

from .tag_classifier import _assign_default_address, build_ir_from_tags, classify_tag_group


def _local_tag(tag: str) -> str:
    return tag.split("}", 1)[1] if "}" in tag else tag


def parse_codesys_xml(content: bytes, *, title: str = "CODESYS 点表工程") -> dict[str, Any]:
    """解析 CODESYS V2/V3 .xml（支持嵌套 Node 结构体路径与 Symbol 节点）。"""
    text = content.decode("utf-8-sig", errors="replace")
    root = ET.fromstring(text)

    raw_items: list[tuple[str, str, str, str]] = []  # (full_name, data_type, access, address)

    def _walk(elem: ET.Element, prefix: list[str]) -> None:
        tag = _local_tag(elem.tag)
        name = elem.attrib.get("name") or elem.attrib.get("Name") or ""
        cur_prefix = prefix + ([name] if name and tag in ("Node", "Folder", "GVL", "Struct") else [])

        if tag in ("Node", "Symbol", "Variable") and (elem.attrib.get("type") or elem.attrib.get("Type")):
            full_name = ".".join(prefix + ([name] if name else [])) if name else ".".join(prefix)
            if not full_name:
                full_name = name or "Tag"
            dt = (elem.attrib.get("type") or elem.attrib.get("Type") or "INT").replace("T_", "").upper()
            acc_raw = (elem.attrib.get("access") or elem.attrib.get("Access") or "ReadWrite").lower()
            access = "ro" if ("only" in acc_raw or acc_raw == "ro" or acc_raw == "read") else "rw"
            addr = (elem.attrib.get("address") or elem.attrib.get("Address") or "").strip()
            raw_items.append((full_name, dt, access, addr))
            return

        for child in elem:
            _walk(child, cur_prefix)

    _walk(root, [])

    tags: list[dict[str, Any]] = []
    lw_idx, lb_idx = 100, 100
    for idx, (full_name, dt, access, addr) in enumerate(raw_items):
        if not addr:
            addr, lw_idx, lb_idx = _assign_default_address(dt, lw_idx, lb_idx)
        group = classify_tag_group(full_name, dt, access)
        safe_id = re.sub(r"[^a-zA-Z0-9_]", "_", full_name).lower()[:40] or f"tag_{idx}"
        tags.append(
            {
                "id": f"tag_{idx}_{safe_id}",
                "name": full_name,
                "device_id": "plc_1",
                "address": addr,
                "data_type": dt,
                "access": access,
                "unit": "℃" if "temp" in full_name.lower() or "温度" in full_name else ("bar" if "press" in full_name.lower() else ""),
                "min": 0,
                "max": 300 if "temp" in full_name.lower() else 9999,
                "decimals": 1 if dt in ("REAL", "LREAL", "FLOAT", "INT", "INT16") else 0,
                "group": group,
                "source": "codesys_xml",
            }
        )

    ir = build_ir_from_tags(tags, title=title)
    summary = {g: sum(1 for t in tags if t["group"] == g) for g in ("trend", "alarm", "param", "manual")}
    return {"source": "codesys_xml", "tag_count": len(tags), "group_summary": summary, "tags": tags, "ir": ir}
