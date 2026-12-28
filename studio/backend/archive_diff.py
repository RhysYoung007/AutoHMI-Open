# -*- coding: utf-8 -*-
"""双工程视觉 + 逻辑全量 Diff 引擎（Git Diff for HMI，100% Clean-Room，离线零外链）。"""
from __future__ import annotations

import difflib
import html
import time
from typing import Any


def _esc(val: Any) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def _match_controls(base_objs: list[dict[str, Any]], tgt_objs: list[dict[str, Any]]) -> list[tuple[dict[str, Any] | None, dict[str, Any] | None]]:
    """按 ID + (part_type, address, text) + 空间近邻智能对齐，避免增删控件引发假级联差异。"""
    pairs: list[tuple[dict[str, Any] | None, dict[str, Any] | None]] = []
    used_b: set[int] = set()
    used_t: set[int] = set()

    # 第 1 轮：同 part_type 且同 id（且距离不太离谱或地址一致）
    t_by_id = {o.get("id"): i for i, o in enumerate(tgt_objs)}
    for bi, bo in enumerate(base_objs):
        ti = t_by_id.get(bo.get("id"))
        if ti is not None and ti not in used_t and tgt_objs[ti].get("part_type") == bo.get("part_type"):
            pairs.append((bo, tgt_objs[ti]))
            used_b.add(bi)
            used_t.add(ti)

    # 第 2 轮：未匹配项按 (part_type, address, text) 精确特征匹配
    for bi, bo in enumerate(base_objs):
        if bi in used_b:
            continue
        sig_b = (bo.get("part_type"), bo.get("address") or "", bo.get("text") or "")
        for ti, to in enumerate(tgt_objs):
            if ti in used_t:
                continue
            sig_t = (to.get("part_type"), to.get("address") or "", to.get("text") or "")
            if sig_b == sig_t and (sig_b[1] or sig_b[2]):
                pairs.append((bo, to))
                used_b.add(bi)
                used_t.add(ti)
                break

    # 第 3 轮：未匹配项按同 part_type 且中心点最近 (<40px) 配对
    for bi, bo in enumerate(base_objs):
        if bi in used_b:
            continue
        best_ti = None
        best_dist = 40.0
        for ti, to in enumerate(tgt_objs):
            if ti in used_t or to.get("part_type") != bo.get("part_type"):
                continue
            dist = abs(int(bo.get("x", 0)) - int(to.get("x", 0))) + abs(int(bo.get("y", 0)) - int(to.get("y", 0)))
            if dist < best_dist:
                best_dist = dist
                best_ti = ti
        if best_ti is not None:
            pairs.append((bo, tgt_objs[best_ti]))
            used_b.add(bi)
            used_t.add(best_ti)

    for bi, bo in enumerate(base_objs):
        if bi not in used_b:
            pairs.append((bo, None))
    for ti, to in enumerate(tgt_objs):
        if ti not in used_t:
            pairs.append((None, to))
    return pairs


