# -*- coding: utf-8 -*-
"""P5.5：触摸屏型号驱动选型目录（以 EBPro 6.10.02.497 实采 hmi_models_497.json 为权威主源）。

默认机型已从 cMT3103 正式切换为真 cMT3169X (model_id=158, 1920×1080, .cmtp)。
旧 doc/02_机型与硬件/机型表.csv 仅作引脚说明与补充别名来源，绝不作为机型上限。
"""
from __future__ import annotations

import csv
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from .model_capability import load_capability_matrix
from .paths import ROOT
HMI_MODELS_497_JSON = ROOT / "studio" / "backend" / "data" / "hmi_models_497.json"
MODEL_CSV = ROOT / "doc" / "02_机型与硬件" / "机型表.csv"
TEMPLATES_INDEX = ROOT / "assets" / "templates" / "index.json"

DEFAULT_MODEL_ID = 158
DEFAULT_MODEL_NAME = "cMT3169X"
DEFAULT_CMT3169X_TEMPLATE = "template_cmt3169x_1920x1080.cmtp"


def _load_template_map() -> tuple[list[dict[str, Any]], dict[str, str], dict[int, str]]:
    if not TEMPLATES_INDEX.is_file():
        return [], {}, {}
    entries = json.loads(TEMPLATES_INDEX.read_text(encoding="utf-8")).get("entries") or []
    by_ext_res: dict[str, str] = {}
    by_model_id: dict[int, str] = {}
    for e in entries:
        fname = str(e.get("filename", ""))
        if not fname.startswith("template_"):
            continue
        imid = e.get("internal_model_id")
        if isinstance(imid, int) and imid not in by_model_id:
            by_model_id[imid] = fname
        ext = f".{str(e.get('container_type', '')).lower()}"
        res = str(e.get("resolution") or "").lower().replace("×", "x")
        if res and res != "none":
            key = f"{ext}:{res}"
            if key not in by_ext_res or fname == DEFAULT_CMT3169X_TEMPLATE:
                by_ext_res[key] = fname
    return entries, by_ext_res, by_model_id


def _load_csv_supplements() -> dict[int, dict[str, str]]:
    out: dict[int, dict[str, str]] = {}
    if not MODEL_CSV.is_file():
        return out
    text = MODEL_CSV.read_text(encoding="utf-8-sig", errors="replace")
    for row in csv.DictReader(text.splitlines()):
        mid_s = str(row.get("机型ID") or "").strip()
        if mid_s.isdigit():
            mid = int(mid_s)
            if mid not in out:
                out[mid] = dict(row)
    return out


@lru_cache(maxsize=1)
def load_all_models() -> list[dict[str, Any]]:
    _, by_ext_res, by_model_id = _load_template_map()
    csv_supp = _load_csv_supplements()
    cap_models: dict[str, dict[str, Any]] = (load_capability_matrix().get("models") or {})

    raw_models: list[dict[str, Any]] = []
    if HMI_MODELS_497_JSON.is_file():
        data = json.loads(HMI_MODELS_497_JSON.read_text(encoding="utf-8"))
        raw_models = list(data.get("models") or [])

    models: list[dict[str, Any]] = []
    for rm in raw_models:
        mid = int(rm["model_id"])
        ebpro_name = str(rm.get("ebpro_name") or "").strip()
        supp = csv_supp.get(mid) or {}
        display_name = str(rm.get("name") or supp.get("机型名称") or ebpro_name or f"Model_{mid}").strip()
        series = str(rm.get("series") or "Other Series").strip()
        category = str(rm.get("category") or "Other").strip()
        container_ext = str(rm.get("container_ext") or ".cmtp").lower()
        res_list: list[list[int]] = list(rm.get("resolutions") or [])
        is_headless = bool(rm.get("is_headless", False))
        is_gateway = bool(rm.get("is_gateway", False))
        is_fixed = bool(rm.get("is_fixed_resolution", len(res_list) == 1 and not is_headless))

        # 精确机型优先 -> 扩展名+分辨率回退（严禁静默伪造 1024x600）
        default_tpl = by_model_id.get(mid)
        if not default_tpl and res_list:
            first_res = f"{res_list[0][0]}x{res_list[0][1]}"
            default_tpl = by_ext_res.get(f"{container_ext}:{first_res}") or by_ext_res.get(f".cmtp:{first_res}")
        if not default_tpl:
            default_tpl = DEFAULT_CMT3169X_TEMPLATE if mid == DEFAULT_MODEL_ID else ""

        cap_entry = cap_models.get(str(mid)) or {}
        caps = cap_entry.get("capabilities") or {}
        models.append(
            {
                "model_id": mid,
                "name": display_name,
                "ebpro_name": ebpro_name,
                "series": series,
                "series_code": str(supp.get("系列代号") or "").strip(),
                "category": category,
                "tier": str(cap_entry.get("tier") or ""),
                "max_project_mb": cap_entry.get("max_project_mb"),
                "capabilities_summary": {
                    "data_64bit": bool(caps.get("data_64bit", False)),
                    "js_object": bool(caps.get("js_object", False)),
                    "action_trigger": bool(caps.get("action_trigger", False)),
                    "plc_web_browser": bool(caps.get("plc_web_browser", False)),
                    "codesys": bool(caps.get("codesys", False)),
                    "cmt_viewer": bool(caps.get("cmt_viewer", False)),
                },
                "resolutions": res_list,
                "res_source": str(rm.get("res_source") or ""),
                "container_ext": container_ext,
                "is_headless": is_headless,
                "is_gateway": is_gateway,
                "is_fixed_resolution": is_fixed,
                "default_template": default_tpl,
                "pin_doc": str(rm.get("pin_doc") or supp.get("引脚说明文件") or "").strip(),
                "source_version": str(rm.get("source_version") or "6.10.02.497"),
            }
        )

    # 默认优先将真 cMT3169X (model_id=158, 1920x1080) 排在首位
    models.sort(
        key=lambda m: (
            0 if m["model_id"] == DEFAULT_MODEL_ID else (1 if m["container_ext"] == ".cmtp" else 2),
            m["model_id"],
        )
    )
    return models


def query_models(*, q: str | None = None, series: str | None = None) -> dict[str, Any]:
    all_models = load_all_models()
    all_series = sorted({m["series"] for m in all_models})

    filtered = all_models
    if series and series.strip():
        s_low = series.strip().lower()
        filtered = [m for m in filtered if s_low in m["series"].lower() or s_low == m["category"].lower()]
    if q and q.strip():
        q_low = q.strip().lower()
        filtered = [
            m
            for m in filtered
            if q_low in m["name"].lower()
            or q_low in m["series"].lower()
            or q_low in str(m["model_id"])
            or q_low in m["ebpro_name"].lower()
        ]

    grouped: dict[str, list[dict[str, Any]]] = {}
    for m in filtered:
        grouped.setdefault(m["series"], []).append(m)

    default_model = next((m for m in all_models if m["model_id"] == DEFAULT_MODEL_ID), all_models[0] if all_models else None)
    templates, _, _ = _load_template_map()
    return {
        "brand_id": "weintek_ebpro",
        "source_version": "6.10.02.497",
        "default_model_id": default_model["model_id"] if default_model else DEFAULT_MODEL_ID,
        "default_model_name": default_model["name"] if default_model else DEFAULT_MODEL_NAME,
        "total_models": len(all_models),
        "count": len(filtered),
        "series_list": all_series,
        "groups": grouped,
        "models": filtered,
        "template_count": len(templates),
        "resolutions": sorted({f"{r[0]}x{r[1]}" for m in all_models for r in m["resolutions"]}),
    }
