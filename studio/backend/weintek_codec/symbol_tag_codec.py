# -*- coding: utf-8 -*-
"""Clean-Room 设备清单、5 大标签型 PLC 符号区正向解析与全局操作记录总开关解析器。

设计说明：
  - 100% Clean-Room 自研，零依赖 superebpro-mcp-main；
  - 精确兼容 6.10.01.303 (0x1D7, 每条类型后 21B 填充) 与 6.10.02.300+ (0x1EC, 每条类型后 26B 填充)；
  - 支持正向解析全部 5 大标签型驱动端口符号区：
      277 (CODESYS V3) / 535 (Siemens S7CommPlus) / 445 (OMRON NJ/NX) /
      121 (Rockwell CompactLogix) / 627 (Inovance Easy Tag)；
  - 全局操作记录总开关采用已实证跨版本唯一签名。
"""
from __future__ import annotations

import hashlib
import json
import re
import struct
from typing import Any

_OPLOG_SIG_PRE = bytes.fromhex("fffeff0130000500")
_OPLOG_SIG_POST = bytes.fromhex("e803000000ff09004c6f63616c20484d49")
_SYM_ANCHOR = b"\x00\x01\x00\x00\x00\x00\x00\x00\x00\x00"
_PORT_SYM_HEADER_SIG = bytes.fromhex("070003008300000000004a1f6400000000000000")
_TYPE_TOKEN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_\[\]\.,:\-\s]{0,60}$")
_SKIP_BLOCK_NAMES = {"PLC", "Blocks", "UDTs", "Tags"}


def detect_operation_log_enabled(stream: bytes) -> bool | None:
    """使用结构化 Section17.a 解码器读取全局操作记录总开关（兼容 42 模板 + 93 实机工程）。"""
    from .operation_log_codec import read_operation_log_settings

    settings = read_operation_log_settings(stream)
    return settings.enabled if settings is not None else None


def _read_cstr_a(buf: bytes, pos: int) -> tuple[str, int] | None:
    """读取 MFC 长度前缀 ANSI/UTF-8 字符串（支持 1B 长度与 0xFF + u16 长度）。"""
    n = len(buf)
    if pos >= n:
        return None
    slen = buf[pos]
    off = pos + 1
    if slen == 0xFF:
        if pos + 3 > n:
            return None
        slen = struct.unpack_from("<H", buf, pos + 1)[0]
        off = pos + 3
    if slen == 0 or slen > 240 or off + slen > n:
        return None
    raw = buf[off : off + slen]
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        try:
            text = raw.decode("gbk")
        except UnicodeDecodeError:
            return None
    if not text or any(ord(ch) < 32 for ch in text):
        return None
    return text, off + slen


def _parse_symbolic_tag_block(stream: bytes, archive_version: int) -> list[dict[str, Any]]:
    """精确解析 ASCII/UTF-8 CODESYS V3 符号标签表（兼容 0x1D7/0x1EC +5B 填充差）。"""
    first = stream.find(b"Application.")
    if first < 16:
        return []

    name_len = stream[first - 1]
    if not (12 <= name_len <= 180):
        return []
    count_pos = first - 14
    expected_count = struct.unpack_from("<I", stream, count_pos)[0]
    if not (1 <= expected_count <= 20000):
        expected_count = 0

    default_pad = 26 if archive_version >= 0x1EC else 21
    tags: list[dict[str, Any]] = []
    pos = first - 1
    max_iter = expected_count if expected_count > 0 else 5000

    for idx in range(max_iter):
        if pos + 4 >= len(stream):
            break
        nlen = stream[pos]
        if not (1 <= nlen <= 200) or pos + 1 + nlen + 2 > len(stream):
            break
        raw_name = stream[pos + 1 : pos + 1 + nlen]
        try:
            tname = raw_name.decode("utf-8")
        except UnicodeDecodeError:
            break
        if not tname.startswith("Application."):
            break
        sep = stream[pos + 1 + nlen]
        comment = ""
        if sep == 0x00:
            dt_pos = pos + 2 + nlen
        else:
            cmt_end = pos + 2 + nlen + sep
            if cmt_end + 2 > len(stream):
                break
            comment = stream[pos + 2 + nlen : cmt_end].decode("gbk", errors="ignore")
            dt_pos = cmt_end
        if dt_pos + 1 >= len(stream):
            break
        dt_len = stream[dt_pos]
        if not (1 <= dt_len <= 40) or dt_pos + 1 + dt_len > len(stream):
            break
        dtype = stream[dt_pos + 1 : dt_pos + 1 + dt_len].decode("ascii", errors="ignore")
        if not dtype:
            break
        entry: dict[str, Any] = {
            "index": idx,
            "name": tname,
            "data_type": dtype,
            "protocol": "CODESYS_V3",
            "driver_id": 277,
        }
        if comment:
            entry["comment"] = comment
        tags.append(entry)
        after_dt = dt_pos + 1 + dt_len
        if expected_count > 0 and idx + 1 == expected_count:
            break
        nxt = after_dt + default_pad
        if nxt + 13 < len(stream) and stream[nxt + 1 : nxt + 13] == b"Application.":
            pos = nxt
        else:
            found_alt = -1
            for pad in range(16, 40):
                cand = after_dt + pad
                if cand + 13 < len(stream) and stream[cand + 1 : cand + 13] == b"Application.":
                    found_alt = cand
                    break
            if found_alt < 0:
                break
            pos = found_alt

    return tags


