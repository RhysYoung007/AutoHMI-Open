# -*- coding: utf-8 -*-
"""多品牌 PLC 点表解析与跨品牌换型 Dry-Run 预演服务（100% Clean-Room，离线零依赖外网）。

支持格式：
  - 通用 CSV / TSV（自动探测 UTF-8-SIG / UTF-8 / GB18030 / GBK / UTF-16）
  - 西门子 TIA Portal / 三菱 GX Works / 汇川 AutoShop 导出 CSV 常见表头别名
  - Excel `.xlsx`（优先 openpyxl，缺失时自动回退标准库 zipfile+xml 解析首表）
  - CODESYS XML（复用 studio.backend.importers.codesys_xml）
"""
from __future__ import annotations

import csv
import io
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

from .importers.codesys_xml import parse_codesys_xml
from .weintek_codec.archive_patcher import validate_plc_address_edit

_NAME_KEYS = ("name", "tag", "变量名", "符号名称", "符号", "名称", "comment", "注释", "标签名", "label")
_OLD_ADDR_KEYS = ("old_address", "old_addr", "src_address", "原地址", "旧地址", "来源地址", "原plc地址")
_NEW_ADDR_KEYS = ("new_address", "new_addr", "dst_address", "address", "addr", "新地址", "目标地址", "地址", "plc地址", "逻辑地址", "软元件")
_TYPE_KEYS = ("data_type", "type", "datatype", "数据类型", "类型")


def decode_text_smart(content: bytes) -> tuple[str, str]:
    """智能探测文本编码（UTF-8-SIG / UTF-8 / GB18030 / GBK / UTF-16）。"""
    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        return content.decode("utf-16"), "utf-16"
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            return content.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="replace"), "utf-8-replace"


def _pick(norm_row: dict[str, str], keys: tuple[str, ...]) -> str:
    for k in keys:
        v = norm_row.get(k)
        if v:
            return v.strip()
    return ""


def _parse_rows_from_dicts(raw_rows: list[dict[str, Any]], source_fmt: str) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for row in raw_rows:
        norm = {str(k).strip().lower(): str(v if v is not None else "").strip() for k, v in row.items() if k is not None}
        name = _pick(norm, _NAME_KEYS)
        old_addr = _pick(norm, _OLD_ADDR_KEYS)
        new_addr = _pick(norm, _NEW_ADDR_KEYS)
        dtype = _pick(norm, _TYPE_KEYS).upper()
        if not (name or old_addr or new_addr):
            continue
        out.append(
            {
                "name": name,
                "old_address": old_addr,
                "new_address": new_addr,
                "data_type": dtype,
                "source": source_fmt,
            }
        )
    return out


def _read_xlsx_rows(content: bytes) -> list[dict[str, str]]:
    """无重型依赖读取 .xlsx 首个工作表为 dict 列表。"""
    try:
        import openpyxl  # type: ignore

        wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        ws = wb.active
        it = ws.iter_rows(values_only=True)
        header = next(it, None)
        if not header:
            return []
        cols = [str(c or "").strip() for c in header]
        return [dict(zip(cols, r)) for r in it]
    except ImportError:
        pass

    # 标准库 zipfile + XML 回退
    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
            for si in root.findall("m:si", ns):
                txt = "".join(t.text or "" for t in si.iter() if t.tag.endswith("}t"))
                shared.append(txt)
        sheet_names = sorted(n for n in zf.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
        if not sheet_names:
            return []
        root = ET.fromstring(zf.read(sheet_names[0]))
        grid: list[list[str]] = []
        for row_el in root.iter():
            if not row_el.tag.endswith("}row"):
                continue
            vals: list[str] = []
            for c_el in row_el:
                if not c_el.tag.endswith("}c"):
                    continue
                ctype = c_el.attrib.get("t", "")
                v_el = next((ch for ch in c_el if ch.tag.endswith("}v")), None)
                is_el = next((ch for ch in c_el if ch.tag.endswith("}is")), None)
                if ctype == "s" and v_el is not None and v_el.text is not None:
                    idx = int(v_el.text)
                    vals.append(shared[idx] if 0 <= idx < len(shared) else "")
                elif ctype == "inlineStr" and is_el is not None:
                    vals.append("".join(t.text or "" for t in is_el.iter() if t.tag.endswith("}t")))
                elif v_el is not None and v_el.text is not None:
                    vals.append(v_el.text)
                else:
                    vals.append("")
            grid.append(vals)
        if not grid:
            return []
        cols = [c.strip() for c in grid[0]]
        return [dict(zip(cols, r)) for r in grid[1:]]


def parse_multi_brand_tag_table(content: bytes, filename: str = "tags.csv") -> dict[str, Any]:
    """解析多品牌 PLC 点表，统一输出标准化 rows[] 与来源格式元信息。"""
    ext = Path(filename or "tags.csv").suffix.lower()
    if ext == ".xml":
        parsed = parse_codesys_xml(content, title=Path(filename).stem)
        rows = [
            {
                "name": str(t.get("name") or ""),
                "old_address": "",
                "new_address": str(t.get("address") or ""),
                "data_type": str(t.get("data_type") or "").upper(),
                "source": "codesys_xml",
            }
            for t in parsed.get("tags", [])
        ]
        return {"ok": True, "format": "codesys_xml", "encoding": "utf-8", "row_count": len(rows), "rows": rows}

    if ext == ".xlsx":
        raw_dicts = _read_xlsx_rows(content)
        rows = _parse_rows_from_dicts(raw_dicts, "xlsx")
        return {"ok": True, "format": "xlsx", "encoding": "xlsx", "row_count": len(rows), "rows": rows}

    # CSV / TSV / TXT（自动探测编码与分隔符）
    text, enc = decode_text_smart(content)
    first_line = (text.splitlines() or [""])[0]
    delim = "\t" if first_line.count("\t") > first_line.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delim)
    raw_dicts = [dict(r) for r in reader]
    headers_l = " ".join(str(k or "").lower() for k in (reader.fieldnames or []))
    src_fmt = "csv_generic"
    if "逻辑地址" in headers_l or "tia" in filename.lower():
        src_fmt = "siemens_tia_csv"
    elif "软元件" in headers_l or "gx" in filename.lower():
        src_fmt = "mitsubishi_gx_csv"
    elif "autoshop" in filename.lower():
        src_fmt = "inovance_autoshop_csv"
    rows = _parse_rows_from_dicts(raw_dicts, src_fmt)
    return {"ok": True, "format": src_fmt, "encoding": enc, "row_count": len(rows), "rows": rows}


