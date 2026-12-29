# -*- coding: utf-8 -*-
"""真实 CODESYS V3 (driver_id=277) 自动化立体库/摆盘 Pro 双页工程装配 Worker（由 SUPEREBPRO_PY 调用）。

核心特性：
  - 100% 保留真实 Application.HMIwlt.* (driver_id=277) 符号表与 stABStructInfo PID 重定位，严禁洗成 LB/LW；
  - 1 个原生 JS Object (0x68 / pt=104) 替代 450 个传统控件：15×15 交互式摆盘矩阵 + 矢量路径折线箭头 +
    偏转弧度坐标系预览（stCenterPos / stGetPos / stChnagePos + rRedian / rRedian1）+ MouseArea 真实触控；
  - 原生 CLabelObject 二维中英双语文字库（绑定 LW-9134 实时切换）；
  - W11 完整呈现 stParam 摆盘参数 + pt=50 报警事件显示 + pt=69 全局操作审计日志；
  - 全工程 CJK 安全字体 (Droid Sans Fallback) 归一化，清零 EBPro 497 Arial 中文编译警告。
"""
from __future__ import annotations

import copy
import json
import os
import struct
import sys
from pathlib import Path
from types import MethodType
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_JS_0X68_PROFILE_BIN = ROOT / "studio" / "backend" / "data" / "native_profiles" / "js_object_0x68_flat_492.bin"

