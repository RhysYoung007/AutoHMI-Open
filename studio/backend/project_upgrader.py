# -*- coding: utf-8 -*-
"""P7-G7：一键老屏升旗舰流水线（分辨率重排 + 字体等比缩放 + PLC 品牌迁移 + 主题换肤 + 体检自愈）。"""
from __future__ import annotations

import copy
from typing import Any

from .bulk_refactor import THEME_PALETTES, run_bulk_refactor
from .hmi_doctor import auto_heal_project, diagnose_project
from .ir_schema import DEFAULT_SYSTEM_WINDOWS, normalize_ir
from .layout_resize import resize_preview
from .plc_address_engine import migrate_project_plc_driver


def upgrade_project_pipeline(
    ir: dict[str, Any],
    *,
    target_model: str = "cMT3169X",
    target_resolution: tuple[int, int] | list[int] | dict[str, int] = (1920, 1080),
    target_file_ext: str = ".cmtp",
    target_model_id: int | None = 158,
    target_plc_driver: str | None = None,
    apply_theme: str | None = None,
    run_auto_heal: bool = True,
) -> dict[str, Any]:
    """将任意旧分辨率/旧容器/旧品牌 PLC 工程一键升级为旗舰规格工程（纯函数式不污染输入 IR）。"""
    src = normalize_ir(copy.deepcopy(ir))
    from_res = dict(src["project"]["resolution"])
    from_ext = str(src["project"].get("file_ext") or ".cmtp")

    if isinstance(target_resolution, dict):
        to_w, to_h = int(target_resolution["width"]), int(target_resolution["height"])
    else:
        to_w, to_h = int(target_resolution[0]), int(target_resolution[1])
    to_ext = ".emtp" if str(target_file_ext or "").lower().endswith("emtp") else ".cmtp"

    health_before = diagnose_project(src).get("health_score", 0)

    # 1) 等比平滑重排所有业务窗口（复用 layout_resize.resize_preview，同时按比例缩放 font_size 钳位 12~36px）
    sys_wins = [w for w in src.get("windows", []) if w.get("window_group") == "system"]
    biz_wins = [w for w in src.get("windows", []) if w.get("window_group") != "system"]
    biz_ir = copy.deepcopy(src)
    biz_ir["windows"] = biz_wins

    sx = to_w / max(1, int(from_res["width"]))
    sy = to_h / max(1, int(from_res["height"]))
    f_scale = min(sx, sy)

    resized = resize_preview(biz_ir, {"width": to_w, "height": to_h})
    upgraded_ir = resized["auto_reflow"]

    widgets_scaled = 0
    for win in upgraded_ir.get("windows", []):
        win["width"] = to_w
        win["height"] = to_h
        for wg in win.get("widgets") or []:
            widgets_scaled += 1
            props = wg.setdefault("props", {})
            if props.get("font_size") is not None:
                try:
                    fs = int(round(float(props["font_size"]) * f_scale))
                    props["font_size"] = max(12, min(36, fs))
                except (TypeError, ValueError):
                    pass

    # 补齐只读 44 个系统窗口
    if not sys_wins:
        sys_wins = copy.deepcopy(DEFAULT_SYSTEM_WINDOWS)
    upgraded_ir["windows"] = sys_wins + upgraded_ir["windows"]

    # 2) 更新目标机型元数据
    proj = upgraded_ir["project"]
    proj["model"] = str(target_model)
    proj["target_model"] = str(target_model)
    proj["resolution"] = {"width": to_w, "height": to_h}
    proj["file_ext"] = to_ext
    if target_model_id is not None:
        proj["model_id"] = int(target_model_id)
    ext_wb = upgraded_ir.setdefault("extensions", {}).setdefault("weintek_ebpro", {})
    ext_wb["model_name"] = str(target_model)
    if target_model_id is not None:
        ext_wb["model_id"] = int(target_model_id)
    ext_wb["container_ext"] = to_ext

    # 3) 可选 PLC 品牌一键迁移
    plc_migrated_count = 0
    plc_mappings: list[dict[str, str]] = []
    if target_plc_driver and str(target_plc_driver).strip():
        mig = migrate_project_plc_driver(upgraded_ir, str(target_plc_driver).strip())
        upgraded_ir = mig["ir"]
        plc_migrated_count = int(mig.get("migrated_count") or 0)
        plc_mappings = list(mig.get("mappings") or [])

    # 4) 可选主题换肤
    if apply_theme and str(apply_theme).strip() in THEME_PALETTES:
        ref = run_bulk_refactor(
            upgraded_ir,
            mode="batch_style",
            scope="all_windows",
            params={"theme_id": str(apply_theme).strip()},
            apply_changes=True,
        )
        if ref.get("ir"):
            upgraded_ir = ref["ir"]
        upgraded_ir["project"]["theme"] = str(apply_theme).strip()

    # 5) 可选自动体检自愈
    if run_auto_heal:
        healed = auto_heal_project(upgraded_ir)
        if healed.get("ir"):
            upgraded_ir = healed["ir"]

    health_after = diagnose_project(upgraded_ir).get("health_score", 0)

    return {
        "ok": True,
        "ir": upgraded_ir,
        "summary": {
            "from_res": f"{from_res['width']}x{from_res['height']}",
            "to_res": f"{to_w}x{to_h}",
            "from_ext": from_ext,
            "to_ext": to_ext,
            "target_model": str(target_model),
            "windows_upgraded": len(biz_wins),
            "widgets_scaled": widgets_scaled,
            "plc_migrated_count": plc_migrated_count,
            "plc_mappings": plc_mappings,
            "health_before": health_before,
            "health_after": health_after,
        },
    }
