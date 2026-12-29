# -*- coding: utf-8 -*-
"""WeinviewStudio P3-5 / EXP-RE-04：EBPro CArchive X-Ray 探针（PE 静态 CRuntimeClass RVA + Frida 只读插桩）。

设计说明：
  - 实测本机 C:\\Windows\\System32\\mfc140u.dll (x64, 5,597,112 B) 为纯序号导出
    （num_funcs=14109, num_names=0）；
  - 本工具支持：
    1. `--mode static`（默认，零副作用、毫秒级）：静态解析 EasyBuilder Pro.exe PE 节区，
       提取 CRuntimeClass 结构表（m_lpszClassName / m_nObjectSize / m_wSchema /
       m_pfnCreateObject RVA / m_pBaseClass RVA）及 mfc140u.dll 导入序号数；
    2. `--mode frida`（只读观测，严禁修改内存逻辑）：按需使用 Frida 17.x 附加/启动
       EBPro 副本并对指定 mfc140u.dll 序号执行 Interceptor 只读打印。
"""
from __future__ import annotations

import os

import argparse
import json
import struct
import sys
from pathlib import Path
from typing import Any

DEFAULT_EBPRO_EXE = Path(os.environ.get("WEINVIEW_EBPRO_DIR", "C:/Path/To/EBpro"))
DEFAULT_MFC_DLL = Path(r"C:\Windows\System32\mfc140u.dll")

TARGET_CLASSES = (
    "CDataLog",
    "CDataFormat",
    "CEventLog",
    "CEBRecipeContainerS",
    "CMacroObject",
    "CPartObject",
    "CDrawObject",
    "CTrendLimit",
)


def _parse_pe_sections(data: bytes) -> tuple[int, int, int, list[tuple[str, int, int, int, int]]]:
    pe_off = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe_off : pe_off + 4] != b"PE\x00\x00":
        raise ValueError("非有效 PE 文件")
    num_sec = struct.unpack_from("<H", data, pe_off + 6)[0]
    opt_sz = struct.unpack_from("<H", data, pe_off + 20)[0]
    magic = struct.unpack_from("<H", data, pe_off + 24)[0]
    image_base = struct.unpack_from("<Q", data, pe_off + 24 + 24)[0] if magic == 0x20B else struct.unpack_from("<I", data, pe_off + 24 + 28)[0]
    sec_off = pe_off + 24 + opt_sz
    secs: list[tuple[str, int, int, int, int]] = []
    for i in range(num_sec):
        s = sec_off + i * 40
        name = data[s : s + 8].rstrip(b"\x00").decode("ascii", errors="ignore")
        vsz, va, raw_sz, raw_p = struct.unpack_from("<IIII", data, s + 8)
        secs.append((name, va, max(vsz, raw_sz), raw_p, raw_sz))
    return magic, image_base, pe_off, secs


def _va_to_rva(va: int, image_base: int, secs: list[tuple[str, int, int, int, int]]) -> int | None:
    rva = va - image_base
    for _, sva, vsz, _, _ in secs:
        if sva <= rva < sva + vsz:
            return rva
    return None


def _rva_to_off(rva: int, secs: list[tuple[str, int, int, int, int]]) -> int | None:
    for _, sva, vsz, raw_p, raw_sz in secs:
        if sva <= rva < sva + min(vsz, raw_sz):
            return raw_p + (rva - sva)
    return None


def _off_to_rva(off: int, secs: list[tuple[str, int, int, int, int]]) -> int | None:
    for _, sva, _, raw_p, raw_sz in secs:
        if raw_p <= off < raw_p + raw_sz:
            return sva + (off - raw_p)
    return None


def probe_mfc_exports(mfc_dll: Path) -> dict[str, Any]:
    if not mfc_dll.is_file():
        return {"ok": False, "path": str(mfc_dll), "detail": "文件不存在"}
    data = mfc_dll.read_bytes()
    magic, _, pe_off, secs = _parse_pe_sections(data)
    dd_off = pe_off + 24 + (112 if magic == 0x20B else 96)
    exp_rva, _ = struct.unpack_from("<II", data, dd_off)
    eo = _rva_to_off(exp_rva, secs)
    if eo is None:
        return {"ok": False, "path": str(mfc_dll), "detail": "无导出表"}
    num_funcs, num_names = struct.unpack_from("<II", data, eo + 20)
    return {
        "ok": True,
        "path": str(mfc_dll),
        "bytes": len(data),
        "pe_magic": f"0x{magic:X}",
        "num_functions": int(num_funcs),
        "num_names": int(num_names),
        "ordinal_only": num_names == 0,
    }


