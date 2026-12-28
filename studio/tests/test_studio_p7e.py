# -*- coding: utf-8 -*-
"""P7-E 单元测试：动态参数化样式引擎（双主题字节差异、CBaseObjectData 回读、前缀等长去启动、pt=57 归位、零 CDN）。"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from studio.backend.native_profiles import load_flat_native_profile
from studio.backend.native_style_engine import (
    NATIVE_THEME_PRESETS,
    hex_to_colorref,
    patch_prefix_inplace,
    resolve_native_style,
)
from studio.backend.plugins.weintek_ebpro import (
    FLAT_DIRECT_INSERT_KIND_MAP,
    NATIVE_OFFLINE_KINDS,
    PENDING_NATIVE_INJECTION_KINDS,
    WeintekEbproPlugin,
)
from studio.backend.paths import resolve_superebpro_python
from studio.tests.test_studio_p7 import _make_p7_native_ir

ROOT = Path(__file__).resolve().parents[2]
SUPEREBPRO_PY = resolve_superebpro_python()


def _make_p7e_ir(theme: str = "weintek_blue") -> dict:
    ir = _make_p7_native_ir()
    ir["project"]["theme"] = theme
    ir["windows"][0]["widgets"] = [
        {"id": "w_btn", "kind": "bit_switch", "rect": [24, 18, 156, 70], "address": "LB100", "props": {"label": "启停"}},
        {"id": "w_alm", "kind": "alarm_display", "rect": [24, 88, 496, 290], "props": {"caption": "Alarms "}},
        {"id": "w_his", "kind": "history_data_display", "rect": [520, 88, 1000, 290], "props": {"datalog_index": 0}},
        {"id": "w_trd", "kind": "trend_display", "rect": [24, 310, 560, 576], "address": "LW100", "props": {"title": "趋势"}},
        {"id": "w_rcp", "kind": "recipe_view", "rect": [584, 310, 1000, 440], "props": {"recipe_name": "CoatingRecipe"}},
    ]
    return ir


def test_p7e_dual_theme_real_diff_and_cbase_readback(tmp_path: Path):
    plugin = WeintekEbproPlugin()
    blue_cmtp = tmp_path / "p7e_blue.cmtp"
    dark_cmtp = tmp_path / "p7e_dark.cmtp"

    res_b = plugin.export_editable(_make_p7e_ir("weintek_blue"), blue_cmtp)
    res_d = plugin.export_editable(_make_p7e_ir("dark_industrial"), dark_cmtp)
    assert res_b["ok"] is True and res_d["ok"] is True
    assert res_b["flat_direct_insert_count"] == 4
    assert res_d["flat_direct_insert_count"] == 4

    blue_hdr_cr = hex_to_colorref(NATIVE_THEME_PRESETS["weintek_blue"]["header_bg"])
    dark_hdr_cr = hex_to_colorref(NATIVE_THEME_PRESETS["dark_industrial"]["header_bg"])

    # 在 superebpro venv 中解密对比并回读 CBaseObjectData 验证字体/无斜体/颜色/CTrendLimit
    code = f"""
import json
from pathlib import Path
from emtp_toolkit.crypto import decrypt
from emtp_toolkit.carchive import CArchiveReader
from emtp_toolkit.objects import CBaseObjectData

pb = decrypt(Path({str(blue_cmtp)!r}))
pd = decrypt(Path({str(dark_cmtp)!r}))
assert pb != pd, "双主题解密流完全相同！"

def inspect_obj(buf, marker, base_off_from_obj):
    idx = buf.find(marker, 5900000)
    assert idx >= 0, f"未找到对象 {{marker.hex()}}"
    raw = buf[idx + 2:]
    r = CArchiveReader(raw[base_off_from_obj:], archive_version=492)
    r.is_cmt_model = True
    b = CBaseObjectData.read_from(r, use_label_lib=0)
    return {{
        "fonts": sorted(set(lb.font_name for lb in b.state_labels if lb.font_name)),
        "italic_count": sum(1 for lb in b.state_labels if int(lb.style_flags) & 0x2),
        "text_colors": sorted(set(hex(int(lb.text_color)) for lb in b.state_labels)),
        "lb_colors_head": [int(lb.text_color) for lb in b.state_labels[:7]],
        "state_colors": [list(p) for p in b.state_colors],
        "trend_limits": len(getattr(b, "trend_limits_308", None) or []),
    }}

