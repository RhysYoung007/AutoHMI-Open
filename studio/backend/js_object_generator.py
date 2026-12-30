# -*- coding: utf-8 -*-
"""P7B-3：cMT 官方 JS Object (0x68) 现代图表代码生成轨。

严格遵循 doc/03_协议与接口/js_object_sdk/（EBPro 6.10.02 cMT 原生 JS Object）：
  - 使用 driver.promises.getData / new Canvas() / MouseArea / MemoryStorage
  - 严禁混用 EBX 语法（如 ui.canvas / ebX / React / DOM）
  - 零外部 CDN
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .ir_schema import normalize_ir

JS_SUPPORTED_KINDS = frozenset(
    {"trend_card", "trend_display", "meter", "meter_display", "bar_graph", "bar_graph_h", "pie_chart", "js_object"}
)

# P7G1-1: 已完成 Clean-Room 互操作格式解析 Weintek PART_JS_OBJECT (0x68 / pt=104) 结构布局：
#   - 对象头: 0x01 0x80 0x68 0x05 0x00（无 0x80XX 隐式类引用，has_mfc=False）
#   - 坐标: <4H at offset 44（相对于 68 05 00）
#   - 脚本信封: b"co\x01\x00" + <I 16> + 16B 固定常量 + <I ct_len> + AES-128-ECB(utf8_js + b"T" + 0x00 pad) + 12B tail
#   - 密钥仅从环境变量 WEINVIEW_CMTP_AES_KEY 读取，严禁硬编码或打印
JS_OBJECT_MASTER_REQUIREMENTS: dict[str, Any] = {
    "binary_embed_supported": True,
    "part_type": 104,
    "part_type_hex": "0x68",
    "object_header_sig": "0x0180680500",
    "rect_offset": 44,
    "script_envelope": "co\\x01\\x00 + u32(16) + 16B_const + u32(ct_len) + AES-128-ECB(utf8_js + 'T' + null_pad) + 12B_tail",
    "scanned_demo_projects": 7,
    "scanned_vendor_files": 50,
    "samples_found": 2,
    "profile_file": "studio/backend/data/native_profiles/js_object_0x68_flat_492.bin",
    "required_master_samples": [],
}

# P7-G7: 4 套零外部依赖工控级 cMT JS Object (0x68) Canvas 模板
JS_STUDIO_TEMPLATES: list[dict[str, str]] = [
    {
        "id": "gauge_ring",
        "name": "工业圆环仪表盘",
        "category": "仪表监控",
        "description": "实时圆弧进度、报警阈值着色与中心大字读数",
        "code": (
            "var canvas = new Canvas();\n"
            "this.widget.add(canvas);\n"
            "var W = 420, H = 220, val = 72.5;\n"
            "var cx = W / 2, cy = H / 2 + 12, r = 74;\n"
            "canvas.fillStyle = '#0F172A'; canvas.fillRect(0, 0, W, H);\n"
            "canvas.fillStyle = '#005BAC'; canvas.fillRect(0, 0, W, 32);\n"
            "canvas.fillStyle = '#FFFFFF'; canvas.font = 'bold 14px Arial';\n"
            "canvas.fillText('主轴负载圆环仪表', 14, 21);\n"
            "canvas.lineWidth = 14; canvas.strokeStyle = '#334155';\n"
            "canvas.beginPath(); canvas.arc(cx, cy, r, Math.PI * 0.75, Math.PI * 2.25); canvas.stroke();\n"
            "canvas.strokeStyle = val >= 85 ? '#DC2626' : (val >= 70 ? '#F97316' : '#16A34A');\n"
            "canvas.beginPath(); canvas.arc(cx, cy, r, Math.PI * 0.75, Math.PI * (0.75 + 1.5 * val / 100)); canvas.stroke();\n"
            "canvas.fillStyle = '#F8FAFC'; canvas.font = 'bold 28px Arial'; canvas.textAlign = 'center';\n"
            "canvas.fillText(val.toFixed(1) + '%', cx, cy + 8);\n"
            "canvas.fillStyle = '#94A3B8'; canvas.font = '12px Arial';\n"
            "canvas.fillText('额定上限 85%', cx, cy + 32);\n"
        ),
    },
    {
        "id": "flow_arrow",
        "name": "产线流动工艺箭头",
        "category": "流程动画",
        "description": "多工位管路流向指示与启停状态高亮",
        "code": (
            "var canvas = new Canvas();\n"
            "this.widget.add(canvas);\n"
            "var W = 420, H = 160, running = true;\n"
            "canvas.fillStyle = '#F3F6FA'; canvas.fillRect(0, 0, W, H);\n"
            "canvas.strokeStyle = '#005BAC'; canvas.lineWidth = 2; canvas.strokeRect(1, 1, W - 2, H - 2);\n"
            "canvas.fillStyle = '#005BAC'; canvas.font = 'bold 14px Arial';\n"
            "canvas.fillText('工艺介质输送管路', 14, 26);\n"
            "var nodes = [{x:36,l:'供料'},{x:170,l:'涂布'},{x:304,l:'烘干'}];\n"
            "canvas.strokeStyle = running ? '#0A74DA' : '#94A3B8'; canvas.lineWidth = 6;\n"
            "canvas.beginPath(); canvas.moveTo(86, 86); canvas.lineTo(340, 86); canvas.stroke();\n"
            "for (var i = 0; i < 3; i++) {\n"
            "  var ax = 132 + i * 116;\n"
            "  canvas.fillStyle = running ? '#F97316' : '#64748B';\n"
            "  canvas.beginPath(); canvas.moveTo(ax, 76); canvas.lineTo(ax + 18, 86); canvas.lineTo(ax, 96); canvas.closePath(); canvas.fill();\n"
            "}\n"
            "for (var j = 0; j < nodes.length; j++) {\n"
            "  var n = nodes[j];\n"
            "  canvas.fillStyle = '#FFFFFF'; canvas.strokeStyle = '#005BAC'; canvas.lineWidth = 2;\n"
            "  canvas.fillRect(n.x, 60, 76, 52); canvas.strokeRect(n.x, 60, 76, 52);\n"
            "  canvas.fillStyle = '#0F172A'; canvas.font = 'bold 14px Arial'; canvas.textAlign = 'center';\n"
            "  canvas.fillText(n.l, n.x + 38, 91);\n"
            "}\n"
        ),
    },
    {
        "id": "oee_board",
        "name": "实时 OEE 效率看板",
        "category": "KPI 看板",
        "description": "时间稼动率 / 性能稼动率 / 良品率三柱对比与综合 OEE",
        "code": (
            "var canvas = new Canvas();\n"
            "this.widget.add(canvas);\n"
            "var W = 420, H = 220;\n"
            "var items = [{n:'稼动率',v:91,c:'#005BAC'},{n:'性能率',v:86,c:'#0A74DA'},{n:'良品率',v:98,c:'#16A34A'}];\n"
            "canvas.fillStyle = '#FFFFFF'; canvas.fillRect(0, 0, W, H);\n"
            "canvas.fillStyle = '#005BAC'; canvas.fillRect(0, 0, W, 34);\n"
            "canvas.fillStyle = '#FFFFFF'; canvas.font = 'bold 14px Arial';\n"
            "canvas.fillText('实时 OEE 综合效率看板  76.7%', 14, 22);\n"
            "for (var i = 0; i < items.length; i++) {\n"
            "  var it = items[i], y = 60 + i * 50;\n"
            "  canvas.fillStyle = '#0F172A'; canvas.font = 'bold 13px Arial'; canvas.fillText(it.n, 16, y + 18);\n"
            "  canvas.fillStyle = '#E2E8F0'; canvas.fillRect(88, y, 260, 24);\n"
            "  canvas.fillStyle = it.c; canvas.fillRect(88, y, Math.round(260 * it.v / 100), 24);\n"
            "  canvas.fillStyle = '#0F172A'; canvas.font = 'bold 13px Arial'; canvas.fillText(it.v + '%', 358, y + 18);\n"
            "}\n"
        ),
    },
    {
        "id": "mes_status",
        "name": "HTTP/MES 状态卡片",
        "category": "IT/OT 互联",
        "description": "MES 心跳延迟、上传队列计数与在线徽章",
        "code": (
            "var canvas = new Canvas();\n"
            "this.widget.add(canvas);\n"
            "var W = 420, H = 180;\n"
            "canvas.fillStyle = '#FFFFFF'; canvas.fillRect(0, 0, W, H);\n"
            "canvas.strokeStyle = '#CBD5E1'; canvas.lineWidth = 2; canvas.strokeRect(1, 1, W - 2, H - 2);\n"
            "canvas.fillStyle = '#0F172A'; canvas.font = 'bold 15px Arial'; canvas.fillText('MES 接口状态', 16, 30);\n"
            "canvas.fillStyle = '#16A34A'; canvas.fillRect(320, 14, 82, 24);\n"
            "canvas.fillStyle = '#FFFFFF'; canvas.font = 'bold 12px Arial'; canvas.fillText('ONLINE', 338, 30);\n"
            "canvas.fillStyle = '#F3F6FA'; canvas.fillRect(16, 52, 184, 52); canvas.fillRect(216, 52, 188, 52);\n"
            "canvas.fillStyle = '#64748B'; canvas.font = '12px Arial';\n"
            "canvas.fillText('心跳延迟', 28, 72); canvas.fillText('待传队列', 228, 72);\n"
            "canvas.fillStyle = '#005BAC'; canvas.font = 'bold 20px Arial';\n"
            "canvas.fillText('24 ms', 28, 96); canvas.fillText('0 条', 228, 96);\n"
            "canvas.fillStyle = '#475569'; canvas.font = '12px Arial';\n"
            "canvas.fillText('协议: HTTP POST /json   最近同步: OK', 16, 142);\n"
        ),
    },
]


def list_js_object_templates() -> dict[str, Any]:
    return {"count": len(JS_STUDIO_TEMPLATES), "templates": JS_STUDIO_TEMPLATES}


def build_default_canvas_js(title: str = "WeinviewStudio JS 0x68", width: int = 420, height: int = 220) -> str:
    """生成零外部依赖的 cMT 原生 Canvas JS 脚本（可直接直嵌进 0x68）。"""
    safe_t = json.dumps(str(title or "JS Canvas 0x68"), ensure_ascii=False)
    w = max(120, int(width))
    h = max(80, int(height))
    gx0, gy0 = 28, 44
    gw, gh = w - 48, h - 66
    return (
        "var canvas = new Canvas();\n"
        "this.widget.add(canvas);\n"
        f"var W = {w}, H = {h};\n"
        "canvas.fillStyle = '#FFFFFF';\n"
        "canvas.fillRect(0, 0, W, H);\n"
        "canvas.strokeStyle = '#005BAC';\n"
        "canvas.lineWidth = 2;\n"
        "canvas.strokeRect(1, 1, W - 2, H - 2);\n"
        "canvas.fillStyle = '#005BAC';\n"
        "canvas.fillRect(0, 0, W, 32);\n"
        "canvas.fillStyle = '#FFFFFF';\n"
        "canvas.font = 'bold 14px Arial';\n"
        f"canvas.fillText({safe_t}, 12, 21);\n"
        "canvas.strokeStyle = '#CBD5E1';\n"
        "canvas.lineWidth = 1;\n"
        f"for (var g = 0; g <= 4; g++) {{ var yy = {gy0} + Math.round({gh} * g / 4); canvas.beginPath(); canvas.moveTo({gx0}, yy); canvas.lineTo({gx0 + gw}, yy); canvas.stroke(); }}\n"
        "var pts = [28, 45, 41, 68, 62, 57, 79, 72, 86, 65, 92];\n"
        "canvas.strokeStyle = '#0A74DA';\n"
        "canvas.lineWidth = 3;\n"
        "canvas.beginPath();\n"
        "for (var i = 0; i < pts.length; i++) {\n"
        f"  var px = {gx0} + Math.round({gw} * i / (pts.length - 1));\n"
        f"  var py = {gy0 + gh} - Math.round({gh} * pts[i] / 100);\n"
        "  if (i === 0) canvas.moveTo(px, py); else canvas.lineTo(px, py);\n"
        "}\n"
        "canvas.stroke();\n"
        "canvas.fillStyle = '#16A34A';\n"
        f"canvas.fillRect({w - 92}, 8, 78, 16);\n"
        "canvas.fillStyle = '#FFFFFF';\n"
        "canvas.font = 'bold 11px Arial';\n"
        f"canvas.fillText('JS 0x68 OK', {w - 86}, 20);\n"
    )


def _safe_id(raw: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_]", "_", str(raw or "obj"))[:40] or "obj"


def _parse_addr(addr: str) -> tuple[str, int]:
    s = str(addr or "LW100").replace("-", "").strip().upper()
    m = re.match(r"^(LW|LB|RW|RB|D|M)(\d+)$", s)
    if not m:
        return "LW", 100
    return m.group(1), int(m.group(2))


def _render_trend_js(wid: int, obj_id: str, title: str, addr: str, w: int, h: int, theme: str) -> str:
    reg, idx = _parse_addr(addr)
    dark = "dark" in theme.lower()
    bg = "#0F172A" if dark else "#FFFFFF"
    fg = "#F8FAFC" if dark else "#0F172A"
    grid = "#334155" if dark else "#E2E8F0"
    line_c = "#38BDF8" if dark else "#005BAC"
    return f"""// WeinviewStudio cMT JS Object (0x68) · 现代平滑趋势图
