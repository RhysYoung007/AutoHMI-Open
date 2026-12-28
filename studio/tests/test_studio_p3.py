# -*- coding: utf-8 -*-
"""Stage 2.3 (P3) 全套离线单元测试。"""
from __future__ import annotations

from fastapi.testclient import TestClient

from studio.backend.app import app
from studio.backend.ir_schema import audit_ir
from studio.backend.plugins.weintek_ebpro import _map_ir_to_superebpro_spec
from studio.backend.template_catalog import generate_template_ir

client = TestClient(app)


def test_p3_71_models_catalog_and_search() -> None:
    r = client.get("/api/brands/weintek_ebpro/models")
    assert r.status_code == 200
    d = r.json()
    assert d["total_models"] >= 70
    assert d["count"] == d["total_models"]
    assert len(d["series_list"]) >= 4

    # 搜索特定型号
    r_q = client.get("/api/brands/weintek_ebpro/models?q=cMT3103")
    assert r_q.status_code == 200
    hits = r_q.json()["models"]
    assert len(hits) >= 1
    assert hits[0]["container_ext"] == ".cmtp"
    assert hits[0]["resolutions"][0] == [1024, 600]
    assert hits[0]["is_fixed_resolution"] is True

    # SVR/Gateway 允许切换多分辨率
    r_svr = client.get("/api/brands/weintek_ebpro/models?q=SVR")
    assert r_svr.status_code == 200
    svr_hits = r_svr.json()["models"]
    assert any(not m["is_fixed_resolution"] for m in svr_hits)


def test_p3_window_three_groups_and_flatten_export() -> None:
    ir = generate_template_ir("tpl_lithium_coater", project_name="P3三分类测试", width=1024, height=600, theme_id="weintek_blue")
    sys_wins = [w for w in ir["windows"] if w["window_group"] == "system"]
    norm_wins = [w for w in ir["windows"] if w["window_group"] == "normal"]
    pop_wins = [w for w in ir["windows"] if w["window_group"] == "popup"]
    assert len(sys_wins) == 44
    assert len(norm_wins) == 6
    assert len(pop_wins) == 1
    assert all(w["readonly"] is True for w in sys_wins)

    # 静态体检：6 普通页 + 1 弹窗页 0 缺陷（跳过只读系统窗口）
    audit = audit_ir(ir)
    assert audit["ok"] is True, audit

    # 导出映射：跳过 44 个只读系统窗口，将 6 普通页 + 1 安全区弹窗页 (40) 顺序输出
    spec, _ = _map_ir_to_superebpro_spec(ir)
    page_ids = [p["id"] for p in spec["pages"]]
    assert page_ids == [10, 11, 12, 13, 14, 15, 40]
    # 确保弹窗内关闭按钮 target_window 仍合法指向 10
    pop_page = spec["pages"][-1]
    close_btn = next(o for o in pop_page["objects"] if o["id"] == "pop_close")
    assert close_btn["target_window"] == 10


def test_p3_4_numeric_and_bit_switch_explicit_visibility_props() -> None:
    ir = generate_template_ir("tpl_lithium_coater", width=1024, height=600, theme_id="weintek_blue")
    # P7-1: 趋势卡片已不再输出假占位，改为验证真原生 numeric_display 与 bit_switch 显色属性
    w10_ir = next(w for w in ir["windows"] if w["id"] == 10)
    w10_ir["widgets"].append(
        {"id": "kpi_num_0", "kind": "numeric_display", "rect": [220, 120, 380, 170], "address": "LW100", "props": {"bg_color": "#E2E8F0", "text_color": "#005BAC"}}
    )
    spec, _ = _map_ir_to_superebpro_spec(ir)
    w10 = spec["pages"][0]["objects"]
    num_obj = next(o for o in w10 if o["id"] == "kpi_num_0")
    assert num_obj["flat"] is True
    assert num_obj["bold"] is True
    assert num_obj["align"] == 1
    btn_obj = next(o for o in w10 if o["id"] == "ov_btn_0")
    assert btn_obj["bold"] is True
    assert btn_obj["align"] == 1


def test_p3_io_system_tags_and_plc_drivers() -> None:
    r_sys = client.get("/api/io/system-tags?limit=50")
    assert r_sys.status_code == 200
    ds = r_sys.json()
    assert ds["class_count"] == 42
    assert ds["totals"]["tags"] == 1558
    assert len(ds["items"]) == 50

    r_lw = client.get("/api/io/system-tags?device=LW&q=LW90")
    assert r_lw.status_code == 200
    assert r_lw.json()["matched_count"] >= 1

    r_plc = client.get("/api/io/plc-drivers?q=SIEMENS")
    assert r_plc.status_code == 200
    dp = r_plc.json()
    assert dp["total_drivers"] >= 350
    assert len(dp["profiles"]) >= 6
    assert dp["matched_count"] >= 1