def _locate_port_slices(stream: bytes, devices: list[dict[str, Any]]) -> dict[int, bytes]:
    """为每个外部 PLC 端口切出精确的二进制区间 [port_off : next_port_off / (UTC]。"""
    utc_sig = "(UTC".encode("utf-16le")
    utc = stream.find(utc_sig)
    end_all = utc if utc > 0 else len(stream)
    positioned = [
        (int(d["driver_id"]), int(d["_stream_off"]))
        for d in devices
        if d.get("driver_id") is not None and "_stream_off" in d
    ]
    positioned.sort(key=lambda x: x[1])
    out: dict[int, bytes] = {}
    for i, (did, off) in enumerate(positioned):
        nxt = positioned[i + 1][1] if i + 1 < len(positioned) else end_all
        if off < nxt <= len(stream):
            out[did] = stream[off:nxt]
    return out


def _parse_siemens_535_symbols(blob: bytes) -> list[dict[str, Any]]:
    """正向解析 driver_id=535 (Siemens S7CommPlus) 端口符号树（<u8> 0x84 块表）。"""
    sig_pos = blob.find(_PORT_SYM_HEADER_SIG)
    if sig_pos < 0:
        return []
    # 定位首个 <u8> 0x84 块标记（前接 4B block_count）
    tags: list[dict[str, Any]] = []
    seen: set[str] = set()
    scan = sig_pos + len(_PORT_SYM_HEADER_SIG)
    n = len(blob)

    # 在前 160B 内找到首个 <u8> 0x84 块头起点
    cur = -1
    for probe in range(scan, min(n - 8, scan + 200)):
        if blob[probe + 1] == 0x84 and blob[probe] >= 0x80:
            name_r = _read_cstr_a(blob, probe + 2)
            if name_r is not None:
                bname, after_bn = name_r
                if after_bn + 5 <= n and blob[after_bn] == 0x00:
                    cnt = struct.unpack_from("<I", blob, after_bn + 1)[0]
                    if 0 <= cnt <= 20000:
                        cur = probe
                        break
    if cur < 0:
        return []

    tag_byte = blob[cur]  # 同一文件内块标记固定为 <tag_byte> 0x84（如 a4 84 / aa 84）
    block_sig = bytes([tag_byte, 0x84])

    # 收集 TIA 目录映射：
    # - Blocks 块内 (ename="20-Output_DB", etype="CPU.Blocks.11-A-PRO.20-Output_DB") -> PLC.Blocks.20-Output_DB
    # - Tags 块内 (ename="Table", etype="Table") -> PLC.Tags.Table.<var>
    # - UDTs 块内 (ename="BarcodeScanerForWei", ...) -> PLC.UDTs.BarcodeScanerForWei.<var>
    block_alias: dict[str, str] = {}
    tag_tables: set[str] = {"table", "default tag table"}
    udt_names: set[str] = set()

    pos = cur
    idx = 0
    while pos < n - 8:
        bpos = blob.find(block_sig, pos)
        if bpos < 0 or bpos + 8 >= n:
            break
        name_r = _read_cstr_a(blob, bpos + 2)
        if name_r is None:
            pos = bpos + 2
            continue
        bname, after_bn = name_r
        if after_bn + 5 > n or blob[after_bn] != 0x00:
            pos = bpos + 2
            continue
        entry_cnt = struct.unpack_from("<I", blob, after_bn + 1)[0]
        if entry_cnt > 20000:
            pos = bpos + 2
            continue
        epos = after_bn + 5
        # 逐条读取 <CStringA name><CStringA type><22B pad>
        for _ in range(entry_cnt):
            if epos + 4 >= n:
                break
            nr = _read_cstr_a(blob, epos)
            if nr is None:
                break
            ename, p_dt = nr
            tr = _read_cstr_a(blob, p_dt)
            if tr is None:
                break
            etype, after_dt = tr
            epos = after_dt + 20
            # 兼容偶发 21..26B 可变填充，若下一项未对齐则向前微探
            if _ + 1 < entry_cnt and epos + 2 < n and blob[epos] == 0x00:
                for shift in range(1, 8):
                    if epos + shift < n and blob[epos + shift] != 0x00:
                        epos += shift
                        break
            # 记录顶层 DB / TagTable / UDT 到 EBPro 运行时符号前缀的精确映射（剥离 TIA 文件夹名）
            if bname == "Blocks" and ".Blocks." in etype:
                block_alias[etype] = f"PLC.Blocks.{ename}"
                continue
            if bname == "Tags" and ename not in _SKIP_BLOCK_NAMES:
                tag_tables.add(ename.lower())
                continue
            if bname == "UDTs" and ename not in _SKIP_BLOCK_NAMES:
                udt_names.add(ename)
                continue
            # 过滤纯目录节点（name == type 或 CPU.Blocks/Tags/UDTs 路径引用）
            if bname in _SKIP_BLOCK_NAMES or ename in _SKIP_BLOCK_NAMES or ename == etype:
                continue
            if ".Blocks." in etype or ".Tags." in etype or ".UDTs." in etype:
                continue
            if not _TYPE_TOKEN_RE.match(etype):
                continue
            # Table / Tag 表成员直接用 ename；DB 块成员保留叶名与块限定名
            is_table = bname.lower() in tag_tables or ".Tags." in bname
            if not is_table and "." in bname:
                short_block = bname.rsplit(".", 1)[-1]
                full_name = f"{short_block}.{ename}"
            else:
                full_name = ename
            for cand in (full_name, ename) if full_name != ename else (ename,):
                if cand not in seen:
                    seen.add(cand)
                    tags.append(
                        {
                            "index": idx,
                            "name": cand,
                            "leaf_name": ename,
                            "data_type": etype,
                            "block": bname,
                            "protocol": "SIEMENS_S7_535",
                            "driver_id": 535,
                        }
                    )
                    idx += 1
            if len(tags) >= 15000:
                break
        pos = max(bpos + 2, epos)
        if len(tags) >= 15000:
            break

    # 二遍回填每个 535 符号的精确 EBPro 运行时地址（PLC.Blocks.<DB>.* / PLC.Tags.<Table>.* / PLC.UDTs.<UDT>.*）
    sorted_aliases = sorted(block_alias.items(), key=lambda kv: len(kv[0]), reverse=True)
    for t in tags:
        b = str(t.get("block") or "")
        leaf = str(t.get("leaf_name") or t.get("name") or "")
        eb_addr = ""
        if b.lower() in tag_tables:
            eb_addr = f"PLC.Tags.{b}.{leaf}"
        elif ".Tags." in b:
            eb_addr = f"PLC.{b[b.find('.Tags.') + 1:]}.{leaf}"
        else:
            for raw_pref, rt_pref in sorted_aliases:
                if b == raw_pref:
                    eb_addr = f"{rt_pref}.{leaf}"
                    break
                if b.startswith(raw_pref + "."):
                    eb_addr = f"{rt_pref}{b[len(raw_pref):]}.{leaf}"
                    break
            if not eb_addr and (b in udt_names or any(b.startswith(u + ".") for u in udt_names)):
                eb_addr = f"PLC.UDTs.{b}.{leaf}"
            elif not eb_addr and ".Blocks." in b:
                eb_addr = f"PLC.{b[b.find('.Blocks.') + 1:]}.{leaf}"
            elif not eb_addr and ".UDTs." in b:
                eb_addr = f"PLC.{b[b.find('.UDTs.') + 1:]}.{leaf}"
            elif not eb_addr and b:
                eb_addr = f"PLC.UDTs.{b}.{leaf}"
        if eb_addr:
            t["ebpro_address"] = eb_addr

    return tags


