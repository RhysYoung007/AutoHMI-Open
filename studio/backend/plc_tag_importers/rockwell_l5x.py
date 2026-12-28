# -*- coding: utf-8 -*-
"""罗克韦尔 Studio 5000 / RSLogix 5000 (.L5X) 标签直读解析器（P7）。"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any


def _strip_ns(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _get_desc(el: ET.Element) -> str:
    for ch in el:
        if _strip_ns(ch.tag) == "Description" and ch.text:
            return " ".join(ch.text.split())[:160]
    return ""


def parse_rockwell_l5x(path: str | Path, *, max_expand: int = 5000) -> dict[str, Any]:
    from . import make_tag

    p = Path(path).resolve()
    root = ET.fromstring(p.read_text(encoding="utf-8-sig", errors="replace"))
    ver = str(root.attrib.get("SoftwareRevision") or root.attrib.get("SchemaRevision") or "unknown")
    ctrl = next((el for el in root.iter() if _strip_ns(el.tag) == "Controller"), None)
    driver_id = 121  # Rockwell EtherNet/IP (CompactLogix) - Free Tag Names

    # 1. 解析 UDT 结构体定义
    udts: dict[str, list[dict[str, Any]]] = {}
    for dt_el in root.iter():
        if _strip_ns(dt_el.tag) == "DataType":
            dt_name = str(dt_el.attrib.get("Name") or "").strip()
            if not dt_name:
                continue
            members: list[dict[str, Any]] = []
            for m_el in dt_el.iter():
                if _strip_ns(m_el.tag) == "Member":
                    if m_el.attrib.get("Hidden", "").lower() == "true":
                        continue
                    m_name = str(m_el.attrib.get("Name") or "").strip()
                    m_type = str(m_el.attrib.get("DataType") or "").strip()
                    m_dim = str(m_el.attrib.get("Dimension") or "").strip()
                    if m_name and m_type:
                        members.append({"name": m_name, "data_type": m_type, "dim": m_dim, "desc": _get_desc(m_el)})
            if members:
                udts[dt_name] = members

    tags: list[dict[str, Any]] = []

    def _expand(full_name: str, dtype: str, dim_str: str, struct_path: str, access: str, comment: str, depth: int = 0) -> None:
        if len(tags) >= max_expand or depth > 5:
            return
        dims = [d.strip() for d in dim_str.split(",") if d.strip() and d.strip().isdigit() and int(d.strip()) > 0]
        if dims and len(dims) == 1 and int(dims[0]) <= 16:
            cnt = int(dims[0])
            for i in range(cnt):
                _expand(f"{full_name}[{i}]", dtype, "", struct_path, access, comment, depth + 1)
            return
        if dtype in udts:
            for mem in udts[dtype]:
                child_name = f"{full_name}.{mem['name']}"
                child_path = f"{struct_path}.{mem['name']}" if struct_path else f"{dtype}.{mem['name']}"
                _expand(child_name, mem["data_type"], mem["dim"], child_path, access, mem["desc"] or comment, depth + 1)
            return
        tags.append(
            make_tag(
                brand="Rockwell",
                protocol="EtherNet/IP (Free Tag Names)",
                source_file=p.name,
                project_version=ver,
                tag_name=full_name,
                data_type=dtype,
                ebpro_driver_id=driver_id,
                array_dims=dims,
                struct_path=struct_path,
                access=access,
                comment=comment,
            )
        )

    # 2. 解析 Controller / Program Tags + AddOnInstruction 参数/本地标签
    seen_tags: set[str] = set()
    for tag_el in root.iter():
        ltag = _strip_ns(tag_el.tag)
        if ltag not in ("Tag", "Parameter", "LocalTag"):
            continue
        tname = str(tag_el.attrib.get("Name") or "").strip()
        dtype = str(tag_el.attrib.get("DataType") or "").strip()
        if not tname or not dtype or tname in seen_tags:
            continue
        seen_tags.add(tname)
        dim_s = str(tag_el.attrib.get("Dimensions") or tag_el.attrib.get("Dimension") or "").strip()
        ext_acc = str(tag_el.attrib.get("ExternalAccess") or "Read/Write")
        acc = "RO" if "Only" in ext_acc else ("NONE" if ext_acc == "None" else "RW")
        _expand(tname, dtype, dim_s, "", acc, _get_desc(tag_el))

    return {
        "ok": True,
        "brand": "Rockwell",
        "protocol": "EtherNet/IP (Free Tag Names)",
        "source_file": p.name,
        "project_version": ver,
        "controller": ctrl.attrib.get("Name", "") if ctrl is not None else "",
        "udt_count": len(udts),
        "ebpro_driver_id": driver_id,
        "tag_count": len(tags),
        "tags": tags,
    }
