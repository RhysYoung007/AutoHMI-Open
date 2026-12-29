# -*- coding: utf-8 -*-
"""P7D-1：基于真实 MFC CPartObject 0x8001 类标签精确边界提取 5 套 fmt=492 扁平真原生 Profile。

严禁按整百偏移或旧长度估算！每个对象的 [start, end) 必须满足：
  - 前导 2 字节为真实 0x8001 (01 80) CPartObject 类标签；
  - 相邻对象严格首尾相接（obj[i].end_offset + 2 == obj[i+1].start_offset）；
  - 无重叠、无截断、无相邻对象残留字节。
"""
from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path
from typing import Any

ROOT = Path(r"C:/Path/To/AutoHMI-Open")
MASTER = ROOT / "experiments" / "samples" / "flat_native_master.cmtp"
OUT_DIR = ROOT / "studio" / "backend" / "data" / "native_profiles"

# 经 parse_win10_mfc_exact.py 与 identify_5_objs.py 实证的 window 10 连续 0x8001 CPartObject 表
EXACT_WIN10_OBJECTS: list[dict[str, Any]] = [
    {
        "kind": "alarm_display",
        "part_type": 38,
        "start_offset": 6098734,
        "end_offset": 6100091,
        "rect_offset": 905,
        "default_rect": [68, 122, 508, 302],
        "binding_hints": {
            "style": "flat (3D 银边已去除，含 Events 标题)",
            "italic": False,
            "caption_text": "Events @357 (7B ASCII)",
            "category_range": "uncalibrated",
            "bg_header_text_grid": "uncalibrated (via alarm_profile 4-color)",
        },
    },
    {
        "kind": "event_display",
        "part_type": 57,
        "start_offset": 6100093,
        "end_offset": 6115596,
        "rect_offset": 413,
        "default_rect": [603, 23, 902, 222],
        "binding_hints": {
            "device_ref": "MainPLC (UTF-16LE @52)",
            "datalog_index": "uncalibrated",
            "style": "flat_native_master_win10",
        },
    },
    {
        "kind": "trend_display",
        "part_type": 41,
        "start_offset": 6115598,
        "end_offset": 6122533,
        "rect_offset": 2611,
        "default_rect": [640, 230, 939, 429],
        "binding_hints": {
            "device_ref": "MainPLC (UTF-16LE @44)",
            "datalog_index": "uncalibrated",
            "nested_decl": "CTrendLimit @6866 (对象内显式声明)",
        },
    },
    {
        "kind": "recipe_view",
        "part_type": 48,
        "start_offset": 6122535,
        "end_offset": 6123685,
        "rect_offset": 368,
        "default_rect": [80, 323, 379, 372],
        "binding_hints": {
            "device_ref": "MainPLC (UTF-16LE @52)",
            "recipe_name": "uncalibrated",
        },
    },
    {
        "kind": "history_data_display",
        "part_type": 67,
        "start_offset": 6123687,
        "end_offset": 6138315,
        "rect_offset": 374,
        "default_rect": [45, 395, 344, 594],
        "binding_hints": {
            "device_ref": "MainPLC (UTF-16LE @282)",
            "caption_offset": 312,
            "datalog_index": "uncalibrated",
        },
    },
]


def scan_explicit_mfc_decls(buf: bytes) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    pos = 0
    while True:
        idx = buf.find(b"\xff\xff\x01\x00", pos)
        if idx < 0:
            break
        pos = idx + 4
        if idx + 6 <= len(buf):
            nlen = struct.unpack_from("<H", buf, idx + 4)[0]
            if 3 <= nlen <= 48 and idx + 6 + nlen <= len(buf):
                raw = buf[idx + 6 : idx + 6 + nlen]
                if all(32 <= b < 127 for b in raw) and raw[:1].isalpha():
                    out.append({"offset": idx, "class_name": raw.decode("ascii")})
    return out


