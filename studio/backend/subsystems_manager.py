# -*- coding: utf-8 -*-
"""P4-3：四大工程子系统导出管理器（只读复用 WeinviewEbpro ebpro_subsystems.py）。"""
from __future__ import annotations

import csv
import io
import json
import sys
from pathlib import Path
from typing import Any

from .ir_schema import detect_multilang_overflow, normalize_ir, resolve_project_languages
from .paths import ROOT, resolve_weinview_ebpro_root

WEINVIEW_EBPRO_ROOT = resolve_weinview_ebpro_root()


def _load_lbl_codec():
    if str(WEINVIEW_EBPRO_ROOT) not in sys.path:
        sys.path.insert(0, str(WEINVIEW_EBPRO_ROOT))
    from weinview_ebpro.core.ebpro_subsystems import parse_lbl_bytes, write_lbl_bytes
    return write_lbl_bytes, parse_lbl_bytes


def export_lbl_binary(
    ir: dict[str, Any],
    out_path: Path,
    *,
    languages: list[str] | None = None,
) -> dict[str, Any]:
    """将 IR subsystems.strings[]（动态 1~24 语种，映射 LW-9134 = 0..23）导出为原厂 .lbl 并回读校验。"""
    norm = normalize_ir(ir)
    langs = resolve_project_languages(norm, languages=languages)
    strings = norm.get("subsystems", {}).get("strings") or []
    entries: list[dict[str, Any]] = []
    for item in strings:
        key = str(item.get("key") or "").strip()
        if not key:
            continue
        states: list[str] = []
        for idx, lc in enumerate(langs):
            val = item.get(lc)
            if val is None and lc == "ko_KR":
                val = item.get("extra")
            if val is None and idx == 1:
                val = item.get("zh_CN")
            states.append(str(val or ""))
        entries.append({"name": key, "states": states})

    if not entries:
        t = str(norm["project"]["title"])
        entries = [{"name": "app_title", "states": [t if i < 2 else "" for i in range(len(langs))]}]

    write_lbl_bytes, parse_lbl_bytes = _load_lbl_codec()
    raw = write_lbl_bytes(entries)
    out_path = Path(out_path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(raw)

    parsed_back = parse_lbl_bytes(raw)
    back_count = len(parsed_back.get("entries") or parsed_back.get("labels") or [])
    return {
        "ok": len(raw) > 0 and back_count == len(entries),
        "path": str(out_path),
        "bytes": len(raw),
        "entry_count": len(entries),
        "readback_count": back_count,
        "languages": langs,
    }


def extract_labels_from_ir(
    raw_ir: dict[str, Any], *, scope: str = "all_windows", window_id: int | None = None
) -> dict[str, Any]:
    """扫描未绑定 String:// 的控件文字，自动收录入 4 语种标签库并回绑 label_key。"""
    import copy
    ir = normalize_ir(raw_ir)
    out_ir = copy.deepcopy(ir)
    strings = out_ir.setdefault("subsystems", {}).setdefault("strings", [])
    by_zh: dict[str, str] = {str(s.get("zh_CN") or ""): str(s.get("key") or "") for s in strings if s.get("zh_CN")}
    used_keys: set[str] = {str(s.get("key") or "") for s in strings}

    added = 0
    bound = 0
    wins = [w for w in out_ir["windows"] if w.get("window_group") != "system"]
    if scope == "current_window" and window_id is not None:
        wins = [w for w in wins if int(w["id"]) == int(window_id)]

    for win in wins:
        for w in win.get("widgets") or []:
            props = w.setdefault("props", {})
            if props.get("label_key"):
                continue
            txt_field = "text" if props.get("text") else ("label" if props.get("label") else "")
            if not txt_field:
                continue
            val = str(props.get(txt_field) or "").strip()
            if not val or not any("\u4e00" <= ch <= "\u9fff" for ch in val):
                continue
            if val in by_zh:
                key = by_zh[val]
            else:
                idx = len(used_keys) + 1
                key = f"str_{idx:03d}"
                while key in used_keys:
                    idx += 1
                    key = f"str_{idx:03d}"
                used_keys.add(key)
                by_zh[val] = key
                strings.append({"key": key, "zh_CN": val, "en_US": "", "ko_KR": "", "ja_JP": ""})
                added += 1
            props["label_key"] = f"String://{key}"
            bound += 1

    return {"ok": True, "added": added, "bound": bound, "total_keys": len(strings), "ir": out_ir}


def export_labels_csv_text(raw_ir: dict[str, Any], *, languages: list[str] | None = None) -> dict[str, Any]:
    """导出动态 1~24 语种标签库 CSV 文本（UTF-8 无 BOM）。"""
    norm = normalize_ir(raw_ir)
    langs = resolve_project_languages(norm, languages=languages)
    strings = norm.get("subsystems", {}).get("strings") or []
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["key", *langs])
    for s in strings:
        writer.writerow([s.get("key", ""), *[s.get(lc, "") for lc in langs]])
    text = buf.getvalue()
    return {"ok": True, "csv_text": text, "row_count": len(strings), "languages": langs, "bytes": len(text.encode("utf-8"))}