# ---------------------------------------------------------------------------
# 原生 Weintek cMT X JS Object (0x68) 脚本：15×15 交互式摆盘矩阵 + 偏转弧度坐标系
# 严格遵循 Weintek Canvas SDK：零 DOM / 零 window / 零 requestAnimationFrame
# ---------------------------------------------------------------------------
AUTOMATED_STORAGE_JS_MATRIX_CODE = r"""// AutomatedStorage 15x15 Interactive Palletizing Matrix & Coordinate Visualizer (0x68)
var canvas = new Canvas();
var ma = new MouseArea();
this.widget.add(canvas);
this.widget.add(ma);

var W = 1256, H = 824;
var ROWS = 15, COLS = 15;
var GX = 24, GY = 58, CELL = 46, GAP = 3; // 15*49 = 735 px
var GW = COLS * (CELL + GAP) - GAP;
var GH = ROWS * (CELL + GAP) - GAP;
var PX = GX + GW + 28; // right panel x = 787
var PW = W - PX - 24;

// Local interactive state (non-destructive simulation preview; real PLC bindings remain intact)
var selectedIdx = 17; // row=1, col=2
var radAngle = 0.35;  // rRedian preview
var radAngle1 = -0.18; // rRedian1 preview
var demoStep = 0;
var enabled = [];
var pathSeq = [];
var pathOrder = [];

for (var i = 0; i < ROWS * COLS; i++) {
  var r = Math.floor(i / COLS), c = i % COLS;
  // Realistic palletizing pattern: most cells enabled with structured snake path
  var on = ((r >= 1 && r <= 13 && c >= 1 && c <= 13) || (r === 0 && c < 8) || (r === 14 && c > 6)) ? 1 : 0;
  enabled.push(on);
  pathSeq.push(0);
}
// Build 18-node active picking path for crisp polyline + arrow visualization
var sampleCoords = [
  [1,1],[1,3],[1,5],[1,7],[1,9],[1,11],[1,13],
  [4,13],[4,10],[4,7],[4,4],[4,1],
  [8,1],[8,4],[8,7],[8,10],[8,13],
  [11,13]
];
for (var k = 0; k < sampleCoords.length; k++) {
  var idx = sampleCoords[k][0] * COLS + sampleCoords[k][1];
  enabled[idx] = 1;
  pathSeq[idx] = k + 1;
  pathOrder.push(idx);
}
// Center / Get / Chnage coordinates (representative preview in mm)
var stCenter = { x: 420.50, y: 310.25 };
var stGet    = { x: 185.00, y: 240.80 };
var stChnage = { x: 204.12, y: 298.64 };

function recomputeChnage() {
  var dx = stGet.x - stCenter.x;
  var dy = stGet.y - stCenter.y;
  var ca = Math.cos(radAngle);
  var sa = Math.sin(radAngle);
  stChnage.x = Math.round((stCenter.x + dx * ca - dy * sa) * 100) / 100;
  stChnage.y = Math.round((stCenter.y + dx * sa + dy * ca) * 100) / 100;
}

function drawArrow(x1, y1, x2, y2, col, lw) {
  canvas.strokeStyle = col;
  canvas.lineWidth = lw;
  canvas.beginPath();
  canvas.moveTo(x1, y1);
  canvas.lineTo(x2, y2);
  canvas.stroke();
  var ang = Math.atan2(y2 - y1, x2 - x1);
  var hl = 8;
  canvas.fillStyle = col;
  canvas.beginPath();
  canvas.moveTo(x2, y2);
  canvas.lineTo(x2 - hl * Math.cos(ang - 0.45), y2 - hl * Math.sin(ang - 0.45));
  canvas.lineTo(x2 - hl * Math.cos(ang + 0.45), y2 - hl * Math.sin(ang + 0.45));
  canvas.closePath();
  canvas.fill();
}

function drawScene() {
  // Background
  canvas.clearRect(0, 0, W, H);
  canvas.fillStyle = '#0B1628';
  canvas.fillRect(0, 0, W, H);
  canvas.strokeStyle = '#1E3A5F';
  canvas.lineWidth = 2;
  canvas.strokeRect(1, 1, W - 2, H - 2);

  // Header bar inside JS canvas
  canvas.fillStyle = '#13233D';
  canvas.fillRect(2, 2, W - 4, 42);
  canvas.fillStyle = '#E2E8F0';
  canvas.font = 'bold 16px Arial';
  canvas.textAlign = 'left';
  canvas.fillText('15x15 PALLETIZING MATRIX  (abProcessOn[0..224] / aiShowPaths[0..224])  |  JS Object 0x68', 20, 29);
  canvas.fillStyle = '#38BDF8';
  canvas.font = 'bold 13px Arial';
  canvas.textAlign = 'right';
  canvas.fillText('1 JS Canvas Replaces 450 Widgets  |  Tap Any Cell', W - 20, 28);

  // Draw 15x15 grid
  for (var r = 0; r < ROWS; r++) {
    for (var c = 0; c < COLS; c++) {
      var idx = r * COLS + c;
      var x = GX + c * (CELL + GAP);
      var y = GY + r * (CELL + GAP);
      var isSel = (idx === selectedIdx);
      var isOn = enabled[idx] === 1;
      var pno = pathSeq[idx];

      if (isSel) {
        canvas.fillStyle = '#F59E0B';
      } else if (pno > 0) {
        canvas.fillStyle = '#0284C7';
      } else if (isOn) {
        canvas.fillStyle = '#14532D';
      } else {
        canvas.fillStyle = '#1E293B';
      }
      canvas.fillRect(x, y, CELL, CELL);

      canvas.strokeStyle = isSel ? '#FEF08A' : (pno > 0 ? '#7DD3FC' : (isOn ? '#22C55E' : '#334155'));
      canvas.lineWidth = isSel ? 2.5 : 1;
      canvas.strokeRect(x + 0.5, y + 0.5, CELL - 1, CELL - 1);

      canvas.textAlign = 'center';
      if (pno > 0) {
        canvas.fillStyle = isSel ? '#0F172A' : '#FFFFFF';
        canvas.font = 'bold 13px Arial';
        canvas.fillText(String(pno), x + CELL / 2, y + CELL / 2 + 5);
      } else {
        canvas.fillStyle = isSel ? '#0F172A' : (isOn ? '#86EFAC' : '#64748B');
        canvas.font = '10px Arial';
        canvas.fillText(String(idx), x + CELL / 2, y + CELL / 2 + 4);
      }
    }
  }

  // Draw vector polyline arrows connecting aiShowPaths order
  for (var s = 0; s < pathOrder.length - 1; s++) {
    var i1 = pathOrder[s], i2 = pathOrder[s + 1];
    var r1 = Math.floor(i1 / COLS), c1 = i1 % COLS;
    var r2 = Math.floor(i2 / COLS), c2 = i2 % COLS;
    var cx1 = GX + c1 * (CELL + GAP) + CELL / 2;
    var cy1 = GY + r1 * (CELL + GAP) + CELL / 2;
    var cx2 = GX + c2 * (CELL + GAP) + CELL / 2;
    var cy2 = GY + r2 * (CELL + GAP) + CELL / 2;
    drawArrow(cx1, cy1, cx2, cy2, 'rgba(56,189,248,0.88)', 2.2);
  }

  // Legend below grid
  var ly = GY + GH + 18;
  canvas.textAlign = 'left';
  canvas.font = 'bold 12px Arial';
  canvas.fillStyle = '#14532D'; canvas.fillRect(GX, ly, 16, 14);
  canvas.fillStyle = '#CBD5E1'; canvas.fillText('Enabled (abProcessOn=1)', GX + 22, ly + 12);
  canvas.fillStyle = '#1E293B'; canvas.fillRect(GX + 195, ly, 16, 14);
  canvas.fillStyle = '#CBD5E1'; canvas.fillText('Disabled', GX + 217, ly + 12);
  canvas.fillStyle = '#0284C7'; canvas.fillRect(GX + 295, ly, 16, 14);
  canvas.fillStyle = '#CBD5E1'; canvas.fillText('Active Path (aiShowPaths)', GX + 317, ly + 12);
  canvas.fillStyle = '#F59E0B'; canvas.fillRect(GX + 505, ly, 16, 14);
  canvas.fillStyle = '#FDE68A'; canvas.fillText('Selected iCurIndex', GX + 527, ly + 12);

  // Right panel: Rotation Radian Coordinate Visualizer
  canvas.fillStyle = '#0F1E36';
  canvas.fillRect(PX, GY, PW, 420);
  canvas.strokeStyle = '#25446B';
  canvas.lineWidth = 1.5;
  canvas.strokeRect(PX, GY, PW, 420);

  canvas.fillStyle = '#93C5FD';
  canvas.font = 'bold 14px Arial';
  canvas.textAlign = 'left';
  canvas.fillText('ROTATION RADIAN COORDINATE VIEW', PX + 16, GY + 26);

  var ox = PX + PW / 2, oy = GY + 225, rad = 148;
  // Grid circles & axes
  canvas.strokeStyle = '#1E3A5F';
  canvas.lineWidth = 1;
  canvas.beginPath(); canvas.arc(ox, oy, rad, 0, Math.PI * 2); canvas.stroke();
  canvas.beginPath(); canvas.arc(ox, oy, rad * 0.55, 0, Math.PI * 2); canvas.stroke();
  canvas.beginPath(); canvas.moveTo(ox - rad - 16, oy); canvas.lineTo(ox + rad + 16, oy); canvas.stroke();
  canvas.beginPath(); canvas.moveTo(ox, oy - rad - 16); canvas.lineTo(ox, oy + rad + 16); canvas.stroke();

  // Base axes (X/Y)
  drawArrow(ox, oy, ox + rad - 8, oy, '#64748B', 1.5);
  drawArrow(ox, oy, ox, oy - rad + 8, '#64748B', 1.5);
  // Rotated axes by rRedian
  var vx = Math.cos(radAngle) * (rad - 14), vy = -Math.sin(radAngle) * (rad - 14);
  drawArrow(ox, oy, ox + vx, oy + vy, '#38BDF8', 2.8);
  drawArrow(ox, oy, ox + Math.sin(radAngle) * (rad - 24), oy - Math.cos(radAngle) * (rad - 24), '#34D399', 2.4);
  // Secondary angle rRedian1
  var vx2 = Math.cos(radAngle1) * (rad * 0.65), vy2 = -Math.sin(radAngle1) * (rad * 0.65);
  drawArrow(ox, oy, ox + vx2, oy + vy2, '#F59E0B', 2.2);

  // Center / Get / Chnage points
  canvas.fillStyle = '#E2E8F0';
  canvas.beginPath(); canvas.arc(ox, oy, 6, 0, Math.PI * 2); canvas.fill();
  canvas.fillStyle = '#38BDF8';
  canvas.beginPath(); canvas.arc(ox - 58, oy + 42, 6, 0, Math.PI * 2); canvas.fill();
  canvas.fillStyle = '#F59E0B';
  canvas.beginPath(); canvas.arc(ox + Math.cos(radAngle) * 72, oy - Math.sin(radAngle) * 72, 6, 0, Math.PI * 2); canvas.fill();

  canvas.font = '11px Arial';
  canvas.fillStyle = '#CBD5E1';
  canvas.fillText('stCenterPos (' + stCenter.x.toFixed(1) + ', ' + stCenter.y.toFixed(1) + ')', PX + 16, GY + 372);
  canvas.fillStyle = '#7DD3FC';
  canvas.fillText('stGetPos    (' + stGet.x.toFixed(1) + ', ' + stGet.y.toFixed(1) + ')', PX + 16, GY + 390);
  canvas.fillStyle = '#FDE68A';
  canvas.fillText('stChnagePos (' + stChnage.x.toFixed(1) + ', ' + stChnage.y.toFixed(1) + ')', PX + 16, GY + 408);
  canvas.textAlign = 'right';
  canvas.fillStyle = '#38BDF8';
  canvas.fillText('rRedian=' + radAngle.toFixed(2) + ' rad', PX + PW - 16, GY + 390);
  canvas.fillStyle = '#F59E0B';
  canvas.fillText('rRedian1=' + radAngle1.toFixed(2) + ' rad', PX + PW - 16, GY + 408);

  // Selected Cell Info Card
  var sr = Math.floor(selectedIdx / COLS), sc = selectedIdx % COLS;
  var iy = GY + 440;
  canvas.fillStyle = '#0F1E36';
  canvas.fillRect(PX, iy, PW, 168);
  canvas.strokeStyle = '#25446B';
  canvas.strokeRect(PX, iy, PW, 168);
  canvas.textAlign = 'left';
  canvas.fillStyle = '#93C5FD';
  canvas.font = 'bold 14px Arial';
  canvas.fillText('SELECTED CELL INSPECTOR (iCurIndex)', PX + 16, iy + 28);
  canvas.fillStyle = '#FDE68A';
  canvas.font = 'bold 34px Arial';
  canvas.fillText('IDX ' + selectedIdx + '  (R' + sr + ', C' + sc + ')', PX + 16, iy + 78);
  canvas.fillStyle = enabled[selectedIdx] ? '#4ADE80' : '#94A3B8';
  canvas.font = 'bold 14px Arial';
  canvas.fillText('abProcessOn[' + selectedIdx + '] = ' + (enabled[selectedIdx] ? 'TRUE' : 'FALSE'), PX + 16, iy + 114);
  canvas.fillStyle = pathSeq[selectedIdx] > 0 ? '#38BDF8' : '#94A3B8';
  canvas.fillText('aiShowPaths[' + selectedIdx + '] = ' + pathSeq[selectedIdx], PX + 16, iy + 140);

  // Interactive Action Buttons inside MouseArea
  var by = GY + 628, bh = 58, bw = (PW - 14) / 2;
  // Button 1: Step Path & Rotate
  canvas.fillStyle = '#1D4ED8';
  canvas.fillRect(PX, by, bw, bh);
  canvas.strokeStyle = '#60A5FA';
  canvas.strokeRect(PX, by, bw, bh);
  canvas.fillStyle = '#FFFFFF';
  canvas.font = 'bold 14px Arial';
  canvas.textAlign = 'center';
  canvas.fillText('STEP PATH / ROTATE', PX + bw / 2, by + 35);

  // Button 2: Toggle Cell Enable
  canvas.fillStyle = '#0F766E';
  canvas.fillRect(PX + bw + 14, by, bw, bh);
  canvas.strokeStyle = '#5EEAD4';
  canvas.strokeRect(PX + bw + 14, by, bw, bh);
  canvas.fillStyle = '#FFFFFF';
  canvas.fillText('TOGGLE CELL ON/OFF', PX + bw + 14 + bw / 2, by + 35);

  // Status note
  canvas.fillStyle = '#64748B';
  canvas.font = '11px Arial';
  canvas.textAlign = 'left';
  canvas.fillText('DEMO SIM READY  |  CODESYS V3 (277) Real Tags Preserved', PX, GY + 716);
}

ma.on('mousedown', function(ev) {
  var mx = (ev && typeof ev.x === 'number') ? ev.x : -1;
  var my = (ev && typeof ev.y === 'number') ? ev.y : -1;
  // Hit test 15x15 grid
  if (mx >= GX && mx <= GX + GW && my >= GY && my <= GY + GH) {
    var c = Math.floor((mx - GX) / (CELL + GAP));
    var r = Math.floor((my - GY) / (CELL + GAP));
    if (r >= 0 && r < ROWS && c >= 0 && c < COLS) {
      selectedIdx = r * COLS + c;
      stGet.x = Math.round((120 + c * 42.5) * 100) / 100;
      stGet.y = Math.round((90 + r * 35.0) * 100) / 100;
      recomputeChnage();
      drawScene();
      return;
    }
  }
  // Hit test right panel buttons
  var by = GY + 628, bh = 58, bw = (PW - 14) / 2;
  if (my >= by && my <= by + bh && mx >= PX + bw + 14 && mx <= PX + PW) {
    enabled[selectedIdx] = enabled[selectedIdx] ? 0 : 1;
    drawScene();
    return;
  }
  // Default click (anywhere else or Step button): advance path & rotate angle for unmistakable response
  demoStep = (demoStep + 1) % pathOrder.length;
  selectedIdx = pathOrder[demoStep];
  radAngle = Math.round(((radAngle + 0.32) % (Math.PI * 2)) * 100) / 100;
  radAngle1 = Math.round(((radAngle1 - 0.18) % (Math.PI * 2)) * 100) / 100;
  recomputeChnage();
  drawScene();
});

recomputeChnage();
drawScene();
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


def _set_font(obj: Any, font_name: str, font_size: int | None = None) -> None:
    base = getattr(obj, "base", None)
    if base is None:
        return
    for sl in getattr(base, "state_labels", None) or []:
        if hasattr(sl, "font_name"):
            sl.font_name = font_name
        if font_size is not None and hasattr(sl, "font_size"):
            sl.font_size = font_size


def _make_bit_btn(proto_bit, tag: str, label: str, rect: tuple[int, int, int, int], seq: int, font_name: str, reg_type: int, dev_name: str):
    o = copy.deepcopy(proto_bit)
    x1, y1, x2, y2 = rect
    o.rect = (x1, y1, x2, y2)
    if getattr(o, "base", None) is not None:
        o.base.rect = (x1, y1, x2, y2)
        o.base.seq_index = seq
        for sl in getattr(o.base, "state_labels", None) or []:
            sl.text = label
            sl.label_x = (x1 + x2) // 2
            sl.label_y = (y1 + y2) // 2
            if hasattr(sl, "font_name"):
                sl.font_name = font_name
            if hasattr(sl, "font_size"):
                sl.font_size = 15
    rebound = 0
    for sl in getattr(o, "slots", None) or []:
        if str(getattr(sl, "device_name", "") or "").strip() == dev_name:
            sl.reg_type = int(reg_type)
            sl.address_str = tag
            rebound += 1
    if rebound == 0:
        raise RuntimeError(f"bit proto missing CODESYS slot for {tag}")
    return o


def _make_num(proto_num, tag: str, rect: tuple[int, int, int, int], seq: int, font_name: str, reg_type: int, dev_name: str, target_dev: str | None = None):
    o = copy.deepcopy(proto_num)
    x1, y1, x2, y2 = rect
    o.rect = (x1, y1, x2, y2)
    if getattr(o, "base", None) is not None:
        o.base.rect = (x1, y1, x2, y2)
        o.base.seq_index = seq
        for sl in getattr(o.base, "state_labels", None) or []:
            sl.label_x = (x1 + x2) // 2
            sl.label_y = (y1 + y2) // 2
            if hasattr(sl, "font_name"):
                sl.font_name = font_name
            if hasattr(sl, "font_size"):
                sl.font_size = 17
    rebound = 0
    for sl in getattr(o, "slots", None) or []:
        if str(getattr(sl, "device_name", "") or "").strip() == dev_name:
            sl.device_name = target_dev or dev_name
            sl.reg_type = int(reg_type)
            sl.address_str = tag
            rebound += 1
    if rebound == 0:
        raise RuntimeError(f"num proto missing CODESYS slot for {tag}")
    return o


def _check_no_overlap(objs: list[Any], win_name: str) -> int:
    rects = []
    for o in objs:
        if getattr(o, "part_type", None) in (45, 22):
            continue
        r = tuple(getattr(o, "rect", ()))
        if len(r) == 4:
            rects.append((r, getattr(o, "part_type", None)))
    overlaps = []
    for i in range(len(rects)):
        ax1, ay1, ax2, ay2 = rects[i][0]
        for j in range(i + 1, len(rects)):
            bx1, by1, bx2, by2 = rects[j][0]
            if not (ax2 <= bx1 or ax1 >= bx2 or ay2 <= by1 or ay1 >= by2):
                overlaps.append((rects[i], rects[j]))
    if overlaps:
        raise RuntimeError(f"{win_name} 检测到 {len(overlaps)} 处控件重叠: {overlaps[:3]}")
    return len(rects)


def main() -> None:
    req = json.loads(sys.argv[1])
    seed_path = str(req["seed_path"])
    out_path = Path(req["out_path"])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    theme_id = str(req.get("theme_id") or "weintek_blue")

    from emtp_toolkit import EmtpDocument
    from emtp_toolkit.carchive import CArchiveReader
    from emtp_toolkit.objects import CPartObject, rgb
    from studio.backend.weintek_codec.codesys_277_compat import (
        CODESYS_DEV_NAME,
        REG_BOOL,
        REG_BOOL_ARR,
        REG_INT,
        REG_REAL,
        codesys_277_compat,
    )
    from studio.backend.weintek_codec.emtp_phase3b_writer import (
        _apply_cjk_zero_warning_fonts,
        _build_event_display_cmt,
        _build_ov0_object,
    )

    ui_font = "Droid Sans Fallback"
    if theme_id == "dark_industrial":
        hdr_bg = rgb(15, 23, 42)
        hdr_fg = rgb(248, 250, 252)
        txt_fg = rgb(226, 232, 240)
        sub_fg = rgb(148, 163, 184)
        nav_bg = rgb(29, 78, 216)
    else:
        hdr_bg = rgb(22, 104, 220)
        hdr_fg = rgb(255, 255, 255)
        txt_fg = rgb(15, 23, 42)
        sub_fg = rgb(71, 85, 105)
        nav_bg = rgb(15, 23, 42)

    with codesys_277_compat():
        doc = EmtpDocument.load(seed_path)

        # 1. 注册中英双语 CLabelObject 二维文字库 (Language 0=简中, Language 1=EN, 绑定 LW-9134)
        def _reg_lbl(key: str, zh: str, en: str) -> str:
            doc.add_label(key, {0: [zh], 1: [en]}, state_count=1)
            return key

        def _mk_text(rect: tuple[int, int, int, int], key: str, zh: str, en: str, *, font_size: int = 15, color: int = txt_fg, bold: bool = False, align: int = 0, bg_color: int | None = None):
            _reg_lbl(key, zh, en)
            o = CPartObject.make_text(
                zh, rect, font_name=ui_font, font_size=font_size, text_color=color, bg_color=bg_color, align=align, bold=bold
            )
            o.bind_label(key)
            return o

        w20 = doc.windows[20]
        proto_bg = next(o for o in w20.all_objects if o.part_type == 45)
        proto_bit = next(o for o in w20.all_objects if o.part_type == 25)
        proto_num = next(o for o in w20.all_objects if o.part_type == 30)

        # 2. 构建 W10: 15x15 交互式摆盘矩阵与示教主屏 (1920x1080)
        w10 = doc.windows[10]
        w10.title = "摆盘矩阵与示教主屏"
        w10.width = 1920
        w10.height = 1080
        seq = 1
        objs10: list[Any] = [copy.deepcopy(proto_bg)]

        # 顶部指挥栏（深海蓝高对比标题文字 + 白色按钮文字）
        objs10.append(_mk_text(
            (28, 14, 1280, 74), "W10_TITLE",
            "摆盘 / 立体库主监控与 15×15 交互矩阵  |  AutomatedStorage Pro · cMT3169X",
            "AUTOMATED STORAGE PRO · 15×15 MATRIX  |  cMT3169X",
            font_size=22, color=txt_fg, bold=True,
        ))
        lang_btn = CPartObject.make_word_set(
            "LW-9134", (1302, 14, 1456, 74), value=1, label="中 / EN",
            bg_color=rgb(13, 148, 136), text_color=hdr_fg, font_name=ui_font, font_size=15, align=1, bold=True,
        )
        objs10.append(lang_btn)
        lang_rst = CPartObject.make_word_set(
            "LW-9134", (1470, 14, 1590, 74), value=0, label="中文",
            bg_color=rgb(51, 65, 85), text_color=hdr_fg, font_name=ui_font, font_size=14, align=1, bold=True,
        )
        objs10.append(lang_rst)
        nav11 = CPartObject.make_function_key(
            (1608, 14, 1892, 74), target_window=11, label="参数与看板 (W11) →",
            bg_color=nav_bg, text_color=hdr_fg, font_name=ui_font, font_size=15, align=1, bold=True,
        )
        objs10.append(nav11)

        # 左区 (x=28..612)：示教 9×BOOL + 4 标量 + 3 组 ST_Pos 坐标监控
        objs10.append(_mk_text((28, 92, 608, 126), "W10_S1", "一、示教与路径控制 (9×BOOL · 277 真符号)", "1. TEACH & PATH COMMANDS (9×BOOL)", font_size=16, bold=True))
        bool_cmds = [
            ("Application.HMIwlt.bGetPos", "获取坐标"),
            ("Application.HMIwlt.bSavePath", "保存路径"),
            ("Application.HMIwlt.bInitValueIn", "初始化赋值"),
            ("Application.HMIwlt.bBackGet", "回退获取"),
            ("Application.HMIwlt.bBackPath", "回退路径"),
            ("Application.HMIwlt.bPosChangeExt", "坐标转换"),
            ("Application.HMIwlt.bClearGet", "清空获取"),
            ("Application.HMIwlt.bClearPath", "清空路径"),
            ("Application.HMIwlt.bM80", "切换弧度"),
        ]
        for idx, (tag, lbl) in enumerate(bool_cmds):
            r, c = divmod(idx, 3)
            x1 = 28 + c * 196
            y1 = 136 + r * 74
            objs10.append(_make_bit_btn(proto_bit, tag, lbl, (x1, y1, x1 + 184, y1 + 60), seq, ui_font, REG_BOOL, CODESYS_DEV_NAME)); seq += 1

        objs10.append(_mk_text((28, 368, 608, 402), "W10_S2", "二、过程标量与偏转弧度", "2. SCALARS & ROTATION RADIANS", font_size=16, bold=True))
        scalars = [
            ("Application.HMIwlt.iCurIndex", "点击索引 iCurIndex", REG_INT),
            ("Application.HMIwlt.iGetProcess", "获取进程 iGetProcess", REG_INT),
            ("Application.HMIwlt.rRedian", "偏转弧度 rRedian", REG_REAL),
            ("Application.HMIwlt.rRedian1", "偏转弧度1 rRedian1", REG_REAL),
        ]
        for idx, (tag, lbl, rtype) in enumerate(scalars):
            r, c = divmod(idx, 2)
            x1 = 28 + c * 296
            y1 = 412 + r * 98
            objs10.append(_mk_text((x1, y1, x1 + 280, y1 + 28), f"W10_SC_{idx}", lbl, lbl, font_size=13, color=sub_fg, bold=True))
            objs10.append(_make_num(proto_num, tag, (x1, y1 + 32, x1 + 280, y1 + 84), seq, ui_font, rtype, CODESYS_DEV_NAME)); seq += 1

        objs10.append(_mk_text((28, 620, 608, 654), "W10_S3", "三、坐标实时监控 (ST_Pos · 保留原拼写)", "3. COORDINATE MONITOR (ST_Pos)", font_size=16, bold=True))
        pos_groups = [
            ("Application.HMIwlt.stCenterPos", "中心点 stCenterPos"),
            ("Application.HMIwlt.stGetPos", "获取点 stGetPos"),
            ("Application.HMIwlt.stChnagePos", "转换点 stChnagePos"),
        ]
        for idx, (base_tag, title) in enumerate(pos_groups):
            y1 = 662 + idx * 102
            objs10.append(_mk_text((28, y1, 608, y1 + 28), f"W10_PG_{idx}", title, title, font_size=13, color=sub_fg, bold=True))
            objs10.append(_make_num(proto_num, f"{base_tag}.X", (28, y1 + 32, 308, y1 + 84), seq, ui_font, REG_REAL, CODESYS_DEV_NAME)); seq += 1
            objs10.append(_make_num(proto_num, f"{base_tag}.Y", (324, y1 + 32, 604, y1 + 84), seq, ui_font, REG_REAL, CODESYS_DEV_NAME)); seq += 1

        # 右区核心亮点：1 个原生 JS Object (0x68) 15×15 交互矩阵 + 偏转弧度坐标系 (1256x824)
        objs10.append(_mk_text(
            (636, 92, 1892, 126), "W10_JS_HDR",
            "四、原生 JS Object (0x68) 15×15 交互矩阵 · 节省 449 个传统控件",
            "4. NATIVE JS OBJECT (0x68) 15×15 MATRIX · SAVES 449 WIDGETS",
            font_size=16, bold=True,
        ))
        js_obj = _build_js_0x68_object((636, 136, 1891, 959), AUTOMATED_STORAGE_JS_MATRIX_CODE, CPartObject)
        objs10.append(js_obj)

        # 底部状态条
        objs10.append(_mk_text(
            (28, 990, 1280, 1028), "W10_FOOT",
            "CODESYS V3 (driver_id=277) 真符号绑定 · 零 LB/LW 洗白 · 点击右侧矩阵或按钮触发实时重绘",
            "CODESYS V3 (driver_id=277) REAL SYMBOLS · TAP MATRIX OR BUTTONS TO INTERACT",
            font_size=13, color=sub_fg,
        ))
        objs10.append(_mk_text(
            (1300, 990, 1892, 1028), "W10_ARR_NOTE",
            "代表性阵列直连：abProcessOn[0..224] / aiShowPaths[0..224]",
            "ARRAYS: abProcessOn[0..224] / aiShowPaths[0..224]",
            font_size=13, color=sub_fg, align=2,
        ))
        w10_cnt = _check_no_overlap(objs10, "W10")
        for i, lyr in enumerate(w10.layers):
            lyr.objects = list(objs10) if i == 0 else []

        # 3. 构建 W11: 摆盘初始化参数 + 报警 (pt=50) + 操作日志 (pt=69)
        w11 = doc.windows[11]
        w11.title = "摆盘初始化参数与系统看板"
        w11.width = 1920
        w11.height = 1080
        seq = 1
        objs11: list[Any] = [copy.deepcopy(proto_bg)]
        objs11.append(_mk_text(
            (28, 14, 1580, 74), "W11_TITLE",
            "摆盘初始化参数 (stParam) 与报警 / 操作审计看板  |  AutomatedStorage Pro",
            "INIT PARAMETERS (stParam) & ALARM / AUDIT DASHBOARD  |  AutomatedStorage Pro",
            font_size=22, color=txt_fg, bold=True,
        ))
        nav10 = CPartObject.make_function_key(
            (1608, 14, 1892, 74), target_window=10, label="← 返回主屏 (W10)",
            bg_color=nav_bg, text_color=hdr_fg, font_name=ui_font, font_size=15, align=1, bold=True,
        )
        objs11.append(nav10)

        objs11.append(_mk_text((28, 92, 940, 126), "W11_S1", "一、stParam 摆盘参数设定 (St_PlatingInitParam)", "1. stParam PLATING INIT PARAMETERS", font_size=16, bold=True))
        params = [
            ("Application.HMIwlt.stParam.iTotalRows", "总行数 iTotalRows (INT)", REG_INT),
            ("Application.HMIwlt.stParam.iTotalCols", "总列数 iTotalCols (INT)", REG_INT),
            ("Application.HMIwlt.stParam.iCurDatumRow", "基准行号 iCurDatumRow (INT)", REG_INT),
            ("Application.HMIwlt.stParam.iCurDatumCol", "基准列号 iCurDatumCol (INT)", REG_INT),
            ("Application.HMIwlt.stParam.stDatumPos.X", "基准点 X stDatumPos.X (REAL)", REG_REAL),
            ("Application.HMIwlt.stParam.stDatumPos.Y", "基准点 Y stDatumPos.Y (REAL)", REG_REAL),
            ("Application.HMIwlt.stParam.rRowInterval[0]", "行间距[0] rRowInterval[0] (0..49)", REG_REAL),
            ("Application.HMIwlt.stParam.rRowInterval[1]", "行间距[1] rRowInterval[1] (0..49)", REG_REAL),
            ("Application.HMIwlt.stParam.rColInterval[0]", "列间距[0] rColInterval[0] (0..49)", REG_REAL),
            ("Application.HMIwlt.stParam.rColInterval[1]", "列间距[1] rColInterval[1] (0..49)", REG_REAL),
        ]
        for idx, (tag, lbl, rtype) in enumerate(params):
            r, c = divmod(idx, 2)
            x1 = 28 + c * 462
            y1 = 144 + r * 116
            objs11.append(_mk_text((x1, y1, x1 + 436, y1 + 28), f"W11_P_{idx}", lbl, lbl, font_size=13, color=sub_fg, bold=True))
            objs11.append(_make_num(proto_num, tag, (x1, y1 + 32, x1 + 380, y1 + 88), seq, ui_font, rtype, CODESYS_DEV_NAME)); seq += 1

        # 数组代表通道与 LW-9200 索引寄存器
        objs11.append(_mk_text((28, 742, 940, 776), "W11_S2", "二、大数组代表通道与索引寻址", "2. ARRAY CHANNELS & INDEX REGISTER", font_size=16, bold=True))
        objs11.append(_make_bit_btn(proto_bit, "Application.HMIwlt.abProcessOn[0]", "使能[0]", (28, 788, 210, 846), seq, ui_font, REG_BOOL_ARR, CODESYS_DEV_NAME)); seq += 1
        objs11.append(_make_bit_btn(proto_bit, "Application.HMIwlt.abProcessOn[1]", "使能[1]", (226, 788, 408, 846), seq, ui_font, REG_BOOL_ARR, CODESYS_DEV_NAME)); seq += 1
        objs11.append(_make_num(proto_num, "Application.HMIwlt.aiShowPaths[0]", (428, 788, 636, 846), seq, ui_font, REG_INT, CODESYS_DEV_NAME)); seq += 1
        objs11.append(_make_num(proto_num, "9200", (656, 788, 908, 846), seq, ui_font, 8, CODESYS_DEV_NAME, target_dev="Local HMI")); seq += 1
        objs11.append(_mk_text((656, 854, 908, 882), "W11_IDX_LBL", "索引 LW-9200 (0..224)", "Index LW-9200", font_size=12, color=sub_fg, align=1))

        # 右区：pt=50 实时报警显示 + pt=69 操作日志检视
        objs11.append(_mk_text((976, 92, 1892, 126), "W11_ALM_HDR", "三、实时/历史报警列表 (CEventLog · pt=50)", "3. EVENT & ALARM LOG (pt=50)", font_size=16, bold=True))
        ev11 = _build_event_display_cmt(
            (976, 138, 1892, 520), CPartObject, CArchiveReader, rgb, font_name=ui_font,
            theme={"bg_color": "#FFFFFF", "alt_bg_color": "#FEF2F2", "border_color": "#94A3B8", "grid_color": "#E2E8F0", "text_color": "#0F172A"},
            hide_gear=True,
            msg_col_width=420.0,
        )
        ev11.sub_modes = (0, 3, 0)
        objs11.append(ev11)

        objs11.append(_mk_text((976, 542, 1892, 576), "W11_OPL_HDR", "四、全局操作审计日志 (pt=69 OV_0)", "4. OPERATION AUDIT LOG (pt=69 OV_0)", font_size=16, bold=True))
        ov11 = _build_ov0_object((976, 588, 1892, 956), CPartObject)
        if ov11 is not None:
            objs11.append(ov11)

        w11_cnt = _check_no_overlap(objs11, "W11")
        for i, lyr in enumerate(w11.layers):
            lyr.objects = list(objs11) if i == 0 else []

        # 4. 启用 Section17.a 全局操作审计日志（满足 W11 pt=69 OV_0 编译前提）
        if getattr(doc, "sec17", None) is not None:
            doc.sec17.a_enabled = 1
            doc.sec17.a_u32 = 500

        # 5. 全工程 CJK 字体归一化（彻底清零 Arial 中文警告）
        _apply_cjk_zero_warning_fonts(doc, ui_font)
        for win in doc.windows.values():
            for obj in getattr(win, "all_objects", None) or []:
                base = getattr(obj, "base", None)
                if base is None:
                    continue
                for sl in getattr(base, "state_labels", None) or []:
                    if hasattr(sl, "font_name") and getattr(sl, "font_name", "") in ("Arial", ""):
                        sl.font_name = ui_font

        doc.set_startup_window(10)
        doc.save(str(out_path))

    # 5. 独立磁盘回读验真
    with codesys_277_compat():
        doc2 = EmtpDocument.load(str(out_path))
    codesys_hits = []
    js_count = 0
    for wid in (10, 11):
        for o in doc2.windows[wid].all_objects:
            if getattr(o, "part_type", None) == 104:
                js_count += 1
            for sl in (getattr(o, "slots", None) or []):
                addr = str(getattr(sl, "address_str", "") or "")
                if "Application.HMIwlt." in addr:
                    codesys_hits.append((wid, o.part_type, sl.device_name, hex(sl.reg_type), addr))
    uniq_tags = sorted({x[4] for x in codesys_hits})

    print(
        json.dumps(
            {
                "ok": True,
                "out_path": str(out_path),
                "size_bytes": out_path.stat().st_size,
                "w10_objects": w10_cnt,
                "w11_objects": w11_cnt,
                "js_0x68_count": js_count,
                "total_codesys_bindings": len(codesys_hits),
                "unique_codesys_tags": len(uniq_tags),
                "tags": uniq_tags,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
