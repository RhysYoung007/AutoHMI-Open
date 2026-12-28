# -*- coding: utf-8 -*-
"""知识伴随（wvs-knowledge）、统一体检（doctor_service）与 PLC↔HMI 交叉核验路由（V2-Phase2.5）。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from ..archive_service import ARCHIVE_CACHE, ArchiveServiceError
from ..doctor_service import run_unified_doctor
from ..fae_knowledge import (
    cross_check_hmi_and_plc,
    get_knowledge_doc,
    query_knowledge_base,
    recall_for_project,
)

router = APIRouter(tags=["knowledge"])


@router.get("/api/kb/query")
def api_kb_query(
    q: str = Query(..., min_length=1, description="检索关键词"),
    limit: int = Query(default=5, ge=1, le=20),
    source: str | None = Query(default=None, description="faq|help|model|driver|systag|deliverable|demo_code|manual_202508"),
) -> dict[str, Any]:
    return query_knowledge_base(q, limit=limit, source_filter=source)


@router.get("/api/kb/doc")
def api_kb_doc(
    id: int = Query(..., ge=1, description="知识库文档整数 ID"),
) -> dict[str, Any]:
    res = get_knowledge_doc(id)
    if not res.get("ok"):
        raise HTTPException(status_code=404, detail=res.get("error", f"文档不存在: {id}"))
    return res


@router.get("/api/kb/recall")
def api_kb_recall(
    model_id: int | None = Query(default=None),
    driver_ids: str = Query(default="", description="逗号分隔 driver_id 列表，如 535,277"),
    features: str = Query(default="", description="逗号分隔工程特性关键词"),
    limit: int = Query(default=2, ge=1, le=5),
) -> dict[str, Any]:
    dids = [int(x.strip()) for x in driver_ids.split(",") if x.strip().isdigit()]
    feats = [x.strip() for x in features.split(",") if x.strip()]
    return recall_for_project(
        model_id=model_id,
        driver_ids=dids,
        features=feats,
        limit_per_topic=limit,
    )


@router.post("/api/project/doctor")
def api_project_doctor(payload: dict[str, Any]) -> dict[str, Any]:
    ir = payload.get("ir") if isinstance(payload.get("ir"), dict) else payload
    return run_unified_doctor(ir)


@router.post("/api/project/cross-check")
def api_project_cross_check(payload: dict[str, Any]) -> dict[str, Any]:
    hmi_path = str(payload.get("hmi_path") or "").strip()
    archive_id = str(payload.get("archive_id") or "").strip()
    plc_path = str(payload.get("plc_path") or "").strip()
    if not hmi_path and archive_id:
        try:
            src_p, _ = ARCHIVE_CACHE.get_source_info(archive_id)
            hmi_path = str(src_p)
        except ArchiveServiceError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    if not hmi_path or not plc_path:
        raise HTTPException(status_code=400, detail="请提供 hmi_path（或已打开工程的 archive_id）与 plc_path")
    try:
        res = cross_check_hmi_and_plc(hmi_path, plc_path)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    driver_ids = payload.get("driver_ids") or res.get("hmi_drivers") or []
    res["faq_recall"] = recall_for_project(driver_ids=driver_ids, limit_per_topic=2)
    return res


@router.get("/api/models/{model_ref}/capabilities")
def api_model_capabilities(
    model_ref: str,
    features: str = Query(default="", description="逗号分隔待校验功能列表"),
    targets: str = Query(default="hmi", description="运行端 hmi,cmt_viewer,pc_sim"),
) -> dict[str, Any]:
    from ..model_capability import check_feature_compatibility, get_model_capabilities

    try:
        feats = [x.strip() for x in features.split(",") if x.strip()]
        tgs = tuple(x.strip() for x in targets.split(",") if x.strip()) or ("hmi",)
        if feats:
            return check_feature_compatibility(model_ref, feats, runtime_targets=tgs)
        return get_model_capabilities(model_ref)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/api/project/build-from-plc")
def api_build_from_plc(payload: dict[str, Any]) -> dict[str, Any]:
    from ..plc_to_hmi_builder import build_hmi_from_plc

    plc_path = str(payload.get("plc_path") or "").strip()
    out_path = str(payload.get("out_path") or "").strip()
    if not plc_path or not out_path:
        raise HTTPException(status_code=400, detail="请提供 plc_path 与 out_path")
    try:
        return build_hmi_from_plc(
            plc_path,
            out_path,
            model_id_or_name=payload.get("model") or 158,
            project_name=payload.get("project_name"),
            requested_features=payload.get("features"),
            seed_cmtp=payload.get("seed_cmtp"),
            max_pages=int(payload.get("max_pages") or 6),
        )
    except (FileNotFoundError, KeyError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