def import_labels_csv_text(raw_ir: dict[str, Any], csv_text: str) -> dict[str, Any]:
    """回导动态 1~24 语种标签库 CSV 并合并写回 IR subsystems.strings[]（超 24 语种报错拦截）。"""
    import copy
    ir = normalize_ir(raw_ir)
    out_ir = copy.deepcopy(ir)
    sub = out_ir.setdefault("subsystems", {})
    strings = sub.setdefault("strings", [])
    by_key: dict[str, dict[str, Any]] = {str(s.get("key") or ""): s for s in strings if s.get("key")}
    reader = csv.DictReader((csv_text or "").lstrip("\ufeff").splitlines())
    csv_langs = [c.strip() for c in (reader.fieldnames or []) if c and c.strip() != "key"]
    langs = resolve_project_languages(out_ir, languages=csv_langs or None)
    sub["languages"] = langs
    updated = 0
    added = 0
    for row in reader:
        key = str(row.get("key") or "").strip()
        if not key:
            continue
        item: dict[str, Any] = {"key": key}
        for lc in langs:
            item[lc] = str(row.get(lc) or "").strip()
        if key in by_key:
            for lc in langs:
                if item[lc]:
                    by_key[key][lc] = item[lc]
            updated += 1
        else:
            strings.append(item)
            by_key[key] = item
            added += 1
    return {"ok": True, "added": added, "updated": updated, "total_keys": len(strings), "languages": langs, "ir": out_ir}


def auto_fit_label_overflow(
    raw_ir: dict[str, Any],
    *,
    min_font_size: int = 10,
    languages: list[str] | None = None,
) -> dict[str, Any]:
    """爆框一键缩字适配：自动缩小动态 1~24 语种超框控件字号（下限 min_font_size=10pt）。"""
    import copy
    ir = normalize_ir(raw_ir)
    out_ir = copy.deepcopy(ir)
    overflows = detect_multilang_overflow(out_ir, languages=languages)
    win_map = {int(w["id"]): w for w in out_ir["windows"]}
    adjusted: list[dict[str, Any]] = []
    seen: set[tuple[int, str]] = set()
    for ov in overflows:
        wid = int(ov["window_id"])
        cid = str(ov["widget_id"])
        if (wid, cid) in seen:
            continue
        seen.add((wid, cid))
        win = win_map.get(wid)
        if not win:
            continue
        w = next((x for x in (win.get("widgets") or []) if str(x.get("id")) == cid), None)
        if not w:
            continue
        props = w.setdefault("props", {})
        cur_fs = int(props.get("font_size", 15))
        bw = max(1, int(ov["box_width"]))
        est_w = max(1.0, float(ov["estimated_width"]))
        # 计算所有超框项中最严格的目标字号
        ratios = [bw / max(1.0, float(x["estimated_width"])) for x in overflows if int(x["window_id"]) == wid and str(x["widget_id"]) == cid]
        ratio = min(ratios) if ratios else (bw / est_w)
        new_fs = max(int(min_font_size), min(cur_fs - 1 if cur_fs > min_font_size else cur_fs, int(cur_fs * max(0.45, ratio))))
        if new_fs != cur_fs:
            props["font_size"] = new_fs
            adjusted.append({"window_id": wid, "widget_id": cid, "old_font_size": cur_fs, "new_font_size": new_fs})
    return {
        "ok": True,
        "overflow_count_before": len(overflows),
        "adjusted_count": len(adjusted),
        "adjusted": adjusted,
        "ir": out_ir,
    }