// 窗口: W{wid} | 控件: {obj_id} | 绑定地址: {addr}
// 严格遵循 EasyBuilder Pro 6.10.02 cMT JS Object SDK (driver.promises + Canvas + MouseArea)
var canvas = new Canvas();
var storage = new MemoryStorage();
var touch = new MouseArea();
var historyBuf = [];
var MAX_POINTS = 48;
var HIGH_LIMIT = 80;
var TITLE = {json.dumps(title, ensure_ascii=False)};
var W = {w}, H = {h};

function drawChart() {{
  var ctx = canvas.getContext('2d');
  ctx.clearRect(0, 0, W, H);
  ctx.fillStyle = '{bg}';
  ctx.fillRect(0, 0, W, H);
  ctx.strokeStyle = '{grid}';
  ctx.lineWidth = 1;
  for (var g = 1; g <= 4; g++) {{
    var gy = 36 + Math.round(((H - 56) / 4) * g);
    ctx.beginPath();
    ctx.moveTo(40, gy);
    ctx.lineTo(W - 16, gy);
    ctx.stroke();
  }}
  // 标题与实时值
  var cur = historyBuf.length ? historyBuf[historyBuf.length - 1] : 0;
  ctx.fillStyle = '{fg}';
  ctx.font = 'bold 14px Arial';
  ctx.fillText(TITLE + '  [' + '{addr}' + ' = ' + cur.toFixed(1) + ']', 12, 22);
  // 阈值警戒线
  var ly = 36 + Math.round((H - 56) * (1 - HIGH_LIMIT / 100));
  ctx.strokeStyle = '#DC2626';
  ctx.beginPath();
  ctx.moveTo(40, ly);
  ctx.lineTo(W - 16, ly);
  ctx.stroke();
  // 平滑曲线
  if (historyBuf.length > 1) {{
    ctx.strokeStyle = '{line_c}';
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    for (var i = 0; i < historyBuf.length; i++) {{
      var px = 40 + (i / (MAX_POINTS - 1)) * (W - 56);
      var py = 36 + (H - 56) * (1 - Math.max(0, Math.min(100, historyBuf[i])) / 100);
      if (i === 0) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    }}
    ctx.stroke();
  }}
}}

