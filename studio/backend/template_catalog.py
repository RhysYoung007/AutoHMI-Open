# -*- coding: utf-8 -*-
"""12 套 6 页标准工业设备模板体系（五区黄金分区 + 威纶通主题蓝 + 高对比方案）。"""
from __future__ import annotations

import copy
from typing import Any

from .ir_schema import DEFAULT_SYSTEM_WINDOWS, compute_anchor, make_empty_ir, normalize_ir

# 4 套高对比主题配色
THEMES: dict[str, dict[str, str]] = {
    "weintek_blue": {
        "name": "威纶通蓝（浅色工业）",
        "bg": "#F3F6FA",
        "header_bg": "#005BAC",
        "header_fg": "#FFFFFF",
        "card_bg": "#FFFFFF",
        "card_border": "#DCE3EC",
        "nav_bg": "#EBF4FF",
        "nav_active_bg": "#005BAC",
        "nav_active_fg": "#FFFFFF",
        "nav_fg": "#0F172A",
        "text_fg": "#0F172A",
        "muted_fg": "#475569",
        "value_bg": "#F1F5F9",
        "value_fg": "#005BAC",
        "accent": "#0A74DA",
        "ok": "#16A34A",
        "danger": "#DC2626",
    },
    "cool_teal": {
        "name": "冷灰青绿",
        "bg": "#F2F7F6",
        "header_bg": "#0F766E",
        "header_fg": "#FFFFFF",
        "card_bg": "#FFFFFF",
        "card_border": "#CBD5E1",
        "nav_bg": "#E6F4F1",
        "nav_active_bg": "#0F766E",
        "nav_active_fg": "#FFFFFF",
        "nav_fg": "#0F172A",
        "text_fg": "#0F172A",
        "muted_fg": "#475569",
        "value_bg": "#ECFEFF",
        "value_fg": "#0F766E",
        "accent": "#0D9488",
        "ok": "#16A34A",
        "danger": "#DC2626",
    },
    "dark_screen": {
        "name": "深色大屏",
        "bg": "#0F172A",
        "header_bg": "#003B73",
        "header_fg": "#FFFFFF",
        "card_bg": "#1E293B",
        "card_border": "#334155",
        "nav_bg": "#1E293B",
        "nav_active_bg": "#0A74DA",
        "nav_active_fg": "#FFFFFF",
        "nav_fg": "#E2E8F0",
        "text_fg": "#F8FAFC",
        "muted_fg": "#94A3B8",
        "value_bg": "#0B1120",
        "value_fg": "#38BDF8",
        "accent": "#38BDF8",
        "ok": "#22C55E",
        "danger": "#EF4444",
    },
    "high_contrast": {
        "name": "高对比强光",
        "bg": "#FFFFFF",
        "header_bg": "#000000",
        "header_fg": "#FFFFFF",
        "card_bg": "#FFFFFF",
        "card_border": "#000000",
        "nav_bg": "#E2E8F0",
        "nav_active_bg": "#005BAC",
        "nav_active_fg": "#FFFFFF",
        "nav_fg": "#000000",
        "text_fg": "#000000",
        "muted_fg": "#1E293B",
        "value_bg": "#FEF9C3",
        "value_fg": "#000000",
        "accent": "#005BAC",
        "ok": "#15803D",
        "danger": "#B91C1C",
    },
}

