# -*- coding: utf-8 -*-
"""统一工控体检引擎（V2-Phase2.5）。

收口 hmi_doctor.py + race_detector.py + safety_audit.py 为单一入口：
  1. 入口前双向归一化 objects <-> widgets，彻底消除 whmi/2 (.cmtp) 与 whmi/3 IR 互相漏扫；
  2. 保留各子引擎真实错误码（hmi_doctor.category / safety_audit.rule / faq_rules.rule_id）；
  3. 消除重复调用 audit_project_races()；
  4. 综合全部硬缺陷重算健康分与评级，存在任何 critical/error 硬缺陷时严禁评为 A 级。
"""
from __future__ import annotations

import copy
from typing import Any

from .hmi_doctor import diagnose_project
from .model_capability import check_feature_compatibility, get_model_capabilities
from .safety_audit import run_safety_audit

_OBJ_TO_WIDGET_KIND: dict[str, str] = {
    "bitSwitch": "bit_switch",
    "wordSwitch": "word_set",
    "input": "numeric_input",
    "asciiInput": "ascii_input",
    "asciiDisplay": "ascii_display",
    "lamp": "bit_lamp",
    "wordLamp": "word_lamp",
    "number": "numeric_display",
    "text": "text",
    "button": "navigation",
    "functionKey": "navigation",
    "comboButton": "navigation",
    "alarmDisplay": "alarm_display",
    "alarmBar": "alarm_bar",
    "eventDisplay": "event_display",
    "trendDisplay": "trend_display",
    "historyDisplay": "history_data_display",
    "recipeView": "recipe_view",
    "operationLogView": "operation_log_view",
    "jsObject": "js_object",
    "optionList": "option_list",
}

_WIDGET_TO_OBJ_KIND: dict[str, str] = {
    "bit_switch": "bitSwitch",
    "word_set": "wordSwitch",
    "numeric_input": "input",
    "ascii_input": "input",
    "bit_lamp": "lamp",
    "word_lamp": "wordLamp",
    "numeric_display": "number",
    "text": "text",
    "navigation": "functionKey",
    "alarm_display": "alarmDisplay",
    "alarm_bar": "alarmBar",
    "operation_log_view": "operationLogView",
    "js_object": "jsObject",
}

_RACE_CODES = {"MULTI_WRITER_CONFLICT", "ASYNC_VISIBILITY_RACE", "ADDR_WIDTH_OR_ZERO_TRAP"}