def _parse_omron_445_symbols(blob: bytes) -> list[dict[str, Any]]:
    """正向解析 driver_id=445 (OMRON NJ/NX) 端口符号表（VAR://... 条目）。"""
    sig_pos = blob.find(_PORT_SYM_HEADER_SIG)
    if sig_pos < 0:
        return []
    hdr_end = sig_pos + len(_PORT_SYM_HEADER_SIG)
    if hdr_end + 6 > len(blob):
        return []
    expected_cnt = struct.unpack_from("<I", blob, hdr_end)[0]
    if not (1 <= expected_cnt <= 20000):
        return []

    tags: list[dict[str, Any]] = []
    seen: set[str] = set()
    pos = hdr_end + 6
    n = len(blob)

    # 逐条按 VAR:// 锚点正向读取，兼容每条间 24..34B 填充及可选 \x06Binary
    for idx in range(expected_cnt):
        vpos = blob.find(b"VAR://", pos)
        if vpos < 1 or vpos >= n:
            break
        nlen = blob[vpos - 1]
        if not (7 <= nlen <= 200) or vpos + nlen + 2 > n:
            pos = vpos + 6
            continue
        tname = blob[vpos : vpos + nlen].decode("utf-8", errors="ignore")
        c_pos = vpos + nlen
        clen = blob[c_pos]
        dt_pos = c_pos + 1 + clen
        if dt_pos + 2 > n:
            break
        comment = blob[c_pos + 1 : dt_pos].decode("utf-8", errors="ignore") if clen else ""
        tr = _read_cstr_a(blob, dt_pos)
        if tr is None:
            pos = vpos + nlen
            continue
        dtype, after_dt = tr
        if tname and tname not in seen:
            seen.add(tname)
            entry: dict[str, Any] = {
                "index": idx,
                "name": tname,
                "data_type": dtype,
                "protocol": "OMRON_NJ_445",
                "driver_id": 445,
            }
            if comment:
                entry["comment"] = comment
            tags.append(entry)
        pos = after_dt + 16

    return tags


