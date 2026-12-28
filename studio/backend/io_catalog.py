# -*- coding: utf-8 -*-
"""P3-3：三合一 IO 管理只读目录（1,558 条系统寄存器 + 399 驱动 + 主流 PLC 寄存器区）。"""
from __future__ import annotations

import csv
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from .paths import ROOT
SYSTEM_TAG_JSON = ROOT / "doc" / "02_机型与硬件" / "system_tag_parsed.json"
DRIVER_CSV = ROOT / "doc" / "03_协议与接口" / "驱动清单.csv"
PROTOCOLS_CATALOG_JSON = ROOT / "doc" / "09_云端Studio对标抓取" / "02_协议目录与HMI系列.json"

# 主流 PLC 合法寄存器区模板与校验规则
PLC_REGISTER_PROFILES: list[dict[str, Any]] = [
    {
        "driver_key": "LOCAL_HMI",
        "display_name": "Local HMI（本机内部，15 类寄存器）",
        "protocol": "internal",
        "areas": [
            # 位地址（8 类）
            {"prefix": "LB", "data_type": "BOOL", "example": "LB100", "desc": "本机位地址 (0~8999 用户 / 9000~12895 系统)"},
            {"prefix": "PLB", "data_type": "BOOL", "example": "PLB100", "desc": "Client 端位地址 (0~12399)"},
            {"prefix": "LW_Bit", "data_type": "BOOL", "example": "LW_Bit-10000", "desc": "本机字地址取位 (DDDDDdd, 0~1290015)"},
            {"prefix": "PLW_Bit", "data_type": "BOOL", "example": "PLW_Bit-10000", "desc": "Client 端字地址取位 (DDDDDdd, 0~1230015)"},
            {"prefix": "RW_Bit", "data_type": "BOOL", "example": "RW_Bit-10a", "desc": "配方 RW 位地址 (DDDDDh, 0~524287f, 掉电保持)"},
            {"prefix": "RW_A_Bit", "data_type": "BOOL", "example": "RW_A_Bit-10f", "desc": "配方 RW_A 位地址 (DDDDDh, 0~65535f, 掉电保持)"},
            {"prefix": "PRW_Bit", "data_type": "BOOL", "example": "PRW_Bit-1000", "desc": "Client 端配方 PRW 取位 (DDDDDDdd, 0~52428715)"},
            {"prefix": "RBI", "data_type": "BOOL", "example": "RBI-10a", "desc": "配方位索引偏移量 (DDDDDh, 0~65535f, 经 LW-9000 索引)"},
            # 字地址（7 类）
            {"prefix": "LW", "data_type": "INT16", "example": "LW100", "desc": "本机字地址 (0~8999 用户 / 9000~12900 系统)"},
            {"prefix": "PLW", "data_type": "INT16", "example": "PLW100", "desc": "Client 端字地址 (0~12300)"},
            {"prefix": "RW", "data_type": "INT16", "example": "RW0", "desc": "配方字寄存器 (0~524287, 掉电保持)"},
            {"prefix": "RW_A", "data_type": "INT16", "example": "RW_A0", "desc": "配方字寄存器 RW_A (0~65535, 掉电保持)"},
            {"prefix": "PRW", "data_type": "INT16", "example": "PRW0", "desc": "Client 端配方字寄存器 PRW (0~524287, 掉电保持)"},
            {"prefix": "RWI", "data_type": "INT16", "example": "RWI0", "desc": "配方字索引偏移量 (0~65535, 经 LW-9000 索引)"},
            {"prefix": "EM0~EM15", "data_type": "INT16", "example": "EM0-100", "desc": "扩展内存寄存器 (EM0~EM15, 0~1073741823)"},
        ],
    },
    {
        "driver_key": "SIEMENS_S7_1200_1500",
        "display_name": "西门子 S7-1200 / S7-1500 (Ethernet)",
        "protocol": "S7Comm",
        "areas": [
            {"prefix": "I", "data_type": "BOOL", "example": "I0.0", "desc": "输入位"},
            {"prefix": "Q", "data_type": "BOOL", "example": "Q0.0", "desc": "输出位"},
            {"prefix": "M", "data_type": "BOOL", "example": "M10.0", "desc": "内部标志位"},
            {"prefix": "MW", "data_type": "INT16", "example": "MW100", "desc": "内部字寄存器"},
            {"prefix": "DB1.DBW", "data_type": "INT16", "example": "DB1.DBW0", "desc": "数据块字"},
        ],
    },
    {
        "driver_key": "MITSUBISHI_FX_Q",
        "display_name": "三菱 FX3U / FX5U / Q 系列",
        "protocol": "MC Protocol",
        "areas": [
            {"prefix": "X", "data_type": "BOOL", "example": "X0", "desc": "输入继电器（八进制）"},
            {"prefix": "Y", "data_type": "BOOL", "example": "Y0", "desc": "输出继电器（八进制）"},
            {"prefix": "M", "data_type": "BOOL", "example": "M100", "desc": "辅助继电器"},
            {"prefix": "D", "data_type": "INT16", "example": "D100", "desc": "数据寄存器"},
        ],
    },
    {
        "driver_key": "INOVANCE_H5U_EASY",
        "display_name": "汇川 H5U / Easy / AM 系列",
        "protocol": "Modbus TCP / EtherNet/IP",
        "areas": [
            {"prefix": "M", "data_type": "BOOL", "example": "M100", "desc": "内部位软元件"},
            {"prefix": "D", "data_type": "INT16", "example": "D100", "desc": "数据寄存器"},
            {"prefix": "X", "data_type": "BOOL", "example": "X0", "desc": "输入点"},
            {"prefix": "Y", "data_type": "BOOL", "example": "Y0", "desc": "输出点"},
        ],
    },
    {
        "driver_key": "OMRON_FINS",
        "display_name": "欧姆龙 CJ/CS/NX (FINS)",
        "protocol": "FINS Ethernet",
        "areas": [
            {"prefix": "CIO", "data_type": "BOOL", "example": "CIO0.00", "desc": "IO 继电器区"},
            {"prefix": "W", "data_type": "BOOL", "example": "W10.00", "desc": "内部辅助区"},
            {"prefix": "D", "data_type": "INT16", "example": "D100", "desc": "数据记忆区"},
        ],
    },
    {
        "driver_key": "MODBUS_RTU_TCP",
        "display_name": "Modbus RTU / TCP 通用",
        "protocol": "Modbus",
        "areas": [
            {"prefix": "0x", "data_type": "BOOL", "example": "0x-1", "desc": "线圈 (Coil，读写)"},
            {"prefix": "1x", "data_type": "BOOL", "example": "1x-1", "desc": "离散输入 (只读)"},
            {"prefix": "3x", "data_type": "INT16", "example": "3x-1", "desc": "输入寄存器 (只读)"},
            {"prefix": "4x", "data_type": "INT16", "example": "4x-1", "desc": "保持寄存器 (读写)"},
        ],
    },
    {
        "driver_key": "CODESYS_V3",
        "display_name": "CODESYS V3 (符号表)",
        "protocol": "CODESYS Symbolic",
        "areas": [
            {"prefix": "Application.GVL.", "data_type": "TAG", "example": "Application.GVL.Oven1_TempPV", "desc": "全局变量符号路径"},
        ],
    },
]