function pollOnce() {{
  driver.promises.getData({{
    device: 'Local HMI',
    address: '{reg}',
    index: {idx},
    length: 1,
    type: 'float32'
  }}).then(function (res) {{
    var v = (res && res.values && res.values.length) ? Number(res.values[0]) : 0;
    historyBuf.push(v);
    if (historyBuf.length > MAX_POINTS) historyBuf.shift();
    storage.setItem('{obj_id}_last', String(v));
    drawChart();
  }}).catch(function (err) {{
    console.log('trend read error:', err);
  }});
}}

touch.on('click', function () {{ pollOnce(); }});
this.widget.add(canvas);
this.widget.add(touch);
drawChart();
setInterval(pollOnce, 1000);
"""


def _render_gauge_js(wid: int, obj_id: str, title: str, addr: str, w: int, h: int, theme: str, kind: str) -> str:
    reg, idx = _parse_addr(addr)
    dark = "dark" in theme.lower()
    bg = "#0F172A" if dark else "#FFFFFF"
    fg = "#F8FAFC" if dark else "#0F172A"
    accent = "#38BDF8" if dark else "#005BAC"
    return f"""// WeinviewStudio cMT JS Object (0x68) · 现代{kind}可视化
// 窗口: W{wid} | 控件: {obj_id} | 绑定地址: {addr}
var canvas = new Canvas();
var touch = new MouseArea();
var curVal = 0;
var MAX_VAL = 100;
var TITLE = {json.dumps(title, ensure_ascii=False)};
var W = {w}, H = {h};

