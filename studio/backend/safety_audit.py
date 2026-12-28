# -*- coding: utf-8 -*-
"""上电前工艺安全预调试体检引擎（Clean-Room，离线即时扫描）。"""
from __future__ import annotations

import re
from typing import Any

_SAFETY_KEYWORDS = ("急停", "安全门", "联锁", "复位", "防护", "急停按钮", "e-stop", "estop", "emo")
_INTERACTIVE_KINDS = {"bitSwitch", "wordSwitch", "button", "comboButton", "functionKey", "input"}
_WRITABLE_KINDS = {"bitSwitch", "wordSwitch", "button", "comboButton", "input"}
_RESERVED_RE = re.compile(r"^(LB|LW)-?9\d{3}$", re.IGNORECASE)


def run_safety_audit(scene: dict[str, Any]) -> dict[str, Any]:
    """扫描 whmi/2 scene，输出分级安全预调试隐患清单（支持前端一键跳窗高亮）。"""
    findings: list[dict[str, Any]] = []
    addr_writers: dict[str, list[dict[str, Any]]] = {}
    addr_all_refs: dict[str, list[dict[str, Any]]] = {}
    sym_names = {str(t.get("name") or "").strip().upper() for t in (scene.get("symbolic_tags") or [])}

    seq = 1

    def _add(
        severity: str,
        rule: str,
        w: dict[str, Any],
        o: dict[str, Any],
        message: str,
        suggestion: str,
    ) -> None:
        nonlocal seq
        findings.append(
            {
                "id": f"SA-{seq:03d}",
                "severity": severity,  # critical | warning | info
                "rule": rule,
                "winId": int(w.get("id", 0)),
                "winName": str(w.get("name") or f"W{w.get('id', 0)}"),
                "objId": str(o.get("id") or ""),
                "kind": str(o.get("kind") or ""),
                "address": str(o.get("address") or ""),
                "label": str(o.get("text") or ""),
                "message": message,
                "suggestion": suggestion,
            }
        )
        seq += 1

    for w in scene.get("windows") or []:
        for o in w.get("objects") or []:
            if o.get("hidden") or o.get("part_type") == 45:
                continue
            kind = str(o.get("kind") or "")
            label = str(o.get("text") or "").strip()
            addr = str(o.get("address") or "").strip()
            norm_a = addr.upper()

            # 1. 急停/安全类控件空绑（critical）
            if kind in _INTERACTIVE_KINDS and not addr:
                lbl_l = label.lower()
                if any(kw in lbl_l for kw in _SAFETY_KEYWORDS):
                    _add(
                        "critical",
                        "SAFETY_UNBOUND",
                        w,
                        o,
                        f"安全/联锁类控件「{label}」未绑定 PLC 地址",
                        "请立即绑定真实安全位/字地址并核对 PLC 硬接线逻辑",
                    )

            # 2. 写入类控件误绑系统保留区 LW-9000..9999 / LB-9000..9999（critical）
            if kind in _WRITABLE_KINDS and norm_a and _RESERVED_RE.match(norm_a):
                _add(
                    "critical",
                    "ADDR_SYSTEM_RESERVED_WRITE",
                    w,
                    o,
                    f"可写控件绑定了系统保留区地址 {addr}",
                    "仅允许状态显示读取保留区，请将控制输出迁移至普通用户区（如 LW100+/LB100+）",
                )

            if norm_a:
                rec = {"win": w, "obj": o}
                addr_all_refs.setdefault(norm_a, []).append(rec)
                if kind in _WRITABLE_KINDS:
                    addr_writers.setdefault(norm_a, []).append(rec)

    # 3. 多开关/输入写入同址冲突（warning）
    for norm_a, recs in sorted(addr_writers.items()):
        if len(recs) >= 2:
            # 同一窗口或跨窗口超过 2 个可写控件写同一地址才重点提示（排除 2 个互锁按钮场景时标为 warning）
            distinct_wins = sorted({int(r["win"].get("id", 0)) for r in recs})
            if len(distinct_wins) > 1 or len(recs) >= 3:
                first = recs[0]
                _add(
                    "warning",
                    "MULTI_SWITCH_WRITE_CONFLICT",
                    first["win"],
                    first["obj"],
                    f"地址 {norm_a} 存在 {len(recs)} 个可写控件跨 {len(distinct_wins)} 处写入（可能互相覆盖）",
                    "建议通过「跨全工程地址反查」逐一核对是否需要拆分地址",
                )

    # 4. 孤岛地址提示（info，最多保留前 20 条避免刷屏）
    orphan_cnt = 0
    for norm_a, recs in sorted(addr_all_refs.items()):
        if len(recs) == 1 and norm_a not in sym_names and not _RESERVED_RE.match(norm_a):
            if orphan_cnt < 20:
                _add(
                    "info",
                    "ORPHAN_ADDRESS",
                    recs[0]["win"],
                    recs[0]["obj"],
                    f"地址 {norm_a} 在工程内仅出现 1 次且未匹配符号标签表",
                    "上电前确认该地址在 PLC 程序中已正确映射",
                )
            orphan_cnt += 1

    summary = {
        "total": len(findings),
        "critical": sum(1 for f in findings if f["severity"] == "critical"),
        "warning": sum(1 for f in findings if f["severity"] == "warning"),
        "info": sum(1 for f in findings if f["severity"] == "info"),
        "orphan_total": orphan_cnt,
        "pass": sum(1 for f in findings if f["severity"] == "critical") == 0,
    }
    return {"ok": True, "summary": summary, "findings": findings}
