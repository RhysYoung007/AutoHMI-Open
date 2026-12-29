# -*- coding: utf-8 -*-
"""博世 AIM-3000 白色 GMP 3D 纪实双语灯检机 cMT3169X (.cmtp) 二进制装配 Worker（由 SUPEREBPRO_PY 调用）。

集成能力：
  - 白色 GMP 高精 PNG 皮肤库（卡片、深蓝内嵌 LCD、双态胶囊、底部 5 键导航）；
  - 16 帧写实 3D CAD 拉丝 316L 不锈钢灯检机序列帧（Word Lamp pt=24，受 LW200 驱动，支持调速与故障红瓶剔废）；
  - 原生 JS Object (0x68 / pt=104) 移位追踪 & HVLD 实时示波器（纯 Weintek Canvas SDK，AES-128-ECB 信封）；
  - 2 条 Local HMI 仿真宏（开机自动初始化 AUTO RUN + 200ms 周期物理状态机，零 PLC 即开即动）；
  - 4 大原生高级子系统：CEBRecipeContainerS 配方数据库 (pt=67)、CEventLog 报警 (pt=50)、
    CDataLog 连续 3 通道资料取样 (pt=41 + pt=57)、Section17.a 全局操作审计 (pt=69 OV_0)；
  - 原生 CLabelObject 二维中英双语文字库（绑定 LW-9134 一键实时中英切换）+ 原生 RTC 时钟 + 仪表盘 + 棒图。
"""
from __future__ import annotations

import copy
import json
import os
import struct
import sys
import uuid
from pathlib import Path
from types import MethodType
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_JS_0X68_PROFILE_BIN = ROOT / "studio" / "backend" / "data" / "native_profiles" / "js_object_0x68_flat_492.bin"

# ---------------------------------------------------------------------------
# 一、Weintek cMT X 原生纯净 JS Object (0x68) 脚本：12 工位移位追踪 + HVLD 示波器
#     严格遵循 Weintek Canvas SDK：零 DOM / 零 window / 零 requestAnimationFrame
# ---------------------------------------------------------------------------
AIM3000_JS_SCOPE_CODE = """// Bosch AIM-3000 Shift-Register & HVLD Real-Time Oscilloscope (Weintek JS Object 0x68)
var canvas = new Canvas();
var ma = new MouseArea();
this.widget.add(canvas);
this.widget.add(ma);

var W = 880, H = 150;
var st = { bpm: 420, leakX100: 420, ngTimer: 0, running: 1, tick: 0 };
var wave = [];
for (var i = 0; i < 64; i++) wave.push(4.2);
var pockets = [];
for (var j = 0; j < 12; j++) pockets.push(0); // 0=OK, 2=NG

ma.on('mousedown', function() {
  st.ngTimer = 18;
});

function drawScene() {
  canvas.clearRect(0, 0, W, H);
  canvas.fillStyle = '#0B1628';
  canvas.fillRect(0, 0, W, H);
  canvas.strokeStyle = '#253D5B';
  canvas.lineWidth = 1;
  canvas.strokeRect(0.5, 0.5, W - 1, H - 1);

  canvas.strokeStyle = '#1E3A5F';
  canvas.beginPath();
  canvas.moveTo(436, 10);
  canvas.lineTo(436, H - 10);
  canvas.stroke();

  canvas.fillStyle = '#93C5FD';
  canvas.font = 'bold 12px Arial';
  canvas.textAlign = 'left';
  canvas.fillText('12-POCKET SHIFT REGISTER / 12\u5de5\u4f4d\u79fb\u4f4d\u8ffd\u8e2a', 14, 22);

  var isNg = (st.ngTimer > 0);
  canvas.fillStyle = isNg ? '#F87171' : '#34D399';
  canvas.textAlign = 'right';
  canvas.fillText(isNg ? 'NG REJECT ACTIVE' : ('TRACKING ' + st.bpm + ' BPM'), 422, 22);

  canvas.strokeStyle = '#334E6E';
  canvas.lineWidth = 3;
  canvas.beginPath();
  canvas.moveTo(28, 76);
  canvas.lineTo(410, 76);
  canvas.stroke();

  var stNames = ['S1', 'S2', 'S3', 'S4', 'S5', 'S6'];
  for (var p = 0; p < 12; p++) {
    var px = 28 + p * 34.5;
    var py = 76;
    var v = pockets[p];
    var fillC = '#10B981';
    var ringC = '#6EE7B7';
    if (v === 2) { fillC = '#EF4444'; ringC = '#FCA5A5'; }
    else if (p === 4 || p === 5 || p === 8) { fillC = '#0EA5E9'; ringC = '#7DD3FC'; }
    canvas.fillStyle = fillC;
    canvas.beginPath();
    canvas.arc(px, py, (v === 2 ? 11 : 9), 0, Math.PI * 2);
    canvas.fill();
    canvas.strokeStyle = ringC;
    canvas.lineWidth = 1.5;
    canvas.stroke();
    canvas.fillStyle = '#FFFFFF';
    canvas.font = 'bold 10px Arial';
    canvas.textAlign = 'center';
    canvas.fillText(v === 2 ? 'NG' : String(p + 1), px, py + 4);
  }
  var markIdx = [0, 2, 4, 6, 8, 11];
  for (var m = 0; m < 6; m++) {
    var mx = 28 + markIdx[m] * 34.5;
    canvas.fillStyle = (m === 4 && isNg) ? '#F87171' : '#94A3B8';
    canvas.font = 'bold 11px Arial';
    canvas.textAlign = 'center';
    canvas.fillText(stNames[m], mx, 112);
  }
  canvas.fillStyle = '#10B981'; canvas.fillRect(16, 127, 10, 10);
  canvas.fillStyle = '#CBD5E1'; canvas.font = '11px Arial'; canvas.textAlign = 'left';
  canvas.fillText('OK Pass', 30, 136);
  canvas.fillStyle = '#0EA5E9'; canvas.fillRect(102, 127, 10, 10);
  canvas.fillStyle = '#CBD5E1'; canvas.fillText('Vision/HVLD', 116, 136);
  canvas.fillStyle = '#EF4444'; canvas.fillRect(208, 127, 10, 10);
  canvas.fillStyle = '#CBD5E1'; canvas.fillText('NG Reject (Tap to Test)', 222, 136);

  var ox = 452, oy = 32, ow = 412, oh = 94;
  canvas.fillStyle = '#93C5FD';
  canvas.font = 'bold 12px Arial';
  canvas.textAlign = 'left';
  canvas.fillText('HVLD LEAKAGE SCOPE / \u5fae\u6f0f\u7535\u6d41\u793a\u6ce2 (0-25 uA)', ox, 22);
  var curUa = st.leakX100 / 100.0;
  canvas.fillStyle = curUa >= 12.0 ? '#F87171' : '#38BDF8';
  canvas.textAlign = 'right';
  canvas.fillText(curUa.toFixed(2) + ' uA', ox + ow, 22);

  canvas.fillStyle = '#07101E';
  canvas.fillRect(ox, oy, ow, oh);
  canvas.strokeStyle = 'rgba(56,189,248,0.16)';
  canvas.lineWidth = 1;
  for (var gx = 0; gx <= 8; gx++) {
    var x = ox + gx * (ow / 8);
    canvas.beginPath(); canvas.moveTo(x, oy); canvas.lineTo(x, oy + oh); canvas.stroke();
  }
  for (var gy = 0; gy <= 4; gy++) {
    var y = oy + gy * (oh / 4);
    canvas.beginPath(); canvas.moveTo(ox, y); canvas.lineTo(ox + ow, y); canvas.stroke();
  }
  var limY = oy + oh - (12.0 / 25.0) * oh;
  canvas.strokeStyle = 'rgba(239,68,68,0.75)';
  canvas.lineWidth = 1.5;
  canvas.beginPath(); canvas.moveTo(ox, limY); canvas.lineTo(ox + ow, limY); canvas.stroke();
  canvas.fillStyle = '#FCA5A5';
  canvas.font = '10px Arial';
  canvas.textAlign = 'left';
  canvas.fillText('LIMIT 12.0 uA', ox + 4, limY - 3);

  canvas.strokeStyle = curUa >= 12.0 ? '#F87171' : '#38BDF8';
  canvas.lineWidth = 2.2;
  canvas.beginPath();
  for (var k = 0; k < wave.length; k++) {
    var wx = ox + (k / (wave.length - 1)) * ow;
    var wv = Math.max(0.5, Math.min(24.5, wave[k]));
    var wy = oy + oh - (wv / 25.0) * oh;
    if (k === 0) canvas.moveTo(wx, wy);
    else canvas.lineTo(wx, wy);
  }
  canvas.stroke();

  canvas.fillStyle = '#64748B';
  canvas.font = '10px Arial';
  canvas.textAlign = 'left';
  canvas.fillText('0 uA', ox, oy + oh + 13);
  canvas.textAlign = 'right';
  canvas.fillText('25 uA  |  Weintek Native Canvas 0x68', ox + ow, oy + oh + 13);
}

function pollPlc() {
  st.tick++;
  for (var i = pockets.length - 1; i > 0; i--) pockets[i] = pockets[i - 1];
  pockets[0] = 0;
  // 每 38 拍（约 6 秒）自动演示 1 次电晕检出脉冲，亦支持点击示波器即时触发 NG 移位追踪
  if (st.tick % 38 === 20 && st.ngTimer === 0) st.ngTimer = 14;
  if (st.ngTimer > 0) {
    var posNg = Math.min(11, Math.max(4, 15 - st.ngTimer));
    pockets[posNg] = 2;
    st.leakX100 = (posNg >= 7 && posNg <= 10) ? 1860 : 450;
    st.ngTimer--;
  } else {
    st.leakX100 = Math.round(420 + Math.sin(st.tick * 0.65) * 35);
  }
  wave.shift();
  wave.push(st.leakX100 / 100.0);
  drawScene();
}

drawScene();
setInterval(pollPlc, 160);
"""

