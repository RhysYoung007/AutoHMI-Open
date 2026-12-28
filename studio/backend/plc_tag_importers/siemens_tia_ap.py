# -*- coding: utf-8 -*-
"""西门子 TIA Portal (.ap15/.ap16/.ap17/.ap18/.ap19/.ap20/.ap21) 离线符号提取器（P7）。

自动定位同级 System/PEData.plf + System/PEData.idx。
核心发现（基于真实 TIA V19/V21 样本实证）：
  PEData.plf 内部同时包含明文 XML 与大量 zlib (0x78 0x5E / 0x78 0x9C / 0x78 0xDA) 压缩块，
  其中 `<IdentXmlPart>` 的 `<SimpleAccess>` / `<ID N="..." S="Global">` + `<TD T="Bool:..." />`
  完整保存了全局 PLC 变量名、数据类型、访问权限与存储区（Input/Output/Memory/DB）。
若传入单独 .ap* 而缺少 System/ 目录，显式报错提示需完整工程目录或 .zap*。
"""
from __future__ import annotations

import re
import zlib
from pathlib import Path
from typing import Any

# 从 .ap* XML 头读取精确 TIA 版本
_AP_VER_RE = re.compile(r'Version="([0-9]+(?:\.[0-9]+)+)"')
# 从 MetaAttributes 读取 CPU 型号
_MODEL_RE = re.compile(r'Name="ModelName"\s+Type="String"\s+Value="([^"]+)"')
# 从 IdentXmlPart 读取符号项：<ID N="启动按钮" S="Global" ...> ... <TD ... T="Bool:33554433:Bool" />
_IDENT_BLOCK_RE = re.compile(
    r'<ID\s+N="([^"]+)"\s+S="(Global|Local|Constant|DB)"[^>]*>(.*?)(?=<ID\s+N="|</IdentXmlPart>|$)',
    re.DOTALL,
)
_TD_TYPE_RE = re.compile(r'<TD[^>]*\bT="([^":]+)')
_AK_RE = re.compile(r'\bAK="(R|W|RW|RO)"')
_SAD_AREA_RE = re.compile(r'<SAD[^>]*\bR="([^"]+)"')
_MEMBER_RE = re.compile(
    r'<Member\s+[^>]*\bName="([^"]+)"[^>]*\b(?:Datatype|Type)="([^"]+)"',
    re.IGNORECASE,
)
_ZLIB_SIGS = (b"\x78\x5e", b"\x78\x9c", b"\x78\xda", b"\x78\x01")
_SKIP_PARAM_PREFIXES = ("EN", "ENO", "RET_VAL")


def _extract_live_plf_offsets(idx_path: Path, plf_len: int) -> set[int]:
    """解析 PEData.idx 38 字节索引表，仅保留每个 oid 的最新活跃版本偏移（剔除历史僵尸块）。"""
    import struct

    if not idx_path.is_file():
        return set()
    idx = idx_path.read_bytes()
    latest: dict[int, tuple[int, int]] = {}  # oid -> (ver, off)
    pos = 0
    while pos + 38 <= len(idx):
        if idx[pos] == 0:
            oid = struct.unpack_from("<I", idx, pos + 1)[0]
            off = struct.unpack_from("<I", idx, pos + 26)[0]
            ver = struct.unpack_from("<I", idx, pos + 30)[0]
            if 0 < off < plf_len and oid > 0:
                prev = latest.get(oid)
                if prev is None or ver >= prev[0]:
                    latest[oid] = (ver, off)
            pos += 38
        else:
            pos += 1
    return {off for _, off in latest.values()}


def _extract_texts_from_plf(raw: bytes) -> list[str]:
    """收集 PEData.plf 中全部可读文本：明文段 + 所有可解压的 zlib 0x78xx 块。"""
    chunks: list[str] = [raw.decode("utf-8", errors="ignore")]
    seen_offsets: set[int] = set()
    n = len(raw)
    for sig in _ZLIB_SIGS:
        pos = 0
        while True:
            idx = raw.find(sig, pos)
            if idx < 0:
                break
            pos = idx + 2
            if idx in seen_offsets:
                continue
            # 限制单块最大扫描窗口，避免极端大块拖慢
            end = min(n, idx + 262144)
            try:
                dobj = zlib.decompressobj()
                dec = dobj.decompress(raw[idx:end], 131072)
                if dec and len(dec) >= 24:
                    seen_offsets.add(idx)
                    if any(k in dec for k in (b"IdentXmlPart", b"ModelName", b"<Member", b"ExternalType", b"SimpleAccess", b"GlobalVariable", b"TagTable")):
                        chunks.append(dec.decode("utf-8", errors="ignore"))
            except Exception:
                continue
    return chunks


def _normalize_tia_type(t_raw: str) -> str:
    t = str(t_raw or "").strip()
    if not t:
        return "UNKNOWN"
    t = t.replace('"', "").strip()
    return t.upper()