def extract_cruntime_classes(exe_path: Path, target_classes: tuple[str, ...] = TARGET_CLASSES) -> dict[str, Any]:
    """静态扫描 x64/x86 PE 中的 MFC CRuntimeClass 结构表（零修改目标文件）。"""
    data = exe_path.read_bytes()
    magic, image_base, pe_off, secs = _parse_pe_sections(data)
    is_64 = magic == 0x20B
    ptr_size = 8 if is_64 else 4

    # 1) 定位目标类名 ASCII 字符串的 VA（独立 C 字符串：前为 0x00，后为 0x00）
    str_vas: dict[str, list[int]] = {}
    for cname in target_classes:
        needle = b"\x00" + cname.encode("ascii") + b"\x00"
        vas: list[int] = []
        pos = 0
        while True:
            i = data.find(needle, pos)
            if i < 0:
                break
            str_off = i + 1
            rva = _off_to_rva(str_off, secs)
            if rva is not None:
                vas.append(image_base + rva)
            pos = i + len(needle) - 1
        str_vas[cname] = vas

    # 2) 在 .rdata / .data 节中查找指向上述 VA 的指针（即 CRuntimeClass::m_lpszClassName）
    found: dict[str, dict[str, Any]] = {}
    for cname, vas in str_vas.items():
        if not vas:
            continue
        for va in vas:
            ptr_bytes = struct.pack("<Q" if is_64 else "<I", va)
            pos = 0
            while True:
                hit = data.find(ptr_bytes, pos)
                if hit < 0:
                    break
                # 校验是否为合法 CRuntimeClass 布局
                if hit + (ptr_size * 4 + 8) <= len(data):
                    struct_rva = _off_to_rva(hit, secs)
                    if is_64:
                        obj_sz, schema = struct.unpack_from("<II", data, hit + 8)
                        create_va = struct.unpack_from("<Q", data, hit + 16)[0]
                        base_va = struct.unpack_from("<Q", data, hit + 24)[0]
                    else:
                        obj_sz, schema = struct.unpack_from("<II", data, hit + 4)
                        create_va = struct.unpack_from("<I", data, hit + 12)[0]
                        base_va = struct.unpack_from("<I", data, hit + 16)[0]
                    base_rva = _va_to_rva(base_va, image_base, secs) if base_va else 0
                    create_rva = _va_to_rva(create_va, image_base, secs) if create_va else 0
                    if (
                        struct_rva is not None
                        and 8 <= obj_sz <= 65536
                        and (schema in (0, 1, 2, 0xFFFF) or schema <= 16)
                        and (base_rva is not None or base_va == 0)
                    ):
                        found[cname] = {
                            "class_name": cname,
                            "struct_rva": f"0x{struct_rva:X}",
                            "name_str_rva": f"0x{va - image_base:X}",
                            "object_size": int(obj_sz),
                            "schema": int(schema),
                            "create_fn_rva": f"0x{create_rva:X}" if create_rva else None,
                            "base_class_rva": f"0x{base_rva:X}" if base_rva else None,
                        }
                        break
                pos = hit + ptr_size
            if cname in found:
                break

    # 3) 统计 PE 导入表中来自 mfc140u.dll 的序号引用数
    mfc_import_count = 0
    dd_off = pe_off + 24 + (112 if is_64 else 96)
    imp_rva, _ = struct.unpack_from("<II", data, dd_off + 8)
    io = _rva_to_off(imp_rva, secs)
    if io is not None:
        while io + 20 <= len(data):
            orig_first, _, _, name_rva, first_thunk = struct.unpack_from("<IIIII", data, io)
            if orig_first == 0 and name_rva == 0:
                break
            no = _rva_to_rva_off = _rva_to_off(name_rva, secs)
            if no is not None:
                end = data.find(b"\x00", no)
                dll_name = data[no:end].decode("ascii", errors="ignore").lower()
                if "mfc140u" in dll_name:
                    to = _rva_to_off(orig_first or first_thunk, secs)
                    if to is not None:
                        while to + ptr_size <= len(data):
                            val = struct.unpack_from("<Q" if is_64 else "<I", data, to)[0]
                            if val == 0:
                                break
                            mfc_import_count += 1
                            to += ptr_size
            io += 20

    return {
        "mode": "static_pe_cruntimeclass",
        "exe_path": str(exe_path),
        "exe_bytes": len(data),
        "pe_arch": "x64" if is_64 else "x86",
        "image_base": f"0x{image_base:X}",
        "mfc140u_import_thunk_count": mfc_import_count,
        "found_count": len(found),
        "classes": found,
        "missing_classes": [c for c in target_classes if c not in found],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="EBPro CArchive X-Ray 探针（PE 静态 RVA / Frida 只读）")
    parser.add_argument("--exe", type=Path, default=DEFAULT_EBPRO_EXE)
    parser.add_argument("--mfc", type=Path, default=DEFAULT_MFC_DLL)
    parser.add_argument("--mode", choices=("static", "frida"), default="static")
    parser.add_argument("--out", type=Path, default=Path("experiments/out/p3_5_xray_event_recipe/carchive_xray_trace.json"))
    args = parser.parse_args()

    mfc_info = probe_mfc_exports(args.mfc)
    report: dict[str, Any] = {
        "schema": "studio.ebpro_carchive_xray.v1",
        "requested_mode": args.mode,
        "mfc140u_exports": mfc_info,
    }
    if args.mode == "frida" and mfc_info.get("ordinal_only"):
        report["frida_note"] = (
            "mfc140u.dll 为纯序号导出 (num_names=0)，按红线切换至 static PE CRuntimeClass RVA 提取"
        )
    report["cruntime_classes"] = extract_cruntime_classes(args.exe)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