def _normalize_ir_for_doctor(raw_ir: dict[str, Any]) -> tuple[dict[str, Any], int]:
    """双向归一化窗口中的 objects <-> widgets，使 hmi_doctor / race_detector / safety_audit 零漏扫。"""
    ir = copy.deepcopy(raw_ir or {})
    sub = ir.setdefault("subsystems", {})
    if "operation_log" not in sub and "operation_log_enabled" in ir:
        sub["operation_log"] = {"enabled": bool(ir.get("operation_log_enabled"))}
    if not sub.get("devices") and ir.get("devices"):
        sub["devices"] = list(ir.get("devices") or [])
    if not ir.get("devices") and sub.get("devices"):
        ir["devices"] = list(sub.get("devices") or [])
    if not sub.get("macros") and ir.get("macros"):
        sub["macros"] = list(ir.get("macros") or [])
    if not sub.get("strings") and ir.get("strings"):
        sub["strings"] = list(ir.get("strings") or [])

    scanned_controls = 0
    for win in ir.get("windows") or []:
        if not isinstance(win, dict) or win.get("window_group") == "system":
            continue
        objs = win.get("objects")
        wgs = win.get("widgets")

        if objs and not wgs:
            synthesized_wgs: list[dict[str, Any]] = []
            for o in objs:
                if not isinstance(o, dict) or o.get("hidden") or o.get("part_type") == 45:
                    continue
                raw_kind = str(o.get("kind") or "")
                mapped_kind = _OBJ_TO_WIDGET_KIND.get(raw_kind, raw_kind)
                if isinstance(o.get("rect"), list) and len(o["rect"]) == 4:
                    rect = [int(v) for v in o["rect"]]
                else:
                    x = int(o.get("x") or 0)
                    y = int(o.get("y") or 0)
                    w = int(o.get("w") or 0)
                    h = int(o.get("h") or 0)
                    rect = [x, y, x + w, y + h]
                addr = str((o.get("binding") or {}).get("address") or o.get("address") or "").strip()
                dev = str(o.get("device") or (o.get("binding") or {}).get("device") or (o.get("props") or {}).get("device") or "").strip()
                txt = str(o.get("text") or o.get("label") or "").strip()
                props = dict(o.get("props") or {})
                if dev and not props.get("device"):
                    props["device"] = dev
                if txt and not props.get("text"):
                    props["text"] = txt
                if txt and not props.get("label"):
                    props["label"] = txt
                if o.get("font_size") and "font_size" not in props:
                    props["font_size"] = o["font_size"]
                if o.get("label_key") and not props.get("label_key"):
                    props["label_key"] = o["label_key"]
                if o.get("use_label_lib") and "use_label_lib" not in props:
                    props["use_label_lib"] = bool(o["use_label_lib"])
                synthesized_wgs.append(
                    {
                        "id": str(o.get("id") or ""),
                        "kind": mapped_kind,
                        "rect": rect,
                        "device": dev,
                        "address": addr,
                        "binding": ({"device": dev, "address": addr} if dev else {"address": addr}) if addr else {},
                        "props": props,
                    }
                )
            win["widgets"] = synthesized_wgs
            scanned_controls += len(synthesized_wgs)
        elif wgs and not objs:
            synthesized_objs: list[dict[str, Any]] = []
            for wg in wgs:
                if not isinstance(wg, dict):
                    continue
                raw_kind = str(wg.get("kind") or "")
                mapped_kind = _WIDGET_TO_OBJ_KIND.get(raw_kind, raw_kind)
                addr = str(wg.get("address") or (wg.get("binding") or {}).get("address") or "").strip()
                props = wg.get("props") or {}
                txt = str(props.get("label") or props.get("text") or props.get("off_text") or "").strip()
                rect = wg.get("rect") if isinstance(wg.get("rect"), list) and len(wg["rect"]) == 4 else [0, 0, 0, 0]
                synthesized_objs.append(
                    {
                        "id": str(wg.get("id") or ""),
                        "kind": mapped_kind,
                        "address": addr,
                        "text": txt,
                        "x": int(rect[0]),
                        "y": int(rect[1]),
                        "w": max(0, int(rect[2]) - int(rect[0])),
                        "h": max(0, int(rect[3]) - int(rect[1])),
                        "hidden": False,
                    }
                )
            win["objects"] = synthesized_objs
            scanned_controls += len(wgs)
        elif wgs:
            scanned_controls += len(wgs)

    return ir, scanned_controls


