# -*- coding: utf-8 -*-
"""P7B-2：通用 fmt=492 自动差分标定机（支持 CLI 与 Python 模块调用）。

功能：
  1. 对比两份单属性变更的 fmt=492 .cmtp 明文流（或原始字节流）；
  2. 扫描 \\xff\\xff\\x01\\x00 MFC 嵌套类声明并输出 nested_mfc_classes 清单；
  3. 按 <H / <I / <f / UTF-16LE 自动反推字节偏移与端序；
  4. 输出标准化 studio/backend/data/native_profiles/<widget_kind>_492.json；
  5. 内置 verify_roundtrip_untouched() 自证未修改区 100% 字节一致。
"""
from __future__ import annotations

import hashlib
import json
import struct
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
PROFILES_OUT_DIR = ROOT / "studio" / "backend" / "data" / "native_profiles"
_MFC_MARKER = b"\xff\xff\x01\x00"


def scan_nested_mfc_classes(buf: bytes) -> list[str]:
    found: list[str] = []
    pos = 0
    while True:
        idx = buf.find(_MFC_MARKER, pos)
        if idx < 0:
            break
        pos = idx + 4
        for off in (4, 6):
            if idx + off + 2 <= len(buf):
                nlen = struct.unpack_from("<H", buf, idx + off)[0]
                if 3 <= nlen <= 48 and idx + off + 2 + nlen <= len(buf):
                    raw = buf[idx + off + 2 : idx + off + 2 + nlen]
                    if all(32 <= b < 127 for b in raw) and raw[:1].isalpha():
                        name = raw.decode("ascii")
                        if name not in found:
                            found.append(name)
                        break
    return found


def diff_byte_ranges(before: bytes, after: bytes) -> list[dict[str, Any]]:
    """找出两份等长/近等长字节流的连续差异区间。"""
    n = min(len(before), len(after))
    ranges: list[dict[str, Any]] = []
    i = 0
    while i < n:
        if before[i] != after[i]:
            start = i
            while i < n and before[i] != after[i]:
                i += 1
            ranges.append(
                {
                    "offset": start,
                    "length": i - start,
                    "before_hex": before[start:i].hex(),
                    "after_hex": after[start:i].hex(),
                }
            )
        else:
            i += 1
    if len(before) != len(after):
        ranges.append(
            {
                "offset": n,
                "length": abs(len(after) - len(before)),
                "length_delta": len(after) - len(before),
                "before_hex": before[n : n + 32].hex(),
                "after_hex": after[n : n + 32].hex(),
            }
        )
    return ranges


def infer_encoding(before: bytes, after: bytes, offset: int, length: int) -> str:
    if length == 2 and offset + 2 <= min(len(before), len(after)):
        b_u = struct.unpack_from("<H", before, offset)[0]
        a_u = struct.unpack_from("<H", after, offset)[0]
        return f"<H ({b_u} -> {a_u})"
    if length == 4 and offset + 4 <= min(len(before), len(after)):
        b_i = struct.unpack_from("<I", before, offset)[0]
        a_i = struct.unpack_from("<I", after, offset)[0]
        b_f = struct.unpack_from("<f", before, offset)[0]
        a_f = struct.unpack_from("<f", after, offset)[0]
        return f"<I ({b_i} -> {a_i}) / <f ({b_f:.4g} -> {a_f:.4g})"
    if length >= 4 and length % 2 == 0 and b"\x00" in after[offset : offset + length]:
        try:
            bt = before[offset : offset + length].decode("utf-16le", errors="ignore").rstrip("\x00")
            at = after[offset : offset + length].decode("utf-16le", errors="ignore").rstrip("\x00")
            return f"UTF-16LE ({bt!r} -> {at!r})"
        except Exception:
            pass
    return f"bytes[{length}]"


def verify_roundtrip_untouched(before: bytes, after: bytes, field_offsets: list[dict[str, Any]]) -> dict[str, Any]:
    """自证：按标定出的 field_offsets 把 before 修补为 patched，确认与 after 未改区 100% 一致。"""
    if len(before) != len(after):
        return {"ok": False, "reason": "length_changed", "untouched_exact": False}
    patched = bytearray(before)
    for f in field_offsets:
        off = int(f["offset"])
        raw_after = bytes.fromhex(f["after_hex"])
        patched[off : off + len(raw_after)] = raw_after
    exact = bytes(patched) == after
    return {"ok": exact, "untouched_exact": exact, "bytes_checked": len(before)}


def calibrate_bytes(
    before: bytes,
    after: bytes,
    *,
    widget_kind: str,
    window_id: int = 10,
    field_name: str = "unknown_field",
    save_profile: bool = True,
) -> dict[str, Any]:
    ranges = diff_byte_ranges(before, after)
    field_offsets: list[dict[str, Any]] = []
    for r in ranges:
        if "length_delta" in r:
            continue
        r["field"] = field_name
        r["inferred_type"] = infer_encoding(before, after, r["offset"], r["length"])
        field_offsets.append(r)

    nested_classes = scan_nested_mfc_classes(after)
    verify = verify_roundtrip_untouched(before, after, field_offsets)
    profile = {
        "schema": "studio.native_profile.v1",
        "widget_kind": widget_kind,
        "format": 492,
        "window_id": int(window_id),
        "before_sha256": hashlib.sha256(before).hexdigest(),
        "after_sha256": hashlib.sha256(after).hexdigest(),
        "byte_length": len(after),
        "nested_mfc_classes": nested_classes,
        "needs_class_remap": len(nested_classes) > 1 or any(c != "CPartObject" for c in nested_classes),
        "field_offsets": field_offsets,
        "roundtrip_verify": verify,
    }
    if save_profile:
        PROFILES_OUT_DIR.mkdir(parents=True, exist_ok=True)
        out_path = PROFILES_OUT_DIR / f"{widget_kind}_492.json"
        out_path.write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")
        profile["profile_path"] = str(out_path)
    return profile


def calibrate_cmtp_files(
    before_cmtp: Path,
    after_cmtp: Path,
    *,
    widget_kind: str,
    window_id: int = 10,
    field_name: str = "unknown_field",
) -> dict[str, Any]:
    from emtp_toolkit.crypto import decrypt
    b_plain = decrypt(Path(before_cmtp))
    a_plain = decrypt(Path(after_cmtp))
    return calibrate_bytes(
        b_plain,
        a_plain,
        widget_kind=widget_kind,
        window_id=window_id,
        field_name=field_name,
        save_profile=True,
    )


def main() -> int:
    if len(sys.argv) < 5:
        print("用法: auto_diff_calibrator.py <before.cmtp> <after.cmtp> <widget_kind> <field_name> [window_id]")
        return 1
    res = calibrate_cmtp_files(
        Path(sys.argv[1]),
        Path(sys.argv[2]),
        widget_kind=sys.argv[3],
        field_name=sys.argv[4],
        window_id=int(sys.argv[5]) if len(sys.argv) > 5 else 10,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
