# -*- coding: utf-8 -*-
"""P4-4：单文件可交互 HTML 演示屏导出器（纯静态、零外部 CDN、UTF-8 无 BOM）。"""
from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

from .ir_schema import normalize_ir


def export_html_demo(ir: dict[str, Any], out_path: Path) -> dict[str, Any]:
    """导出零外链单文件可交互 HTML 演示屏（支持切页、双态按钮点击与模拟曲线）。"""
    norm = normalize_ir(ir)
    title = str(norm["project"].get("title") or "HMI 演示屏")
    res = norm["project"]["resolution"]
    w, h = int(res["width"]), int(res["height"])

    # 仅导出 normal + popup 页面
    demo_windows = [win for win in norm["windows"] if win.get("window_group") != "system"]
    payload_json = json.dumps(
        {
            "title": title,
            "width": w,
            "height": h,
            "strings": norm.get("subsystems", {}).get("strings") or [],
            "windows": demo_windows,
        },
        ensure_ascii=False,
    ).replace("</", "<\\/")

    doc = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>{html.escape(title)} · 可交互演示屏</title>
<style>
*{{box-sizing:border-box}}
body{{margin:0;font-family:"Microsoft YaHei",system-ui,sans-serif;background:#0f172a;color:#f8fafc;display:flex;flex-direction:column;align-items:center;min-height:100vh;padding:12px}}
.bar{{width:100%;max-width:{w}px;display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;font-size:13px}}
.bar button{{padding:5px 10px;border:1px solid #334155;background:#1e293b;color:#f8fafc;border-radius:6px;cursor:pointer}}
.stage-wrap{{width:100%;max-width:{w}px;aspect-ratio:{w}/{h};position:relative;overflow:hidden;border:2px solid #005BAC;border-radius:8px;background:#F3F6FA;box-shadow:0 12px 32px rgba(0,0,0,.4)}}
.stage{{position:absolute;left:0;top:0;width:{w}px;height:{h}px;transform-origin:top left}}
.widget{{position:absolute;display:flex;align-items:center;justify-content:center;text-align:center;user-select:none;overflow:hidden;font-family:"Microsoft YaHei",sans-serif}}
.btn-live{{cursor:pointer;border:1px solid rgba(255,255,255,.35);transition:filter .15s}}
.btn-live:active{{filter:brightness(.88)}}
.tabs{{width:100%;max-width:{w}px;display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}}
.tab{{padding:5px 10px;border-radius:6px;border:1px solid #334155;background:#1e293b;color:#cbd5e1;cursor:pointer;font-size:12px}}
.tab.active{{background:#005BAC;color:#fff;border-color:#0A74DA}}
</style>
</head>
<body>
<div class="bar">
  <strong id="hdr-title">{html.escape(title)}</strong>
  <div style="display:flex;gap:6px">
    <button id="alarm-btn">报警态: 关</button>
    <button id="lang-btn">L1 简体中文</button>
  </div>
</div>
<div class="stage-wrap" id="wrap"><div class="stage" id="stage"></div></div>
<div class="tabs" id="tabs"></div>
<script>
const DATA = {payload_json};
let curWinId = DATA.windows[0] ? DATA.windows[0].id : 10;
const LANGS = [["zh_CN", "L1 简体中文"], ["en_US", "L2 English"], ["ko_KR", "L3 한국어"], ["ja_JP", "L4 日本語"]];
let langIdx = 0;
let lang = "zh_CN";
let alarmMode = false;
const states = {{}};
const strMap = {{}};
for (const s of DATA.strings) strMap[s.key] = s;
function resolveText(props, fallback) {{
  const lk = (props.label_key || "").replace(/^String:\\/\\//, "");
  if (lk && strMap[lk]) return strMap[lk][lang] || fallback;
  return fallback;
}}
function fit() {{
  const wrap = document.getElementById("wrap");
  const st = document.getElementById("stage");
  st.style.transform = "scale(" + (wrap.clientWidth / DATA.width) + ")";
}}
function drawChartSvg(w, h) {{
  const pts = [];
  for (let i = 0; i < 16; i++) {{
    const x = Math.round(i * ((w - 28) / 15)) + 14;
    const y = Math.round(h * 0.62 - Math.sin(i * 0.55 + Date.now() / 800) * (h * 0.16));
    pts.push(x + "," + y);
  }}
  return `<svg width="${{w}}" height="${{h}}" viewBox="0 0 ${{w}} ${{h}}"><polyline fill="none" stroke="#005BAC" stroke-width="2.5" points="${{pts.join(" ")}}"/></svg>`;
}}
function render() {{
  const win = DATA.windows.find(x => x.id === curWinId) || DATA.windows[0];
  const st = document.getElementById("stage");
  st.innerHTML = "";
  st.style.background = win.background || "#F3F6FA";
  for (const w of win.widgets) {{
    const [x1, y1, x2, y2] = w.rect;
    const bw = Math.max(8, x2 - x1), bh = Math.max(8, y2 - y1);
    const p = w.props || {{}};
    const el = document.createElement("div");
    el.className = "widget";
    el.style.cssText = `left:${{x1}}px;top:${{y1}}px;width:${{bw}}px;height:${{bh}}px;font-size:${{p.font_size||15}}px;border-radius:${{p.corner_radius||4}}px;font-weight:${{p.bold?"700":"400"}};`;
    if (w.kind === "rectangle") {{
      el.style.background = p.fill_color || "#FFFFFF";
      el.style.border = `1px solid ${{p.border_color || "#CBD5E1"}}`;
    }} else if (w.kind === "text") {{
      el.style.color = p.text_color || "#0F172A";
      el.style.justifyContent = "flex-start";
      el.textContent = resolveText(p, p.text || "");
    }} else if (w.kind === "ellipse") {{
      el.style.background = p.fill_color || p.bg_color || "#EBF4FF";
      el.style.border = `1px solid ${{p.border_color || "#0A74DA"}}`;
      el.style.borderRadius = "50%";
      el.textContent = p.text || "";
    }} else if (w.kind === "line") {{
      el.style.background = p.border_color || "#94A3B8";
      el.style.height = Math.max(2, Math.min(bh, 4)) + "px";
    }} else if (w.kind === "navigation" || w.kind === "function_key" || w.kind === "login_button") {{
      el.classList.add("btn-live");
      el.style.background = p.bg_color || "#005BAC";
      el.style.color = p.text_color || "#FFFFFF";
      el.textContent = resolveText(p, p.label || (w.kind === "login_button" ? "用户登录" : "切页"));
      if (w.kind !== "login_button") el.onclick = () => {{ curWinId = Number(p.target_window || curWinId); render(); }};
    }} else if (w.kind === "language_switch_button") {{
      el.classList.add("btn-live");
      el.style.background = p.bg_color || "#0A74DA";
      el.style.color = "#FFFFFF";
      el.textContent = resolveText(p, p.label || "语言切换");
      el.onclick = () => {{ langIdx = (langIdx + 1) % LANGS.length; lang = LANGS[langIdx][0]; document.getElementById("lang-btn").textContent = LANGS[langIdx][1]; render(); }};
    }} else if (w.kind === "bit_switch" || w.kind === "toggle_switch" || w.kind === "set_bit" || w.kind === "multi_state_switch") {{
      const on = !!states[w.id];
      el.classList.add("btn-live");
      el.style.background = on ? (p.on_color || "#DC2626") : (p.off_color || "#16A34A");
      el.style.color = p.text_color || "#FFFFFF";
      el.textContent = resolveText(p, on ? (p.on_text || "ON") : (p.off_text || p.label || "OFF"));
      el.onclick = () => {{ states[w.id] = !states[w.id]; render(); }};
    }} else if (w.kind === "word_set" || w.kind === "set_word") {{
      el.classList.add("btn-live");
      el.style.background = p.bg_color || "#005BAC";
      el.style.color = p.text_color || "#FFFFFF";
      el.textContent = resolveText(p, p.label || "设定");
    }} else if (w.kind === "numeric_display" || w.kind === "numeric_input") {{
      el.style.background = p.bg_color || "#E2E8F0";
      el.style.color = p.text_color || "#005BAC";
      el.style.fontWeight = "700";
      const val = (25 + Math.sin(Date.now() / 1200 + x1) * 3.5).toFixed(1);
      el.textContent = val;
    }} else if (w.kind === "ascii_display" || w.kind === "ascii_input") {{
      el.style.background = p.bg_color || "#FFFFFF";
      el.style.border = "1px solid #CBD5E1";
      el.style.color = p.text_color || "#0F172A";
      el.textContent = resolveText(p, p.text || "ABC-123");
    }} else if (w.kind === "bar_graph" || w.kind === "bar_graph_h" || w.kind === "slider") {{
      el.style.background = "#FFFFFF";
      el.style.border = "1px solid #CBD5E1";
      const pct = Math.round(45 + Math.sin(Date.now() / 1100 + x1) * 30);
      if (w.kind === "bar_graph") {{
        el.innerHTML = `<div style="position:relative;width:100%;height:100%;background:#E2E8F0"><div style="position:absolute;left:0;right:0;bottom:0;height:${{pct}}%;background:#005BAC"></div><div style="position:relative;z-index:1;color:#0F172A;font-size:11px;font-weight:700">${{pct}}%</div></div>`;
      }} else {{
        el.innerHTML = `<div style="position:relative;width:100%;height:100%;background:#E2E8F0;display:flex;align-items:center"><div style="height:100%;width:${{pct}}%;background:#0A74DA"></div><span style="position:absolute;width:100%;text-align:center;color:#0F172A;font-size:11px;font-weight:700">${{p.label||""}} ${{pct}}%</span></div>`;
      }}
    }} else if (w.kind === "meter" || w.kind === "meter_display" || w.kind === "pie_chart") {{
      el.style.background = "#FFFFFF";
      el.style.border = "1px solid #CBD5E1";
      const r = Math.max(18, Math.min(bw, bh) * 0.36);
      el.innerHTML = `<svg width="${{bw}}" height="${{bh}}" viewBox="0 0 ${{bw}} ${{bh}}"><circle cx="${{bw/2}}" cy="${{bh/2}}" r="${{r}}" fill="#EBF4FF" stroke="#005BAC" stroke-width="6"/><text x="50%" y="52%" text-anchor="middle" fill="#005BAC" font-size="14" font-weight="700">${{w.kind==="pie_chart"?"65%":"72.5"}}</text></svg>`;
    }} else if (w.kind === "alarm_bar") {{
      el.style.background = alarmMode ? "#DC2626" : "#FEF2F2";
      el.style.border = "1px solid #DC2626";
      el.style.color = alarmMode ? "#FFFFFF" : "#B91C1C";
      el.style.fontWeight = "700";
      el.textContent = alarmMode ? "⚠ 报警激活：急停/超温触发，请检查!" : (p.text || "报警条：当前系统正常");
    }} else if (w.kind === "js_object") {{
      el.style.background = "#EFF6FF";
      el.style.border = "2px dashed #0A74DA";
      el.style.color = "#005BAC";
      el.style.fontWeight = "700";
      el.textContent = "JS 脚本元件 (0x68)";
    }} else if (w.kind === "trend_card" || w.kind === "trend_display") {{
      el.style.background = p.bg_color || "#FFFFFF";
      el.style.border = `1px solid ${{p.border_color || "#CBD5E1"}}`;
      el.style.flexDirection = "column";
      el.style.color = p.text_color || "#0F172A";
      el.innerHTML = `<div style="padding:6px;font-weight:700">${{p.title||"趋势"}}</div>${{drawChartSvg(bw, Math.max(40, bh - 36))}}`;
    }} else if (w.kind === "bit_lamp" || w.kind === "word_lamp") {{
      const isAlm = alarmMode && /alm|alarm|fault|err/i.test((w.id || "") + (w.address || ""));
      el.style.background = isAlm ? "#DC2626" : (p.off_color || "#475569");
      el.style.color = "#FFFFFF";
      el.textContent = isAlm ? "故障" : (p.off_text || "OFF");
    }} else {{
      el.style.background = p.bg_color || "#FFFFFF";
      el.style.border = "1px solid #CBD5E1";
      el.style.color = p.text_color || "#0F172A";
      el.textContent = p.label || p.title || w.kind;
    }}
    st.appendChild(el);
  }}
  const tabs = document.getElementById("tabs");
  tabs.innerHTML = "";
  for (const x of DATA.windows) {{
    const b = document.createElement("button");
    b.className = "tab" + (x.id === curWinId ? " active" : "");
    b.textContent = `${{x.id}} ${{x.title}}`;
    b.onclick = () => {{ curWinId = x.id; render(); }};
    tabs.appendChild(b);
  }}
  fit();
}}
document.getElementById("lang-btn").onclick = () => {{
  langIdx = (langIdx + 1) % LANGS.length;
  lang = LANGS[langIdx][0];
  document.getElementById("lang-btn").textContent = LANGS[langIdx][1];
  render();
}};
document.getElementById("alarm-btn").onclick = () => {{
  alarmMode = !alarmMode;
  document.getElementById("alarm-btn").textContent = alarmMode ? "报警态: 开" : "报警态: 关";
  render();
}};
window.addEventListener("resize", fit);
render();
setInterval(render, 1200);
</script>
</body>
</html>
"""
    raw = doc.encode("utf-8")
    out_path = Path(out_path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(raw)
    return {
        "ok": True,
        "path": str(out_path),
        "bytes": len(raw),
        "window_count": len(demo_windows),
        "zero_cdn": ("http://" not in doc.lower()) and ("https://" not in doc.lower()),
    }
