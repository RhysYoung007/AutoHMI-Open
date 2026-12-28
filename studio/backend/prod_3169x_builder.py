# -*- coding: utf-8 -*-
"""PROD-3169X：构建可真机运行、EBPro 0 错误编译出 .cxob 的 cMT3169X (1920×1080) 2.5D 数字孪生完整 .cmtp 工程。

设计红线：
  - 100% Clean-Room 原创，零外部 CDN，零 GPL 依赖；
  - JS 元件 (0x68) 严格遵循威纶通 cMT X 原生 Canvas SDK：不使用 document/window/requestAnimationFrame；
  - 内置 1 条无 PLC 周期模拟宏（LB10=1 时自动更新 LW100/LW120/LW122/LW124 与 LB100..103）。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .ir_schema import IR_SCHEMA, normalize_ir
from .plugins.weintek_ebpro import WeintekEbproPlugin

# 威纶通 cMT X 原生纯净 2.5D Canvas JS 脚本（零 DOM / 零 window / 零 requestAnimationFrame）
CMT_JS_25D_TWIN_CODE = """// WeinviewStudio cMT3169X 2.5D Digital Twin (Native JS Object 0x68)
var canvas = new Canvas();
this.widget.add(canvas);

var W = 1260, H = 740;
var state = { crane: 50, yieldVal: 98.6, ppm: 24.6, phase: 0, running: true };

function iso(wx, wy, wz) {
  var s = 1.02;
  return [W * 0.50 + (wx - wy) * 0.866 * s, H * 0.58 + (wx + wy) * 0.44 * s - (wz || 0) * s];
}

function drawPoly(pts, fill, stroke, lw) {
  canvas.beginPath();
  for (var i = 0; i < pts.length; i++) {
    if (i === 0) canvas.moveTo(pts[i][0], pts[i][1]);
    else canvas.lineTo(pts[i][0], pts[i][1]);
  }
  canvas.closePath();
  if (fill) { canvas.fillStyle = fill; canvas.fill(); }
  if (stroke) { canvas.strokeStyle = stroke; canvas.lineWidth = lw || 1; canvas.stroke(); }
}

function isoBox(wx, wy, wz, dx, dy, dz, topC, leftC, rightC) {
  var p000 = iso(wx, wy, wz), p100 = iso(wx + dx, wy, wz), p110 = iso(wx + dx, wy + dy, wz), p010 = iso(wx, wy + dy, wz);
  var p001 = iso(wx, wy, wz + dz), p101 = iso(wx + dx, wy, wz + dz), p111 = iso(wx + dx, wy + dy, wz + dz), p011 = iso(wx, wy + dy, wz + dz);
  drawPoly([p010, p110, p111, p011], leftC, 'rgba(15,23,42,0.12)', 1);
  drawPoly([p100, p110, p111, p101], rightC, 'rgba(15,23,42,0.16)', 1);
  drawPoly([p001, p101, p111, p011], topC, 'rgba(255,255,255,0.45)', 1);
}