# 12 套标准工业设备整套模板（6 套对应本机 demo 行业 + 6 套常用非标设备）
DEVICE_TEMPLATES: list[dict[str, Any]] = [
    {"id": "tpl_lithium_coater", "name": "锂电涂布机", "industry": "锂电", "pages": 6, "summary": "放卷/涂布/烘箱温区/收卷双列监控", "source_demo": True, "kpi_labels": ("烘箱温度", "涂布速度", "张力设定", "当前产量")},
    {"id": "tpl_lithium_winder", "name": "锂电卷绕机", "industry": "锂电", "pages": 6, "summary": "极片纠偏/卷绕张力/切刀计数监控", "source_demo": True, "kpi_labels": ("卷绕速度", "极片张力", "隔膜压力", "良率统计")},
    {"id": "tpl_semi_cmp", "name": "半导体研磨抛光机", "industry": "半导体", "pages": 6, "summary": "抛光盘转速/下压力/研磨液流量监控", "source_demo": True, "kpi_labels": ("盘面转速", "抛光压力", "研磨流量", "批次计数")},
    {"id": "tpl_pv_compressor", "name": "光伏空压机", "industry": "光伏", "pages": 6, "summary": "排气压力/油温/电机电流/能耗曲线", "source_demo": True, "kpi_labels": ("排气压力", "主机油温", "负载电流", "累计节能")},
    {"id": "tpl_3c_assembler", "name": "3C 全自动组装机", "industry": "3C电子", "pages": 6, "summary": "多轴伺服/视觉检测/UPH节拍监控", "source_demo": True, "kpi_labels": ("实时UPH", "视觉良率", "节拍周期", "当日产量")},
    {"id": "tpl_pack_sealer", "name": "包装封膜机", "industry": "包装", "pages": 6, "summary": "热封温度/膜卷张力/输送节拍控制", "source_demo": True, "kpi_labels": ("封刀温度", "输送速度", "膜卷张力", "包装计数")},
    {"id": "tpl_stamping_press", "name": "高速冲压机", "industry": "机加工", "pages": 6, "summary": "冲次频率/模高调节/吨位保护监控", "source_demo": False, "kpi_labels": ("冲压频率", "峰值吨位", "润滑油温", "冲次计数")},
    {"id": "tpl_injection_mold", "name": "精密注塑机", "industry": "塑胶", "pages": 6, "summary": "料筒多段温控/射出压力/周期统计", "source_demo": False, "kpi_labels": ("料筒温度", "射出压力", "保压时间", "模次产量")},
    {"id": "tpl_coil_winder", "name": "全自动绕线机", "industry": "电机", "pages": 6, "summary": "主轴转速/排线节距/匝数精密监控", "source_demo": False, "kpi_labels": ("主轴转速", "当前匝数", "线张力", "合格数量")},
    {"id": "tpl_laser_welder", "name": "激光焊接站", "industry": "焊接", "pages": 6, "summary": "激光功率/保护气流量/冷却水温监控", "source_demo": False, "kpi_labels": ("激光功率", "保护流量", "冷水温度", "焊点计数")},
    {"id": "tpl_dispenser", "name": "精密点胶机", "industry": "电子", "pages": 6, "summary": "出胶气压/阀体温度/轨迹节拍监控", "source_demo": False, "kpi_labels": ("出胶气压", "阀体温度", "点胶周期", "涂胶产量")},
    {"id": "tpl_temp_oven", "name": "恒温烘箱", "industry": "热处理", "pages": 6, "summary": "PID双温区曲线/超温联锁/定时烘焙", "source_demo": False, "kpi_labels": ("主区温度", "副区温度", "目标设定", "剩余时长")},
]

SIX_PAGES: tuple[tuple[int, str], ...] = (
    (10, "运行总览"),
    (11, "手动操作"),
    (12, "参数设置"),
    (13, "报警记录"),
    (14, "IO 监控"),
    (15, "设备维护"),
)


def list_device_templates() -> dict[str, Any]:
    enriched = []
    for t in DEVICE_TEMPLATES:
        item = dict(t)
        item["popup_pages"] = 1
        item["page_label"] = f"{t['pages']} 主页 + 1 弹窗"
        enriched.append(item)
    return {
        "count": len(enriched),
        "themes": [{"id": k, "name": v["name"], "bg": v["bg"], "header_bg": v["header_bg"]} for k, v in THEMES.items()],
        "templates": enriched,
    }


