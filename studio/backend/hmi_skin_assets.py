# -*- coding: utf-8 -*-
"""高精工业 HMI PNG 皮肤与 3D CAD 实体工艺动画资产生成器（离线纯 Pillow + NumPy）。

职责：
  1. 程序化生成对齐旗舰级白色 GMP 工业质感的抗锯齿圆角卡片、深蓝内嵌 LCD 数值槽、
     顶栏徽标/状态胶囊/双语按钮、底部 5 键双态导航皮肤 PNG；
  2. 基于 3D 透视投影 + Blinn-Phong 金属各向异性拉丝着色 + 玻璃菲涅尔高光渲染
     医药级 GMP-3000 安瓿瓶/西林瓶全自动灯检机 16 帧实体 3D CAD 序列帧
     （0..11 帧：平稳连续运转；12..15 帧：红瓶异物/HVLD 微漏放电与精准剔废联动），
     同步可导出预览 GIF 与高清静态帧用于离线复核；
  3. 100% 离线确定性产出，零外链 CDN，零额外重型 3D 库依赖。
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# ---------------------------------------------------------------------------
# 字体加载（Windows 常见清晰无衬线中英文字体，缺失时平滑回退）
# ---------------------------------------------------------------------------
_FONT_CANDIDATES_BOLD = (
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\segoeuib.ttf",
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\arialbd.ttf",
)
_FONT_CANDIDATES_REG = (
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\segoeui.ttf",
    r"C:\Windows\Fonts\arial.ttf",
)


def _load_font(size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    cands = _FONT_CANDIDATES_BOLD if bold else _FONT_CANDIDATES_REG
    for fp in cands:
        if Path(fp).is_file():
            try:
                return ImageFont.truetype(fp, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


# ---------------------------------------------------------------------------
# 一、白色 GMP 旗舰 UI 皮肤组件生成器（2x 超采样抗锯齿）
# ---------------------------------------------------------------------------

def _hex_rgba(hex_color: str, alpha: int = 255) -> tuple[int, int, int, int]:
    s = hex_color.strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16), alpha


def _vgrad_rgba(w: int, h: int, top_hex: str, bot_hex: str) -> Image.Image:
    t = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None, None]
    c0 = np.array(_hex_rgba(top_hex), dtype=np.float32)[None, None, :]
    c1 = np.array(_hex_rgba(bot_hex), dtype=np.float32)[None, None, :]
    arr = np.clip(c0 * (1.0 - t) + c1 * t, 0, 255).astype(np.uint8)
    arr = np.broadcast_to(arr, (h, w, 4)).copy()
    return Image.fromarray(arr, mode="RGBA")


def render_white_card(
    w: int,
    h: int,
    *,
    bg_hex: str = "#EDF2F7",
    card_hex: str = "#FFFFFF",
    border_hex: str = "#CBD5E1",
    accent_hex: str = "#0A66C2",
    radius: int = 12,
    header_bar: bool = True,
    header_h: int = 38,
) -> Image.Image:
    """生成带柔和投影与顶部细微高光的纯白 GMP 圆角卡片（尺寸精确等于 w×h）。"""
    img = Image.new("RGBA", (w, h), _hex_rgba(bg_hex, 255))
    # 柔和阴影层
    shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(shadow)
    pad_l, pad_t, pad_r, pad_b = 2, 2, 4, 5
    sdraw.rounded_rectangle(
        [pad_l + 1, pad_t + 3, w - pad_r, h - pad_b + 2],
        radius=radius,
        fill=(15, 35, 66, 26),
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=3.0))
    img.alpha_composite(shadow)

    # 卡片主体
    card = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cdraw = ImageDraw.Draw(card)
    x1, y1, x2, y2 = pad_l, pad_t, w - pad_r - 1, h - pad_b - 1
    cdraw.rounded_rectangle(
        [x1, y1, x2, y2],
        radius=radius,
        fill=_hex_rgba(card_hex, 255),
        outline=_hex_rgba(border_hex, 255),
        width=1,
    )
    if header_bar and h > header_h + 24:
        # 顶部分隔淡线 + 左侧临床蓝竖条指示标
        cdraw.line([(x1 + 12, y1 + header_h), (x2 - 12, y1 + header_h)], fill=(226, 232, 240, 255), width=1)
        cdraw.rounded_rectangle(
            [x1 + 12, y1 + 10, x1 + 17, y1 + header_h - 9],
            radius=2,
            fill=_hex_rgba(accent_hex, 255),
        )
    img.alpha_composite(card)
    return img.convert("RGB")


def render_lcd_bezel(
    w: int,
    h: int,
    *,
    outer_bg: str = "#FFFFFF",
    top_hex: str = "#0B1628",
    bot_hex: str = "#162A45",
    border_hex: str = "#3B5978",
    glow_hex: str = "#38BDF8",
    radius: int = 8,
) -> Image.Image:
    """生成对齐参考图 1 的深蓝内嵌式工业 LCD 数值槽（2x 超采样抗锯齿）。"""
    s = 2
    sw, sh = w * s, h * s
    base = Image.new("RGBA", (sw, sh), _hex_rgba(outer_bg, 255))
    grad = _vgrad_rgba(sw, sh, top_hex, bot_hex)

    mask = Image.new("L", (sw, sh), 0)
    mdraw = ImageDraw.Draw(mask)
    mdraw.rounded_rectangle([2, 2, sw - 3, sh - 3], radius=radius * s, fill=255)
    base.paste(grad, (0, 0), mask)

    draw = ImageDraw.Draw(base)
    # 顶部内阴影 + 底部微弱光学反射线
    draw.rounded_rectangle(
        [2, 2, sw - 3, sh - 3],
        radius=radius * s,
        outline=_hex_rgba(border_hex, 255),
        width=2,
    )
    draw.rounded_rectangle(
        [5, 5, sw - 6, sh - 6],
        radius=max(2, radius * s - 3),
        outline=_hex_rgba(glow_hex, 55),
        width=1,
    )
    # 顶部高光条
    draw.line([(radius * s, 5), (sw - radius * s, 5)], fill=(255, 255, 255, 34), width=2)
    return base.resize((w, h), Image.Resampling.LANCZOS).convert("RGB")


def render_pill_button(
    w: int,
    h: int,
    *,
    outer_bg: str = "#EDF2F7",
    top_hex: str = "#0D5CA8",
    bot_hex: str = "#083D77",
    border_hex: str = "#062F5C",
    highlight_hex: str = "#60A5FA",
    radius: int = 10,
    dot_hex: str | None = None,
) -> Image.Image:
    """生成工业级立体渐变圆角按钮/胶囊皮肤（可选左侧 LED 状态光点）。"""
    s = 2
    sw, sh = w * s, h * s
    base = Image.new("RGBA", (sw, sh), _hex_rgba(outer_bg, 255))
    grad = _vgrad_rgba(sw, sh, top_hex, bot_hex)

    # 微投影
    shd = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    ImageDraw.Draw(shd).rounded_rectangle([4, 6, sw - 3, sh - 2], radius=radius * s, fill=(10, 24, 48, 42))
    shd = shd.filter(ImageFilter.GaussianBlur(radius=3))
    base.alpha_composite(shd)

    mask = Image.new("L", (sw, sh), 0)
    ImageDraw.Draw(mask).rounded_rectangle([2, 2, sw - 4, sh - 5], radius=radius * s, fill=255)
    base.paste(grad, (0, 0), mask)

    draw = ImageDraw.Draw(base)
    draw.rounded_rectangle(
        [2, 2, sw - 4, sh - 5],
        radius=radius * s,
        outline=_hex_rgba(border_hex, 255),
        width=2,
    )
    draw.line([(radius * s, 5), (sw - radius * s, 5)], fill=_hex_rgba(highlight_hex, 110), width=2)

    if dot_hex:
        cx = 26 * s
        cy = (sh - 3) // 2
        glow = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
        gdraw = ImageDraw.Draw(glow)
        gdraw.ellipse([cx - 16, cy - 16, cx + 16, cy + 16], fill=_hex_rgba(dot_hex, 120))
        glow = glow.filter(ImageFilter.GaussianBlur(radius=5))
        base.alpha_composite(glow)
        draw = ImageDraw.Draw(base)
        draw.ellipse([cx - 9, cy - 9, cx + 9, cy + 9], fill=_hex_rgba(dot_hex, 255), outline=(255, 255, 255, 220), width=2)

    return base.resize((w, h), Image.Resampling.LANCZOS).convert("RGB")


def render_topbar_bg(w: int = 1920, h: int = 88) -> Image.Image:
    """生成白色 GMP 顶栏背景条（左侧临床蓝徽标光栅 + 底部临床蓝细线 + 柔和分隔影）。"""
    img = _vgrad_rgba(w, h, "#FFFFFF", "#F1F5F9")
    draw = ImageDraw.Draw(img)
    # 底部 3px 临床蓝强调带 + 1px 淡灰影
    draw.rectangle([0, h - 4, w - 1, h - 2], fill=(10, 102, 194, 255))
    draw.line([(0, h - 1), (w - 1, h - 1)], fill=(203, 213, 225, 255), width=1)
    # 左侧品牌徽标块 (18..178, 14..70)
    badge = render_pill_button(
        160, 56,
        outer_bg="#F8FAFC",
        top_hex="#0B5CAD",
        bot_hex="#073B73",
        border_hex="#052C56",
        highlight_hex="#7DD3FC",
        radius=10,
    ).convert("RGBA")
    img.paste(badge, (18, 14))
    # 徽标内绘制微型精密光学光圈图标 + AIM-3000 字样
    bdraw = ImageDraw.Draw(img)
    cx, cy = 44, 41
    bdraw.ellipse([cx - 14, cy - 14, cx + 14, cy + 14], outline=(125, 211, 252, 230), width=2)
    bdraw.ellipse([cx - 6, cy - 6, cx + 6, cy + 6], fill=(56, 189, 248, 255), outline=(255, 255, 255, 255), width=1)
    for k in range(6):
        ang = k * math.pi / 3.0
        bdraw.line(
            [(cx + int(7 * math.cos(ang)), cy + int(7 * math.sin(ang))),
             (cx + int(13 * math.cos(ang + 0.35)), cy + int(13 * math.sin(ang + 0.35)))],
            fill=(224, 242, 254, 220),
            width=2,
        )
    f_logo = _load_font(20, bold=True)
    bdraw.text((66, 29), "AIM-3000", fill=(255, 255, 255, 255), font=f_logo)
    return img.convert("RGB")


def render_recipe_row_btn(
    w: int,
    h: int,
    *,
    active: bool = False,
) -> Image.Image:
    """生成首页配方数据库快捷行按钮背景（左侧 5px 临床蓝强调竖条，零遮字）。"""
    img = render_pill_button(
        w, h,
        outer_bg="#FFFFFF",
        top_hex="#EBF5FF" if active else "#F8FAFC",
        bot_hex="#DBEAFE" if active else "#F1F5F9",
        border_hex="#2563EB" if active else "#CBD5E1",
        highlight_hex="#FFFFFF",
        radius=8,
        dot_hex=None,
    ).convert("RGBA")
    draw = ImageDraw.Draw(img)
    bar_c = (37, 99, 235, 255) if active else (148, 163, 184, 255)
    draw.rounded_rectangle([8, 9, 13, h - 11], radius=2, fill=bar_c)
    return img.convert("RGB")


def render_badge_pill_sm(w: int = 138, h: int = 28) -> Image.Image:
    """生成扁平临床蓝小型状态胶囊（消除 Word Lamp 原厂灰框）。"""
    return render_pill_button(
        w, h,
        outer_bg="#FFFFFF",
        top_hex="#DBEAFE",
        bot_hex="#BFDBFE",
        border_hex="#60A5FA",
        highlight_hex="#FFFFFF",
        radius=7,
        dot_hex=None,
    )


def render_speed_gauge_frame(bpm: int, w: int = 216, h: int = 174) -> Image.Image:
    """生成对齐参考图 1 的 2x 超采样抗锯齿深蓝圆形高精度速度仪表盘单帧 (0~600 BPM)。"""
    s = 2
    sw, sh = w * s, h * s
    img = Image.new("RGBA", (sw, sh), (255, 255, 255, 255))
    draw = ImageDraw.Draw(img)
    cx, cy = sw // 2, int(sh * 0.52)
    r = int(min(sw, sh) * 0.43)

    # 外表圈柔光影
    shd = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    ImageDraw.Draw(shd).ellipse([cx - r - 10, cy - r - 8, cx + r + 10, cy + r + 12], fill=(15, 23, 42, 48))
    shd = shd.filter(ImageFilter.GaussianBlur(radius=6))
    img.alpha_composite(shd)

    draw = ImageDraw.Draw(img)
    # 金属暗圈 + 深蓝仪表盘面
    draw.ellipse([cx - r - 8, cy - r - 8, cx + r + 8, cy + r + 8], fill=(30, 58, 95, 255), outline=(148, 163, 184, 255), width=3)
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(11, 22, 40, 255), outline=(56, 189, 248, 220), width=3)

    # 270 度背景底槽 + 分段彩环 (135 deg -> 405 deg)
    arc_r = r - 18
    box = [cx - arc_r, cy - arc_r, cx + arc_r, cy + arc_r]
    draw.arc(box, start=135, end=405, fill=(30, 52, 82, 255), width=18)
    for a0, a1, col in (
        (135, 270, (16, 185, 129, 255)),   # 0-300 绿
        (270, 338, (14, 165, 233, 255)),   # 300-450 青蓝
        (338, 378, (245, 158, 11, 255)),   # 450-540 琥珀
        (378, 405, (239, 68, 68, 255)),    # 540-600 红
    ):
        draw.arc(box, start=a0, end=a1, fill=col, width=16)

    # 主刻度线与清晰表盘数字 0..600
    f_tick = _load_font(18, bold=True)
    for k in range(7):
        ang = math.radians(135.0 + 270.0 * (k / 6.0))
        x0 = cx + (arc_r - 16) * math.cos(ang)
        y0 = cy + (arc_r - 16) * math.sin(ang)
        x1 = cx + (arc_r + 2) * math.cos(ang)
        y1 = cy + (arc_r + 2) * math.sin(ang)
        draw.line([(x0, y0), (x1, y1)], fill=(241, 245, 249, 255), width=4)
        tx = cx + (arc_r - 36) * math.cos(ang)
        ty = cy + (arc_r - 36) * math.sin(ang)
        lbl = str(k * 100)
        bb = draw.textbbox((0, 0), lbl, font=f_tick)
        draw.text((tx - (bb[2] - bb[0]) / 2, ty - (bb[3] - bb[1]) / 2 - 2), lbl, fill=(226, 232, 240, 255), font=f_tick)

    # 橙红发光指针（带尾部配重）
    frac = max(0.0, min(1.0, float(bpm) / 600.0))
    pang = math.radians(135.0 + 270.0 * frac)
    nx_tip = cx + (arc_r - 12) * math.cos(pang)
    ny_tip = cy + (arc_r - 12) * math.sin(pang)
    nx_tail = cx - 22 * math.cos(pang)
    ny_tail = cy - 22 * math.sin(pang)
    px_l = cx + 7 * math.cos(pang + math.pi / 2)
    py_l = cy + 7 * math.sin(pang + math.pi / 2)
    px_r = cx + 7 * math.cos(pang - math.pi / 2)
    py_r = cy + 7 * math.sin(pang - math.pi / 2)
    draw.polygon([(nx_tail, ny_tail), (px_l, py_l), (nx_tip, ny_tip), (px_r, py_r)], fill=(249, 115, 22, 255), outline=(254, 215, 170, 255))
    # 中心金属轴帽
    draw.ellipse([cx - 12, cy - 12, cx + 12, cy + 12], fill=(248, 250, 252, 255), outline=(249, 115, 22, 255), width=4)

    # 表盘下方亮青数字胶囊
    f_val = _load_font(26, bold=True)
    vtxt = f"{int(bpm)} BPM"
    bbv = draw.textbbox((0, 0), vtxt, font=f_val)
    draw.text((cx - (bbv[2] - bbv[0]) / 2, cy + r - 66), vtxt, fill=(56, 189, 248, 255), font=f_val)
    return img.resize((w, h), Image.Resampling.LANCZOS).convert("RGB")


# ---------------------------------------------------------------------------
# 二、写实 3D CAD 拉丝 316L 不锈钢医药级 GMP-3000 灯检机多帧物理渲染器
# ---------------------------------------------------------------------------

def _brushed_metal_cylinder(
    w: int,
    h: int,
    *,
    base_rgb: tuple[float, float, float] = (198, 206, 216),
    dark_rgb: tuple[float, float, float] = (92, 104, 118),
    spec_rgb: tuple[float, float, float] = (248, 252, 255),
    light_pos: float = 0.32,
    phase_shift: float = 0.0,
    vertical_brush: bool = False,
    seed: int = 42,
) -> np.ndarray:
    """用 Blinn-Phong + CAD 环境地平线反射带 + 各向异性拉丝噪声生成写实 316L 不锈钢圆柱贴图 (H, W, 3)。"""
    rng = np.random.default_rng(seed)
    xs = np.linspace(-1.0, 1.0, w, dtype=np.float32)[None, :]  # (1, W)
    ys = np.linspace(-1.0, 1.0, h, dtype=np.float32)[:, None]  # (H, 1)
    nx = xs
    nz = np.sqrt(np.clip(1.0 - nx * nx, 0.02, 1.0))

    # 主光源 + 右侧轮廓补光 + 金属环境反射带（KeyShot 写实金属核心特征）
    lx, lz = -0.58, 0.81
    ndotl = np.clip(nx * lx + nz * lz, 0.0, 1.0)
    hx, hz = (-0.58 + 0.0), (0.81 + 1.0)
    hn = math.hypot(hx, hz)
    hx, hz = hx / hn, hz / hn
    spec1 = np.power(np.clip(nx * hx + nz * hz, 0.0, 1.0), 28.0)

    # 右侧冷色环境反光带
    rx, rz = 0.72, 0.69
    rim = np.power(np.clip(nx * rx + nz * rz, 0.0, 1.0), 6.0) * 0.42
    # 中心暗带反射（真实拉丝不锈钢标志性明暗交替）
    env_band = 0.55 + 0.35 * np.cos((nx - light_pos + phase_shift * 0.08) * math.pi * 1.9)

    # 细腻各向异性拉丝微纹理
    if vertical_brush:
        grain = rng.normal(0.0, 0.026, size=(1, w)).astype(np.float32)
        grain = np.broadcast_to(grain, (h, w))
    else:
        grain = rng.normal(0.0, 0.026, size=(h, 1)).astype(np.float32)
        grain = np.broadcast_to(grain, (h, w))

    v_shade = 1.0 - 0.14 * np.abs(ys)
    shade = np.clip((0.36 + 0.62 * ndotl) * env_band * v_shade + rim + grain, 0.0, 1.15)

    out = np.zeros((h, w, 3), dtype=np.float32)
    for c in range(3):
        col = dark_rgb[c] + (base_rgb[c] - dark_rgb[c]) * np.clip(shade, 0.0, 1.0)
        col = col + (spec_rgb[c] - col) * np.clip(spec1 * 0.82, 0.0, 1.0)
        out[:, :, c] = np.clip(col, 0, 255)
    return out.astype(np.uint8)


def _draw_stainless_disc(
    canvas: Image.Image,
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    thickness: int,
    angle_rad: float,
    *,
    pockets: int = 12,
    steel_tint: tuple[float, float, float] = (206, 214, 224),
) -> None:
    """绘制带径向拉丝反光、倒角金属边缘与真实凹槽的 3D 旋转不锈钢转盘/星轮。"""
    w, h = canvas.size
    # 1. 底部柔和接触投影
    sh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sh)
    sd.ellipse(
        [cx - rx * 1.03, cy - ry * 0.96 + thickness + 10, cx + rx * 1.03, cy + ry * 1.06 + thickness + 14],
        fill=(15, 28, 48, 72),
    )
    sh = sh.filter(ImageFilter.GaussianBlur(radius=9))
    canvas.alpha_composite(sh)

    # 2. 圆柱侧裙（真实拉丝金属柱面 + 随旋转角平移高光纹）
    skirt_w = max(8, int(round(rx * 2)))
    skirt_h = max(8, int(round(thickness + ry * 2)))
    cyl_rgb = _brushed_metal_cylinder(
        skirt_w,
        thickness + int(ry) + 6,
        base_rgb=steel_tint,
        dark_rgb=(78, 90, 106),
        spec_rgb=(250, 253, 255),
        phase_shift=math.sin(angle_rad) * 0.5,
        seed=101,
    )
    skirt_img = Image.fromarray(cyl_rgb, mode="RGB").convert("RGBA")
    smask = Image.new("L", skirt_img.size, 0)
    smd = ImageDraw.Draw(smask)
    # 底部椭圆 + 中段矩形形成真实 3D 圆柱裙边
    smd.rectangle([0, 0, skirt_w - 1, thickness], fill=255)
    smd.ellipse([0, thickness - int(ry), skirt_w - 1, thickness + int(ry)], fill=255)
    canvas.paste(skirt_img, (int(round(cx - rx)), int(round(cy))), smask)

    # 3. 顶面径向拉丝不锈钢圆盘（NumPy 逐像素计算各向异性锥面高光）
    tw = max(16, int(round(rx * 2)) + 4)
    th = max(16, int(round(ry * 2)) + 4)
    yy, xx = np.mgrid[0:th, 0:tw].astype(np.float32)
    dx = (xx - tw * 0.5) / max(1.0, rx)
    dy = (yy - th * 0.5) / max(1.0, ry)
    r2 = dx * dx + dy * dy
    inside = r2 <= 1.0
    theta = np.arctan2(dy, dx) - angle_rad
    # 同心车削微纹 + 各向异性双瓣金属高光（典型 CNC 车削不锈钢圆盘效果）
    aniso = 0.5 + 0.5 * np.cos(2.0 * (theta + 0.65))
    lathe = 0.03 * np.sin(np.sqrt(np.clip(r2, 0.0, 2.0)) * 55.0)
    grad_light = 0.86 - 0.16 * dx - 0.18 * dy
    lum = np.clip(grad_light * (0.76 + 0.24 * aniso) + lathe, 0.0, 1.12)

    top_rgba = np.zeros((th, tw, 4), dtype=np.uint8)
    for c in range(3):
        val = 112.0 + (steel_tint[c] + 22.0 - 112.0) * np.clip(lum, 0.0, 1.0)
        val = val + (255.0 - val) * np.power(np.clip(aniso * (1.0 - 0.4 * r2), 0.0, 1.0), 6.0) * 0.35
        top_rgba[:, :, c] = np.clip(val, 0, 255).astype(np.uint8)
    # 边缘平滑抗锯齿 alpha
    edge_alpha = np.clip((1.0 - np.sqrt(np.clip(r2, 0.0, 2.0))) * 45.0, 0.0, 1.0)
    top_rgba[:, :, 3] = np.where(inside, (edge_alpha * 255).astype(np.uint8), 0)
    top_img = Image.fromarray(top_rgba, mode="RGBA")

    # 绘制机械 CNC 倒角双环 + 工位半圆凹槽 + 径向加强筋/固定螺栓
    td = ImageDraw.Draw(top_img)
    td.ellipse([2, 2, tw - 3, th - 3], outline=(245, 250, 255, 220), width=2)
    td.ellipse([8, 6, tw - 9, th - 7], outline=(115, 130, 148, 170), width=1)
    # 内同心沉台
    irx, iry = rx * 0.60, ry * 0.60
    td.ellipse([tw * 0.5 - irx, th * 0.5 - iry, tw * 0.5 + irx, th * 0.5 + iry], outline=(95, 110, 128, 190), width=2)

    for k in range(pockets):
        a = angle_rad + k * (2.0 * math.pi / pockets)
        # 边缘药瓶定位凹槽（带深色内阴影）
        px = tw * 0.5 + rx * 0.87 * math.cos(a)
        py = th * 0.5 + ry * 0.87 * math.sin(a)
        prx, pry = max(5.0, rx * 0.085), max(3.5, ry * 0.085)
        td.ellipse([px - prx, py - pry, px + prx, py + pry], fill=(58, 70, 86, 215), outline=(225, 234, 244, 180), width=1)
        # 内环不锈钢六角紧固螺钉
        bx = tw * 0.5 + rx * 0.45 * math.cos(a)
        by = th * 0.5 + ry * 0.45 * math.sin(a)
        td.ellipse([bx - 4, by - 3, bx + 4, by + 3], fill=(95, 108, 124, 230), outline=(235, 242, 250, 220), width=1)

    canvas.alpha_composite(top_img, (int(round(cx - tw * 0.5)), int(round(cy - th * 0.5))))


def _draw_glass_ampoule(
    canvas: Image.Image,
    x: float,
    y: float,
    *,
    scale: float = 1.0,
    is_ng: bool = False,
    liquid_amber: bool = False,
    spinning: bool = False,
    spin_phase: float = 0.0,
) -> None:
    """绘制写实透明硼硅玻璃安瓿/西林瓶（含液体弯月面、菲涅尔双侧高光、铝盖、阴影与 NG 光学红环）。"""
    bw = max(10, int(round(20 * scale)))
    bh = max(24, int(round(48 * scale)))
    ox, oy = int(round(x - bw * 0.5)), int(round(y - bh))

    # 接触投影
    sh = Image.new("RGBA", (bw + 16, 14), (0, 0, 0, 0))
    ImageDraw.Draw(sh).ellipse([3, 3, bw + 12, 11], fill=(15, 25, 42, 95))
    sh = sh.filter(ImageFilter.GaussianBlur(radius=2))
    canvas.alpha_composite(sh, (ox - 8, int(round(y - 5))))

    v = Image.new("RGBA", (bw + 14, bh + 14), (0, 0, 0, 0))
    vd = ImageDraw.Draw(v)
    lx, rx = 7, 7 + bw
    top_y = 7
    neck_y = top_y + int(bh * 0.28)
    body_top = top_y + int(bh * 0.36)
    bot_y = top_y + bh

    # 1. 药液层（琥珀注射液 / 清澈临床水针 / NG 红色预警液）
    liq_top = body_top + int((bot_y - body_top) * 0.22)
    if is_ng:
        liq_fill = (220, 38, 38, 220)
        liq_hi = (254, 202, 202, 235)
    elif liquid_amber:
        liq_fill = (217, 138, 42, 195)
        liq_hi = (254, 235, 180, 220)
    else:
        liq_fill = (56, 189, 248, 165)
        liq_hi = (224, 247, 255, 225)
    vd.rounded_rectangle([lx + 2, liq_top, rx - 2, bot_y - 2], radius=max(2, bw // 5), fill=liq_fill)
    # 旋转离心抛物液面 / 正常弯月面
    men_h = 5 if spinning else 3
    vd.ellipse([lx + 2, liq_top - men_h, rx - 2, liq_top + men_h], fill=liq_hi, outline=(255, 255, 255, 215), width=1)
    if spinning:
        sx = lx + 4 + int((bw - 8) * (0.5 + 0.35 * math.sin(spin_phase)))
        sy = liq_top + int((bot_y - liq_top) * 0.45)
        vd.ellipse([sx - 2, sy - 2, sx + 2, sy + 2], fill=(255, 255, 255, 235))
    if is_ng:
        px = lx + bw // 2 + int(2 * math.cos(spin_phase))
        py = liq_top + int((bot_y - liq_top) * 0.55)
        vd.ellipse([px - 2, py - 2, px + 2, py + 2], fill=(255, 255, 255, 255), outline=(153, 27, 27, 255), width=1)

    # 2. 玻璃瓶身半透轮廓 + 肩部收口
    glass_edge = (220, 38, 38, 245) if is_ng else (118, 148, 178, 230)
    vd.rounded_rectangle([lx, body_top, rx, bot_y], radius=max(3, bw // 4), fill=(220, 238, 252, 68), outline=glass_edge, width=1)
    neck_w = max(5, int(bw * 0.48))
    nlx, nrx = lx + (bw - neck_w) // 2, rx - (bw - neck_w) // 2
    vd.polygon([(lx + 1, body_top + 2), (nlx, neck_y), (nrx, neck_y), (rx - 1, body_top + 2)], fill=(228, 242, 254, 96), outline=glass_edge)
    # 瓶颈 + 316L 银色铝塑轧盖
    cap_h = max(6, int(bh * 0.17))
    cap_fill = (220, 38, 38, 250) if is_ng else (14, 116, 194, 245)
    vd.rounded_rectangle([nlx - 1, top_y, nrx + 1, top_y + cap_h], radius=2, fill=cap_fill, outline=(235, 244, 255, 235), width=1)
    vd.rectangle([nlx, top_y + cap_h, nrx, neck_y + 1], fill=(214, 224, 234, 240), outline=(92, 108, 128, 215), width=1)

    # 3. 写实玻璃菲涅尔双侧高光线（左主亮带 + 右细反光带）
    vd.line([(lx + 3, body_top + 3), (lx + 3, bot_y - 3)], fill=(255, 255, 255, 235), width=2)
    vd.line([(rx - 3, body_top + 4), (rx - 3, bot_y - 4)], fill=(219, 234, 254, 190), width=1)
    vd.ellipse([lx + 1, bot_y - 4, rx - 1, bot_y + 1], outline=(255, 255, 255, 175), width=1)

    # 4. NG 红色预警外环光晕
    if is_ng:
        glow = Image.new("RGBA", v.size, (0, 0, 0, 0))
        ImageDraw.Draw(glow).rounded_rectangle([lx - 4, top_y - 3, rx + 4, bot_y + 3], radius=6, outline=(239, 68, 68, 235), width=3)
        glow = glow.filter(ImageFilter.GaussianBlur(radius=2.5))
        v.alpha_composite(glow)

    canvas.alpha_composite(v, (ox - 7, oy - 7))


def _draw_industrial_camera(
    canvas: Image.Image,
    x: int,
    y: int,
    target_x: int,
    target_y: int,
    *,
    gantry_y: int = 78,
    strobe_intensity: float = 0.7,
    alert_red: bool = False,
) -> None:
    """绘制写实阳极氧化铝工业 CMOS 视觉相机 + 光学横梁立架 + C-Mount 镜头 + 环形 LED 光束。"""
    w, h = canvas.size
    # 1. 光学频闪锥形光束
    if strobe_intensity > 0.05:
        beam = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        bd = ImageDraw.Draw(beam)
        bc = (248, 113, 113) if alert_red else (56, 189, 248)
        alpha = int(min(138, 48 + 80 * strobe_intensity))
        bd.polygon(
            [(x - 11, y + 20), (x + 11, y + 20), (target_x + 30, target_y + 10), (target_x - 30, target_y + 10)],
            fill=(bc[0], bc[1], bc[2], alpha),
        )
        bd.ellipse([target_x - 28, target_y - 9, target_x + 28, target_y + 19], fill=(bc[0], bc[1], bc[2], int(alpha * 0.92)))
        beam = beam.filter(ImageFilter.GaussianBlur(radius=6))
        canvas.alpha_composite(beam)

    # 2. 不锈钢龙门滑块与拉丝悬臂
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle([x - 14, gantry_y - 4, x + 14, gantry_y + 14], radius=3, fill=(142, 156, 174, 255), outline=(71, 85, 105, 255), width=1)
    draw.rectangle([x - 5, gantry_y + 12, x + 5, y - 22], fill=(168, 180, 196, 255), outline=(71, 85, 105, 255), width=1)
    draw.line([(x - 2, gantry_y + 13), (x - 2, y - 23)], fill=(248, 252, 255, 235), width=2)
    # 微型电缆走线弧
    draw.arc([x + 4, gantry_y + 4, x + 26, y - 10], start=270, end=90, fill=(51, 65, 85, 220), width=2)

    # 3. 工业相机机身（3D 金属斜面高光 + 散热鳍片 + 滚花银环镜头 + 环形 LED）
    cam_w, cam_h = 48, 38
    cam_rgb = _brushed_metal_cylinder(cam_w, cam_h, base_rgb=(88, 102, 120), dark_rgb=(32, 42, 56), spec_rgb=(176, 194, 214), seed=211)
    cam_img = Image.fromarray(cam_rgb, mode="RGB").convert("RGBA")
    cmask = Image.new("L", (cam_w, cam_h), 0)
    ImageDraw.Draw(cmask).rounded_rectangle([0, 0, cam_w - 1, cam_h - 1], radius=5, fill=255)
    canvas.paste(cam_img, (x - cam_w // 2, y - 22), cmask)
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle([x - 24, y - 22, x + 24, y + 16], radius=5, outline=(186, 200, 216, 235), width=1)
    for fy in (-11, -5, 1, 7):
        draw.line([(x - 20, y + fy), (x + 20, y + fy)], fill=(20, 28, 40, 220), width=1)
    # 镜头滚花银环与环形 LED 光源罩
    draw.rounded_rectangle([x - 14, y + 15, x + 14, y + 25], radius=3, fill=(186, 198, 212, 255), outline=(71, 85, 105, 255), width=1)
    led_c = (239, 68, 68, 255) if alert_red else (125, 211, 252, 255)
    draw.ellipse([x - 11, y + 18, x + 11, y + 26], fill=led_c, outline=(255, 255, 255, 240), width=1)
    # 机身运行状态灯
    draw.ellipse([x + 14, y - 18, x + 20, y - 12], fill=(239, 68, 68, 255) if alert_red else (34, 197, 94, 255), outline=(255, 255, 255, 200), width=1)


def _draw_hvld_electrode(
    canvas: Image.Image,
    x: int,
    y: int,
    target_x: int,
    target_y: int,
    *,
    gantry_y: int = 78,
    surge: bool = False,
    frame_idx: int = 0,
) -> None:
    """绘制带不锈钢悬臂支架的写实 HVLD 高压检漏电极头 + 陶瓷绝缘子 + 蓝白微电弧物理放电。"""
    w, h = canvas.size
    draw = ImageDraw.Draw(canvas)
    # 1. 不锈钢 L 形悬臂支架（牢固连接至顶部龙门横梁，彻底消除悬空感！）
    draw.rounded_rectangle([x - 12, gantry_y - 4, x + 12, gantry_y + 14], radius=3, fill=(142, 156, 174, 255), outline=(71, 85, 105, 255), width=1)
    draw.rectangle([x - 5, gantry_y + 12, x + 5, y - 34], fill=(168, 180, 196, 255), outline=(71, 85, 105, 255), width=1)
    draw.line([(x - 2, gantry_y + 14), (x - 2, y - 35)], fill=(248, 252, 255, 235), width=2)
    # 高压屏蔽柔性导管
    draw.line([(x + 6, gantry_y + 14), (x + 16, y - 46), (x + 12, y - 24)], fill=(217, 119, 6, 235), width=3)

    # 2. 金属高压电极头机身 + 氧化铝陶瓷多节绝缘环
    draw.rounded_rectangle([x - 18, y - 34, x + 18, y - 4], radius=4, fill=(48, 60, 76, 255), outline=(176, 192, 210, 255), width=1)
    draw.rectangle([x - 13, y - 28, x + 13, y - 14], fill=(245, 158, 11, 255), outline=(146, 64, 14, 255), width=1)
    for iy in (-3, 3, 9):
        draw.rounded_rectangle([x - 12, y + iy, x + 12, y + iy + 5], radius=2, fill=(244, 247, 251, 255), outline=(148, 163, 184, 255), width=1)
    # 钛合金/黄铜放电针头
    draw.polygon([(x - 8, y + 15), (x + 8, y + 15), (x + 4, y + 28), (x - 4, y + 28)], fill=(217, 168, 78, 255), outline=(146, 102, 28, 255))

    # 3. 微电弧发光晕层
    arc = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ad = ImageDraw.Draw(arc)
    rng = np.random.default_rng(700 + frame_idx * 17)
    n_bolts = 3 if surge else 1
    for _ in range(n_bolts):
        pts = [(x, y + 28)]
        steps = 6
        for s in range(1, steps):
            t = s / steps
            jx = float(rng.uniform(-11 if surge else -5, 11 if surge else 5))
            jy = float(rng.uniform(-6 if surge else -3, 6 if surge else 3))
            pts.append((int(x + (target_x - x) * t + jx), int((y + 28) + (target_y - (y + 28)) * t + jy)))
        pts.append((target_x, target_y))
        glow_col = (168, 85, 247, 220) if surge else (56, 189, 248, 185)
        ad.line(pts, fill=glow_col, width=7 if surge else 4)
        ad.line(pts, fill=(240, 249, 255, 255), width=2)
    if surge:
        ad.ellipse([target_x - 24, target_y - 24, target_x + 24, target_y + 24], fill=(139, 92, 246, 125))
    else:
        ad.ellipse([target_x - 14, target_y - 14, target_x + 14, target_y + 14], fill=(56, 189, 248, 100))
    arc_blur = arc.filter(ImageFilter.GaussianBlur(radius=4 if surge else 2.5))
    canvas.alpha_composite(arc_blur)
    canvas.alpha_composite(arc)


def render_aim3000_3d_stage_frame(
    frame_idx: int,
    *,
    w: int = 880,
    h: int = 584,
    total_normal_frames: int = 12,
) -> Image.Image:
    """渲染单帧写实 3D CAD 拉丝不锈钢医药级 GMP-3000 灯检机画面（真实前后遮挡 + 龙门光学梁 + 物理材质）。"""
    is_ng_seq = frame_idx >= total_normal_frames
    ng_step = (frame_idx - total_normal_frames) if is_ng_seq else -1
    norm_t = (frame_idx % total_normal_frames) / float(total_normal_frames)
    turret_angle = norm_t * (2.0 * math.pi / 12.0)
    if is_ng_seq:
        turret_angle = (ng_step / 4.0) * (2.0 * math.pi / 12.0)

    # 1. 医药级洁净室棚拍背景
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx_bg, cy_bg = w * 0.48, h * 0.38
    dist = np.sqrt(((xx - cx_bg) / (w * 0.65)) ** 2 + ((yy - cy_bg) / (h * 0.72)) ** 2)
    t_bg = np.clip(dist, 0.0, 1.0)
    bg = np.zeros((h, w, 3), dtype=np.uint8)
    c_in = (234.0, 241.0, 248.0)
    c_out = (174.0, 189.0, 206.0)
    for c in range(3):
        bg[:, :, c] = np.clip(c_in[c] * (1.0 - t_bg) + c_out[c] * t_bg, 0, 255).astype(np.uint8)
    canvas = Image.fromarray(bg, mode="RGB").convert("RGBA")
    draw = ImageDraw.Draw(canvas)

    # 2. GMP 洁净室透视不锈钢机台台面（316L 实体厚板 + 倒角底裙 + 工程接缝）
    deck_pts = [(42, 160), (w - 42, 160), (w - 14, h - 26), (14, h - 26)]
    draw.polygon(deck_pts, fill=(214, 223, 233, 255), outline=(142, 158, 178, 255))
    draw.polygon([(14, h - 26), (w - 14, h - 26), (w - 14, h - 6), (14, h - 6)], fill=(122, 138, 156, 255), outline=(88, 102, 120, 255))
    draw.line([(16, h - 25), (w - 16, h - 25)], fill=(248, 252, 255, 235), width=2)
    for gx in range(120, w - 100, 110):
        top_x = int(42 + (gx - 14) * (w - 84) / (w - 28))
        draw.line([(top_x, 162), (gx, h - 27)], fill=(192, 204, 218, 130), width=1)
    for gy in (242, 336, 438, 520):
        draw.line([(34, gy), (w - 34, gy)], fill=(192, 204, 218, 115), width=1)

    # 3. 后方不锈钢透明安全防护罩框架 + 光学相机/HVLD 共用不锈钢龙门横梁 (gantry_y = 78)
    draw.rectangle([44, 30, w - 44, 42], fill=(142, 156, 174, 255), outline=(86, 100, 118, 255), width=1)
    draw.line([(46, 32), (w - 46, 32)], fill=(248, 252, 255, 230), width=2)
    for px in (44, 240, 640, w - 54):
        draw.rectangle([px, 40, px + 10, 164], fill=(158, 172, 188, 255), outline=(86, 100, 118, 255), width=1)
        draw.line([(px + 2, 42), (px + 2, 162)], fill=(246, 250, 255, 225), width=2)
    glass = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glass)
    gd.polygon([(54, 42), (w - 54, 42), (w - 54, 160), (54, 160)], fill=(238, 247, 255, 56))
    gd.polygon([(130, 42), (212, 42), (156, 160), (88, 160)], fill=(255, 255, 255, 62))
    gd.polygon([(660, 42), (718, 42), (668, 160), (610, 160)], fill=(255, 255, 255, 48))
    canvas.alpha_composite(glass)
    # 拉丝不锈钢光学龙门横梁（横贯工位③、④、⑤）
    draw = ImageDraw.Draw(canvas)
    gantry_y = 78
    draw.rectangle([240, gantry_y, 650, gantry_y + 12], fill=(154, 168, 184, 255), outline=(78, 92, 110, 255), width=1)
    draw.line([(242, gantry_y + 2), (648, gantry_y + 2)], fill=(248, 252, 255, 230), width=2)

    # 4. 左侧① 进瓶输送带 + 不锈钢护栏 + 写实螺旋进瓶螺杆 (Auger Screw)
    draw.polygon([(16, 370), (218, 352), (218, 412), (16, 438)], fill=(62, 76, 94, 255), outline=(148, 163, 184, 255))
    # 输送链板节距刻线
    for sl in range(8):
        sx = 22 + ((sl + norm_t) * 24.0) % 192.0
        sy_top = 370 - (sx - 16) * 0.09
        draw.line([(sx, sy_top + 2), (sx + 4, sy_top + 62)], fill=(96, 112, 132, 165), width=2)
    draw.line([(16, 370), (218, 352)], fill=(226, 234, 244, 255), width=3)
    draw.line([(16, 436), (218, 410)], fill=(186, 198, 212, 255), width=3)
    # 螺旋进瓶螺杆
    auger_rgb = _brushed_metal_cylinder(156, 30, base_rgb=(212, 220, 230), dark_rgb=(82, 96, 112), seed=77)
    auger_img = Image.fromarray(auger_rgb, mode="RGB").convert("RGBA")
    ad = ImageDraw.Draw(auger_img)
    pitch = 26.0
    offset_x = (norm_t * pitch) % pitch
    for sx in np.arange(-pitch + offset_x, 166.0, pitch):
        ad.line([(sx, 0), (sx + 12, 29)], fill=(50, 62, 78, 230), width=4)
        ad.line([(sx + 3, 0), (sx + 15, 29)], fill=(248, 252, 255, 215), width=2)
    canvas.alpha_composite(auger_img, (44, 342))
    draw = ImageDraw.Draw(canvas)
    draw.rectangle([42, 341, 201, 372], outline=(96, 112, 132, 255), width=1)

    # 5. 右侧⑥ 双轨出料：绿色良品通道 (OK) + 红色剔废滑道 (NG)
    ok_rail = [(662, 312), (866, 284), (866, 346), (662, 372)]
    draw.polygon(ok_rail, fill=(54, 70, 88, 255), outline=(148, 163, 184, 255))
    for sl in range(8):
        sx = 668 + ((sl + norm_t) * 24.0) % 192.0
        sy_top = 312 - (sx - 662) * 0.135
        draw.line([(sx, sy_top + 3), (sx + 3, sy_top + 56)], fill=(86, 106, 126, 160), width=2)
    draw.line([(664, 313), (864, 286)], fill=(34, 197, 94, 255), width=4)
    draw.line([(664, 370), (864, 344)], fill=(34, 197, 94, 255), width=4)

    ng_rail = [(656, 406), (864, 466), (864, 528), (634, 462)]
    draw.polygon(ng_rail, fill=(64, 48, 56, 255), outline=(239, 68, 68, 220))
    for sl in range(7):
        sx = 660 + sl * 28.0
        sy_top = 408 + (sx - 656) * 0.285
        draw.line([(sx, sy_top + 3), (sx - 14, sy_top + 54)], fill=(102, 74, 84, 150), width=2)
    ng_glow_w = 6 if is_ng_seq else 3
    draw.line([(656, 407), (862, 467)], fill=(239, 68, 68, 255), width=ng_glow_w)
    draw.line([(636, 460), (862, 526)], fill=(239, 68, 68, 255), width=ng_glow_w)

    # 6. 进料星轮 + 出料/剔废星轮 + 中央 12 工位拉丝 316L 主转盘
    in_cx, in_cy = 248.0, 382.0
    out_cx, out_cy = 640.0, 372.0
    tur_cx, tur_cy = 444.0, 348.0
    tur_rx, tur_ry = 178.0, 102.0
    _draw_stainless_disc(canvas, in_cx, in_cy, 58, 34, 20, -turret_angle * 2.0, pockets=6, steel_tint=(198, 208, 220))
    _draw_stainless_disc(canvas, out_cx, out_cy, 62, 36, 20, -turret_angle * 2.0, pockets=6, steel_tint=(198, 208, 220))
    _draw_stainless_disc(canvas, tur_cx, tur_cy, tur_rx, tur_ry, 32, turret_angle, pockets=12, steel_tint=(212, 220, 230))

    # 7. 将 12 工位药瓶严格拆分为「后半圈 (y < tur_cy)」与「前半圈 (y >= tur_cy)」，实现真实 3D 立柱前后遮挡！
    back_vials: list[tuple[float, float, float, bool, bool, bool]] = []
    front_vials: list[tuple[float, float, float, bool, bool, bool]] = []
    for k in range(12):
        ang = turret_angle + k * (2.0 * math.pi / 12.0)
        vx = tur_cx + tur_rx * 0.87 * math.cos(ang)
        vy = tur_cy + tur_ry * 0.87 * math.sin(ang)
        depth_scale = 0.88 + 0.22 * ((math.sin(ang) + 1.0) * 0.5)
        is_spin = (-2.6 < math.atan2(math.sin(ang), math.cos(ang)) < -0.7)
        is_this_ng = is_ng_seq and (k in (0, 1))
        rec = (vy, vx, depth_scale, is_this_ng, (k % 3 == 0), is_spin)
        if math.sin(ang) < 0.0:
            back_vials.append(rec)
        else:
            front_vials.append(rec)

    # 先绘后半圈药瓶（被中央主立柱与上法兰盘自然遮挡！）
    back_vials.sort(key=lambda item: item[0])
    for vy, vx, sc, is_ng_v, amber, spin in back_vials:
        _draw_glass_ampoule(canvas, vx, vy, scale=sc, is_ng=is_ng_v, liquid_amber=amber, spinning=spin, spin_phase=norm_t * math.pi * 6.0)

    # 8. 中央不锈钢主立柱（带底部倒角法兰盘！）+ 顶部旋瓶伺服驱动盘
    _draw_stainless_disc(canvas, tur_cx, tur_cy + 2, 56, 28, 12, turret_angle, pockets=8, steel_tint=(190, 200, 212))
    col_w, col_h = 80, 146
    col_rgb = _brushed_metal_cylinder(col_w, col_h, base_rgb=(210, 218, 228), dark_rgb=(80, 94, 110), seed=303)
    col_img = Image.fromarray(col_rgb, mode="RGB").convert("RGBA")
    canvas.paste(col_img, (int(tur_cx - col_w // 2), int(tur_cy - col_h + 4)))
    _draw_stainless_disc(canvas, tur_cx, tur_cy - 134, 88, 44, 18, turret_angle, pockets=12, steel_tint=(218, 226, 236))
    draw = ImageDraw.Draw(canvas)
    draw.ellipse([tur_cx - 34, tur_cy - 152, tur_cx + 34, tur_cy - 118], fill=(11, 79, 138, 255), outline=(224, 242, 254, 235), width=2)
    draw.ellipse([tur_cx - 12, tur_cy - 141, tur_cx + 12, tur_cy - 129], fill=(56, 189, 248, 255))

    # 9. 再绘前半圈药瓶 + 进瓶轨 + OK 绿轨 + NG 红轨药瓶（画家算法排序）
    for k in range(3):
        vx = 52 + ((k + norm_t) * 52.0) % 156.0
        vy = 398 - (vx - 52) * 0.08
        front_vials.append((vy, vx, 0.92, False, False, False))
    for k in range(3):
        prog = ((k + norm_t) / 3.0) % 1.0
        vx = 682 + prog * 165.0
        vy = 342 - prog * 24.0
        front_vials.append((vy, vx, 0.95, False, (k == 1), False))
    if is_ng_seq:
        ng_prog = 0.12 + ng_step * 0.26
        nvx = 668 + ng_prog * 172.0
        nvy = 434 + ng_prog * 56.0
        front_vials.append((nvy, nvx, 1.04, True, False, False))

    front_vials.sort(key=lambda item: item[0])
    for vy, vx, sc, is_ng_v, amber, spin in front_vials:
        _draw_glass_ampoule(canvas, vx, vy, scale=sc, is_ng=is_ng_v, liquid_amber=amber, spinning=spin, spin_phase=norm_t * math.pi * 6.0)

    # 10. 挂装在龙门横梁上的双工业 CMOS 相机 + HVLD 高压电极（零悬空！）
    strobe_a = 0.45 + 0.55 * abs(math.sin(norm_t * math.pi * 2.0))
    _draw_industrial_camera(
        canvas, 314, 136, 355, 272,
        gantry_y=gantry_y,
        strobe_intensity=1.0 if is_ng_seq else strobe_a,
        alert_red=(is_ng_seq and ng_step <= 1),
    )
    strobe_b = 0.45 + 0.55 * abs(math.cos(norm_t * math.pi * 2.0))
    _draw_industrial_camera(
        canvas, 556, 136, 535, 268,
        gantry_y=gantry_y,
        strobe_intensity=strobe_b,
        alert_red=False,
    )
    _draw_hvld_electrode(
        canvas, 622, 206, 594, 348,
        gantry_y=gantry_y,
        surge=is_ng_seq,
        frame_idx=frame_idx,
    )

    draw = ImageDraw.Draw(canvas)
    draw.rectangle([1, 1, w - 2, h - 2], outline=(148, 163, 184, 255), width=2)
    return canvas.convert("RGB")


# ---------------------------------------------------------------------------
# 三、全套资产批生成接口（皮肤 PNG + 16 帧 3D 序列 + 预览 GIF）
# ---------------------------------------------------------------------------

def generate_aim3000_assets(asset_dir: str | Path) -> dict[str, Any]:
    """离线生成医药级 GMP-3000 全套皮肤 PNG 与 16 帧写实 3D CAD 序列，返回路径字典。"""
    out = Path(asset_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    frames_dir = out / "stage_3d_frames"
    frames_dir.mkdir(parents=True, exist_ok=True)

    files: dict[str, Any] = {}

    def _save(name: str, img: Image.Image) -> str:
        p = out / f"{name}.png"
        img.save(p, "PNG", optimize=True)
        files[name] = str(p)
        return str(p)

    # 1. 顶栏与主屏各卡片底图（精确 1:1 匹配 W10–W13 像素坐标）
    _save("topbar_bg", render_topbar_bg(1920, 88))
    _save("card_w10_params", render_white_card(420, 322, accent_hex="#0A66C2"))
    _save("card_w10_recipes", render_white_card(420, 260, accent_hex="#0284C7"))
    _save("card_w10_defects", render_white_card(420, 262, accent_hex="#EA580C"))
    _save("card_w10_stage", render_white_card(912, 654, accent_hex="#0A66C2", header_h=42))
    _save("card_w10_js", render_white_card(912, 204, accent_hex="#0284C7", header_h=34))
    _save("card_w10_kpi", render_white_card(252, 148, accent_hex="#16A34A", header_h=34))
    _save("card_w10_kpi_blue", render_white_card(252, 148, accent_hex="#0A66C2", header_h=34))
    _save("card_w10_meter", render_white_card(252, 280, accent_hex="#0A66C2", header_h=34))
    _save("card_w10_bar", render_white_card(252, 280, accent_hex="#DC2626", header_h=34))
    _save("card_w10_trend", render_white_card(520, 228, accent_hex="#0A66C2", header_h=34))
    _save("card_w10_alarm", render_white_card(520, 174, accent_hex="#DC2626", header_h=34))

    # 子页面大卡片底图 (W11 / W12 / W13)
    _save("card_w11_left", render_white_card(1162, 872, accent_hex="#0A66C2", header_h=44))
    _save("card_w11_right", render_white_card(704, 872, accent_hex="#0284C7", header_h=44))
    _save("card_w12_half", render_white_card(1884, 428, accent_hex="#0A66C2", header_h=42))
    _save("card_w13_half", render_white_card(932, 872, accent_hex="#0A66C2", header_h=44))

    # 2. 深蓝内嵌式 LCD 数值槽（精确匹配各数字控件尺寸）
    _save("lcd_param", render_lcd_bezel(228, 44, glow_hex="#38BDF8"))
    _save("lcd_defect", render_lcd_bezel(184, 44, glow_hex="#FB923C"))
    _save("lcd_kpi_big", render_lcd_bezel(224, 62, glow_hex="#34D399"))
    _save("lcd_kpi_blue", render_lcd_bezel(224, 62, glow_hex="#60A5FA"))
    _save("lcd_small", render_lcd_bezel(180, 40, glow_hex="#38BDF8"))
    _save("lcd_clock", render_lcd_bezel(380, 56, outer_bg="#F5F8FB", glow_hex="#7DD3FC", radius=10))
    _save("lcd_setpoint", render_lcd_bezel(240, 48, glow_hex="#38BDF8"))

    # 3. 顶栏状态与控制胶囊双态皮肤
    _save("pill_run_off", render_pill_button(300, 56, outer_bg="#F5F8FB", top_hex="#334155", bot_hex="#1E293B", border_hex="#475569", highlight_hex="#94A3B8", dot_hex="#F59E0B"))
    _save("pill_run_on", render_pill_button(300, 56, outer_bg="#F5F8FB", top_hex="#0F2942", bot_hex="#0A192F", border_hex="#10B981", highlight_hex="#34D399", dot_hex="#22C55E"))
    _save("pill_lang_zh", render_pill_button(144, 56, outer_bg="#F5F8FB", top_hex="#0A66C2", bot_hex="#084C91", border_hex="#06396E", highlight_hex="#7DD3FC"))
    _save("pill_lang_en", render_pill_button(144, 56, outer_bg="#F5F8FB", top_hex="#0D9488", bot_hex="#0F766E", border_hex="#115E59", highlight_hex="#5EEAD4"))
    _save("pill_estop_off", render_pill_button(142, 56, outer_bg="#F5F8FB", top_hex="#475569", bot_hex="#334155", border_hex="#1E293B", highlight_hex="#CBD5E1"))
    _save("pill_estop_on", render_pill_button(142, 56, outer_bg="#F5F8FB", top_hex="#DC2626", bot_hex="#991B1B", border_hex="#7F1D1D", highlight_hex="#FCA5A5"))

    # 4. 首页配方行按钮 + 底部 5 键导航皮肤
    _save("recipe_row_idle", render_recipe_row_btn(388, 46, active=False))
    _save("recipe_row_active", render_recipe_row_btn(388, 46, active=True))
    _save("pill_badge_sm", render_badge_pill_sm(138, 28))
    _save("dock_active", render_pill_button(360, 68, outer_bg="#EDF2F7", top_hex="#0B63B8", bot_hex="#074280", border_hex="#052E5B", highlight_hex="#93C5FD"))
    _save("dock_idle", render_pill_button(360, 68, outer_bg="#EDF2F7", top_hex="#1E293B", bot_hex="#0F172A", border_hex="#334155", highlight_hex="#64748B"))
    _save("dock_inject_off", render_pill_button(360, 68, outer_bg="#EDF2F7", top_hex="#EA580C", bot_hex="#C2410C", border_hex="#9A3412", highlight_hex="#FDBA74"))
    _save("dock_inject_on", render_pill_button(360, 68, outer_bg="#EDF2F7", top_hex="#DC2626", bot_hex="#991B1B", border_hex="#7F1D1D", highlight_hex="#FCA5A5"))
    _save("btn_action_sm", render_pill_button(200, 48, outer_bg="#FFFFFF", top_hex="#0A66C2", bot_hex="#084C91", border_hex="#06396E", highlight_hex="#7DD3FC"))
    _save("btn_fault_sm", render_pill_button(200, 48, outer_bg="#FFFFFF", top_hex="#DC2626", bot_hex="#991B1B", border_hex="#7F1D1D", highlight_hex="#FCA5A5"))

    # 5. 16 帧写实 3D CAD 拉丝不锈钢医药级 GMP-3000 工艺舱序列帧
    stage_frames: list[str] = []
    pil_frames: list[Image.Image] = []
    for idx in range(16):
        fr = render_aim3000_3d_stage_frame(idx, w=880, h=584, total_normal_frames=12)
        fp = frames_dir / f"aim3000_3d_f{idx:02d}.png"
        fr.save(fp, "PNG", optimize=True)
        stage_frames.append(str(fp))
        pil_frames.append(fr)

    # 同步导出 1 份预览 GIF（可用于对比验证/文档留档，帧率 10 FPS）
    gif_path = out / "aim3000_3d_preview.gif"
    pil_frames[0].save(
        gif_path,
        save_all=True,
        append_images=pil_frames[1:],
        duration=110,
        loop=0,
        optimize=True,
    )
    # 6. 11 帧 2x 超采样深蓝圆形速度仪表盘序列 (100..600 BPM, 步进 50 BPM)
    gauge_dir = out / "gauge_frames"
    gauge_dir.mkdir(parents=True, exist_ok=True)
    gauge_frames: list[str] = []
    for gi in range(11):
        bpm_v = 100 + gi * 50
        gp = gauge_dir / f"gauge_{bpm_v}.png"
        render_speed_gauge_frame(bpm_v, w=216, h=174).save(gp, "PNG", optimize=True)
        gauge_frames.append(str(gp))
    files["gauge_frames"] = gauge_frames
    files["stage_3d_frames"] = stage_frames
    files["stage_3d_gif"] = str(gif_path)
    files["stage_frame_count"] = len(stage_frames)
    return files