function drawGauge() {{
  var ctx = canvas.getContext('2d');
  ctx.clearRect(0, 0, W, H);
  ctx.fillStyle = '{bg}';
  ctx.fillRect(0, 0, W, H);
  var cx = W / 2, cy = H / 2 + 6;
  var r = Math.max(20, Math.min(W, H) * 0.36);
  var ratio = Math.max(0, Math.min(1, curVal / MAX_VAL));
  // 底环
  ctx.strokeStyle = '#CBD5E1';
  ctx.lineWidth = 10;
  ctx.beginPath();
  ctx.arc(cx, cy, r, Math.PI * 0.75, Math.PI * 2.25);
  ctx.stroke();
  // 数值环
  ctx.strokeStyle = curVal > 85 ? '#DC2626' : '{accent}';
  ctx.lineWidth = 10;
  ctx.beginPath();
  ctx.arc(cx, cy, r, Math.PI * 0.75, Math.PI * (0.75 + 1.5 * ratio));
  ctx.stroke();
  ctx.fillStyle = '{fg}';
  ctx.font = 'bold 16px Arial';
  ctx.fillText(curVal.toFixed(1), cx - 18, cy + 4);
  ctx.font = '12px Arial';
  ctx.fillText(TITLE, 10, 18);
}}

function pollOnce() {{
  driver.promises.getData({{
    device: 'Local HMI',
    address: '{reg}',
    index: {idx},
    length: 1,
    type: 'float32'
  }}).then(function (res) {{
    curVal = (res && res.values && res.values.length) ? Number(res.values[0]) : 0;
    drawGauge();
  }});
}}