def diff_archives(base_state: dict[str, Any], target_state: dict[str, Any]) -> dict[str, Any]:
    """输出 6 维全量 Diff：窗口、控件、报警、宏（逐行）、PNG 原图、摘要。"""
    bsc = base_state.get("scene") or {}
    tsc = target_state.get("scene") or {}

    # 1. 窗口 Diff
    b_wins = {int(w["id"]): w for w in (bsc.get("windows") or [])}
    t_wins = {int(w["id"]): w for w in (tsc.get("windows") or [])}
    win_diffs: list[dict[str, Any]] = []
    ctrl_diffs: list[dict[str, Any]] = []

    for wid in sorted(set(b_wins) | set(t_wins)):
        bw = b_wins.get(wid)
        tw = t_wins.get(wid)
        if bw and not tw:
            win_diffs.append({"winId": wid, "status": "removed", "detail": f"删除窗口 {bw.get('name', '')}"})
            continue
        if tw and not bw:
            win_diffs.append({"winId": wid, "status": "added", "detail": f"新增窗口 {tw.get('name', '')}"})
            continue
        assert bw is not None and tw is not None
        for fld in ("name", "bg_color", "underlay_slots"):
            if bw.get(fld) != tw.get(fld):
                win_diffs.append({"winId": wid, "status": "modified", "field": fld, "old": bw.get(fld), "new": tw.get(fld)})

        # 2. 控件智能对齐 Diff
        pairs = _match_controls(bw.get("objects") or [], tw.get("objects") or [])
        for bo, to in pairs:
            if bo and not to:
                ctrl_diffs.append({
                    "winId": wid,
                    "objId": bo.get("id"),
                    "kind": bo.get("kind"),
                    "status": "removed",
                    "old": {"x": bo.get("x"), "y": bo.get("y"), "w": bo.get("w"), "h": bo.get("h"), "text": bo.get("text"), "address": bo.get("address")},
                    "new": None,
                    "fields": ["removed"],
                })
                continue
            if to and not bo:
                ctrl_diffs.append({
                    "winId": wid,
                    "objId": to.get("id"),
                    "kind": to.get("kind"),
                    "status": "added",
                    "old": None,
                    "new": {"x": to.get("x"), "y": to.get("y"), "w": to.get("w"), "h": to.get("h"), "text": to.get("text"), "address": to.get("address")},
                    "fields": ["added"],
                })
                continue
            assert bo is not None and to is not None
            changed_fields = []
            for f in ("x", "y", "w", "h", "text", "address", "preview_image"):
                if (bo.get(f) or "") != (to.get(f) or ""):
                    changed_fields.append(f)
            if changed_fields:
                ctrl_diffs.append({
                    "winId": wid,
                    "objId": to.get("id"),
                    "kind": to.get("kind"),
                    "status": "modified",
                    "fields": changed_fields,
                    "old": {f: bo.get(f) for f in ("x", "y", "w", "h", "text", "address", "preview_image")},
                    "new": {f: to.get(f) for f in ("x", "y", "w", "h", "text", "address", "preview_image")},
                })

    # 3. 报警 Diff
    b_alm = {int(a.get("event_id", i)): a for i, a in enumerate(bsc.get("alarms") or [])}
    t_alm = {int(a.get("event_id", i)): a for i, a in enumerate(tsc.get("alarms") or [])}
    alarm_diffs: list[dict[str, Any]] = []
    for eid in sorted(set(b_alm) | set(t_alm)):
        ba, ta = b_alm.get(eid), t_alm.get(eid)
        if ba and not ta:
            alarm_diffs.append({"event_id": eid, "status": "removed", "old": ba.get("message"), "new": None})
        elif ta and not ba:
            alarm_diffs.append({"event_id": eid, "status": "added", "old": None, "new": ta.get("message")})
        elif ba and ta and (ba.get("message") != ta.get("message") or ba.get("trigger_type") != ta.get("trigger_type")):
            alarm_diffs.append({"event_id": eid, "status": "modified", "old": ba.get("message"), "new": ta.get("message")})

    # 4. 宏代码逐行 Diff
    b_mac = {int(m.get("sequence", i)): m for i, m in enumerate(bsc.get("macros") or [])}
    t_mac = {int(m.get("sequence", i)): m for i, m in enumerate(tsc.get("macros") or [])}
    macro_diffs: list[dict[str, Any]] = []
    for seq in sorted(set(b_mac) | set(t_mac)):
        bm, tm = b_mac.get(seq), t_mac.get(seq)
        if bm and not tm:
            macro_diffs.append({"sequence": seq, "name": bm.get("name"), "status": "removed", "unified": ""})
        elif tm and not bm:
            macro_diffs.append({"sequence": seq, "name": tm.get("name"), "status": "added", "unified": ""})
        elif bm and tm and (bm.get("source") or "") != (tm.get("source") or ""):
            ud = "".join(
                difflib.unified_diff(
                    (bm.get("source") or "").splitlines(keepends=True),
                    (tm.get("source") or "").splitlines(keepends=True),
                    fromfile=f"base:{bm.get('name')}",
                    tofile=f"target:{tm.get('name')}",
                )
            )
            macro_diffs.append({"sequence": seq, "name": tm.get("name"), "status": "modified", "unified": ud})

    # 5. PNG 原图 SHA-256 Diff
    b_pics = {it["guid"]: it["sha256"] for it in (bsc.get("pictures_index", {}).get("items") or [])}
    t_pics = {it["guid"]: it["sha256"] for it in (tsc.get("pictures_index", {}).get("items") or [])}
    pic_added = sorted(set(t_pics) - set(b_pics))
    pic_removed = sorted(set(b_pics) - set(t_pics))
    pic_changed = sorted(g for g in (set(b_pics) & set(t_pics)) if b_pics[g] != t_pics[g])
    pic_identical = len(set(b_pics) & set(t_pics)) - len(pic_changed)

    total_changes = len(win_diffs) + len(ctrl_diffs) + len(alarm_diffs) + len(macro_diffs) + len(pic_added) + len(pic_removed) + len(pic_changed)
    return {
        "ok": True,
        "base": {"file_name": base_state.get("file_name"), "sha256": (base_state.get("native") or {}).get("sha256")},
        "target": {"file_name": target_state.get("file_name"), "sha256": (target_state.get("native") or {}).get("sha256")},
        "summary": {
            "total_changes": total_changes,
            "identical": total_changes == 0,
            "window_changes": len(win_diffs),
            "control_changes": len(ctrl_diffs),
            "alarm_changes": len(alarm_diffs),
            "macro_changes": len(macro_diffs),
            "png_added": len(pic_added),
            "png_removed": len(pic_removed),
            "png_changed": len(pic_changed),
            "png_identical": pic_identical,
            "png_total_base": len(b_pics),
            "png_total_target": len(t_pics),
        },
        "windows": win_diffs,
        "controls": ctrl_diffs,
        "alarms": alarm_diffs,
        "macros": macro_diffs,
        "pictures": {"added": pic_added, "removed": pic_removed, "changed": pic_changed},
    }


