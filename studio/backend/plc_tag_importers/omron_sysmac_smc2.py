# -*- coding: utf-8 -*-
"""欧姆龙 Sysmac Studio (.smc2) 离线变量表直读解析器（ZIP + [SLWD + .oem，P7）。"""
from __future__ import annotations

import re
import zipfile
from pathlib import Path
from typing import Any

# [SLWD 常见行形态：+GN=VAR\tGVT=GlobalVariables\tN=xxx\tD=BOOL\t... 或包含制表符/键值对
_KV_RE = re.compile(r"(N|D|G|AT|R|NP|CMT|V)=([^\t\r\n]*)")
_IEC_SIMPLE_TYPES = {"BOOL", "BYTE", "WORD", "DWORD", "LWORD", "SINT", "USINT", "INT", "UINT", "DINT", "UDINT", "LINT", "ULINT", "REAL", "LREAL", "STRING", "TIME"}


def parse_omron_smc2(path: str | Path) -> dict[str, Any]:
    from . import make_tag

    p = Path(path).resolve()
    tags: list[dict[str, Any]] = []
    seen: set[str] = set()
    version = "unknown"
    slwd_files = 0
    oem_files = 0

    with zipfile.ZipFile(p, "r") as zf:
        names = zf.namelist()
        for nm in names:
            low = nm.lower()
            if low.endswith(".oem"):
                oem_files += 1
                try:
                    txt = zf.read(nm).decode("utf-8", errors="ignore")
                    vm = re.search(r"Version\s*[:=]\s*([0-9.]+)", txt, re.IGNORECASE)
                    if vm and version == "unknown":
                        version = vm.group(1)
                except Exception:
                    pass
                continue
            try:
                raw = zf.read(nm)
            except Exception:
                continue
            if b"[SLWD" not in raw:
                continue
            slwd_files += 1
            text = raw.decode("utf-8", errors="ignore")
            for ln in text.splitlines():
                if not ln.startswith("+GN=VAR") and "\tN=" not in ln and "\tD=" not in ln:
                    continue
                kv = dict(_KV_RE.findall(ln))
                tname = kv.get("N", "").strip()
                dtype = kv.get("D", "").strip()
                if not tname or not dtype or tname in seen:
                    continue
                seen.add(tname)
                np_val = kv.get("NP", "").strip().upper()
                acc = "RO" if np_val in ("INPUT", "READONLY") else "RW"
                cmt = kv.get("CMT", "").strip()
                tags.append(
                    make_tag(
                        brand="Omron",
                        protocol="EtherNet/IP (NJ/NX Series)",
                        source_file=p.name,
                        project_version=version,
                        tag_name=tname,
                        data_type=dtype,
                        ebpro_driver_id=445,
                        struct_path=kv.get("G", "").strip(),
                        access=acc,
                        comment=cmt,
                    )
                )

    return {
        "ok": True,
        "brand": "Omron",
        "protocol": "EtherNet/IP (NJ/NX Series)",
        "source_file": p.name,
        "project_version": version,
        "slwd_file_count": slwd_files,
        "oem_file_count": oem_files,
        "ebpro_driver_id": 445,
        "tag_count": len(tags),
        "tags": tags,
    }
