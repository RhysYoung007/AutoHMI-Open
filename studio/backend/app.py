# -*- coding: utf-8 -*-
"""WeinviewStudio Python Sidecar FastAPI 服务（127.0.0.1:18660，严格遵循 specs/06 第 4 节）。"""
from __future__ import annotations

from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import __version__
from .archive_diff import diff_archives, generate_diff_report_html
from .archive_service import ARCHIVE_CACHE, ArchiveServiceError
from .bulk_refactor import THEME_PALETTES, run_bulk_refactor
from .completion_report import generate_completion_report_html
from .modbus_monitor import poll_modbus_tcp
from .plc_driver_rules import list_plc_drivers, validate_driver_address
from .safety_audit import run_safety_audit
from .surgical_ops import parse_and_preview_surgical_command
from .tag_remap_service import build_remap_dry_run, parse_multi_brand_tag_table
from .udt_builder import build_cmt3169x_ir_from_udt, cluster_tags_by_udt, suggest_missing_tag_fixes
from .fb_blocks import FB_CATALOG, expand_fb_block
from .fs_browser import (
    browse_directory,
    index_industrial_assets,
    isolate_local_copy,
    isolate_uploaded_project,
    list_library_png_categories,
    list_saved_projects,
    load_saved_project,
    pick_file_native,
    pick_folder_native,
    resolve_safe_library_png,
    save_project_ir,
)
from .html_demo_exporter import export_html_demo
from .inplace_reskin import inplace_reskin_cmtp
from .js_object_generator import export_js_objects
from .importers import parse_codesys_xml, parse_csv_tags, parse_gvt_tags, parse_stru_tags
from .io_catalog import query_plc_drivers, query_system_tags
from .ir_schema import audit_ir, detect_english_overflow, detect_multilang_overflow, get_widget_registry, normalize_ir
from .layout_resize import resize_preview
from .model_catalog import query_models
from .plugins import build_default_registry
from .plugins.weintek_ebpro import _discover_ebpro_installs
from .subsystems_manager import (
    MACRO_TEMPLATES,
    auto_fit_label_overflow,
    auto_populate_subsystems,
    export_all_subsystems,
    export_labels_csv_text,
    extract_labels_from_ir,
    import_labels_csv_text,
    validate_macro_code,
)
from .template_catalog import generate_template_ir, list_device_templates
from .window_cloner import clone_windows_batch
from .v45_gems import (
    SESSION_STORE,
    RevisionConflictError,
    allocate_free_local_addresses,
    audit_font_substitution,
    build_four_level_preflight,
    list_installed_fonts,
    remove_runtime_json,
    split_numeric_unit_object,
    write_runtime_json,
)

from .paths import ROOT
DEMO_DIR = ROOT / "demo"
ASSETS_TEMPLATES_INDEX = ROOT / "assets" / "templates" / "index.json"
FRONTEND_DIR = ROOT / "studio" / "frontend"
DEFAULT_OUT_DIR = ROOT / "experiments" / "out" / "studio_exports"

REGISTRY = build_default_registry()

@asynccontextmanager
async def _lifespan(_app: FastAPI):
    write_runtime_json(port=18660, version=__version__)
    try:
        yield
    finally:
        remove_runtime_json()


