# -*- coding: utf-8 -*-
"""PLC 直出多页真 HMI 工程生成器（V2-Phase3A）。

复用既有积木：
  - plc_tag_importers（支持西门子 535 / CODESYS 277 / 欧姆龙 445 / 汇川 627 / 罗克韦尔 121）
  - model_capability（114 机型能力矩阵 + 自动降级 degradations[]）
  - WeintekEbproPlugin.export_editable（导出真实 .cmtp / .emtp 容器）
  - read_weintek_archive + run_unified_doctor（生成后自检闭环）

说明：预留 ThemeConfig 数据类作为 V2-Phase4「拯救 HMI」主题系统扩展口。
"""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .doctor_service import run_unified_doctor
from .fae_knowledge import cross_check_hmi_and_plc
from .ir_schema import IR_SCHEMA, normalize_ir
from .model_capability import check_feature_compatibility, get_model_capabilities
from .plc_tag_importers import import_plc_tags
from .plugins.weintek_ebpro import WeintekEbproPlugin
from .weintek_codec import container
from .weintek_codec.archive_reader import read_weintek_archive
from .weintek_codec.window_insert_compat import insert_window_with_plc_widgets
from .weintek_codec.window_slots import parse_project_layout

SYMBOLIC_DRIVER_IDS = {121, 277, 445, 535, 627}

DEFAULT_MODEL_ID = 158
DEFAULT_MODEL_NAME = "cMT3169X"
_BIT_TYPES = {"BOOL", "BIT", "X", "Y", "M", "LB"}


@dataclass
class ThemeConfig:
    """V2-Phase4 主题系统预留扩展口（默认保持工业简洁浅色基线）。"""

    theme_id: str = "industrial_light"
    bg_canvas: str = "#DDE3EA"
    bg_header: str = "#1E293B"
    bg_card: str = "#FFFFFF"
    border_color: str = "#CBD5E1"
    accent: str = "#2E86DE"
    text_primary: str = "#0F172A"
    text_muted: str = "#475569"
    text_on_header: str = "#FFFFFF"


def _group_name(tag: dict[str, Any]) -> str:
    sp = str(tag.get("struct_path") or "").strip()
    if sp:
        return sp.split(".")[0][:18]
    name = str(tag.get("tag_name") or "").strip()
    if "." in name:
        return name.split(".")[0][:18]
    if "_" in name:
        return name.split("_")[0][:18]
    return "主工艺区"


def _is_bit_tag(tag: dict[str, Any]) -> bool:
    if tag.get("is_bit") is not None:
        return bool(tag["is_bit"])
    dt = str(tag.get("data_type") or "").upper()
    return dt in _BIT_TYPES


def _norm_tag(name: str) -> str:
    return str(name or "").strip().strip('"').lower()