def auto_populate_subsystems(raw_ir: dict[str, Any]) -> dict[str, Any]:
    """P6.5-2：扫描画布趋势/历史/报警类控件绑定地址，一键自动补建资料取样库与报警库。"""
    import copy
    import re
    ir = normalize_ir(raw_ir)
    out_ir = copy.deepcopy(ir)
    sub = out_ir.setdefault("subsystems", {})
    sampling = sub.setdefault("sampling", [])
    alarms = sub.setdefault("alarms", [])

    existing_smp_addrs = {str(s.get("address") or "").upper() for s in sampling}
    existing_alm_addrs = {str(a.get("address") or "").upper() for a in alarms}
    added_sampling: list[dict[str, Any]] = []
    added_alarms: list[dict[str, Any]] = []

    def _norm_local_addr(raw_addr: str, default: str) -> str:
        s = str(raw_addr or "").replace("-", "").strip().upper()
        if re.fullmatch(r"L[WB][0-9]{1,5}", s):
            return s
        return default

    has_datalog_widget = False
    has_alarm_widget = False
    for win in out_ir["windows"]:
        if win.get("window_group") == "system":
            continue
        for w in win.get("widgets") or []:
            k = str(w.get("kind") or "")
            props = w.get("props") or {}
            title = str(props.get("title") or props.get("label") or props.get("text") or w.get("id") or k)[:24]
            if k in ("trend_display", "trend_card", "history_data_display"):
                has_datalog_widget = True
                addr = _norm_local_addr(str(w.get("address") or ""), "LW100")
                if not addr.startswith("LW"):
                    addr = "LW100"
                if addr not in existing_smp_addrs:
                    item = {
                        "id": f"smp_auto_{len(sampling) + 1}",
                        "name": f"采样_{title}"[:40],
                        "address": addr,
                        "interval_sec": 1,
                        "interval_ms": 1000,
                        "trigger_mode": "periodic",
                        "keep_days": 30,
                        "channels": [{"name": "CH1", "type": "float32", "address": addr}],
                    }
                    sampling.append(item)
                    existing_smp_addrs.add(addr)
                    added_sampling.append(item)
            elif k in ("alarm_display", "event_display"):
                has_alarm_widget = True
                raw_a = str(w.get("address") or "").strip()
                if raw_a:
                    addr = _norm_local_addr(raw_a, "LB200")
                    if addr not in existing_alm_addrs:
                        is_bit = addr.startswith("LB")
                        item = (
                            {
                                "id": f"alm_auto_{len(alarms) + 1}",
                                "kind": "bit",
                                "address": addr,
                                "level": "critical",
                                "message": f"{title[:8]}报警",
                            }
                            if is_bit
                            else {
                                "id": f"alm_auto_{len(alarms) + 1}",
                                "kind": "word",
                                "address": addr,
                                "level": "warning",
                                "condition": "gt",
                                "threshold": 80,
                                "message": f"{title[:8]}超限",
                            }
                        )
                        alarms.append(item)
                        existing_alm_addrs.add(addr)
                        added_alarms.append(item)

    if has_datalog_widget and not sampling:
        item = {
            "id": "smp_auto_1",
            "name": "自动补建_过程曲线采样",
            "address": "LW100",
            "interval_sec": 1,
            "interval_ms": 1000,
            "trigger_mode": "periodic",
            "keep_days": 30,
            "channels": [{"name": "Value", "type": "float32", "address": "LW100"}],
        }
        sampling.append(item)
        added_sampling.append(item)

    if has_alarm_widget and not alarms:
        item = {
            "id": "alm_auto_1",
            "kind": "bit",
            "address": "LB200",
            "level": "critical",
            "message": "设备故障报警",
        }
        alarms.append(item)
        added_alarms.append(item)

    return {
        "ok": True,
        "added_sampling_count": len(added_sampling),
        "added_alarms_count": len(added_alarms),
        "added_sampling": added_sampling,
        "added_alarms": added_alarms,
        "total_sampling": len(sampling),
        "total_alarms": len(alarms),
        "ir": out_ir,
    }


