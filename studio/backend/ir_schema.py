# -*- coding: utf-8 -*-
"""Canonical HMI IR v1（studio.hmi_ir.v1）校验、默认填充与静态防呆体检。"""
from __future__ import annotations

import copy
from typing import Any

IR_SCHEMA = "studio.hmi_ir.v1"

WINDOW_GROUPS: tuple[str, ...] = ("system", "normal", "popup")

# 真实 44 个原厂系统窗口（严格对应 template_1024x600.cmtp 实测：7 + 19 + 18 = 44）
DEFAULT_SYSTEM_WINDOWS: list[dict[str, Any]] = [
    # 核心系统 (3~9, 7 个)
    {"id": 3, "title": "Monitor Mode", "window_group": "system", "sys_group": "core", "readonly": True, "background": "#E2E8F0", "widgets": []},
    {"id": 4, "title": "Common Window", "window_group": "system", "sys_group": "core", "readonly": True, "background": "#E2E8F0", "widgets": []},
    {"id": 5, "title": "Device Response", "window_group": "system", "sys_group": "core", "readonly": True, "background": "#E2E8F0", "widgets": []},
    {"id": 6, "title": "HMI Connection", "window_group": "system", "sys_group": "core", "readonly": True, "background": "#E2E8F0", "widgets": []},
    {"id": 7, "title": "Password Restriction", "window_group": "system", "sys_group": "core", "readonly": True, "background": "#E2E8F0", "widgets": []},
    {"id": 8, "title": "Storage Space Insufficient", "window_group": "system", "sys_group": "core", "readonly": True, "background": "#E2E8F0", "widgets": []},
    {"id": 9, "title": "Backup", "window_group": "system", "sys_group": "core", "readonly": True, "background": "#E2E8F0", "widgets": []},
    # 键盘窗口 (50~68, 19 个)
    {"id": 50, "title": "Keypad 1 - Integer", "window_group": "system", "sys_group": "keypad", "readonly": True, "background": "#F1F5F9", "widgets": []},
    {"id": 51, "title": "Keypad 2 - Integer", "window_group": "system", "sys_group": "keypad", "readonly": True, "background": "#F1F5F9", "widgets": []},
    {"id": 52, "title": "Keypad 3 - Integer", "window_group": "system", "sys_group": "keypad", "readonly": True, "background": "#F1F5F9", "widgets": []},
    {"id": 53, "title": "Keypad 4 - Integer", "window_group": "system", "sys_group": "keypad", "readonly": True, "background": "#F1F5F9", "widgets": []},
    {"id": 54, "title": "Keypad 5 - Integer", "window_group": "system", "sys_group": "keypad", "readonly": True, "background": "#F1F5F9", "widgets": []},
    {"id": 55, "title": "Keypad 6 - Integer", "window_group": "system", "sys_group": "keypad", "readonly": True, "background": "#F1F5F9", "widgets": []},
    {"id": 56, "title": "Keypad 7 - HEX", "window_group": "system", "sys_group": "keypad", "readonly": True, "background": "#F1F5F9", "widgets": []},
    {"id": 57, "title": "Keypad 8 - Floating", "window_group": "system", "sys_group": "keypad", "readonly": True, "background": "#F1F5F9", "widgets": []},
    {"id": 58, "title": "Keypad 9 - Numeric", "window_group": "system", "sys_group": "keypad", "readonly": True, "background": "#F1F5F9", "widgets": []},
    {"id": 59, "title": "Keypad 10 - Integer(translucent)", "window_group": "system", "sys_group": "keypad", "readonly": True, "background": "#F1F5F9", "widgets": []},
    {"id": 60, "title": "ASCII Middle", "window_group": "system", "sys_group": "keypad", "readonly": True, "background": "#F1F5F9", "widgets": []},
    {"id": 61, "title": "ASCII Small", "window_group": "system", "sys_group": "keypad", "readonly": True, "background": "#F1F5F9", "widgets": []},
    {"id": 62, "title": "ASCII Upper M", "window_group": "system", "sys_group": "keypad", "readonly": True, "background": "#F1F5F9", "widgets": []},
    {"id": 63, "title": "ASCII Lower M", "window_group": "system", "sys_group": "keypad", "readonly": True, "background": "#F1F5F9", "widgets": []},
    {"id": 64, "title": "ASCII Upper S", "window_group": "system", "sys_group": "keypad", "readonly": True, "background": "#F1F5F9", "widgets": []},
    {"id": 65, "title": "ASCII Lower S", "window_group": "system", "sys_group": "keypad", "readonly": True, "background": "#F1F5F9", "widgets": []},
    {"id": 66, "title": "ASCII Middle(translucent)", "window_group": "system", "sys_group": "keypad", "readonly": True, "background": "#F1F5F9", "widgets": []},
    {"id": 67, "title": "ASCII Upper M(translucent)", "window_group": "system", "sys_group": "keypad", "readonly": True, "background": "#F1F5F9", "widgets": []},
    {"id": 68, "title": "ASCII Lower M(translucent)", "window_group": "system", "sys_group": "keypad", "readonly": True, "background": "#F1F5F9", "widgets": []},
    # 权限与系统标准键盘 (70~90, 18 个)
    {"id": 70, "title": "Login & Logout", "window_group": "system", "sys_group": "auth_std", "readonly": True, "background": "#E2E8F0", "widgets": []},
    {"id": 71, "title": "Add account", "window_group": "system", "sys_group": "auth_std", "readonly": True, "background": "#E2E8F0", "widgets": []},
    {"id": 72, "title": "Delete account", "window_group": "system", "sys_group": "auth_std", "readonly": True, "background": "#E2E8F0", "widgets": []},
    {"id": 73, "title": "Set privilege", "window_group": "system", "sys_group": "auth_std", "readonly": True, "background": "#E2E8F0", "widgets": []},
    {"id": 74, "title": "Set password", "window_group": "system", "sys_group": "auth_std", "readonly": True, "background": "#E2E8F0", "widgets": []},
    {"id": 76, "title": "EasyAccess 2.0 Setting", "window_group": "system", "sys_group": "auth_std", "readonly": True, "background": "#E2E8F0", "widgets": []},
    {"id": 77, "title": "EasyAccess 2.0 Proxy Setting", "window_group": "system", "sys_group": "auth_std", "readonly": True, "background": "#E2E8F0", "widgets": []},
    {"id": 80, "title": "Screen Saver", "window_group": "system", "sys_group": "auth_std", "readonly": True, "background": "#0F172A", "widgets": []},
    {"id": 81, "title": "Warning Message", "window_group": "system", "sys_group": "auth_std", "readonly": True, "background": "#E2E8F0", "widgets": []},
    {"id": 82, "title": "Wechat Code", "window_group": "system", "sys_group": "auth_std", "readonly": True, "background": "#E2E8F0", "widgets": []},
    {"id": 83, "title": "System Standard ASCII", "window_group": "system", "sys_group": "auth_std", "readonly": True, "background": "#F1F5F9", "widgets": []},
    {"id": 84, "title": "System Standard ASCII Lower", "window_group": "system", "sys_group": "auth_std", "readonly": True, "background": "#F1F5F9", "widgets": []},
    {"id": 85, "title": "System Standard ASCII Upper", "window_group": "system", "sys_group": "auth_std", "readonly": True, "background": "#F1F5F9", "widgets": []},
    {"id": 86, "title": "System Standard NumPad", "window_group": "system", "sys_group": "auth_std", "readonly": True, "background": "#F1F5F9", "widgets": []},
    {"id": 87, "title": "System Flat ASCII", "window_group": "system", "sys_group": "auth_std", "readonly": True, "background": "#F1F5F9", "widgets": []},
    {"id": 88, "title": "System Flat ASCII Lower", "window_group": "system", "sys_group": "auth_std", "readonly": True, "background": "#F1F5F9", "widgets": []},
    {"id": 89, "title": "System Flat ASCII Upper", "window_group": "system", "sys_group": "auth_std", "readonly": True, "background": "#F1F5F9", "widgets": []},
    {"id": 90, "title": "System Flat NumPad", "window_group": "system", "sys_group": "auth_std", "readonly": True, "background": "#F1F5F9", "widgets": []},
]

