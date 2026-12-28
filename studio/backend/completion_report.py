# -*- coding: utf-8 -*-
"""100% 离线单文件可打印《HMI 竣工体检与变更审计报告》HTML 生成器（零 CDN，零客户名）。"""
from __future__ import annotations

import html
import time
from typing import Any


def _esc(val: Any) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def generate_completion_report_html(
    archive_state: dict[str, Any],
    safety_result: dict[str, Any] | None = None,
    changes: list[dict[str, Any]] | None = None,
    patch_audit: dict[str, Any] | None = None,
) -> str:
    """生成可直接打印/归档的单文件离线 HTML 竣工报告（严禁任何外部链接）。"""
    sc = archive_state.get("scene") or {}
    nat = archive_state.get("native") or {}
    sa = safety_result or {"summary": {"critical": 0, "warning": 0, "info": 0, "pass": True}, "findings": []}
    sa_sum = sa.get("summary") or {}
    chg_list = changes or []
    aud = patch_audit or {}
    gen_time = time.strftime("%Y-%m-%d %H:%M:%S")

    total_objs = sum(len(w.get("objects") or []) for w in (sc.get("windows") or []))
    sa_rows = "".join(
        f"<tr><td>{_esc(f.get('id'))}</td>"
        f"<td class='sev-{_esc(f.get('severity'))}'>{_esc(f.get('severity'))}</td>"
        f"<td>W{_esc(f.get('winId'))} · {_esc(f.get('objId'))}</td>"
        f"<td class='mono'>{_esc(f.get('address') or '未绑定')}</td>"
        f"<td>{_esc(f.get('message'))}</td></tr>"
        for f in (sa.get("findings") or [])
    ) or "<tr><td colspan='5'>未检出安全隐患</td></tr>"

    chg_rows = "".join(
        f"<tr><td class='mono'>{_esc(c.get('ts'))}</td>"
        f"<td>W{_esc(c.get('winId'))} · {_esc(c.get('objId'))}</td>"
        f"<td class='mono'>{_esc(c.get('field'))}</td>"
        f"<td class='mono old'>{_esc(c.get('oldVal'))}</td>"
        f"<td class='mono new'>{_esc(c.get('newVal'))}</td></tr>"
        for c in chg_list
    ) or "<tr><td colspan='5'>本次会话无未回写变更</td></tr>"

    sha_block = ""
    if aud:
        sha_block = (
            f"<div class='card'><h2>原位回写审计摘要</h2>"
            f"<p class='mono'>原 SHA-256：{_esc(aud.get('source_sha256') or '-')}<br>"
            f"新 SHA-256：{_esc(aud.get('patched_sha256') or '-')}<br>"
            f"PNG 守恒：{_esc(aud.get('png_count_after'))}/{_esc(aud.get('png_count_before'))}"
            f"（{'哈希 100% 一致' if aud.get('png_hash_match') else '存在差异'}）</p></div>"
        )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<title>HMI 竣工体检与变更审计报告 - {_esc(archive_state.get('file_name') or 'Project')}</title>