def _parse_rockwell_121_symbols(blob: bytes) -> list[dict[str, Any]]:
    """正向解析 driver_id=121 (Rockwell CompactLogix) 端口符号表（Tag 条目 + UDT 展开）。"""
    sig_pos = blob.find(_PORT_SYM_HEADER_SIG)
    if sig_pos < 0:
        return []
    hdr_end = sig_pos + len(_PORT_SYM_HEADER_SIG)
    if hdr_end + 4 > len(blob):
        return []
    tag_cnt = struct.unpack_from("<I", blob, hdr_end)[0]
    if not (1 <= tag_cnt <= 20000):
        return []

    top_tags: list[tuple[str, str]] = []
    pos = hdr_end + 4
    n = len(blob)
    marker = b"\x03Tag\x00"

    for _ in range(tag_cnt):
        mpos = blob.find(marker, pos)
        if mpos < 0 or mpos + len(marker) + 4 >= n:
            break
        nr = _read_cstr_a(blob, mpos + len(marker))
        if nr is None:
            pos = mpos + len(marker)
            continue
        tname, p_sep = nr
        if p_sep + 2 >= n:
            break
        dt_pos = p_sep + 1 if blob[p_sep] == 0x00 else (p_sep + 1 + blob[p_sep])
        tr = _read_cstr_a(blob, dt_pos)
        if tr is None:
            pos = p_sep + 1
            continue
        dtype, after_dt = tr
        top_tags.append((tname, dtype))
        pos = after_dt + 20

    # 解析后部 UDT 定义块（<u8> 0x84 <CStringA udt_name> 00 <u32 mem_cnt>）
    udts: dict[str, list[tuple[str, str]]] = {}
    upos = pos
    while upos < n - 8:
        idx84 = blob.find(b"\x84", upos + 1)
        if idx84 < 1 or idx84 + 6 >= n:
            break
        if blob[idx84 - 1] < 0x80:
            upos = idx84 + 1
            continue
        nr = _read_cstr_a(blob, idx84 + 1)
        if nr is None:
            upos = idx84 + 1
            continue
        udt_name, after_un = nr
        if after_un + 5 > n or blob[after_un] != 0x00:
            upos = idx84 + 1
            continue
        mcnt = struct.unpack_from("<I", blob, after_un + 1)[0]
        if not (1 <= mcnt <= 2000):
            upos = idx84 + 1
            continue
        mpos = after_un + 5
        members: list[tuple[str, str]] = []
        for _ in range(mcnt):
            mr = _read_cstr_a(blob, mpos)
            if mr is None:
                break
            mname, p_dt = mr
            tr = _read_cstr_a(blob, p_dt)
            if tr is None:
                break
            mtype, after_dt = tr
            members.append((mname, mtype))
            mpos = after_dt + 20
            if mpos + 2 < n and blob[mpos] == 0x00:
                for shift in range(1, 8):
                    if mpos + shift < n and blob[mpos + shift] != 0x00:
                        mpos += shift
                        break
        if members:
            udts[udt_name] = members
        upos = max(idx84 + 1, mpos)

    tags: list[dict[str, Any]] = []
    seen: set[str] = set()

    def _emit(name: str, dtype: str, depth: int = 0) -> None:
        if len(tags) >= 15000 or depth > 4:
            return
        if dtype in udts:
            for mname, mtype in udts[dtype]:
                _emit(f"{name}.{mname}", mtype, depth + 1)
        if name not in seen:
            seen.add(name)
            tags.append(
                {
                    "index": len(tags),
                    "name": name,
                    "data_type": dtype,
                    "protocol": "ROCKWELL_121",
                    "driver_id": 121,
                }
            )

    for tname, dtype in top_tags:
        _emit(tname, dtype)
    return tags