@lru_cache(maxsize=1)
def _load_system_tags_flat() -> tuple[dict[str, Any], list[str], list[dict[str, Any]]]:
    if not SYSTEM_TAG_JSON.is_file():
        return {"classes": 0, "tags": 0}, [], []
    data = json.loads(SYSTEM_TAG_JSON.read_text(encoding="utf-8-sig"))
    totals = data.get("totals") or {}
    classes_raw = data.get("classes") or []
    class_names: list[str] = []
    flat: list[dict[str, Any]] = []
    for cls in classes_raw:
        cname = str(cls.get("name") or "未分类")
        class_names.append(cname)
        addr_map = cls.get("addresses") or {}
        if isinstance(addr_map, dict):
            for dev, nums in addr_map.items():
                if not isinstance(nums, list):
                    continue
                for num in nums:
                    flat.append(
                        {
                            "address": f"{dev}{num}",
                            "device": str(dev),
                            "index": int(num) if str(num).isdigit() else num,
                            "class_name": cname,
                            "data_type": "BOOL" if str(dev).endswith("B") else "INT16",
                        }
                    )
    return totals, class_names, flat


def query_system_tags(
    *, q: str | None = None, cls: str | None = None, device: str | None = None, limit: int = 200
) -> dict[str, Any]:
    totals, class_names, flat = _load_system_tags_flat()
    items = flat
    if cls and cls.strip():
        c_low = cls.strip().lower()
        items = [t for t in items if c_low in t["class_name"].lower()]
    if device and device.strip():
        d_up = device.strip().upper()
        items = [t for t in items if t["device"].upper() == d_up]
    if q and q.strip():
        q_low = q.strip().lower()
        items = [
            t for t in items
            if q_low in t["address"].lower() or q_low in t["class_name"].lower()
        ]
    return {
        "totals": totals,
        "class_count": len(class_names),
        "classes": class_names,
        "matched_count": len(items),
        "returned_count": min(len(items), limit),
        "items": items[:limit],
    }