# Stage 2.6（P6-1）：严格对齐 doc/09/01_控件注册表与按钮能力.json 的 7 大分类 × 35 种标准控件
WIDGET_CATALOG_7X35: list[dict[str, Any]] = [
    {"category": "图形与文本", "icon": "📐", "items": [
        {"kind": "rectangle", "label": "矩形/卡片", "w": 220, "h": 120},
        {"kind": "ellipse", "label": "椭圆/圆", "w": 110, "h": 110},
        {"kind": "line", "label": "分割线", "w": 240, "h": 8},
        {"kind": "text", "label": "静态文字", "w": 160, "h": 36},
    ]},
    {"category": "指示灯与开关", "icon": "🎛️", "items": [
        {"kind": "bit_lamp", "label": "位指示灯", "w": 96, "h": 44},
        {"kind": "word_lamp", "label": "字指示灯", "w": 110, "h": 44},
        {"kind": "toggle_switch", "label": "位开关（同址/读写分址）", "w": 128, "h": 48},
        {"kind": "set_bit", "label": "位设定按钮（写命令）", "w": 128, "h": 48},
        {"kind": "set_word", "label": "字设定按钮", "w": 128, "h": 48},
        {"kind": "multi_state_switch", "label": "多状态开关", "w": 140, "h": 48},
    ]},
    {"category": "数值与字符", "icon": "🔢", "items": [
        {"kind": "numeric_display", "label": "数值显示", "w": 130, "h": 44},
        {"kind": "numeric_input", "label": "数值输入", "w": 130, "h": 44},
        {"kind": "ascii_display", "label": "字符显示", "w": 170, "h": 42},
        {"kind": "ascii_input", "label": "字符输入", "w": 170, "h": 42},
    ]},
    {"category": "导航与系统快捷", "icon": "🧭", "items": [
        {"kind": "function_key", "label": "画面功能键", "w": 130, "h": 46},
        {"kind": "option_list", "label": "下拉选项", "w": 160, "h": 40},
        {"kind": "login_button", "label": "用户登录(W70)", "w": 130, "h": 44},
        {"kind": "language_switch_button", "label": "语言切换", "w": 120, "h": 44},
    ]},
    {"category": "图表与量表", "icon": "📊", "items": [
        {"kind": "bar_graph", "label": "垂直棒图", "w": 72, "h": 170},
        {"kind": "bar_graph_h", "label": "水平棒图", "w": 220, "h": 48},
        {"kind": "meter_display", "label": "表盘仪表", "w": 160, "h": 160},
        {"kind": "slider", "label": "滑动推杆", "w": 220, "h": 46},
        {"kind": "pie_chart", "label": "饼图", "w": 160, "h": 160},
        {"kind": "trend_display", "label": "实时趋势图", "w": 360, "h": 180},
    ]},
    {"category": "报警 / 资料 / 配方", "icon": "🚨", "items": [
        {"kind": "alarm_display", "label": "实时报警显示", "w": 460, "h": 180},
        {"kind": "event_display", "label": "历史事件表", "w": 460, "h": 180},
        {"kind": "history_data_display", "label": "历史数据显示", "w": 460, "h": 180},
        {"kind": "recipe_view", "label": "配方检视", "w": 460, "h": 190},
        {"kind": "operation_log_view", "label": "操作记录检视", "w": 460, "h": 220},
    ]},
    {"category": "JS 脚本与多媒体", "icon": "🧩", "items": [
        {"kind": "js_object", "label": "JS 脚本元件", "w": 220, "h": 120},
        {"kind": "svg_artwork", "label": "原生 SVG 图片", "w": 140, "h": 120},
        {"kind": "picture_view", "label": "图片检视", "w": 160, "h": 120},
        {"kind": "pdf_reader", "label": "PDF 检视器", "w": 260, "h": 180},
        {"kind": "media_player", "label": "媒体播放器", "w": 260, "h": 160},
        {"kind": "video_in", "label": "视频监控", "w": 260, "h": 160},
    ]},
]

