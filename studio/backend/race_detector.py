# -*- coding: utf-8 -*-
"""宏与控件竞态静态体检雷达（P4）。

构建寄存器读写依赖图（Read-Write Dependency Graph），检出 3 类高频现场隐患：
  1. ASYNC_VISIBILITY_RACE  — 跨宏显隐竞态（周期宏 A 写显隐位 LB4，独立周期宏 B 写同控件状态/结果位 LB1）
  2. MULTI_WRITER_CONFLICT  — 同寄存器多写冲突（两个独立周期宏同时写同一地址）
  3. ADDR_WIDTH_OR_ZERO_TRAP — 读写位宽/有符号风险（short 读外部 3x/4x 无符号字）或缺失 0~0 未启用保护
"""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

_IO_CALL_RE = re.compile(
    r"\b(GetData|SetData)\s*\(\s*([^,]+?)\s*,\s*\"([^\"]+)\"\s*,\s*([A-Za-z0-9_]+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)",
    re.IGNORECASE,
)
_DECL_VAR_RE = re.compile(
    r"^\s*(unsigned\s+short|unsigned\s+int|bool|short|int|float)\s+(.+)$",
    re.IGNORECASE | re.MULTILINE,
)


def _norm_addr(device: str, area: str, addr: int) -> str:
    dev = str(device or "Local HMI").strip()
    ar = str(area or "").strip().upper()
    if dev.lower() in ("local hmi", "local_hmi", "internal", ""):
        return f"{ar}{int(addr)}"
    return f"{dev}:{ar}{int(addr)}"


def _norm_ir_addr(raw: Any) -> str:
    s = str(raw or "").strip().replace(" ", "").replace("-", "")
    m = re.fullmatch(r"([A-Za-z0-9_]+?)(\d+)", s)
    if m:
        return f"{m.group(1).upper()}{int(m.group(2))}"
    return s.upper()


def _parse_macro_io(code: str) -> dict[str, Any]:
    """提取宏中所有声明变量类型、读寄存器集与写寄存器集。"""
    clean = re.sub(r"//.*$", "", code or "", flags=re.MULTILINE)
    var_types: dict[str, str] = {}
    for m in _DECL_VAR_RE.finditer(clean):
        vt = re.sub(r"\s+", " ", m.group(1).lower())
        for item in m.group(2).split(","):
            name = re.sub(r"\[.*$", "", item.strip())
            if name:
                var_types[name] = vt

    reads: set[str] = set()
    writes: set[str] = set()
    read_bindings: list[dict[str, Any]] = []
    for m in _IO_CALL_RE.finditer(clean):
        fn = m.group(1).lower()
        target = re.sub(r"\[.*$", "", m.group(2).strip())
        dev = m.group(3).strip()
        area = m.group(4).strip().upper()
        base = int(m.group(5))
        cnt = int(m.group(6))
        for k in range(max(1, min(cnt, 256))):
            key = _norm_addr(dev, area, base + k)
            if fn == "getdata":
                reads.add(key)
                read_bindings.append({"var": target, "vtype": var_types.get(target, ""), "device": dev, "area": area, "addr": key})
            else:
                writes.add(key)

    return {
        "var_types": var_types,
        "reads": sorted(reads),
        "writes": sorted(writes),
        "read_bindings": read_bindings,
    }