@lru_cache(maxsize=1)
def _load_driver_list() -> list[dict[str, Any]]:
    if not DRIVER_CSV.is_file():
        return []
    text = DRIVER_CSV.read_text(encoding="utf-8-sig", errors="replace")
    reader = csv.DictReader(text.splitlines())
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in reader:
        name = str(row.get("driver_name") or "").strip()
        plat = str(row.get("platform_dir") or "").strip()
        fname = str(row.get("filename") or "").strip()
        if not name:
            continue
        key = f"{name}|{plat}|{fname}"
        if key in seen:
            continue
        seen.add(key)
        out.append(
            {
                "driver_name": name,
                "platform_dir": plat,
                "filename": fname,
                "ext": str(row.get("ext") or "").strip(),
            }
        )
    return out


@lru_cache(maxsize=1)
def _load_doc09_protocols_catalog() -> dict[str, Any]:
    """只读融合 doc/09/02_协议目录与HMI系列.json（450 官方驱动 / 162 品牌 / 14 精选协议）。"""
    if not PROTOCOLS_CATALOG_JSON.is_file():
        return {"official_protocols": [], "brands": [], "protocols": [], "official_count": 0, "brands_count": 0, "count": 0}
    try:
        data = json.loads(PROTOCOLS_CATALOG_JSON.read_text(encoding="utf-8-sig"))
        pcat = data.get("protocols_catalog") or {}
        hmi = data.get("hmi_series") or {}
        return {
            "official_protocols": pcat.get("official_protocols") or [],
            "brands": pcat.get("brands") or [],
            "protocols": pcat.get("protocols") or [],
            "official_count": int(pcat.get("official_count") or len(pcat.get("official_protocols") or [])),
            "brands_count": int(pcat.get("brands_count") or len(pcat.get("brands") or [])),
            "curated_count": int(pcat.get("count") or len(pcat.get("protocols") or [])),
            "hmi_series": hmi.get("items") or [],
        }
    except Exception:
        return {"official_protocols": [], "brands": [], "protocols": [], "official_count": 0, "brands_count": 0, "curated_count": 0, "hmi_series": []}


def query_plc_drivers(
    *, q: str | None = None, brand: str | None = None, scope: str = "all", limit: int = 200
) -> dict[str, Any]:
    doc09 = _load_doc09_protocols_catalog()
    official = doc09.get("official_protocols") or []
    curated = doc09.get("protocols") or []
    brands = doc09.get("brands") or []
    csv_drivers = _load_driver_list()

    # 优先使用 450 款官方驱动目录，兼容回退到驱动清单 CSV
    merged: list[dict[str, Any]] = []
    if official:
        src = curated if scope == "featured" else official
        for p in src:
            if not isinstance(p, dict):
                continue
            dname = str(p.get("name") or p.get("driver_name") or p.get("label") or p.get("id") or "").strip()
            bname = str(p.get("brand") or p.get("manufacturer") or "").strip()
            proto = str(p.get("protocol") or p.get("comm_type") or p.get("category") or "").strip()
            if not dname:
                continue
            merged.append(
                {
                    "driver_name": dname,
                    "brand": bname,
                    "platform_dir": bname or proto or "Official",
                    "protocol": proto,
                    "filename": str(p.get("id") or p.get("code") or ""),
                    "ext": "doc09",
                    "supports_tag": bool(p.get("supports_tag") or p.get("tag_based") or "tag" in str(p.get("mode", "")).lower()),
                }
            )
    else:
        merged = list(csv_drivers)

    items = merged
    if brand and brand.strip():
        b_low = brand.strip().lower()
        items = [d for d in items if b_low in str(d.get("brand") or d.get("platform_dir") or "").lower()]
    if q and q.strip():
        q_low = q.strip().lower()
        items = [
            d
            for d in items
            if q_low in d["driver_name"].lower()
            or q_low in str(d.get("brand") or "").lower()
            or q_low in d["platform_dir"].lower()
            or q_low in str(d.get("protocol") or "").lower()
        ]
    return {
        "total_drivers": max(len(official), len(csv_drivers)),
        "official_count": doc09.get("official_count") or len(official),
        "brands_count": doc09.get("brands_count") or len(brands),
        "curated_count": doc09.get("curated_count") or len(curated),
        "csv_driver_count": len(csv_drivers),
        "brands": brands[:200],
        "curated_protocols": curated,
        "hmi_series": doc09.get("hmi_series") or [],
        "matched_count": len(items),
        "profiles": PLC_REGISTER_PROFILES,
        "drivers": items[:limit],
    }
