# -*- coding: utf-8 -*-
"""P7-F3 单元测试：4 语种防串列、5 大核心工程库大批量扩容回读、pt=50 lb[1]=bg 修白、原厂分辨率模板选型与零 CDN。"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from studio.backend.native_style_engine import NATIVE_THEME_PRESETS, hex_to_colorref
from studio.backend.plugins.weintek_ebpro import (
    WeintekEbproPlugin,
    _map_ir_subsystems_to_superebpro,
    _resolve_template_for_resolution,
)
from studio.backend.paths import resolve_superebpro_python
from studio.tests.test_studio_p7 import _make_p7_native_ir

ROOT = Path(__file__).resolve().parents[2]
SUPEREBPRO_PY = resolve_superebpro_python()


def _make_p7f3_bulk_ir() -> dict:
    ir = _make_p7_native_ir()
    ir["project"]["theme"] = "weintek_blue"
    sub = ir["subsystems"]

    # 1) 30 条 4 语种文本库（故意含空 ko_KR 验证不串列）
    sub["strings"] = [
        {
            "key": f"lbl_item_{i:02d}",
            "zh_CN": f"标签{i:02d}",
            "en_US": f"Label_{i:02d}",
            "ko_KR": "" if i % 5 == 0 else f"라벨{i:02d}",
            "ja_JP": f"ラベル{i:02d}",
        }
        for i in range(30)
    ]

    # 2) 3 张配方表 × 6 列 × 10 条记录（共 30 条记录）
    cols = [
        {"name": "Speed", "type": "uint16"},
        {"name": "Offset", "type": "int16"},
        {"name": "LotID", "type": "uint32"},
        {"name": "Temp", "type": "float32"},
        {"name": "Pressure", "type": "float32"},
        {"name": "Mode", "type": "uint16"},
    ]
    sub["recipes"] = [
        {
            "name": f"RecipeTable_{t + 1}",
            "columns": cols,
            "records": [
                {
                    "Speed": 100 + t * 10 + r,
                    "Offset": -5 + r,
                    "LotID": 20260000 + t * 100 + r,
                    "Temp": round(80.5 + t + r * 0.5, 1),
                    "Pressure": round(1.2 + r * 0.1, 2),
                    "Mode": r % 3,
                }
                for r in range(10)
            ],
        }
        for t in range(3)
    ]

    # 3) 5 个资料取样表 × 4 通道（共 20 通道，混合定时与位触发）
    sub["sampling"] = [
        {
            "name": f"DataLog_{i + 1}",
            "address": f"LW{200 + i * 20}",
            **(
                {"trigger_address": f"LB{300 + i}"}
                if i % 2 == 1
                else {"interval_sec": 1.0 + i * 0.5}
            ),
            "channels": [
                {"name": f"CH{c + 1}", "type": ("float32" if c < 2 else "uint16")}
                for c in range(4)
            ],
        }
        for i in range(5)
    ]

    # 4) 30 条报警事件（bit + word gt/lt/eq + ack_address）
    alarms = []
    for i in range(15):
        alarms.append(
            {
                "kind": "bit",
                "address": f"LB{500 + i}",
                "ack_address": f"LB{600 + i}",
                "message": f"位报警事件_{i:02d}",
                "trigger_on": True,
            }
        )
    conds = ("gt", "lt", "eq")
    for i in range(15):
        alarms.append(
            {
                "kind": "word",
                "address": f"LW{500 + i}",
                "condition": conds[i % 3],
                "threshold": 50 + i * 5,
                "message": f"字报警事件_{i:02d}",
            }
        )
    sub["alarms"] = alarms
    return ir


def test_p7f3_labels_4lang_fixed_slots_no_shift():
    ir = _make_p7f3_bulk_ir()
    mapped, _ = _map_ir_subsystems_to_superebpro(ir)
    assert len(mapped["labels"]) == 30
    for row in mapped["labels"]:
        assert len(row["texts"]) == 4, f"标签 {row['name']} 语种槽位不是 4 列: {row['texts']}"
    # 第 0 条 ko_KR 为空时，不得把 ja_JP 顶进槽位 [2]
    row0 = mapped["labels"][0]
    assert row0["texts"][0] == "标签00"
    assert row0["texts"][1] == "Label_00"
    assert row0["texts"][2] == "标签00"  # 占位而非 ラベル00
    assert row0["texts"][3] == "ラベル00"


def test_p7f3_bulk_5subsystems_export_and_readback(tmp_path: Path):
    ir = _make_p7f3_bulk_ir()
    ir["windows"][0]["widgets"] = [
        {"id": "w_btn", "kind": "bit_switch", "rect": [20, 14, 128, 60], "address": "LB100", "props": {"label": "启停"}},
        {"id": "w_evt", "kind": "event_display", "rect": [516, 74, 1004, 264], "props": {}},
    ]
    plugin = WeintekEbproPlugin()
    out_cmtp = tmp_path / "p7f3_bulk.cmtp"
    res = plugin.export_editable(ir, out_cmtp)
    assert res["ok"] is True
    sub = res["subsystems_summary"]
    assert sub["labels"] == 30
    assert sub["recipes"] == 3
    assert sub["datalogs"] == 5
    assert sub["alarms"] >= 30  # 模板自带 1 条默认报警 + 30 条写入 = 31
    assert sub["macros"] >= 1
    assert sub["ports"] >= 1

    # 回读验证 event_display (pt=50) lb[1] == bg (#FFFFFF) 防深藏青
    blue_bg_cr = hex_to_colorref(NATIVE_THEME_PRESETS["weintek_blue"]["bg_color"])
    code = f"""
import json
from pathlib import Path
from emtp_toolkit.crypto import decrypt
from emtp_toolkit.carchive import CArchiveReader
from emtp_toolkit.objects import CBaseObjectData
plain = decrypt(Path({str(out_cmtp)!r}))
idx = plain.find(b'\\x01\\x80\\x32\\xff\\xfe\\xff', 5900000)
assert idx >= 0
raw = plain[idx+2:]
r = CArchiveReader(raw[341:], archive_version=492)
r.is_cmt_model = True
b = CBaseObjectData.read_from(r, use_label_lib=0)
print(json.dumps({{'lb1': int(b.state_labels[1].text_color), 'lb0': int(b.state_labels[0].text_color)}}))
"""
    proc = subprocess.run([str(SUPEREBPRO_PY), "-c", code], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert proc.returncode == 0, proc.stderr or proc.stdout
    info = json.loads(proc.stdout.strip().splitlines()[-1])
    assert info["lb1"] == blue_bg_cr


def test_p7f3_template_resolution_matcher_and_fallback():
    p1024 = _resolve_template_for_resolution(1024, 600)
    assert p1024.is_file() and p1024.suffix.lower() == ".cmtp"
    # 极端未命中分辨率优雅回退默认模板不报错
    p_fb = _resolve_template_for_resolution(9999, 9999)
    assert p_fb.is_file()


def test_p7f3_frontend_zero_cdn():
    fe_dir = ROOT / "studio" / "frontend"
    hits = []
    for p in fe_dir.rglob("*"):
        if p.is_file() and p.suffix.lower() in {".html", ".js", ".css"} and "node_modules" not in p.parts:
            txt = p.read_text(encoding="utf-8", errors="ignore")
            if "http://" in txt or "https://" in txt:
                hits.append(str(p.relative_to(ROOT)))
    assert hits == [], f"发现外链 CDN: {hits}"