function renderScene() {
  canvas.clearRect(0, 0, W, H);
  canvas.fillStyle = '#DDE3EA';
  canvas.fillRect(0, 0, W, H);

  // 银灰地板基台与后墙
  isoBox(-360, -250, -14, 740, 500, 14, '#E2E8F0', '#CBD5E1', '#94A3B8');
  isoBox(-360, -250, 0, 740, 14, 140, '#F1F5F9', '#E2E8F0', '#CBD5E1');
  isoBox(-340, -220, 108, 680, 24, 20, '#60A5FA', '#2E86DE', '#1D68B8');

  // 网格线
  canvas.strokeStyle = 'rgba(148,163,184,0.38)';
  canvas.lineWidth = 1;
  for (var x = -360; x <= 380; x += 40) {
    var a = iso(x, -250, 0), b = iso(x, 250, 0);
    canvas.beginPath(); canvas.moveTo(a[0], a[1]); canvas.lineTo(b[0], b[1]); canvas.stroke();
  }
  for (var y = -250; y <= 250; y += 40) {
    var c = iso(-360, y, 0), d = iso(380, y, 0);
    canvas.beginPath(); canvas.moveTo(c[0], c[1]); canvas.lineTo(d[0], d[1]); canvas.stroke();
  }

  // 主输送带与移动工件
  isoBox(-290, -18, 0, 590, 42, 22, '#64748B', '#475569', '#334155');
  var tNorm = (state.phase / (Math.PI * 2)) % 1;
  for (var k = 0; k < 4; k++) {
    var wx = -270 + ((tNorm + k * 0.25) % 1) * 530;
    isoBox(wx, -6, 22, 40, 24, 8, '#CBD5E1', '#94A3B8', '#64748B');
    isoBox(wx + 4, -3, 30, 32, 18, 14, '#60A5FA', '#2E86DE', '#1D68B8');
  }

  // 4 工位（冲压 / 成型 / 涂布 / 烘干）
  var xs = [-210, -68, 74, 216];
  var labels = ['S1 冲压', 'S2 成型', 'S3 涂布', 'S4 烘干'];
  for (var i = 0; i < 4; i++) {
    var sx = xs[i];
    var strokeZ = (Math.sin(state.phase * 2 + i * 1.1) * 0.5 + 0.5) * 22;
    isoBox(sx - 26, -86, 0, 52, 34, 112, '#E2E8F0', '#CBD5E1', '#94A3B8');
    isoBox(sx - 26, 48, 0, 52, 34, 112, '#E2E8F0', '#CBD5E1', '#94A3B8');
    isoBox(sx - 30, -90, 112, 60, 178, 22, '#F8FAFC', '#CBD5E1', '#64748B');
    if (i < 2) {
      isoBox(sx - 18, -48, 66 + strokeZ, 36, 94, 24, '#FCD34D', '#F5B800', '#CA8A04');
    } else {
      isoBox(sx - 20, -48, 70, 40, 94, 30, '#60A5FA', '#2E86DE', '#1D68B8');
    }
    isoBox(sx - 40, 96, 0, 20, 20, 28, '#FDBA74', '#F97316', '#C2410C');
    var pLbl = iso(sx, -104, 146);
    canvas.fillStyle = '#0F172A';
    canvas.font = 'bold 13px Arial';
    canvas.textAlign = 'center';
    canvas.fillText(labels[i], pLbl[0], pLbl[1]);
  }

  // 黄色双梁行车（随 LW100 0..100 往返）
  var craneX = -220 + (state.crane / 100) * 440;
  isoBox(-340, -198, 188, 690, 10, 10, '#94A3B8', '#64748B', '#475569');
  isoBox(-340, 168, 188, 690, 10, 10, '#94A3B8', '#64748B', '#475569');
  isoBox(craneX - 16, -200, 198, 12, 380, 14, '#FFE066', '#F5B800', '#CA8A04');
  isoBox(craneX + 6, -200, 198, 12, 380, 14, '#FFE066', '#F5B800', '#CA8A04');
  isoBox(craneX - 16, -24, 122, 32, 24, 18, '#FCD34D', '#F59E0B', '#B45309');

  // 顶部状态角标
  canvas.fillStyle = 'rgba(255,255,255,0.88)';
  canvas.fillRect(16, 14, 290, 34);
  canvas.fillStyle = '#0F172A';
  canvas.font = 'bold 14px Arial';
  canvas.textAlign = 'left';
  canvas.fillText('2.5D 数字孪生 | LW100=' + state.crane + '%  良率=' + state.yieldVal.toFixed(1) + '%', 28, 36);
}

