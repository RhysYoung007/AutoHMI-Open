# -*- coding: utf-8 -*-
"""统一 PLC 驱动生成、跨 PLC 宏校验与高级子系统构建 FastAPI 路由（V3-R3）。"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..paths import ROOT
from ..phase3b_subsystems_builder import SubsystemCapabilityError, build_phase3b_subsystems_project
from ..semantic_hmi_composer import compose_semantic_hmi
from ..weintek_codec.driver_reg_table import DRIVER_SPECS, list_harvested_drivers
from ..weintek_codec.ebpro_advanced_codec import (
    NUMERIC_DATA_FORMATS,
    PLC_CONTROL_ACTIONS,
    SECURITY_CLASS_LETTERS,
    SERIAL_BAUD_CODES,
    SERIAL_INTERFACE_CODES,
    validate_macro_plc_bindings,
)
from ..weintek_codec.plc_driver_builder import (
    PlcDriverConfigError,
    build_plc_project_from_template,
    validate_plc_driver_payload,
)

router = APIRouter(tags=["plc-builder"])

_DEFAULT_OUT_DIR = ROOT / "experiments" / "out" / "plc_builder"


class PlcBuildReq(BaseModel):
    out_path: str | None = None
    spec: dict[str, Any] = Field(default_factory=dict)
    template_path: str | None = None
    verify_readback: bool = True


class PlcValidateReq(BaseModel):
    spec: dict[str, Any] = Field(default_factory=dict)
    target_ext: str = ".cmtp"


class MacroValidateReq(BaseModel):
    macro_source: str
    ports: list[dict[str, Any]] = Field(default_factory=list)
    macro_name: str = ""


class SubsystemsBuildReq(BaseModel):
    out_path: str | None = None
    model_id_or_name: int | str = 158
    recipes: list[dict[str, Any]] = Field(default_factory=list)
    alarms: list[dict[str, Any]] = Field(default_factory=list)
    datalogs: list[dict[str, Any]] = Field(default_factory=list)
    operation_log: dict[str, Any] | None = None
    recipe_table_index: int = 0
    theme_id: str = "weintek_blue"


class SemanticComposeReq(BaseModel):
    tag_source: str | None = None
    tags: list[dict[str, Any]] | None = None
    model_id_or_name: int | str = 158
    theme_id: str = "weintek_blue"


class PreviewCaptureReq(BaseModel):
    cmtp_path: str
    out_dir: str | None = None


@router.get("/api/plc/builder/catalog")
def api_plc_drivers_catalog() -> dict[str, Any]:
    """返回全部 34 款精标高置信驱动、94 款收割驱动与实证串口/数值/安全枚举。"""
    return {
        "ok": True,
        "curated_count": len(DRIVER_SPECS),
        "harvested_count": len(list_harvested_drivers()),
        "drivers": [
            {
                "key": d.key,
                "display_name": d.display_name,
                "driver_id": d.driver_id,
                "interface": d.interface,
                "default_port": d.default_port,
                "default_station": d.default_station,
                "areas": list(d.areas.keys()),
            }
            for d in DRIVER_SPECS
        ],
        "serial_baud_rates": sorted(SERIAL_BAUD_CODES.keys()),
        "serial_interfaces": sorted(set(SERIAL_INTERFACE_CODES.keys())),
        "numeric_data_formats": sorted(NUMERIC_DATA_FORMATS.keys()),
        "plc_control_actions": sorted(PLC_CONTROL_ACTIONS.keys()),
        "security_classes": list(SECURITY_CLASS_LETTERS),
    }


@router.post("/api/plc/builder/validate")
def api_plc_validate(req: PlcValidateReq) -> dict[str, Any]:
    """Fail-Closed 干跑校验多 PLC 端口、控件、全局控制/传输、宏与安全配置。"""
    try:
        norm = validate_plc_driver_payload(req.spec, target_ext=req.target_ext)
        return {"ok": True, "normalized": norm}
    except PlcDriverConfigError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/plc/builder/build")
def api_plc_build(req: PlcBuildReq) -> dict[str, Any]:
    """基于官方底包一键生成多 PLC 工程（支持以太网/串口/全局控制/资料传输/权限互锁/宏）并落盘回读验真。"""
    ext = str((req.spec or {}).get("container_ext") or ".cmtp").lower()
    if req.out_path:
        out_p = Path(req.out_path).resolve()
    else:
        _DEFAULT_OUT_DIR.mkdir(parents=True, exist_ok=True)
        out_p = (_DEFAULT_OUT_DIR / f"plc_project_gen{ext}").resolve()
    try:
        return build_plc_project_from_template(
            out_p,
            req.spec,
            template_path=req.template_path,
            verify_readback=req.verify_readback,
        )
    except (PlcDriverConfigError, FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/api/plc/builder/validate-macro")
def api_plc_validate_macro(req: MacroValidateReq) -> dict[str, Any]:
    """静态校验 EBPro 宏中全部 GetData/SetData 跨 PLC 绑定与只读区写拦截。"""
    return validate_macro_plc_bindings(req.macro_source, req.ports, macro_name=req.macro_name)


@router.post("/api/plc/builder/build-subsystems")
def api_plc_build_subsystems(req: SubsystemsBuildReq) -> dict[str, Any]:
    """从零写入配方/报警/资料取样/操作日志四大高级子系统并通过机型能力门控与落盘回读。"""
    if req.out_path:
        out_p = Path(req.out_path).resolve()
    else:
        _DEFAULT_OUT_DIR.mkdir(parents=True, exist_ok=True)
        out_p = (_DEFAULT_OUT_DIR / "subsystems_gen.cmtp").resolve()
    try:
        return build_phase3b_subsystems_project(
            out_p,
            model_id_or_name=req.model_id_or_name,
            recipes=req.recipes,
            alarms=req.alarms,
            datalogs=req.datalogs,
            operation_log=req.operation_log,
            recipe_table_index=req.recipe_table_index,
            theme_id=req.theme_id,
        )
    except (SubsystemCapabilityError, ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/plc/builder/semantic-compose")
def api_plc_semantic_compose(req: SemanticComposeReq) -> dict[str, Any]:
    """点表语义装配引擎 + 主动式工控副驾驶（自动识别大阵列并按机型能力启用 JS 0x68 或降级 LW-9200）。"""
    try:
        return compose_semantic_hmi(
            tag_source=req.tag_source,
            tags=req.tags,
            model_id_or_name=req.model_id_or_name,
            theme_id=req.theme_id,
        )
    except (FileNotFoundError, KeyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/plc/builder/preview-capture")
def api_plc_preview_capture(req: PreviewCaptureReq) -> dict[str, Any]:
    """调用本机 EBPro 6.10.02.497 实机编译并返回编译汇总与可用的预览图路径/base64。"""
    import base64

    from ..plugins.weintek_ebpro import WeintekEbproPlugin

    p = Path(req.cmtp_path).resolve()
    if not p.is_file():
        raise HTTPException(status_code=404, detail=f"工程文件不存在: {p}")
    out_d = Path(req.out_dir).resolve() if req.out_dir else (p.parent / "preview_out").resolve()
    out_d.mkdir(parents=True, exist_ok=True)
    plugin = WeintekEbproPlugin()
    comp = plugin.compile_runtime(p, out_d)
    previews: list[dict[str, Any]] = []
    for png in sorted(list(out_d.glob("*.png")) + list(p.parent.glob("*.png")))[:4]:
        b64 = base64.b64encode(png.read_bytes()).decode("ascii")
        previews.append({"name": png.name, "path": str(png), "data_url": f"data:image/png;base64,{b64}"})
    return {
        "ok": bool(comp.get("ok")),
        "errors": comp.get("errors"),
        "warnings": comp.get("warnings"),
        "runtime_path": comp.get("runtime_path"),
        "runtime_bytes": comp.get("runtime_bytes"),
        "log_path": comp.get("log_path"),
        "previews": previews,
    }