def _parse_inovance_627_symbols(blob: bytes) -> list[dict[str, Any]]:
    """正向解析 driver_id=627 (Inovance Easy Tag) 端口符号表。"""
    sig_pos = blob.find(_PORT_SYM_HEADER_SIG)
    if sig_pos < 0:
        return []
    hdr_end = sig_pos + len(_PORT_SYM_HEADER_SIG)
    if hdr_end + 6 > len(blob):
        return []
    expected_cnt = struct.unpack_from("<I", blob, hdr_end)[0]
    if not (1 <= expected_cnt <= 20000):
        return []

    tags: list[dict[str, Any]] = []
    seen: set[str] = set()
    pos = hdr_end + 6
    n = len(blob)

    for idx in range(expected_cnt):
        if pos + 4 >= n:
            break
        nr = _read_cstr_a(blob, pos)
        if nr is None:
            # 容错向前探测 1..16B 对齐（兼容偶发可变尾填充）
            found = None
            for shift in range(1, 17):
                if pos + shift + 4 >= n:
                    break
                cand = _read_cstr_a(blob, pos + shift)
                if cand is not None:
                    cname, p_sep = cand
                    if p_sep + 2 < n:
                        dt_p = p_sep + 1 if blob[p_sep] == 0x00 else (p_sep + 1 + blob[p_sep])
                        tr_c = _read_cstr_a(blob, dt_p)
                        if tr_c is not None and _TYPE_TOKEN_RE.match(tr_c[0]):
                            found = (cname, p_sep)
                            break
            if found is None:
                break
            tname, p_sep = found
        else:
            tname, p_sep = nr
        if p_sep + 2 >= n:
            break
        sep = blob[p_sep]
        comment = ""
        if sep == 0x00:
            dt_pos = p_sep + 1
        else:
            dt_pos = p_sep + 1 + sep
            if dt_pos + 2 > n:
                break
            comment = blob[p_sep + 1 : dt_pos].decode("gbk", errors="ignore")
        tr = _read_cstr_a(blob, dt_pos)
        if tr is None:
            break
        dtype, after_dt = tr
        if tname and tname not in seen:
            seen.add(tname)
            entry: dict[str, Any] = {
                "index": idx,
                "name": tname,
                "data_type": dtype,
                "protocol": "INOVANCE_627",
                "driver_id": 627,
            }
            if comment:
                entry["comment"] = comment
            tags.append(entry)
        pos = after_dt + 26

    return tags


def extract_symbolic_tags_for_drivers(
    stream: bytes,
    devices: list[dict[str, Any]],
    archive_version: int = 492,
) -> list[dict[str, Any]]:
    """根据已识别的端口驱动列表，正向提取全部标签型 PLC 符号（277/535/445/121/627）。"""
    driver_ids = {int(d["driver_id"]) for d in devices if d.get("driver_id") is not None}
    tags: list[dict[str, Any]] = []
    seen: set[str] = set()

    def _extend(items: list[dict[str, Any]]) -> None:
        for it in items:
            nm = str(it.get("name") or "")
            if nm and nm not in seen:
                seen.add(nm)
                tags.append(it)

    # 1. CODESYS V3 (277) 或含 Application.* 符号段
    if 277 in driver_ids or not (driver_ids & {535, 445, 121, 627}):
        _extend(_parse_symbolic_tag_block(stream, archive_version))

    # 2. 535 / 445 / 121 / 627 端口符号区正向提取（按各端口真实边界精准切片）
    if driver_ids & {535, 445, 121, 627}:
        slices = _locate_port_slices(stream, devices)
        if 535 in slices:
            _extend(_parse_siemens_535_symbols(slices[535]))
        if 445 in slices:
            _extend(_parse_omron_445_symbols(slices[445]))
        if 121 in slices:
            _extend(_parse_rockwell_121_symbols(slices[121]))
        if 627 in slices:
            _extend(_parse_inovance_627_symbols(slices[627]))

    return tags