# ---------------------------------------------------------------------------
# 二、Local HMI 仿真宏指令（100% 纯 EBPro Macro C 语法，零 PLC 自动运转）
# ---------------------------------------------------------------------------
AIM3000_MACRO_INIT = """macro_command main()
bool b_on = true
bool b_off = false
short bpm = 420
short tur_rpm = 350
short spin_rpm = 3200
short brake_ms = 1850
short hvld_kv = 1850
short leak_ua = 420
short yield_val = 9948
int total_vials = 128460
short rej_rate = 52
short cnt_part = 18
short cnt_cosm = 7
short cnt_fill = 4
short cnt_hvld = 9
short zero_v = 0
short one_v = 1
short g_idx = 6

SetData(b_on, "Local HMI", LB, 10, 1)
SetData(b_off, "Local HMI", LB, 11, 1)
SetData(b_off, "Local HMI", LB, 12, 1)
SetData(b_off, "Local HMI", LB, 15, 1)
SetData(b_off, "Local HMI", LB, 20, 1)
SetData(b_off, "Local HMI", LB, 21, 1)
SetData(b_off, "Local HMI", LB, 22, 1)
SetData(b_off, "Local HMI", LB, 30, 1)
SetData(b_off, "Local HMI", LB, 31, 1)
SetData(b_off, "Local HMI", LB, 32, 1)
SetData(b_off, "Local HMI", LB, 33, 1)
SetData(b_off, "Local HMI", LB, 34, 1)

SetData(bpm, "Local HMI", LW, 100, 1)
SetData(tur_rpm, "Local HMI", LW, 101, 1)
SetData(spin_rpm, "Local HMI", LW, 102, 1)
SetData(brake_ms, "Local HMI", LW, 103, 1)
SetData(hvld_kv, "Local HMI", LW, 105, 1)
SetData(leak_ua, "Local HMI", LW, 106, 1)
SetData(rej_rate, "Local HMI", LW, 107, 1)
SetData(bpm, "Local HMI", LW, 108, 1)
SetData(yield_val, "Local HMI", LW, 110, 1)
SetData(total_vials, "Local HMI", LW, 112, 1)
SetData(rej_rate, "Local HMI", LW, 114, 1)
SetData(cnt_part, "Local HMI", LW, 120, 1)
SetData(cnt_cosm, "Local HMI", LW, 121, 1)
SetData(cnt_fill, "Local HMI", LW, 122, 1)
SetData(cnt_hvld, "Local HMI", LW, 123, 1)
SetData(zero_v, "Local HMI", LW, 150, 1)
SetData(zero_v, "Local HMI", LW, 151, 1)
SetData(zero_v, "Local HMI", LW, 200, 1)
SetData(zero_v, "Local HMI", LW, 201, 1)
SetData(zero_v, "Local HMI", LW, 202, 1)
SetData(g_idx, "Local HMI", LW, 205, 1)
SetData(one_v, "Local HMI", LW, 206, 1)
SetData(zero_v, "Local HMI", LW, 207, 1)
SetData(zero_v, "Local HMI", LW, 208, 1)
SetData(zero_v, "Local HMI", LW, 209, 1)
SetData(zero_v, "Local HMI", LW, 9134, 1)
end macro_command
"""

AIM3000_MACRO_CTRL = """macro_command main()
bool rst_flag = false
bool estop_flag = false
bool run_flag = true
bool lang_en = false
bool inj_flag = false
bool r0_btn = false
bool r1_btn = false
bool r2_btn = false
bool b_on = true
bool b_off = false
short bpm = 420
short spin_rpm = 3200
short brake_ms = 1850
short hvld_kv = 1850
short rec_sel = 0
short rec_prev = 0
short lang_id = 0
short run_st = 1
short estop_st = 0
short inj_st = 0
short ng_cnt = 0
short zero_v = 0

GetData(run_flag, "Local HMI", LB, 10, 1)
GetData(rst_flag, "Local HMI", LB, 12, 1)
GetData(estop_flag, "Local HMI", LB, 11, 1)
GetData(lang_en, "Local HMI", LB, 15, 1)
GetData(inj_flag, "Local HMI", LB, 20, 1)
GetData(r0_btn, "Local HMI", LB, 25, 1)
GetData(r1_btn, "Local HMI", LB, 26, 1)
GetData(r2_btn, "Local HMI", LB, 27, 1)
GetData(rec_sel, "Local HMI", LW, 150, 1)
GetData(rec_prev, "Local HMI", LW, 151, 1)
GetData(ng_cnt, "Local HMI", LW, 202, 1)

if lang_en == true then
    lang_id = 1
else
    lang_id = 0
end if
SetData(lang_id, "Local HMI", LW, 9134, 1)
SetData(lang_id, "Local HMI", LW, 207, 1)

if run_flag == true then
    run_st = 1
else
    run_st = 0
end if
if estop_flag == true then
    estop_st = 1
    run_st = 0
else
    estop_st = 0
end if
if inj_flag == true or ng_cnt > 0 then
    inj_st = 1
else
    inj_st = 0
end if
SetData(run_st, "Local HMI", LW, 206, 1)
SetData(estop_st, "Local HMI", LW, 208, 1)
SetData(inj_st, "Local HMI", LW, 209, 1)

if rst_flag == true then
    SetData(b_off, "Local HMI", LB, 11, 1)
    SetData(b_off, "Local HMI", LB, 12, 1)
    SetData(b_off, "Local HMI", LB, 20, 1)
    SetData(b_off, "Local HMI", LB, 21, 1)
    SetData(b_off, "Local HMI", LB, 22, 1)
    SetData(b_off, "Local HMI", LB, 30, 1)
    SetData(b_off, "Local HMI", LB, 31, 1)
    SetData(b_off, "Local HMI", LB, 32, 1)
    SetData(b_off, "Local HMI", LB, 33, 1)
    SetData(b_off, "Local HMI", LB, 34, 1)
    SetData(zero_v, "Local HMI", LW, 202, 1)
    estop_flag = false
end if

if r0_btn == true then
    rec_sel = 0
    SetData(b_off, "Local HMI", LB, 25, 1)
    SetData(rec_sel, "Local HMI", LW, 150, 1)
end if
if r1_btn == true then
    rec_sel = 1
    SetData(b_off, "Local HMI", LB, 26, 1)
    SetData(rec_sel, "Local HMI", LW, 150, 1)
end if
if r2_btn == true then
    rec_sel = 2
    SetData(b_off, "Local HMI", LB, 27, 1)
    SetData(rec_sel, "Local HMI", LW, 150, 1)
end if

if rec_sel <> rec_prev then
    if rec_sel == 0 then
        bpm = 420
        spin_rpm = 3200
        brake_ms = 1850
        hvld_kv = 1850
    end if
    if rec_sel == 1 then
        bpm = 360
        spin_rpm = 2800
        brake_ms = 2100
        hvld_kv = 2200
    end if
    if rec_sel == 2 then
        bpm = 300
        spin_rpm = 2400
        brake_ms = 2400
        hvld_kv = 1600
    end if
    rec_prev = rec_sel
    SetData(bpm, "Local HMI", LW, 100, 1)
    SetData(spin_rpm, "Local HMI", LW, 102, 1)
    SetData(brake_ms, "Local HMI", LW, 103, 1)
    SetData(hvld_kv, "Local HMI", LW, 105, 1)
    SetData(rec_prev, "Local HMI", LW, 151, 1)
end if

if estop_flag == true then
    SetData(b_off, "Local HMI", LB, 10, 1)
    SetData(b_on, "Local HMI", LB, 33, 1)
end if
end macro_command
"""