_REGISTRY_35_KINDS: tuple[str, ...] = tuple(
    item["kind"] for grp in WIDGET_CATALOG_7X35 for item in grp["items"]
)

# 兼容 P1~P5 旧 alias（bit_switch/word_set/navigation/trend_card/meter/picture）
LEGACY_ALIASES: tuple[str, ...] = (
    "bit_switch",
    "word_set",
    "navigation",
    "trend_card",
    "meter",
    "picture",
)

ALLOWED_KINDS: tuple[str, ...] = tuple(dict.fromkeys(_REGISTRY_35_KINDS + LEGACY_ALIASES))

INTERACTIVE_KINDS: frozenset[str] = frozenset(
    {
        "bit_switch",
        "toggle_switch",
        "set_bit",
        "word_set",
        "set_word",
        "multi_state_switch",
        "numeric_input",
        "ascii_input",
        "navigation",
        "function_key",
        "option_list",
        "login_button",
        "language_switch_button",
        "slider",
    }
)

ADDRESS_REQUIRED_KINDS: frozenset[str] = frozenset(
    {
        "numeric_display",
        "numeric_input",
        "ascii_display",
        "ascii_input",
        "word_set",
        "set_word",
        "bit_switch",
        "toggle_switch",
        "set_bit",
        "multi_state_switch",
        "bit_lamp",
        "word_lamp",
        "trend_card",
        "trend_display",
        "bar_graph",
        "bar_graph_h",
        "meter",
        "meter_display",
        "slider",
        "pie_chart",
    }
)

