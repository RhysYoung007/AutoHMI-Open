# -*- coding: utf-8 -*-
"""医药级安瓿瓶/西林瓶全自动灯检机 (AIM-3000) cMT3169X (1920×1080) 旗舰演示工程总控生成器。

完整流水线：
  1. 202508 机型能力矩阵 Fail-Closed 门控校验（确认 cMT3169X 支持 JS 0x68 / 配方 / 操作日志 / 资料取样）；
  2. 调用 hmi_skin_assets.generate_aim3000_assets() 离线生成白色 GMP 高精 PNG 皮肤与 16 帧 3D CAD 拉丝不锈钢序列；
  3. 调用 emtp_aim3000_worker.py 生成含 W10–W13 四页、16 帧 3D Word Lamp、原生 JS 0x68 示波器、
     2 条零 PLC 仿真宏、CEBRecipeContainerS 配方库、6 条 CEventLog 报警、3 通道 CDataLog 与全局 Operation Log 的 .cmtp；
  4. 落盘文件级真回读核验（archive_reader + parse_recipes + parse_alarms + parse_datalogs +
     read_operation_log_settings + run_unified_doctor）。
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from .doctor_service import run_unified_doctor
from .hmi_skin_assets import generate_aim3000_assets
from .model_capability import check_feature_compatibility
from .paths import ROOT
from .plugins.weintek_ebpro import SUPEREBPRO_PY
from .weintek_codec import container
from .weintek_codec.archive_reader import read_weintek_archive
from .weintek_codec.datalog_codec import parse_datalogs
from .weintek_codec.event_log_codec import parse_alarms
from .weintek_codec.operation_log_codec import read_operation_log_settings
from .weintek_codec.recipe_codec import parse_recipes

DEFAULT_CMT3169X_TEMPLATE = ROOT / "assets" / "templates" / "template_cmt3169x_1920x1080.cmtp"
AIM3000_WORKER = Path(__file__).resolve().parent / "weintek_codec" / "emtp_aim3000_worker.py"


def build_aim3000_demo_project(
    out_path: str | Path,
    *,
    asset_dir: str | Path | None = None,
    template_path: str | Path | None = None,
) -> dict[str, Any]:
    """一键生成医药级 GMP-3000 cMT3169X 双语 3D 旗舰演示 .cmtp 工程并完成落盘真回读验收。"""
    cap = check_feature_compatibility(
        158,
        ["recipes", "operation_log", "js_object"],
    )
    if not cap["ok"]:
        raise RuntimeError(f"cMT3169X 能力门控失败: {cap['errors']}")

    dst_p = Path(out_path).resolve()
    if dst_p.suffix.lower() != ".cmtp":
        dst_p = dst_p.with_suffix(".cmtp")
    dst_p.parent.mkdir(parents=True, exist_ok=True)

    tpl_p = Path(template_path).resolve() if template_path else DEFAULT_CMT3169X_TEMPLATE.resolve()
    if not tpl_p.is_file():
        raise FileNotFoundError(f"底包模板不存在: {tpl_p}")
    if not SUPEREBPRO_PY.is_file():
        raise RuntimeError(f"缺少 SUPEREBPRO_PY 运行时: {SUPEREBPRO_PY}")

    a_dir = Path(asset_dir).resolve() if asset_dir else (dst_p.parent / "assets")
    assets = generate_aim3000_assets(a_dir)

    proc = subprocess.run(
        [str(SUPEREBPRO_PY), str(AIM3000_WORKER)],
        input=json.dumps(
            {
                "template_path": str(tpl_p),
                "out_path": str(dst_p),
                "assets": assets,
            },
            ensure_ascii=False,
        ),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"emtp_aim3000_worker 失败: {(proc.stderr or proc.stdout).strip()[-800:]}")
    worker_res = json.loads(proc.stdout.strip().splitlines()[-1])

    # 落盘文件级真回读核验
    raw_disk = dst_p.read_bytes()
    cf = container.unpack_bytes(raw_disk)
    disk_recipes = parse_recipes(cf.stream, cf.info.archive_version)
    disk_alarms = parse_alarms(cf.stream, cf.info.archive_version)
    disk_datalogs = parse_datalogs(cf.stream, cf.info.archive_version)
    disk_oplog = read_operation_log_settings(cf.stream)

    arch = read_weintek_archive(dst_p)
    sc = arch.get("scene") or {}
    wins = sc.get("windows") or []
    user_wins = [w for w in wins if int(w.get("id", -1)) in (10, 11, 12, 13)]
    js_count = sum(
        1
        for w in user_wins
        for o in (w.get("objects") or [])
        if int(o.get("part_type") or -1) == 104
    )

    on_disk_ir = {
        "project": {
            "model_id": int(sc.get("model_id") or 158),
            "resolution": {"width": 1920, "height": 1080},
            "file_size_bytes": len(raw_disk),
        },
        "windows": wins,
        "operation_log_enabled": bool(disk_oplog and disk_oplog.enabled),
        "subsystems": {
            "devices": sc.get("devices") or [],
            "macros": sc.get("macros") or [],
            "alarms": sc.get("alarms") or [],
            "datalogs": sc.get("datalogs") or [],
            "recipes": sc.get("recipes") or [],
            "strings": sc.get("strings") or [],
            "operation_log": {"enabled": bool(disk_oplog and disk_oplog.enabled)},
        },
    }
    doc_res = run_unified_doctor(on_disk_ir)
    hard_errs = sum(
        1
        for d in (doc_res.get("defects") or [])
        if str(d.get("severity") or "").lower() in ("critical", "error")
    )

    checks_ok = (
        len(user_wins) == 4
        and len(disk_recipes) >= 1
        and len(disk_alarms) >= 6
        and len(disk_datalogs) >= 1
        and bool(disk_oplog and disk_oplog.enabled)
        and js_count >= 1
        and len(sc.get("macros") or []) >= 2
        and len(sc.get("strings") or []) >= 20
        and hard_errs == 0
    )
    return {
        "ok": checks_ok,
        "output_path": str(dst_p),
        "file_bytes": len(raw_disk),
        "file_mb": round(len(raw_disk) / 1048576.0, 2),
        "asset_gif_preview": assets.get("stage_3d_gif"),
        "worker": worker_res,
        "disk_readback": {
            "user_windows": [int(w["id"]) for w in user_wins],
            "widget_counts": {int(w["id"]): len(w.get("objects") or []) for w in user_wins},
            "js_0x68_count": js_count,
            "macros_count": len(sc.get("macros") or []),
            "bilingual_labels_count": len(sc.get("strings") or []),
            "recipes": [{"name": r.name, "rows": r.row_count, "cols": len(r.fields)} for r in disk_recipes],
            "alarms_count": len(disk_alarms),
            "datalogs": [{"idx": d.index, "name": d.name, "interval_ms": d.interval_ms, "channels": len(d.channels)} for d in disk_datalogs],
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