def _extract_devices_from_cport(stream: bytes) -> list[dict[str, Any]]:
    """纯 Python Clean-Room 解析二进制 CPortObject 端口表，真实提取 driver_id 与设备名。"""
    utc_sig = "(UTC".encode("utf-16le")
    lh_sig = "Local HMI".encode("utf-16le")
    utc = stream.find(utc_sig)
    search_end = utc if utc > 0 else len(stream)
    search_start = max(0, search_end - 2_000_000)
    lh = stream.rfind(lh_sig, search_start, search_end)
    if lh < 6:
        return []
    port_count = struct.unpack_from("<H", stream, lh - 6)[0]
    if not (1 <= port_count <= 64):
        return []

    devices: list[dict[str, Any]] = []
    cur = lh - 4
    for idx in range(port_count):
        found = -1
        scan = cur
        limit = search_end if idx > 0 else min(search_end, scan + 16)
        while scan < limit:
            i = stream.find(b"\xff\xfe\xff", scan, limit)
            if i < 0 or i + 4 >= len(stream):
                break
            nlen = stream[i + 3]
            name_end = i + 4 + nlen * 2
            if 2 <= nlen <= 96 and name_end + 4 <= len(stream):
                raw_name = stream[i + 4 : name_end]
                try:
                    name = raw_name.decode("utf-16le")
                except UnicodeDecodeError:
                    scan = i + 3
                    continue
                did = struct.unpack_from("<H", stream, name_end)[0]
                if all(32 <= ord(ch) < 0xFFFE for ch in name) and (did == 255 or 1 <= did <= 2000):
                    if idx == 0 or (not name.startswith("(UTC") and name not in ("Binary", "ASCII", "Unicode", "Arial")):
                        found = i
                        devices.append({
                            "id": idx,
                            "name": name,
                            "driver": name,
                            "driver_id": int(did),
                            "kind": "local" if did == 255 else "plc",
                            "_stream_off": i,
                        })
                        cur = name_end + 180
                        break
            scan = i + 3
        if found < 0:
            break
    return devices


def _extract_devices(stream: bytes, has_codesys_tags: bool) -> list[dict[str, Any]]:
    parsed = _extract_devices_from_cport(stream)
    if parsed:
        return parsed
    devices: list[dict[str, Any]] = [
        {"id": 0, "name": "Local HMI", "driver": "Local HMI", "driver_id": 255, "kind": "local"}
    ]
    if has_codesys_tags:
        devices.append({"id": 1, "name": "CODESYS V3", "driver": "CODESYS V3 (Ethernet)", "driver_id": 277, "kind": "plc"})
    return devices


def parse_devices_and_tags(
    stream: bytes,
    archive_version: int = 492,
    *,
    control_count: int = 0,
) -> dict[str, Any]:
    """提取设备清单、5 大标签型 PLC 正向符号表、操作记录总开关与确定性 binding_audit SHA-256。"""
    devices_raw = _extract_devices(stream, has_codesys_tags=(b"Application." in stream))
    symbolic_tags = extract_symbolic_tags_for_drivers(stream, devices_raw, archive_version)
    devices = [{k: v for k, v in d.items() if not k.startswith("_")} for d in devices_raw]
    oplog_enabled = detect_operation_log_enabled(stream)

    canonical_payload = json.dumps(
        {
            "controls": int(control_count),
            "devices": [d["name"] for d in devices],
            "symbolic_tags": [(t["name"], t["data_type"]) for t in symbolic_tags],
        },
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    digest = hashlib.sha256(canonical_payload).hexdigest()

    return {
        "devices": devices,
        "symbolic_tags": symbolic_tags,
        "operation_log_enabled": oplog_enabled,
        "binding_audit": {
            "controls": int(control_count),
            "symbolic_tag_count": len(symbolic_tags),
            "algorithm": "SHA-256",
            "digest": digest,
        },
    }