AIM3000_MACRO_SIM = """macro_command main()
bool run_flag = false
bool estop_flag = false
bool inj_mix = false
bool inj_hvld = false
bool inj_cosm = false
bool b_on = true
bool b_off = false
short bpm = 420
short tur_rpm = 350
short leak_ua = 42
short yield_val = 9948
short rej_rate = 52
int total_vials = 128460
short cnt_part = 18
short cnt_cosm = 7
short cnt_fill = 4
short cnt_hvld = 9
short frame_idx = 0
short tick = 0
short ng_cnt = 0
short inc_vials = 2
short ng_step = 0
short mod_tick = 0
short g_idx = 6
GetData(run_flag, "Local HMI", LB, 10, 1)
GetData(estop_flag, "Local HMI", LB, 11, 1)
GetData(inj_mix, "Local HMI", LB, 20, 1)
GetData(inj_hvld, "Local HMI", LB, 21, 1)
GetData(inj_cosm, "Local HMI", LB, 22, 1)
GetData(bpm, "Local HMI", LW, 100, 1)
GetData(total_vials, "Local HMI", LW, 112, 1)
GetData(cnt_part, "Local HMI", LW, 120, 1)
GetData(cnt_cosm, "Local HMI", LW, 121, 1)
GetData(cnt_fill, "Local HMI", LW, 122, 1)
GetData(cnt_hvld, "Local HMI", LW, 123, 1)
GetData(frame_idx, "Local HMI", LW, 200, 1)
GetData(tick, "Local HMI", LW, 201, 1)
GetData(ng_cnt, "Local HMI", LW, 202, 1)
if estop_flag == true then
    run_flag = false
end if
if run_flag == true then
    if bpm < 100 then
        bpm = 100
    end if
    if bpm > 600 then
        bpm = 600
    end if
    tur_rpm = (bpm * 10) / 12
    tick = tick + 1
    if tick > 30000 then
        tick = 0
    end if
    if ng_cnt == 0 then
        if inj_mix == true then
            ng_cnt = 16
            cnt_part = cnt_part + 1
            cnt_hvld = cnt_hvld + 1
            SetData(b_on, "Local HMI", LB, 30, 1)
            SetData(b_on, "Local HMI", LB, 31, 1)
        end if
        if inj_hvld == true then
            ng_cnt = 16
            cnt_hvld = cnt_hvld + 1
            SetData(b_on, "Local HMI", LB, 30, 1)
        end if
        if inj_cosm == true then
            ng_cnt = 16
            cnt_cosm = cnt_cosm + 1
            SetData(b_on, "Local HMI", LB, 32, 1)
        end if
    end if
    if ng_cnt > 0 then
        ng_step = (16 - ng_cnt) / 4
        if ng_step > 3 then
            ng_step = 3
        end if
        frame_idx = 12 + ng_step
        leak_ua = 1860
        rej_rate = 165
        yield_val = 9835
        ng_cnt = ng_cnt - 1
        if ng_cnt == 0 then
            SetData(b_off, "Local HMI", LB, 20, 1)
            SetData(b_off, "Local HMI", LB, 21, 1)
            SetData(b_off, "Local HMI", LB, 22, 1)
        end if
    else
        if frame_idx >= 12 then
            frame_idx = 0
        end if
        mod_tick = tick % 2
        if bpm >= 480 then
            frame_idx = (frame_idx + 2) % 12
        else
            if bpm <= 220 then
                if mod_tick == 0 then
                    frame_idx = (frame_idx + 1) % 12
                end if
            else
                frame_idx = (frame_idx + 1) % 12
            end if
        end if
        leak_ua = 390 + ((tick % 7) * 10)
        rej_rate = 48 + (tick % 9)
        yield_val = 10000 - rej_rate
    end if
    inc_vials = bpm / 180
    if inc_vials < 1 then
        inc_vials = 1
    end if
    total_vials = total_vials + inc_vials
    if (tick % 60) == 0 then
        cnt_fill = cnt_fill + 1
    end if
    g_idx = (bpm - 100) / 50
    if g_idx < 0 then
        g_idx = 0
    end if
    if g_idx > 10 then
        g_idx = 10
    end if
    SetData(tur_rpm, "Local HMI", LW, 101, 1)
    SetData(leak_ua, "Local HMI", LW, 106, 1)
    SetData(rej_rate, "Local HMI", LW, 107, 1)
    SetData(bpm, "Local HMI", LW, 108, 1)
    SetData(yield_val, "Local HMI", LW, 110, 1)
    SetData(total_vials, "Local HMI", LW, 112, 1)
    SetData(rej_rate, "Local HMI", LW, 114, 1)
    SetData(cnt_part, "Local HMI", LW, 120, 1)
    SetData(cnt_cosm, "Local HMI", LW, 121, 1)
    SetData(cnt_fill, "Local HMI", LW, 122, 1)
    SetData(cnt_hvld, "Local HMI", LW, 123, 1)
    SetData(frame_idx, "Local HMI", LW, 200, 1)
    SetData(tick, "Local HMI", LW, 201, 1)
    SetData(ng_cnt, "Local HMI", LW, 202, 1)
    SetData(g_idx, "Local HMI", LW, 205, 1)
end if
end macro_command
"""


def _build_js_0x68_object(rect: tuple[int, int, int, int], js_source: str, CPartObject) -> Any:
    """用 AES-128-ECB（环境变量密钥）打包原生 Weintek JS Object (0x68 / pt=104) 扁平母本。"""
    from Crypto.Cipher import AES

    if not _JS_0X68_PROFILE_BIN.is_file():
        raise FileNotFoundError(f"未找到 JS 0x68 母本: {_JS_0X68_PROFILE_BIN}")
    raw = bytearray(_JS_0X68_PROFILE_BIN.read_bytes())
    x1, y1, x2, y2 = [int(v) for v in rect]
    old_x1, old_y1, _, _ = struct.unpack_from("<4H", raw, 44)
    struct.pack_into("<4H", raw, 44, x1, y1, x2, y2)
    old_anc = struct.pack("<4H", old_x1, old_y1, old_x1, old_y1)
    anc_pos = raw.find(old_anc, 160, 320)
    if anc_pos >= 0:
        struct.pack_into("<4H", raw, anc_pos, x1, y1, x1, y1)

    co = raw.find(b"co\x01\x00", max(0, len(raw) - 2048))
    if co < 0:
        raise RuntimeError("js_object 0x68 未找到 co\\x01\\x00 脚本信封头")
    iv_len = struct.unpack_from("<I", raw, co + 4)[0]
    old_ct_off = co + 8 + iv_len
    old_ct_len = struct.unpack_from("<I", raw, old_ct_off)[0]
    prefix_js = bytes(raw[:old_ct_off])
    tail_js = bytes(raw[old_ct_off + 4 + old_ct_len :])

    key_str = os.environ.get("WEINVIEW_CMTP_AES_KEY", "")
    key = key_str.encode("utf-8")
    if len(key) != 16:
        raise RuntimeError("WEINVIEW_CMTP_AES_KEY 未设置或长度非 16 字节")
    js_bytes = js_source.encode("utf-8")
    plain = js_bytes + b"T"
    rem = len(plain) % 16
    if rem:
        plain += b"\x00" * (16 - rem)
    ct = AES.new(key, AES.MODE_ECB).encrypt(plain)
    dec = AES.new(key, AES.MODE_ECB).decrypt(ct).rstrip(b"\x00")
    if not dec.endswith(b"T") or dec[:-1] != js_bytes:
        raise RuntimeError("js_object 0x68 加密往返自校验失败")

    payload = prefix_js + struct.pack("<I", len(ct)) + ct + tail_js
    obj = CPartObject()
    obj.part_type = 104
    obj.is_wtk_object = False
    obj._raw_payload = payload
    obj._raw_nested_cobjects = []
    obj.rect = (x1, y1, x2, y2)
    obj.serialize_to = MethodType(lambda _s, w, b=payload: w.write_bytes(b), obj)
    return obj


def _clone_clean_window(doc: Any, src_win: Any, slot_id: int, title: str, bg_cr: int, border_cr: int) -> Any:
    """从 W10 安全克隆指定编号的新窗口，保留唯一图层 GUID 与 pt=45 纯净底色。"""
    if slot_id in doc.windows:
        win = doc.windows[slot_id]
        bg_proto = next((o for o in win.all_objects if getattr(o, "part_type", None) == 45), None)
        for lyr in win.layers:
            if hasattr(lyr, "objects"):
                lyr.objects.clear()
        if not win.layers:
            win.ensure_layer("Layer 1")
        if bg_proto is not None:
            win.layers[0].objects.append(bg_proto)
    else:
        win = copy.deepcopy(src_win)
        win.slot_index = slot_id
        for lyr in win.layers:
            if hasattr(lyr, "guid"):
                lyr.guid = uuid.uuid4().bytes_le
            if hasattr(lyr, "objects"):
                lyr.objects.clear()
        if not win.layers:
            win.ensure_layer("Layer 1")
        bg_proto = next((o for o in src_win.all_objects if getattr(o, "part_type", None) == 45), None)
        if bg_proto is not None:
            bg_c = copy.deepcopy(bg_proto)
            win.layers[0].objects.append(bg_c)
        doc.windows[slot_id] = win

    win.title = title[:24]
    win.width = 1920
    win.height = 1080
    bg_obj = next((o for o in win.all_objects if getattr(o, "part_type", None) == 45), None)
    if bg_obj is not None:
        bg_obj.rect = (0, 0, 1919, 1079)
        if getattr(bg_obj, "base", None) is not None:
            bg_obj.base.rect = (0, 0, 1919, 1079)
            if bg_obj.base.state_colors:
                sc = list(bg_obj.base.state_colors)
                sc[0] = (bg_cr, border_cr)
                bg_obj.base.state_colors = sc
    return win