def audit_project_races(ir: dict[str, Any]) -> dict[str, Any]:
    """对工程 IR 执行竞态与读写依赖图静态体检。"""
    sub = ir.get("subsystems") or {}
    macros_raw = sub.get("macros") or []
    issues: list[dict[str, Any]] = []

    macro_infos: list[dict[str, Any]] = []
    writers_by_addr: dict[str, list[dict[str, Any]]] = defaultdict(list)
    readers_by_addr: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for idx, m in enumerate(macros_raw):
        name = str(m.get("name") or m.get("id") or f"Macro_{idx}")
        code = str(m.get("source") or m.get("code") or "")
        periodic = bool(m.get("periodic") or m.get("trigger") == "periodic" or int(m.get("period_ms") or m.get("periodic_ms") or 0) > 0)
        io = _parse_macro_io(code)
        info = {
            "name": name,
            "periodic": periodic,
            "reads": io["reads"],
            "writes": io["writes"],
            "read_bindings": io["read_bindings"],
            "code": code,
        }
        macro_infos.append(info)
        for a in io["writes"]:
            writers_by_addr[a].append(info)
        for a in io["reads"]:
            readers_by_addr[a].append(info)

    # 1. MULTI_WRITER_CONFLICT: 两个独立周期宏同时写同一寄存器
    for addr, wr_list in sorted(writers_by_addr.items()):
        periodic_writers = [w for w in wr_list if w["periodic"]]
        distinct_names = sorted({w["name"] for w in periodic_writers})
        if len(distinct_names) >= 2:
            issues.append({
                "code": "MULTI_WRITER_CONFLICT",
                "severity": "error",
                "address": addr,
                "macros": distinct_names,
                "title": f"同寄存器多写冲突：{addr}",
                "detail": f"多个独立周期宏 ({', '.join(distinct_names)}) 同时写 {addr}，可能相互覆盖造成数值/状态抖动。",
                "suggestion": f"合并对 {addr} 的写入至单一调度宏，或增加互斥条件位。",
            })

    # 2. ASYNC_VISIBILITY_RACE: 控件显隐位与状态位由两个不同周期宏异步写入
    reported_vis_pairs: set[tuple[str, str, str, str]] = set()
    for win in ir.get("windows") or []:
        if win.get("window_group") == "system":
            continue
        wid = win.get("id")
        for wg in (win.get("widgets") or win.get("objects") or []):
            props = wg.get("props") or {}
            binding = wg.get("binding") if isinstance(wg.get("binding"), dict) else {}
            state_addr = _norm_ir_addr(wg.get("address") or binding.get("address") or "")
            vis_raw = wg.get("visibility_address") or props.get("visibility_address") or props.get("vis_addr") or ""
            vis_addr = _norm_ir_addr(vis_raw)
            if not state_addr or not vis_addr or state_addr == vis_addr:
                continue
            state_writers = [w for w in writers_by_addr.get(state_addr, []) if w["periodic"]]
            vis_writers = [w for w in writers_by_addr.get(vis_addr, []) if w["periodic"]]
            for sw in state_writers:
                for vw in vis_writers:
                    if sw["name"] == vw["name"]:
                        continue
                    sig = (str(wid), state_addr, vis_addr, "|".join(sorted([sw["name"], vw["name"]])))
                    if sig in reported_vis_pairs:
                        continue
                    reported_vis_pairs.add(sig)
                    issues.append({
                        "code": "ASYNC_VISIBILITY_RACE",
                        "severity": "warning",
                        "window_id": wid,
                        "widget_id": wg.get("id"),
                        "state_address": state_addr,
                        "visibility_address": vis_addr,
                        "macros": [vw["name"], sw["name"]],
                        "title": f"跨宏显隐竞态：{vis_addr} ↔ {state_addr}",
                        "detail": (
                            f"W{wid}.{wg.get('id')} 显隐位 {vis_addr} 由周期宏 {vw['name']} 写入，"
                            f"而状态/结果位 {state_addr} 由另一周期宏 {sw['name']} 写入，存在先闪旧状态再跳新状态的竞态风险。"
                        ),
                        "suggestion": f"合并 {vw['name']} 与 {sw['name']} 至同拍宏，先写状态位 {state_addr}，再开启显隐位 {vis_addr}。",
                    })

    # 3. ADDR_WIDTH_OR_ZERO_TRAP: signed short 读取外部 3x/4x 无符号字 或 缺失 0~0 未启用保护
    for info in macro_infos:
        code = info["code"]
        has_zero_guard = bool(re.search(r"==\s*0|>\s*0|<>\s*0|!=\s*0", code))
        for rb in info["read_bindings"]:
            if rb["area"] in ("3X", "4X") and rb["vtype"] == "short":
                issues.append({
                    "code": "ADDR_WIDTH_OR_ZERO_TRAP",
                    "severity": "warning",
                    "macro": info["name"],
                    "address": rb["addr"],
                    "var": rb["var"],
                    "title": f"有符号/无符号位宽错配风险：{rb['var']} ← {rb['addr']}",
                    "detail": (
                        f"宏 {info['name']} 使用有符号 short 变量 {rb['var']} 读取外部无符号字 {rb['addr']}，"
                        "当数值 > 32767 时会被误判为负数导致比较反转。"
                    ),
                    "suggestion": f"将 {rb['var']} 改为 unsigned short（并检查 min/max 0~0 未启用保护）。",
                })
                break
        if re.search(r"\b(min|max|lo|hi|low|high)\b", code, re.IGNORECASE) and not has_zero_guard:
            issues.append({
                "code": "ADDR_WIDTH_OR_ZERO_TRAP",
                "severity": "warning",
                "macro": info["name"],
                "title": f"范围判定缺少 0~0 未启用保护：{info['name']}",
                "detail": f"宏 {info['name']} 包含 min/max 范围比较，但未检测到 0~0（未启用通道）跳过保护。",
                "suggestion": "在比较前增加 `if min == 0 and max == 0 then` 跳过逻辑，避免未接通道误判 FAIL。",
            })

    return {
        "ok": len(issues) == 0,
        "issue_count": len(issues),
        "error_count": sum(1 for i in issues if i["severity"] == "error"),
        "warning_count": sum(1 for i in issues if i["severity"] == "warning"),
        "issues": issues,
        "graph": {
            "macro_count": len(macro_infos),
            "written_addresses": sorted(writers_by_addr.keys()),
            "read_addresses": sorted(readers_by_addr.keys()),
        },
    }


__all__ = ["audit_project_races"]
