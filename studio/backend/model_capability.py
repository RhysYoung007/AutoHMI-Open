# -*- coding: utf-8 -*-
"""114 机型能力矩阵规则引擎（V2-Phase3A，来源：EasyBuilder Pro 202508 手册附录 A/B/C/D）。

职责：
  - 按 model_id 或机型名查询梯队（T0/T1/T2/T3/T4/T5a/T5b/T5c）、工程体积上限（22.5/32/64 MB）与完整能力表；
  - 校验工程功能列表与目标运行端（hmi / cmt_viewer / pc_sim），输出阻断错误、预警与自动降级建议；
  - 拦截硬互斥（plc_web_browser 与 codesys）及 64-bit（int64/uint64/double）跨系列边界风险。
"""
from __future__ import annotations

import json
from functools import lru_cache
from typing import Any, Iterable

from .paths import ROOT

CAPABILITY_MATRIX_JSON = ROOT / "studio" / "backend" / "data" / "hmi_capability_matrix_202508.json"

FEATURE_ALIASES: dict[str, str] = {
    "js": "js_object",
    "js_element": "js_object",
    "js元件": "js_object",
    "action_trigger": "action_trigger",
    "动作触发": "action_trigger",
    "trigger_condition": "trigger_condition",
    "触发条件": "trigger_condition",
    "event_gantt": "event_gantt",
    "事件甘特图": "event_gantt",
    "plc_web_browser": "plc_web_browser",
    "plc网页浏览器": "plc_web_browser",
    "webview": "webview",
    "easyweb_2": "easyweb_2",
    "easyweb2": "easyweb_2",
    "sql": "sql_query",
    "sql_query": "sql_query",
    "db_server": "db_server",
    "database_server": "db_server",
    "opc_ua_server": "opc_ua_server",
    "opcua_server": "opc_ua_server",
    "codesys": "codesys",
    "pdf": "pdf_viewer",
    "pdf_viewer": "pdf_viewer",
    "media_player": "media_player",
    "vnc_viewer": "vnc_viewer",
    "file_browser": "file_browser",
    "picture_viewer": "picture_viewer",
    "touch_gesture": "touch_gesture",
    "触控手势": "touch_gesture",
    "vibration": "vibration",
    "震动提示": "vibration",
    "control_token": "control_token",
    "控制权": "control_token",
    "ldap": "ldap",
    "energy_demand": "energy_demand",
    "能源需量": "energy_demand",
    "email": "email",
    "ntp": "ntp",
    "mqtt": "mqtt",
    "mqtt_json_adv": "mqtt_json_adv",
    "string_table": "string_table",
    "operation_log": "operation_log",
    "recipes": "recipes",
    "cmt_viewer": "cmt_viewer",
    "64bit": "data_64bit",
    "64-bit": "data_64bit",
    "data_64bit": "data_64bit",
    "int64": "data_64bit",
    "uint64": "data_64bit",
    "double": "data_64bit",
}

FALLBACK_STRATEGIES: dict[str, str] = {
    "js_object": "降级为原生「棒图 + 数值显示 + 动态绘图」组合控件",
    "action_trigger": "降级为「宏指令 + SetData / PLC 控制元件」",
    "trigger_condition": "降级为「周期宏 / 位状态切换判断」",
    "event_gantt": "降级为「事件显示（Alarm/Event Display）」",
    "plc_web_browser": "降级为「原生状态画面 / 外部浏览器链接」",
    "webview": "降级为「静态说明页 / 跳转外部浏览器」",
    "sql_query": "降级为「本地资料取样（DataLog）+ CSV 导出」",
    "db_server": "降级为「本地资料取样 + FTP/U 盘导出」",
    "opc_ua_server": "降级为「OPC UA 客户端 / Modbus TCP Server」",
    "energy_demand": "降级为「宏指令定时统计 + 趋势图」",
    "touch_gesture": "降级为「原生换页按钮 / 功能键」",
    "vibration": "降级为「蜂鸣器 / 画面高亮闪烁提示」",
    "pdf_viewer": "降级为「将关键页面转为静态 PNG 图库展示」",
    "media_player": "降级为「动态图片 / 状态指示灯序列」",
    "codesys": "改用外部 PLC 通讯驱动或切换支持 CODESYS 的 cMT X 旗舰/标准机型",
    "control_token": "降级为「PLC 寄存器互斥锁 + 安全确认弹窗」",
    "easyweb_2": "降级为「EasyAccess 2.0 / 传统 VNC 远程」",
    "mqtt_json_adv": "降级为「基础 MQTT 键值对报文或网关转发」",
    "mqtt": "降级为「Modbus TCP 上位机采集或外加 cMT-G01/G02 网关」",
    "email": "降级为「现场声光报警 + 报警日志导出」",
    "ntp": "降级为「PLC 定期同步 HMI 系统时钟 LW-9017~9022」",
    "string_table": "降级为「多语言文本/状态文字直接内嵌控件」",
    "data_64bit": "非 cMT 系列不支持 64-bit，请降级为 32-bit（INT/DINT/REAL）或缩放定点整数",
    "recipes": "无屏网关不支持配方界面，请改用保持寄存器映射或切换有屏机型",
    "operation_log": "无屏网关不支持操作记录设置，请改用上位机审计日志或切换有屏机型",
    "file_browser": "当前机型不支持文件浏览器，请改用 U 盘自动导出或 FTP",
}

