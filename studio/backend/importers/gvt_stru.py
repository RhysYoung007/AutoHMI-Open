# -*- coding: utf-8 -*-
"""P7G1-3：.gvt（全局变量表）与 .stru（IEC/ST 结构体定义）离线解析导入器。"""
from __future__ import annotations

import csv
import io
import re
from typing import Any

from .tag_classifier import build_ir_from_tags, classify_tag_group


def _decode_text(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("utf-8", errors="replace")


def _norm_datatype(raw: str) -> str:
    dt = str(raw or "INT16").strip().upper()
    if dt in ("BOOL", "BIT"):
        return "BOOL"
    if dt in ("REAL", "LREAL", "FLOAT", "FLOAT32"):
        return "FLOAT32"
    if dt in ("DINT", "UDINT", "INT32", "UINT32", "DWORD"):
        return "INT32"
    if dt in ("STRING", "WSTRING"):
        return "STRING"
    return "INT16"


def parse_gvt_tags(raw: bytes, *, title: str = "GVT 标签工程", brand: str = "weintek_ebpro") -> dict[str, Any]:
    """解析 .gvt 全局变量表（支持 Tab/CSV 分隔表格及 IEC VAR_GLOBAL 文本块）。"""
    text = _decode_text(raw)
    tags: list[dict[str, Any]] = []
    lines = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("//")]

    # 形态 1：IEC VAR_GLOBAL 声明行  name : TYPE := init; (* comment *)
    var_re = re.compile(
        r"^(?P<name>[A-Za-z_\u4e00-\u9fff][A-Za-z0-9_.\u4e00-\u9fff]*)\s*(?:AT\s+(?P<addr>%?[A-Za-z0-9_.]+)\s*)?:\s*(?P<dtype>[A-Za-z0-9_]+)(?:\s*:=[^;]*)?\s*;(?:\s*\(\*(?P<cmt>.*?)\*\))?",
        re.IGNORECASE,
    )
    for ln in lines:
        m = var_re.match(ln)
        if m:
            name = m.group("name").strip()
            addr = (m.group("addr") or name).lstrip("%").strip()
            tags.append(
                {
                    "name": name,
                    "address": addr,
                    "data_type": _norm_datatype(m.group("dtype")),
                    "access": "rw",
                    "comment": (m.group("cmt") or "").strip(),
                }
            )

    # 形态 2：Tab/CSV 表格（首行为列名，含 name/tag 与 address/type）
    if not tags and lines:
        delim = "\t" if "\t" in lines[0] else ","
        reader = csv.DictReader(io.StringIO("\n".join(lines)), delimiter=delim)
        if reader.fieldnames:
            for row in reader:
                norm_row = {str(k or "").strip().lower(): str(v or "").strip() for k, v in row.items()}
                name = norm_row.get("name") or norm_row.get("tag") or norm_row.get("变量名") or norm_row.get("名称") or ""
                addr = norm_row.get("address") or norm_row.get("addr") or norm_row.get("地址") or name
                dtype = norm_row.get("data_type") or norm_row.get("type") or norm_row.get("数据类型") or "INT16"
                comment = norm_row.get("comment") or norm_row.get("desc") or norm_row.get("注释") or ""
                if name:
                    tags.append(
                        {
                            "name": name,
                            "address": addr,
                            "data_type": _norm_datatype(dtype),
                            "access": "rw",
                            "comment": comment,
                        }
                    )

    if not tags:
        raise ValueError("未在 .gvt 文件中识别到任何有效变量行")

    for idx, t in enumerate(tags):
        t.setdefault("id", f"tag_{idx + 1}")
        t.setdefault("group", classify_tag_group(t["name"], t["data_type"], t.get("access", "rw")))
    ir = build_ir_from_tags(tags, title=title)
    return {
        "ok": True,
        "format": "gvt",
        "tag_count": len(tags),
        "tags": tags,
        "ir": ir,
    }


def parse_stru_tags(raw: bytes, *, title: str = "STRU 结构体工程", brand: str = "weintek_ebpro") -> dict[str, Any]:
    """解析 .stru（IEC/ST TYPE ... STRUCT ... END_STRUCT 或汇川/欧姆龙结构体表）为展开后的点表。"""
    text = _decode_text(raw)
    structs: dict[str, list[dict[str, str]]] = {}
    tags: list[dict[str, Any]] = []

    type_re = re.compile(
        r"TYPE\s+(?P<sname>[A-Za-z_][A-Za-z0-9_]*)\s*:\s*STRUCT\s*(?P<body>.*?)END_STRUCT\s*;?\s*END_TYPE",
        re.IGNORECASE | re.DOTALL,
    )
    field_re = re.compile(
        r"^(?P<fname>[A-Za-z_\u4e00-\u9fff][A-Za-z0-9_\u4e00-\u9fff]*)\s*:\s*(?P<dtype>[A-Za-z0-9_]+)(?:\s*:=[^;]*)?\s*;(?:\s*\(\*(?P<cmt>.*?)\*\))?",
        re.IGNORECASE,
    )

    for tm in type_re.finditer(text):
        sname = tm.group("sname").strip()
        fields: list[dict[str, str]] = []
        for ln in tm.group("body").splitlines():
            s = ln.strip()
            if not s or s.startswith("//"):
                continue
            fm = field_re.match(s)
            if fm:
                fname = fm.group("fname").strip()
                dtype = _norm_datatype(fm.group("dtype"))
                cmt = (fm.group("cmt") or "").strip()
                fields.append({"name": fname, "data_type": dtype, "comment": cmt})
                tags.append(
                    {
                        "name": f"{sname}.{fname}",
                        "address": f"{sname}.{fname}",
                        "data_type": dtype,
                        "access": "rw",
                        "comment": cmt or f"{sname} 成员",
                    }
                )
        if fields:
            structs[sname] = fields

    # 兼容简洁 CSV/TSV 格式的 .stru（struct,field,type,comment）
    if not tags:
        lines = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("//")]
        if lines:
            delim = "\t" if "\t" in lines[0] else ","
            reader = csv.DictReader(io.StringIO("\n".join(lines)), delimiter=delim)
            if reader.fieldnames:
                for row in reader:
                    nr = {str(k or "").strip().lower(): str(v or "").strip() for k, v in row.items()}
                    sname = nr.get("struct") or nr.get("struct_name") or nr.get("结构体") or "Struct"
                    fname = nr.get("field") or nr.get("name") or nr.get("成员") or ""
                    if not fname:
                        continue
                    dtype = _norm_datatype(nr.get("type") or nr.get("data_type") or nr.get("类型") or "INT16")
                    cmt = nr.get("comment") or nr.get("注释") or ""
                    structs.setdefault(sname, []).append({"name": fname, "data_type": dtype, "comment": cmt})
                    tags.append(
                        {
                            "name": f"{sname}.{fname}",
                            "address": f"{sname}.{fname}",
                            "data_type": dtype,
                            "access": "rw",
                            "comment": cmt,
                        }
                    )

    if not tags:
        raise ValueError("未在 .stru 文件中识别到任何结构体成员")

    for idx, t in enumerate(tags):
        t.setdefault("id", f"tag_{idx + 1}")
        t.setdefault("group", classify_tag_group(t["name"], t["data_type"], t.get("access", "rw")))
    ir = build_ir_from_tags(tags, title=title)
    return {
        "ok": True,
        "format": "stru",
        "struct_count": len(structs),
        "structs": structs,
        "tag_count": len(tags),
        "tags": tags,
        "ir": ir,
    }
