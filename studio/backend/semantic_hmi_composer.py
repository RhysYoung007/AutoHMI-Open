# -*- coding: utf-8 -*-
"""正式「点表语义装配引擎 + 主动式工控副驾驶」（V3 第 4 轮 Pro）。

职责：
  1. 输入任意 PLC 点表（CODESYS .xml / TIA .ap* / Sysmac .smc2 / Rockwell .L5X / AutoShop / .csv）
     或已解析标签列表 + 目标机型（默认 cMT3169X mid=158 1920x1080）+ 皮肤；
  2. 语义自动分组与选型：示教命令区 (b*) / 坐标与状态监控卡 (st*Pos / REAL) /
     初始化参数页 (stParam.*) / 大型阵列矩阵 (ARRAY 元素数 >= 16) / 其他标量；
  3. 联动 model_capability.py 执行主动式工控副驾驶决策：
     - 支持 js_object 的机型（如 cMT3169X T4）：推荐并启用原生 JS Object (0x68) 交互矩阵，
       精确量化节省的传统控件数量；
     - 不支持 js_object 的低端机型（如 MT8102iE T1）：自动降级为分页 / LW-9200 索引寻址方案并给出手册依据。
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .model_capability import get_model_capabilities
from .plc_tag_importers import import_plc_tags

_ARRAY_SPAN_RE = re.compile(r"\[\s*(-?\d+)\s*\.\.\s*(-?\d+)\s*\]")
_ARRAY_LEN_RE = re.compile(r"\[\s*(\d+)\s*\]")


def _estimate_array_len(array_dims: list[str] | None, data_type: str = "") -> int:
    """从 CODESYS/IEC 数组维度文本估算总元素数（非数组返回 0）。"""
    dims = [str(d or "") for d in (array_dims or []) if str(d or "").strip()]
    if not dims:
        return 0
    total = 1
    found = False
    for d in dims:
        m = _ARRAY_SPAN_RE.search(d)
        if m:
            lo, hi = int(m.group(1)), int(m.group(2))
            if hi >= lo:
                total *= (hi - lo + 1)
                found = True
                continue
        m2 = _ARRAY_LEN_RE.search(d)
        if m2:
            val = int(m2.group(1))
            if val > 0:
                total *= val
                found = True
    if not found:
        return 0
    return total


def _classify_tag(tag: dict[str, Any]) -> str:
    """按命名、类型与中文注释将标签归入语义分区。"""
    name = str(tag.get("tag_name") or "").strip()
    leaf = name.split(".")[-1]
    dtype = str(tag.get("data_type") or "").upper()
    arr_len = _estimate_array_len(tag.get("array_dims"), dtype)

    if arr_len >= 16:
        return "large_arrays"
    if ".stParam." in name or name.startswith("stParam.") or "参数" in str(tag.get("comment") or ""):
        return "init_parameters"
    if "Pos." in name or leaf.lower().startswith("st") and ("pos" in name.lower()):
        return "coordinate_monitors"
    if dtype == "BOOL" and (leaf.startswith("b") or leaf.lower().startswith("cmd")):
        return "teach_commands"
    return "scalars"


def compose_semantic_hmi(
    *,
    tag_source: str | Path | None = None,
    tags: list[dict[str, Any]] | None = None,
    model_id_or_name: int | str = 158,
    theme_id: str = "weintek_blue",
    source_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """根据 PLC 点表与机型能力矩阵生成语义分区蓝图与主动式副驾驶建议。"""
    meta = dict(source_meta or {})
    if tags is None:
        if not tag_source:
            raise ValueError("请提供 tag_source 文件路径或 tags 标签列表")
        parsed = import_plc_tags(Path(tag_source))
        tag_list = list(parsed.get("tags") or [])
        meta.setdefault("brand", parsed.get("brand"))
        meta.setdefault("protocol", parsed.get("protocol"))
        meta.setdefault("ebpro_driver_id", parsed.get("ebpro_driver_id"))
        meta.setdefault("source_file", parsed.get("source_file"))
    else:
        tag_list = list(tags)

    profile = get_model_capabilities(model_id_or_name)
    caps = dict(profile.get("capabilities") or {})
    supports_js = bool(caps.get("js_object", False))
    supports_oplog = bool(caps.get("operation_log", False))
    supports_recipes = bool(caps.get("recipes", False))

    groups: dict[str, list[dict[str, Any]]] = {
        "teach_commands": [],
        "coordinate_monitors": [],
        "init_parameters": [],
        "large_arrays": [],
        "scalars": [],
    }
    total_large_array_elements = 0
    for t in tag_list:
        cat = _classify_tag(t)
        arr_len = _estimate_array_len(t.get("array_dims"), str(t.get("data_type") or ""))
        enriched = {
            **t,
            "semantic_group": cat,
            "array_elements": arr_len,
        }
        groups[cat].append(enriched)
        if cat == "large_arrays":
            total_large_array_elements += arr_len

    # 检测 15x15 (225) 或 >=16 的大阵列 -> 触发主动式工控副驾驶
    has_large_array = len(groups["large_arrays"]) > 0
    copilot_cards: list[dict[str, Any]] = []
    matrix_strategy = "none"
    saved_widgets = 0

    if has_large_array:
        # 传统控件估算：每个数组元素通常占 1 个传统显示/开关控件
        trad_count = total_large_array_elements
        if supports_js:
            matrix_strategy = "js_object_0x68"
            saved_widgets = max(0, trad_count - 1)
            side = int(round(max((e["array_elements"] for e in groups["large_arrays"]), default=0) ** 0.5))
            dim_label = f"{side}×{side}" if side * side >= 16 else f"{trad_count} 点"
            copilot_cards.append(
                {
                    "id": "copilot_js_matrix",
                    "severity": "recommend",
                    "action": "enable_js_object_0x68",
                    "title": f"检测到大型阵列（共 {trad_count} 通道），已启用原生 JS Object (0x68) {dim_label} 交互矩阵",
                    "detail": (
                        f"目标机型 {profile['ebpro_name']} ({profile['tier']}) 支持原生 js_object (0x68 / pt=104)。"
                        f"使用 1 个原生 Canvas + MouseArea 组件替代 {trad_count} 个传统开关/数值控件，"
                        f"节省 {saved_widgets} 个控件并大幅降低编译体积与画面刷新开销。"
                    ),
                    "saved_widgets": saved_widgets,
                    "manual_ref": "EasyBuilder Pro 202508 附录 A / JS 元件 (0x68)",
                }
            )
        else:
            matrix_strategy = "paged_index_register"
            saved_widgets = 0
            copilot_cards.append(
                {
                    "id": "copilot_js_degrade",
                    "severity": "advisory",
                    "action": "degrade_to_index_register",
                    "title": f"当前机型不支持 JS 元件，大阵列已自动降级为分页 / 索引寄存器 (LW-9200) 寻址",
                    "detail": (
                        f"目标机型 {profile['ebpro_name']} ({profile['tier']}) 不支持原生 js_object (0x68)。"
                        f"已将 {len(groups['large_arrays'])} 组大型阵列（共 {trad_count} 元素）自动降级为分页切片 + "
                        f"Local HMI 索引寄存器 LW-9200 动态寻址方案。"
                    ),
                    "saved_widgets": 0,
                    "manual_ref": "EasyBuilder Pro 202508 附录 A（非 cMT X 系列不支持 JS 元件）",
                }
            )

    # 双语 / 坐标 / 子系统补充建议
    if groups["coordinate_monitors"]:
        copilot_cards.append(
            {
                "id": "copilot_coord_overlay",
                "severity": "info",
                "action": "bind_coord_card",
                "title": f"已识别 {len(groups['coordinate_monitors'])} 项坐标分量，自动编排 ST_Pos 实时监控区",
                "detail": "保留 PLC 原始符号拼写（如 stChnagePos），不改写、不洗为 LB/LW。",
                "manual_ref": "CODESYS V3 (driver_id=277) 符号直连规范",
            }
        )

    if not supports_oplog:
        copilot_cards.append(
            {
                "id": "copilot_oplog_gate",
                "severity": "advisory",
                "action": "disable_oplog",
                "title": f"{profile['ebpro_name']} 不支持操作日志界面，已自动门控关闭",
                "detail": "建议改用上位机审计日志或切换有屏 cMT X 系列机型。",
                "manual_ref": "EasyBuilder Pro 202508 附录 A",
            }
        )

    pages = [
        {
            "window_id": 10,
            "title": "主监控与交互矩阵" if matrix_strategy == "js_object_0x68" else "主监控与示教操作",
            "sections": [
                {"key": "teach_commands", "label": "示教与路径控制", "count": len(groups["teach_commands"])},
                {"key": "coordinate_monitors", "label": "坐标实时监控", "count": len(groups["coordinate_monitors"])},
                {"key": "scalars", "label": "过程标量与偏转弧度", "count": len(groups["scalars"])},
                {
                    "key": "large_arrays",
                    "label": "JS 0x68 交互矩阵" if matrix_strategy == "js_object_0x68" else "索引寻址阵列摘要",
                    "count": len(groups["large_arrays"]),
                    "strategy": matrix_strategy,
                },
            ],
        },
        {
            "window_id": 11,
            "title": "初始化参数与系统看板",
            "sections": [
                {"key": "init_parameters", "label": "初始化参数设定 (stParam)", "count": len(groups["init_parameters"])},
                {"key": "alarms", "label": "实时/历史报警 (pt=50)", "count": 1},
                {"key": "operation_log", "label": "操作审计日志 (pt=69)", "count": 1 if supports_oplog else 0},
            ],
        },
    ]

    return {
        "ok": True,
        "model": {
            "model_id": profile["model_id"],
            "name": profile["ebpro_name"],
            "tier": profile["tier"],
            "supports_js_object": supports_js,
            "supports_operation_log": supports_oplog,
            "supports_recipes": supports_recipes,
        },
        "theme_id": theme_id,
        "source": meta,
        "tag_count": len(tag_list),
        "matrix_strategy": matrix_strategy,
        "saved_widgets": saved_widgets,
        "large_array_elements": total_large_array_elements,
        "groups_summary": {k: len(v) for k, v in groups.items()},
        "groups": groups,
        "copilot_cards": copilot_cards,
        "pages": pages,
    }


__all__ = ["compose_semantic_hmi"]
