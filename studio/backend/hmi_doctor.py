# -*- coding: utf-8 -*-
"""P7-G3：HMI 工控体检医生（Pre-Flight Lint）、寄存器端子排热力图与一键自愈引擎。

面向现场电气/自动化工程师的 5 大高频痛点：
1. 寄存器地址撞车与 32-bit 跨字踩踏（Register Collision & Overlap）
2. 控件越界与严重重叠（Out-of-Bounds & Overlap）
3. 多语言 2D 文字库缺译、硬编码中文与英文超框（Multilang & ISA-101 Overflow）
4. 操作记录半残配置（有 OV_0 却未开全局开关 / 写操作按钮未启日志）
5. 可视化寄存器占用热力图与空闲段自动推荐（Register Map & Next-Free Allocator）
"""
from __future__ import annotations

import copy
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from .industrial_glossary import translate_term

_ROOT = Path(__file__).resolve().parents[2]
_SYS_TAG_CACHE: dict[str, str] | None = None
_FAQ_RULES_CACHE: list[dict[str, Any]] | None = None


def load_faq_rules() -> list[dict[str, Any]]:
    """懒加载由 428 篇官方 FAQ 抽炼的静态体检规则（studio/backend/data/faq_rules.json）。"""
    global _FAQ_RULES_CACHE
    if _FAQ_RULES_CACHE is not None:
        return _FAQ_RULES_CACHE
    p = Path(__file__).resolve().parent / "data" / "faq_rules.json"
    if not p.is_file():
        _FAQ_RULES_CACHE = []
        return _FAQ_RULES_CACHE
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        _FAQ_RULES_CACHE = list(data.get("rules") or [])
    except Exception:
        _FAQ_RULES_CACHE = []
    return _FAQ_RULES_CACHE