def _run_phase3a_gates(
    norm_ir: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """V2-Phase3A 新增门禁：114 机型能力越界、空壳一致性闸门、工程体积容量红线。"""
    defects: list[dict[str, Any]] = []
    advisories: list[dict[str, Any]] = []

    sub = norm_ir.get("subsystems") or {}
    meta = norm_ir.get("meta") or {}
    model_ref = (
        norm_ir.get("model_id")
        or meta.get("model_id")
        or norm_ir.get("model")
        or meta.get("model")
        or norm_ir.get("model_name")
    )

    # 收集工程实际使用的能力与空壳控件
    used_features: set[str] = set()
    for f in norm_ir.get("features") or meta.get("features") or []:
        if isinstance(f, str) and f.strip():
            used_features.add(f.strip().lower())

    has_op_log_cfg = bool(
        (sub.get("operation_log") or {}).get("enabled")
        or norm_ir.get("operation_log_enabled")
    )
    has_recipes = bool(sub.get("recipes") or norm_ir.get("recipes"))
    has_datalogs = bool(sub.get("datalogs") or norm_ir.get("datalogs"))
    has_alarms = bool(sub.get("alarms") or norm_ir.get("alarms"))

    if any(
        isinstance(d, dict) and (int(d.get("driver_id") or 0) == 277 or "codesys" in str(d.get("name") or "").lower())
        for d in (sub.get("devices") or [])
    ):
        used_features.add("codesys")

    op_log_widgets: list[tuple[Any, str]] = []
    recipe_widgets: list[tuple[Any, str]] = []
    datalog_widgets: list[tuple[Any, str]] = []
    alarm_widgets: list[tuple[Any, str]] = []

    _KIND_TO_FEATURE = {
        "js_object": "js_object",
        "jsobject": "js_object",
        "action_trigger": "action_trigger",
        "actiontrigger": "action_trigger",
        "event_gantt": "event_gantt",
        "plc_web_browser": "plc_web_browser",
        "webview": "webview",
        "pdf_viewer": "pdf_viewer",
        "media_player": "media_player",
        "vnc_viewer": "vnc_viewer",
        "file_browser": "file_browser",
        "picture_viewer": "picture_viewer",
    }

    for win in norm_ir.get("windows") or []:
        if not isinstance(win, dict) or win.get("window_group") == "system":
            continue
        wid = win.get("id")
        for wg in win.get("widgets") or []:
            if not isinstance(wg, dict):
                continue
            oid = str(wg.get("id") or "")
            kind_l = str(wg.get("kind") or "").strip().lower()
            pt = wg.get("part_type")
            if kind_l in _KIND_TO_FEATURE:
                used_features.add(_KIND_TO_FEATURE[kind_l])
            dtype_l = str(wg.get("data_type") or (wg.get("binding") or {}).get("data_type") or "").lower()
            if any(k in dtype_l for k in ("int64", "uint64", "double", "64-bit", "64bit")):
                used_features.add("data_64bit")

            if pt == 69 or kind_l in ("operation_log_view", "operationlogview"):
                op_log_widgets.append((wid, oid))
                used_features.add("operation_log")
            elif pt == 67 or kind_l in ("recipe_view", "recipeview"):
                recipe_widgets.append((wid, oid))
                used_features.add("recipes")
            elif pt in (41, 57) or kind_l in ("trend_display", "trenddisplay", "history_data_display", "historydisplay"):
                datalog_widgets.append((wid, oid))
            elif kind_l in ("alarm_display", "alarmdisplay", "event_display", "eventdisplay"):
                alarm_widgets.append((wid, oid))

    # 同时扫描原始 objects 的 part_type（防止合并去重时遗漏）
    for win in norm_ir.get("windows") or []:
        if not isinstance(win, dict) or win.get("window_group") == "system":
            continue
        wid = win.get("id")
        for obj in win.get("objects") or []:
            if not isinstance(obj, dict) or obj.get("hidden"):
                continue
            oid = str(obj.get("id") or "")
            pt = obj.get("part_type")
            if pt == 69 and (wid, oid) not in op_log_widgets:
                op_log_widgets.append((wid, oid))
                used_features.add("operation_log")
            elif pt == 67 and (wid, oid) not in recipe_widgets:
                recipe_widgets.append((wid, oid))
                used_features.add("recipes")
            elif pt in (41, 57) and (wid, oid) not in datalog_widgets:
                datalog_widgets.append((wid, oid))

    # 1. 空壳一致性闸门
    if op_log_widgets and not has_op_log_cfg:
        wid, oid = op_log_widgets[0]
        defects.append({
            "source": "doctor_service",
            "severity": "error",
            "code": "EMPTY_SHELL_OPERATION_LOG",
            "title": "操作记录视图(pt=69) 未启用 operation_log 配置",
            "detail": f"共 {len(op_log_widgets)} 个操作记录视图控件，但 subsystems.operation_log.enabled 为 False。",
            "winId": wid,
            "objId": oid,
            "address": "",
        })
    if recipe_widgets and not has_recipes:
        wid, oid = recipe_widgets[0]
        defects.append({
            "source": "doctor_service",
            "severity": "error",
            "code": "EMPTY_SHELL_RECIPE_VIEW",
            "title": "配方检视(pt=67) 未绑定 recipes 配方数据",
            "detail": f"共 {len(recipe_widgets)} 个配方检视控件，但 subsystems.recipes 为空。",
            "winId": wid,
            "objId": oid,
            "address": "",
        })
    if datalog_widgets and not has_datalogs:
        wid, oid = datalog_widgets[0]
        defects.append({
            "source": "doctor_service",
            "severity": "error",
            "code": "EMPTY_SHELL_DATALOG_VIEW",
            "title": "趋势/历史数据显示(pt=41/57) 未配置 datalogs 资料取样",
            "detail": f"共 {len(datalog_widgets)} 个趋势/历史控件，但 subsystems.datalogs 为空。",
            "winId": wid,
            "objId": oid,
            "address": "",
        })
    if alarm_widgets and not has_alarms:
        wid, oid = alarm_widgets[0]
        defects.append({
            "source": "doctor_service",
            "severity": "error",
            "code": "EMPTY_SHELL_ALARM_VIEW",
            "title": "报警/事件显示控件未配置 alarms 报警条目",
            "detail": f"共 {len(alarm_widgets)} 个报警/事件控件，但 subsystems.alarms 为空。",
            "winId": wid,
            "objId": oid,
            "address": "",
        })

    # 2. 114 机型能力越界 + 3. 工程体积容量红线
    if model_ref is not None and str(model_ref).strip() != "":
        try:
            cap = get_model_capabilities(model_ref)
            rt_targets = tuple(norm_ir.get("runtime_targets") or meta.get("runtime_targets") or ("hmi",))
            if used_features or len(rt_targets) > 1 or rt_targets != ("hmi",):
                compat = check_feature_compatibility(
                    cap["model_id"], sorted(used_features), runtime_targets=rt_targets
                )
                for err in compat.get("errors") or []:
                    defects.append({
                        "source": "model_capability",
                        "severity": "error",
                        "code": str(err.get("code") or "CAPABILITY_ERROR"),
                        "title": str(err.get("message") or ""),
                        "detail": f"降级建议：{err.get('fallback', '')}",
                        "winId": None,
                        "objId": "",
                        "address": "",
                    })
                for wrn in compat.get("warnings") or []:
                    advisories.append({
                        "source": "model_capability",
                        "severity": "warn",
                        "code": str(wrn.get("code") or "CAPABILITY_WARN"),
                        "title": str(wrn.get("message") or ""),
                        "detail": "",
                        "winId": None,
                        "objId": "",
                        "address": "",
                    })

            size_mb: float | None = None
            raw_mb = norm_ir.get("project_size_mb") if norm_ir.get("project_size_mb") is not None else meta.get("project_size_mb")
            raw_bytes = norm_ir.get("project_size_bytes") if norm_ir.get("project_size_bytes") is not None else meta.get("project_size_bytes")
            if raw_mb is not None:
                size_mb = float(raw_mb)
            elif raw_bytes is not None:
                size_mb = float(raw_bytes) / (1024.0 * 1024.0)

            max_mb = float(cap.get("max_project_mb") or 64.0)
            if size_mb is not None and max_mb > 0:
                ratio = size_mb / max_mb
                if ratio > 1.0:
                    defects.append({
                        "source": "model_capability",
                        "severity": "error",
                        "code": "PROJECT_SIZE_OVER_LIMIT",
                        "title": f"工程体积超限：{size_mb:.2f} MB > {max_mb:.1f} MB ({cap['ebpro_name']})",
                        "detail": "请压缩图库/清理冗余窗口或升级至更大容量机型（64 MB）。",
                        "winId": None,
                        "objId": "",
                        "address": "",
                    })
                elif ratio >= 0.85:
                    advisories.append({
                        "source": "model_capability",
                        "severity": "warn",
                        "code": "PROJECT_SIZE_NEAR_LIMIT",
                        "title": f"工程体积逼近上限：{size_mb:.2f} MB / {max_mb:.1f} MB ({ratio * 100:.1f}%)",
                        "detail": "已达 85% 容量红线，建议预留扩展余量并清理无用图片。",
                        "winId": None,
                        "objId": "",
                        "address": "",
                    })
        except KeyError:
            pass

    # 4. 多语言非 OS 内置语系字库下载预警（202508 手册 15.5.5 完整字体文件下载）
    try:
        from .ir_schema import NON_BUILTIN_FONT_LANGUAGES, resolve_project_languages

        proj_langs = resolve_project_languages(norm_ir)
        ext_font_langs = [lc for lc in proj_langs if lc in NON_BUILTIN_FONT_LANGUAGES]
        if ext_font_langs:
            advisories.append({
                "source": "doctor_service",
                "severity": "warn",
                "code": "FULL_FONT_DOWNLOAD_REQUIRED",
                "title": f"检测到非 OS 默认内置语系：{', '.join(ext_font_langs)}",
                "detail": "依据 202508 手册 15.5.5，请勾选「完整字体文件下载」以免现场显示方块乱码，并留意目标机型 22.5 / 64 MB 容量红线。",
                "winId": None,
                "objId": "",
                "address": "",
            })
    except ValueError as exc:
        defects.append({
            "source": "doctor_service",
            "severity": "error",
            "code": "LANGUAGE_LIMIT_EXCEEDED",
            "title": str(exc),
            "detail": "请精简多语言列表至 24 语种以内（LW-9134 = 0..23）。",
            "winId": None,
            "objId": "",
            "address": "",
        })

    return defects, advisories


def run_unified_doctor(ir: dict[str, Any]) -> dict[str, Any]:
    """执行统一体检并返回分层结果（defects / advisories / race / safety / 真实评分）。"""
    norm_ir, scanned_widget_count = _normalize_ir_for_doctor(ir)

    # diagnose_project 内部已执行一次 audit_project_races，无需重复调用
    doc_res = diagnose_project(norm_ir)
    safety_res = run_safety_audit(norm_ir)

    defects: list[dict[str, Any]] = []
    advisories: list[dict[str, Any]] = []
    race_issues: list[dict[str, Any]] = []

    for it in doc_res.get("issues") or []:
        code = str(it.get("category") or it.get("code") or "DOC_ISSUE")
        sev = str(it.get("severity") or "warn").lower()
        is_race = code in _RACE_CODES
        entry = {
            "source": "race_detector" if is_race else "hmi_doctor",
            "severity": sev,
            "code": code,
            "title": str(it.get("title") or ""),
            "detail": str(it.get("detail") or ""),
            "winId": it.get("window_id"),
            "objId": it.get("widget_id") or "",
            "address": str(it.get("address") or ""),
        }
        if is_race:
            race_issues.append(entry)
        if sev in ("error", "critical"):
            defects.append(entry)
        else:
            advisories.append(entry)

    for fh in doc_res.get("faq_hits") or []:
        sev = str(fh.get("severity") or "info").lower()
        entry = {
            "source": "faq_rules",
            "severity": sev,
            "code": str(fh.get("rule_id") or "FAQ"),
            "title": str(fh.get("fix_advice") or ""),
            "detail": "",
            "source_faq_file": str(fh.get("source_faq_file") or ""),
        }
        if fh.get("kind") == "defect":
            defects.append(entry)
        else:
            advisories.append(entry)

    for sf in safety_res.get("findings") or []:
        sev = str(sf.get("severity") or "info").lower()
        entry = {
            "source": "safety_audit",
            "severity": sev,
            "code": str(sf.get("rule") or sf.get("code") or "SAFETY"),
            "title": str(sf.get("message") or sf.get("title") or ""),
            "detail": str(sf.get("suggestion") or ""),
            "winId": sf.get("winId"),
            "objId": str(sf.get("objId") or ""),
            "address": str(sf.get("address") or ""),
        }
        if sev in ("error", "critical", "high"):
            defects.append(entry)
        else:
            advisories.append(entry)

    p3a_defects, p3a_advisories = _run_phase3a_gates(norm_ir)
    defects.extend(p3a_defects)
    advisories.extend(p3a_advisories)

    # 综合所有引擎真实重算健康分与评级
    hard_err_cnt = sum(1 for d in defects if d["severity"] in ("critical", "error", "high"))
    soft_def_cnt = len(defects) - hard_err_cnt
    warn_adv_cnt = sum(1 for a in advisories if a["severity"] in ("warn", "warning"))
    info_adv_cnt = len(advisories) - warn_adv_cnt

    penalty = (
        hard_err_cnt * 14
        + soft_def_cnt * 7
        + min(20, warn_adv_cnt * 2)
        + min(8, info_adv_cnt * 0.5)
    )
    score = max(0, min(100, int(round(100 - penalty))))

    # 硬门禁：存在任何 critical / error 硬缺陷时严禁评 A 级；存在任意硬缺陷同样不得评 A 级
    if hard_err_cnt > 0:
        score = min(score, 79)
        grade = "B" if score >= 70 else ("C" if score >= 55 else "D")
    elif len(defects) > 0:
        score = min(score, 89)
        grade = "B" if score >= 75 else ("C" if score >= 60 else "D")
    else:
        grade = "A" if score >= 90 else ("B" if score >= 75 else ("C" if score >= 60 else "D"))

    race_audit = {
        "ok": len(race_issues) == 0,
        "issue_count": len(race_issues),
        "error_count": sum(1 for r in race_issues if r["severity"] == "error"),
        "warning_count": sum(1 for r in race_issues if r["severity"] != "error"),
        "issues": race_issues,
    }

    return {
        "ok": len(defects) == 0,
        "score": score,
        "grade": grade,
        "scanned_widget_count": scanned_widget_count,
        "defect_count": len(defects),
        "advisory_count": len(advisories),
        "race_issue_count": len(race_issues),
        "defects": defects,
        "advisories": advisories,
        "race_audit": race_audit,
        "safety_audit": safety_res,
        "faq_hits": doc_res.get("faq_hits") or [],
        "summary": {
            "scanned_widgets": scanned_widget_count,
            "defects": len(defects),
            "hard_errors": hard_err_cnt,
            "advisories": len(advisories),
            "race_issues": len(race_issues),
            "pass": hard_err_cnt == 0,
        },
    }


__all__ = ["run_unified_doctor"]