CMT_VIEWER_LIMITS: dict[str, str] = {
    "file_browser": "附录B：cMT Viewer 远程端不支持「文件浏览器」",
    "media_player": "附录B：cMT Viewer 远程端不支持「媒体播放器」",
    "usb_camera": "附录B：cMT Viewer 远程端不支持「USB 摄影机」",
    "ip_camera": "附录B：cMT Viewer 仅 Windows 版支持网络摄影机（需安装译码器）",
    "picture_viewer": "附录B：cMT Viewer 远程端不支持「图片检视」",
    "pdf_viewer": "附录B：cMT Viewer 远程端不支持「PDF 查看器」",
    "vnc_viewer": "附录B：cMT Viewer 远程端不支持「VNC Viewer」",
    "custom_keypad": "附录B：iOS 版 cMT Viewer 不支持自定义键盘，一律使用系统键盘",
    "screen_capture": "附录B：cMT Viewer 远程端不支持功能键画面截取",
}

PC_SIM_LIMITS: dict[str, str] = {
    "media_player": "附录C：PC 仿真不支持「媒体播放器」",
    "usb_camera": "附录C：PC 仿真不支持「USB 摄影机」",
    "ip_camera": "附录C：PC 仿真不支持「网络摄影机」",
    "pdf_viewer": "附录C：PC 仿真不支持「PDF 查看器」",
    "vnc_viewer": "附录C：PC 仿真不支持「VNC Viewer」",
    "plc_web_browser": "附录C：PC 仿真不支持「PLC 网页浏览器」",
}


@lru_cache(maxsize=1)
def load_capability_matrix() -> dict[str, Any]:
    if not CAPABILITY_MATRIX_JSON.is_file():
        return {"total_models": 0, "tier_counts": {}, "models": {}}
    return json.loads(CAPABILITY_MATRIX_JSON.read_text(encoding="utf-8"))


def get_model_capabilities(model_id_or_name: int | str) -> dict[str, Any]:
    """按 model_id 或机型名查询完整能力画像。"""
    matrix = load_capability_matrix()
    models: dict[str, dict[str, Any]] = matrix.get("models") or {}
    if isinstance(model_id_or_name, int) or str(model_id_or_name).strip().isdigit():
        key = str(int(str(model_id_or_name).strip()))
        if key in models:
            return dict(models[key])
    q = str(model_id_or_name or "").strip().lower()
    if q:
        for m in models.values():
            if q == str(m.get("ebpro_name") or "").lower():
                return dict(m)
        for m in models.values():
            if q in str(m.get("ebpro_name") or "").lower():
                return dict(m)
    raise KeyError(f"未在 202508 机型能力矩阵中找到机型: {model_id_or_name}")


def _canonical_feature(raw: str) -> str:
    k = str(raw or "").strip().lower()
    return FEATURE_ALIASES.get(k, k)