def export_sampling_csv(ir: dict[str, Any], out_path: Path) -> dict[str, Any]:
    """导出资料取样配置 CSV（UTF-8 无 BOM）。"""
    norm = normalize_ir(ir)
    groups = norm.get("subsystems", {}).get("sampling") or []
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["group_id", "name", "trigger_mode", "interval_ms", "keep_days", "channel_address", "unit"])
    row_count = 0
    for g in groups:
        chans = g.get("channels") or [{"address": g.get("address", ""), "unit": ""}]
        for ch in chans:
            writer.writerow(
                [
                    g.get("id", ""),
                    g.get("name", ""),
                    g.get("trigger_mode", "periodic"),
                    g.get("interval_ms", 1000),
                    g.get("keep_days", 30),
                    ch.get("address", ""),
                    ch.get("unit", ""),
                ]
            )
            row_count += 1
    out_path = Path(out_path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    data = buf.getvalue().encode("utf-8")
    out_path.write_bytes(data)
    return {"ok": True, "path": str(out_path), "bytes": len(data), "row_count": row_count}


MACRO_TEMPLATES: list[dict[str, str]] = [
    {
        "id": "tpl_init",
        "name": "开机初始化",
        "trigger": "startup",
        "code": "macro_command main()\nshort init_val = 0\nSetData(init_val, \"Local HMI\", LW, 100, 1)\nSetData(init_val, \"Local HMI\", LW, 102, 1)\nend macro_command",
    },
    {
        "id": "tpl_lang",
        "name": "双语切换 LB-500 -> LW-9134",
        "trigger": "periodic",
        "code": "macro_command main()\nbool sw = false\nshort lang = 0\nGetData(sw, \"Local HMI\", LB, 500, 1)\nif sw == true then\n  lang = 1\nend if\nSetData(lang, \"Local HMI\", LW, 9134, 1)\nend macro_command",
    },
    {
        "id": "tpl_buzzer",
        "name": "报警蜂鸣输出",
        "trigger": "periodic",
        "code": "macro_command main()\nbool alm = false\nGetData(alm, \"Local HMI\", LB, 200, 1)\nSetData(alm, \"Local HMI\", LB, 9019, 1)\nend macro_command",
    },
    {
        "id": "tpl_reset",
        "name": "班产清零",
        "trigger": "manual",
        "code": "macro_command main()\nshort zero = 0\nSetData(zero, \"Local HMI\", LW, 104, 1)\nSetData(zero, \"Local HMI\", LW, 162, 1)\nend macro_command",
    },
]


def validate_macro_code(code: str) -> dict[str, Any]:
    """只读复用 WeinviewEbpro macro_engine.lint_ebpro_macro 做静态语法校验。"""
    if str(WEINVIEW_EBPRO_ROOT) not in sys.path:
        sys.path.insert(0, str(WEINVIEW_EBPRO_ROOT))
    from weinview_ebpro.core.macro_engine import lint_ebpro_macro
    return lint_ebpro_macro(str(code or ""))


def export_recipes_csv(ir: dict[str, Any], out_path: Path) -> dict[str, Any]:
    """导出配方 CSV（UTF-8 无 BOM）。"""
    norm = normalize_ir(ir)
    recipes = norm.get("subsystems", {}).get("recipes") or []
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["recipe_id", "recipe_name", "row_index", "values_json"])
    row_count = 0
    for rec in recipes:
        for idx, row in enumerate(rec.get("rows") or []):
            writer.writerow([rec.get("id", ""), rec.get("name", ""), idx, json.dumps(row, ensure_ascii=False)])
            row_count += 1
    out_path = Path(out_path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    data = buf.getvalue().encode("utf-8")
    out_path.write_bytes(data)
    return {"ok": True, "path": str(out_path), "bytes": len(data), "row_count": row_count}


def export_all_subsystems(ir: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    """一键导出 .lbl 多语言文本库、取样 CSV、报警 JSON、配方 CSV 与宏清单。"""
    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    lbl_res = export_lbl_binary(ir, out_dir / "labels.lbl")
    smp_res = export_sampling_csv(ir, out_dir / "sampling_config.csv")
    rcp_res = export_recipes_csv(ir, out_dir / "recipes_config.csv")

    alarms = ir.get("subsystems", {}).get("alarms") or []
    alm_path = out_dir / "alarms_config.json"
    alm_data = json.dumps({"count": len(alarms), "alarms": alarms}, ensure_ascii=False, indent=2).encode("utf-8")
    alm_path.write_bytes(alm_data)

    macros = ir.get("subsystems", {}).get("macros") or []
    mac_path = out_dir / "macros_manifest.json"
    mac_data = json.dumps({"count": len(macros), "macros": macros}, ensure_ascii=False, indent=2).encode("utf-8")
    mac_path.write_bytes(mac_data)

    return {
        "ok": bool(lbl_res["ok"] and smp_res["ok"] and rcp_res["ok"]),
        "lbl": lbl_res,
        "sampling_csv": smp_res,
        "recipes_csv": rcp_res,
        "alarms_json": {"ok": True, "path": str(alm_path), "bytes": len(alm_data), "count": len(alarms)},
        "macros_json": {"ok": True, "path": str(mac_path), "bytes": len(mac_data), "count": len(macros)},
    }


def audit_operation_log_label_refs(ir: dict[str, Any]) -> dict[str, Any]:
    """P7G1-2：IR 操作记录 ↔ 4 语种文本库一致性校验。

    实证备注：全量只读扫描 demo/ 下 7 套官方 .cmtp（含 HmiTest.cmtp）确认
    COperationLog / operation_log 启用对照样本均为 0，遵循红线不盲猜二进制偏移，
    在此对 IR 层的操作记录引用与文本库键名执行静态一致性体检。
    """
    norm = normalize_ir(ir)
    sub = norm.get("subsystems") or {}
    strings = sub.get("strings") or []
    known_keys: set[str] = set()
    for row in strings:
        k = str(row.get("key") or row.get("name") or "").strip()
        if k:
            known_keys.add(k)

    op_logs = list(sub.get("operation_logs") or [])
    checked: list[dict[str, Any]] = []
    missing_refs: list[dict[str, Any]] = []

    def _check_ref(source_kind: str, source_id: str, raw_key: str) -> None:
        key = str(raw_key or "").strip()
        if not key:
            return
        clean = key[9:] if key.startswith("String://") else key
        exists = clean in known_keys
        entry = {"source": source_kind, "id": source_id, "label_key": clean, "exists": exists}
        checked.append(entry)
        if not exists:
            missing_refs.append(entry)

    for idx, op in enumerate(op_logs):
        _check_ref("operation_log", str(op.get("id") or f"op_{idx + 1}"), op.get("label_key") or op.get("action_label") or "")

    for win in norm.get("windows") or []:
        if win.get("window_group") == "system":
            continue
        wid = win.get("id")
        for wg in win.get("widgets") or []:
            props = wg.get("props") if isinstance(wg.get("props"), dict) else {}
            if props.get("label_key"):
                _check_ref("widget_label", f"W{wid}:{wg.get('id')}", props.get("label_key"))
            if props.get("op_log_label_key"):
                _check_ref("widget_op_log", f"W{wid}:{wg.get('id')}", props.get("op_log_label_key"))

    return {
        "ok": len(missing_refs) == 0,
        "binary_oplog_sample_status": "missing_enabled_sample_in_7_demos",
        "known_label_count": len(known_keys),
        "checked_ref_count": len(checked),
        "missing_ref_count": len(missing_refs),
        "missing_refs": missing_refs,
        "checked": checked,
    }


def export_labels_ebpro_csv(ir: dict[str, Any], out_path: Path, *, max_states: int = 2, num_langs: int = 4) -> dict[str, Any]:
    """P7G15-2：按 EBPro 官方 文字库.xls 多状态×多语种列结构导出 CSV。

    实证表头（来源 experiments/samples/oplog_ab_pair/文字库.xls）：
      标签名称 | Language 1, 状态 0 | Language 2, 状态 0 | ... | Language N, 状态 S
    """
    norm = normalize_ir(ir)
    strings = norm.get("subsystems", {}).get("strings") or []
    lang_keys = ("zh_CN", "en_US", "ko_KR", "ja_JP")[:num_langs]
    header = ["标签名称"]
    for st in range(max_states):
        for li in range(num_langs):
            header.append(f"Language {li + 1}, 状态 {st}")

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(header)
    for row in strings:
        key = str(row.get("key") or row.get("name") or "").strip()
        if not key:
            continue
        states_dict = row.get("states") if isinstance(row.get("states"), dict) else None
        out_row = [key]
        for st in range(max_states):
            for lk in lang_keys:
                if states_dict and isinstance(states_dict.get(lk), list):
                    arr = states_dict[lk]
                    out_row.append(str(arr[st]) if st < len(arr) else "")
                else:
                    out_row.append(str(row.get(lk) or "") if st == 0 else "")
        writer.writerow(out_row)
    data = buf.getvalue().encode("utf-8-sig")
    out_path = Path(out_path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(data)
    return {"ok": True, "path": str(out_path), "bytes": len(data), "row_count": len(strings), "header": header}


def inspect_ebpro_xls_structure(xls_path: Path) -> dict[str, Any]:
    """只读校验 EBPro 导出的 BIFF8 文字库.xls（零第三方依赖检测特征与语种×状态表头）。"""
    import re as _re
    raw = Path(xls_path).read_bytes()
    is_ole2 = raw[:8] == bytes.fromhex("d0cf11e0a1b11ae1")
    cols_set: set[str] = set()
    keys_set: set[str] = set()
    for shift in (0, 1):
        txt = raw[shift:].decode("utf-16le", errors="ignore")
        cols_set.update(_re.findall(r"Language\s+\d+,\s*状态\s+\d+", txt))
        keys_set.update(_re.findall(r"lbl_[A-Za-z0-9_]+", txt))
    cols_found = sorted(cols_set)
    lbl_keys = sorted(keys_set)
    return {
        "ok": is_ole2 and len(cols_found) > 0,
        "bytes": len(raw),
        "is_ole2_biff8": is_ole2,
        "column_count": len(cols_found),
        "sample_columns": cols_found[:8],
        "label_keys_count": len(lbl_keys),
        "sample_keys": lbl_keys[:6],
    }