function pollPlc() {
  if (typeof driver !== 'undefined' && driver.promises && driver.promises.getData) {
    driver.promises.getData(
      { address: { deviceName: 'Local HMI', addressType: 'LW', address: 100 }, length: 1 }
    ).then(function(res) {
      if (res && res.values && res.values.length > 0) state.crane = res.values[0] % 101;
    }).catch(function() {});
    driver.promises.getData(
      { address: { deviceName: 'Local HMI', addressType: 'LB', address: 10 }, length: 1 }
    ).then(function(res) {
      if (res && res.values && res.values.length > 0) state.running = !!res.values[0];
    }).catch(function() {});
  }
  if (state.running) state.phase = (state.phase + 0.14) % (Math.PI * 2);
  renderScene();
}

renderScene();
setInterval(pollPlc, 120);
"""

SIM_MACRO_CODE = """macro_command main()
short run_flag = 0
short crane_pos = 0
short crane_dir = 1
short yield_x10 = 986
short tact_x10 = 246
short output_cnt = 1284
bool st_on = true

GetData(run_flag, "Local HMI", LB, 10, 1)
if run_flag == 1 then
    GetData(crane_pos, "Local HMI", LW, 100, 1)
    GetData(crane_dir, "Local HMI", LW, 102, 1)
    GetData(output_cnt, "Local HMI", LW, 124, 1)
    if crane_dir == 0 then
        crane_dir = 1
    end if
    crane_pos = crane_pos + (crane_dir * 4)
    if crane_pos >= 100 then
        crane_pos = 100
        crane_dir = -1
    end if
    if crane_pos <= 0 then
        crane_pos = 0
        crane_dir = 1
    end if
    yield_x10 = 965 + (crane_pos % 32)
    tact_x10 = 120 + (crane_pos % 61)
    output_cnt = output_cnt + 1
    SetData(crane_pos, "Local HMI", LW, 100, 1)
    SetData(crane_dir, "Local HMI", LW, 102, 1)
    SetData(yield_x10, "Local HMI", LW, 120, 1)
    SetData(tact_x10, "Local HMI", LW, 122, 1)
    SetData(output_cnt, "Local HMI", LW, 124, 1)
    SetData(st_on, "Local HMI", LB, 100, 1)
    SetData(st_on, "Local HMI", LB, 101, 1)
    SetData(st_on, "Local HMI", LB, 102, 1)
    SetData(st_on, "Local HMI", LB, 103, 1)
