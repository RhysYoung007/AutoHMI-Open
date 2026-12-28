# -*- coding: utf-8 -*-
"""P7-G1 单元测试：JS Object(0x68) 脚本替换与直嵌、use_label_lib=1 文本库绑定、操作记录体检、450 驱动/.gvt/.stru、pack.json、as-built.json/xlsx、寄存器反查与零 CDN。"""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from studio.backend.app import app
from studio.backend.as_built_inspector import export_as_built_xlsx, find_address_uses, inspect_cmtp_as_built
from studio.backend.importers import parse_gvt_tags, parse_stru_tags
from studio.backend.io_catalog import query_plc_drivers
from studio.backend.js_object_generator import JS_OBJECT_MASTER_REQUIREMENTS, build_default_canvas_js
from studio.backend.plugins.weintek_ebpro import WeintekEbproPlugin
from studio.backend.project_pack import apply_project_pack
from studio.backend.subsystems_manager import audit_operation_log_label_refs
from studio.tests.test_studio_p7f3_subsystems import _make_p7f3_bulk_ir

ROOT = Path(__file__).resolve().parents[2]


def test_p7g1_js_0x68_embed_and_label_lib_binding(tmp_path: Path):
    assert JS_OBJECT_MASTER_REQUIREMENTS["binary_embed_supported"] is True
    assert JS_OBJECT_MASTER_REQUIREMENTS["object_header_sig"] == "0x0180680500"

    ir = _make_p7f3_bulk_ir()
    ir["project"]["model"] = "cMT3169X"
    ir["project"]["resolution"] = {"width": 1920, "height": 1080}
    lbl_key = str(ir["subsystems"]["strings"][0].get("key") or "lbl_01")
    ir["windows"][0]["widgets"] = [
        {"id": "w_btn", "kind": "bit_switch", "rect": [30, 20, 210, 86], "address": "LB100", "props": {"label": "启动", "label_key": f"String://{lbl_key}"}},
        {"id": "w_lang", "kind": "language_switch_button", "rect": [230, 20, 410, 86], "props": {"label": "English", "lang_index": 1}},
        {"id": "w_js", "kind": "js_object", "rect": [30, 110, 510, 350], "props": {"title": "JS 0x68 实时趋势", "js_source": build_default_canvas_js("P7G1 JS OK", 480, 240)}},
        {"id": "w_rcp", "kind": "recipe_view", "rect": [540, 110, 1450, 400], "props": {}},
    ]
    ir["subsystems"]["operation_logs"] = [
        {"id": "op_1", "label_key": f"String://{lbl_key}"},
        {"id": "op_missing", "label_key": "String://lbl_not_exist_xyz"},
    ]
    op_audit = audit_operation_log_label_refs(ir)
    assert op_audit["ok"] is False
    assert op_audit["missing_ref_count"] == 1
    assert op_audit["missing_refs"][0]["label_key"] == "lbl_not_exist_xyz"

    plugin = WeintekEbproPlugin()
    out_cmtp = tmp_path / "p7g1_js_lbl.cmtp"
    res = plugin.export_editable(ir, out_cmtp)
    assert res["ok"] is True
    assert res["model_id"] == 158
    ins = res["flat_direct_insert"][0]
    assert ins["label_bound_count"] == 1
    assert ins["label_bound_details"][0]["use_label_lib"] == 1
    js_audits = [a for a in ins["style_audits"] if a["kind"] == "js_object"]
    assert len(js_audits) == 1 and js_audits[0]["js_roundtrip_ok"] is True

    # 反读 as-built.json + 导出 as-built.xlsx
    ab = inspect_cmtp_as_built(out_cmtp, ir=ir)
    assert ab["schema"] == "studio.as_built.v1"
    assert ab["model_id"] == 158
    assert ab["js_0x68_count"] >= 1
    xlsx_path = tmp_path / "as-built.xlsx"
    xres = export_as_built_xlsx(ir, xlsx_path, as_built=ab)
    assert xres["ok"] is True and xlsx_path.is_file() and len(xres["sheets"]) == 4

    uses = find_address_uses(ir, "LB-100")
    assert uses["hit_count"] >= 1


def test_p7g1_450_drivers_and_gvt_stru_importers():
    drv = query_plc_drivers(limit=50)
    assert drv["official_count"] >= 450
    assert drv["brands_count"] >= 160

    gvt_bytes = (
        "VAR_GLOBAL\n"
        "  Oven1_TempPV AT %MW100 : REAL := 0.0; (* 炉温实际值 *)\n"
        "  Motor1_Run AT %M10 : BOOL; (* 主电机运行 *)\n"
        "END_VAR\n"
    ).encode("utf-8")
    g_res = parse_gvt_tags(gvt_bytes, title="GVT测试")
    assert g_res["ok"] is True and g_res["tag_count"] == 2

    stru_bytes = (
        "TYPE ST_Motor : STRUCT\n"
        "  bStart : BOOL; (* 启动 *)\n"
        "  rSpeed : REAL; (* 转速 *)\n"
        "END_STRUCT\n"
        "END_TYPE\n"
    ).encode("utf-8")
    s_res = parse_stru_tags(stru_bytes, title="STRU测试")
    assert s_res["ok"] is True and s_res["struct_count"] == 1 and s_res["tag_count"] == 2


def test_p7g1_project_pack_and_api_routes():
    input_spec = {
        "project": {"title": "PackDemo", "model": "cMT3169X", "model_id": 158, "resolution": {"width": 1920, "height": 1080}},
        "windows": [
            {
                "id": 10,
                "title": "主控",
                "window_group": "normal",
                "widgets": [
                    {"id": "t1", "kind": "trend_display", "rect": [20, 80, 600, 400], "address": "LW100"},
                ],
            }
        ],
    }
    pack = {"pack_id": "dark_corp", "pack_name": "深色企业包", "theme": "industrial_dark", "header_bg": "#1E3A8A", "card_bg": "#0F172A", "text_color": "#F8FAFC", "override_window_bg": True, "window_bg": "#0B1120"}
    merged = apply_project_pack(input_spec, pack)
    assert merged["ok"] is True and merged["pack_id"] == "dark_corp"
    w10 = [w for w in merged["ir"]["windows"] if w["id"] == 10][0]
    assert w10["background"] == "#0B1120"
    assert w10["widgets"][0]["style"]["header_bg"] == "#1E3A8A"

    client = TestClient(app)
    r_pack = client.post("/api/project/apply-pack", json={"input_spec": input_spec, "pack": pack})
    assert r_pack.status_code == 200 and r_pack.json()["ok"] is True
    r_uses = client.post("/api/project/address-uses", json={"ir": merged["ir"], "address": "LW-100"})
    assert r_uses.status_code == 200 and r_uses.json()["hit_count"] == 1


def test_p7g1_frontend_zero_cdn():
    fe_dir = ROOT / "studio" / "frontend"
    hits = []
    for p in fe_dir.rglob("*"):
        if p.is_file() and p.suffix.lower() in {".html", ".js", ".css"} and "node_modules" not in p.parts:
            txt = p.read_text(encoding="utf-8", errors="ignore")
            if "http://" in txt or "https://" in txt:
                hits.append(str(p.relative_to(ROOT)))
    assert hits == [], f"发现外链 CDN: {hits}"