def scan_implicit_mfc_refs(buf: bytes) -> list[dict[str, Any]]:
    refs: list[dict[str, Any]] = []
    for i in range(len(buf) - 5):
        val = struct.unpack_from("<H", buf, i)[0]
        if 0x8001 <= val <= 0x8020 and buf[i + 2 : i + 5] == b"\xff\xfe\xff":
            refs.append({"offset": i, "tag": f"0x{val:04x}"})
    return refs


def main() -> int:
    from emtp_toolkit.crypto import decrypt, parse_container

    meta_c = parse_container(MASTER.read_bytes())
    assert meta_c.get("format") == 492, f"母版 format 不是 492: {meta_c}"
    plain = decrypt(MASTER)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    # 1) 严格证明相邻对象首尾严丝合缝（每个前导均为 0x8001 CPartObject 标签）
    for i, spec in enumerate(EXACT_WIN10_OBJECTS):
        s, e = spec["start_offset"], spec["end_offset"]
        assert plain[s - 2 : s] == b"\x01\x80", f"{spec['kind']} 前导不是 0x8001: {plain[s-2:s].hex()}"
        assert plain[s] == spec["part_type"], f"{spec['kind']} part_type 不符: {plain[s]} != {spec['part_type']}"
        assert plain[s + 1 : s + 4] == b"\xff\xfe\xff", f"{spec['kind']} 缺少 CPartObject ff fe ff 头"
        if i + 1 < len(EXACT_WIN10_OBJECTS):
            nxt_s = EXACT_WIN10_OBJECTS[i + 1]["start_offset"]
            assert e + 2 == nxt_s, f"对象间存在间隙或重叠: {spec['kind']} end={e}, next start={nxt_s}"
    # 末尾也必须紧接下一个真实 CPartObject (window bg part_type=45 @6138317)
    last_e = EXACT_WIN10_OBJECTS[-1]["end_offset"]
    assert plain[last_e : last_e + 3] == b"\x01\x80\x2d", f"末对象后未紧接 0x8001 背景对象(0x2d): {plain[last_e:last_e+6].hex()}"

    # 2) 提取并写出 5 套精确 .bin + .json
    for spec in EXACT_WIN10_OBJECTS:
        kind = spec["kind"]
        s, e = spec["start_offset"], spec["end_offset"]
        blob = plain[s:e]
        r_off = spec["rect_offset"]
        parsed_rect = list(struct.unpack_from("<4i", blob, r_off))
        assert parsed_rect == spec["default_rect"], f"{kind} rect 校验失败: {parsed_rect} != {spec['default_rect']}"

        explicit = scan_explicit_mfc_decls(blob)
        implicit = scan_implicit_mfc_refs(blob)
        nested_names = [x["class_name"] for x in explicit]

        bp = OUT_DIR / f"{kind}_flat_492.bin"
        jp = OUT_DIR / f"{kind}_flat_492.json"
        bp.write_bytes(blob)

        meta = {
            "schema": "studio.native_profile.v2",
            "kind": kind,
            "format": 492,
            "source_master": "experiments/samples/flat_native_master.cmtp",
            "leading_class_tag": "0x8001",
            "start_offset": s,
            "end_offset": e,
            "bytes": len(blob),
            "sha256": hashlib.sha256(blob).hexdigest(),
            "part_type": spec["part_type"],
            "rect_offset": r_off,
            "default_rect": parsed_rect,
            "nested_mfc_classes": nested_names,
            "explicit_mfc_decls": explicit,
            "implicit_mfc_refs": implicit,
            "needs_class_remap": len(nested_names) > 0 or len(implicit) > 0,
            "binding_hints": spec["binding_hints"],
        }
        jp.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        print(
            f"EXACT {kind:22s} | pt={spec['part_type']:2d} | [{s}, {e}) | {len(blob):6,d} B | "
            f"rect@{r_off}={parsed_rect} | nested={nested_names} | implicit={implicit}"
        )

    print("ALL 5 EXACT BOUNDARIES CONTIGUOUS & VERIFIED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