touch.on('click', function () {{ pollOnce(); }});
this.widget.add(canvas);
this.widget.add(touch);
drawGauge();
setInterval(pollOnce, 1000);
"""


def export_js_objects(raw_ir: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    """为 IR 中所有趋势/仪表/棒图/饼图/JS 控件生成标准 cMT JS Object (0x68) 脚本包。"""
    ir = normalize_ir(raw_ir)
    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    theme = str(ir.get("project", {}).get("theme") or "weintek_blue")
    entries: list[dict[str, Any]] = []

    for win in ir["windows"]:
        if win.get("window_group") == "system":
            continue
        wid = int(win["id"])
        for w in win.get("widgets") or []:
            k = str(w.get("kind") or "")
            if k not in JS_SUPPORTED_KINDS:
                continue
            cid = _safe_id(str(w.get("id") or k))
            rect = w.get("rect") or [0, 0, 320, 180]
            bw = max(60, int(rect[2]) - int(rect[0]))
            bh = max(40, int(rect[3]) - int(rect[1]))
            props = w.get("props") or {}
            title = str(props.get("title") or props.get("label") or k)
            addr = str(w.get("address") or "LW100")
            if k in ("trend_card", "trend_display"):
                code = _render_trend_js(wid, cid, title, addr, bw, bh, theme)
            else:
                code = _render_gauge_js(wid, cid, title, addr, bw, bh, theme, k)
            fname = f"w{wid}_{cid}.js"
            fp = out_dir / fname
            fp.write_text(code, encoding="utf-8")
            entries.append(
                {
                    "window_id": wid,
                    "widget_id": str(w.get("id")),
                    "kind": k,
                    "title": title,
                    "address": addr,
                    "rect": rect,
                    "file": fname,
                    "bytes": fp.stat().st_size,
                }
            )

    manifest = {
        "schema": "studio.cmt_js_objects.v1",
        "sdk": "EBPro 6.10.02 cMT JS Object (0x68)",
        "count": len(entries),
        "install_note": "在 EasyBuilder Pro cMT 工程中插入「JS 元件」，导入对应 .js 文件即可运行。",
        "objects": entries,
    }
    mf_path = out_dir / "js_objects_manifest.json"
    mf_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "ok": True,
        "out_dir": str(out_dir),
        "count": len(entries),
        "manifest_path": str(mf_path),
        "objects": entries,
    }