def main() -> None:
    req = json.loads(sys.stdin.read())
    template_path = str(req["template_path"])
    out_path = str(req["out_path"])
    assets = dict(req["assets"])

    from emtp_toolkit import EmtpDocument
    from emtp_toolkit.carchive import CArchiveReader
    from emtp_toolkit.objects import CDrawObject, CPartObject, PartAddressSlot, rgb
    from emtp_toolkit.subsystems import CDataLog, CEventLog
    from studio.backend.weintek_codec.emtp_phase3b_writer import (
        _apply_cjk_zero_warning_fonts,
        _build_event_display_cmt,
        _build_history_display_cmt,
        _build_ov0_object,
        _build_trend_display_cmt,
    )

    doc = EmtpDocument.load(template_path)
    ui_font = "Droid Sans Fallback"

    # 全工程统一 CJK 安全字体（Section11 全 24 语种 + Port + EventLog），彻底清零 Arial 中文编译警告
    _apply_cjk_zero_warning_fonts(doc, ui_font)

    # -----------------------------------------------------------------------
    # 1. 导入全套 PNG 皮肤与 16 帧 3D 序列至 Picture Library
    # -----------------------------------------------------------------------
    g: dict[str, bytes] = {}

    def _imp1(key: str) -> bytes:
        entry = doc.import_picture_group([assets[key]], group_name=f"aim_{key}")
        g[key] = entry.group_guid
        return entry.group_guid

    def _imp_multi(key: str, paths: list[str]) -> bytes:
        entry = doc.import_picture_group(paths, group_name=f"aim_{key}")
        g[key] = entry.group_guid
        return entry.group_guid

    # 单状态静态卡片 / 背景图组 (1 state -> make_picture / make_numeric_display)
    for single_key in (
        "topbar_bg",
        "card_w10_params",
        "card_w10_recipes",
        "card_w10_defects",
        "card_w10_stage",
        "card_w10_js",
        "card_w10_kpi",
        "card_w10_kpi_blue",
        "card_w10_meter",
        "card_w10_bar",
        "card_w10_trend",
        "card_w10_alarm",
        "card_w11_left",
        "card_w11_right",
        "card_w12_half",
        "card_w13_half",
        "lcd_param",
        "lcd_defect",
        "lcd_kpi_big",
        "lcd_kpi_blue",
        "lcd_small",
        "lcd_clock",
    ):
        _imp1(single_key)

    # 严格匹配各控件原生 state_count：
    # - numeric_input (pt=29): 4 states
    # - function_key (pt=33) & bit_switch (pt=25) & multi_state_switch (pt=28): 2 states
    # - word_lamp rec_top (pt=24): 3 states
    # - word_lamp stage_3d (pt=24): 16 states
    _imp_multi("lcd_setpoint", [assets["lcd_setpoint"]] * 4)
    _imp_multi("recipe_row_idle", [assets["recipe_row_idle"], assets["recipe_row_active"]])
    _imp_multi("recipe_row_active", [assets["recipe_row_active"], assets["recipe_row_idle"]])
    _imp_multi("dock_active", [assets["dock_active"], assets["dock_active"]])
    _imp_multi("dock_idle", [assets["dock_idle"], assets["dock_active"]])
    _imp_multi("btn_action_sm", [assets["btn_action_sm"], assets["btn_action_sm"]])
    _imp_multi("btn_fault_sm", [assets["btn_fault_sm"], assets["btn_fault_sm"]])
    _imp_multi("pill_run", [assets["pill_run_off"], assets["pill_run_on"]])
    _imp_multi("pill_rec3", [assets["pill_run_on"], assets["pill_run_on"], assets["pill_run_on"]])
    _imp_multi("pill_badge_sm3", [assets["pill_badge_sm"]] * 3)
    _imp_multi("pill_lang", [assets["pill_lang_zh"], assets["pill_lang_en"]])
    _imp_multi("pill_estop", [assets["pill_estop_off"], assets["pill_estop_on"]])
    _imp_multi("dock_inject", [assets["dock_inject_off"], assets["dock_inject_on"]])
    _imp_multi("gauge_dial", list(assets["gauge_frames"]))
    _imp_multi("stage_3d", list(assets["stage_3d_frames"]))

    # -----------------------------------------------------------------------
    # 2. 注册全屏中英双语文字标签库 (CLabelObject, Language 0=简中, Language 1=EN)
    # -----------------------------------------------------------------------
    labels_registered: list[str] = []

    def _reg_lbl(key: str, zh: str | list[str], en: str | list[str]) -> str:
        zlist = [zh] if isinstance(zh, str) else list(zh)
        elist = [en] if isinstance(en, str) else list(en)
        doc.add_label(key, {0: zlist, 1: elist}, state_count=max(len(zlist), len(elist)))
        labels_registered.append(key)
        return key

    def _mk_text(
        rect: tuple[int, int, int, int],
        key: str,
        zh: str,
        en: str,
        *,
        font_size: int = 14,
        color: int = rgb(15, 23, 42),
        align: int = 0,
        bold: bool = False,
        bg_color: int | None = None,
    ) -> Any:
        _reg_lbl(key, zh, en)
        o = CPartObject.make_text(
            zh, rect, font_name=ui_font, font_size=font_size, text_color=color, bg_color=bg_color, align=align, bold=bold
        )
        o.bind_label(key)
        return o

    def _mk_lcd_num(
        addr: str,
        rect: tuple[int, int, int, int],
        pic_key: str,
        *,
        data_format: int = 6,
        int_digits: int = 4,
        frac_digits: int = 0,
        font_size: int = 20,
        text_color: int = rgb(125, 211, 252),
        editable: bool = False,
        low_limit: float = 0.0,
        high_limit: float = 999999.0,
    ) -> Any:
        if editable:
            o = CPartObject.make_numeric_input(
                addr,
                rect,
                data_format=data_format,
                int_digits=int_digits,
                frac_digits=frac_digits,
                low_limit=low_limit,
                high_limit=high_limit,
                font_name=ui_font,
                font_size=font_size,
                text_color=text_color,
                bg_color=rgb(11, 22, 40),
                flat=True,
                picture_guid=g[pic_key],
                bold=True,
                align=1,
            )
        else:
            o = CPartObject.make_numeric_display(
                addr,
                rect,
                data_format=data_format,
                int_digits=int_digits,
                frac_digits=frac_digits,
                font_name=ui_font,
                font_size=font_size,
                text_color=text_color,
                bg_color=rgb(11, 22, 40),
                flat=True,
                picture_guid=g[pic_key],
                bold=True,
                align=1,
            )
        # 整数缩放寄存器的设备小数位必须与显示小数位一致（如 185 -> 18.5, 9948 -> 99.48）
        o.type_params["device_frac_digits"] = int(frac_digits)
        if data_format in (7, 8, 10):
            o.slots[0].data_width = 4
        return o

    # -----------------------------------------------------------------------
    # 3. 写入 4 大高级子系统 + 2 条 Local HMI 仿真宏
    # -----------------------------------------------------------------------
    # 3.1 配方数据库 (CEBRecipeContainerS：严格遵守 uint16 display_width<=8，浮点工艺值采用 float32，短表头零截断)
    rt = doc.create_recipe_table("AIM3000_Recipes")
    rt.add_column("ProductSpec", data_type=11, size=20, display_width=18, default_value="2mL_Ampoule_WFI")
    rt.add_column("RPM", data_type=6, decimals=0, display_width=6, default_value="3200")
    rt.add_column("Brake", data_type=10, decimals=2, display_width=6, default_value="18.50")
    rt.add_column("HVLD", data_type=10, decimals=2, display_width=6, default_value="18.50")
    rt.add_column("BPM", data_type=6, decimals=0, display_width=6, default_value="420")
    rt.add_column("Limit", data_type=10, decimals=2, display_width=6, default_value="12.00")
    rt.add_record(["2mL_Ampoule_WFI", 3200, "18.50", "18.50", 420, "12.00"])
    rt.add_record(["10mL_Vial_Inj", 2800, "21.00", "22.00", 360, "12.00"])
    rt.add_record(["5mL_Lyo_Cake", 2400, "24.00", "16.00", 300, "11.00"])

    # 3.2 事件/报警登录 (CEventLog, 6 条真实位/字报警，使用标准 category=0 -> 内部码 51/0x33)
    alarm_defs = [
        ("bit", "LB30", "ON", 0.0, "[HVLD] 高压微漏击穿，已踢入红轨剔废 / HVLD Leak Rejected"),
        ("bit", "LB31", "ON", 0.0, "[VISION] 旋瓶急停双检可见异物剔废 / Visible Particle Rejected"),
        ("bit", "LB32", "ON", 0.0, "[COSMETIC] 外观划痕或铝盖异常 / Cosmetic Cap Defect"),
        ("bit", "LB33", "ON", 0.0, "[SAFETY] 急停触发，12工位主转盘制动 / E-Stop Activated"),
        ("bit", "LB34", "ON", 0.0, "[INFEED] 进瓶螺杆阻塞预警 / Infeed Auger Jam Warning"),
        ("word", "LW106", ">", 1200.0, "[HVLD] 微漏电流超 12.00 uA 阈值 / Leak Current > 12.00 uA"),
    ]
    for mode, addr, cond, thr, msg in alarm_defs:
        if mode == "bit":
            ev = CEventLog.make_bit_alarm(addr, msg, trigger_on=(cond == "ON"), category=0, enable_beep=False, save_history=True)
        else:
            ev = CEventLog.make_word_alarm(addr, msg, condition=4, threshold=thr, save_history=True)
        ev.font_name = ui_font
        doc.add_alarm(ev)

    # 3.3 资料取样 (CDataLog DL#0：连续 3 通道 LW106 HVLD电流 / LW107 剔废率 / LW108 产线速度)
    dl_obj = CDataLog.make_periodic(
        "AIM3000_Telemetry",
        "LW106",
        interval_sec=0.5,
        max_records=2000,
        save_to_history=True,
        history_folder="aim3000_log",
        retention_days=30,
        channels=[
            ("HVLD_uA_x10", 2),
            ("RejectRate_x100", 2),
            ("Speed_BPM", 2),
        ],
    )
    dl_idx = int(doc.add_datalog(dl_obj))

    # 3.4 全局操作记录设置 (Section17.a)
    doc.sec17.a_enabled = 1
    doc.sec17.a_u32 = 500

    # 3.5 仿真宏 (Macro 0 开机初始化 + Macro 1 控制/配方同步 + Macro 2 200ms 周期状态机，单条均 < 3KB)
    doc.add_macro("aim3000_init", AIM3000_MACRO_INIT, macro_id=0, periodic=False, run_on_init=True)
    doc.add_macro("aim3000_ctrl", AIM3000_MACRO_CTRL, macro_id=1, periodic=True, period_ms=250, run_on_init=False)
    doc.add_macro("aim3000_sim", AIM3000_MACRO_SIM, macro_id=2, periodic=True, period_ms=200, run_on_init=False)

    # -----------------------------------------------------------------------
    # 4. 构造公共顶栏 + 底部 5 键导航的装配辅助函数
    # -----------------------------------------------------------------------
    canvas_bg = rgb(237, 242, 247)   # #EDF2F7 洁净白蓝底
    border_col = rgb(203, 213, 225)
    navy_txt = rgb(15, 23, 42)
    muted_txt = rgb(71, 85, 105)
    white_col = rgb(255, 255, 255)
    blue_accent = rgb(10, 102, 194)

    _reg_lbl("AIM_TITLE", "博世安瓿瓶/西林瓶全自动灯检机数字孪生", "BOSCH AIM-3000 AUTOMATED VISUAL INSPECTION")
    _reg_lbl("AIM_SUBTITLE", "BOSCH AIM-3000 GMP ANNEX 1 · 12工位光学+HVLD", "GMP ANNEX 1 · 12-STATION SPIN-BRAKE VISION & HVLD")
    _reg_lbl("AIM_RUN_STATE", ["已暂停 / STANDBY", "自动运行 / AUTO RUN"], ["STANDBY", "AUTO RUN"])
    _reg_lbl("AIM_LANG_BTN", ["中 / EN", "EN / 中"], ["中 / EN", "EN / 中"])
    _reg_lbl("AIM_ESTOP_BTN", ["急停模拟", "急停触发!"], ["E-STOP", "E-STOP!"])
    _reg_lbl("AIM_DOCK_W10", "工艺孪生主屏 (W10)", "Digital Twin Main (W10)")
    _reg_lbl("AIM_DOCK_W11", "配方数据库 (W11)", "Recipe Database (W11)")
    _reg_lbl("AIM_DOCK_W12", "资料取样趋势 (W12)", "DataLog & Trends (W12)")
    _reg_lbl("AIM_DOCK_W13", "报警与GMP审计 (W13)", "Alarms & GMP Audit (W13)")
    _reg_lbl("AIM_DOCK_INJECT", ["注入异物/微漏演示", "红瓶剔废演示中..."], ["Inject NG Fault", "Rejecting NG Vial..."])

    _reg_lbl("AIM_DOCK_BACK10", "返回主屏演示 (W10)", "Back to Main Twin (W10)")

    def _add_live_toggle_pill(
        lyr: Any,
        *,
        bit_addr: str,
        lamp_word_addr: str,
        rect: tuple[int, int, int, int],
        pic_key: str,
        label_key: str,
        texts: list[str],
        font_size: int = 14,
        state_text_colors: list[int] | None = None,
        text_color: int = white_col,
        label_offset_x: int = 0,
    ) -> None:
        """官方 W71 标准双层方案：底层 Word Lamp (pt=24) 真状态显色 + 顶层透明 Bit Switch (pt=25) 触控区。"""
        wl = CPartObject.make_word_lamp(
            lamp_word_addr, rect,
            state_texts=texts,
            font_name=ui_font, font_size=font_size,
            text_color=text_color, state_text_colors=state_text_colors,
            align=1, bold=True, label_offset_x=label_offset_x,
        )
        wl.bind_picture_group(g[pic_key], custom=True, state_count=2)
        wl.bind_label(label_key)
        lyr.objects.append(wl)

        sw = CPartObject.make_bit_switch(
            bit_addr, rect, style=4, off_text="", on_text="",
            font_name=ui_font, font_size=12,
        )
        sw.common_shape_guid = b"\x00" * 16
        sw.base.pic_group_guid = b"\x00" * 16
        sw.base.fill_lock_flags = 0
        sw.lamp_bit_packed = 0
        lyr.objects.append(sw)

    def _add_chrome(lyr: Any, active_wid: int) -> None:
        # 顶栏皮肤底图
        lyr.objects.append(CPartObject.make_picture((0, 0, 1919, 87), g["topbar_bg"]))
        t1 = CPartObject.make_text(
            "博世安瓿瓶/西林瓶全自动灯检机数字孪生",
            (194, 12, 864, 46),
            font_name=ui_font, font_size=21, text_color=navy_txt, align=0, bold=True,
        )
        t1.bind_label("AIM_TITLE")
        lyr.objects.append(t1)

        t2 = CPartObject.make_text(
            "BOSCH AIM-3000 GMP ANNEX 1 · 12工位光学+HVLD",
            (194, 48, 864, 72),
            font_name=ui_font, font_size=12, text_color=muted_txt, align=0, bold=False,
        )
        t2.bind_label("AIM_SUBTITLE")
        lyr.objects.append(t2)

        # AUTO RUN / STANDBY：W10 采用 Word Lamp (LW-206) + 透明 Bit Switch (LB-10)，开机即亮绿灯
        if active_wid == 10:
            _add_live_toggle_pill(
                lyr,
                bit_addr="LB-10",
                lamp_word_addr="LW-206",
                rect=(880, 14, 1179, 69),
                pic_key="pill_run",
                label_key="AIM_RUN_STATE",
                texts=["已暂停 / STANDBY", "自动运行 / AUTO RUN"],
                font_size=14,
                state_text_colors=[rgb(253, 224, 71), rgb(134, 239, 172)],
                label_offset_x=16,
            )
        else:
            rec_top = CPartObject.make_word_lamp(
                "LW-150", (880, 14, 1179, 69),
                state_texts=["当前配方: 2mL 安瓿", "当前配方: 10mL 西林", "当前配方: 5mL 冻干"],
                state_colors=[rgb(15, 41, 66), rgb(15, 41, 66), rgb(15, 41, 66)],
                font_name=ui_font, font_size=14, text_color=rgb(134, 239, 172), align=1, bold=True, label_offset_x=12,
            )
            rec_top.bind_picture_group(g["pill_rec3"], custom=True, state_count=3)
            lyr.objects.append(rec_top)

        # 原生实时日期 + 时钟深蓝胶囊 (LW-9022..LW-9017，只读 pt=30)
        lyr.objects.append(CPartObject.make_picture((1200, 14, 1579, 69), g["lcd_clock"]))
        clk_c = rgb(125, 211, 252)
        clk_bg = rgb(11, 22, 40)
        for addr_r, dig, rc in (
            ("LW-9022", 4, (1214, 24, 1272, 58)),
            ("LW-9021", 2, (1284, 24, 1316, 58)),
            ("LW-9020", 2, (1328, 24, 1360, 58)),
        ):
            lyr.objects.append(
                CPartObject.make_numeric_display(
                    addr_r, rc, data_format=6, int_digits=dig, frac_digits=0,
                    font_name=ui_font, font_size=16, text_color=clk_c, bg_color=clk_bg, flat=True, bold=True, align=1,
                )
            )
        for sep_t, rc in (
            ("-", (1272, 24, 1284, 58)),
            ("-", (1316, 24, 1328, 58)),
            ("|", (1366, 24, 1384, 58)),
        ):
            lyr.objects.append(
                CPartObject.make_text(sep_t, rc, font_name=ui_font, font_size=16, text_color=rgb(148, 163, 184), align=1, bold=True)
            )
        for cw in CPartObject.make_clock_widgets(
            (1392, 24, 1564, 58), show_seconds=True, text_color=clk_c, bg_color=clk_bg, font_size=16, bold=True, flat=True, font_name=ui_font
        ):
            lyr.objects.append(cw)

        # 中 / EN 原生语言热切：W10 用 Word Lamp (LW-207) + 透明 Bit Switch (LB-15) -> Macro 同步 LW-9134
        if active_wid == 10:
            _add_live_toggle_pill(
                lyr,
                bit_addr="LB-15",
                lamp_word_addr="LW-207",
                rect=(1600, 14, 1743, 69),
                pic_key="pill_lang",
                label_key="AIM_LANG_BTN",
                texts=["中 / EN", "EN / 中"],
                font_size=15,
                text_color=white_col,
            )
        else:
            lang_lmp = CPartObject.make_word_lamp(
                "LW-9134", (1600, 14, 1743, 69),
                state_texts=["中 / EN", "EN / 中"],
                state_colors=[blue_accent, rgb(13, 148, 136)],
                font_name=ui_font, font_size=15, text_color=white_col, align=1, bold=True,
            )
            lang_lmp.bind_picture_group(g["pill_lang"], custom=True, state_count=2)
            lyr.objects.append(lang_lmp)

        # 急停模拟胶囊：W10 采用 Word Lamp (LW-208) + 透明 Bit Switch (LB-11)
        if active_wid == 10:
            _add_live_toggle_pill(
                lyr,
                bit_addr="LB-11",
                lamp_word_addr="LW-208",
                rect=(1760, 14, 1901, 69),
                pic_key="pill_estop",
                label_key="AIM_ESTOP_BTN",
                texts=["急停模拟", "急停触发!"],
                font_size=14,
                text_color=white_col,
            )
        else:
            home_btn = CPartObject.make_function_key(
                (1760, 14, 1901, 69),
                target_window=10, label="主屏 W10",
                bg_color=rgb(51, 65, 85), text_color=white_col, font_name=ui_font, font_size=14, align=1, bold=True,
            )
            home_btn.bind_picture_group(g["pill_estop"], custom=True, state_count=2)
            lyr.objects.append(home_btn)

        # 底部 5 键导航栏 + W10 一键注入故障演示键
        dock_specs = [
            (10, 18, "AIM_DOCK_W10", "工艺孪生主屏 (W10)"),
            (11, 399, "AIM_DOCK_W11", "配方数据库 (W11)"),
            (12, 780, "AIM_DOCK_W12", "资料取样趋势 (W12)"),
            (13, 1161, "AIM_DOCK_W13", "报警与GMP审计 (W13)"),
        ]
        for tw, dx, lkey, zh_t in dock_specs:
            fk = CPartObject.make_function_key(
                (dx, 992, dx + 359, 1059),
                target_window=tw,
                label=zh_t,
                bg_color=blue_accent if tw == active_wid else rgb(30, 41, 59),
                text_color=white_col,
                font_name=ui_font,
                font_size=15,
                align=1,
                bold=True,
            )
            fk.bind_picture_group(g["dock_active" if tw == active_wid else "dock_idle"], custom=True, state_count=2)
            fk.bind_label(lkey)
            lyr.objects.append(fk)

        if active_wid == 10:
            _add_live_toggle_pill(
                lyr,
                bit_addr="LB-20",
                lamp_word_addr="LW-209",
                rect=(1542, 992, 1901, 1059),
                pic_key="dock_inject",
                label_key="AIM_DOCK_INJECT",
                texts=["注入异物/微漏演示", "红瓶剔废演示中..."],
                font_size=15,
                text_color=white_col,
            )
        else:
            back_fk = CPartObject.make_function_key(
                (1542, 992, 1901, 1059),
                target_window=10,
                label="返回主屏演示 (W10)",
                bg_color=rgb(234, 88, 12),
                text_color=white_col,
                font_name=ui_font, font_size=15, align=1, bold=True,
            )
            back_fk.bind_picture_group(g["dock_inject"], custom=True, state_count=2)
            back_fk.bind_label("AIM_DOCK_BACK10")
            lyr.objects.append(back_fk)

    # -----------------------------------------------------------------------
    # 5. 构建 W10：博世 AIM-3000 3D 实体工艺孪生主屏
    # -----------------------------------------------------------------------
    src_w10 = doc.windows[10]
    w10 = _clone_clean_window(doc, src_w10, 10, "AIM3000_Twin_W10", canvas_bg, border_col)
    lyr10 = w10.layers[0]
    _add_chrome(lyr10, 10)

    # --- 左列 (x=18..438)：L1 核心工艺参数 + L2 配方数据库快捷切换 + L3 分类剔废计数 ---
    lyr10.objects.append(CPartObject.make_picture((18, 102, 437, 423), g["card_w10_params"]))
    lyr10.objects.append(_mk_text((42, 111, 416, 137), "W10_L1_HDR", "核心工艺实时参数", "PROCESS TELEMETRY", font_size=15, bold=True))

    param_rows = [
        ("W10_P1", "旋瓶转速", "Spin RPM", "LW-102", 4, 0, "RPM", rgb(96, 165, 250)),
        ("W10_P2", "急停制动", "Brake Time", "LW-103", 2, 2, "ms", rgb(56, 189, 248)),
        ("W10_P3", "HVLD电压", "HVLD Volt", "LW-105", 2, 2, "kV", rgb(251, 191, 36)),
        ("W10_P4", "微漏电流", "Leak Curr", "LW-106", 2, 2, "uA", rgb(52, 211, 153)),
    ]
    for i, (pk, zh_l, en_l, addr, idig, fdig, unit, ucol) in enumerate(param_rows):
        ry = 152 + i * 64
        lyr10.objects.append(_mk_text((32, ry + 8, 146, ry + 36), pk, zh_l, en_l, font_size=13, color=muted_txt, bold=True))
        lyr10.objects.append(
            _mk_lcd_num(addr, (148, ry, 375, ry + 43), "lcd_param", int_digits=idig, frac_digits=fdig, font_size=20, text_color=ucol)
        )
        lyr10.objects.append(CPartObject.make_text(unit, (380, ry + 10, 426, ry + 34), font_name=ui_font, font_size=12, text_color=muted_txt, align=0, bold=True))

    # L2 配方数据库快捷切换卡 (x=18..438, y=438..698)
    lyr10.objects.append(CPartObject.make_picture((18, 438, 437, 697), g["card_w10_recipes"]))
    lyr10.objects.append(_mk_text((42, 447, 290, 473), "W10_L2_HDR", "配方数据库 (快捷切换)", "RECIPE DATABASE", font_size=15, bold=True))
    _reg_lbl("W10_REC_ACTIVE", ["当前: 2mL安瓿", "当前: 10mL西林", "当前: 5mL冻干"], ["Act: 2mL Amp", "Act: 10mL Vial", "Act: 5mL Lyo"])
    rec_lamp = CPartObject.make_word_lamp(
        "LW-150", (284, 446, 421, 473),
        state_texts=["当前: 2mL安瓿", "当前: 10mL西林", "当前: 5mL冻干"],
        state_colors=[rgb(219, 234, 254), rgb(209, 250, 229), rgb(254, 243, 199)],
        font_name=ui_font, font_size=11, text_color=rgb(11, 79, 138), align=1, bold=True,
    )
    rec_lamp.bind_picture_group(g["pill_badge_sm3"], custom=True, state_count=3)
    rec_lamp.bind_label("W10_REC_ACTIVE")
    lyr10.objects.append(rec_lamp)

    rec_btns = [
        ("LB-25", 0, "W10_REC_B0", "2mL 安瓿水针 · 3200 RPM · 18.5 kV", "2mL Ampoule · 3200 RPM · 18.5 kV"),
        ("LB-26", 1, "W10_REC_B1", "10mL 西林瓶 · 2800 RPM · 22.0 kV", "10mL Vial · 2800 RPM · 22.0 kV"),
        ("LB-27", 2, "W10_REC_B2", "5mL 冻干粉针 · 2400 RPM · 16.0 kV", "5mL Lyo Vial · 2400 RPM · 16.0 kV"),
    ]
    for raddr, ridx, rkey, rzh, ren in rec_btns:
        ry = 490 + ridx * 56
        _reg_lbl(rkey, [rzh, rzh], [ren, ren])
        rb = CPartObject.make_bit_switch(
            raddr, (34, ry, 421, ry + 45),
            style=3, off_text=rzh, on_text=rzh,
            font_name=ui_font, font_size=12, text_color=navy_txt, align=1, bold=True,
        )
        rb.bind_picture_group(g["recipe_row_active" if ridx == 0 else "recipe_row_idle"], custom=True, state_count=2)
        rb.bind_label(rkey)
        lyr10.objects.append(rb)
    lyr10.objects.append(
        _mk_text((36, 662, 420, 686), "W10_REC_TIP", "点击配方行即时生效，完整表见 W11 配方库", "Tap recipe to apply; full DB in W11", font_size=11, color=muted_txt)
    )

    # L3 分类剔废计数卡 (x=18..438, y=712..974)
    lyr10.objects.append(CPartObject.make_picture((18, 712, 437, 973), g["card_w10_defects"]))
    lyr10.objects.append(_mk_text((42, 721, 416, 747), "W10_L3_HDR", "分类剔废统计 (支)", "DEFECT COUNTERS (PCS)", font_size=15, bold=True))
    def_cells = [
        (0, 0, "W10_D0", "可见异物", "Particle", "LW-120", rgb(251, 146, 60)),
        (0, 1, "W10_D1", "外观裂纹", "Cosmetic", "LW-121", rgb(251, 191, 36)),
        (1, 0, "W10_D2", "装量液位", "Fill Level", "LW-122", rgb(56, 189, 248)),
        (1, 1, "W10_D3", "HVLD微漏", "HVLD Leak", "LW-123", rgb(248, 113, 113)),
    ]
    for dr, dc, dk, dzh, den, daddr, dcol in def_cells:
        cx = 34 + dc * 198
        cy = 764 + dr * 96
        lyr10.objects.append(_mk_text((cx + 2, cy, cx + 184, cy + 24), dk, dzh, den, font_size=12, color=muted_txt, bold=True))
        lyr10.objects.append(_mk_lcd_num(daddr, (cx, cy + 28, cx + 183, cy + 71), "lcd_defect", int_digits=3, frac_digits=0, font_size=20, text_color=dcol))

    # --- 中列 (x=454..1366)：C1 写实 3D CAD 工艺舱 + C2 原生 JS Object (0x68) ---
    lyr10.objects.append(CPartObject.make_picture((454, 102, 1365, 755), g["card_w10_stage"]))
    lyr10.objects.append(
        _mk_text((478, 112, 1090, 140), "W10_C1_HDR", "博世 AIM-3000 3D 实体灯检工艺舱 (实时动效)", "BOSCH AIM-3000 3D INSPECTION CABIN (LIVE)", font_size=16, bold=True)
    )
    lyr10.objects.append(
        CPartObject.make_text("316L GMP · 12-STATION · 6-STAGE", (1100, 115, 1348, 138), font_name=ui_font, font_size=11, text_color=blue_accent, align=2, bold=True)
    )

    # 16 帧写实 3D CAD 序列 (Word Lamp pt=24 on LW-200)
    stage_wl = CPartObject.make_word_lamp(
        "LW-200", (470, 156, 1349, 739),
        state_texts=[""] * 16,
        font_name=ui_font, font_size=12,
    )
    stage_wl.lamp_bit_packed = 0
    stage_wl.bind_picture_group(g["stage_3d"], custom=True, state_count=16)
    lyr10.objects.append(stage_wl)

    # 6 大工位清晰原生双语工程浮标（避开旋转药瓶主路径，绝不遮挡转盘与电弧！）
    station_badges = [
        ("W10_ST1", (482, 620, 650, 650), "① 进瓶螺杆/星轮", "1. Infeed Screw", rgb(15, 23, 42)),
        ("W10_ST2", (482, 420, 646, 448), "② 预旋消泡工位", "2. Pre-Spin", rgb(15, 23, 42)),
        ("W10_ST3", (646, 168, 868, 196), "③ 旋瓶急停·异物双检", "3. Spin-Brake Vision", rgb(11, 79, 138)),
        ("W10_ST4", (926, 168, 1130, 196), "④ 外观/液位/铝盖", "4. Cosmetic & Fill", rgb(11, 79, 138)),
        ("W10_ST5", (1140, 294, 1336, 322), "⑤ HVLD 高压检漏", "5. HVLD Leak Test", rgb(124, 58, 237)),
        ("W10_ST6", (1142, 696, 1338, 724), "⑥ OK绿轨 / NG剔废", "6. OK / NG Reject", rgb(185, 28, 28)),
    ]
    for skey, srect, szh, sen, scol in station_badges:
        lyr10.objects.append(
            CDrawObject.make_rect(srect[0], srect[1], srect[2], srect[3], fill_color=rgb(255, 255, 255), border_color=scol, filled=True, line_width=1, corner_radius=4)
        )
        lyr10.objects.append(
            _mk_text((srect[0] + 6, srect[1] + 4, srect[2] - 4, srect[3] - 2), skey, szh, sen, font_size=11, color=scol, align=1, bold=True)
        )

    # C2 原生 JS Object (0x68) 移位追踪 & HVLD 实时示波器 (x=454..1366, y=770..974)
    lyr10.objects.append(CPartObject.make_picture((454, 770, 1365, 973), g["card_w10_js"]))
    lyr10.objects.append(
        _mk_text((478, 778, 1180, 802), "W10_C2_HDR", "原生 JS 元件 (0x68) · 移位追踪 & HVLD 示波器", "NATIVE JS OBJECT (0x68) · SHIFT REGISTER & HVLD SCOPE", font_size=13, bold=True)
    )
    js_obj = _build_js_0x68_object((470, 812, 1349, 961), AIM3000_JS_SCOPE_CODE, CPartObject)

    # --- 右列 (x=1382..1902)：R1 双 KPI + R2 速度仪表 & 剔废率棒图 + R3 真趋势图 + R4 真报警 ---
    # R1-L 综合良品率
    lyr10.objects.append(CPartObject.make_picture((1382, 102, 1633, 249), g["card_w10_kpi"]))
    lyr10.objects.append(_mk_text((1404, 110, 1618, 134), "W10_R1_YIELD", "综合良品率 (%)", "OVERALL YIELD (%)", font_size=13, bold=True))
    lyr10.objects.append(
        _mk_lcd_num("LW-110", (1396, 148, 1619, 209), "lcd_kpi_big", int_digits=2, frac_digits=2, font_size=26, text_color=rgb(52, 211, 153))
    )
    lyr10.objects.append(_mk_text((1398, 218, 1618, 239), "W10_R1_YTIP", "GMP 目标 ≥ 99.00%", "GMP Target >= 99.00%", font_size=11, color=muted_txt, align=1))

    # R1-R 累计检瓶数 (32-bit unsigned LW-112)
    lyr10.objects.append(CPartObject.make_picture((1650, 102, 1901, 249), g["card_w10_kpi_blue"]))
    lyr10.objects.append(_mk_text((1672, 110, 1886, 134), "W10_R1_TOT", "累计检瓶数 (支)", "TOTAL INSPECTED", font_size=13, bold=True))
    lyr10.objects.append(
        _mk_lcd_num("LW-112", (1664, 148, 1887, 209), "lcd_kpi_blue", data_format=8, int_digits=6, frac_digits=0, font_size=24, text_color=rgb(125, 211, 252))
    )
    lyr10.objects.append(_mk_text((1666, 218, 1886, 239), "W10_R1_TTIP", "实时移位计数 (Local HMI)", "Live Shift Counter", font_size=11, color=muted_txt, align=1))

    # R2-L 2x 超采样深蓝圆形高精度速度仪表盘 (11 态 Word Lamp on LW-205, 100~600 BPM) + 底部 BPM LCD
    lyr10.objects.append(CPartObject.make_picture((1382, 264, 1633, 543), g["card_w10_meter"]))
    lyr10.objects.append(_mk_text((1404, 272, 1618, 296), "W10_R2_SPD", "产线速度 (BPM)", "LINE SPEED (BPM)", font_size=13, bold=True))
    gauge_wl = CPartObject.make_word_lamp("LW-205", (1400, 302, 1615, 475), state_texts=[""] * 11, font_name=ui_font, font_size=11)
    gauge_wl.lamp_bit_packed = 0
    gauge_wl.bind_picture_group(g["gauge_dial"], custom=True, state_count=11)
    lyr10.objects.append(gauge_wl)
    lyr10.objects.append(
        _mk_lcd_num("LW-100", (1418, 484, 1597, 523), "lcd_small", int_digits=3, frac_digits=0, font_size=19, text_color=rgb(125, 211, 252), editable=False)
    )

    # R2-R 连续剔废率原生水平棒图 (make_linear_bar_graph on LW-114)
    lyr10.objects.append(CPartObject.make_picture((1650, 264, 1901, 543), g["card_w10_bar"]))
    lyr10.objects.append(_mk_text((1672, 272, 1886, 296), "W10_R2_REJ", "连续剔废率 (%)", "REJECT RATE (%)", font_size=13, bold=True))
    bar = CPartObject.make_linear_bar_graph(
        "LW-114", (1672, 326, 1880, 382),
        min_val=0.0, max_val=500.0, direction="right", bar_color=rgb(239, 68, 68), bg_color=rgb(226, 232, 240),
    )
    lyr10.objects.append(bar)
    lyr10.objects.append(
        _mk_lcd_num("LW-114", (1686, 404, 1865, 443), "lcd_small", int_digits=2, frac_digits=2, font_size=19, text_color=rgb(252, 165, 165))
    )
    lyr10.objects.append(_mk_text((1666, 456, 1886, 480), "W10_R2_LEG", "正常 < 1.0% · 警戒 > 2.0%", "Normal <1% | Warn >2%", font_size=11, color=muted_txt, align=1))
    # 报警明细快捷跳转 (W13，避免多窗重复写 LB12)
    rst_btn = CPartObject.make_function_key(
        (1676, 486, 1875, 533),
        target_window=13, label="报警与审计 / W13",
        bg_color=blue_accent, text_color=white_col, font_name=ui_font, font_size=13, align=1, bold=True,
    )
    rst_btn.bind_picture_group(g["btn_action_sm"], custom=True, state_count=2)
    _reg_lbl("W10_BTN_ALM13", "报警与审计 / W13", "Alarms & Audit")
    rst_btn.bind_label("W10_BTN_ALM13")
    lyr10.objects.append(rst_btn)

    # R3 实时资料取样趋势图 (pt=41 on DL#0：分通道独立量程 CH0=HVLD 0..2500 / CH1=剔废率 0..500 / CH2=速度 0..600，小号 9pt 日期字体防顶边)
    lyr10.objects.append(CPartObject.make_picture((1382, 558, 1901, 785), g["card_w10_trend"]))
    lyr10.objects.append(_mk_text((1404, 566, 1884, 590), "W10_R3_TRD", "实时资料取样趋势 (CDataLog DL#0)", "LIVE DATALOG TREND (DL#0)", font_size=13, bold=True))
    trd_w10 = _build_trend_display_cmt(
        (1396, 598, 1886, 773),
        CPartObject,
        rgb,
        datalog_index=dl_idx,
        channel_count=3,
        channel_ranges=[(0.0, 2500.0), (0.0, 500.0), (0.0, 600.0)],
        min_val=0.0,
        max_val=2500.0,
        time_span_sec=60,
        font_name=ui_font,
        x_axis_font_size=9,
        bg_color=rgb(11, 22, 40),
        grid_color=rgb(30, 58, 95),
        border_color=rgb(59, 89, 120),
        axis_color=rgb(148, 163, 184),
        pen_colors=[rgb(56, 189, 248), rgb(248, 113, 113), rgb(52, 211, 153)],
    )
    lyr10.objects.append(trd_w10)

    # R4 实时报警监控 (pt=50 Event Display：隐藏右下遮挡齿轮 + 加宽消息列至 372px 防截断)
    lyr10.objects.append(CPartObject.make_picture((1382, 800, 1901, 973), g["card_w10_alarm"]))
    lyr10.objects.append(_mk_text((1404, 808, 1884, 832), "W10_R4_ALM", "实时报警事件 (CEventLog)", "LIVE ALARMS (CEventLog)", font_size=13, bold=True))
    ev_w10 = _build_event_display_cmt(
        (1396, 838, 1886, 961), CPartObject, CArchiveReader, rgb, font_name=ui_font,
        theme={"bg_color": "#FFFFFF", "alt_bg_color": "#FEF2F2", "border_color": "#CBD5E1", "grid_color": "#E2E8F0", "text_color": "#0F172A"},
        hide_gear=True,
        msg_col_width=372.0,
    )
    # 放开 0..3 全报警类别过滤（原母本 sub_modes=(2,2,0) 仅滤类别 2）
    ev_w10.sub_modes = (0, 3, 0)
    lyr10.objects.append(ev_w10)
    # 最后挂载 JS Object (0x68)：不遮挡其他卡片且以非零 12B 尾收口，保障 Clean-Room window_slots 精确识别 W11..W13
    lyr10.objects.append(js_obj)

    # -----------------------------------------------------------------------
    # 6. 构建 W11：配方数据库与工艺参数设定 (pt=67 Recipe View + 可编辑设定 + 演示台)
    # -----------------------------------------------------------------------
    w11 = _clone_clean_window(doc, src_w10, 11, "AIM3000_Recipe_W11", canvas_bg, border_col)
    lyr11 = w11.layers[0]
    _add_chrome(lyr11, 11)

    lyr11.objects.append(CPartObject.make_picture((18, 102, 1179, 973), g["card_w11_left"]))
    lyr11.objects.append(_mk_text((44, 114, 1140, 142), "W11_REC_HDR", "药典配方数据库检视 (CEBRecipeContainerS · pt=67)", "PHARMACOPOEIA RECIPE DATABASE (pt=67)", font_size=16, bold=True))
    rv11 = CPartObject.make_recipe_view((34, 160, 1162, 954), selection_address="LW-500", font_name=ui_font, font_size=13)
    if getattr(rv11, "base", None) is not None:
        rv11.base.state_colors = [(rgb(255, 255, 255), border_col), (rgb(239, 246, 255), blue_accent), (rgb(255, 255, 255), border_col)]
        for idx_l, lb in enumerate(rv11.base.state_labels):
            lb.font_name = ui_font
            if idx_l == 0:
                lb.text_color = navy_txt
    lyr11.objects.append(rv11)

    lyr11.objects.append(CPartObject.make_picture((1198, 102, 1901, 973), g["card_w11_right"]))
    lyr11.objects.append(_mk_text((1224, 114, 1870, 142), "W11_SET_HDR", "工艺参数在线微调 & 故障演示台", "LIVE SETPOINTS & FAULT INJECTOR", font_size=16, bold=True))

    setpoints = [
        ("W11_SP0", "产线目标速度 (BPM)", "Target Speed (BPM)", "LW-100", 3, 0, 100.0, 600.0),
        ("W11_SP1", "旋瓶伺服转速 (RPM)", "Spin Servo (RPM)", "LW-102", 4, 0, 1000.0, 4500.0),
        ("W11_SP2", "急停制动时间 (ms)", "Brake Time (ms)", "LW-103", 2, 2, 5.0, 50.0),
        ("W11_SP3", "HVLD 高压设定 (kV)", "HVLD Voltage (kV)", "LW-105", 2, 2, 5.0, 35.0),
    ]
    for si, (sk, szh, sen, saddr, sid, sfd, slo, shi) in enumerate(setpoints):
        sy = 174 + si * 82
        lyr11.objects.append(_mk_text((1226, sy + 12, 1520, sy + 42), sk, szh, sen, font_size=14, color=navy_txt, bold=True))
        lyr11.objects.append(
            _mk_lcd_num(saddr, (1536, sy, 1775, sy + 47), "lcd_setpoint", int_digits=sid, frac_digits=sfd, font_size=21, text_color=rgb(125, 211, 252), editable=True, low_limit=slo, high_limit=shi)
        )

    lyr11.objects.append(_mk_text((1226, 524, 1860, 554), "W11_FLT_HDR", "分项故障注入演示（触发 3D 红瓶剔废 + 真报警）", "FAULT INJECTION DEMO (3D REJECT + ALARM)", font_size=14, color=rgb(185, 28, 28), bold=True))
    flt_btns = [
        ("LB-21", "W11_F1", "注入 HVLD 微漏", "Inject HVLD Leak", 1226, 574),
        ("LB-22", "W11_F2", "注入外观裂纹", "Inject Cosmetic NG", 1450, 574),
    ]
    for faddr, fkey, fzh, fen, fx, fy in flt_btns:
        _reg_lbl(fkey, [fzh, fzh], [fen, fen])
        fb = CPartObject.make_bit_switch(
            faddr, (fx, fy, fx + 199, fy + 47),
            style=4, off_text=fzh, on_text=fzh, font_name=ui_font, font_size=13, text_color=white_col, align=1, bold=True,
        )
        fb.bind_picture_group(g["btn_fault_sm"], custom=True, state_count=2)
        fb.bind_label(fkey)
        lyr11.objects.append(fb)

    # W11 前往 W13 报警与审计页
    _reg_lbl("W10_BTN_ACK", ["报警复位 / ACK", "已复位"], ["Alarm Reset", "Cleared"])
    goto13 = CPartObject.make_function_key(
        (1674, 574, 1873, 621),
        target_window=13, label="查看报警审计 (W13)",
        bg_color=blue_accent, text_color=white_col, font_name=ui_font, font_size=13, align=1, bold=True,
    )
    goto13.bind_picture_group(g["btn_action_sm"], custom=True, state_count=2)
    goto13.bind_label("W10_BTN_ALM13")
    lyr11.objects.append(goto13)

    # -----------------------------------------------------------------------
    # 7. 构建 W12：资料取样与历史趋势 (pt=41 Trend + pt=57 History Data)
    # -----------------------------------------------------------------------
    w12 = _clone_clean_window(doc, src_w10, 12, "AIM3000_Trend_W12", canvas_bg, border_col)
    lyr12 = w12.layers[0]
    _add_chrome(lyr12, 12)

    lyr12.objects.append(CPartObject.make_picture((18, 102, 1901, 529), g["card_w12_half"]))
    lyr12.objects.append(
        _mk_text((44, 113, 1860, 140), "W12_TRD_HDR", "CDataLog 实时多通道曲线 (CH1: HVLD 电流 | CH2: 剔废率 | CH3: 速度 BPM)", "CDATALOG LIVE TREND (CH1: HVLD uA | CH2: REJECT | CH3: BPM)", font_size=15, bold=True)
    )
    trd12 = _build_trend_display_cmt(
        (34, 154, 1884, 514),
        CPartObject,
        rgb,
        datalog_index=dl_idx,
        channel_count=3,
        channel_ranges=[(0.0, 2500.0), (0.0, 500.0), (0.0, 600.0)],
        min_val=0.0,
        max_val=2500.0,
        time_span_sec=120,
        font_name=ui_font,
        x_axis_font_size=10,
        bg_color=rgb(11, 22, 40),
        grid_color=rgb(30, 58, 95),
        border_color=rgb(59, 89, 120),
        axis_color=rgb(148, 163, 184),
        pen_colors=[rgb(56, 189, 248), rgb(248, 113, 113), rgb(52, 211, 153)],
    )
    lyr12.objects.append(trd12)

    lyr12.objects.append(CPartObject.make_picture((18, 546, 1901, 973), g["card_w12_half"]))
    lyr12.objects.append(
        _mk_text((44, 557, 1860, 584), "W12_HIS_HDR", "历史资料取样明细表 (pt=57 · 500ms 周期落盘)", "HISTORICAL DATA LOG TABLE (pt=57 · 500ms SAMPLING)", font_size=15, bold=True)
    )
    hd12 = _build_history_display_cmt(
        (34, 598, 1884, 956), dl_idx, CPartObject, CArchiveReader, PartAddressSlot, rgb, font_name=ui_font,
        theme={"border_color": "#94A3B8"},
    )
    if hd12 is not None:
        lyr12.objects.append(hd12)

    # -----------------------------------------------------------------------
    # 8. 构建 W13：报警事件与 GMP 操作记录审计 (pt=50 + pt=69 OV_0)
    # -----------------------------------------------------------------------
    w13 = _clone_clean_window(doc, src_w10, 13, "AIM3000_Audit_W13", canvas_bg, border_col)
    lyr13 = w13.layers[0]
    _add_chrome(lyr13, 13)

    lyr13.objects.append(CPartObject.make_picture((18, 102, 949, 973), g["card_w13_half"]))
    lyr13.objects.append(_mk_text((44, 114, 720, 142), "W13_ALM_HDR", "实时与历史报警列表 (CEventLog · pt=50)", "EVENT & ALARM LOG (pt=50)", font_size=16, bold=True))
    rst13 = CPartObject.make_bit_switch(
        "LB-12", (732, 107, 931, 144),
        style=3, off_text="报警复位 / ACK", on_text="已复位", font_name=ui_font, font_size=12, text_color=white_col, align=1, bold=True,
    )
    rst13.bind_picture_group(g["btn_action_sm"], custom=True, state_count=2)
    rst13.bind_label("W10_BTN_ACK")
    lyr13.objects.append(rst13)
    ev13 = _build_event_display_cmt(
        (34, 160, 934, 954), CPartObject, CArchiveReader, rgb, font_name=ui_font,
        theme={"bg_color": "#FFFFFF", "alt_bg_color": "#FEF2F2", "border_color": "#94A3B8", "grid_color": "#E2E8F0", "text_color": "#0F172A"},
    )
    ev13.sub_modes = (0, 3, 0)
    lyr13.objects.append(ev13)

    lyr13.objects.append(CPartObject.make_picture((968, 102, 1899, 973), g["card_w13_half"]))
    lyr13.objects.append(_mk_text((994, 114, 1860, 142), "W13_OPL_HDR", "21 CFR Part 11 GMP 全局操作审计日志 (pt=69 OV_0)", "GMP OPERATION AUDIT LOG (pt=69 OV_0)", font_size=16, bold=True))
    ov13 = _build_ov0_object((984, 160, 1884, 954), CPartObject)
    if ov13 is not None:
        lyr13.objects.append(ov13)

    doc.set_startup_window(10)
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    doc.save(out_path)

    print(
        json.dumps(
            {
                "ok": True,
                "out_path": out_path,
                "windows": [10, 11, 12, 13],
                "picture_groups": len(g),
                "stage_frames": len(assets["stage_3d_frames"]),
                "labels_count": len(labels_registered),
                "macros_count": 3,
                "recipes_count": 1,
                "alarms_count": len(alarm_defs),
                "datalog_index": dl_idx,
                "operation_log_enabled": True,
                "js_0x68_embedded": True,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