def build_hmi_from_plc(
    plc_path: str | Path,
    out_path: str | Path,
    *,
    model_id_or_name: int | str = DEFAULT_MODEL_ID,
    project_name: str | None = None,
    requested_features: list[str] | None = None,
    max_tags_per_page: int = 12,
    max_pages: int = 6,
    theme: ThemeConfig | None = None,
    seed_cmtp: str | Path | None = None,
    write_report: bool = True,
) -> dict[str, Any]:
    """直读 PLC 工程/标签文件，按目标机型能力自动降级并生成多页真 .cmtp/.emtp 工程。

    V2-Phase3A-Fix 铁律：
      - 符号型 PLC（627/535/277/445/121）必须传入含真 CPortObject + 真符号表的 seed_cmtp，
        无种子时 Fail-Closed 抛出 ValueError，严禁静默洗成 Local HMI / LB0 / LW0；
      - 导出后必须直接读取落盘 actual_out 执行 read_weintek_archive + cross_check_hmi_and_plc 文件级真校验。
    """
    src_p = Path(plc_path).resolve()
    dst_p = Path(out_path).resolve()
    thm = theme or ThemeConfig()

    cap = get_model_capabilities(model_id_or_name)
    mid = int(cap["model_id"])
    mname = str(cap["ebpro_name"])
    ext = str(cap["container_ext"]).lower()
    if dst_p.suffix.lower() != ext:
        dst_p = dst_p.with_suffix(ext)

    res_list = cap.get("resolutions") or [[1920, 1080]]
    width, height = int(res_list[0][0]), int(res_list[0][1])

    # 读取 PLC 标签（支持 535/277/445/627/121）
    imp = import_plc_tags(src_p)
    raw_tags: list[dict[str, Any]] = [
        t for t in (imp.get("tags") or [])
        if str(t.get("tag_name") or "").strip()
    ]
    if not raw_tags:
        raise ValueError(f"PLC 文件未解析出有效标签: {src_p}")

    # 自动检测标签是否包含 64-bit 类型
    feats = list(requested_features or [])
    has_64bit = any(
        any(k in str(t.get("data_type") or "").lower() for k in ("int64", "uint64", "lword", "lint", "ulint", "lreal", "double"))
        for t in raw_tags
    )
    if has_64bit and "data_64bit" not in feats:
        feats.append("data_64bit")

    compat = check_feature_compatibility(mid, feats)
    degradations: list[dict[str, Any]] = list(compat.get("degradations") or [])

    driver_id = int(imp.get("ebpro_driver_id") or raw_tags[0].get("ebpro_driver_id") or 58)
    brand = str(imp.get("brand") or "modbus_tcp")
    pname = project_name or f"{src_p.stem}_{mname}"

    # 按组切分业务页（预留 W10 为 Underlay 公共母版）
    grouped: dict[str, list[dict[str, Any]]] = {}
    for t in raw_tags:
        grouped.setdefault(_group_name(t), []).append(t)

    pages: list[tuple[str, list[dict[str, Any]]]] = []
    for gname, gtags in grouped.items():
        for i in range(0, len(gtags), max(1, max_tags_per_page)):
            if len(pages) >= max_pages:
                break
            chunk = gtags[i : i + max_tags_per_page]
            suffix = f" #{i // max_tags_per_page + 1}" if len(gtags) > max_tags_per_page else ""
            pages.append((f"{gname}{suffix}", chunk))
        if len(pages) >= max_pages:
            break

    # 比例缩放（以 1920x1080 为基准）
    sx = width / 1920.0
    sy = height / 1080.0

    def _rect(x1: float, y1: float, x2: float, y2: float) -> list[int]:
        return [
            max(0, min(width - 1, int(round(x1 * sx)))),
            max(0, min(height - 1, int(round(y1 * sy)))),
            max(1, min(width - 1, int(round(x2 * sx)))),
            max(1, min(height - 1, int(round(y2 * sy)))),
        ]

    hdr_h = 84
    ftr_y = 1004
    nav_w = 240

    # W10: 公共母版 Underlay Window（顶栏 + 侧栏导航 + 底栏系统时间 LW-9017~9022）
    master_widgets: list[dict[str, Any]] = [
        {"id": "m_hdr", "kind": "rectangle", "rect": _rect(0, 0, 1919, hdr_h), "props": {"bg_color": thm.bg_header, "border_color": thm.bg_header}},
        {"id": "m_title", "kind": "text", "rect": _rect(24, 16, 1280, 68), "props": {"text": f"{pname} · {brand.upper()} (did={driver_id}) · {mname}", "font_size": max(12, int(22 * sy)), "text_color": thm.text_on_header}},
        {"id": "m_clock_lbl", "kind": "text", "rect": _rect(1420, 22, 1620, 62), "props": {"text": "系统页号/时钟:", "font_size": max(10, int(15 * sy)), "text_color": "#CBD5E1"}},
        {"id": "m_sys_win", "kind": "numeric_display", "rect": _rect(1630, 18, 1740, 66), "device": "Local HMI", "address": "LW-9050", "props": {"font_size": max(11, int(16 * sy)), "bg_color": "#334155", "text_color": "#FFFFFF", "readonly": True}},
        {"id": "m_sys_yr", "kind": "numeric_display", "rect": _rect(1756, 18, 1894, 66), "device": "Local HMI", "address": "LW-9022", "props": {"font_size": max(11, int(16 * sy)), "bg_color": "#334155", "text_color": "#FFFFFF", "readonly": True}},
        {"id": "m_side", "kind": "rectangle", "rect": _rect(0, hdr_h, nav_w, 1079), "props": {"bg_color": "#F1F5F9", "border_color": thm.border_color}},
        {"id": "m_ftr", "kind": "rectangle", "rect": _rect(nav_w, ftr_y, 1919, 1079), "props": {"bg_color": thm.bg_card, "border_color": thm.border_color}},
        {"id": "m_ftr_txt", "kind": "text", "rect": _rect(nav_w + 24, ftr_y + 18, 1880, 1060), "props": {"text": f"WeinviewStudio V2-Phase3A | 母版 W10 | 梯队 {cap['tier']} | 容量上限 {cap['max_project_mb']} MB | 降级项 {len(degradations)}", "font_size": max(10, int(14 * sy)), "text_color": thm.text_muted}},
    ]
    for idx, (ptitle, _) in enumerate(pages):
        tw = 11 + idx
        y1 = 112 + idx * 72
        master_widgets.append(
            {
                "id": f"m_nav_{tw}",
                "kind": "function_key",
                "rect": _rect(16, y1, 224, y1 + 56),
                "props": {
                    "text": ptitle[:12],
                    "target_window": tw,
                    "bg_color": thm.accent,
                    "text_color": "#FFFFFF",
                    "font_size": max(11, int(15 * sy)),
                },
            }
        )

    windows: list[dict[str, Any]] = [
        {
            "id": 10,
            "title": "公共母版_Underlay",
            "window_group": "normal",
            "background": thm.bg_canvas,
            "is_underlay": True,
            "widgets": master_widgets,
        }
    ]

    bound_tags: list[str] = []
    ir_tags: list[dict[str, Any]] = []
    js_requested = any(f.lower() in ("js_object", "js元件", "js") for f in feats)
    js_allowed = bool((cap.get("capabilities") or {}).get("js_object", False))

    for pidx, (ptitle, chunk) in enumerate(pages):
        wid = 11 + pidx
        cols = 2
        card_w = 780
        card_h = 122
        rows = max(1, math.ceil(len(chunk) / cols))
        widgets: list[dict[str, Any]] = [
            {
                "id": f"w{wid}_hdr",
                "kind": "text",
                "rect": _rect(nav_w + 28, hdr_h + 18, 1860, hdr_h + 62),
                "props": {"text": f"监控页 · {ptitle} ({len(chunk)} 项)", "font_size": max(12, int(20 * sy)), "text_color": thm.text_primary},
            }
        ]
        # 若请求了 js_object 且机型不支持，自动降级为原生动态标题+提示条
        if pidx == 0 and js_requested and not js_allowed:
            widgets.append(
                {
                    "id": f"w{wid}_deg_bar",
                    "kind": "text",
                    "rect": _rect(nav_w + 28, ftr_y - 54, 1860, ftr_y - 14),
                    "props": {"text": f"已按 {mname} ({cap['tier']}) 自动降级：JS 元件 -> 原生数值与指示灯", "font_size": max(10, int(14 * sy)), "text_color": "#B45309"},
                }
            )
        for ti, tag in enumerate(chunk):
            r = ti // cols
            c = ti % cols
            x0 = nav_w + 28 + c * (card_w + 36)
            y0 = hdr_h + 76 + r * (card_h + 16)
            if y0 + card_h > ftr_y - 10 and rows > 5:
                y0 = hdr_h + 76 + (r % 5) * (card_h + 16)
            tname = str(tag["tag_name"])
            is_bit = _is_bit_tag(tag)
            bound_tags.append(tname)
            ir_tags.append(
                {
                    "id": f"t_{wid}_{ti}",
                    "name": tname,
                    "address": tname,
                    "data_type": str(tag.get("data_type") or ("BOOL" if is_bit else "INT")),
                }
            )
            widgets.extend(
                [
                    {"id": f"w{wid}_c{ti}_bg", "kind": "rectangle", "rect": _rect(x0, y0, x0 + card_w, y0 + card_h), "props": {"bg_color": thm.bg_card, "border_color": thm.border_color}},
                    {"id": f"w{wid}_c{ti}_lbl", "kind": "text", "rect": _rect(x0 + 20, y0 + 18, x0 + 500, y0 + 62), "props": {"text": tname[:36], "font_size": max(11, int(16 * sy)), "text_color": thm.text_primary}},
                    {"id": f"w{wid}_c{ti}_type", "kind": "text", "rect": _rect(x0 + 20, y0 + 68, x0 + 420, y0 + 104), "props": {"text": f"类型: {tag.get('data_type', 'UNKNOWN')}", "font_size": max(10, int(13 * sy)), "text_color": thm.text_muted}},
                    {
                        "id": f"w{wid}_c{ti}_val",
                        "kind": "bit_lamp" if is_bit else "numeric_display",
                        "rect": _rect(x0 + 540, y0 + 28, x0 + 756, y0 + 92),
                        "device": brand.upper(),
                        "address": tname,
                        "binding": {"device": brand.upper(), "address": tname, "driver_id": driver_id, "symbolic": True},
                        "props": {"text": "状态" if is_bit else "数值", "font_size": max(11, int(18 * sy)), "device": brand.upper(), "symbolic": True},
                    },
                ]
            )
        windows.append(
            {
                "id": wid,
                "title": ptitle,
                "window_group": "normal",
                "background": thm.bg_canvas,
                "underlay_slots": [10],
                "widgets": widgets,
            }
        )

    ir: dict[str, Any] = {
        "schema": IR_SCHEMA,
        "project": {
            "name": pname,
            "model": mname,
            "model_name": mname,
            "model_id": mid,
            "series": cap["series"],
            "file_ext": ext,
            "resolution": {"width": width, "height": height},
            "startup_window": 11 if len(windows) > 1 else 10,
        },
        "devices": [
            {"id": "dev_local", "name": "Local HMI", "driver": "Local HMI", "driver_id": 255},
            {"id": "dev_plc", "name": brand.upper(), "driver": brand, "driver_id": driver_id},
        ],
        "tags": ir_tags,
        "windows": windows,
        "subsystems": {
            "strings": [],
            "sampling": [],
            "alarms": [],
            "recipes": [],
            "macros": [],
        },
        "extensions": {
            "builder": "plc_to_hmi_builder.v3a",
            "theme_id": thm.theme_id,
            "plc_source": str(src_p),
            "degradations": degradations,
        },
    }
    norm_ir = normalize_ir(ir)
    norm_ir["model_id"] = mid
    norm_ir["model_name"] = mname

    # 导出真实 .cmtp / .emtp 文件（V2-Phase3A-Real：严禁 shutil.copy2 假复制，严禁无种子洗白为 Local HMI）
    dst_p.parent.mkdir(parents=True, exist_ok=True)
    export_mode = "from_scratch"
    seed_sha256: str | None = None
    seed_window_ids: list[int] = []
    created_window_ids: list[int] = []
    skipped_unimported_tags: list[str] = []
    if seed_cmtp is not None:
        seed_p = Path(seed_cmtp).resolve()
        if not seed_p.is_file():
            raise FileNotFoundError(f"seed_cmtp 不存在: {seed_p}")
        seed_raw = seed_p.read_bytes()
        seed_sha256 = hashlib.sha256(seed_raw).hexdigest()
        seed_arch = read_weintek_archive(seed_p)
        seed_sc = seed_arch.get("scene") or {}
        seed_devs = seed_sc.get("devices") or []
        seed_dids = {int(d["driver_id"]) for d in seed_devs if d.get("driver_id") is not None}
        if driver_id not in seed_dids:
            raise ValueError(
                f"SEED_DRIVER_MISMATCH: seed_cmtp ({seed_p.name}) 设备列表为 {sorted(seed_dids)}，"
                f"不包含目标驱动 driver_id={driver_id}"
            )
        seed_window_ids = [int(w["id"]) for w in (seed_sc.get("windows") or [])]

        # 从种子符号表建立真实可绑定集合（区分「已导入符号」与「待导入标签」，并保留种子真实类型）
        # 对于西门子 535，直接使用 symbol_tag_codec 已剥离 TIA 文件夹名的 ebpro_address（PLC.Blocks.<DB>.* / PLC.Tags.Table.* / PLC.UDTs.*）
        def _classify_bucket(dtype_raw: str, fallback_is_bit: bool) -> str:
            dt = str(dtype_raw or "").strip().upper()
            if not dt:
                return "bit" if fallback_is_bit else "number"
            if dt.startswith("ARRAY"):
                return "array"
            if "[" in dt and not dt.startswith(("STRING", "WSTRING")):
                return "array"
            if dt in ("BOOL", "BIT"):
                return "bit"
            if dt.startswith(("STRING", "WSTRING")):
                return "string"
            if dt in ("INT", "UINT", "SINT", "USINT", "WORD", "DINT", "UDINT", "DWORD", "REAL", "LREAL", "TIME"):
                return "number"
            return "struct"

        sym_lookup: dict[str, dict[str, Any]] = {}
        for st in seed_sc.get("symbolic_tags") or []:
            sname = str(st.get("name") or "").strip()
            sleaf = str(st.get("leaf_name") or sname).strip()
            s_dt = str(st.get("data_type") or "").strip()
            if not sname:
                continue
            if driver_id == 535:
                qname = str(st.get("ebpro_address") or "").strip()
                # 跳过含双引号的特殊 TIA 标识符（如 "Clock_0.5Hz"，EBPro 编译器将其内嵌点号拆断报标签不存在）
                if not qname.startswith("PLC.") or '"' in qname:
                    continue
                bucket = _classify_bucket(s_dt, False)
                # 优先标量符号，跳过无下标数组与未展开结构体，防止 EBPro 编译报无效标签/类型不匹配
                if bucket not in ("bit", "number", "string"):
                    continue
                # 西门子 535 的 pt=29 (reg_type=11) 匹配 INT/WORD/UINT，优先精准标量类型
                entry = {"addr": qname, "data_type": s_dt.upper(), "bucket": bucket}
                for key_cand in (qname, sname, sleaf):
                    kn = _norm_tag(key_cand)
                    if kn and kn not in sym_lookup:
                        sym_lookup[kn] = entry
            else:
                bucket = _classify_bucket(s_dt, False)
                entry = {"addr": sname, "data_type": s_dt.upper(), "bucket": bucket}
                sym_lookup[_norm_tag(sname)] = entry
                if sname.startswith("VAR://"):
                    sym_lookup.setdefault(_norm_tag(sname[6:]), entry)
                if sname.startswith("Program:") and "." in sname:
                    sym_lookup.setdefault(_norm_tag(sname.split(".", 1)[1]), entry)
                if sleaf and sleaf != sname:
                    sym_lookup.setdefault(_norm_tag(sleaf), entry)

        for w in seed_sc.get("windows") or []:
            for o in w.get("objects") or []:
                odev = str(o.get("device") or "").strip()
                oaddr = str(o.get("address") or "").strip()
                if odev and odev.lower() != "local hmi" and oaddr:
                    if driver_id == 535 and not oaddr.startswith("PLC."):
                        continue
                    pt_i = int(o.get("part_type") or 0)
                    ob = "bit" if pt_i in (23, 25, 27) else ("string" if pt_i in (31, 32) else "number")
                    entry = {"addr": oaddr, "data_type": ob.upper(), "bucket": ob}
                    sym_lookup.setdefault(_norm_tag(oaddr), entry)
                    if "." in oaddr:
                        sym_lookup.setdefault(_norm_tag(oaddr.rsplit(".", 1)[-1]), entry)

        injectable_tags: list[dict[str, Any]] = []
        seen_resolved: set[str] = set()
        for t in raw_tags:
            tname = str(t["tag_name"]).strip()
            tnorm = _norm_tag(tname)
            short_norm = _norm_tag(tname.rsplit(".", 1)[-1]) if "." in tname else tnorm
            hit = sym_lookup.get(tnorm) or sym_lookup.get(short_norm)
            if not hit:
                skipped_unimported_tags.append(tname)
                continue
            resolved = str(hit["addr"])
            if driver_id == 535 and not resolved.startswith("PLC."):
                skipped_unimported_tags.append(tname)
                continue
            rkey = _norm_tag(resolved)
            if rkey in seen_resolved:
                continue
            seen_resolved.add(rkey)
            # 优先采信种子符号表真实类型，缺失时回退 PLC 源标签类型
            seed_dt = str(hit.get("data_type") or "").strip().upper()
            plc_dt = str(t.get("data_type") or "").strip().upper()
            eff_dt = seed_dt if seed_dt and seed_dt not in ("STRUCT", "ARRAY", "UNKNOWN") else plc_dt
            bucket = str(hit.get("bucket") or "")
            if bucket not in ("bit", "number", "string"):
                bucket = _classify_bucket(eff_dt, _is_bit_tag(t))
            if bucket not in ("bit", "number", "string"):
                skipped_unimported_tags.append(tname)
                continue
            # 西门子 535：若种子 pt=29 为 INT(reg_type=11)，对 number 优先保留 INT/UINT/WORD 以保编译 0 警告
            injectable_tags.append(
                {
                    "tag": resolved,
                    "is_bit": bucket == "bit",
                    "bucket": bucket,
                    "data_type": eff_dt or bucket.upper(),
                    "src_tag": tname,
                }
            )

        if not injectable_tags:
            raise ValueError(
                f"SEED_NO_MATCHED_TAGS: 源 PLC ({src_p.name}) 共 {len(raw_tags)} 个标签，"
                f"在 seed_cmtp ({seed_p.name}) 符号表中命中 0 个，禁止生成空壳工程。"
            )

        # 西门子 535 优先展示均衡的 BOOL + INT + STRING 标量组合（避免 24 个全同类型或把 REAL/DINT 塞进 16-bit INT reg_type=11）
        if driver_id == 535:
            int_safe = [x for x in injectable_tags if x["bucket"] == "number" and x["data_type"] in ("INT", "UINT", "WORD", "SINT", "USINT", "BYTE")]
            bits_list = [x for x in injectable_tags if x["bucket"] == "bit"]
            strs_list = [x for x in injectable_tags if x["bucket"] == "string"]
            mixed: list[dict[str, Any]] = []
            max_need = max(1, int(max_tags_per_page)) * max(1, int(max_pages))
            ib = ii = is_ = 0
            while len(mixed) < max_need and (ib < len(bits_list) or ii < len(int_safe) or is_ < len(strs_list)):
                for _ in range(2):
                    if ib < len(bits_list) and len(mixed) < max_need:
                        mixed.append(bits_list[ib]); ib += 1
                if ii < len(int_safe) and len(mixed) < max_need:
                    mixed.append(int_safe[ii]); ii += 1
                if is_ < len(strs_list) and len(mixed) < max_need:
                    mixed.append(strs_list[is_]); is_ += 1
            if mixed:
                injectable_tags = mixed

        # 真正的 PID 安全增量生成：经 emtp_toolkit + 对应品牌 compat 层新建 W20+ 并自动重排全文件 m_pLoadArray PID
        import subprocess
        from .plugins.weintek_ebpro import SUPEREBPRO_PY

        cf = container.unpack_bytes(seed_raw)
        aver = cf.info.archive_version
        seed_layout = parse_project_layout(cf.stream, aver)

        # 真实画布宽高优先取种子 W10 背景 pt=45 矩形（绝不被文件头 1024x768 误导）
        win_w = int(seed_layout.screen_w or width)
        win_h = int(seed_layout.screen_h or height)
        for sw in seed_sc.get("windows") or []:
            if int(sw.get("id") or 0) == 10:
                bg_obj = next((o for o in (sw.get("objects") or []) if int(o.get("part_type") or 0) == 45), None)
                if bg_obj and int(bg_obj.get("w") or 0) >= 320 and int(bg_obj.get("h") or 0) >= 240:
                    win_w, win_h = int(bg_obj["w"]), int(bg_obj["h"])
                break

        per_page = max(1, min(int(max_tags_per_page), 9 if win_h <= 640 else 12))
        page_payloads: list[dict[str, Any]] = []
        next_slot = 20
        for p_idx in range(0, len(injectable_tags), per_page):
            if len(created_window_ids) >= max_pages:
                break
            chunk = injectable_tags[p_idx : p_idx + per_page]
            while next_slot in seed_layout.windows or next_slot in created_window_ids:
                next_slot += 1
            wspecs: list[dict[str, Any]] = [
                {
                    "tag": item["tag"],
                    "is_bit": item["is_bit"],
                    "bucket": item["bucket"],
                    "data_type": item["data_type"],
                }
                for item in chunk
            ]
            page_payloads.append(
                {
                    "slot_id": next_slot,
                    "title": f"WVS_{brand.upper()}_P{len(created_window_ids) + 1}",
                    "widgets": wspecs,
                }
            )
            created_window_ids.append(next_slot)
            next_slot += 1

        dst_p = dst_p.with_suffix(seed_p.suffix.lower())
        worker_script = Path(__file__).resolve().parent / "weintek_codec" / "emtp_w20_worker.py"
        if not SUPEREBPRO_PY.is_file():
            raise RuntimeError(f"缺少 PID 安全写入运行时: {SUPEREBPRO_PY}")
        wproc = subprocess.run(
            [str(SUPEREBPRO_PY), str(worker_script)],
            input=json.dumps(
                {
                    "seed_path": str(seed_p),
                    "out_path": str(dst_p),
                    "driver_id": driver_id,
                    "brand_label": f"{brand.upper()} (did={driver_id})",
                    "pages": page_payloads,
                },
                ensure_ascii=False,
            ),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        if wproc.returncode != 0:
            raise RuntimeError(f"emtp_w20_worker 失败: {(wproc.stderr or wproc.stdout).strip()[-600:]}")
        worker_meta = json.loads(wproc.stdout.strip().splitlines()[-1])
        created_window_ids = [int(x) for x in (worker_meta.get("created") or created_window_ids)]
        actual_out = dst_p
        export_mode = "seed_cloned_new_windows"
    else:
        worker_meta = {}
        if driver_id in SYMBOLIC_DRIVER_IDS:
            # 触发 weintek_ebpro.py Fail-Closed 检查（严禁静默洗白 PLC 地址为 LB0/LW0）
            WeintekEbproPlugin().export_editable(norm_ir, dst_p)
            raise ValueError(
                f"FAIL_CLOSED_SEED_REQUIRED: 符号型 PLC 驱动 driver_id={driver_id} ({brand}) "
                "当前需传入 --seed-cmtp（含真 CPortObject + 真符号表），禁止静默退回 Local HMI。"
            )
        export_res = WeintekEbproPlugin().export_editable(norm_ir, dst_p)
        actual_out = Path(export_res.get("output_path") or dst_p)

    # ===== 落盘文件级真校验（严禁用内存 norm_ir 替代落盘文件！）=====
    out_raw = actual_out.read_bytes()
    out_sha256 = hashlib.sha256(out_raw).hexdigest()
    sha_changed = (seed_sha256 is not None) and (out_sha256 != seed_sha256)
    arch = read_weintek_archive(actual_out)
    sc = arch.get("scene") or {}
    arch_warnings = list(arch.get("warnings") or sc.get("warnings") or [])
    layout_degraded = any("布局解析降级" in str(w) or "窗口槽结构解析降级" in str(w) for w in arch_warnings)
    actual_devices = list(sc.get("devices") or [])
    actual_driver_ids = [int(d["driver_id"]) for d in actual_devices if d.get("driver_id") is not None]
    has_target_driver = driver_id in actual_driver_ids
    actual_window_ids = [int(w["id"]) for w in (sc.get("windows") or [])]

    # 真实落盘机型与真实画布宽高（绝不拿入参期望值冒充落盘实值）
    actual_model_id = int(sc.get("model_id") or mid)
    try:
        actual_cap = get_model_capabilities(actual_model_id)
        actual_model_name = str(actual_cap["ebpro_name"])
    except Exception:
        actual_model_name = f"Model_{actual_model_id}"
    actual_canvas_w, actual_canvas_h = int(sc.get("width") or width), int(sc.get("height") or height)
    if worker_meta.get("canvas") and len(worker_meta["canvas"]) == 2:
        actual_canvas_w, actual_canvas_h = int(worker_meta["canvas"][0]), int(worker_meta["canvas"][1])

    # 统计新建窗口 W20+ 内的真实外部 PLC 控件 + 全控件互不重叠校验（排除全宽顶部标题底条与页眉按钮的合法叠加）
    new_win_widgets: list[dict[str, Any]] = []
    new_win_ui_widget_count = 0
    overlap_pairs: list[tuple[str, str]] = []
    for w in sc.get("windows") or []:
        wid_i = int(w.get("id") or 0)
        if wid_i in created_window_ids:
            rects_seen: list[tuple[str, tuple[int, int, int, int]]] = []
            for o in w.get("objects") or []:
                pt_i = int(o.get("part_type") or 0)
                if pt_i == 45:
                    continue
                new_win_ui_widget_count += 1
                odev = str(o.get("device") or "").strip()
                oaddr = str(o.get("address") or "").strip()
                ox, oy, ow, oh = int(o.get("x") or 0), int(o.get("y") or 0), int(o.get("w") or 0), int(o.get("h") or 0)
                rect4 = (ox, oy, ox + ow - 1, oy + oh - 1)
                is_header_banner = (pt_i == 21 and ox <= 4 and oy <= 4 and ow >= actual_canvas_w - 8)
                if odev and odev.lower() != "local hmi" and oaddr:
                    new_win_widgets.append(
                        {
                            "window_id": wid_i,
                            "part_type": pt_i,
                            "kind": o.get("kind"),
                            "device": odev,
                            "address": oaddr,
                            "reg_type": o.get("reg_type"),
                            "rect": list(rect4),
                        }
                    )
                if not is_header_banner:
                    tag_id = f"W{wid_i}:{oaddr or o.get('kind') or pt_i}@{ox},{oy}"
                    for prev_id, pr in rects_seen:
                        if not (rect4[2] < pr[0] or rect4[0] > pr[2] or rect4[3] < pr[1] or rect4[1] > pr[3]):
                            overlap_pairs.append((prev_id, tag_id))
                    rects_seen.append((tag_id, rect4))

    # 统计真正绑定到外部 PLC 设备（device != Local HMI）的业务控件
    plc_bound_samples: list[dict[str, Any]] = []
    plc_bound_widget_count = 0
    for w in sc.get("windows") or []:
        for o in w.get("objects") or []:
            odev = str(o.get("device") or "").strip()
            oaddr = str(o.get("address") or "").strip()
            if odev and odev.lower() != "local hmi" and oaddr:
                plc_bound_widget_count += 1
                if len(plc_bound_samples) < 10:
                    plc_bound_samples.append(
                        {
                            "window_id": w.get("id"),
                            "part_type": o.get("part_type"),
                            "kind": o.get("kind"),
                            "device": odev,
                            "address": oaddr,
                            "reg_type": o.get("reg_type"),
                        }
                    )

    # 直接对落盘 .cmtp 文件执行正向 PLC↔HMI 交叉核验
    cc = cross_check_hmi_and_plc(actual_out, src_p)
    cc_matched = int(cc.get("matched_count") or 0)
    cc_dead_list = list(cc.get("dead_in_hmi_sample") or [])
    cc_dead_cnt = int(cc.get("dead_in_hmi_count") or 0)

    # 计算新建窗口内控件的死标签数（必须为 0；兼容西门子 535 全限定路径的叶名对齐）
    plc_norm_all = {_norm_tag(t["tag_name"]) for t in raw_tags}
    plc_short_all = {_norm_tag(t["tag_name"].rsplit(".", 1)[-1]) for t in raw_tags if "." in t["tag_name"]} | plc_norm_all
    new_win_dead_tags = [
        nw["address"]
        for nw in new_win_widgets
        if _norm_tag(nw["address"]) not in plc_norm_all
        and _norm_tag(nw["address"].rsplit(".", 1)[-1]) not in plc_short_all
    ]

    # 对【落盘回读的真实 .cmtp】运行统一医生体检（严禁用丢弃的内存 norm_ir 冒充！）
    actual_on_disk_ir = {
        "project": {
            "model_id": actual_model_id,
            "model_name": actual_model_name,
            "resolution": {"width": actual_canvas_w, "height": actual_canvas_h},
            "file_size_bytes": len(out_raw),
        },
        "windows": sc.get("windows") or [],
        "operation_log_enabled": bool(sc.get("operation_log_enabled", False)),
        "subsystems": {
            "devices": actual_devices,
            "macros": sc.get("macros") or [],
            "alarms": sc.get("alarms") or [],
            "datalogs": sc.get("datalogs") or [],
            "recipes": sc.get("recipes") or [],
            "operation_log": {"enabled": bool(sc.get("operation_log_enabled", False))},
        },
    }
    doctor_res = run_unified_doctor(actual_on_disk_ir)
    hard_defects = int(doctor_res.get("defect_count") or 0)

    # 单独校验我们新建的 W20+ 页面自身硬错误（critical/error，不含 warning 级 FAQ 提醒）
    new_win_only_ir = {
        **actual_on_disk_ir,
        "windows": [w for w in (sc.get("windows") or []) if int(w.get("id") or 0) in created_window_ids],
    }
    new_win_doctor = run_unified_doctor(new_win_only_ir) if created_window_ids else doctor_res
    new_win_hard_defects = sum(
        1
        for d in (new_win_doctor.get("defects") or [])
        if str(d.get("severity") or "").lower() in ("critical", "error")
    )

    new_wins_present = all(wid in actual_window_ids for wid in created_window_ids)
    new_wins_all_plc = bool(new_win_widgets) and all(
        str(nw["device"]).lower() not in ("", "local hmi") and nw["address"]
        for nw in new_win_widgets
    )
    archive_ok = (
        bool(sc)
        and (not layout_degraded)
        and has_target_driver
        and plc_bound_widget_count > 0
        and cc_matched > 0
        and (
            (seed_sha256 is None)
            or (
                sha_changed
                and new_wins_present
                and new_wins_all_plc
                and len(overlap_pairs) == 0
                and len(new_win_dead_tags) == 0
            )
        )
    )
    report = {
        "ok": archive_ok and (new_win_hard_defects == 0 if seed_sha256 is not None else hard_defects == 0),
        "export_mode": export_mode,
        "output_path": str(actual_out),
        "file_bytes": len(out_raw),
        "seed_bytes": seed_p.stat().st_size if seed_cmtp is not None else None,
        "seed_sha256": seed_sha256,
        "out_sha256": out_sha256,
        "sha_changed": sha_changed,
        "plc_source": str(src_p),
        "seed_cmtp": str(seed_cmtp) if seed_cmtp else None,
        "seed_window_ids": seed_window_ids,
        "actual_window_ids": actual_window_ids,
        "created_window_ids": created_window_ids,
        "new_window_widgets": new_win_widgets,
        "new_window_ui_widget_count": new_win_ui_widget_count,
        "new_window_dead_tags": new_win_dead_tags,
        "overlap_pairs": overlap_pairs,
        "skipped_unimported_tags": skipped_unimported_tags,
        "skipped_type_mismatch": worker_meta.get("skipped_type_mismatch") or [],
        "nav_added_on_src": bool(worker_meta.get("nav_added_on_src", False)),
        "brand": brand,
        "driver_id": driver_id,
        "model_id": mid,
        "model_name": mname,
        "tier": cap["tier"],
        "resolution": f"{width}x{height}",
        "actual_seed_model_id": actual_model_id,
        "actual_seed_model_name": actual_model_name,
        "actual_canvas_resolution": f"{actual_canvas_w}x{actual_canvas_h}",
        "total_plc_tags": len(raw_tags),
        "bound_tag_count": len(dict.fromkeys(bound_tags)),
        "matched_tag_count": cc_matched,
        "dead_tags": cc_dead_list,
        "dead_in_hmi_count": cc_dead_cnt,
        "devices": actual_devices,
        "has_target_driver": has_target_driver,
        "plc_bound_widget_count": plc_bound_widget_count,
        "sample_bindings": plc_bound_samples,
        "layout_degraded": layout_degraded,
        "cross_check": cc,
        "window_count": len(actual_window_ids),
        "underlay_window_id": 10,
        "archive_readable": bool(sc) and (not layout_degraded),
        "archive_window_count": len(actual_window_ids),
        "doctor_source": "on_disk_archive",
        "doctor_score": doctor_res.get("score"),
        "doctor_grade": doctor_res.get("grade"),
        "doctor_scanned_widgets": doctor_res.get("scanned_widget_count"),
        "hard_defects": hard_defects,
        "new_window_hard_defects": new_win_hard_defects,
        "advisory_count": doctor_res.get("advisory_count"),
        "degradations": degradations,
        "capability_check": compat,
        "theme_id": thm.theme_id,
    }
    if write_report:
        rp = actual_out.with_suffix(".build_report.json")
        rp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        report["report_path"] = str(rp)
    return report


def build_hmi_from_symbolic_seed(
    seed_cmtp: str | Path,
    out_path: str | Path,
    *,
    max_tags_per_page: int = 8,
    max_pages: int = 2,
) -> dict[str, Any]:
    """直接基于任意含已导入符号表的 5 大符号型种子工程 (535/627/277/445/121)，安全生成 W20+ 监控页并做落盘回读校验。"""
    import subprocess
    from .plugins.weintek_ebpro import SUPEREBPRO_PY

    seed_p = Path(seed_cmtp).resolve()
    dst_p = Path(out_path).resolve()
    if not seed_p.is_file():
        raise FileNotFoundError(f"seed_cmtp 不存在: {seed_p}")

    seed_raw = seed_p.read_bytes()
    seed_sha256 = hashlib.sha256(seed_raw).hexdigest()
    seed_arch = read_weintek_archive(seed_p)
    seed_sc = seed_arch.get("scene") or {}
    devs = seed_sc.get("devices") or []
    sym_dev = next((d for d in devs if int(d.get("driver_id") or -1) in SYMBOLIC_DRIVER_IDS), None)
    if sym_dev is None:
        raise ValueError(f"SEED_NO_SYMBOLIC_DRIVER: {seed_p.name} 未检测到 5 大符号型驱动 (535/627/277/445/121)")

    driver_id = int(sym_dev["driver_id"])
    dev_label = str(sym_dev.get("name") or f"PLC_{driver_id}")
    cf = container.unpack_bytes(seed_raw)
    seed_layout = parse_project_layout(cf.stream, cf.info.archive_version)

    win_w = int(seed_layout.screen_w or 1024)
    win_h = int(seed_layout.screen_h or 600)
    for sw in seed_sc.get("windows") or []:
        if int(sw.get("id") or 0) == 10:
            bg_obj = next((o for o in (sw.get("objects") or []) if int(o.get("part_type") or 0) == 45), None)
            if bg_obj and int(bg_obj.get("w") or 0) >= 320 and int(bg_obj.get("h") or 0) >= 240:
                win_w, win_h = int(bg_obj["w"]), int(bg_obj["h"])
            break

    # 优先采集种子中已验证的标量符号（结合 W10 已绑地址 + 端口符号表）
    candidates: list[dict[str, Any]] = []
    seen_addr: set[str] = set()
    for w in seed_sc.get("windows") or []:
        for o in w.get("objects") or []:
            od = str(o.get("device") or "").strip()
            oa = str(o.get("address") or "").strip()
            if not oa or not od or od.lower() == "local hmi":
                continue
            if driver_id == 535 and (not oa.startswith("PLC.") or '"' in oa):
                continue
            k = _norm_tag(oa)
            if k in seen_addr:
                continue
            pt_i = int(o.get("part_type") or 0)
            if pt_i in (23, 25, 27):
                bk, dt = "bit", "BOOL"
            elif pt_i in (29, 26, 28):
                bk, dt = "number", "INT"
            elif pt_i in (31, 32):
                bk, dt = "string", "STRING"
            else:
                continue
            seen_addr.add(k)
            candidates.append({"tag": oa, "is_bit": bk == "bit", "bucket": bk, "data_type": dt})

    for st in seed_sc.get("symbolic_tags") or []:
        addr = str(st.get("ebpro_address") or st.get("name") or "").strip() if driver_id == 535 else str(st.get("name") or "").strip()
        if not addr or '"' in addr or "[" in addr:
            continue
        if driver_id == 535 and not addr.startswith("PLC."):
            continue
        # 过滤 277 内部数组符号（ab*/ai* 无下标）与 445/121 含特殊字符或结构体名
        if driver_id == 277:
            leaf = addr.rsplit(".", 1)[-1]
            if leaf.startswith(("ab", "ai", "ar", "as")):
                continue
            bk = "bit" if leaf.startswith(("b", "x", "is", "en")) else "number"
            dt = "BOOL" if bk == "bit" else ("REAL" if leaf.startswith(("r", "f")) else "INT")
        elif driver_id == 445:
            if not addr.startswith("VAR://"):
                continue
            if "Arr" in addr or "Struct" in addr:
                continue
            bk = "bit" if ("." in addr or any(x in addr.lower() for x in ("alarm", "flag", "bit", "en", "run"))) else "number"
            dt = "BOOL" if bk == "bit" else "DINT"
        elif driver_id == 121:
            s_dt = str(st.get("data_type") or "").strip().upper()
            if "[" in s_dt or s_dt in ("MESSAGE", "STRING", "") or any(addr.endswith(suf) for suf in (".DATA",)):
                continue
            if s_dt == "BOOL":
                bk, dt = "bit", "BOOL"
            elif s_dt in ("SINT", "INT", "DINT", "LINT", "USINT", "UINT", "UDINT", "WORD", "DWORD", "REAL"):
                bk, dt = "number", s_dt
            else:
                continue
        else:
            s_dt = str(st.get("data_type") or "").upper()
            if s_dt in ("BOOL", "BIT"):
                bk, dt = "bit", "BOOL"
            elif s_dt in ("INT", "UINT", "WORD", "DINT", "UDINT", "REAL"):
                bk, dt = "number", s_dt
            else:
                continue
        k = _norm_tag(addr)
        if k in seen_addr:
            continue
        seen_addr.add(k)
        candidates.append({"tag": addr, "is_bit": bk == "bit", "bucket": bk, "data_type": dt})

    if not candidates:
        raise ValueError(f"SEED_NO_SCALAR_SYMBOLS: {seed_p.name} 未提取到可用标量符号")

    per_page = max(1, min(int(max_tags_per_page), 6 if win_h <= 640 else 8))
    page_payloads: list[dict[str, Any]] = []
    created_slots: list[int] = []
    next_slot = 20
    for idx in range(0, min(len(candidates), per_page * max_pages), per_page):
        while next_slot in seed_layout.windows or next_slot in created_slots:
            next_slot += 1
        page_payloads.append(
            {
                "slot_id": next_slot,
                "title": f"WVS_SYM{driver_id}_P{len(created_slots) + 1}",
                "widgets": candidates[idx : idx + per_page],
            }
        )
        created_slots.append(next_slot)
        next_slot += 1

    dst_p = dst_p.with_suffix(seed_p.suffix.lower())
    worker_script = Path(__file__).resolve().parent / "weintek_codec" / "emtp_w20_worker.py"
    wproc = subprocess.run(
        [str(SUPEREBPRO_PY), str(worker_script)],
        input=json.dumps(
            {
                "seed_path": str(seed_p),
                "out_path": str(dst_p),
                "driver_id": driver_id,
                "brand_label": f"{dev_label} (did={driver_id})",
                "pages": page_payloads,
            },
            ensure_ascii=False,
        ),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    if wproc.returncode != 0:
        raise RuntimeError(f"emtp_w20_worker 失败: {(wproc.stderr or wproc.stdout).strip()[-800:]}")
    wmeta = json.loads(wproc.stdout.strip().splitlines()[-1])

    out_raw = dst_p.read_bytes()
    out_cf = container.unpack_bytes(out_raw)
    out_arch = read_weintek_archive(dst_p)
    out_sc = out_arch.get("scene") or {}
    out_wids = [int(w["id"]) for w in (out_sc.get("windows") or [])]
    new_widgets = [
        {"win": int(w["id"]), "device": o.get("device"), "address": o.get("address"), "part_type": o.get("part_type")}
        for w in (out_sc.get("windows") or [])
        if int(w["id"]) in (wmeta.get("created") or [])
        for o in (w.get("objects") or [])
        if str(o.get("device") or "").strip().lower() not in ("", "local hmi")
    ]
    # 当种子前置业务窗含自定义 JS/非标准尾导致 window_slots 截断后续窗号时，直接核验落盘明文流中 W20 标题与新控件标签串
    disk_stream_verified = False
    if not new_widgets and wmeta.get("created"):
        expected_title = f"WVS_SYM{driver_id}_P1".encode("utf-16-le")
        placed_tags = [str(w["tag"]) for pg in page_payloads for w in pg.get("widgets") or []]
        hits_in_stream = [t for t in placed_tags if t.encode("utf-16-le") in out_cf.stream]
        if expected_title in out_cf.stream and hits_in_stream:
            disk_stream_verified = True
            new_widgets = [
                {"win": int(wmeta["created"][0]), "device": dev_label, "address": t, "part_type": None}
                for t in hits_in_stream
            ]
    return {
        "ok": bool(wmeta.get("created")) and bool(new_widgets) and hashlib.sha256(out_raw).hexdigest() != seed_sha256,
        "output_path": str(dst_p),
        "file_bytes": len(out_raw),
        "driver_id": driver_id,
        "device_name": dev_label,
        "created_window_ids": wmeta.get("created") or [],
        "actual_window_ids": out_wids,
        "new_widget_count": len(new_widgets),
        "disk_stream_verified": disk_stream_verified,
        "sample_widgets": new_widgets[:6],
    }