out = {{
    "blue_bytes_diff": pb != pd,
    "blue_alarm": inspect_obj(pb, b"\\x01\\x80\\x26\\xff\\xfe\\xff", 874),
    "dark_alarm": inspect_obj(pd, b"\\x01\\x80\\x26\\xff\\xfe\\xff", 874),
    "blue_history": inspect_obj(pb, b"\\x01\\x80\\x39\\xff\\xfe\\xff", 382),
    "blue_trend": inspect_obj(pb, b"\\x01\\x80\\x29\\xff\\xfe\\xff", 2580),
    "blue_recipe": inspect_obj(pb, b"\\x01\\x80\\x43\\xff\\xfe\\xff", 336),
}}
print(json.dumps(out, ensure_ascii=False))
"""
    proc = subprocess.run([str(SUPEREBPRO_PY), "-c", code], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert proc.returncode == 0, f"回读失败: {proc.stderr or proc.stdout}"
    data = json.loads(proc.stdout.strip().splitlines()[-1])

    assert data["blue_bytes_diff"] is True
    for key in ("blue_alarm", "dark_alarm", "blue_trend", "blue_recipe"):
        info = data[key]
        assert info["fonts"] == ["微软雅黑"], f"{key} 字体异常: {info['fonts']}"
        assert info["italic_count"] == 0, f"{key} 仍含斜体!"
    # P7-E4: pt=57 仅改 lb[0,1,3,4,5] 字体为微软雅黑，100% 保留 lb[2] 与 lb[6..255] 原厂配置槽（含原 Droid Sans Fallback）
    assert "微软雅黑" in data["blue_history"]["fonts"]
    assert data["blue_history"]["italic_count"] == 0

    # 主题色精准匹配 + 无浅青/刺眼蓝残留
    assert data["blue_alarm"]["state_colors"][1][0] == blue_hdr_cr
    assert data["dark_alarm"]["state_colors"][1][0] == dark_hdr_cr
    assert data["blue_history"]["state_colors"][0][0] == blue_hdr_cr
    assert "0xffffc0" not in [hex(p[0]) for p in data["blue_history"]["state_colors"]]
    assert "0xff0000" not in data["blue_history"]["text_colors"]
    # P7-E4: pt=57 lb[0..1]==fg_body(#0F172A)，lb[3..5]==hdr_bg(#005BAC != bg)，lb[2]/lb[6] 保持原值不动 (0xf0f0f0 / 0xe0d0c0)
    blue_bg_cr = hex_to_colorref(NATIVE_THEME_PRESETS["weintek_blue"]["bg_color"])
    blue_fg_body_cr = hex_to_colorref(NATIVE_THEME_PRESETS["weintek_blue"]["text_color"])
    assert data["blue_history"]["lb_colors_head"][0] == blue_fg_body_cr
    assert data["blue_history"]["lb_colors_head"][1] == blue_fg_body_cr
    assert data["blue_history"]["lb_colors_head"][2] == 0xF0F0F0
    assert data["blue_history"]["lb_colors_head"][3] == blue_hdr_cr
    assert data["blue_history"]["lb_colors_head"][3] != blue_bg_cr
    assert data["blue_history"]["lb_colors_head"][6] == 0xE0D0C0
    # P7-F4: 真 PART_RECIPE_VIEW (pt=67) lb[3]==bg(#FFFFFF), lb[0]==fg_body(#0F172A)
    assert data["blue_recipe"]["lb_colors_head"][3] == blue_bg_cr
    assert data["blue_recipe"]["lb_colors_head"][0] == blue_fg_body_cr
    # CTrendLimit 完整保留
    assert data["blue_trend"]["trend_limits"] == 1


def test_p7e_prefix_equal_length_and_clear_lbl_start_collision():
    st = resolve_native_style("weintek_blue", {"caption": "Alarms "})
    for kind, base_off in (
        ("alarm_display", 874),
        ("history_data_display", 382),
        ("trend_display", 2580),
        ("recipe_view", 337),
    ):
        loaded = load_flat_native_profile(kind)
        assert loaded is not None
        prefix = loaded["blob"][:base_off]
        new_prefix, audit = patch_prefix_inplace(kind, prefix, st)
        assert len(new_prefix) == len(prefix)
        assert audit["prefix_len_unchanged"] is True
        if kind == "alarm_display":
            assert b"\x00\xff\x00\x00" not in new_prefix
            assert audit["label_lib_flags_cleared"] >= 3
            assert audit["caption_patched"] is True


def test_p7e_pt57_reclassified_to_history_data_display(tmp_path: Path):
    loaded_h = load_flat_native_profile("history_data_display")
    loaded_e = load_flat_native_profile("event_display")
    assert loaded_h is not None and loaded_e is not None
    assert loaded_h["meta"]["part_type"] == 57
    assert loaded_h["meta"]["kind"] == "history_data_display"
    assert loaded_e["meta"]["part_type"] == 50  # P7-F2: 真 event_display (pt=50) 已独立归位

    assert "history_data_display" in NATIVE_OFFLINE_KINDS
    assert FLAT_DIRECT_INSERT_KIND_MAP["history_data_display"] == "history_data_display"
    assert FLAT_DIRECT_INSERT_KIND_MAP["event_display"] == "event_display"
    assert "history_data_display" not in PENDING_NATIVE_INJECTION_KINDS

    plugin = WeintekEbproPlugin()
    res = plugin.export_editable(_make_p7e_ir("weintek_blue"), tmp_path / "p7e_rep.cmtp")
    rep = res["widget_export_report"]
    assert rep["fake_placeholder_count"] == 0
    assert rep["pending_offline_profiles_count"] == 0
    assert rep["native_offline_count"] == 5


def test_p7e_frontend_style_panel_and_zero_cdn():
    fe_dir = ROOT / "studio" / "frontend"
    assert (fe_dir / "app.js").is_file()
    assert (fe_dir / "index.html").is_file()

    hits = []
    for p in fe_dir.rglob("*"):
        if p.is_file() and p.suffix.lower() in {".html", ".js", ".css"} and "node_modules" not in p.parts:
            txt = p.read_text(encoding="utf-8", errors="ignore")
            if "http://" in txt or "https://" in txt:
                hits.append(str(p.relative_to(ROOT)))
    assert hits == [], f"发现外链 CDN: {hits}"