CONTAINER_KINDS: frozenset[str] = frozenset(
    {
        "rectangle",
        "ellipse",
        "line",
        "trend_card",
        "trend_display",
        "picture",
        "picture_view",
        "svg_artwork",
        "js_object",
        "pie_chart",
        "recipe_view",
        "operation_log_view",
        "event_display",
        "history_data_display",
        "alarm_display",
        "pdf_reader",
        "media_player",
        "video_in",
    }
)


def get_widget_registry() -> dict[str, Any]:
    """返回 7 大分类 × 35 种标准控件注册表与按钮能力字典。"""
    return {
        "category_count": len(WIDGET_CATALOG_7X35),
        "widget_count": len(_REGISTRY_35_KINDS),
        "categories": WIDGET_CATALOG_7X35,
        "legacy_aliases": list(LEGACY_ALIASES),
        "button_capabilities": {
            "function_key": {"modes": ["change_window", "prev_window", "popup", "close_window"], "tier": "T1"},
            "set_bit": {"modes": ["set_on", "set_off", "toggle", "momentary"], "tier": "T1"},
            "toggle_switch": {"modes": ["set_on", "set_off", "toggle", "momentary"], "tier": "T1"},
        },
    }


def compute_anchor(rect: list[int], width: int, height: int, kind: str) -> dict[str, Any]:
    """根据绝对像素矩形和画布尺寸计算比例锚点。"""
    w = max(1, int(width))
    h = max(1, int(height))
    x1, y1, x2, y2 = [int(v) for v in rect]
    is_interactive = kind in INTERACTIVE_KINDS
    return {
        "rx": round(x1 / w, 4),
        "ry": round(y1 / h, 4),
        "rw": round(max(1, x2 - x1) / w, 4),
        "rh": round(max(1, y2 - y1) / h, 4),
        "min_w": 44 if is_interactive else 16,
        "min_h": 44 if is_interactive else 16,
        "lock_aspect": False,
    }


def make_empty_ir(
    title: str = "新建 HMI 工程",
    *,
    brand: str = "weintek_ebpro",
    model: str = "cMT2108X2",
    width: int = 1024,
    height: int = 600,
    version_family: str = "6.10.02",
    theme: str = "industrial_dark",
    startup_window: int = 10,
) -> dict[str, Any]:
    """构造一份符合 studio.hmi_ir.v1 的空白工程 IR。"""
    return {
        "schema": IR_SCHEMA,
        "project": {
            "id": "proj_default",
            "title": title,
            "brand": brand,
            "model": model,
            "resolution": {"width": int(width), "height": int(height)},
            "version_family": version_family,
            "theme": theme,
            "startup_window": int(startup_window),
        },
        "devices": [
            {
                "id": "plc_1",
                "name": "Local HMI",
                "driver": "LOCAL_HMI",
                "protocol": "internal",
                "params": {},
            }
        ],
        "tags": [],
        "windows": [
            {
                "id": int(startup_window),
                "title": "主监控画面",
                "window_group": "normal",
                "readonly": False,
                "background": "#F3F6FA",
                "widgets": [],
            }
        ],
        "subsystems": {
            "strings": [],
            "sampling": [],
            "alarms": [],
            "recipes": [],
            "macros": [],
        },
        "extensions": {},
    }