def evaluate_faq_rules(ir: dict[str, Any]) -> list[dict[str, Any]]:
    """基于工程 IR 特征匹配官方 FAQ 规则，返回命中的规则及来源 FAQ 文件名。"""
    rules = load_faq_rules()
    if not rules:
        return []
    proj = ir.get("project") or {}
    model_name = str(proj.get("model") or "").upper()
    is_cmt = "CMT" in model_name or not model_name
    sub = ir.get("subsystems") or {}
    devices = sub.get("devices") or ir.get("devices") or []
    driver_ids = {int(d.get("driver_id")) for d in devices if d.get("driver_id") is not None}
    tags = sub.get("tags") or ir.get("tags") or []
    alarms = sub.get("alarms") or []
    datalogs = sub.get("datalogs") or []
    recipes = sub.get("recipes") or []
    macros = sub.get("macros") or []
    oplog_on = bool((sub.get("operation_log") or {}).get("enabled", False))
    user_wins = [w for w in (ir.get("windows") or []) if w.get("window_group") != "system"]
    all_widgets = [wg for w in user_wins for wg in (w.get("widgets") or [])]
    write_widgets = [wg for wg in all_widgets if wg.get("kind") in _WRITE_KINDS]
    has_alarm_display = any(
        wg.get("kind") in ("alarm_display", "alarm_bar", "event_display", "alarmDisplay", "alarmBar", "eventDisplay")
        for wg in all_widgets
    )
    has_js_obj = any(wg.get("kind") in ("js_object", "jsObject") for wg in all_widgets)
    has_32bit = any(_is_32bit_widget(wg) for wg in all_widgets)
    uses_db = any(
        "DB" in str((wg.get("binding") or {}).get("address") or "").upper()
        for wg in all_widgets
    )
    has_arr_enum = any("[" in str(t.get("tag_name") or "") or "ARRAY" in str(t.get("data_type") or "").upper() for t in tags)
    macro_bad_kw = False
    macro_oversize = False
    for m in macros:
        code = str(m.get("code") or m.get("source") or "")
        if len(code.encode("utf-8")) > 3072:
            macro_oversize = True
        low = code.lower()
        if "else if" in low or re.search(r"^\s*return\b", low, re.MULTILINE):
            macro_bad_kw = True
    has_write_no_oplog = bool(write_widgets) and (not oplog_on)
    has_lockout = bool((sub.get("security") or {}).get("lockout_enabled", False))
    dl_retention = all(
        bool(dl.get("max_files") or dl.get("retention_days") or dl.get("overwrite") or dl.get("max_records") or dl.get("history_folder"))
        for dl in datalogs
    ) if datalogs else True

    hits: list[dict[str, Any]] = []
    for r in rules:
        rid = str(r.get("rule_id") or "")
        matched = False
        if rid == "FAQ-SIEMENS-001":
            matched = bool(driver_ids & {535, 99}) and len(write_widgets) > 0
        elif rid == "FAQ-SIEMENS-002":
            matched = bool(driver_ids & {535, 99}) and len(tags) == 0
        elif rid == "FAQ-SIEMENS-003":
            matched = (477 in driver_ids) and uses_db
        elif rid == "FAQ-CODESYS-001":
            matched = (277 in driver_ids) and has_arr_enum
        elif rid == "FAQ-CODESYS-002":
            matched = 277 in driver_ids
        elif rid == "FAQ-INOVANCE-001":
            matched = bool(driver_ids & {582, 627}) and len(tags) > 0
        elif rid == "FAQ-INOVANCE-002":
            matched = bool(driver_ids & {582, 627})
        elif rid == "FAQ-XINJE-001":
            matched = bool(driver_ids & {573, 574}) and len(tags) > 0
        elif rid == "FAQ-OMRON-001":
            matched = 445 in driver_ids
        elif rid == "FAQ-ROCKWELL-001":
            matched = bool(driver_ids & {121, 176})
        elif rid == "FAQ-MODBUS-001":
            matched = (58 in driver_ids) and has_32bit
        elif rid == "FAQ-DELTA-001":
            matched = 394 in driver_ids
        elif rid == "FAQ-MACRO-001":
            matched = macro_bad_kw
        elif rid == "FAQ-MACRO-002":
            matched = macro_oversize
        elif rid == "FAQ-MACRO-003":
            matched = len(devices) >= 2 and len(macros) == 0
        elif rid == "FAQ-JS-001":
            matched = has_js_obj
        elif rid == "FAQ-JS-002":
            matched = has_js_obj
        elif rid == "FAQ-RECIPE-001":
            matched = len(recipes) > 0 and len(macros) == 0
        elif rid == "FAQ-RECIPE-002":
            matched = len(recipes) > 0
        elif rid == "FAQ-ALARM-001":
            matched = len(alarms) > 0 and (not has_alarm_display)
        elif rid == "FAQ-DATALOG-001":
            matched = len(datalogs) > 0 and (not dl_retention)
        elif rid == "FAQ-DATALOG-002":
            matched = len(datalogs) >= 2
        elif rid == "FAQ-SECURITY-001":
            matched = len(write_widgets) > 0 and (not has_lockout)
        elif rid == "FAQ-INTERLOCK-001":
            matched = len(write_widgets) > 0 and is_cmt
        elif rid == "FAQ-OPLOG-001":
            matched = has_write_no_oplog
        elif rid == "FAQ-SCREEN-001":
            matched = len(user_wins) == 0
        if matched:
            kind = str(r.get("kind") or ("defect" if r.get("severity") == "error" else "advisory"))
            hits.append({
                "rule_id": rid,
                "kind": kind,
                "category": r.get("category", "faq"),
                "severity": r.get("severity", "info"),
                "source_faq_file": r.get("source_faq_file", ""),
                "fix_advice": r.get("fix_advice", ""),
            })
    return hits