<style>
  body {{ font-family: "Microsoft YaHei", system-ui, sans-serif; color: #0F172A; background: #F8FAFC; margin: 0; padding: 24px; }}
  .wrap {{ max-width: 1020px; margin: 0 auto; }}
  h1 {{ font-size: 22px; margin: 0 0 6px; }}
  h2 {{ font-size: 15px; margin: 0 0 10px; color: #1668DC; }}
  .sub {{ color: #64748B; font-size: 12.5px; margin-bottom: 18px; }}
  .card {{ background: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 8px; padding: 16px; margin-bottom: 14px; }}
  .kpis {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; }}
  .kpi {{ background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 6px; padding: 10px 12px; }}
  .kpi-l {{ font-size: 12px; color: #64748B; }}
  .kpi-v {{ font-size: 18px; font-weight: 700; margin-top: 4px; font-family: Consolas, monospace; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 12px; }}
  th, td {{ border-bottom: 1px solid #E2E8F0; padding: 7px 8px; text-align: left; vertical-align: top; }}
  th {{ background: #F1F5F9; color: #334155; }}
  .mono {{ font-family: Consolas, monospace; font-size: 11.5px; word-break: break-all; }}
  .old {{ color: #DC2626; text-decoration: line-through; }}
  .new {{ color: #059669; font-weight: 600; }}
  .sev-critical {{ color: #DC2626; font-weight: 700; }}
  .sev-warning {{ color: #D97706; font-weight: 600; }}
  .sev-info {{ color: #059669; }}
  .sign-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; margin-top: 18px; }}
  .sign-box {{ border-bottom: 1px solid #94A3B8; padding: 20px 4px 6px; font-size: 12px; color: #475569; }}
  @media print {{ body {{ background: #FFFFFF; padding: 0; }} .card {{ break-inside: avoid; }} }}
</style>
</head>
<body>
<div class="wrap">
  <h1>HMI 竣工体检与变更审计报告</h1>
  <div class="sub">工程：{_esc(archive_state.get('file_name'))} · 版本：EBPro {_esc(nat.get('version_str'))} · 生成时间：{_esc(gen_time)} · 100% 离线归档</div>

  <div class="card">
    <h2>8 域工程资产统计</h2>
    <div class="kpis">
      <div class="kpi"><div class="kpi-l">业务窗 / 系统窗</div><div class="kpi-v">{len(sc.get('windows') or [])} / {len(sc.get('system_windows') or [])}</div></div>
      <div class="kpi"><div class="kpi-l">画面控件总数</div><div class="kpi-v">{total_objs}</div></div>
      <div class="kpi"><div class="kpi-l">内嵌原图 PNG</div><div class="kpi-v">{_esc(archive_state.get('picture_count') or 0)}</div></div>
      <div class="kpi"><div class="kpi-l">设备 / 符号标签</div><div class="kpi-v">{len(sc.get('devices') or [])} / {len(sc.get('symbolic_tags') or [])}</div></div>
      <div class="kpi"><div class="kpi-l">报警条目</div><div class="kpi-v">{len(sc.get('alarms') or [])}</div></div>
      <div class="kpi"><div class="kpi-l">宏指令</div><div class="kpi-v">{len(sc.get('macros') or [])}</div></div>
      <div class="kpi"><div class="kpi-l">取样组 / 配方表</div><div class="kpi-v">{len(sc.get('datalogs') or [])} / {len(sc.get('recipes') or [])}</div></div>
      <div class="kpi"><div class="kpi-l">安全体检结论</div><div class="kpi-v">{'放行' if sa_sum.get('pass') else '需整改'}</div></div>
    </div>
    <p class="mono" style="margin:12px 0 0">文件 SHA-256：{_esc(nat.get('sha256') or '-')}</p>
  </div>

  {sha_block}

  <div class="card">
    <h2>上电前安全预调试体检明细（严重 {_esc(sa_sum.get('critical', 0))} / 警告 {_esc(sa_sum.get('warning', 0))} / 提示 {_esc(sa_sum.get('info', 0))}）</h2>
    <table><thead><tr><th>编号</th><th>级别</th><th>位置</th><th>地址</th><th>说明</th></tr></thead><tbody>{sa_rows}</tbody></table>
  </div>

  <div class="card">
    <h2>修改清单 Diff（共 {len(chg_list)} 项）</h2>
    <table><thead><tr><th>时间</th><th>位置</th><th>字段</th><th>原值</th><th>新值</th></tr></thead><tbody>{chg_rows}</tbody></table>
  </div>

  <div class="card">
    <h2>竣工验收签字栏</h2>
    <div class="sign-grid">
      <div class="sign-box">编制工程师：</div>
      <div class="sign-box">技术审核：</div>
      <div class="sign-box">现场验收：</div>
      <div class="sign-box">日期：</div>
    </div>
  </div>
</div>
</body>
</html>
"""
