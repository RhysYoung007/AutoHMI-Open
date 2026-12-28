# -*- coding: utf-8 -*-
"""统一纯 Python 标签型 PLC 工程直读引擎（P7）。

支持 4 大品牌：
  - 西门子 TIA Portal (.ap15/.ap16/.ap17/.ap18/.ap19/.ap20/.ap21 含 System/PEData.plf)
  - 欧姆龙 Sysmac Studio (.smc2)
  - 罗克韦尔 Studio 5000 (.L5X)
  - CODESYS V3 (Symbolconfiguration .xml)

统一 Tag Schema:
  {brand, protocol, source_file, project_version, tag_name, data_type,
   is_bit, word_size, array_dims, struct_path, access, comment, ebpro_driver_id}
"""
from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any

from .codesys_symbol_xml import parse_codesys_symbol_xml
from .inovance_autoshop import parse_inovance_autoshop_csv
from .omron_sysmac_smc2 import parse_omron_smc2
from .rockwell_l5x import parse_rockwell_l5x
from .siemens_tia_ap import parse_siemens_tia_ap

_BIT_TYPES = {"BOOL", "BIT"}
_WORD_SIZE_MAP = {
    "BOOL": 0, "BIT": 0, "BYTE": 1, "SINT": 1, "USINT": 1, "CHAR": 1,
    "INT": 1, "UINT": 1, "WORD": 1, "SHORT": 1,
    "DINT": 2, "UDINT": 2, "DWORD": 2, "REAL": 2, "TIME": 2,
    "LINT": 4, "ULINT": 4, "LWORD": 4, "LREAL": 4, "STRING": 16,
}


def make_tag(
    *,
    brand: str,
    protocol: str,
    source_file: str,
    project_version: str,
    tag_name: str,
    data_type: str,
    ebpro_driver_id: int,
    array_dims: list[str] | None = None,
    struct_path: str = "",
    access: str = "RW",
    comment: str = "",
) -> dict[str, Any]:
    dt_up = str(data_type or "UNKNOWN").strip().upper()
    is_bit = dt_up in _BIT_TYPES
    word_size = _WORD_SIZE_MAP.get(dt_up, 1)
    return {
        "brand": brand,
        "protocol": protocol,
        "source_file": source_file,
        "project_version": project_version,
        "tag_name": tag_name,
        "data_type": dt_up,
        "is_bit": is_bit,
        "word_size": word_size,
        "array_dims": list(array_dims or []),
        "struct_path": struct_path,
        "access": access,
        "comment": comment,
        "ebpro_driver_id": int(ebpro_driver_id),
    }


def import_plc_tags(path: str | Path, *, max_expand: int = 5000) -> dict[str, Any]:
    """根据文件扩展名或 XML 根标签自动路由至对应解析器。"""
    p = Path(path).resolve()
    if not p.exists():
        raise FileNotFoundError(f"文件不存在: {p}")
    ext = p.suffix.lower()

    if ext in (".ap15", ".ap16", ".ap17", ".ap18", ".ap19", ".ap20", ".ap21"):
        return parse_siemens_tia_ap(p)
    if ext == ".smc2":
        return parse_omron_smc2(p)
    if ext == ".l5x":
        return parse_rockwell_l5x(p, max_expand=max_expand)
    if ext == ".csv":
        return parse_inovance_autoshop_csv(p)
    if ext == ".xml":
        head = p.read_bytes()[:4096].decode("utf-8", errors="ignore")
        if "RSLogix5000Content" in head:
            return parse_rockwell_l5x(p, max_expand=max_expand)
        return parse_codesys_symbol_xml(p, max_expand=max_expand)
    raise ValueError(f"不支持的 PLC 标签文件格式: {ext} ({p.name})")


def export_tags_to_ebpro_csv(tags: list[dict[str, Any]], *, device_name: str = "PLC") -> str:
    """导出兼容 EasyBuilder Pro 地址标签导入的 UTF-8 CSV 文本。"""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Tag Name", "Device", "Data Type", "Address", "Comment"])
    for t in tags:
        writer.writerow([
            t.get("tag_name", ""),
            device_name,
            t.get("data_type", ""),
            t.get("tag_name", ""),
            t.get("comment", ""),
        ])
    return buf.getvalue()


__all__ = [
    "export_tags_to_ebpro_csv",
    "import_plc_tags",
    "make_tag",
    "parse_codesys_symbol_xml",
    "parse_inovance_autoshop_csv",
    "parse_omron_smc2",
    "parse_rockwell_l5x",
    "parse_siemens_tia_ap",
]
