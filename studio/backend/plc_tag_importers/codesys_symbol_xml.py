# -*- coding: utf-8 -*-
"""CODESYS V3 Symbolconfiguration XML 直读解析器（递归展开 TypeUserDef + TypeArray，P7）。"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any


def _strip_ns(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _clean_iec_type(tname: str) -> str:
    s = str(tname or "").strip()
    if s.startswith("T_"):
        s = s[2:]
    return s


def parse_codesys_symbol_xml(path: str | Path, *, max_expand: int = 5000) -> dict[str, Any]:
    from . import make_tag

    p = Path(path).resolve()
    root = ET.fromstring(p.read_text(encoding="utf-8-sig", errors="replace"))
    header = next((el for el in root.iter() if _strip_ns(el.tag) == "Header"), None)
    ver = str(header.attrib.get("Version") or "3.5") if header is not None else "3.5"

    type_defs: dict[str, ET.Element] = {}
    for el in root.iter():
        t = _strip_ns(el.tag)
        if t in ("TypeSimple", "TypeUserDef", "TypeArray"):
            nm = str(el.attrib.get("name") or "").strip()
            if nm:
                type_defs[nm] = el

    tags: list[dict[str, Any]] = []
    visited_steps = 0
    step_budget = max(max_expand * 4, 20000)

    def _expand_type(
        full_name: str,
        type_ref: str,
        struct_path: str,
        access: str,
        comment: str,
        array_dims: list[str] | None = None,
        depth: int = 0,
        ancestors: tuple[str, ...] = (),
    ) -> None:
        nonlocal visited_steps
        visited_steps += 1
        if len(tags) >= max_expand or visited_steps > step_budget or depth > 6:
            return
        if type_ref in ancestors:
            return
        tdef = type_defs.get(type_ref)
        if tdef is None:
            tags.append(
                make_tag(
                    brand="CODESYS",
                    protocol="CODESYS V3 (Ethernet)",
                    source_file=p.name,
                    project_version=ver,
                    tag_name=full_name,
                    data_type=_clean_iec_type(type_ref),
                    ebpro_driver_id=277,
                    array_dims=array_dims,
                    struct_path=struct_path,
                    access=access,
                    comment=comment,
                )
            )
            return
        kind = _strip_ns(tdef.tag)
        if kind == "TypeSimple":
            iec = str(tdef.attrib.get("iecname") or _clean_iec_type(type_ref))
            tags.append(
                make_tag(
                    brand="CODESYS",
                    protocol="CODESYS V3 (Ethernet)",
                    source_file=p.name,
                    project_version=ver,
                    tag_name=full_name,
                    data_type=iec,
                    ebpro_driver_id=277,
                    array_dims=array_dims,
                    struct_path=struct_path,
                    access=access,
                    comment=comment,
                )
            )
            return
        if kind == "TypeArray":
            base_type = str(tdef.attrib.get("basetype") or "")
            dims_el = [ch for ch in tdef if _strip_ns(ch.tag) == "ArrayDim"]
            if len(dims_el) == 1:
                lo = int(dims_el[0].attrib.get("minrange", 0))
                hi = int(dims_el[0].attrib.get("maxrange", lo))
                span = hi - lo + 1
                dims_label = [f"{lo}..{hi}"]
                if 1 <= span <= 32:
                    for idx in range(lo, hi + 1):
                        _expand_type(f"{full_name}[{idx}]", base_type, struct_path, access, comment, (array_dims or []) + dims_label, depth + 1, ancestors + (type_ref,))
                    return
            _expand_type(full_name, base_type, struct_path, access, comment, (array_dims or []) + [str(tdef.attrib.get("iecname") or "")], depth + 1, ancestors + (type_ref,))
            return
        if kind == "TypeUserDef":
            elems = [ch for ch in tdef if _strip_ns(ch.tag) == "UserDefElement"]
            if not elems:
                iec = str(tdef.attrib.get("iecname") or _clean_iec_type(type_ref))
                tags.append(
                    make_tag(
                        brand="CODESYS",
                        protocol="CODESYS V3 (Ethernet)",
                        source_file=p.name,
                        project_version=ver,
                        tag_name=full_name,
                        data_type=iec,
                        ebpro_driver_id=277,
                        array_dims=array_dims,
                        struct_path=struct_path,
                        access=access,
                        comment=comment,
                    )
                )
                return
            for sub in elems:
                sname = str(sub.attrib.get("iecname") or "").strip()
                stype = str(sub.attrib.get("type") or "").strip()
                if not sname or not stype:
                    continue
                next_path = f"{struct_path}.{sname}" if struct_path else sname
                _expand_type(f"{full_name}.{sname}", stype, next_path, access, comment, array_dims, depth + 1, ancestors + (type_ref,))

    def _walk_node(node: ET.Element, prefix: str) -> None:
        if len(tags) >= max_expand:
            return
        name = str(node.attrib.get("name") or "").strip()
        cur = f"{prefix}.{name}" if (prefix and name) else (name or prefix)
        type_attr = str(node.attrib.get("type") or "").strip()
        acc_raw = str(node.attrib.get("access") or "ReadWrite")
        acc = "RO" if acc_raw == "Read" else "RW"
        cmt_el = next((ch for ch in node if _strip_ns(ch.tag) == "Comment"), None)
        cmt = (cmt_el.text or "").strip() if cmt_el is not None else ""
        if type_attr:
            _expand_type(cur, type_attr, "", acc, cmt)
            return
        for ch in node:
            if _strip_ns(ch.tag) == "Node":
                _walk_node(ch, cur)

    for nl in root.iter():
        if _strip_ns(nl.tag) == "NodeList":
            for ch in nl:
                if _strip_ns(ch.tag) == "Node":
                    _walk_node(ch, "")

    return {
        "ok": True,
        "brand": "CODESYS",
        "protocol": "CODESYS V3 (Ethernet)",
        "source_file": p.name,
        "project_version": ver,
        "type_def_count": len(type_defs),
        "ebpro_driver_id": 277,
        "tag_count": len(tags),
        "tags": tags,
    }