end if
end macro_command
"""


def _nav_bar_widgets(prefix: str, active_wid: int) -> list[dict[str, Any]]:
    navs = [
        (10, "数字孪生总览"),
        (11, "工位实时监控"),
        (12, "工艺参数设置"),
        (13, "报警记录"),
        (14, "PLC / IO 监控"),
        (15, "设备维护系统"),
        (40, "参数确认弹窗"),
    ]
    out: list[dict[str, Any]] = [
        {"id": f"{prefix}_hdr", "kind": "rectangle", "rect": [0, 0, 1919, 84], "props": {"bg_color": "#1E293B", "border_color": "#334155"}},
        {"id": f"{prefix}_title", "kind": "text", "rect": [28, 18, 760, 66], "props": {"text": "WeinviewStudio · cMT3169X 2.5D 数字孪生产线", "font_size": 24, "text_color": "#FFFFFF"}},
        {"id": f"{prefix}_side", "kind": "rectangle", "rect": [0, 84, 240, 1079], "props": {"bg_color": "#F1F5F9", "border_color": "#CBD5E1"}},
    ]
    for i, (tw, label) in enumerate(navs):
        y1 = 114 + i * 76
        is_act = tw == active_wid
        out.append(
            {
                "id": f"{prefix}_nav_{tw}",
                "kind": "function_key",
                "rect": [18, y1, 222, y1 + 58],
                "props": {
                    "text": label,
                    "target_window": tw,
                    "bg_color": "#2E86DE" if is_act else "#FFFFFF",
                    "text_color": "#FFFFFF" if is_act else "#1E293B",
                    "font_size": 16,
                },
            }
        )
    return out


def build_cmt3169x_25d_ir(project_name: str = "cmt3169x_25d_twin") -> dict[str, Any]:
    """生成 7 业务窗 + 1 周期模拟宏 + 1 原生 0x68 JS 元件的完整 cMT3169X IR。"""
    windows: list[dict[str, Any]] = []

    # W10: 数字孪生总览（启动窗）
    w10_widgets = _nav_bar_widgets("w10", 10) + [
        {"id": "w10_js_25d", "kind": "js_object", "rect": [264, 112, 1524, 852], "props": {"text": "2.5D 数字孪生产线", "js_code": CMT_JS_25D_TWIN_CODE, "bg_color": "#DDE3EA", "border_color": "#2E86DE"}},
        # 右侧 KPI 卡片区
        {"id": "w10_kpi_bg", "kind": "rectangle", "rect": [1550, 112, 1894, 852], "props": {"bg_color": "#FFFFFF", "border_color": "#CBD5E1"}},
        {"id": "w10_kpi_title", "kind": "text", "rect": [1574, 130, 1870, 168], "props": {"text": "产线核心指标 (Local HMI)", "font_size": 18, "text_color": "#0F172A"}},
        {"id": "w10_lbl_crane", "kind": "text", "rect": [1574, 188, 1730, 224], "props": {"text": "行车位置 (%)", "font_size": 15, "text_color": "#475569"}},
        {"id": "w10_num_crane", "kind": "numeric_display", "rect": [1736, 182, 1870, 232], "address": "LW100", "props": {"font_size": 20, "bg_color": "#EFF6FF", "text_color": "#1D4ED8"}},
        {"id": "w10_lbl_yield", "kind": "text", "rect": [1574, 256, 1730, 292], "props": {"text": "实时良率 (x0.1%)", "font_size": 15, "text_color": "#475569"}},
        {"id": "w10_num_yield", "kind": "numeric_display", "rect": [1736, 250, 1870, 300], "address": "LW120", "props": {"font_size": 20, "bg_color": "#ECFDF5", "text_color": "#059669"}},
        {"id": "w10_lbl_tact", "kind": "text", "rect": [1574, 324, 1730, 360], "props": {"text": "产线节拍 (x0.1)", "font_size": 15, "text_color": "#475569"}},
        {"id": "w10_num_tact", "kind": "numeric_display", "rect": [1736, 318, 1870, 368], "address": "LW122", "props": {"font_size": 20, "bg_color": "#EFF6FF", "text_color": "#1D4ED8"}},
        {"id": "w10_lbl_out", "kind": "text", "rect": [1574, 392, 1730, 428], "props": {"text": "当班产量 (件)", "font_size": 15, "text_color": "#475569"}},
        {"id": "w10_num_out", "kind": "numeric_display", "rect": [1736, 386, 1870, 436], "address": "LW124", "props": {"font_size": 20, "bg_color": "#FEF3C7", "text_color": "#B45309"}},
        # 工位状态指示灯
        {"id": "w10_lamp_title", "kind": "text", "rect": [1574, 474, 1870, 510], "props": {"text": "PLC 工位在线状态", "font_size": 16, "text_color": "#0F172A"}},
        {"id": "w10_lamp_s1", "kind": "bit_lamp", "rect": [1574, 520, 1712, 574], "address": "LB100", "props": {"text": "S1 冲压"}},
        {"id": "w10_lamp_s2", "kind": "bit_lamp", "rect": [1730, 520, 1870, 574], "address": "LB101", "props": {"text": "S2 成型"}},
        {"id": "w10_lamp_s3", "kind": "bit_lamp", "rect": [1574, 592, 1712, 646], "address": "LB102", "props": {"text": "S3 涂布"}},
        {"id": "w10_lamp_s4", "kind": "bit_lamp", "rect": [1730, 592, 1870, 646], "address": "LB103", "props": {"text": "S4 烘干"}},
        # 启动 / 停止模拟开关
        {"id": "w10_btn_run", "kind": "toggle_switch", "rect": [1574, 690, 1870, 760], "address": "LB10", "props": {"text": "模拟运行 / 停止", "font_size": 18, "bg_color": "#10B981"}},
        # 底部状态条
        {"id": "w10_bot_bg", "kind": "rectangle", "rect": [264, 882, 1894, 1052], "props": {"bg_color": "#FFFFFF", "border_color": "#CBD5E1"}},
        {"id": "w10_bot_tip", "kind": "text", "rect": [290, 912, 1500, 960], "props": {"text": "提示：LB10=1 时内置周期宏自动驱动行车 LW100、良率 LW120、节拍 LW122 与产量 LW124，支持无 PLC 离线模拟。", "font_size": 16, "text_color": "#334155"}},
        {"id": "w10_bot_alarm_btn", "kind": "function_key", "rect": [1574, 918, 1870, 982], "props": {"text": "查看报警记录", "target_window": 13, "bg_color": "#F59E0B", "text_color": "#FFFFFF", "font_size": 16}},
    ]
    windows.append({"id": 10, "title": "数字孪生总览", "window_group": "normal", "background": "#DDE3EA", "widgets": w10_widgets})

    # W11: 工位实时监控（4 大工位卡片）
    w11_widgets = _nav_bar_widgets("w11", 11)
    stations = [
        (280, 128, "S1 冲压工位", "LB100", "LW200", "LW201"),
        (1100, 128, "S2 成型工位", "LB101", "LW202", "LW203"),
        (280, 560, "S3 涂布工位", "LB102", "LW204", "LW205"),
        (1100, 560, "S4 烘干工位", "LB103", "LW206", "LW207"),
    ]
    for i, (sx, sy, sname, laddr, paddr, taddr) in enumerate(stations):
        w11_widgets.extend(
            [
                {"id": f"w11_c{i}_bg", "kind": "rectangle", "rect": [sx, sy, sx + 780, sy + 390], "props": {"bg_color": "#FFFFFF", "border_color": "#CBD5E1"}},
                {"id": f"w11_c{i}_hdr", "kind": "text", "rect": [sx + 28, sy + 24, sx + 420, sy + 72], "props": {"text": sname, "font_size": 24, "text_color": "#0F172A"}},
                {"id": f"w11_c{i}_lamp", "kind": "bit_lamp", "rect": [sx + 590, sy + 20, sx + 748, sy + 76], "address": laddr, "props": {"text": "在线运行"}},
                {"id": f"w11_c{i}_p_lbl", "kind": "text", "rect": [sx + 28, sy + 120, sx + 260, sy + 164], "props": {"text": "实时工艺参数 A", "font_size": 17, "text_color": "#475569"}},
                {"id": f"w11_c{i}_p_num", "kind": "numeric_display", "rect": [sx + 290, sy + 114, sx + 520, sy + 174], "address": paddr, "props": {"font_size": 22}},
                {"id": f"w11_c{i}_t_lbl", "kind": "text", "rect": [sx + 28, sy + 214, sx + 260, sy + 258], "props": {"text": "工位节拍 / 温度", "font_size": 17, "text_color": "#475569"}},
                {"id": f"w11_c{i}_t_num", "kind": "numeric_display", "rect": [sx + 290, sy + 208, sx + 520, sy + 268], "address": taddr, "props": {"font_size": 22}},
                {"id": f"w11_c{i}_btn", "kind": "set_bit", "rect": [sx + 560, sy + 280, sx + 748, sy + 344], "address": laddr, "props": {"text": "状态切换"}},
            ]
        )
    windows.append({"id": 11, "title": "工位实时监控", "window_group": "normal", "background": "#DDE3EA", "widgets": w11_widgets})

    # W12: 工艺参数设置
    w12_widgets = _nav_bar_widgets("w12", 12) + [
        {"id": "w12_card", "kind": "rectangle", "rect": [280, 128, 1880, 980], "props": {"bg_color": "#FFFFFF", "border_color": "#CBD5E1"}},
        {"id": "w12_page_title", "kind": "text", "rect": [320, 160, 900, 210], "props": {"text": "工艺参数设定（预留现场 PLC 地址映射）", "font_size": 22, "text_color": "#0F172A"}},
        {"id": "w12_l1", "kind": "text", "rect": [320, 260, 620, 304], "props": {"text": "目标线速度 (mm/s)", "font_size": 17}},
        {"id": "w12_i1", "kind": "numeric_input", "rect": [660, 250, 920, 310], "address": "LW210", "props": {"font_size": 20}},
        {"id": "w12_l2", "kind": "text", "rect": [320, 350, 620, 394], "props": {"text": "目标节拍 (x0.1 件/分)", "font_size": 17}},
        {"id": "w12_i2", "kind": "numeric_input", "rect": [660, 340, 920, 400], "address": "LW212", "props": {"font_size": 20}},
        {"id": "w12_l3", "kind": "text", "rect": [320, 440, 620, 484], "props": {"text": "烘干设定温度 (℃)", "font_size": 17}},
        {"id": "w12_i3", "kind": "numeric_input", "rect": [660, 430, 920, 490], "address": "LW214", "props": {"font_size": 20}},
        {"id": "w12_l4", "kind": "text", "rect": [320, 530, 620, 574], "props": {"text": "冲压设定压力 (MPa)", "font_size": 17}},
        {"id": "w12_i4", "kind": "numeric_input", "rect": [660, 520, 920, 580], "address": "LW216", "props": {"font_size": 20}},
        {"id": "w12_open_cfm", "kind": "function_key", "rect": [660, 640, 920, 708], "props": {"text": "确认下发参数", "target_window": 40, "bg_color": "#2E86DE", "text_color": "#FFFFFF", "font_size": 18}},
    ]
    windows.append({"id": 12, "title": "工艺参数设置", "window_group": "normal", "background": "#DDE3EA", "widgets": w12_widgets})

    # W13: 报警记录
    w13_widgets = _nav_bar_widgets("w13", 13) + [
        {"id": "w13_alarm_tbl", "kind": "alarm_display", "rect": [280, 128, 1880, 860], "props": {"bg_color": "#FFFFFF", "header_bg": "#1E293B"}},
        {"id": "w13_ack", "kind": "set_bit", "rect": [1620, 900, 1880, 968], "address": "LB12", "props": {"text": "报警确认 / 复位"}},
    ]
    windows.append({"id": 13, "title": "报警记录", "window_group": "normal", "background": "#DDE3EA", "widgets": w13_widgets})

    # W14: PLC / IO 监控
    w14_widgets = _nav_bar_widgets("w14", 14) + [
        {"id": "w14_card", "kind": "rectangle", "rect": [280, 128, 1880, 980], "props": {"bg_color": "#FFFFFF", "border_color": "#CBD5E1"}},
        {"id": "w14_page_title", "kind": "text", "rect": [320, 160, 1100, 210], "props": {"text": "Local HMI 点位监控表（替换为真实 PLC 地址即可投产）", "font_size": 22}},
        {"id": "w14_lb10", "kind": "bit_lamp", "rect": [320, 250, 560, 310], "address": "LB10", "props": {"text": "LB10 自动模拟"}},
        {"id": "w14_lb12", "kind": "bit_lamp", "rect": [600, 250, 840, 310], "address": "LB12", "props": {"text": "LB12 报警复位"}},
        {"id": "w14_lw100", "kind": "numeric_display", "rect": [320, 350, 560, 410], "address": "LW100", "props": {"font_size": 18}},
        {"id": "w14_lw120", "kind": "numeric_display", "rect": [600, 350, 840, 410], "address": "LW120", "props": {"font_size": 18}},
        {"id": "w14_lw122", "kind": "numeric_display", "rect": [880, 350, 1120, 410], "address": "LW122", "props": {"font_size": 18}},
        {"id": "w14_lw124", "kind": "numeric_display", "rect": [1160, 350, 1400, 410], "address": "LW124", "props": {"font_size": 18}},
    ]
    windows.append({"id": 14, "title": "PLC / IO 监控", "window_group": "normal", "background": "#DDE3EA", "widgets": w14_widgets})

    # W15: 设备维护与系统
    w15_widgets = _nav_bar_widgets("w15", 15) + [
        {"id": "w15_ov", "kind": "operation_log_view", "rect": [280, 128, 1880, 900], "props": {"bg_color": "#FFFFFF"}},
    ]
    windows.append({"id": 15, "title": "设备维护与系统", "window_group": "normal", "background": "#DDE3EA", "widgets": w15_widgets})

    # W40: 参数确认弹窗
    w40_widgets = [
        {"id": "w40_bg", "kind": "rectangle", "rect": [640, 320, 1280, 720], "props": {"bg_color": "#FFFFFF", "border_color": "#2E86DE"}},
        {"id": "w40_hdr", "kind": "rectangle", "rect": [640, 320, 1280, 390], "props": {"bg_color": "#1E293B", "border_color": "#1E293B"}},
        {"id": "w40_title", "kind": "text", "rect": [674, 336, 1240, 376], "props": {"text": "参数变更确认", "font_size": 22, "text_color": "#FFFFFF"}},
        {"id": "w40_msg", "kind": "text", "rect": [680, 450, 1240, 520], "props": {"text": "确认将当前工艺参数写入控制寄存器？", "font_size": 19, "text_color": "#0F172A"}},
        {"id": "w40_ok", "kind": "function_key", "rect": [730, 590, 930, 658], "props": {"text": "确认写入", "target_window": 12, "bg_color": "#10B981", "text_color": "#FFFFFF", "font_size": 18}},
        {"id": "w40_cancel", "kind": "function_key", "rect": [990, 590, 1190, 658], "props": {"text": "取消返回", "target_window": 12, "bg_color": "#64748B", "text_color": "#FFFFFF", "font_size": 18}},
    ]
    windows.append({"id": 40, "title": "参数确认弹窗", "window_group": "popup", "background": "#FFFFFF", "widgets": w40_widgets})

    ir: dict[str, Any] = {
        "schema": IR_SCHEMA,
        "project": {
            "name": project_name,
            "model": "cMT3169X",
            "model_name": "cMT3169X",
            "model_id": 158,
            "series": "cMT",
            "file_ext": ".cmtp",
            "resolution": {"width": 1920, "height": 1080},
            "startup_window": 10,
        },
        "devices": [{"id": "dev_local", "name": "Local HMI", "driver": "Local HMI"}],
        "tags": [
            {"id": "t_lb10", "name": "SIM_RUN", "address": "LB10", "data_type": "BIT"},
            {"id": "t_lb12", "name": "ALARM_ACK", "address": "LB12", "data_type": "BIT"},
            {"id": "t_lw100", "name": "CRANE_POS", "address": "LW100", "data_type": "UINT16"},
            {"id": "t_lw120", "name": "YIELD_X10", "address": "LW120", "data_type": "UINT16"},
            {"id": "t_lw122", "name": "TACT_X10", "address": "LW122", "data_type": "UINT16"},
            {"id": "t_lw124", "name": "OUTPUT_CNT", "address": "LW124", "data_type": "UINT16"},
        ],
        "windows": windows,
        "subsystems": {
            "strings": [],
            "sampling": [],
            "alarms": [
                {"id": "a1", "address": "LB103", "message": "S4 烘干温区波动预警", "level": "warning"},
            ],
            "recipes": [],
            "macros": [
                {
                    "id": "m_sim_25d",
                    "macro_id": 0,
                    "name": "Sim_25D_Twin",
                    "periodic_ms": 500,
                    "code": SIM_MACRO_CODE,
                }
            ],
        },
        "extensions": {"prod_pack": "PROD-3169X"},
    }
    return normalize_ir(ir)


def export_cmt3169x_25d_cmtp(out_path: str | Path) -> dict[str, Any]:
    """一键导出 cMT3169X 2.5D 数字孪生完整 .cmtp 工程。"""
    ir = build_cmt3169x_25d_ir()
    plugin = WeintekEbproPlugin()
    return plugin.export_editable(ir, Path(out_path))