def generate_diff_report_html(diff_res: dict[str, Any]) -> str:
    """生成 100% 离线单文件可打印《双版本变更比对报告 HTML》（零外链）。"""
    s = diff_res.get("summary") or {}
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    ctrl_rows = "".join(
        f"<tr><td class='mono'>W{_esc(c['winId'])} · {_esc(c['objId'])}</td>"
        f"<td>{_esc(c['kind'])}</td><td>{_esc(c['status'])}</td>"
        f"<td class='mono'>{_esc(','.join(c.get('fields') or []))}</td>"
        f"<td class='old'>{_esc((c.get('old') or {}).get('text') or (c.get('old') or {}).get('address') or '')}</td>"
        f"<td class='new'>{_esc((c.get('new') or {}).get('text') or (c.get('new') or {}).get('address') or '')}</td></tr>"
        for c in (diff_res.get("controls") or [])
    ) or "<tr><td colspan='6'>无控件差异</td></tr>"

    alm_rows = "".join(
        f"<tr><td class='mono'>{_esc(a['event_id'])}</td><td>{_esc(a['status'])}</td>"
        f"<td class='old'>{_esc(a.get('old') or '')}</td><td class='new'>{_esc(a.get('new') or '')}</td></tr>"
        for a in (diff_res.get("alarms") or [])
    ) or "<tr><td colspan='4'>无报警差异</td></tr>"

    mac_blocks = "".join(
        f"<pre class='code'>{_esc(m.get('unified') or m.get('name'))}</pre>"
        for m in (diff_res.get("macros") or [])
    ) or "<p>无宏代码差异</p>"

    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8" />
<title>HMI 双版本变更比对报告</title>
<style>
  body {{ font-family: "Microsoft YaHei", system-ui, sans-serif; color: #0F172A; background: #F8FAFC; padding: 24px; margin: 0; }}
  .wrap {{ max-width: 1080px; margin: 0 auto; }}
  .card {{ background: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 8px; padding: 16px; margin-bottom: 14px; }}
  .kpis {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; }}
  .kpi {{ background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 6px; padding: 10px; }}
  .kpi-v {{ font-size: 18px; font-weight: 700; font-family: Consolas, monospace; margin-top: 4px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 12px; }}
  th, td {{ border-bottom: 1px solid #E2E8F0; padding: 7px 8px; text-align: left; }}
  th {{ background: #F1F5F9; }}
  .mono {{ font-family: Consolas, monospace; font-size: 11.5px; }}
  .old {{ color: #DC2626; }} .new {{ color: #059669; font-weight: 600; }}
  .code {{ background: #0F172A; color: #E2E8F0; padding: 10px; border-radius: 6px; overflow-x: auto; font-family: Consolas, monospace; font-size: 11.5px; }}
</style></head><body><div class="wrap">
  <h1>HMI 双版本变更比对报告</h1>
  <p class="mono">Base: {_esc((diff_res.get('base') or {}).get('file_name'))} vs Target: {_esc((diff_res.get('target') or {}).get('file_name'))} · {_esc(now)}</p>
  <div class="card"><div class="kpis">
    <div class="kpi">总变更项<div class="kpi-v">{_esc(s.get('total_changes', 0))}</div></div>
    <div class="kpi">控件差异<div class="kpi-v">{_esc(s.get('control_changes', 0))}</div></div>
    <div class="kpi">报警 / 宏差异<div class="kpi-v">{_esc(s.get('alarm_changes', 0))} / {_esc(s.get('macro_changes', 0))}</div></div>
    <div class="kpi">PNG 零变化<div class="kpi-v">{_esc(s.get('png_identical', 0))}/{_esc(s.get('png_total_base', 0))}</div></div>
  </div></div>
  <div class="card"><h2>控件差异明细</h2><table><thead><tr><th>位置</th><th>类型</th><th>状态</th><th>变更字段</th><th>旧值</th><th>新值</th></tr></thead><tbody>{ctrl_rows}</tbody></table></div>
  <div class="card"><h2>报警差异明细</h2><table><thead><tr><th>ID</th><th>状态</th><th>旧词条</th><th>新词条</th></tr></thead><tbody>{alm_rows}</tbody></table></div>
  <div class="card"><h2>宏代码逐行 Diff</h2>{mac_blocks}</div>
</div></body></html>"""