app = FastAPI(title="WeinviewStudio Sidecar", version=__version__, lifespan=_lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:18660",
        "http://localhost:18660",
        "tauri://localhost",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ImportProjectReq(BaseModel):
    path: str
    brand_id: str = "weintek_ebpro"


class ResizePreviewReq(BaseModel):
    ir: dict[str, Any]
    target_resolution: dict[str, int]


class AuditReq(BaseModel):
    ir: dict[str, Any]


class ExportReq(BaseModel):
    ir: dict[str, Any]
    out_path: str | None = None
    out_dir: str | None = None
    brand_id: str = "weintek_ebpro"


class GenerateTemplateReq(BaseModel):
    template_id: str
    project_name: str | None = None
    width: int = 1024
    height: int = 600
    nav_layout: str = "left"
    theme_id: str = "weintek_blue"
    style: str = "industrial_card"
    model_id: int | None = None
    series: str | None = None
    container_ext: str = ".cmtp"


class MacroValidateReq(BaseModel):
    code: str


class FbExpandReq(BaseModel):
    fb_id: str
    name: str = "工位1"
    bit_base: str = "LB200"
    word_base: str = "LW200"
    x: int = 180
    y: int = 120


@app.get("/api/macros/templates")
def api_macro_templates() -> dict[str, Any]:
    return {"templates": MACRO_TEMPLATES}


@app.post("/api/macros/validate")
def api_macro_validate(req: MacroValidateReq) -> dict[str, Any]:
    return validate_macro_code(req.code)


@app.get("/api/assets/library/categories")
def api_library_png_categories() -> dict[str, Any]:
    return list_library_png_categories()


@app.get("/api/assets/library/file")
def api_library_png_file(rel: str):
    try:
        target = resolve_safe_library_png(rel)
        return FileResponse(str(target), media_type="image/png")
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/fb/catalog")
def api_fb_catalog() -> dict[str, Any]:
    return {"blocks": FB_CATALOG}


@app.post("/api/fb/expand")
def api_fb_expand(req: FbExpandReq) -> dict[str, Any]:
    return expand_fb_block(
        req.fb_id,
        name=req.name,
        bit_base=req.bit_base,
        word_base=req.word_base,
        x=req.x,
        y=req.y,
    )


@app.get("/api/io/system-tags")
def api_io_system_tags(
    q: str | None = None,
    cls: str | None = None,
    device: str | None = None,
    limit: int = 200,
) -> dict[str, Any]:
    return query_system_tags(q=q, cls=cls, device=device, limit=max(1, min(limit, 1600)))


@app.get("/api/io/plc-drivers")
def api_io_plc_drivers(
    q: str | None = None, brand: str | None = None, scope: str = "all", limit: int = 200
) -> dict[str, Any]:
    return query_plc_drivers(q=q, brand=brand, scope=scope, limit=max(1, min(limit, 500)))


@app.get("/api/registry/widgets")
def api_registry_widgets() -> dict[str, Any]:
    return get_widget_registry()


@app.get("/api/refactor/themes")
def api_refactor_themes() -> dict[str, Any]:
    return {"themes": THEME_PALETTES}


class RefactorReq(BaseModel):
    ir: dict[str, Any]
    mode: str
    scope: str = "all_windows"
    current_window_id: int | None = None
    params: dict[str, Any] = {}


@app.post("/api/refactor/preview")
def api_refactor_preview(req: RefactorReq) -> dict[str, Any]:
    try:
        return run_bulk_refactor(
            req.ir,
            mode=req.mode,
            scope=req.scope,
            current_window_id=req.current_window_id,
            params=req.params,
            apply_changes=False,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/refactor/apply")
def api_refactor_apply(req: RefactorReq) -> dict[str, Any]:
    try:
        return run_bulk_refactor(
            req.ir,
            mode=req.mode,
            scope=req.scope,
            current_window_id=req.current_window_id,
            params=req.params,
            apply_changes=True,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class CloneBatchReq(BaseModel):
    ir: dict[str, Any]
    source_window_id: int
    count: int = 1
    title_pattern: str = "工位_{i}"
    bit_step: int = 10
    word_step: int = 10


@app.post("/api/windows/clone-batch")
def api_windows_clone_batch(req: CloneBatchReq) -> dict[str, Any]:
    try:
        return clone_windows_batch(
            req.ir,
            source_window_id=req.source_window_id,
            count=req.count,
            title_pattern=req.title_pattern,
            bit_step=req.bit_step,
            word_step=req.word_step,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class LabelExtractReq(BaseModel):
    ir: dict[str, Any]
    scope: str = "all_windows"
    window_id: int | None = None


class LabelCsvImportReq(BaseModel):
    ir: dict[str, Any]
    csv_text: str


@app.post("/api/labels/extract")
def api_labels_extract(req: LabelExtractReq) -> dict[str, Any]:
    try:
        return extract_labels_from_ir(req.ir, scope=req.scope, window_id=req.window_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/labels/export-csv")
def api_labels_export_csv(req: AuditReq) -> dict[str, Any]:
    try:
        return export_labels_csv_text(req.ir)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/labels/import-csv")
def api_labels_import_csv(req: LabelCsvImportReq) -> dict[str, Any]:
    try:
        return import_labels_csv_text(req.ir, req.csv_text)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/labels/auto-fit")
def api_labels_auto_fit(req: AuditReq) -> dict[str, Any]:
    try:
        return auto_fit_label_overflow(req.ir, min_font_size=10)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/labels/overflow")
def api_labels_overflow(req: AuditReq) -> dict[str, Any]:
    try:
        ovs = detect_multilang_overflow(req.ir)
        return {"ok": True, "count": len(ovs), "overflows": ovs}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class AutoTranslateReq(BaseModel):
    items: list[str | dict[str, Any]]
    max_chars: int = 12
    button_width_px: int | None = None
    prefer_abbr: bool = True


@app.post("/api/labels/auto-translate")
def api_labels_auto_translate(req: AutoTranslateReq) -> dict[str, Any]:
    """P7G15-3：离线工控专业缩写词典批量翻译与长度体检。"""
    from .industrial_glossary import batch_auto_translate
    return batch_auto_translate(
        req.items,
        max_chars=req.max_chars,
        button_width_px=req.button_width_px,
        prefer_abbr=req.prefer_abbr,
    )


@app.post("/api/subsystems/auto-populate")
def api_subsystems_auto_populate(req: AuditReq) -> dict[str, Any]:
    try:
        res = auto_populate_subsystems(req.ir)
        res["audit"] = audit_ir(res["ir"])
        return res
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class CaptureTemplateReq(BaseModel):
    widget_type: str


@app.post("/api/templates/capture-clipboard")
def api_templates_capture_clipboard(req: CaptureTemplateReq) -> dict[str, Any]:
    try:
        from ..tools.capture_native_template import capture_template_from_clipboard
        return capture_template_from_clipboard(req.widget_type)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class SaveProjectReq(BaseModel):
    ir: dict[str, Any]


@app.post("/api/import/project-upload")
async def api_import_project_upload(file: UploadFile = File(...), brand_id: str = "weintek_ebpro") -> dict[str, Any]:
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="上传文件为空")
    isolated_path, digest = isolate_uploaded_project(file.filename or "uploaded.cmtp", raw)
    try:
        plugin = REGISTRY.get(brand_id)
        res = plugin.import_project(isolated_path)
        res["isolated_path"] = str(isolated_path)
        res["sha256"] = digest
        res["original_name"] = file.filename
        return res
    except NotImplementedError as exc:
        raise HTTPException(status_code=501, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/fs/pick-file")
def api_fs_pick_file() -> dict[str, Any]:
    return pick_file_native()


@app.post("/api/fs/pick-folder")
def api_fs_pick_folder() -> dict[str, Any]:
    return pick_folder_native()


@app.get("/api/fs/browse")
def api_fs_browse(dir: str | None = None) -> dict[str, Any]:
    try:
        return browse_directory(dir)
    except NotADirectoryError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/assets/library")
def api_assets_library() -> dict[str, Any]:
    return index_industrial_assets()


@app.get("/api/templates/devices")
def api_device_templates() -> dict[str, Any]:
    return list_device_templates()


@app.post("/api/templates/generate")
def api_generate_template(req: GenerateTemplateReq) -> dict[str, Any]:
    try:
        ir = generate_template_ir(
            req.template_id,
            project_name=req.project_name,
            width=req.width,
            height=req.height,
            nav_layout=req.nav_layout,
            theme_id=req.theme_id,
            style=req.style,
            model_id=req.model_id,
            series=req.series,
            container_ext=req.container_ext,
        )
        return {"ok": True, "ir": ir, "audit": audit_ir(ir)}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/projects/save")
def api_save_project(req: SaveProjectReq) -> dict[str, Any]:
    try:
        norm = normalize_ir(req.ir)
        return save_project_ir(norm)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/projects")
def api_list_projects() -> dict[str, Any]:
    return {"projects": list_saved_projects()}


@app.get("/api/projects/{project_id}")
def api_get_project(project_id: str) -> dict[str, Any]:
    try:
        return load_saved_project(project_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/health")
def api_health() -> dict[str, Any]:
    _, installs = _discover_ebpro_installs()
    return {
        "ok": True,
        "version": __version__,
        "ready_brands": REGISTRY.ready_brand_ids(),
        "ebpro_versions": [i["dir_name"] for i in installs],
    }


@app.get("/api/brands")
def api_brands() -> dict[str, Any]:
    return {"brands": REGISTRY.list_descriptors()}


@app.get("/api/brands/{brand_id}/models")
def api_brand_models(brand_id: str, q: str | None = None, series: str | None = None) -> dict[str, Any]:
    try:
        plugin = REGISTRY.get(brand_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    try:
        if brand_id == "weintek_ebpro":
            return query_models(q=q, series=series)
        return plugin.scan_models()
    except NotImplementedError as exc:
        raise HTTPException(status_code=501, detail=str(exc)) from exc


@app.get("/api/templates")
def api_templates() -> dict[str, Any]:
    demos: list[dict[str, Any]] = []
    if DEMO_DIR.is_dir():
        for d in sorted(DEMO_DIR.iterdir()):
            if not d.is_dir():
                continue
            cmtps = list(d.rglob("*.cmtp"))
            demos.append(
                {
                    "name": d.name,
                    "cmtp_path": str(cmtps[0]) if cmtps else None,
                    "size_bytes": cmtps[0].stat().st_size if cmtps else 0,
                }
            )
    official: list[dict[str, Any]] = []
    if ASSETS_TEMPLATES_INDEX.is_file():
        data = json.loads(ASSETS_TEMPLATES_INDEX.read_text(encoding="utf-8"))
        official = data.get("entries") or []
    return {
        "demo_count": len(demos),
        "demos": demos,
        "official_count": len(official),
        "official": official,
    }


@app.post("/api/import/tags")
async def api_import_tags(
    file: UploadFile = File(...),
    width: int = 1024,
    height: int = 600,
    target_model: str | None = None,
    file_ext: str = ".cmtp",
) -> dict[str, Any]:
    raw = await file.read()
    fname = (file.filename or "tags.csv").lower()
    stem = Path(file.filename or "点表工程").stem
    try:
        if fname.endswith(".xml"):
            res = parse_codesys_xml(raw, title=stem)
        elif fname.endswith(".csv"):
            res = parse_csv_tags(raw, title=stem)
        elif fname.endswith(".gvt"):
            res = parse_gvt_tags(raw, title=stem)
        elif fname.endswith(".stru"):
            res = parse_stru_tags(raw, title=stem)
        else:
            raise HTTPException(status_code=400, detail="仅支持 CODESYS .xml、通用 .csv、.gvt 或 .stru 点表文件")
        # P7-G7: 支持指定目标机型/分辨率并补齐 44 只读系统窗与准确 file_ext
        if isinstance(res, dict) and isinstance(res.get("ir"), dict):
            from .ir_schema import DEFAULT_SYSTEM_WINDOWS
            from .layout_resize import resize_preview
            import copy as _copy
            out_ir = res["ir"]
            cur_w = int(out_ir["project"]["resolution"]["width"])
            cur_h = int(out_ir["project"]["resolution"]["height"])
            if (int(width), int(height)) != (cur_w, cur_h):
                out_ir = resize_preview(out_ir, {"width": int(width), "height": int(height)})["auto_reflow"]
                for _w in out_ir.get("windows", []):
                    if _w.get("window_group") != "system":
                        _w["width"] = int(width)
                        _w["height"] = int(height)
            if not any(w.get("window_group") == "system" for w in out_ir.get("windows", [])):
                out_ir["windows"] = _copy.deepcopy(DEFAULT_SYSTEM_WINDOWS) + out_ir.get("windows", [])
            out_ir["project"]["file_ext"] = ".emtp" if str(file_ext).lower().endswith("emtp") else ".cmtp"
            if target_model:
                out_ir["project"]["model"] = target_model
                out_ir["project"]["target_model"] = target_model
            res["ir"] = out_ir
        return res
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"点表解析失败: {exc}") from exc


@app.post("/api/import/project")
def api_import_project(req: ImportProjectReq) -> dict[str, Any]:
    try:
        plugin = REGISTRY.get(req.brand_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    try:
        isolated_path, digest = isolate_local_copy(Path(req.path))
        res = plugin.import_project(isolated_path)
        res["isolated_path"] = str(isolated_path)
        res["sha256"] = digest
        res["original_path"] = req.path
        return res
    except NotImplementedError as exc:
        raise HTTPException(status_code=501, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/layout/resize-preview")
def api_resize_preview(req: ResizePreviewReq) -> dict[str, Any]:
    try:
        return resize_preview(req.ir, req.target_resolution)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/audit")
def api_audit(req: AuditReq) -> dict[str, Any]:
    try:
        return audit_ir(req.ir)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/export/editable")
def api_export_editable(req: ExportReq) -> dict[str, Any]:
    try:
        plugin = REGISTRY.get(req.brand_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    try:
        norm = normalize_ir(req.ir)
        file_ext = ".emtp" if str(norm["project"].get("file_ext") or "").lower() == ".emtp" else ".cmtp"
        out_path = (
            Path(req.out_path)
            if req.out_path
            else DEFAULT_OUT_DIR / f"{norm['project']['id']}{file_ext}"
        )
        return plugin.export_editable(norm, out_path)
    except NotImplementedError as exc:
        raise HTTPException(status_code=501, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/export/subsystems")
def api_export_subsystems(req: ExportReq) -> dict[str, Any]:
    try:
        norm = normalize_ir(req.ir)
        out_dir = Path(req.out_dir) if req.out_dir else DEFAULT_OUT_DIR / f"subsystems_{norm['project']['id']}"
        return export_all_subsystems(norm, out_dir)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/export/html-demo")
def api_export_html_demo(req: ExportReq) -> dict[str, Any]:
    try:
        norm = normalize_ir(req.ir)
        out_path = (
            Path(req.out_path)
            if req.out_path
            else (Path(req.out_dir) / "interactive_demo.html" if req.out_dir else DEFAULT_OUT_DIR / f"{norm['project']['id']}_demo.html")
        )
        return export_html_demo(norm, out_path)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/export/js-objects")
def api_export_js_objects(req: ExportReq) -> dict[str, Any]:
    try:
        norm = normalize_ir(req.ir)
        out_dir = Path(req.out_dir) if req.out_dir else DEFAULT_OUT_DIR / f"js_objects_{norm['project']['id']}"
        return export_js_objects(norm, out_dir)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


class InplaceReskinReq(BaseModel):
    src_path: str
    out_path: str | None = None
    theme_id: str = "weintek_light"


@app.post("/api/project/inplace-reskin")
def api_project_inplace_reskin(req: InplaceReskinReq) -> dict[str, Any]:
    try:
        src = Path(req.src_path)
        dst = Path(req.out_path) if req.out_path else DEFAULT_OUT_DIR / f"{src.stem}_reskin_{req.theme_id}.cmtp"
        return inplace_reskin_cmtp(src, dst, theme_id=req.theme_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/env/ebpro")
def api_env_ebpro() -> dict[str, Any]:
    """P7F2-3：只读探测本机 EasyBuilder Pro 安装路径与原厂模板索引。"""
    from .ebpro_env_probe import probe_ebpro_environment
    return probe_ebpro_environment()


class ApplyPackReq(BaseModel):
    input_spec: dict[str, Any]
    pack: dict[str, Any] | None = None


@app.post("/api/project/apply-pack")
def api_project_apply_pack(req: ApplyPackReq) -> dict[str, Any]:
    """P7G1-4：input.json + pack.json 解耦合并为标准 IR。"""
    from .project_pack import apply_project_pack
    try:
        return apply_project_pack(req.input_spec, req.pack)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class AsBuiltReq(BaseModel):
    cmtp_path: str | None = None
    ir: dict[str, Any] | None = None
    out_xlsx: str | None = None


@app.post("/api/project/as-built")
def api_project_as_built(req: AsBuiltReq) -> dict[str, Any]:
    """P7G1-4 / P7G2：成品或当前画布 IR 反读 as-built.json，并导出竣工 Excel。"""
    from .as_built_inspector import export_as_built_xlsx, inspect_cmtp_as_built
    try:
        if req.cmtp_path:
            ab = inspect_cmtp_as_built(Path(req.cmtp_path), ir=req.ir)
        elif req.ir is not None:
            wins = [w for w in (req.ir.get("windows") or []) if w.get("window_group") != "system"]
            widgets = [wg for w in wins for wg in (w.get("widgets") or [])]
            sub = req.ir.get("subsystems") or {}
            ab = {
                "ok": True,
                "source": "live_ir",
                "window_count": len(wins),
                "widget_count": len(widgets),
                "js_0x68_count": sum(1 for wg in widgets if wg.get("kind") == "js_object"),
                "ov0_count": sum(1 for wg in widgets if wg.get("kind") == "operation_log_view"),
                "label_count": len(sub.get("strings") or []),
                "alarm_count": len(sub.get("alarms") or []),
                "recipe_count": len(sub.get("recipes") or []),
            }
        else:
            raise ValueError("需要提供 cmtp_path 或 ir")
        if req.ir is not None:
            dst_xlsx = Path(req.out_xlsx) if req.out_xlsx else DEFAULT_OUT_DIR / "as_built_latest.xlsx"
            ab["xlsx"] = export_as_built_xlsx(req.ir, dst_xlsx, as_built=ab)
        return ab
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class AddressUsesReq(BaseModel):
    ir: dict[str, Any]
    address: str


@app.post("/api/project/address-uses")
def api_project_address_uses(req: AddressUsesReq) -> dict[str, Any]:
    """P7G1-4：全工程寄存器反查。"""
    from .as_built_inspector import find_address_uses
    return find_address_uses(req.ir, req.address)


class DiagnoseReq(BaseModel):
    ir: dict[str, Any]


class AutoHealReq(BaseModel):
    ir: dict[str, Any]
    categories: list[str] | None = None


@app.post("/api/project/diagnose")
def api_project_diagnose(req: DiagnoseReq) -> dict[str, Any]:
    """P7G3：HMI 工控体检医生（地址撞车/32-bit跨字/越界/多语缺译/操作记录/寄存器热力图）。"""
    from .hmi_doctor import diagnose_project
    return diagnose_project(req.ir)


@app.post("/api/project/auto-heal")
def api_project_auto_heal(req: AutoHealReq) -> dict[str, Any]:
    """P7G3：HMI 一键自愈引擎（自动开启操作记录/补齐 2D ISA-101 文字库/收拢越界控件）。"""
    from .hmi_doctor import auto_heal_project
    return auto_heal_project(req.ir, req.categories)


class PlcMigrateReq(BaseModel):
    ir: dict[str, Any]
    target_driver: str


@app.post("/api/plc/validate-addresses")
def api_plc_validate_addresses(req: DiagnoseReq) -> dict[str, Any]:
    """P7G4：多品牌 PLC 变量语义校验（西门子字节重叠 / 三菱 FX 八进制 / Modbus 只读区等）。"""
    from .plc_address_engine import validate_project_plc_addresses
    return validate_project_plc_addresses(req.ir)


@app.post("/api/plc/migrate")
def api_plc_migrate(req: PlcMigrateReq) -> dict[str, Any]:
    """P7G4：跨品牌 PLC 地址一键迁移（输出新 IR 与新旧地址映射台账）。"""
    from .plc_address_engine import migrate_project_plc_driver
    return migrate_project_plc_driver(req.ir, req.target_driver)


class UpgradePipelineReq(BaseModel):
    ir: dict[str, Any]
    target_model: str = "cMT3169X"
    target_resolution: list[int] | dict[str, int] = [1920, 1080]
    target_file_ext: str = ".cmtp"
    target_model_id: int | None = 158
    target_plc_driver: str | None = None
    apply_theme: str | None = None
    run_auto_heal: bool = True


@app.post("/api/project/upgrade-pipeline")
def api_project_upgrade_pipeline(req: UpgradePipelineReq) -> dict[str, Any]:
    """P7-G7：一键老屏升旗舰流水线（重排 + 字体缩放 + PLC 迁移 + 换肤 + 自愈）。"""
    from .project_upgrader import upgrade_project_pipeline
    return upgrade_project_pipeline(
        req.ir,
        target_model=req.target_model,
        target_resolution=req.target_resolution,
        target_file_ext=req.target_file_ext,
        target_model_id=req.target_model_id,
        target_plc_driver=req.target_plc_driver,
        apply_theme=req.apply_theme,
        run_auto_heal=req.run_auto_heal,
    )


@app.get("/api/js-object/templates")
def api_js_object_templates() -> dict[str, Any]:
    """P7-G7：获取 4 套内置工控级 JS Object (0x68) Canvas 模板。"""
    from .js_object_generator import list_js_object_templates
    return list_js_object_templates()


@app.post("/api/import/verify-pair")
async def api_import_verify_pair(
    source_file: UploadFile = File(...),
    runtime_file: UploadFile = File(...),
) -> dict[str, Any]:
    """P7-G8：源码（.cmtp/.emtp）与运行固件（.cxob/.exob）双文件伴随指纹防错校验。"""
    from .runtime_fingerprint import verify_source_runtime_pair_bytes
    src_bytes = await source_file.read()
    rt_bytes = await runtime_file.read()
    return verify_source_runtime_pair_bytes(
        source_file.filename or "source.cmtp",
        src_bytes,
        runtime_file.filename or "runtime.cxob",
        rt_bytes,
    )


@app.get("/api/profiles/flat")
def api_profiles_flat() -> dict[str, Any]:
    from .native_profiles import CALIBRATED_FLAT_OFFSETS, list_flat_native_profiles
    items = list_flat_native_profiles()
    return {"count": len(items), "profiles": items, "calibrated_offsets": CALIBRATED_FLAT_OFFSETS}


@app.post("/api/export/deliver")
def api_export_deliver(req: ExportReq) -> dict[str, Any]:
    try:
        plugin = REGISTRY.get(req.brand_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    try:
        norm = normalize_ir(req.ir)
        file_ext = ".emtp" if str(norm["project"].get("file_ext") or "").lower() == ".emtp" else ".cmtp"
        out_dir = Path(req.out_dir) if req.out_dir else DEFAULT_OUT_DIR / f"deliver_{norm['project']['id']}"
        out_dir.mkdir(parents=True, exist_ok=True)
        editable_path = out_dir / f"{norm['project']['id']}{file_ext}"
        export_res = plugin.export_editable(norm, editable_path)
        sub_res = export_all_subsystems(norm, out_dir)
        js_res = export_js_objects(norm, out_dir / "js_objects")
        res_info = norm["project"]["resolution"]
        if hasattr(plugin, "compile_and_simulate_deliver"):
            pending = (export_res.get("widget_export_report") or {}).get("pending_native_injection") or []
            deliver_res = plugin.compile_and_simulate_deliver(
                editable_path,
                out_dir,
                (int(res_info["width"]), int(res_info["height"])),
                pending_native_injection=pending,
            )
        else:
            comp_res = plugin.compile_runtime(editable_path, out_dir)
            sim_res = plugin.launch_simulator(editable_path, out_dir / "sim_capture.png")
            deliver_res = {"ok": bool(comp_res.get("ok") and sim_res.get("ok")), "compile": comp_res, "simulation": sim_res}
        return {"export": export_res, "subsystems": sub_res, "js_objects": js_res, "deliver": deliver_res}
    except NotImplementedError as exc:
        raise HTTPException(status_code=501, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


class RevealFileReq(BaseModel):
    path: str


def _resolve_safe_export_file(raw_path: str) -> Path:
    allowed_root = (ROOT / "experiments" / "out").resolve()
    p = Path(raw_path)
    if not p.is_absolute():
        p = (ROOT / p).resolve()
    else:
        p = p.resolve()
    try:
        p.relative_to(allowed_root)
    except ValueError as exc:
        raise HTTPException(status_code=403, detail="仅允许访问 experiments/out 下的导出文件") from exc
    if not p.is_file():
        raise HTTPException(status_code=404, detail=f"导出文件不存在: {p.name}")
    return p


@app.get("/api/export/download")
def api_export_download(path: str) -> FileResponse:
    """安全下载已生成的 .cmtp / .cxob / .html / .xlsx / .lbl 导出文件。"""
    p = _resolve_safe_export_file(path)
    return FileResponse(path=str(p), filename=p.name, media_type="application/octet-stream")


@app.post("/api/export/reveal")
def api_export_reveal(req: RevealFileReq) -> dict[str, Any]:
    """在本地资源管理器中定位高亮已导出的工程文件。"""
    import os
    import subprocess
    p = _resolve_safe_export_file(req.path)
    if os.name == "nt":
        subprocess.Popen(["explorer", "/select,", str(p)])
    return {"ok": True, "path": str(p)}


# ---------------------------------------------------------------------------
# P4-1: Clean-Room whmi/2 档案与原图 LRU 服务（/api/archive/*）
# ---------------------------------------------------------------------------
class ArchiveImportPathReq(BaseModel):
    path: str


@app.post("/api/archive/import-upload")
async def api_archive_import_upload(file: UploadFile = File(...)) -> dict[str, Any]:
    """上传 .cmtp/.emtp 文件并缓存 whmi/2 档案与 Section 6/7 原图 PNG。"""
    raw_name = Path(file.filename or "project.cmtp").name
    ext = Path(raw_name).suffix.lower()
    if ext not in (".cmtp", ".emtp"):
        raise HTTPException(status_code=400, detail=f"仅支持 .cmtp / .emtp 文件，当前: {ext}")
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="上传文件为空")
    try:
        iso_path, _digest = isolate_uploaded_project(raw_name, data)
        return ARCHIVE_CACHE.load_from_path(iso_path, display_name=raw_name)
    except ArchiveServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/archive/import-path")
def api_archive_import_path(req: ArchiveImportPathReq) -> dict[str, Any]:
    """按本地路径只读导入 .cmtp/.emtp（零修改原件）。"""
    try:
        raw_path = Path(req.path.strip().strip('"'))
        return ARCHIVE_CACHE.load_from_path(raw_path, display_name=raw_path.name)
    except ArchiveServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/archive/{archive_id}/state")
def api_archive_state(archive_id: str) -> dict[str, Any]:
    """获取已缓存 whmi/2 档案的 8 域完整状态。"""
    try:
        return ARCHIVE_CACHE.get_state(archive_id)
    except ArchiveServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


class ArchivePatchExportReq(BaseModel):
    changes: list[dict[str, Any]]
    out_name: str | None = None
    strict_address_guard: bool = True


@app.post("/api/archive/{archive_id}/patch-export")
def api_archive_patch_export(archive_id: str, req: ArchivePatchExportReq) -> dict[str, Any]:
    """对已打开的 whmi/2 档案执行微创原位回写，输出新文件并返回完整守恒审计摘要。"""
    from urllib.parse import quote
    import hashlib
    import re
    from .weintek_codec import PatchValidationError, patch_archive_file

    try:
        src_path, file_name = ARCHIVE_CACHE.get_source_info(archive_id)
    except ArchiveServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    if not req.changes:
        raise HTTPException(status_code=400, detail="修改清单为空，无需回写导出")

    ext = src_path.suffix.lower() or ".cmtp"
    stem = Path(req.out_name or file_name).stem
    safe_stem = re.sub(r'[<>:"/\\|?*]+', "_", stem).strip(" ._") or "patched"
    tag = hashlib.sha256(f"{archive_id}:{len(req.changes)}".encode("utf-8")).hexdigest()[:8]
    out_dir = ROOT / "experiments" / "out" / "studio_patches"
    out_dir.mkdir(parents=True, exist_ok=True)
    dst_path = out_dir / f"{safe_stem}_p43_{tag}{ext}"

    try:
        res = patch_archive_file(
            src_path,
            dst_path,
            req.changes,
            strict_address_guard=req.strict_address_guard,
        )
    except PatchValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return {
        "ok": res["ok"],
        "archive_id": archive_id,
        "patched_path": res["out_path"],
        "file_name": Path(res["out_path"]).name,
        "download_url": f"/api/export/download?path={quote(res['out_path'])}",
        "audit": res["audit"],
    }


class ArchiveRemapRowsReq(BaseModel):
    rows: list[dict[str, Any]]


@app.post("/api/archive/{archive_id}/remap-dry-run")
async def api_archive_remap_dry_run(archive_id: str, file: UploadFile = File(...)) -> dict[str, Any]:
    """导入多品牌 PLC 点表（CSV/TSV/XLSX/XML）并生成红黄绿换型搬家 Dry-Run 预演表。"""
    try:
        state = ARCHIVE_CACHE.get_state(archive_id)
    except ArchiveServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="上传点表为空")
    try:
        parsed = parse_multi_brand_tag_table(data, file.filename or "tags.csv")
        dry = build_remap_dry_run(state.get("scene") or {}, parsed["rows"])
        return {
            "ok": dry["ok"],
            "archive_id": archive_id,
            "file_name": file.filename,
            "format": parsed["format"],
            "encoding": parsed["encoding"],
            "row_count": parsed["row_count"],
            "summary": dry["summary"],
            "items": dry["items"],
            "ops": dry["ops"],
        }
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"点表解析失败: {exc}") from exc


@app.post("/api/archive/{archive_id}/remap-dry-run-json")
def api_archive_remap_dry_run_json(archive_id: str, req: ArchiveRemapRowsReq) -> dict[str, Any]:
    """基于 JSON 点表行直接执行换型搬家 Dry-Run 预演。"""
    try:
        state = ARCHIVE_CACHE.get_state(archive_id)
    except ArchiveServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    dry = build_remap_dry_run(state.get("scene") or {}, req.rows)
    return {"ok": dry["ok"], "archive_id": archive_id, **dry}


@app.get("/api/archive/{archive_id}/safety-audit")
def api_archive_safety_audit(archive_id: str) -> dict[str, Any]:
    """执行上电前工艺安全预调试体检（含本机字体缺失检测与四级 disposition 处置标注）。"""
    try:
        state = ARCHIVE_CACHE.get_state(archive_id)
    except ArchiveServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    scene = state.get("scene") or {}
    base = run_safety_audit(scene)
    font_res = audit_font_substitution(scene)
    combined = list(base.get("findings") or []) + list(font_res.get("findings") or [])
    preflight = build_four_level_preflight(combined, skip_incompatible=False)
    base["findings"] = preflight["findings"]
    base["preflight_counts"] = preflight["counts"]
    base["font_audit"] = {
        "installed_count": font_res["installed_count"],
        "missing_count": font_res["missing_count"],
        "used_fonts": font_res["used_fonts"],
    }
    return base


# ---------------------------------------------------------------------------
# V4.5: 威纶通 4 颗细节宝石 + 会话 revision 乐观锁与 20 版快照回滚
# ---------------------------------------------------------------------------
class AllocateLocalAddrReq(BaseModel):
    bank: str = "LW"
    count: int = 1
    start: int = 1000
    end: int = 7999
    words_per_slot: int = 1


class SplitUnitReq(BaseModel):
    obj: dict[str, Any]
    unit: str | None = None


class PreflightReq(BaseModel):
    skip_incompatible: bool = False


class SessionCommitReq(BaseModel):
    state: dict[str, Any]
    expected_revision: int | None = None
    note: str = ""


class SessionRollbackReq(BaseModel):
    target_revision: int


@app.post("/api/archive/{archive_id}/allocate-local-addr")
def api_archive_allocate_local_addr(archive_id: str, req: AllocateLocalAddrReq) -> dict[str, Any]:
    try:
        state = ARCHIVE_CACHE.get_state(archive_id)
    except ArchiveServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    try:
        return allocate_free_local_addresses(
            state.get("scene") or {},
            bank=req.bank,
            count=req.count,
            start=req.start,
            end=req.end,
            words_per_slot=req.words_per_slot,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/v45/split-unit")
def api_v45_split_unit(req: SplitUnitReq) -> dict[str, Any]:
    return split_numeric_unit_object(req.obj, unit=req.unit)


@app.get("/api/v45/fonts/check")
def api_v45_fonts_check() -> dict[str, Any]:
    fonts = list_installed_fonts()
    return {"ok": True, "count": len(fonts), "fonts": fonts}


@app.post("/api/archive/{archive_id}/font-audit")
def api_archive_font_audit(archive_id: str) -> dict[str, Any]:
    try:
        state = ARCHIVE_CACHE.get_state(archive_id)
    except ArchiveServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return audit_font_substitution(state.get("scene") or {})


@app.post("/api/archive/{archive_id}/preflight")
def api_archive_preflight(archive_id: str, req: PreflightReq) -> dict[str, Any]:
    try:
        state = ARCHIVE_CACHE.get_state(archive_id)
    except ArchiveServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    scene = state.get("scene") or {}
    safety = run_safety_audit(scene)
    fonts = audit_font_substitution(scene)
    combined = list(safety.get("findings") or []) + list(fonts.get("findings") or [])
    return build_four_level_preflight(combined, skip_incompatible=req.skip_incompatible)


@app.get("/api/session/{session_id}/revision")
def api_session_get_revision(session_id: str) -> dict[str, Any]:
    return {"ok": True, "session_id": session_id, "revision": SESSION_STORE.get_revision(session_id)}


@app.post("/api/session/{session_id}/commit")
def api_session_commit(session_id: str, req: SessionCommitReq) -> dict[str, Any]:
    try:
        return SESSION_STORE.commit(
            session_id,
            req.state,
            expected_revision=req.expected_revision,
            note=req.note,
        )
    except RevisionConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "revision_conflict",
                "expected_revision": exc.expected,
                "current_revision": exc.current,
                "message": str(exc),
            },
        ) from exc


@app.get("/api/session/{session_id}/snapshots")
def api_session_snapshots(session_id: str) -> dict[str, Any]:
    return SESSION_STORE.list_snapshots(session_id)


@app.post("/api/session/{session_id}/rollback")
def api_session_rollback(session_id: str, req: SessionRollbackReq) -> dict[str, Any]:
    try:
        return SESSION_STORE.rollback(session_id, req.target_revision)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# P5-2: 20 款 PLC 驱动规则 / UDT 聚类建屏 / 缺失标签模糊修复 / 离线竣工报告
# ---------------------------------------------------------------------------
class PlcValidateAddrReq(BaseModel):
    driver_id: str
    address: str
    expect_bit: bool | None = None


class UdtBuildReq(BaseModel):
    rows: list[dict[str, Any]]
    project_name: str = "UDT_cMT3169X_Project"


class MissingTagSuggestReq(BaseModel):
    reference_tags: list[str]
    top_k: int = 3


class CompletionReportReq(BaseModel):
    changes: list[dict[str, Any]] = []
    patch_audit: dict[str, Any] | None = None


@app.get("/api/plc/drivers")
def api_plc_drivers() -> dict[str, Any]:
    drivers = list_plc_drivers()
    return {"ok": True, "count": len(drivers), "drivers": drivers}


@app.post("/api/plc/validate-address")
def api_plc_validate_address(req: PlcValidateAddrReq) -> dict[str, Any]:
    ok, reason = validate_driver_address(req.driver_id, req.address, expect_bit=req.expect_bit)
    return {"ok": ok, "driver_id": req.driver_id, "address": req.address, "reason": reason}


@app.post("/api/udt/cluster-upload")
async def api_udt_cluster_upload(file: UploadFile = File(...), page: int = 1, page_size: int = 40) -> dict[str, Any]:
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="上传文件为空")
    parsed = parse_multi_brand_tag_table(data, file.filename or "tags.xml")
    clustered = cluster_tags_by_udt(parsed["rows"], page=page, page_size=page_size)
    return {"ok": True, "format": parsed["format"], "encoding": parsed["encoding"], **clustered, "rows_sample": parsed["rows"][:200]}


@app.post("/api/udt/build-cmt3169x")
def api_udt_build_cmt3169x(req: UdtBuildReq) -> dict[str, Any]:
    ir = build_cmt3169x_ir_from_udt(req.rows, project_name=req.project_name)
    return {
        "ok": True,
        "model": ir["project"]["model"],
        "resolution": ir["project"]["resolution"],
        "window_count": len(ir["windows"]),
        "ir": ir,
    }


@app.post("/api/archive/{archive_id}/missing-tags-suggest")
def api_archive_missing_tags_suggest(archive_id: str, req: MissingTagSuggestReq) -> dict[str, Any]:
    try:
        state = ARCHIVE_CACHE.get_state(archive_id)
    except ArchiveServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    sc = state.get("scene") or {}
    proj_tags = [str(t.get("name") or "") for t in (sc.get("symbolic_tags") or [])]
    return suggest_missing_tag_fixes(proj_tags, req.reference_tags, top_k=req.top_k)


@app.post("/api/archive/{archive_id}/completion-report")
def api_archive_completion_report(archive_id: str, req: CompletionReportReq) -> Response:
    try:
        state = ARCHIVE_CACHE.get_state(archive_id)
    except ArchiveServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    safety = run_safety_audit(state.get("scene") or {})
    html_doc = generate_completion_report_html(state, safety, req.changes, req.patch_audit)
    fname = f"HMI_completion_report_{archive_id}.html"
    return Response(
        content=html_doc.encode("utf-8"),
        media_type="text/html; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


# ---------------------------------------------------------------------------
# V3: 双工程视觉+逻辑全量 Diff & 离线 Ctrl+K 外科手术指令栏
# ---------------------------------------------------------------------------
class DiffPathReq(BaseModel):
    target_path: str


class SurgicalPreviewReq(BaseModel):
    command: str


@app.post("/api/archive/{archive_id}/diff-upload")
async def api_archive_diff_upload(archive_id: str, file: UploadFile = File(...)) -> dict[str, Any]:
    try:
        base_state = ARCHIVE_CACHE.get_state(archive_id)
    except ArchiveServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="上传对比工程为空")
    iso_path, _ = isolate_uploaded_project(Path(file.filename or "target.cmtp").name, data)
    target_state = ARCHIVE_CACHE.load_from_path(iso_path, display_name=Path(file.filename or "target.cmtp").name)
    return diff_archives(base_state, target_state)


@app.post("/api/archive/{archive_id}/diff-path")
def api_archive_diff_path(archive_id: str, req: DiffPathReq) -> dict[str, Any]:
    try:
        base_state = ARCHIVE_CACHE.get_state(archive_id)
    except ArchiveServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    tp = Path(req.target_path.strip().strip('"'))
    target_state = ARCHIVE_CACHE.load_from_path(tp, display_name=tp.name)
    return diff_archives(base_state, target_state)


@app.post("/api/archive/{archive_id}/diff-report")
def api_archive_diff_report(archive_id: str, req: DiffPathReq) -> Response:
    try:
        base_state = ARCHIVE_CACHE.get_state(archive_id)
    except ArchiveServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    tp = Path(req.target_path.strip().strip('"'))
    target_state = ARCHIVE_CACHE.load_from_path(tp, display_name=tp.name)
    diff_res = diff_archives(base_state, target_state)
    doc = generate_diff_report_html(diff_res)
    return Response(
        content=doc.encode("utf-8"),
        media_type="text/html; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="HMI_diff_{archive_id}.html"'},
    )


@app.post("/api/archive/{archive_id}/surgical-preview")
def api_archive_surgical_preview(archive_id: str, req: SurgicalPreviewReq) -> dict[str, Any]:
    try:
        state = ARCHIVE_CACHE.get_state(archive_id)
    except ArchiveServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return parse_and_preview_surgical_command(state.get("scene") or {}, req.command)


# ---------------------------------------------------------------------------
# V4: 纯标准库只读 Modbus TCP 旁路在线监控（严格仅允许 FC01 / FC03）
# ---------------------------------------------------------------------------
class LiveModbusPollReq(BaseModel):
    host: str = "127.0.0.1"
    port: int = 502
    unit_id: int = 1
    coil_start: int = 0
    coil_count: int = 32
    reg_start: int = 0
    reg_count: int = 48
    timeout_s: float = 0.6


@app.post("/api/live/modbus/poll")
def api_live_modbus_poll(req: LiveModbusPollReq) -> dict[str, Any]:
    return poll_modbus_tcp(
        req.host,
        port=req.port,
        unit_id=req.unit_id,
        coil_start=req.coil_start,
        coil_count=req.coil_count,
        reg_start=req.reg_start,
        reg_count=req.reg_count,
        timeout_s=req.timeout_s,
    )


@app.post("/api/archive/{archive_id}/diff-report-json")
def api_archive_diff_report_json(archive_id: str, diff_res: dict[str, Any]) -> Response:
    """直接基于前端已算好的 diffResult 导出 100% 离线 HTML 比对报告。"""
    doc = generate_diff_report_html(diff_res)
    return Response(
        content=doc.encode("utf-8"),
        media_type="text/html; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="HMI_diff_{archive_id}.html"'},
    )


@app.get("/api/archive/{archive_id}/picture/{key:path}")
def api_archive_picture(archive_id: str, key: str) -> Response:
    """按 GUID 或 `<group_guid>:<frame>` 返回真实 PNG/安全 SVG 原图，严格防路径穿越。"""
    try:
        data = ARCHIVE_CACHE.get_picture_png(archive_id, key)
    except ArchiveServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    head_l = data.lstrip()[:64].lower()
    is_svg = (head_l.startswith(b"<?xml") or head_l.startswith(b"<svg")) and b"<svg" in data[:512].lower()
    return Response(
        content=data,
        media_type="image/svg+xml" if is_svg else "image/png",
        headers={
            "Cache-Control": "private, max-age=3600",
            "X-Content-Type-Options": "nosniff",
        },
    )


# 托管前端静态文件（置于 API 路由之后）
@app.get("/demo/25d-factory", include_in_schema=False)
def api_demo_25d_factory():
    """EXP-25D: 图扑风格 2.5D 等轴测工业数字孪生全屏演示页（100% 离线零 CDN）。"""
    page = FRONTEND_DIR / "demo_25d_factory.html"
    if not page.is_file():
        raise HTTPException(status_code=404, detail="2.5D 演示页缺失")
    return FileResponse(str(page), media_type="text/html; charset=utf-8")


@app.post("/api/whmi/import")
def api_whmi_import(payload: dict[str, Any]) -> dict[str, Any]:
    """P2: whmi/2 保真导入（保留原件 gzip 快照 + SHA-256 指纹）。"""
    from .whmi_fidelity import create_fidelity_session_from_file

    raw_path = str(payload.get("path") or "").strip()
    if not raw_path:
        raise HTTPException(status_code=400, detail="缺少 path 参数")
    p = Path(raw_path).resolve()
    if not p.is_file() or p.suffix.lower() not in (".cmtp", ".emtp"):
        raise HTTPException(status_code=400, detail=f"无效工程文件: {raw_path}")
    sess = create_fidelity_session_from_file(p)
    return {"ok": True, **sess.to_meta()}


@app.get("/api/whmi/sessions/{session_id}")
def api_whmi_get_session(session_id: str) -> dict[str, Any]:
    from .whmi_fidelity import get_fidelity_session

    sess = get_fidelity_session(session_id)
    if sess is None:
        raise HTTPException(status_code=404, detail=f"会话不存在或已淘汰: {session_id}")
    return {"ok": True, **sess.to_meta()}


@app.post("/api/whmi/diff-bindings")
def api_whmi_diff_bindings(payload: dict[str, Any]) -> dict[str, Any]:
    """P2: Fail-Closed 绑定守恒闸门检查。"""
    from .whmi_fidelity import diff_bindings

    before = payload.get("before") or {}
    after = payload.get("after") or {}
    auth = set(payload.get("authorized_keys") or [])
    res = diff_bindings(before, after, authorized_keys=auth)
    return res


@app.post("/api/whmi/export")
def api_whmi_export(payload: dict[str, Any]) -> dict[str, Any]:
    """P2: whmi/2 原位回写导出新 .cmtp（不覆盖原件，过绑定守恒闸门）。"""
    from .whmi_fidelity import export_fidelity_session, get_fidelity_session

    sid = str(payload.get("session_id") or "").strip()
    out_path = str(payload.get("out_path") or "").strip()
    ops = payload.get("ops")
    driver_key = str(payload.get("driver_key") or "local_hmi")
    sess = get_fidelity_session(sid)
    if sess is None:
        raise HTTPException(status_code=404, detail=f"会话不存在: {sid}")
    if not out_path:
        raise HTTPException(status_code=400, detail="缺少 out_path 参数")
    dst = Path(out_path).resolve()
    res = export_fidelity_session(sess, dst, ops=ops, driver_key=driver_key)
    if not res.get("ok"):
        raise HTTPException(status_code=409, detail=res)
    return res


@app.post("/api/macro/simulate")
def api_macro_simulate(payload: dict[str, Any]) -> dict[str, Any]:
    """P4: EBPro 宏沙盒解释器批量工况仿真（纯离线标准库）。"""
    from .macro_sandbox import run_macro_cases

    source = str(payload.get("code") or payload.get("source") or "")
    cases = list(payload.get("cases") or [])
    max_steps = max(100, min(500_000, int(payload.get("max_steps") or 100_000)))
    if not source.strip():
        raise HTTPException(status_code=400, detail="缺少宏源码 code/source")
    return run_macro_cases(source, cases, max_steps=max_steps)


@app.post("/api/project/race-audit")
def api_project_race_audit(payload: dict[str, Any]) -> dict[str, Any]:
    """P4: 宏与控件竞态静态体检雷达。"""
    from .race_detector import audit_project_races

    ir = payload.get("ir") if isinstance(payload.get("ir"), dict) else payload
    return audit_project_races(ir)


@app.post("/api/virtual-plc/start")
def api_virtual_plc_start(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """P5: 启动本地零硬件虚拟 Modbus TCP 从站（默认 127.0.0.1 随机空闲端口）。"""
    from .virtual_plc import get_global_plc

    plc = get_global_plc()
    if payload and payload.get("port"):
        plc.requested_port = int(payload["port"])
    port = plc.start()
    return {"ok": True, "port": port, **plc.snapshot()}


@app.post("/api/virtual-plc/stop")
def api_virtual_plc_stop() -> dict[str, Any]:
    from .virtual_plc import get_global_plc

    plc = get_global_plc()
    plc.stop()
    return {"ok": True, "running": False}


@app.get("/api/virtual-plc/state")
def api_virtual_plc_state() -> dict[str, Any]:
    from .virtual_plc import get_global_plc

    return {"ok": True, **get_global_plc().snapshot()}


@app.post("/api/virtual-plc/set")
def api_virtual_plc_set(payload: dict[str, Any]) -> dict[str, Any]:
    from .virtual_plc import get_global_plc

    plc = get_global_plc()
    plc.set_values(
        coils=payload.get("coils"),
        discretes=payload.get("discretes"),
        holdings=payload.get("holdings"),
        inputs=payload.get("inputs"),
        fault_offline=payload.get("fault_offline"),
    )
    return {"ok": True, **plc.snapshot()}


@app.post("/api/virtual-plc/commissioning")
def api_virtual_plc_commissioning(payload: dict[str, Any]) -> dict[str, Any]:
    """P5: 自动化通电打点验收（TCP 回环 + 可选宏沙盒联动）。"""
    from .virtual_plc import run_virtual_commissioning

    scenarios = list(payload.get("scenarios") or [])
    macro_source = payload.get("macro_source") or payload.get("code")
    device_name = str(payload.get("device_name") or "PLC")
    return run_virtual_commissioning(scenarios, macro_source=macro_source, device_name=device_name)


@app.post("/api/commissioning/report")
def api_commissioning_report(payload: dict[str, Any]) -> dict[str, Any]:
    """P6: 一键「出厂点检报告」（机型合规 + 竞态雷达 + Virtual PLC 回环 + 宏沙盒 + Markdown 报告）。"""
    from .model_catalog import DEFAULT_MODEL_ID, DEFAULT_MODEL_NAME, query_models
    from .race_detector import audit_project_races
    from .virtual_plc import run_virtual_commissioning

    ir = payload.get("ir") if isinstance(payload.get("ir"), dict) else {}
    proj = ir.get("project") if isinstance(ir.get("project"), dict) else {}
    model_name = str(proj.get("model") or payload.get("model") or DEFAULT_MODEL_NAME)
    model_id = int(proj.get("model_id") or payload.get("model_id") or DEFAULT_MODEL_ID)
    res_obj = proj.get("resolution") if isinstance(proj.get("resolution"), dict) else {}
    width = int(res_obj.get("width") or payload.get("width") or 1920)
    height = int(res_obj.get("height") or payload.get("height") or 1080)

    cat = query_models()
    by_id = {int(m["model_id"]): m for m in cat.get("models") or []}
    spec = by_id.get(model_id)
    model_ok = spec is not None
    model_check = {
        "ok": model_ok,
        "model_id": model_id,
        "model_name": model_name,
        "ebpro_name": spec["ebpro_name"] if spec else "",
        "resolution": f"{width}x{height}",
        "is_default_cmt3169x": model_id == DEFAULT_MODEL_ID,
        "container_ext": spec["container_ext"] if spec else ".cmtp",
        "source_version": cat.get("source_version", "6.10.02.497"),
    }

    race_res = audit_project_races(ir)

    scenarios = list(payload.get("scenarios") or [
        {
            "name": "基础回环点检",
            "inputs": {0: 2400},
            "holdings": {10: 555},
            "coils": {1: 1},
            "expect_inputs": {0: 2400},
            "expect_holdings": {10: 555},
            "expect_coils": {1: 1},
        }
    ])
    macro_source = payload.get("macro_source") or payload.get("code")
    comm_res = run_virtual_commissioning(scenarios, macro_source=macro_source)

    issues: list[dict[str, Any]] = []
    if not model_ok:
        issues.append({"level": "高", "code": "MODEL_UNKNOWN", "title": f"未知机型 ID={model_id}", "suggestion": f"建议切换为默认真 {DEFAULT_MODEL_NAME} (158)。"})
    for ri in race_res.get("issues") or []:
        lvl = "高" if ri.get("severity") == "error" else "中"
        issues.append({
            "level": lvl,
            "code": ri.get("code", "RACE"),
            "title": ri.get("title", "竞态隐患"),
            "detail": ri.get("detail", ""),
            "suggestion": ri.get("suggestion", ""),
        })
    for st in comm_res.get("steps") or []:
        if not st.get("ok"):
            issues.append({
                "level": "高",
                "code": "COMMISSIONING_FAIL",
                "title": f"打点失败：{st.get('name')}",
                "detail": "; ".join(st.get("errors") or []),
                "suggestion": "核对 Virtual PLC 点表偏移与宏逻辑边界条件。",
            })

    overall_ok = model_ok and race_res.get("error_count", 0) == 0 and comm_res.get("ok", False)
    md_lines = [
        f"# WeinviewStudio 出厂点检报告",
        f"- 目标机型：`{model_name}` (`model_id={model_id}`, `{width}×{height}`, `{model_check['container_ext']}`)",
        f"- 权威机型源：`EBPro {model_check['source_version']}`",
        f"- 总体结论：**{'PASS' if overall_ok else 'FAIL'}**",
        f"- 竞态雷达：`{race_res.get('issue_count', 0)}` 项（错误 `{race_res.get('error_count', 0)}`，警告 `{race_res.get('warning_count', 0)}`）",
        f"- Virtual PLC 打点：`{comm_res.get('passed', 0)}/{comm_res.get('total', 0)}` 通过（`{comm_res.get('elapsed_ms', 0)} ms`，TCP 请求 `{comm_res.get('request_count', 0)}`）",
    ]
    if issues:
        md_lines.append("\n## 问题与修复建议")
        for it in issues:
            md_lines.append(f"- **[{it['level']}] {it['code']}** {it['title']} — {it.get('suggestion', '')}")
    return {
        "ok": overall_ok,
        "model_check": model_check,
        "race_audit": race_res,
        "commissioning": comm_res,
        "issues": issues,
        "markdown": "\n".join(md_lines) + "\n",
    }


@app.post("/api/plc-tags/import")
async def api_plc_tags_import(
    request: Request,
    file: UploadFile | None = File(default=None),
    preview_limit: int = Query(default=50, ge=1, le=500),
    device_name: str = Query(default="PLC"),
    include_csv: bool = Query(default=True),
) -> dict[str, Any]:
    """P7: 四大标签型 PLC 工程直读导入（.ap15-.ap21 / .smc2 / .L5X / CODESYS .xml）。"""
    import tempfile
    from .plc_tag_importers import export_tags_to_ebpro_csv, import_plc_tags

    tmp_path: Path | None = None
    try:
        if file is not None and file.filename:
            suffix = Path(file.filename).suffix or ".xml"
            fd, raw_tmp = tempfile.mkstemp(prefix="wv_plctags_", suffix=suffix)
            os.close(fd)
            tmp_path = Path(raw_tmp)
            data = await file.read()
            tmp_path.write_bytes(data)
            target_path = tmp_path
            dev = device_name
            lim = preview_limit
            want_csv = include_csv
        else:
            body = await request.json()
            raw_p = str(body.get("path") or "").strip()
            if not raw_p:
                raise HTTPException(status_code=400, detail="请提供本地文件路径 path 或上传 file")
            target_path = Path(raw_p)
            dev = str(body.get("device_name") or device_name)
            lim = int(body.get("preview_limit") or preview_limit)
            lim = max(1, min(500, lim))
            want_csv = bool(body.get("include_csv", include_csv))

        res = import_plc_tags(target_path)
        tags = res.get("tags") or []
        out: dict[str, Any] = {k: v for k, v in res.items() if k != "tags"}
        out["preview_count"] = min(len(tags), lim)
        out["tags_preview"] = tags[:lim]
        out["nested_count"] = sum(1 for t in tags if "." in t.get("tag_name", "") or "[" in t.get("tag_name", ""))
        if want_csv:
            out["ebpro_csv"] = export_tags_to_ebpro_csv(tags, device_name=dev)
        return out
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


from .routers.knowledge import router as knowledge_router
from .routers.plc_builder import router as plc_builder_router

app.include_router(knowledge_router)
app.include_router(plc_builder_router)


@app.get("/favicon.ico", include_in_schema=False)
def api_favicon() -> Response:
    return Response(status_code=204)


if FRONTEND_DIR.is_dir():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