def _norm_addr(addr: str) -> str:
    return re.sub(r"\s+", "", str(addr or "")).upper()


def build_remap_dry_run(scene: dict[str, Any], tag_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """根据当前 whmi/2 scene 与导入点表生成红黄绿 Dry-Run 搬家预演表与白名单 ops[]。"""
    # 建立控件索引
    controls: list[dict[str, Any]] = []
    addr_index: dict[str, list[dict[str, Any]]] = {}
    for w in scene.get("windows") or []:
        wid = int(w.get("id", 0))
        wname = str(w.get("name") or f"W{wid}")
        for o in w.get("objects") or []:
            if o.get("hidden") or o.get("part_type") == 45:
                continue
            item = {
                "winId": wid,
                "winName": wname,
                "objId": str(o.get("id") or ""),
                "part_type": int(o.get("part_type") or 0),
                "kind": str(o.get("kind") or ""),
                "address": str(o.get("address") or ""),
                "text": str(o.get("text") or ""),
            }
            controls.append(item)
            na = _norm_addr(item["address"])
            if na:
                addr_index.setdefault(na, []).append(item)

    items: list[dict[str, Any]] = []
    ops: list[dict[str, Any]] = []
    target_addr_claims: dict[str, list[str]] = {}

    for idx, row in enumerate(tag_rows):
        name = str(row.get("name") or "").strip()
        old_addr = str(row.get("old_address") or "").strip()
        new_addr = str(row.get("new_address") or "").strip()
        if not new_addr:
            items.append({
                "rowIndex": idx + 1,
                "status": "red",
                "reason": "MISSING_NEW_ADDRESS: 缺少目标新地址",
                "name": name,
                "oldAddress": old_addr,
                "newAddress": "",
                "matches": [],
            })
            continue

        # 1) 优先按 old_address 精确匹配；2) 否则按 name 精确/模糊匹配控件文本
        matched: list[dict[str, Any]] = []
        match_mode = ""
        if old_addr:
            matched = list(addr_index.get(_norm_addr(old_addr), []))
            match_mode = "address_exact"
        if not matched and name:
            nl = name.lower()
            exact_name = [c for c in controls if c["text"].strip().lower() == nl and c["address"]]
            if exact_name:
                matched = exact_name
                match_mode = "name_exact"
            else:
                fuzzy = [c for c in controls if nl in c["text"].strip().lower() and c["address"]]
                if fuzzy:
                    matched = fuzzy[:6]
                    match_mode = "name_fuzzy"

        if not matched:
            items.append({
                "rowIndex": idx + 1,
                "status": "yellow",
                "reason": "NO_CONTROL_MATCH: 当前画面未找到匹配控件（待人工指定）",
                "name": name,
                "oldAddress": old_addr,
                "newAddress": new_addr,
                "matches": [],
            })
            continue

        # 检查每个匹配项的 Fail-Closed 地址互锁
        row_errors: list[str] = []
        row_ops: list[dict[str, Any]] = []
        for mc in matched:
            ok_addr, err_msg = validate_plc_address_edit(mc["part_type"], new_addr)
            if not ok_addr:
                row_errors.append(f"{mc['objId']}: {err_msg}")
                continue
            target_addr_claims.setdefault(_norm_addr(new_addr), []).append(mc["objId"])
            row_ops.append(
                {
                    "target": "obj",
                    "winId": mc["winId"],
                    "objId": mc["objId"],
                    "field": "address",
                    "oldVal": mc["address"],
                    "newVal": new_addr,
                }
            )

        if row_errors:
            status = "red"
            reason = "；".join(row_errors[:2])
        elif match_mode == "name_fuzzy" or len(matched) > 2:
            status = "yellow"
            reason = f"模糊/多控件命中（{len(matched)} 处），请确认后装入修改清单"
            ops.extend(row_ops)
        else:
            status = "green"
            reason = f"自动匹配 {len(matched)} 处控件，通过地址互锁"
            ops.extend(row_ops)

        items.append(
            {
                "rowIndex": idx + 1,
                "status": status,
                "reason": reason,
                "matchMode": match_mode,
                "name": name,
                "oldAddress": old_addr or (matched[0]["address"] if matched else ""),
                "newAddress": new_addr,
                "matches": [
                    {"winId": m["winId"], "winName": m["winName"], "objId": m["objId"], "kind": m["kind"], "oldAddress": m["address"]}
                    for m in matched
                ],
                "ops": row_ops,
            }
        )

    summary = {
        "total": len(items),
        "green": sum(1 for x in items if x["status"] == "green"),
        "yellow": sum(1 for x in items if x["status"] == "yellow"),
        "red": sum(1 for x in items if x["status"] == "red"),
        "ops_count": len(ops),
    }
    return {"ok": summary["red"] == 0, "summary": summary, "items": items, "ops": ops}
