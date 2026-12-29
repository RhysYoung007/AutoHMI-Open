# -*- coding: utf-8 -*-
"""V2-Phase3B-Fix 高级子系统从零二进制写入与机型能力门控总控模块。

整合：
  1. model_capability.check_feature_compatibility()（写入前 Fail-Closed 门控）；
  2. validate_recipes() / validate_alarms() / validate_datalogs() 数据校验；
  3. emtp_phase3b_writer.py（结构化写入 CEBRecipeContainerS / Section17.a Operation Log /
     CEventLog / CDataLog+CDataFormat + 前台真实检视控件 pt=67/50/41/57/69）；
  4. 落盘文件级真回读核验（archive_reader + read_operation_log_settings + run_unified_doctor，
     正确传入 project.file_size_bytes 与 operation_log_enabled，彻底消除空白页刷分）。
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from .doctor_service import run_unified_doctor
from .model_capability import check_feature_compatibility, get_model_capabilities
from .paths import ROOT
from .plugins.weintek_ebpro import SUPEREBPRO_PY
from .weintek_codec import container
from .weintek_codec.archive_reader import read_weintek_archive
from .weintek_codec.datalog_codec import parse_datalogs, validate_datalogs
from .weintek_codec.event_log_codec import parse_alarms, validate_alarms
from .weintek_codec.operation_log_codec import read_operation_log_settings
from .weintek_codec.recipe_codec import parse_recipes, validate_recipes

DEFAULT_CMT3169X_TEMPLATE = ROOT / "assets" / "templates" / "template_cmt3169x_1920x1080.cmtp"
DEFAULT_EMTP_TEMPLATE = ROOT / "assets" / "templates" / "template_1024x600.emtp"
WORKER_SCRIPT = Path(__file__).resolve().parent / "weintek_codec" / "emtp_phase3b_writer.py"


class SubsystemCapabilityError(ValueError):
    """目标机型不支持所请求的某项高级子系统能力（Fail-Closed）。"""

    def __init__(self, message: str, *, errors: list[dict[str, Any]], degradations: list[dict[str, Any]]):
        super().__init__(message)
        self.errors = errors
        self.degradations = degradations


def gate_subsystems_for_model(
    model_id_or_name: int | str,
    *,
    recipes: list[dict[str, Any]] | None = None,
    operation_log: dict[str, Any] | None = None,
    alarms: list[dict[str, Any]] | None = None,
    datalogs: list[dict[str, Any]] | None = None,
    extra_features: list[str] | None = None,
) -> dict[str, Any]:
    """写入前执行 202508 机型能力矩阵联动门控（Fail-Closed）。"""
    cap = get_model_capabilities(model_id_or_name)
    req_feats: list[str] = list(extra_features or [])
    if recipes:
        req_feats.append("recipes")
    if operation_log and operation_log.get("enabled"):
        req_feats.append("operation_log")
    # 检测 64-bit 绑定
    for grp in (recipes or []):
        for col in grp.get("fields") or grp.get("columns") or []:
            dt = str(col.get("data_type") or "").lower()
            if any(k in dt for k in ("64", "double", "lint", "ulint", "lword")):
                if "data_64bit" not in req_feats:
                    req_feats.append("data_64bit")
    for dl in (datalogs or []):
        for ch in dl.get("channels") or []:
            dt = str(ch.get("data_type") or "").lower()
            if any(k in dt for k in ("64", "double", "lint", "ulint", "lword")):
                if "data_64bit" not in req_feats:
                    req_feats.append("data_64bit")

    compat = check_feature_compatibility(cap["model_id"], req_feats)
    return {
        "ok": compat["ok"],
        "model_id": cap["model_id"],
        "ebpro_name": cap["ebpro_name"],
        "tier": cap["tier"],
        "container_ext": cap["container_ext"],
        "max_project_mb": cap["max_project_mb"],
        "checked_features": compat["checked_features"],
        "errors": compat["errors"],
        "warnings": compat["warnings"],
        "degradations": compat["degradations"],
    }


def build_phase3b_subsystems_project(
    out_path: str | Path,
    *,
    model_id_or_name: int | str = 158,
    template_path: str | Path | None = None,
    driver_id: int | None = None,
    recipes: list[dict[str, Any]] | None = None,
    operation_log: dict[str, Any] | None = None,
    alarms: list[dict[str, Any]] | None = None,
    datalogs: list[dict[str, Any]] | None = None,
    extra_features: list[str] | None = None,
    add_view_widgets: bool = True,
    recipe_table_index: int = 0,
    dashboard_title: str = "高级子系统产线看板",
    theme_id: str = "weintek_blue",
    strict_capability: bool = True,
) -> dict[str, Any]:
    """从零写入 4 大高级子系统 + 前台真实检视控件到 .cmtp/.emtp，并完成磁盘真回读与 doctor 验真。"""
    rec_list = list(recipes or [])
    alm_list = list(alarms or [])
    dl_list = list(datalogs or [])
    opl_cfg = dict(operation_log) if isinstance(operation_log, dict) else None

    # 1. 机型能力矩阵联动门控（Fail-Closed）
    gate = gate_subsystems_for_model(
        model_id_or_name,
        recipes=rec_list,
        operation_log=opl_cfg,
        alarms=alm_list,
        datalogs=dl_list,
        extra_features=extra_features,
    )
    if strict_capability and not gate["ok"]:
        first = gate["errors"][0]
        raise SubsystemCapabilityError(
            f"CAPABILITY_BLOCKED ({gate['ebpro_name']}/{gate['tier']}): {first['message']}",
            errors=gate["errors"],
            degradations=gate["degradations"],
        )

    ext = str(gate["container_ext"] or ".cmtp").lower()
    # 2. 子系统内容防呆校验
    if rec_list:
        rv = validate_recipes(rec_list)
        if not rv["ok"]:
            raise ValueError(f"RECIPE_VALIDATION_FAILED: {rv['errors'][0]['message']}")
    if alm_list:
        av = validate_alarms(alm_list, target_ext=ext)
        if not av["ok"]:
            raise ValueError(f"ALARM_VALIDATION_FAILED: {av['errors'][0]['message']}")
    if dl_list:
        dv = validate_datalogs(dl_list, target_ext=ext)
        if not dv["ok"]:
            raise ValueError(f"DATALOG_VALIDATION_FAILED: {dv['errors'][0]['message']}")

    if template_path is not None:
        tpl_p = Path(template_path).resolve()
    else:
        tpl_p = (DEFAULT_EMTP_TEMPLATE if ext == ".emtp" else DEFAULT_CMT3169X_TEMPLATE).resolve()
    dst_p = Path(out_path).resolve()
    if dst_p.suffix.lower() != tpl_p.suffix.lower():
        dst_p = dst_p.with_suffix(tpl_p.suffix.lower())
    dst_p.parent.mkdir(parents=True, exist_ok=True)
    if not tpl_p.is_file():
        raise FileNotFoundError(f"底包模板不存在: {tpl_p}")
    if not SUPEREBPRO_PY.is_file():
        raise RuntimeError(f"缺少子系统二进制写入运行时: {SUPEREBPRO_PY}")

    # 3. 写入 CEBRecipeContainerS / Section17.a Operation Log / CEventLog / CDataLog+CDataFormat + 前台检视控件
    proc = subprocess.run(
        [str(SUPEREBPRO_PY), str(WORKER_SCRIPT)],
        input=json.dumps(
            {
                "template_path": str(tpl_p),
                "out_path": str(dst_p),
                "driver_id": driver_id,
                "recipes": rec_list,
                "alarms": alm_list,
                "datalogs": dl_list,
                "operation_log": opl_cfg,
                "add_view_widgets": bool(add_view_widgets),
                "recipe_table_index": int(recipe_table_index),
                "dashboard_title": dashboard_title,
                "theme_id": theme_id,
            },
            ensure_ascii=False,
        ),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"emtp_phase3b_writer 失败: {(proc.stderr or proc.stdout).strip()[-600:]}")
    worker_res = json.loads(proc.stdout.strip().splitlines()[-1])
    written = worker_res.get("written") or {}

    # 4. 落盘文件级真回读核验（严禁只检内存 IR）
    raw_disk = dst_p.read_bytes()
    cf_disk = container.unpack_bytes(raw_disk)
    disk_recipes = parse_recipes(cf_disk.stream, cf_disk.info.archive_version)
    disk_alarms = parse_alarms(cf_disk.stream, cf_disk.info.archive_version)
    disk_datalogs = parse_datalogs(cf_disk.stream, cf_disk.info.archive_version)
    disk_oplog = read_operation_log_settings(cf_disk.stream)

    arch = read_weintek_archive(dst_p)
    sc = arch.get("scene") or {}
    actual_mid = int(sc.get("model_id") or gate["model_id"])
    dash_info = written.get("dashboard") or {}
    canvas = dash_info.get("canvas") or [int(sc.get("width") or 1920), int(sc.get("height") or 1080)]
    actual_on_disk_ir = {
        "project": {
            "model_id": actual_mid,
            "resolution": {"width": int(canvas[0]), "height": int(canvas[1])},
            "file_size_bytes": len(raw_disk),
        },
        "windows": sc.get("windows") or [],
        "operation_log_enabled": bool(disk_oplog.enabled) if disk_oplog else bool(sc.get("operation_log_enabled", False)),
        "subsystems": {
            "devices": sc.get("devices") or [],
            "macros": sc.get("macros") or [],
            "alarms": sc.get("alarms") or [],
            "datalogs": sc.get("datalogs") or [],
            "recipes": sc.get("recipes") or [],
            "strings": sc.get("strings") or [],
            "operation_log": {"enabled": bool(disk_oplog.enabled) if disk_oplog else False},
        },
    }
    doc_res = run_unified_doctor(actual_on_disk_ir)
    hard_errs = sum(
        1
        for d in (doc_res.get("defects") or [])
        if str(d.get("severity") or "").lower() in ("critical", "error")
    )

    # 校验期望最大条数
    exp_max_rec = None
    if opl_cfg is not None:
        if opl_cfg.get("max_records") is not None:
            exp_max_rec = int(opl_cfg["max_records"])
        elif opl_cfg.get("retention_limit") is not None:
            exp_max_rec = int(str(opl_cfg["retention_limit"]).strip())

    checks_ok = (
        len(disk_recipes) >= len(rec_list)
        and len(disk_alarms) >= len(alm_list)
        and len(disk_datalogs) >= len(dl_list)
        and (
            opl_cfg is None
            or (
                disk_oplog is not None
                and disk_oplog.enabled == bool(opl_cfg.get("enabled", True))
                and (exp_max_rec is None or disk_oplog.max_records == exp_max_rec)
            )
        )
    )
    return {
        "ok": checks_ok,
        "output_path": str(dst_p),
        "file_bytes": len(raw_disk),
        "model_id": gate["model_id"],
        "actual_model_id": actual_mid,
        "model_name": gate["ebpro_name"],
        "tier": gate["tier"],
        "capability_gate": gate,
        "worker_written": written,
        "dashboard": dash_info,
        "operation_log_written": written.get("operation_log"),
        "doctor_source": "on_disk_archive",
        "disk_readback": {
            "recipes": [{"name": r.name, "rows": r.row_count, "cols": len(r.fields)} for r in disk_recipes],
            "alarms": [{"id": a.event_id, "mode": a.mode, "addr": a.address, "msg": a.message} for a in disk_alarms],
            "datalogs": [
                {
                    "idx": d.index,
                    "name": d.name,
                    "mode": d.mode,
                    "interval_ms": d.interval_ms,
                    "folder": d.history_folder,
                    "channels": len(d.channels),
                }
                for d in disk_datalogs
            ],
            "operation_log": disk_oplog.to_dict() if disk_oplog else None,
        },
        "doctor_summary": {
            "score": doc_res.get("score"),
            "grade": doc_res.get("grade"),
            "scanned_widgets": doc_res.get("scanned_widget_count"),
            "defect_count": doc_res.get("defect_count"),
            "hard_errors": hard_errs,
            "advisory_count": doc_res.get("advisory_count"),
        },
    }
