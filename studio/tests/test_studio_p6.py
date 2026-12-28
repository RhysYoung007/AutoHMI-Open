# -*- coding: utf-8 -*-
"""Stage 2.6（P6）单元测试：35 控件箱、450 驱动融合、批量重构、多工位克隆、4 语种标签库、零 CDN。"""
from __future__ import annotations

from pathlib import Path
import sys

import pytest

STUDIO_ROOT = Path(r"C:/Path/To/AutoHMI-Open\studio")
if str(STUDIO_ROOT.parent) not in sys.path:
    sys.path.insert(0, str(STUDIO_ROOT.parent))

from studio.backend.bulk_refactor import run_bulk_refactor
from studio.backend.html_demo_exporter import export_html_demo
from studio.backend.io_catalog import query_plc_drivers
from studio.backend.ir_schema import (
    WIDGET_CATALOG_7X35,
    detect_multilang_overflow,
    get_widget_registry,
    make_empty_ir,
    normalize_ir,
)
from studio.backend.plugins.weintek_ebpro import _map_ir_to_superebpro_spec
from studio.backend.subsystems_manager import (
    auto_fit_label_overflow,
    export_lbl_binary,
    export_labels_csv_text,
    extract_labels_from_ir,
    import_labels_csv_text,
)
from studio.backend.window_cloner import clone_windows_batch


def test_p6_widget_registry_7x35_and_safe_mapping():
    reg = get_widget_registry()
    assert reg["category_count"] == 7
    assert reg["widget_count"] == 35  # P7-1 移除 alarm_bar (34)，P7-G1.5 新增真原生 operation_log_view (35)

    ir = make_empty_ir("P6控件全量校验")
    win = ir["windows"][0]
    for idx, grp in enumerate(WIDGET_CATALOG_7X35):
        for j, it in enumerate(grp["items"]):
            x1 = 10 + (j * 140) % 700
            y1 = 10 + (idx * 70) % 480
            win["widgets"].append(
                {
                    "id": f"t_{it['kind']}",
                    "kind": it["kind"],
                    "rect": [x1, y1, x1 + 120, y1 + 50],
                    "address": "LW100" if "lamp" not in it["kind"] else "LB10",
                    "props": {"label": it["label"], "text": it["label"], "font_size": 14},
                }
            )

    norm = normalize_ir(ir)
    spec, _ = _map_ir_to_superebpro_spec(norm)
    assert spec["schema"] == "superebpro.project.v1"
    assert len(spec["pages"][0]["objects"]) >= 12  # P7-1: 不再向 .cmtp 写入复杂控件假占位框


def test_p6_doc09_450_drivers_fused():
    res = query_plc_drivers(limit=500)
    assert res["official_count"] >= 450
    assert res["brands_count"] >= 160
    assert res["curated_count"] >= 14
    assert len(res["drivers"]) >= 450


def test_p6_bulk_refactor_3_modes():
    ir = make_empty_ir("重构测试")
    ir["windows"][0]["widgets"] = [
        {
            "id": "w1",
            "kind": "toggle_switch",
            "rect": [40, 40, 180, 90],
            "address": "LB100",
            "device": "Local HMI",
            "props": {"label": "启动", "write_address": "LB100", "font_size": 14},
        },
        {
            "id": "w2",
            "kind": "numeric_display",
            "rect": [220, 40, 360, 90],
            "address": "LW100",
            "device": "Local HMI",
            "props": {"font_size": 16},
        },
    ]

    # 1) replace_address 预演 + 执行
    prev = run_bulk_refactor(
        ir,
        mode="replace_address",
        params={"find": "LB100", "replace": "LB200", "include_write_addr": True},
        apply_changes=False,
    )
    assert prev["hit_count"] == 2
    applied = run_bulk_refactor(
        ir,
        mode="replace_address",
        params={"find": "LB100", "replace": "LB200", "include_write_addr": True},
        apply_changes=True,
    )
    assert applied["ir"]["windows"][0]["widgets"][0]["address"] == "LB200"
    assert applied["ir"]["windows"][0]["widgets"][0]["props"]["write_address"] == "LB200"

    # 2) switch_device
    sw = run_bulk_refactor(
        applied["ir"],
        mode="switch_device",
        params={"from_device": "Local HMI", "to_device": "Siemens_S7_1200"},
        apply_changes=True,
    )
    assert sw["hit_count"] == 2
    assert sw["ir"]["windows"][0]["widgets"][0]["device"] == "Siemens_S7_1200"

    # 3) batch_style
    st = run_bulk_refactor(
        sw["ir"],
        mode="batch_style",
        params={"font_delta": 2, "theme_id": "dark_screen"},
        apply_changes=True,
    )
    assert st["ir"]["windows"][0]["background"] == "#0F172A"
    assert st["ir"]["windows"][0]["widgets"][0]["props"]["font_size"] == 16