def parse_siemens_tia_ap(path: str | Path) -> dict[str, Any]:
    from . import make_tag

    p = Path(path).resolve()
    ver = p.suffix.lower().lstrip(".")  # e.g. ap19, ap21
    tia_version = ver
    try:
        ap_head = p.read_text(encoding="utf-8-sig", errors="ignore")[:8192]
        vm = _AP_VER_RE.search(ap_head)
        if vm:
            tia_version = f"{ver} ({vm.group(1)})"
    except Exception:
        pass

    sys_dir = p.parent / "System"
    plf = sys_dir / "PEData.plf"
    idx = sys_dir / "PEData.idx"

    if not plf.is_file():
        raise FileNotFoundError(
            f"缺少 {plf}！解析西门子 TIA Portal ({ver}) 必须提供完整工程目录（含 System/PEData.plf 与 PEData.idx）或先解压 .zap* 归档。"
        )

    raw = plf.read_bytes()
    live_offsets = _extract_live_plf_offsets(idx, len(raw))
    texts = _extract_texts_from_plf(raw)

    cpu_model = ""
    tags: list[dict[str, Any]] = []
    seen: set[str] = set()
    unresolved_structs: list[str] = []

    for txt in texts:
        if not cpu_model:
            mm = _MODEL_RE.search(txt)
            if mm:
                cpu_model = mm.group(1).strip()

        # 1. IdentXmlPart 全局/DB 符号提取（过滤 Local 局部临时变量与 Constant）
        if "<ID N=" in txt:
            for m in _IDENT_BLOCK_RE.finditer(txt):
                tname = m.group(1).strip()
                scope = m.group(2).strip()
                body = m.group(3)
                if not tname or scope in ("Constant", "Local") or tname in seen:
                    continue
                tm = _TD_TYPE_RE.search(body)
                dtype = _normalize_tia_type(tm.group(1) if tm else "UNKNOWN")
                if dtype in ("UNKNOWN", "MULTI_FB", "MULTI_SFB", "BLOCK_FB", "BLOCK_FC", "HW_SUBMODULE", "HW_IOSYSTEM"):
                    continue
                am = _AK_RE.search(body)
                acc = "RO" if (am and am.group(1) in ("R", "RO")) else "RW"
                rm = _SAD_AREA_RE.search(body)
                area = rm.group(1) if rm else scope
                if area == "Local":
                    continue
                seen.add(tname)
                tags.append(
                    make_tag(
                        brand="Siemens",
                        protocol="S7-1200/S7-1500 (S7CommPlus Symbolic)",
                        source_file=p.name,
                        project_version=tia_version,
                        tag_name=tname,
                        data_type=dtype,
                        ebpro_driver_id=535,
                        struct_path=area,
                        access=acc,
                        comment=f"PEData.plf IdentXmlPart ({scope}/{area})",
                    )
                )
                if len(tags) >= 5000:
                    break

        # 2. Interface/DB <Member Name="..." Datatype/Type="..."> 提取（不倒置拼 UDT.var 伪标签；无法展开的 UDT 诚实记入 unresolved_structs）
        if "<Member " in txt and len(tags) < 5000:
            for mm in _MEMBER_RE.finditer(txt):
                tname = mm.group(1).strip()
                if not tname or tname in _SKIP_PARAM_PREFIXES or tname in seen:
                    continue
                raw_dt = mm.group(2).replace("&quot;", '"').strip()
                dtype = _normalize_tia_type(raw_dt)
                if dtype in ("UNKNOWN", "VOID"):
                    continue
                is_unresolved = ('"' in raw_dt) or ("STRUCT" in dtype)
                if is_unresolved:
                    if tname not in unresolved_structs:
                        unresolved_structs.append(tname)
                seen.add(tname)
                tags.append(
                    make_tag(
                        brand="Siemens",
                        protocol="S7-1200/S7-1500 (S7CommPlus Symbolic)",
                        source_file=p.name,
                        project_version=tia_version,
                        tag_name=tname,
                        data_type=dtype,
                        ebpro_driver_id=535,
                        struct_path="unresolved_struct" if is_unresolved else "DB",
                        access="RW",
                        comment=f"PEData.plf DB Member ({raw_dt})",
                    )
                )
                if len(tags) >= 5000:
                    break

    return {
        "ok": True,
        "brand": "Siemens",
        "protocol": "S7-1200/S7-1500 (S7CommPlus Symbolic)",
        "source_file": p.name,
        "project_version": tia_version,
        "cpu_model": cpu_model,
        "plf_bytes": len(raw),
        "idx_bytes": idx.stat().st_size if idx.is_file() else 0,
        "live_idx_records": len(live_offsets),
        "zlib_blocks_scanned": len(texts) - 1,
        "unresolved_struct_count": len(unresolved_structs),
        "unresolved_structs": unresolved_structs[:50],
        "ebpro_driver_id": 535,
        "tag_count": len(tags),
        "tags": tags,
    }
