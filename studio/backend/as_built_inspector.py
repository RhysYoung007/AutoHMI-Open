# -*- coding: utf-8 -*-
"""P7G1-4：成品反读 as-built.json、openpyxl 竣工 Excel（as-built.xlsx）与全工程寄存器反查。"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

from .ir_schema import normalize_ir
from .paths import ROOT, resolve_superebpro_python

SUPEREBPRO_PY = resolve_superebpro_python()


def _norm_addr(raw: Any) -> str:
    return re.sub(r"[\s\-]", "", str(raw or "")).upper()


def inspect_cmtp_as_built(cmtp_path: Path, *, ir: dict[str, Any] | None = None) -> dict[str, Any]:
    """只读反读已生成的 .cmtp，输出 as-built.json 结构（窗口、控件、型号与 7 大子系统汇总）。"""
    p = Path(cmtp_path).resolve()
    if not p.is_file():
        raise FileNotFoundError(f"未找到工程文件: {p}")

    code = (
        "import json\n"
        "from pathlib import Path\n"
        "from emtp_toolkit.crypto import decrypt, parse_container\n"
        "from superebpro.server import ebpro_project_scan\n"
        f"path = Path({str(p)!r})\n"
        "raw = path.read_bytes()\n"
        "meta = parse_container(raw)\n"
        "scan = {}\n"
        "scan_err = ''\n"
        "try:\n"
        "    scan = ebpro_project_scan(str(path))\n"
        "except Exception as exc:\n"
        "    scan_err = str(exc)\n"
        "plain = decrypt(path)\n"
        "js_cnt = plain.count(b'\\x01\\x80\\x68\\x05\\x00')\n"
        "print(json.dumps({'bytes': len(raw), 'meta': meta, 'scan': scan, 'scan_error': scan_err, 'js_0x68_count': js_cnt}, ensure_ascii=False))\n"
    )
    proc = subprocess.run(
        [str(SUPEREBPRO_PY), "-c", code],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"反读 .cmtp 失败: {(proc.stderr or proc.stdout).strip()[-400:]}")
    info = json.loads(proc.stdout.strip().splitlines()[-1])
    scan = info.get("scan") or {}
    sub = scan.get("subsystems") or {}
    win_summary = []
    for sw in scan.get("windows") or []:
        objs = sw.get("objects") or []
        win_summary.append(
            {
                "id": int(sw.get("id", 0)),
                "title": str(sw.get("title") or ""),
                "object_count": len(objs),
                "sample_rects": [o.get("rect") for o in objs[:8] if isinstance(o, dict)],
            }
        )
    sub_summary = {
        k: (len(v) if isinstance(v, list) else int(v or 0))
        for k, v in sub.items()
    }
    res: dict[str, Any] = {
        "schema": "studio.as_built.v1",
        "cmtp_path": str(p),
        "cmtp_bytes": int(info["bytes"]),
        "container": info.get("meta") or {},
        "canvas": scan.get("canvas") or [],
        "js_0x68_count": int(info.get("js_0x68_count") or 0),
        "window_count": len(win_summary),
        "windows": win_summary,
        "subsystems_summary": sub_summary,
        "scan_error": info.get("scan_error") or "",
    }
    if ir is not None:
        norm = normalize_ir(ir)
        mname = str(norm.get("project", {}).get("model") or "")
        mid = norm.get("project", {}).get("model_id")
        if mid is None and mname:
            try:
                from .model_catalog import load_all_models
                for _m in load_all_models():
                    if str(_m.get("name") or "").strip().lower() == mname.strip().lower():
                        mid = int(_m["model_id"])
                        break
            except Exception:
                pass
        res["model"] = mname
        res["model_id"] = mid
        res["project_title"] = norm.get("project", {}).get("title") or ""
        res["ir_window_count"] = len([w for w in norm.get("windows") or [] if w.get("window_group") != "system"])
    return res


def _write_minimal_xlsx(dst: Path, sheets: list[tuple[str, list[list[Any]]]]) -> None:
    """纯标准库 OOXML (.xlsx) 写入器，无需额外安装 openpyxl 即可在 Excel/WPS 正常打开。"""
    import zipfile
    from xml.sax.saxutils import escape

    def _col_letter(idx: int) -> str:
        res = ""
        n = idx + 1
        while n > 0:
            n, rem = divmod(n - 1, 26)
            res = chr(65 + rem) + res
        return res

    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zf:
        # [Content_Types].xml
        ov_parts = [
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>',
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>',
        ]
        for i in range(1, len(sheets) + 1):
            ov_parts.append(
                f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            )
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            + "".join(ov_parts)
            + "</Types>",
        )
        zf.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>",
        )
        wb_sheets = "".join(
            f'<sheet name="{escape(name[:31])}" sheetId="{i}" r:id="rId{i}"/>'
            for i, (name, _) in enumerate(sheets, 1)
        )
        zf.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f"<sheets>{wb_sheets}</sheets></workbook>",
        )
        wb_rels = [
            f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>'
            for i in range(1, len(sheets) + 1)
        ]
        wb_rels.append(
            f'<Relationship Id="rId{len(sheets) + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        )
        zf.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(wb_rels)
            + "</Relationships>",
        )
        zf.writestr(
            "xl/styles.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<fonts count="1"><font><sz val="11"/><name val="Microsoft YaHei"/></font></fonts>'
            '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
            '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
            '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
            '<cellXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/></cellXfs>'
            "</styleSheet>",
        )
        for i, (_, rows) in enumerate(sheets, 1):
            row_xml = []
            for r_idx, row in enumerate(rows, 1):
                cells = []
                for c_idx, val in enumerate(row):
                    ref = f"{_col_letter(c_idx)}{r_idx}"
                    if isinstance(val, (int, float)) and not isinstance(val, bool):
                        cells.append(f'<c r="{ref}"><v>{val}</v></c>')
                    else:
                        txt = escape(str(val if val is not None else ""))
                        cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{txt}</t></is></c>')
                row_xml.append(f'<row r="{r_idx}">{"".join(cells)}</row>')
            zf.writestr(
                f"xl/worksheets/sheet{i}.xml",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                f'<sheetData>{"".join(row_xml)}</sheetData></worksheet>',
            )


def export_as_built_xlsx(
    ir: dict[str, Any],
    out_path: Path,
    *,
    as_built: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """导出多 Sheet 竣工交底表 as-built.xlsx（优先 openpyxl，缺失时自动走零依赖标准库 OOXML）。"""
    norm = normalize_ir(ir)
    dst = Path(out_path).resolve()
    dst.parent.mkdir(parents=True, exist_ok=True)

    proj = norm.get("project") or {}
    res_info = proj.get("resolution") or {}
    ov_rows: list[list[Any]] = [
        ["字段", "取值"],
        ["工程名称", str(proj.get("title") or "")],
        ["机型", str(proj.get("model") or "")],
        ["型号ID", proj.get("model_id") if proj.get("model_id") is not None else ""],
        ["分辨率", f"{res_info.get('width', 0)}x{res_info.get('height', 0)}"],
        ["主题", str(proj.get("theme") or "")],
    ]
    if as_built:
        ov_rows.extend([
            ["CMTP 路径", str(as_built.get("cmtp_path") or "")],
            ["CMTP 字节数", int(as_built.get("cmtp_bytes") or 0)],
            ["JS 0x68 对象数", int(as_built.get("js_0x68_count") or 0)],
        ])

    w_rows: list[list[Any]] = [["窗口号", "窗口标题", "控件ID", "控件类型", "坐标", "绑定地址", "文本/标签键"]]
    a_rows: list[list[Any]] = [["地址", "所属对象/子系统", "ID", "类型/说明"]]
    widget_rows = 0
    for win in norm.get("windows") or []:
        if win.get("window_group") == "system":
            continue
        wid = int(win["id"])
        wtitle = str(win.get("title") or "")
        for wg in win.get("widgets") or []:
            props = wg.get("props") if isinstance(wg.get("props"), dict) else {}
            addr = str(wg.get("address") or "")
            label_info = str(props.get("label_key") or props.get("label") or props.get("text") or props.get("title") or "")
            w_rows.append([wid, wtitle, str(wg.get("id") or ""), str(wg.get("kind") or ""), str(wg.get("rect") or []), addr, label_info])
            widget_rows += 1
            if addr:
                a_rows.append([addr, f"W{wid}:{wtitle}", str(wg.get("id") or ""), str(wg.get("kind") or "")])

    sub = norm.get("subsystems") or {}
    s_rows: list[list[Any]] = [["子系统", "条数"]]
    for k, label in (
        ("strings", "多语言文本库"),
        ("alarms", "事件/报警库"),
        ("sampling", "资料取样组"),
        ("recipes", "配方表"),
        ("macros", "宏指令"),
    ):
        s_rows.append([label, len(sub.get(k) or [])])
        if k == "alarms":
            for a in sub.get("alarms") or []:
                a_rows.append([str(a.get("address") or ""), "报警库", str(a.get("id") or ""), str(a.get("message") or "")])
        elif k == "sampling":
            for s in sub.get("sampling") or []:
                a_rows.append([str(s.get("address") or ""), "资料取样", str(s.get("name") or ""), str(s.get("trigger_mode") or "")])

    sheets = [
        ("工程概览", ov_rows),
        ("窗口与控件清单", w_rows),
        ("地址绑定清单", a_rows),
        ("子系统汇总", s_rows),
    ]
    engine = "stdlib_ooxml"
    try:
        import openpyxl  # type: ignore[import-not-found]
        wb = openpyxl.Workbook()
        for idx, (sname, rows) in enumerate(sheets):
            ws = wb.active if idx == 0 else wb.create_sheet(sname)
            ws.title = sname
            for r in rows:
                ws.append(r)
        wb.save(str(dst))
        engine = "openpyxl"
    except ImportError:
        _write_minimal_xlsx(dst, sheets)

    return {
        "ok": True,
        "engine": engine,
        "xlsx_path": str(dst),
        "bytes": dst.stat().st_size,
        "sheets": [s[0] for s in sheets],
        "widget_rows": widget_rows,
        "address_rows": len(a_rows) - 1,
    }


def find_address_uses(ir: dict[str, Any], address: str) -> dict[str, Any]:
    """全工程寄存器反查：检索指定地址在窗口控件、报警、资料取样、宏中的全部引用落点。"""
    target = _norm_addr(address)
    if not target:
        return {"ok": False, "address": address, "hit_count": 0, "hits": []}
    norm = normalize_ir(ir)
    hits: list[dict[str, Any]] = []

    for win in norm.get("windows") or []:
        if win.get("window_group") == "system":
            continue
        wid = int(win["id"])
        wtitle = str(win.get("title") or "")
        for wg in win.get("widgets") or []:
            if _norm_addr(wg.get("address")) == target:
                hits.append(
                    {
                        "scope": "widget",
                        "window_id": wid,
                        "window_title": wtitle,
                        "id": str(wg.get("id") or ""),
                        "kind": str(wg.get("kind") or ""),
                        "rect": wg.get("rect"),
                    }
                )

    sub = norm.get("subsystems") or {}
    for alm in sub.get("alarms") or []:
        if _norm_addr(alm.get("address")) == target or _norm_addr(alm.get("ack_address")) == target:
            hits.append(
                {
                    "scope": "alarm",
                    "id": str(alm.get("id") or ""),
                    "message": str(alm.get("message") or ""),
                    "address": str(alm.get("address") or ""),
                }
            )
    for smp in sub.get("sampling") or []:
        ch_match = any(_norm_addr(c.get("address")) == target for c in (smp.get("channels") or []) if isinstance(c, dict))
        if _norm_addr(smp.get("address")) == target or _norm_addr(smp.get("trigger_address")) == target or ch_match:
            hits.append(
                {
                    "scope": "sampling",
                    "id": str(smp.get("id") or ""),
                    "name": str(smp.get("name") or ""),
                    "address": str(smp.get("address") or ""),
                }
            )
    for mac in sub.get("macros") or []:
        code = str(mac.get("code") or mac.get("script") or "")
        if target in _norm_addr(code):
            hits.append(
                {
                    "scope": "macro",
                    "id": str(mac.get("id") or ""),
                    "name": str(mac.get("name") or ""),
                }
            )

    return {
        "ok": True,
        "address": address,
        "normalized_address": target,
        "hit_count": len(hits),
        "hits": hits,
    }