def normalize_ir(raw: dict[str, Any]) -> dict[str, Any]:
    """补齐向后兼容默认字段（严禁破坏已有字段或 extensions）。"""
    if not isinstance(raw, dict):
        raise ValueError("IR 必须是 JSON 对象")
    ir = copy.deepcopy(raw)
    ir.setdefault("schema", IR_SCHEMA)
    if ir["schema"] != IR_SCHEMA:
        raise ValueError(f"不支持的 IR schema: {ir['schema']!r}，要求 {IR_SCHEMA!r}")

    proj = ir.setdefault("project", {})
    proj.setdefault("id", "proj_default")
    proj.setdefault("title", "未命名 HMI 工程")
    proj.setdefault("brand", "weintek_ebpro")
    proj.setdefault("model", "cMT2108X2")
    res = proj.setdefault("resolution", {})
    width = int(res.get("width") or 1024)
    height = int(res.get("height") or 600)
    proj["resolution"] = {"width": width, "height": height}
    proj.setdefault("version_family", "6.10.02")
    proj.setdefault("theme", "weintek_blue")
    proj.setdefault("startup_window", 10)
    settings = proj.setdefault("settings", {})
    settings.setdefault("startup_window", int(proj.get("startup_window", 10)))
    settings.setdefault("screensaver_min", 15)
    settings.setdefault("buzzer", True)
    settings.setdefault("protect_upload_lb9033", False)
    settings.setdefault("project_id_lw9046", "")
    settings.setdefault("password_levels", 6)

    devices = ir.setdefault("devices", [])
    if not devices:
        devices.append(
            {
                "id": "plc_1",
                "name": "Local HMI",
                "driver": "LOCAL_HMI",
                "protocol": "internal",
                "params": {},
            }
        )

    ir.setdefault("tags", [])
    # 懒加载 44 个系统窗口真实原生对象缓存与真实弹窗尺寸
    try:
        from .system_windows_loader import load_system_window_meta, load_system_window_widgets
    except Exception:
        load_system_window_widgets = None
        load_system_window_meta = None
    windows = ir.setdefault("windows", [])
    for win in windows:
        wid = int(win.get("id", 10))
        if "window_group" not in win or win["window_group"] not in WINDOW_GROUPS:
            win["window_group"] = "system" if (wid < 10 or wid >= 50) else "normal"
        win.setdefault("readonly", win["window_group"] == "system")
        win.setdefault("background", "#F3F6FA")
        win.setdefault("underlay_windows", [])
        win.setdefault("open_macro", "")
        win.setdefault("close_macro", "")
        if win["window_group"] == "system" and load_system_window_meta is not None:
            sys_meta = load_system_window_meta(wid)
            if sys_meta and wid not in (4, 80):
                sw = int(sys_meta.get("width") or width)
                sh = int(sys_meta.get("height") or height)
                win.setdefault("width", sw)
                win.setdefault("height", sh)
                if sw < width or sh < height:
                    win.setdefault("start_x", max(0, (width - sw) // 2))
                    win.setdefault("start_y", max(0, (height - sh) // 2))
        if win["window_group"] == "system" and not (win.get("widgets")) and load_system_window_widgets is not None:
            cached = load_system_window_widgets(wid)
            if cached:
                win["widgets"] = cached
        if win["window_group"] == "popup":
            pw = int(win.get("width") or 420)
            ph = int(win.get("height") or 260)
            win.setdefault("width", pw)
            win.setdefault("height", ph)
            win.setdefault("start_x", max(0, (width - pw) // 2))
            win.setdefault("start_y", max(0, (height - ph) // 2))
        else:
            win.setdefault("width", width)
            win.setdefault("height", height)
        widgets = win.setdefault("widgets", [])
        eff_w = int(win.get("width") or width)
        eff_h = int(win.get("height") or height)
        for idx, w in enumerate(widgets):
            kind = w.get("kind")
            if kind not in ALLOWED_KINDS:
                raise ValueError(f"窗口 {win.get('id')} 控件 {w.get('id')} 使用未知 kind: {kind!r}")
            rect = w.get("rect")
            if not isinstance(rect, list) or len(rect) != 4:
                raise ValueError(f"控件 {w.get('id')} 的 rect 必须是 4 元整数数组")
            w["rect"] = [int(round(v)) for v in rect]
            w.setdefault("z_index", 10 + idx)
            w.setdefault("props", {})
            if "anchor" not in w or not isinstance(w["anchor"], dict):
                w["anchor"] = compute_anchor(w["rect"], eff_w, eff_h, kind)
            else:
                default_a = compute_anchor(w["rect"], eff_w, eff_h, kind)
                for ak, av in default_a.items():
                    w["anchor"].setdefault(ak, av)

    sub = ir.setdefault("subsystems", {})
    for k in ("strings", "sampling", "alarms", "recipes", "macros"):
        sub.setdefault(k, [])
    ir.setdefault("extensions", {})
    return ir


DEFAULT_LANGUAGES: list[str] = ["zh_CN", "en_US", "ko_KR", "ja_JP"]
MAX_LANGUAGES = 24
NON_BUILTIN_FONT_LANGUAGES: set[str] = {
    "vi_VN", "th_TH", "ru_RU", "ar_SA", "he_IL", "uk_UA",
    "hi_IN", "fa_IR", "bg_BG", "el_GR", "pl_PL", "tr_TR",
    "ro_RO", "cs_CZ", "hu_HU", "sk_SK",
}


def resolve_project_languages(raw: dict[str, Any] | None = None, *, languages: list[str] | None = None) -> list[str]:
    """解析工程动态语种列表（1..24，默认 4 语种 zh_CN/en_US/ko_KR/ja_JP；超 24 硬报错）。"""
    cand: list[str] = []
    if languages is not None:
        cand = [str(x).strip() for x in languages if str(x).strip()]
    elif isinstance(raw, dict):
        sub = raw.get("subsystems") or {}
        proj = raw.get("project") or {}
        raw_list = sub.get("languages") or proj.get("languages")
        if isinstance(raw_list, list) and raw_list:
            cand = [str(x).strip() for x in raw_list if str(x).strip()]
        else:
            # 若 strings 条目已包含除默认 4 语种外的扩展列，则自动纳入
            seen_ext: list[str] = list(DEFAULT_LANGUAGES)
            for item in sub.get("strings") or []:
                if not isinstance(item, dict):
                    continue
                for k in item.keys():
                    if k not in ("key", "name", "description", "states", "extra") and k not in seen_ext:
                        seen_ext.append(str(k))
            cand = seen_ext
    if not cand:
        cand = list(DEFAULT_LANGUAGES)
    # 保序去重
    dedup: list[str] = []
    for lc in cand:
        if lc not in dedup:
            dedup.append(lc)
    if len(dedup) > MAX_LANGUAGES:
        raise ValueError(
            f"LANGUAGE_LIMIT_EXCEEDED: EBPro 最多支持 {MAX_LANGUAGES} 语种 (LW-9134 = 0..23)，当前传入 {len(dedup)} 语种"
        )
    return dedup


def get_lang_width_factor(lang: str) -> float:
    low = str(lang or "").lower()
    if low.startswith("zh"):
        return 1.0
    if low.startswith(("ko", "ja")):
        return 0.95
    if low.startswith(("th", "ar", "he", "hi", "fa")):
        return 0.72
    if low.startswith(("ru", "uk", "bg", "el", "vi")):
        return 0.68
    return 0.62


def detect_english_overflow(raw: dict[str, Any]) -> list[dict[str, Any]]:
    """估算英文译文（L2 en_US）是否超出绑定 String:// 控件的像素宽度（向后兼容入口）。"""
    return [x for x in detect_multilang_overflow(raw) if x.get("lang") == "en_US"]


def detect_multilang_overflow(raw: dict[str, Any], *, languages: list[str] | None = None) -> list[dict[str, Any]]:
    """动态估算 1~24 语种译文是否超出绑定 String:// 控件宽度（LW-9134 = 0..23）。"""
    ir = normalize_ir(raw)
    langs = resolve_project_languages(ir, languages=languages)
    str_map: dict[str, dict[str, str]] = {
        str(item.get("key") or ""): {lc: str(item.get(lc) or "") for lc in langs}
        for item in (ir.get("subsystems", {}).get("strings") or [])
    }
    overflows: list[dict[str, Any]] = []
    for win in ir["windows"]:
        if win.get("window_group") == "system":
            continue
        for w in win.get("widgets") or []:
            props = w.get("props") or {}
            lkey = str(props.get("label_key") or "").replace("String://", "").strip()
            if not lkey or lkey not in str_map:
                continue
            x1, _, x2, _ = w["rect"]
            bw = max(1, x2 - x1)
            fs = max(10, int(props.get("font_size", 15)))
            for lang in langs:
                fac = get_lang_width_factor(lang)
                txt = str_map[lkey].get(lang) or ""
                if not txt:
                    continue
                est_w = len(txt) * fs * fac + 16
                if est_w > bw:
                    overflows.append(
                        {
                            "window_id": int(win["id"]),
                            "widget_id": str(w["id"]),
                            "label_key": lkey,
                            "lang": lang,
                            "text": txt,
                            "en_text": txt if lang == "en_US" else "",
                            "font_size": fs,
                            "estimated_width": round(est_w, 1),
                            "box_width": bw,
                        }
                    )
    return overflows


def _rects_overlap(a: list[int], b: list[int]) -> bool:
    return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]


def audit_ir(raw: dict[str, Any]) -> dict[str, Any]:
    """对 Canonical HMI IR v1 执行静态防呆体检（AABB 重叠、越界、空地址、死跳转窗口号）。"""
    ir = normalize_ir(raw)
    width = int(ir["project"]["resolution"]["width"])
    height = int(ir["project"]["resolution"]["height"])
    window_ids = {int(w["id"]) for w in ir["windows"]}

    overlaps: list[dict[str, Any]] = []
    out_of_bounds: list[dict[str, Any]] = []
    empty_addresses: list[dict[str, Any]] = []
    dead_navigations: list[dict[str, Any]] = []
    small_touch_targets: list[dict[str, Any]] = []

    for win in ir["windows"]:
        if win.get("window_group") == "system":
            continue
        wid = int(win["id"])
        win_w = int(win.get("width") or width)
        win_h = int(win.get("height") or height)
        widgets = win.get("widgets") or []
        for w in widgets:
            x1, y1, x2, y2 = w["rect"]
            kind = w["kind"]
            cid = str(w.get("id"))
            # 1) 画布越界或无效矩形（弹窗按弹窗自身宽高校验）
            if x1 < 0 or y1 < 0 or x2 >= win_w or y2 >= win_h or x1 >= x2 or y1 >= y2:
                out_of_bounds.append(
                    {
                        "window_id": wid,
                        "widget_id": cid,
                        "kind": kind,
                        "rect": w["rect"],
                        "canvas": [win_w, win_h],
                    }
                )
            # 2) 空地址检测
            if kind in ADDRESS_REQUIRED_KINDS:
                addr = str(w.get("address") or "").strip()
                if not addr:
                    empty_addresses.append(
                        {"window_id": wid, "widget_id": cid, "kind": kind}
                    )
            # 3) 死跳转检测
            if kind == "navigation":
                target = w.get("props", {}).get("target_window")
                if target is None or int(target) not in window_ids:
                    dead_navigations.append(
                        {
                            "window_id": wid,
                            "widget_id": cid,
                            "target_window": target,
                            "available_windows": sorted(window_ids),
                        }
                    )
            # 4) 交互按钮最小防误触尺寸检查
            if kind in INTERACTIVE_KINDS:
                if (x2 - x1) < 44 or (y2 - y1) < 44:
                    small_touch_targets.append(
                        {
                            "window_id": wid,
                            "widget_id": cid,
                            "kind": kind,
                            "size": [x2 - x1, y2 - y1],
                        }
                    )

        # 5) AABB 重叠检测（跳过背景 rectangle 与 trend_card 容器）
        checkable = [w for w in widgets if w["kind"] not in CONTAINER_KINDS]
        for i in range(len(checkable)):
            for j in range(i + 1, len(checkable)):
                wa = checkable[i]
                wb = checkable[j]
                if _rects_overlap(wa["rect"], wb["rect"]):
                    overlaps.append(
                        {
                            "window_id": wid,
                            "a": str(wa.get("id")),
                            "b": str(wb.get("id")),
                            "rect_a": wa["rect"],
                            "rect_b": wb["rect"],
                        }
                    )

    # 6) 多 PLC 防撞车检测（重复 IP、重复站号、内部写入地址冲突）
    plc_conflicts: list[dict[str, Any]] = []
    seen_ips: dict[str, str] = {}
    seen_stations: dict[str, str] = {}
    for dev in ir.get("devices") or []:
        did = str(dev.get("id") or dev.get("name") or "plc")
        ip = str(dev.get("ip") or "").strip()
        port = str(dev.get("port") or "502").strip()
        station = dev.get("station_no")
        proto = str(dev.get("protocol") or dev.get("driver") or "").strip().lower()
        if ip:
            ip_key = f"{ip}:{port}"
            if ip_key in seen_ips:
                plc_conflicts.append(
                    {"kind": "duplicate_ip", "target": ip_key, "devices": [seen_ips[ip_key], did]}
                )
            else:
                seen_ips[ip_key] = did
        if station is not None and str(station) != "" and proto not in ("internal", "local_hmi"):
            st_key = f"{proto}#st{station}"
            if st_key in seen_stations:
                plc_conflicts.append(
                    {"kind": "duplicate_station", "target": st_key, "devices": [seen_stations[st_key], did]}
                )
            else:
                seen_stations[st_key] = did

    # 7) 跨窗口内部写入地址提示（仅记录同一窗口重复写入冲突，避免跨页共享启停按钮误报）
    for win in ir["windows"]:
        if win.get("window_group") == "system":
            continue
        write_owners: dict[str, str] = {}
        for w in win.get("widgets") or []:
            if w["kind"] in ("bit_switch", "numeric_input", "word_set"):
                addr = str(w.get("address") or "").strip().upper()
                if addr and addr in write_owners:
                    plc_conflicts.append(
                        {
                            "kind": "duplicate_write_addr_in_window",
                            "window_id": int(win["id"]),
                            "address": addr,
                            "widgets": [write_owners[addr], str(w.get("id"))],
                        }
                    )
                elif addr:
                    write_owners[addr] = str(w.get("id"))

    # 8) 报警文案超 12 汉字防截断告警
    alarm_truncation_warnings: list[dict[str, Any]] = []
    for alm in (ir.get("subsystems", {}).get("alarms") or []):
        msg = str(alm.get("message") or "")
        cn_count = sum(1 for ch in msg if "\u4e00" <= ch <= "\u9fff")
        if cn_count > 12:
            alarm_truncation_warnings.append(
                {"id": alm.get("id"), "message": msg, "cn_chars": cn_count}
            )

    en_overflows = detect_english_overflow(ir)

    # 9) P6.5-2 前置依赖防呆体检（趋势/历史依赖取样库，报警/事件依赖报警库）
    dependency_issues: list[dict[str, Any]] = []
    sampling_list = ir.get("subsystems", {}).get("sampling") or []
    alarms_list = ir.get("subsystems", {}).get("alarms") or []
    datalog_widgets: list[dict[str, Any]] = []
    alarm_widgets: list[dict[str, Any]] = []
    for win in ir["windows"]:
        if win.get("window_group") == "system":
            continue
        for w in win.get("widgets") or []:
            k = str(w.get("kind") or "")
            if k in ("trend_display", "trend_card", "history_data_display"):
                datalog_widgets.append({"window_id": int(win["id"]), "widget_id": str(w.get("id")), "kind": k, "address": str(w.get("address") or "")})
            if k in ("alarm_display", "event_display"):
                alarm_widgets.append({"window_id": int(win["id"]), "widget_id": str(w.get("id")), "kind": k, "address": str(w.get("address") or "")})

    if datalog_widgets and not sampling_list:
        dependency_issues.append(
            {
                "kind": "missing_datalog_dependency",
                "message": f"画布包含 {len(datalog_widgets)} 个趋势/历史控件，但工程资料取样库为空",
                "widgets": datalog_widgets,
            }
        )
    if alarm_widgets and not alarms_list:
        dependency_issues.append(
            {
                "kind": "missing_alarm_dependency",
                "message": f"画布包含 {len(alarm_widgets)} 个报警/事件控件，但工程报警库为空",
                "widgets": alarm_widgets,
            }
        )

    issue_count = (
        len(overlaps)
        + len(out_of_bounds)
        + len(empty_addresses)
        + len(dead_navigations)
        + len(plc_conflicts)
        + len(dependency_issues)
    )
    return {
        "ok": issue_count == 0,
        "issue_count": issue_count,
        "overlaps": overlaps,
        "out_of_bounds": out_of_bounds,
        "empty_addresses": empty_addresses,
        "dead_navigations": dead_navigations,
        "small_touch_targets": small_touch_targets,
        "plc_conflicts": plc_conflicts,
        "dependency_issues": dependency_issues,
        "alarm_truncation_warnings": alarm_truncation_warnings,
        "english_overflows": en_overflows,
    }