def test_p6_window_cloner_stepping_and_bounds():
    ir = make_empty_ir("克隆测试")
    ir["windows"][0]["widgets"] = [
        {"id": "btn1", "kind": "bit_switch", "rect": [20, 20, 140, 70], "address": "LB100", "props": {"label": "启停"}},
        {"id": "num1", "kind": "numeric_display", "rect": [160, 20, 280, 70], "address": "LW200", "props": {}},
        {"id": "m1", "kind": "bit_lamp", "rect": [300, 20, 420, 70], "address": "M50", "props": {}},
    ]
    res = clone_windows_batch(
        ir,
        source_window_id=10,
        count=3,
        title_pattern="伺服轴_{i}",
        bit_step=10,
        word_step=20,
    )
    assert res["created_count"] == 3
    w11 = next(w for w in res["ir"]["windows"] if w["id"] == 11)
    assert w11["title"] == "伺服轴_1"
    assert w11["widgets"][0]["address"] == "LB110"
    assert w11["widgets"][1]["address"] == "LW220"
    assert w11["widgets"][2]["address"] == "M60"

    # 超过 10~49 上限应被拦截
    with pytest.raises(ValueError):
        clone_windows_batch(ir, source_window_id=10, count=20) if False else clone_windows_batch(
            {
                **ir,
                "windows": ir["windows"] + [
                    {"id": i, "title": f"W{i}", "window_group": "normal", "widgets": []}
                    for i in range(11, 49)
                ],
            },
            source_window_id=10,
            count=2,
        )


def test_p6_4lang_extract_csv_autofit_and_lbl(tmp_path: Path):
    ir = make_empty_ir("四语标签测试")
    ir["windows"][0]["widgets"] = [
        {
            "id": "lbl_btn",
            "kind": "text",
            "rect": [10, 10, 100, 46],
            "props": {"text": "启动运行", "font_size": 16},
        }
    ]
    ex = extract_labels_from_ir(ir, scope="all_windows")
    assert ex["added"] == 1 and ex["bound"] == 1
    ir2 = ex["ir"]

    # 写入超长英文/韩文/日文，测试 CSV 往返与缩字适配
    csv_out = export_labels_csv_text(ir2)
    assert "zh_CN,en_US,ko_KR,ja_JP" in csv_out["csv_text"]
    patched_csv = "key,zh_CN,en_US,ko_KR,ja_JP\nstr_001,启动运行,Start Automatic Operation Now,자동 운전 시작,自動運転を開始\n"
    imp = import_labels_csv_text(ir2, patched_csv)
    ir3 = imp["ir"]
    ovs = detect_multilang_overflow(ir3)
    assert len(ovs) >= 1

    fit = auto_fit_label_overflow(ir3, min_font_size=10)
    assert fit["adjusted_count"] >= 1
    new_fs = fit["ir"]["windows"][0]["widgets"][0]["props"]["font_size"]
    assert 10 <= new_fs < 16

    lbl_res = export_lbl_binary(fit["ir"], tmp_path / "labels_4lang.lbl")
    assert lbl_res["ok"] is True
    assert lbl_res["bytes"] > 0
    assert lbl_res["readback_count"] == 1


def test_p6_zero_cdn_and_html_demo(tmp_path: Path):
    fe_dir = STUDIO_ROOT / "frontend"
    for p in fe_dir.iterdir():
        if p.suffix.lower() in (".html", ".js", ".css"):
            txt = p.read_text(encoding="utf-8", errors="ignore").lower()
            assert "http://" not in txt and "https://" not in txt, f"发现外链: {p.name}"

    ir = make_empty_ir("P6零外链演示")
    ir["windows"][0]["widgets"] = [
        {"id": "js1", "kind": "js_object", "rect": [20, 20, 240, 120], "props": {}},
        {"id": "sl1", "kind": "slider", "rect": [20, 210, 240, 256], "address": "LW100", "props": {"label": "速度"}},
    ]
    res = export_html_demo(ir, tmp_path / "p6_demo.html")
    assert res["ok"] is True and res["zero_cdn"] is True
    html_txt = (tmp_path / "p6_demo.html").read_text(encoding="utf-8")
    assert "JS 脚本元件 (0x68)" in html_txt
    assert "L3 한국어" in html_txt and "L4 日本語" in html_txt
