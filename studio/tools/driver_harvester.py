# -*- coding: utf-8 -*-
"""全自动驱动 DLL 真值收割机（P5，纯离线 Clean-Room 元数据提取）。

从本机 EBPro 6.10.02.497 的 `devicetype.def` 与 `driver/win32/*.dll` 批量收割
主流 Ethernet/TCP 绝对地址 PLC 驱动的：
  - driver_id、驱动全称、默认端口、默认站号、DLL/SO 名
  - 每个寄存器区的名称、reg_type (十进制/十六进制)、is_bit、is_word_bit、radix、地址范围

安全红线：仅保存结构化元数据 JSON 至 `studio/backend/data/harvested_drivers_497.json`，
绝不拷贝任何原厂 DLL 二进制文件。
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import os
from studio.backend.ebpro_env_probe import probe_ebpro_environment

ROOT = Path(__file__).resolve().parents[2]


def _resolve_ebpro_dir() -> Path:
    env_dir = os.environ.get("WEINVIEW_EBPRO_DIR", "").strip()
    if env_dir and Path(env_dir).is_dir():
        return Path(env_dir)
    info = probe_ebpro_environment()
    primary = info.get("primary_install") or {}
    if primary.get("install_dir"):
        return Path(primary["install_dir"])
    return Path(r"C:\EBpro")


EBPRO_DIR = _resolve_ebpro_dir()
DEVICETYPE_DEF = EBPRO_DIR / "devicetype.def"
DLL_DIR = EBPRO_DIR / "driver" / "win32"
OUT_JSON = ROOT / "studio" / "backend" / "data" / "harvested_drivers_497.json"

TARGET_BRAND_KEYWORDS = (
    "SIEMENS", "MITSUBISHI", "OMRON", "INOVANCE", "DELTA", "XINJE", "THINGET",
    "PANASONIC", "SCHNEIDER", "MODBUS", "ALLEN", "ROCKWELL", "COMPACTLOGIX",
    "KINCO", "FATEK", "HCFA", "LEADSHINE", "KDN", "BECKHOFF", "KEYENCE", "LSIS",
    "WECON", "YASKAWA", "FUJI", "TOSHIBA", "HITACHI", "AB_",
)

# P1-A / P0 已实机编译 0 错误签收的驱动 ID
ALREADY_VERIFIED_IDS = {58, 122, 157, 255, 278, 394, 427, 477, 573, 574, 582}


def _scan_dll_registers(dll_path: Path) -> list[dict[str, Any]]:
    if not dll_path.is_file():
        return []
    raw = dll_path.read_bytes()
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, int]] = set()
    pos = 0
    while pos + 210 <= len(raw):
        if raw[pos] in (ord("B"), ord("W"), ord("C"), ord("D"), ord("L")) and raw[pos + 1 : pos + 30] == b"\x00" * 29:
            f0 = chr(raw[pos])
            fields = [f0]
            ok = True
            for k in range(1, 6):
                chunk = raw[pos + 30 * k : pos + 30 * (k + 1)]
                nul = chunk.find(b"\x00")
                if nul <= 0 or chunk[nul:] != b"\x00" * (30 - nul):
                    ok = False
                    break
                try:
                    fields.append(chunk[:nul].decode("ascii"))
                except UnicodeDecodeError:
                    ok = False
                    break
            if ok and fields[2].isdigit():
                rname = fields[1]
                rcode = int(fields[2])
                if (rname, rcode) not in seen:
                    seen.add((rname, rcode))
                    radix = fields[3]
                    max_a = int(fields[4]) if fields[4].isdigit() else 65535
                    min_a = int(fields[5]) if fields[5].isdigit() else 0
                    out.append({
                        "name": rname,
                        "reg_type": rcode,
                        "reg_type_hex": f"0x{rcode:02X}",
                        "is_bit": f0 in ("B", "C"),
                        "is_word_bit": (f0 == "C") or rname.endswith("_Bit") or rname.endswith("_bit"),
                        "radix": radix,
                        "min_addr": min_a,
                        "max_addr": max_a,
                    })
                pos += 210
                continue
        pos += 1
    out.sort(key=lambda r: r["reg_type"])
    return out


def harvest_all() -> dict[str, Any]:
    if not DEVICETYPE_DEF.is_file():
        raise FileNotFoundError(f"未找到 {DEVICETYPE_DEF}")

    drivers: list[dict[str, Any]] = []
    total_areas = 0
    seen_ids: set[int] = set()

    for raw_ln in DEVICETYPE_DEF.read_text(encoding="utf-8", errors="replace").splitlines():
        if not raw_ln.startswith('"'):
            continue
        cols = re.findall(r'"([^"]*)"', raw_ln)
        if len(cols) < 6 or not cols[0].isdigit():
            continue
        did = int(cols[0])
        name = cols[1].strip()
        so_name = cols[2].strip()
        station = int(cols[3]) if cols[3].isdigit() else 0
        port = int(cols[4]) if cols[4].isdigit() else 0
        if did in seen_ids:
            continue
        u = f"{name} {so_name}".upper()
        # 仅收割主流品牌的 Ethernet/TCP 绝对地址驱动
        is_eth = (port > 0) or ("ETHERNET" in u) or ("TCP" in u) or ("FINS" in u) or ("MODBUS" in u)
        if not is_eth:
            continue
        if not any(kw in u for kw in TARGET_BRAND_KEYWORDS):
            continue
        if any(skip in u for skip in ("TAG", "CODESYS", "SYMBOL", "OPC", "MQTT", "BACNET")):
            continue

        dll_stem = Path(so_name).stem
        dll_path = DLL_DIR / f"{dll_stem}.dll"
        areas = _scan_dll_registers(dll_path)
        if not areas:
            continue
        seen_ids.add(did)
        total_areas += len(areas)
        drivers.append({
            "driver_id": did,
            "name": name,
            "so_name": so_name,
            "default_port": port,
            "default_station": station,
            "ebpro_verified": did in ALREADY_VERIFIED_IDS,
            "area_count": len(areas),
            "areas": areas,
        })

    drivers.sort(key=lambda d: d["driver_id"])
    payload = {
        "source": "EBPro 6.10.02.497 devicetype.def + driver/win32/*.dll (metadata only)",
        "driver_count": len(drivers),
        "total_area_count": total_areas,
        "drivers": drivers,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


if __name__ == "__main__":
    res = harvest_all()
    print(f"HARVESTED: drivers={res['driver_count']} total_areas={res['total_area_count']} -> {OUT_JSON}")
