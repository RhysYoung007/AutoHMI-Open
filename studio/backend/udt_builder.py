# -*- coding: utf-8 -*-
"""CODESYS UDT 结构体智能聚类、cMT3169X (1920x1080) 一键建屏与缺失符号标签模糊修复推荐。"""
from __future__ import annotations

import difflib
from collections import defaultdict
from typing import Any

from .ir_schema import make_empty_ir, normalize_ir


def _udt_group_key(name: str) -> str:
    parts = [p for p in str(name or "").split(".") if p]
    if len(parts) >= 3:
        return ".".join(parts[:2])
    if len(parts) == 2:
        return parts[0]
    return "Global"


_SEMANTIC_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("安全联锁", ("急停", "安全", "联锁", "estop", "e_stop", "safety", "emo", "guard")),
    ("报警故障", ("报警", "故障", "告警", "alarm", "alm", "err", "fault", "warn")),
    ("气阀控制", ("阀", "valve", "vlv")),
    ("气缸动作", ("气缸", "cyl", "夹紧", "顶升")),
    ("伺服驱动", ("伺服", "电机", "轴", "servo", "motor", "axis")),
    ("温度加热", ("温", "加热", "冷却", "temp", "heat", "pid")),
    ("张力速度", ("张力", "速度", "tension", "speed", "vel")),
)


def _semantic_subkey(name: str) -> str:
    nl = str(name or "").lower()
    for label, kws in _SEMANTIC_RULES:
        if any(kw in nl for kw in kws):
            return label
    return ""


def cluster_tags_by_udt(rows: list[dict[str, Any]], *, page: int = 1, page_size: int = 40, max_per_group: int = 24) -> dict[str, Any]:
    """按 UDT 前缀 + 工控语义二级聚类，并对超过 max_per_group(默认24) 的大组自动编号分段分页。"""
    primary: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows or []:
        name = str(r.get("name") or "").strip()
        if not name:
            continue
        base = _udt_group_key(name)
        sem = _semantic_subkey(name)
        key = f"{base} · {sem}" if sem else base
        primary[key].append(
            {
                "name": name,
                "data_type": str(r.get("data_type") or "INT16").upper(),
                "address": str(r.get("new_address") or r.get("address") or ""),
            }
        )

    # 二级自动分段：保证每页严格 <= max_per_group (默认 24 点)，绝不把 900 个点糊在一页
    cap = max(1, min(64, int(max_per_group)))
    paged_groups: list[tuple[str, list[dict[str, Any]]]] = []
    for gname, items in sorted(primary.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        if len(items) <= cap:
            paged_groups.append((gname, items))
        else:
            total_parts = (len(items) + cap - 1) // cap
            for p_idx in range(total_parts):
                lo = p_idx * cap
                hi = min(len(items), lo + cap)
                paged_groups.append((f"{gname} [{lo + 1:03d}-{hi:03d}]", items[lo:hi]))

    summaries = []
    for gname, items in paged_groups:
        bit_cnt = sum(1 for x in items if x["data_type"] in ("BOOL", "BIT"))
        word_cnt = len(items) - bit_cnt
        summaries.append(
            {
                "group": gname,
                "count": len(items),
                "bit_count": bit_cnt,
                "word_count": word_cnt,
                "samples": items[:6],
                "items": items,
            }
        )

    total = len(summaries)
    ps = max(1, min(200, int(page_size)))
    pg = max(1, int(page))
    start = (pg - 1) * ps
    end = start + ps
    return {
        "ok": True,
        "total_tags": sum(len(v) for v in primary.values()),
        "total_groups": total,
        "page": pg,
        "page_size": ps,
        "max_per_group": cap,
        "groups": summaries[start:end],
    }


def build_cmt3169x_ir_from_udt(
    rows: list[dict[str, Any]],
    *,
    project_name: str = "UDT_cMT3169X_Project",
    max_windows: int = 8,
    max_widgets_per_win: int = 24,
) -> dict[str, Any]:
    """根据 UDT 二级语义分页聚类点表一键生成 cMT3169X (1920x1080) 标准 WeinviewStudio IR 工程（每页 ≤24 点）。"""
    cap = min(24, max(1, int(max_widgets_per_win)))
    clustered = cluster_tags_by_udt(rows, page=1, page_size=max_windows, max_per_group=cap)
    ir = make_empty_ir(title=project_name, width=1920, height=1080)
    ir["project"]["model"] = "cMT3169X"
    ir["project"]["model_id"] = 158
    ir["windows"] = []

    for idx, grp in enumerate(clustered["groups"]):
        wid = 10 + idx
        widgets: list[dict[str, Any]] = []
        g_members = grp.get("items") or []
        cols = 4
        cell_w, cell_h = 440, 120
        start_x, start_y = 60, 100
        for j, m in enumerate(g_members[:cap]):
            col = j % cols
            row_i = j // cols
            x = start_x + col * (cell_w + 20)
            y = start_y + row_i * (cell_h + 20)
            dt = str(m.get("data_type") or "INT16").upper()
            is_bit = dt in ("BOOL", "BIT")
            short_lbl = str(m.get("name") or "").split(".")[-1][:20]
            addr = str(m.get("address") or m.get("new_address") or (f"LB{100 + j}" if is_bit else f"LW{100 + j * 2}"))
            widgets.append(
                {
                    "id": f"w{wid}_udt_{j}",
                    "kind": "bit_lamp" if is_bit else "numeric_display",
                    "rect": [x, y, cell_w - 40, 64],
                    "address": addr,
                    "props": {"label": short_lbl, "data_type": dt, "udt_group": grp["group"]},
                }
            )
        ir["windows"].append(
            {
                "id": wid,
                "title": grp["group"].split(".")[-1][:18] or f"UDT_{wid}",
                "window_group": "normal",
                "width": 1920,
                "height": 1080,
                "widgets": widgets,
            }
        )

    return normalize_ir(ir)


def suggest_missing_tag_fixes(
    project_tags: list[str],
    reference_tags: list[str],
    *,
    top_k: int = 3,
    min_score: float = 0.35,
) -> dict[str, Any]:
    """检测缺失/悬空符号标签并基于相似度返回 Top-K 模糊修复候选。"""
    ref_clean = sorted({str(t).strip() for t in reference_tags if str(t).strip()})
    ref_set = {t.lower(): t for t in ref_clean}
    missing: list[dict[str, Any]] = []

    seen: set[str] = set()
    for raw_t in project_tags:
        t = str(raw_t).strip()
        if not t or t in seen:
            continue
        seen.add(t)
        if t.lower() in ref_set:
            continue
        scored = []
        tl = t.lower()
        for cand in ref_clean:
            score = difflib.SequenceMatcher(None, tl, cand.lower()).ratio()
            if score >= min_score:
                scored.append((score, cand))
        scored.sort(key=lambda x: (-x[0], x[1]))
        candidates = [{"tag": c, "score": round(s, 3)} for s, c in scored[:top_k]]
        missing.append({"missing_tag": t, "candidates": candidates})

    return {
        "ok": True,
        "reference_count": len(ref_clean),
        "missing_count": len(missing),
        "items": missing,
    }