def _get_reserved_system_tags() -> dict[str, str]:
    """懒加载官方系统寄存器表（42 类 / 1,558 条 LB/LW/PLB/PLW），映射 {norm_addr: class_name}。"""
    global _SYS_TAG_CACHE
    if _SYS_TAG_CACHE is not None:
        return _SYS_TAG_CACHE
    mapping: dict[str, str] = {}
    p = _ROOT / "doc" / "02_机型与硬件" / "system_tag_parsed.json"
    if p.is_file():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            for cls in data.get("classes") or []:
                cname = str(cls.get("name") or "系统保留区")
                addrs = cls.get("addresses") or {}
                if isinstance(addrs, dict):
                    for dev, nums in addrs.items():
                        dev_u = str(dev).upper().replace(" ", "")
                        if isinstance(nums, list):
                            for n in nums:
                                norm = f"{dev_u}{n}"
                                if norm not in mapping:
                                    mapping[norm] = cname
                elif isinstance(addrs, list):
                    for addr in addrs:
                        norm = str(addr).upper().replace("-", "").replace(" ", "")
                        if norm and norm not in mapping:
                            mapping[norm] = cname
        except Exception:
            pass
    _SYS_TAG_CACHE = mapping
    return mapping


def _estimate_text_size(text: str, font_size: int) -> tuple[float, float]:
    w = 0.0
    for ch in text:
        w += font_size * (1.0 if ord(ch) > 127 else 0.62)
    return w, float(font_size) * 1.25

_ADDR_PARSE_RE = re.compile(r"^([A-Za-z_]+)-?(\d+)(?:\.(\d+))?$")
_WRITE_KINDS = {"bit_switch", "word_set", "numeric_input", "ascii_input"}
_LABEL_KINDS = {"bit_switch", "bit_lamp", "word_set", "navigation", "text"}
_WORD32_TYPES = {"32-bit", "float", "dint", "udint", "dword", "real", "int32", "uint32"}


def _parse_addr(raw: Any) -> tuple[str, int, str] | None:
    s = str(raw or "").strip().replace(" ", "")
    if not s:
        return None
    m = _ADDR_PARSE_RE.match(s)
    if not m:
        return None
    bank = m.group(1).upper()
    num = int(m.group(2))
    norm = f"{bank}{num}" + (f".{m.group(3)}" if m.group(3) else "")
    return bank, num, norm


def _is_32bit_widget(w: dict[str, Any]) -> bool:
    p = w.get("props") or {}
    dt = str(p.get("data_type") or p.get("format") or "").lower()
    return any(tok in dt for tok in _WORD32_TYPES)


def _get_canvas_size(ir: dict[str, Any]) -> tuple[int, int]:
    proj = ir.get("project") or {}
    res = proj.get("resolution")
    if isinstance(res, dict):
        return int(res.get("width") or 1920), int(res.get("height") or 1080)
    if isinstance(res, (list, tuple)) and len(res) >= 2:
        return int(res[0] or 1920), int(res[1] or 1080)
    return int(proj.get("width") or 1920), int(proj.get("height") or 1080)


def _extract_widget_text(w: dict[str, Any]) -> str:
    p = w.get("props") or {}
    for k in ("label", "off_text", "text", "title"):
        v = str(p.get(k) or "").strip()
        if v:
            return v
    return ""