def check_feature_compatibility(
    model_id_or_name: int | str,
    features: Iterable[str] | dict[str, Any],
    *,
    runtime_targets: tuple[str, ...] = ("hmi",),
) -> dict[str, Any]:
    """校验指定机型与目标运行端对功能集的兼容性，输出阻断错误、预警与降级建议。"""
    profile = get_model_capabilities(model_id_or_name)
    caps: dict[str, Any] = dict(profile.get("capabilities") or {})
    tier = str(profile.get("tier") or "")

    req_list: list[str] = []
    if isinstance(features, dict):
        for k, v in features.items():
            if v:
                req_list.append(str(k))
    else:
        req_list = [str(x) for x in features if str(x).strip()]

    canonical_set: list[str] = []
    seen: set[str] = set()
    for raw in req_list:
        c = _canonical_feature(raw)
        if c not in seen:
            seen.add(c)
            canonical_set.append(c)

    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    degradations: list[dict[str, Any]] = []

    # 1. 硬互斥校验：PLC 网页浏览器与 CODESYS 不能同时启用（手册 p.539）
    if "plc_web_browser" in seen and "codesys" in seen:
        errors.append(
            {
                "code": "MUTUAL_EXCLUSION_WEB_CODESYS",
                "feature": "plc_web_browser+codesys",
                "message": "「PLC 网页浏览器」与「CODESYS」互斥，不能同时启用（202508 手册 p.539）。",
                "fallback": "二选一启用；若需同时监控 PLC 网页，改用外部浏览器。",
            }
        )

    # 2. 逐项能力校验
    for feat in canonical_set:
        if feat == "data_64bit":
            if not caps.get("data_64bit", False):
                fb = FALLBACK_STRATEGIES["data_64bit"]
                errors.append(
                    {
                        "code": "UNSUPPORTED_64BIT",
                        "feature": feat,
                        "message": f"{profile['ebpro_name']} ({tier}) 不支持 64-bit 数据型态（int64/uint64/double）。",
                        "fallback": fb,
                    }
                )
                degradations.append({"feature": feat, "strategy": fb})
            else:
                warnings.append(
                    {
                        "code": "DATA_64BIT_PRECISION_48BIT",
                        "feature": feat,
                        "message": "cMT/cMT X 支持 64-bit，但数值输入与 double 运算存在 ±2^48 截断/精度风险（附录D）。",
                    }
                )
            continue

        if feat in caps and not caps.get(feat):
            fb = FALLBACK_STRATEGIES.get(feat, f"移除「{feat}」或切换至更高梯队机型（如 cMT3169X T4）")
            errors.append(
                {
                    "code": "FEATURE_NOT_SUPPORTED",
                    "feature": feat,
                    "message": f"{profile['ebpro_name']} ({tier}) 不支持「{feat}」。",
                    "fallback": fb,
                }
            )
            degradations.append({"feature": feat, "strategy": fb})

    # 3. 目标运行端限制（附录 B / 附录 C）
    norm_targets = {str(t).strip().lower() for t in runtime_targets}
    if "cmt_viewer" in norm_targets:
        if not caps.get("cmt_viewer", False):
            errors.append(
                {
                    "code": "CMT_VIEWER_UNSUPPORTED",
                    "feature": "cmt_viewer",
                    "message": f"{profile['ebpro_name']} ({tier}) 不支持 cMT Viewer 远程客户端。",
                    "fallback": "改用 VNC Viewer 或切换至 cMT X 标准/旗舰/老 cMT 系列。",
                }
            )
        else:
            for feat in canonical_set:
                if feat in CMT_VIEWER_LIMITS:
                    warnings.append({"code": "CMT_VIEWER_LIMIT", "feature": feat, "message": CMT_VIEWER_LIMITS[feat]})

    if "pc_sim" in norm_targets:
        for feat in canonical_set:
            if feat in PC_SIM_LIMITS:
                warnings.append({"code": "PC_SIM_LIMIT", "feature": feat, "message": PC_SIM_LIMITS[feat]})

    return {
        "ok": len(errors) == 0,
        "model_id": profile["model_id"],
        "ebpro_name": profile["ebpro_name"],
        "tier": tier,
        "max_project_mb": profile["max_project_mb"],
        "checked_features": canonical_set,
        "runtime_targets": sorted(norm_targets),
        "errors": errors,
        "warnings": warnings,
        "degradations": degradations,
        "notes": profile.get("notes") or [],
    }