def generate_template_ir(
    template_id: str,
    *,
    project_name: str | None = None,
    width: int = 1024,
    height: int = 600,
    nav_layout: str = "left",      # left | bottom | top
    theme_id: str = "weintek_blue",
    style: str = "industrial_card", # flat | industrial_card | minimal
    model_id: int | None = None,
    series: str | None = None,
    container_ext: str = ".cmtp",
) -> dict[str, Any]:
    """按五区黄金分区动态生成完整 6 页普通 + 5 只读系统 + 1 示例弹窗标准工业 HMI IR。"""
    tpl = next((t for t in DEVICE_TEMPLATES if t["id"] == template_id), DEVICE_TEMPLATES[0])
    theme = THEMES.get(theme_id, THEMES["weintek_blue"])
    title = (project_name or tpl["name"]).strip() or tpl["name"]
    w, h = max(480, int(width)), max(272, int(height))

    ir = make_empty_ir(
        title=title,
        brand="weintek_ebpro",
        width=w,
        height=h,
        theme=theme_id,
        startup_window=10,
    )
    ir["project"]["id"] = f"{tpl['id']}_{w}x{h}"
    ir["project"]["file_ext"] = container_ext if container_ext in (".cmtp", ".emtp") else ".cmtp"
    if model_id is not None:
        ir["project"]["model_id"] = int(model_id)
    if series:
        ir["project"]["series"] = str(series)
    ir["project"]["container_ext"] = str(container_ext or ".cmtp")

    header_h = 48 if h >= 480 else 38
    nav_w = 152 if nav_layout == "left" and w >= 800 else 120
    nav_h = 54 if nav_layout in ("bottom", "top") else 0

    if nav_layout == "left":
        content_x1, content_y1 = nav_w + 14, header_h + 12
        content_x2, content_y2 = w - 14, h - 14
    elif nav_layout == "top":
        content_x1, content_y1 = 14, header_h + nav_h + 10
        content_x2, content_y2 = w - 14, h - 14
    else:  # bottom
        content_x1, content_y1 = 14, header_h + 12
        content_x2, content_y2 = w - 14, h - nav_h - 10

    cw = max(200, content_x2 - content_x1)
    ch = max(160, content_y2 - content_y1)
    corner = 6 if style == "industrial_card" else (0 if style == "minimal" else 3)

    def _add_shell(widgets: list[dict[str, Any]], win_id: int, win_title: str) -> None:
        # 顶部深蓝威纶通高对比状态标题栏（杜绝浅灰底白字）
        widgets.append(
            {
                "id": f"hdr_bg_{win_id}",
                "kind": "rectangle",
                "rect": [0, 0, w - 1, header_h],
                "anchor": compute_anchor([0, 0, w - 1, header_h], w, h, "rectangle"),
                "z_index": 1,
                "props": {"fill_color": theme["header_bg"], "border_color": theme["header_bg"], "corner_radius": 0},
            }
        )
        widgets.append(
            {
                "id": f"hdr_title_{win_id}",
                "kind": "text",
                "rect": [16, 6, min(w - 180, 620), header_h - 6],
                "anchor": compute_anchor([16, 6, min(w - 180, 620), header_h - 6], w, h, "text"),
                "z_index": 2,
                "props": {"text": f"{title} · {win_title}", "font_size": 18 if h >= 480 else 14, "text_color": theme["header_fg"], "bold": True},
            }
        )
        # 导航区（统一尺寸 ≥ 44×44）
        if nav_layout == "left":
            btn_h = max(44, min(64, (h - header_h - 48) // 6))
            gap = 8
            for idx, (tid, tlabel) in enumerate(SIX_PAGES):
                y1 = header_h + 14 + idx * (btn_h + gap)
                y2 = min(h - 8, y1 + btn_h)
                rect = [10, y1, nav_w - 6, y2]
                active = tid == win_id
                widgets.append(
                    {
                        "id": f"nav_{win_id}_{tid}",
                        "kind": "navigation",
                        "rect": rect,
                        "anchor": compute_anchor(rect, w, h, "navigation"),
                        "z_index": 80 + idx,
                        "props": {
                            "target_window": tid,
                            "label": tlabel,
                            "bg_color": theme["nav_active_bg"] if active else theme["card_bg"],
                            "text_color": theme["nav_active_fg"] if active else theme["nav_fg"],
                            "font_size": 14 if h >= 480 else 12,
                        },
                    }
                )
        else:
            ny1 = (header_h + 6) if nav_layout == "top" else (h - nav_h + 4)
            ny2 = ny1 + 46
            gap = 8
            bw = max(44, (w - 28 - gap * 5) // 6)
            for idx, (tid, tlabel) in enumerate(SIX_PAGES):
                x1 = 14 + idx * (bw + gap)
                x2 = min(w - 14, x1 + bw)
                rect = [x1, ny1, x2, ny2]
                active = tid == win_id
                widgets.append(
                    {
                        "id": f"nav_{win_id}_{tid}",
                        "kind": "navigation",
                        "rect": rect,
                        "anchor": compute_anchor(rect, w, h, "navigation"),
                        "z_index": 80 + idx,
                        "props": {
                            "target_window": tid,
                            "label": tlabel,
                            "bg_color": theme["nav_active_bg"] if active else theme["card_bg"],
                            "text_color": theme["nav_active_fg"] if active else theme["nav_fg"],
                            "font_size": 13,
                        },
                    }
                )

    windows: list[dict[str, Any]] = []
    kpis = tpl["kpi_labels"]

    for win_id, win_title in SIX_PAGES:
        widgets: list[dict[str, Any]] = []
        _add_shell(widgets, win_id, win_title)

        if win_id == 10:
            # 双列对称趋势 / KPI 卡片网格（严格满足右边距 >= 12px）
            gap = 12
            col_w = (cw - gap) // 2
            top_h = int(ch * 0.54)
            for col in range(2):
                cx1 = content_x1 + col * (col_w + gap)
                cx2 = cx1 + col_w
                # 卡片底框
                crect = [cx1, content_y1, cx2, content_y1 + top_h]
                widgets.append(
                    {
                        "id": f"kpi_card_{col}",
                        "kind": "trend_card",
                        "rect": crect,
                        "anchor": compute_anchor(crect, w, h, "trend_card"),
                        "z_index": 10 + col,
                        "address": f"LW{100 + col * 2}",
                        "props": {
                            "title": f"{kpis[col]}",
                            "bg_color": theme["card_bg"],
                            "border_color": theme["card_border"],
                            "text_color": theme["text_fg"],
                            "value_bg": theme["value_bg"],
                            "value_fg": theme["value_fg"],
                            "corner_radius": corner,
                        },
                    }
                )
            # 底部双列控制 + 状态卡片
            by1 = content_y1 + top_h + 12
            bh = max(48, min(72, (content_y2 - by1 - 12) // 2))
            for col in range(2):
                bx1 = content_x1 + col * (col_w + gap)
                bx2 = bx1 + col_w
                srect = [bx1, by1, bx2, by1 + bh]
                widgets.append(
                    {
                        "id": f"ov_btn_{col}",
                        "kind": "bit_switch",
                        "rect": srect,
                        "anchor": compute_anchor(srect, w, h, "bit_switch"),
                        "z_index": 20 + col,
                        "address": f"LB{100 + col}",
                        "props": {
                            "off_text": "自动运行" if col == 0 else "急停复位",
                            "on_text": "运行中" if col == 0 else "已复位",
                            "off_color": theme["ok"] if col == 0 else theme["accent"],
                            "on_color": theme["danger"] if col == 0 else theme["ok"],
                            "text_color": "#FFFFFF",
                            "font_size": 16,
                        },
                    }
                )
                lrect = [bx1, by1 + bh + 10, bx2, min(content_y2 - 2, by1 + bh * 2 + 10)]
                widgets.append(
                    {
                        "id": f"ov_num_{col}",
                        "kind": "numeric_display",
                        "rect": lrect,
                        "anchor": compute_anchor(lrect, w, h, "numeric_display"),
                        "z_index": 24 + col,
                        "address": f"LW{104 + col * 2}",
                        "props": {
                            "int_digits": 4,
                            "frac_digits": 1,
                            "font_size": 20,
                            "bg_color": theme["value_bg"],
                            "text_color": theme["value_fg"],
                        },
                    }
                )

        elif win_id == 11:
            # 手动操作：双列对称按钮
            gap = 14
            col_w = (cw - gap) // 2
            btn_h = max(46, min(64, (ch - 36) // 4))
            labels = ("主轴启停", "上料气缸", "下料气缸", "传送带", "吹气阀", "冷却水泵")
            for idx, lbl in enumerate(labels):
                c = idx % 2
                r = idx // 2
                x1 = content_x1 + c * (col_w + gap)
                y1 = content_y1 + r * (btn_h + 14)
                rect = [x1, y1, x1 + col_w, min(content_y2 - 2, y1 + btn_h)]
                widgets.append(
                    {
                        "id": f"man_btn_{idx}",
                        "kind": "bit_switch",
                        "rect": rect,
                        "anchor": compute_anchor(rect, w, h, "bit_switch"),
                        "z_index": 15 + idx,
                        "address": f"LB{110 + idx}",
                        "props": {
                            "off_text": f"{lbl} · 开启",
                            "on_text": f"{lbl} · 停止",
                            "off_color": theme["accent"],
                            "on_color": theme["danger"],
                            "text_color": "#FFFFFF",
                            "font_size": 15,
                        },
                    }
                )

        elif win_id == 12:
            # 参数设置：双列标签 + 数值输入
            row_h = max(44, min(56, (ch - 36) // 4))
            for idx, lbl in enumerate(kpis):
                y1 = content_y1 + idx * (row_h + 14)
                lrect = [content_x1, y1, content_x1 + int(cw * 0.42), y1 + row_h]
                irect = [content_x1 + int(cw * 0.45), y1, content_x2 - 12, y1 + row_h]
                widgets.append(
                    {
                        "id": f"param_lbl_{idx}",
                        "kind": "text",
                        "rect": lrect,
                        "anchor": compute_anchor(lrect, w, h, "text"),
                        "z_index": 15 + idx * 2,
                        "props": {"text": f"{lbl}设定", "font_size": 16, "text_color": theme["text_fg"], "bold": True},
                    }
                )
                widgets.append(
                    {
                        "id": f"param_in_{idx}",
                        "kind": "numeric_input",
                        "rect": irect,
                        "anchor": compute_anchor(irect, w, h, "numeric_input"),
                        "z_index": 16 + idx * 2,
                        "address": f"LW{120 + idx * 2}",
                        "props": {
                            "int_digits": 4,
                            "frac_digits": 1,
                            "font_size": 18,
                            "bg_color": theme["card_bg"],
                            "text_color": theme["text_fg"],
                        },
                    }
                )

        elif win_id == 13:
            # 报警记录
            arect = [content_x1, content_y1, content_x2 - 4, content_y2 - 4]
            widgets.append(
                {
                    "id": "alm_table",
                    "kind": "alarm_display",
                    "rect": arect,
                    "anchor": compute_anchor(arect, w, h, "alarm_display"),
                    "z_index": 15,
                    "props": {
                        "bg_color": theme["card_bg"],
                        "header_bg_color": theme["header_bg"],
                        "text_color": theme["text_fg"],
                        "grid_color": theme["card_border"],
                        "message_chars": 50,
                    },
                }
            )

        elif win_id == 14:
            # IO 监控：双列指示灯矩阵
            gap = 12
            col_w = (cw - gap) // 2
            lh = max(44, min(52, (ch - 36) // 4))
            for idx in range(8):
                c = idx % 2
                r = idx // 2
                x1 = content_x1 + c * (col_w + gap)
                y1 = content_y1 + r * (lh + 12)
                rect = [x1, y1, x1 + col_w, min(content_y2 - 2, y1 + lh)]
                is_in = idx < 4
                widgets.append(
                    {
                        "id": f"io_lamp_{idx}",
                        "kind": "bit_lamp",
                        "rect": rect,
                        "anchor": compute_anchor(rect, w, h, "bit_lamp"),
                        "z_index": 15 + idx,
                        "address": f"LB{140 + idx}",
                        "props": {
                            "off_text": f"{'X' if is_in else 'Y'}0{idx % 4} · OFF",
                            "on_text": f"{'X' if is_in else 'Y'}0{idx % 4} · ON",
                            "off_color": "#475569",
                            "on_color": theme["ok"],
                            "text_color": "#FFFFFF",
                            "font_size": 14,
                        },
                    }
                )

        else:  # 15 设备维护
            gap = 12
            col_w = (cw - gap) // 2
            wrect = [content_x1, content_y1, content_x1 + col_w, content_y1 + 56]
            widgets.append(
                {
                    "id": "maint_reset",
                    "kind": "word_set",
                    "rect": wrect,
                    "anchor": compute_anchor(wrect, w, h, "word_set"),
                    "z_index": 15,
                    "address": "LW160",
                    "props": {
                        "label": "保养计时清零",
                        "value": 0,
                        "bg_color": theme["accent"],
                        "text_color": "#FFFFFF",
                        "font_size": 16,
                    },
                }
            )
            nrect = [content_x1 + col_w + gap, content_y1, content_x2 - 4, content_y1 + 56]
            widgets.append(
                {
                    "id": "maint_hours",
                    "kind": "numeric_display",
                    "rect": nrect,
                    "anchor": compute_anchor(nrect, w, h, "numeric_display"),
                    "z_index": 16,
                    "address": "LW162",
                    "props": {
                        "int_digits": 5,
                        "frac_digits": 0,
                        "bg_color": theme["value_bg"],
                        "text_color": theme["value_fg"],
                        "font_size": 20,
                    },
                }
            )

        windows.append(
            {
                "id": win_id,
                "title": win_title,
                "window_group": "normal",
                "readonly": False,
                "width": w,
                "height": h,
                "background": theme["bg"],
                "widgets": widgets,
            }
        )

    # 添加 1 个标准示例弹窗窗口（40 - 参数确认弹窗，420×260，严格落在 10~49 安全业务区，不撞 50 号键盘）
    pw, ph = min(420, w - 40), min(260, h - 40)
    px, py = max(0, (w - pw) // 2), max(0, (h - ph) // 2)
    popup_win = {
        "id": 40,
        "title": "参数确认弹窗",
        "window_group": "popup",
        "readonly": False,
        "width": pw,
        "height": ph,
        "start_x": px,
        "start_y": py,
        "underlay_windows": [],
        "open_macro": "",
        "close_macro": "",
        "background": theme["card_bg"],
        "widgets": [
            {
                "id": "pop_hdr",
                "kind": "rectangle",
                "rect": [0, 0, pw - 1, 44],
                "anchor": compute_anchor([0, 0, pw - 1, 44], pw, ph, "rectangle"),
                "z_index": 1,
                "props": {"fill_color": theme["header_bg"], "border_color": theme["header_bg"], "corner_radius": 0},
            },
            {
                "id": "pop_title",
                "kind": "text",
                "rect": [14, 8, pw - 14, 38],
                "anchor": compute_anchor([14, 8, pw - 14, 38], pw, ph, "text"),
                "z_index": 2,
                "props": {"text": "参数修改确认", "font_size": 16, "text_color": theme["header_fg"], "bold": True},
            },
            {
                "id": "pop_msg",
                "kind": "text",
                "rect": [20, 74, pw - 20, 128],
                "anchor": compute_anchor([20, 74, pw - 20, 128], pw, ph, "text"),
                "z_index": 3,
                "props": {"text": "确认写入当前工艺参数到 PLC？", "font_size": 15, "text_color": theme["text_fg"]},
            },
            {
                "id": "pop_ok",
                "kind": "bit_switch",
                "rect": [32, ph - 72, pw // 2 - 12, ph - 20],
                "anchor": compute_anchor([32, ph - 72, pw // 2 - 12, ph - 20], pw, ph, "bit_switch"),
                "z_index": 4,
                "address": "LB200",
                "props": {"off_text": "确认写入", "on_text": "已确认", "off_color": theme["ok"], "on_color": theme["accent"], "text_color": "#FFFFFF", "font_size": 15},
            },
            {
                "id": "pop_close",
                "kind": "navigation",
                "rect": [pw // 2 + 12, ph - 72, pw - 32, ph - 20],
                "anchor": compute_anchor([pw // 2 + 12, ph - 72, pw - 32, ph - 20], pw, ph, "navigation"),
                "z_index": 5,
                "props": {"target_window": 10, "label": "返回主屏", "bg_color": "#475569", "text_color": "#FFFFFF", "font_size": 15},
            },
        ],
    }

    ir["windows"] = copy.deepcopy(DEFAULT_SYSTEM_WINDOWS) + windows + [popup_win]
    # 预置示例多语言文本库、事件报警库与资料取样组（供 P4 子系统与切语演示）
    ir["subsystems"]["strings"] = [
        {"key": "nav_overview", "zh_CN": "运行总览", "en_US": "Overview", "extra": ""},
        {"key": "nav_manual", "zh_CN": "手动操作", "en_US": "Manual Control", "extra": ""},
        {"key": "nav_param", "zh_CN": "参数设置", "en_US": "Parameters", "extra": ""},
        {"key": "nav_alarm", "zh_CN": "报警记录", "en_US": "Alarm History", "extra": ""},
        {"key": "btn_auto_run", "zh_CN": "自动运行", "en_US": "Auto Start Operation", "extra": ""},
        {"key": "btn_estop_rst", "zh_CN": "急停复位", "en_US": "Emergency Reset", "extra": ""},
    ]
    ir["subsystems"]["alarms"] = [
        {"id": "alm_1", "address": "LB200", "level": "critical", "message": "烘箱超温急停", "color": "#DC2626", "ack_bit": "LB210"},
        {"id": "alm_2", "address": "LB201", "level": "warning", "message": "气压偏低预警", "color": "#D97706", "ack_bit": "LB211"},
    ]
    ir["subsystems"]["sampling"] = [
        {"id": "smp_1", "name": "主温压曲线", "trigger_mode": "periodic", "interval_ms": 1000, "channels": [{"tag_id": "t_pv", "address": "LW100", "unit": "℃"}, {"tag_id": "p_pv", "address": "LW102", "unit": "bar"}], "keep_days": 30}
    ]
    # 给总览页主按钮绑定文本库 String:// 以支持 L1/L2 一键切语
    for wid_item in ir["windows"]:
        if wid_item["id"] == 10:
            for wg in wid_item["widgets"]:
                if wg["id"] == "ov_btn_0":
                    wg["props"]["label_key"] = "String://btn_auto_run"
                elif wg["id"] == "ov_btn_1":
                    wg["props"]["label_key"] = "String://btn_estop_rst"
    return normalize_ir(ir)