def diagnose_project(ir: dict[str, Any]) -> dict[str, Any]:
    """对工程 IR 执行全维度工控体检，返回健康分、问题列表与寄存器占用热力图。"""
    canvas_w, canvas_h = _get_canvas_size(ir)
    user_wins = [w for w in (ir.get("windows") or []) if w.get("window_group") != "system"]
    sub = ir.get("subsystems") or {}
    strings_map = {str(s.get("key") or ""): s for s in (sub.get("strings") or []) if s.get("key")}
    oplog_cfg = sub.get("operation_log") or {}
    global_oplog_on = bool(oplog_cfg.get("enabled", False))

    issues: list[dict[str, Any]] = []
    # bank -> num -> list of usage records
    reg_usage: dict[str, dict[int, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    has_ov0 = False
    has_any_obj_oplog = False
    total_widgets = 0

    def _add_issue(
        severity: str,
        category: str,
        title: str,
        detail: str,
        *,
        window_id: int | None = None,
        widget_id: str | None = None,
        address: str = "",
        auto_fixable: bool = False,
    ) -> None:
        issues.append(
            {
                "id": f"iss_{len(issues) + 1}",
                "severity": severity,  # error | warn | info
                "category": category,  # address | bounds | multilang | oplog
                "title": title,
                "detail": detail,
                "window_id": window_id,
                "widget_id": widget_id,
                "address": address,
                "auto_fixable": auto_fixable,
            }
        )

    for win in user_wins:
        wid = int(win.get("id") or 10)
        win_w = int(win.get("width") or canvas_w)
        win_h = int(win.get("height") or canvas_h)
        widgets = win.get("widgets") or []
        total_widgets += len(widgets)

        for wg in widgets:
            oid = str(wg.get("id") or "")
            kind = str(wg.get("kind") or "")
            props = wg.get("props") or {}
            rect = wg.get("rect") or [0, 0, 0, 0]

            if kind == "operation_log_view":
                has_ov0 = True

            # 1. 坐标越界检查
            if isinstance(rect, list) and len(rect) == 4:
                x1, y1, x2, y2 = [int(v) for v in rect]
                if x1 < 0 or y1 < 0 or x2 > win_w or y2 > win_h:
                    _add_issue(
                        "error",
                        "bounds",
                        f"控件越界：{oid}",
                        f"W{wid} 控件 {oid} ({kind}) 坐标 [{x1},{y1},{x2},{y2}] 超出窗口尺寸 {win_w}×{win_h}",
                        window_id=wid,
                        widget_id=oid,
                        auto_fixable=True,
                    )

            # 2. 寄存器占用登记（含 32-bit 跨字检测）
            parsed = _parse_addr(wg.get("address"))
            if parsed:
                bank, num, norm = parsed
                is_write = kind in _WRITE_KINDS
                use_rec = {
                    "window_id": wid,
                    "widget_id": oid,
                    "kind": kind,
                    "label": _extract_widget_text(wg) or oid,
                    "address": norm,
                    "is_write": is_write,
                    "word32_high": False,
                }
                reg_usage[bank][num].append(use_rec)
                if bank in ("LW", "RW", "D", "VD") and _is_32bit_widget(wg):
                    hi_rec = dict(use_rec)
                    hi_rec["word32_high"] = True
                    reg_usage[bank][num + 1].append(hi_rec)

            # 3. 多语言 2D 文字库与超框检查
            if kind in _LABEL_KINDS:
                txt = _extract_widget_text(wg)
                lk = str(props.get("label_key") or "").replace("String://", "").strip()
                has_cjk = any("\u4e00" <= ch <= "\u9fff" for ch in txt)
                if has_cjk and (not lk or lk not in strings_map):
                    _add_issue(
                        "warn",
                        "multilang",
                        f"未绑定 2D 文字库：{txt[:14]}",
                        f"W{wid} 控件 {oid} 含硬编码中文「{txt}」，切换英文/多语言时无法自动翻译",
                        window_id=wid,
                        widget_id=oid,
                        auto_fixable=True,
                    )
                elif lk and lk in strings_map:
                    entry = strings_map[lk]
                    en_txt = str(entry.get("en_US") or "").strip()
                    if not en_txt:
                        _add_issue(
                            "warn",
                            "multilang",
                            f"文字库缺少英文译文：{lk}",
                            f"W{wid} 控件 {oid} 关联的文字库键 {lk} 缺少 en_US 工控译文",
                            window_id=wid,
                            widget_id=oid,
                            auto_fixable=True,
                        )
                    elif isinstance(rect, list) and len(rect) == 4:
                        bw = max(20, int(rect[2]) - int(rect[0]))
                        fs = int(props.get("font_size") or 14)
                        if len(en_txt) * fs * 0.62 + 12 > bw:
                            _add_issue(
                                "info",
                                "multilang",
                                f"英文标签可能超框：{en_txt}",
                                f"W{wid} 控件 {oid} 宽 {bw}px，英文「{en_txt}」建议改用 ISA-101 缩写",
                                window_id=wid,
                                widget_id=oid,
                                auto_fixable=True,
                            )

            # 4. 操作记录检查
            op = props.get("operation_log") or {}
            if op.get("enabled"):
                has_any_obj_oplog = True
            elif kind in _WRITE_KINDS:
                _add_issue(
                    "info",
                    "oplog",
                    f"写操作控件未启操作记录：{oid}",
                    f"W{wid} 写操作控件 {oid} ({kind}) 未开启操作记录，现场追溯将缺失该操作审计",
                    window_id=wid,
                    widget_id=oid,
                    address=str(wg.get("address") or ""),
                    auto_fixable=True,
                )

            # 5. P7-G6: 系统保留区寄存器防撞墙（42 类 / 1,558 条 LB/LW/PLB/PLW）
            if parsed is not None:
                bank_s, num_s, _ = parsed
                if bank_s in ("LB", "LW", "PLB", "PLW"):
                    sys_tags = _get_reserved_system_tags()
                    cls_hit = sys_tags.get(f"{bank_s}{num_s}")
                    if cls_hit:
                        is_w = kind in _WRITE_KINDS
                        _add_issue(
                            "error" if is_w else "warn",
                            "system_tag_reserved",
                            f"命中系统保留区：{bank_s}{num_s}",
                            f"W{wid} {'写' if is_w else '只读'}控件 {oid} 使用了原厂系统保留寄存器 {bank_s}{num_s}（{cls_hit}），{'严禁业务写入' if is_w else '请确认是否确需读取系统状态'}",
                            window_id=wid,
                            widget_id=oid,
                            address=f"{bank_s}{num_s}",
                            auto_fixable=False,
                        )

            # 6. P7-G6: 跨端字体安全裕量体检（估算文本宽高超控件 rect 扣 6px 边距报 warn）
            if kind in _LABEL_KINDS and isinstance(rect, list) and len(rect) == 4:
                raw_txt = str(props.get("off_text") or props.get("label") or props.get("text") or "").strip()
                if raw_txt:
                    fs_px = max(8, int(props.get("font_size") or 14))
                    bw = max(1, int(rect[2]) - int(rect[0]))
                    bh = max(1, int(rect[3]) - int(rect[1]))
                    est_w, est_h = _estimate_text_size(raw_txt, fs_px)
                    if est_w > (bw - 6) or est_h > (bh - 6):
                        _add_issue(
                            "warn",
                            "text_overflow",
                            f"跨端字体安全裕量不足：{oid}",
                            f"W{wid} 控件 {oid} 文本「{raw_txt[:18]}」估算 {est_w:.0f}×{est_h:.0f}px，超出扣除 6px 边距后的可用区 {max(0, bw - 6)}×{max(0, bh - 6)}px",
                            window_id=wid,
                            widget_id=oid,
                            auto_fixable=False,
                        )

    # 汇总操作记录全局总开关检查
    if (has_ov0 or has_any_obj_oplog) and not global_oplog_on:
        _add_issue(
            "error",
            "oplog",
            "全局操作记录总开关未启用",
            "工程已包含 OV_0 操作记录检视或控件级操作日志，但全局开关关闭，编译后 EBPro 将无法采集操作日志",
            auto_fixable=True,
        )

    # 汇总寄存器冲突与热力图
    register_map: dict[str, Any] = {}
    conflict_count = 0
    for bank, num_map in sorted(reg_usage.items()):
        slots = []
        used_nums = sorted(num_map.keys())
        for num in used_nums:
            uses = num_map[num]
            writers = [u for u in uses if u["is_write"]]
            has_hi = any(u["word32_high"] for u in uses)
            # 多个写控件绑同一地址，或 32-bit 高字被其他控件占用，视为冲突
            is_conflict = (len(writers) > 1) or (has_hi and len(uses) > 1)
            if is_conflict:
                conflict_count += 1
                first = uses[0]
                names = "、".join(f"W{u['window_id']}.{u['widget_id']}" for u in uses[:4])
                _add_issue(
                    "error",
                    "address",
                    f"寄存器冲突：{bank}{num}",
                    f"地址 {bank}{num} 被 {len(uses)} 处写入/跨字共用（{names}），现场运行将互相覆盖",
                    window_id=first["window_id"],
                    widget_id=first["widget_id"],
                    address=f"{bank}{num}",
                    auto_fixable=False,
                )
            slots.append(
                {
                    "address": f"{bank}{num}",
                    "num": num,
                    "count": len(uses),
                    "conflict": is_conflict,
                    "uses": uses,
                }
            )
        next_free = (max(used_nums) + 1) if used_nums else 100
        # 对齐到 10 的整倍数便于工程师分区分配
        next_free_aligned = ((next_free + 9) // 10) * 10
        register_map[bank] = {
            "bank": bank,
            "used_count": len(slots),
            "conflict_count": sum(1 for s in slots if s["conflict"]),
            "next_free": f"{bank}{next_free}",
            "next_free_aligned": f"{bank}{next_free_aligned}",
            "slots": slots,
        }

    # 跨品牌 PLC 变量专项校验（西门子字节重叠 / 三菱 FX 八进制 / Modbus 只读区写入）
    try:
        from .plc_address_engine import validate_project_plc_addresses
        plc_res = validate_project_plc_addresses(ir)
        for pi in plc_res.get("issues") or []:
            _add_issue(
                pi["severity"],
                pi["category"],
                pi["title"],
                pi["detail"],
                window_id=pi.get("window_id"),
                widget_id=pi.get("widget_id"),
                address=str(pi.get("address") or ""),
                auto_fixable=bool(pi.get("auto_fixable", False)),
            )
    except Exception:
        pass

    # P4: 宏与控件竞态静态体检雷达
    try:
        from .race_detector import audit_project_races

        race_res = audit_project_races(ir)
        for ri in race_res.get("issues") or []:
            sev = "error" if ri.get("severity") == "error" else "warn"
            _add_issue(
                sev,
                str(ri.get("code") or "race"),
                str(ri.get("title") or "竞态风险"),
                str(ri.get("detail") or ""),
                window_id=ri.get("window_id"),
                widget_id=ri.get("widget_id"),
                address=str(ri.get("address") or ri.get("state_address") or ""),
                auto_fixable=False,
            )
    except Exception:
        pass

    # P8-B: 官方 428 篇 FAQ 提炼静态规则体检
    faq_hits = evaluate_faq_rules(ir)

    # V3-R2/R3: 索引寄存器越界、UAC 重复账户与跨 PLC 宏指令绑定深度审计
    try:
        from .weintek_codec.ebpro_advanced_codec import (
            extract_index_register_usage,
            validate_macro_plc_bindings,
        )

        idx_audit = extract_index_register_usage(user_wins, sub.get("macros") or [])
        for inv in idx_audit.get("invalid_indices") or []:
            issues.append(
                {
                    "severity": "error",
                    "category": "index_register",
                    "window_id": inv.get("window_id"),
                    "widget_id": inv.get("object_id"),
                    "message": f"控件索引寄存器编号越界 ({inv.get('index_reg')})，威纶通仅支持 Index 0..31 (LW-9200..9260)",
                    "auto_fixable": False,
                }
            )
        uac_info = sub.get("uac_accounts") or ir.get("uac_accounts") or {}
        if isinstance(uac_info, dict) and uac_info.get("duplicate_users"):
            issues.append(
                {
                    "severity": "error",
                    "category": "uac_security",
                    "window_id": None,
                    "widget_id": None,
                    "message": f"UAC 账户表存在重复用户名: {uac_info['duplicate_users']}",
                    "auto_fixable": False,
                }
            )
        devs = sub.get("devices") or ir.get("devices") or []
        for mc in sub.get("macros") or []:
            msrc = str(mc.get("source") or mc.get("code") or "")
            if not msrc:
                continue
            mres = validate_macro_plc_bindings(msrc, devs, macro_name=str(mc.get("name") or ""))
            for merr in mres.get("errors") or []:
                issues.append(
                    {
                        "severity": "error",
                        "category": "macro_plc_binding",
                        "window_id": None,
                        "widget_id": str(mc.get("name") or ""),
                        "message": merr.get("message") or "宏跨 PLC 地址绑定错误",
                        "auto_fixable": False,
                    }
                )
    except Exception:
        pass

    err_n = sum(1 for x in issues if x["severity"] == "error")
    warn_n = sum(1 for x in issues if x["severity"] == "warn")
    info_n = sum(1 for x in issues if x["severity"] == "info")
    score = max(0, min(100, 100 - err_n * 14 - warn_n * 5 - info_n * 2))
    grade = "A" if score >= 90 else ("B" if score >= 75 else ("C" if score >= 60 else "D"))

    return {
        "ok": True,
        "score": score,
        "grade": grade,
        "canvas": {"width": canvas_w, "height": canvas_h},
        "summary": {
            "window_count": len(user_wins),
            "widget_count": total_widgets,
            "error_count": err_n,
            "warn_count": warn_n,
            "info_count": info_n,
            "conflict_count": conflict_count,
            "auto_fixable_count": sum(1 for x in issues if x["auto_fixable"]),
            "faq_hit_count": len(faq_hits),
            "faq_defect_count": sum(1 for h in faq_hits if h.get("kind") == "defect"),
            "faq_advisory_count": sum(1 for h in faq_hits if h.get("kind") != "defect"),
        },
        "issues": issues,
        "faq_hits": faq_hits,
        "faq_defects": [h for h in faq_hits if h.get("kind") == "defect"],
        "faq_advisories": [h for h in faq_hits if h.get("kind") != "defect"],
        "register_map": register_map,
    }


def auto_heal_project(ir: dict[str, Any], categories: list[str] | None = None) -> dict[str, Any]:
    """一键自愈：修复全局操作记录开关、补齐 2D ISA-101 多语言文字库、收拢越界控件并回检。"""
    target_cats = set(categories or ["oplog", "multilang", "bounds"])
    before = diagnose_project(ir)
    healed = copy.deepcopy(ir)
    canvas_w, canvas_h = _get_canvas_size(healed)

    sub = healed.setdefault("subsystems", {})
    strings: list[dict[str, Any]] = sub.setdefault("strings", [])
    strings_by_key = {str(s.get("key") or ""): s for s in strings if s.get("key")}
    oplog_cfg = sub.setdefault("operation_log", {"enabled": False, "auto_enable_new": False})

    actions: list[str] = []
    fixed_count = 0

    user_wins = [w for w in (healed.get("windows") or []) if w.get("window_group") != "system"]
    has_ov0 = any(
        wg.get("kind") == "operation_log_view"
        for win in user_wins
        for wg in (win.get("widgets") or [])
    )

    # 1. 修复越界控件
    if "bounds" in target_cats:
        for win in user_wins:
            win_w = int(win.get("width") or canvas_w)
            win_h = int(win.get("height") or canvas_h)
            for wg in win.get("widgets") or []:
                rect = wg.get("rect")
                if not isinstance(rect, list) or len(rect) != 4:
                    continue
                x1, y1, x2, y2 = [int(v) for v in rect]
                bw = min(max(20, x2 - x1), win_w)
                bh = min(max(20, y2 - y1), win_h)
                nx1 = max(0, min(x1, win_w - bw))
                ny1 = max(0, min(y1, win_h - bh))
                nx2, ny2 = nx1 + bw, ny1 + bh
                if [nx1, ny1, nx2, ny2] != [x1, y1, x2, y2]:
                    wg["rect"] = [nx1, ny1, nx2, ny2]
                    fixed_count += 1
                    actions.append(f"收拢越界控件 W{win.get('id')}.{wg.get('id')} -> [{nx1},{ny1},{nx2},{ny2}]")

    # 2. 自动补齐 2D 多语言文字库（调用 126 条 ISA-101 工控缩写词典）
    if "multilang" in target_cats:
        for win in user_wins:
            for wg in win.get("widgets") or []:
                if wg.get("kind") not in _LABEL_KINDS:
                    continue
                props = wg.setdefault("props", {})
                txt = _extract_widget_text(wg)
                if not txt:
                    continue
                lk = str(props.get("label_key") or "").replace("String://", "").strip()
                has_cjk = any("\u4e00" <= ch <= "\u9fff" for ch in txt)
                rect = wg.get("rect") or [0, 0, 140, 44]
                bw = max(60, int(rect[2]) - int(rect[0])) if len(rect) == 4 else 140
                max_chars = max(6, bw // 10)

                if has_cjk and (not lk or lk not in strings_by_key):
                    new_key = lk or f"lbl_{str(wg.get('id') or 'w')[-8:]}"
                    tr = translate_term(txt, max_chars=max_chars)
                    en_val = tr.get("en_US") or tr.get("en_abbr") or txt
                    entry = {
                        "key": new_key,
                        "zh_CN": txt,
                        "en_US": en_val,
                        "ko_KR": tr.get("ko_KR") or txt,
                        "ja_JP": tr.get("ja_JP") or txt,
                        "states": [
                            {"zh_CN": txt, "en_US": en_val, "ko_KR": tr.get("ko_KR") or txt, "ja_JP": tr.get("ja_JP") or txt},
                            {"zh_CN": f"{txt} ON", "en_US": f"{en_val} ON", "ko_KR": txt, "ja_JP": txt},
                        ],
                    }
                    strings.append(entry)
                    strings_by_key[new_key] = entry
                    props["use_label_lib"] = True
                    props["label_key"] = f"String://{new_key}"
                    fixed_count += 1
                    actions.append(f"自动绑定 2D 文字库 {new_key}: {txt} -> {en_val}")
                elif lk and lk in strings_by_key:
                    entry = strings_by_key[lk]
                    en_cur = str(entry.get("en_US") or "").strip()
                    zh_src = str(entry.get("zh_CN") or txt).strip()
                    fs = int(props.get("font_size") or 14)
                    overflow = bool(en_cur and (len(en_cur) * fs * 0.62 + 12 > bw))
                    if (not en_cur or overflow) and zh_src:
                        tr = translate_term(zh_src, max_chars=max_chars)
                        new_en = tr.get("en_abbr") or tr.get("en_US") or en_cur
                        if new_en and new_en != en_cur:
                            entry["en_US"] = new_en
                            fixed_count += 1
                            actions.append(f"优化 ISA-101 译文 {lk}: {new_en}")

    # 3. 修复全局操作记录与写操作控件日志开关
    if "oplog" in target_cats:
        if has_ov0 and not oplog_cfg.get("enabled"):
            oplog_cfg["enabled"] = True
            fixed_count += 1
            actions.append("已开启工程全局操作记录总开关（解锁 OV_0 实时记录）")
        for win in user_wins:
            for wg in win.get("widgets") or []:
                if wg.get("kind") in _WRITE_KINDS:
                    props = wg.setdefault("props", {})
                    op = props.get("operation_log") or {}
                    if not op.get("enabled"):
                        lk = str(props.get("label_key") or "").replace("String://", "").strip()
                        desc = _extract_widget_text(wg) or str(wg.get("id") or "")
                        props["operation_log"] = {
                            "enabled": True,
                            "source": "label_lib" if lk else "object_desc",
                            "label_name": lk,
                            "description": desc,
                        }
                        oplog_cfg["enabled"] = True
                        fixed_count += 1
                        actions.append(f"开启操作记录 W{win.get('id')}.{wg.get('id')} ({props['operation_log']['source']})")

    after = diagnose_project(healed)
    return {
        "ok": True,
        "fixed_count": fixed_count,
        "actions": actions[:40],
        "before_score": before["score"],
        "after_score": after["score"],
        "ir": healed,
        "diagnosis": after,
    }
