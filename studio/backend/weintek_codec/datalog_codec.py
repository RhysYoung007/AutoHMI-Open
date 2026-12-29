# -*- coding: utf-8 -*-
"""Clean-Room 资料取样 (CDataLog) 解析、能力门禁与趋势/历史控件 datalog_index 标定模块。

设计说明：
  - 100% Clean-Room 自研，零依赖 superebpro-mcp-main；
  - 所有未获单变量 A/B 样本完全证实的子字段均诚实标记为 "uncalibrated"，绝不猜造。
"""
from __future__ import annotations

import re
import struct
from dataclasses import asdict, dataclass, field
from typing import Any, Sequence

_CDATALOG_TAG = b"\xff\xff\x01\x00\x08\x00CDataLog"
_CDATAFORMAT_TAG = b"\xff\xff\x01\x00\x0b\x00CDataFormat"

_NON_NUMERIC_TYPES = frozenset({"bool", "boolean", "bit", "string", "wstring", "char", "text", "str"})
_ADDR_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*?)[\s\-]?(\d+)$")

CALIBRATION_META: dict[str, Any] = {
    "pt41_trend_display": {
        "datalog_index": {
            "status": "calibrated_verified_497",
            "anchor_hex": "040029",
            "dual_sync_offsets": "raw_0x29[25+64*35] (u8) & raw_0x29[-2:] (u16)",
            "width_bytes": 1,
            "note": "已在 EBPro 6.10.02.497 实机 0错误0警告 锁定双同步偏移",
        },
        "per_channel_y_bounds": {
            "status": "calibrated_verified_497",
            "stride_bytes": 35,
            "layout": "u8 active(2=on/1=off), u8 0, u8 0, f64 y_min, f64 y_min2, f64 1.0, f64 y_max",
        },
        "y_axis_min": "calibrated_verified_497",
        "y_axis_max": "calibrated_verified_497",
        "channel_colors": "calibrated_verified_497",
        "x_axis_font": {
            "status": "calibrated_verified_497",
            "layout": "std_wstring(font_name) + u8(font_size) at raw_0x29 tail",
        },
    },
    "pt57_history_data_display": {
        "datalog_index": {
            "status": "calibrated_verified_497",
            "anchor_hex": "000239",
            "raw_0x39_offset": 4,
            "width_bytes": 4,
            "note": "经 event_display_flat_492.bin 与 EBPro 497 实机编译锁定 raw_0x39[4:8] (u32) + sub_modes[0]",
        },
        "column_widths": "uncalibrated",
        "column_visibility_mask": "calibrated_verified_497 (raw_0x39[22:122] 100B visibility flags; pixel widths auto-computed by EBPro)",
        "time_format": "calibrated_verified_497 (raw_0x39[0:4] b4_39=[show_time, time_format_flag, show_date, 1])",
    },
}


@dataclass
class DataLogChannel:
    name: str
    data_type: str = "uint16"
    address: str = ""
    device_name: str = ""
    word_width: int = 1


@dataclass
class DataLogInfo:
    index: int
    name: str
    mode: str = "periodic"
    interval_ms: int = 1000
    retention_days: int = 0
    device_name: str = "Local HMI"
    address: str = ""
    history_folder: str = ""
    channels: list[DataLogChannel] = field(default_factory=list)
    start_offset: int = 0
    end_offset: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _infer_word_width(data_type: str) -> int:
    dt = str(data_type or "").lower()
    if any(k in dt for k in ("64", "double", "lword", "lint", "ulint")):
        return 4
    if any(k in dt for k in ("32", "float", "real", "dword", "dint", "udint")):
        return 2
    return 1


def _read_cstring_at(buf: bytes, pos: int) -> tuple[str, int] | None:
    """在 pos 处读取 EBPro CStringW (FF FE FF <len> <UTF-16LE>)。"""
    if pos + 4 > len(buf) or buf[pos : pos + 3] != b"\xff\xfe\xff":
        return None
    n = buf[pos + 3]
    end = pos + 4 + n * 2
    if n == 0xFF or end > len(buf):
        return None
    try:
        s = buf[pos + 4 : end].decode("utf-16-le")
    except UnicodeDecodeError:
        return None
    return s, end


def _clean_label(s: str) -> str:
    return "".join(ch for ch in (s or "") if ch.isprintable() and ch != "\ufffd").strip()


def _parse_single_datalog_chunk(
    idx: int,
    chunk: bytes,
    start_off: int,
    end_off: int,
    *,
    sampling_mode_byte: int = 0,
) -> DataLogInfo:
    """从单个 CDataLog 字节块尽力提取结构化字段（零猜造、零崩溃）。"""
    # 收集该块内所有带偏移的 CStringW
    strs: list[tuple[int, str]] = []
    pos = 0
    while pos < len(chunk) - 4:
        i = chunk.find(b"\xff\xfe\xff", pos)
        if i < 0:
            break
        res = _read_cstring_at(chunk, i)
        if res is not None:
            txt, nxt = res
            strs.append((i, _clean_label(txt)))
            pos = nxt
        else:
            pos = i + 3

    name = strs[0][1] if len(strs) >= 1 else ""
    device_name = strs[1][1] if len(strs) >= 2 and strs[1][1] else "Local HMI"
    addr_str = ""
    if len(strs) >= 5 and strs[4][1].isdigit():
        addr_str = strs[4][1]
    elif len(strs) >= 4 and strs[3][1].isdigit():
        addr_str = strs[3][1]

    # 检索采样周期与采样模式（先读 sampling_mode 字节 + addrs[1] 触发位 strs[5]）
    interval_ms = 1000
    mode = "bit_trigger" if int(sampling_mode_byte) == 1 else "periodic"
    # CDataLog 对象首字节即为 sampling_mode（0=periodic, 1=bit_trigger）；chunk 紧接在 sampling_mode 后或含于 start_off-1
    if len(strs) >= 8:
        after_s7 = strs[7][0] + 4 + len(strs[7][1]) * 2
        if after_s7 + 16 <= len(chunk):
            cand = struct.unpack_from("<I", chunk, after_s7 + 12)[0]
            if 50 <= cand <= 3_600_000:
                interval_ms = int(cand)
        # addrs[0]=strs[4](读址), addrs[1]=strs[5](触发位地址，非空非 "0" 即触发式取样！)
        if len(strs) >= 6 and strs[5][1] not in ("", "0"):
            mode = "bit_trigger"

    # history_folder_name 通常紧跟在 interval 区之后（如 'log_main' / 'log000' / 'process_log'）
    history_folder = ""
    if len(strs) >= 9:
        history_folder = strs[8][1]

    # 解析通道列表：优先查找 CDataFormat 之后的非空短名称
    channels: list[DataLogChannel] = []
    fmt_pos = chunk.find(_CDATAFORMAT_TAG)
    ch_start = fmt_pos + len(_CDATAFORMAT_TAG) if fmt_pos >= 0 else 0
    if ch_start > 0:
        ch_strs = [(o, t) for o, t in strs if o >= ch_start and t]
        for ci, (_, cname) in enumerate(ch_strs[:32]):
            if cname in ("Local HMI", "LB", "LW"):
                continue
            dt = "uint16"
            if "float" in cname.lower() or "real" in cname.lower():
                dt = "float32"
            elif "32" in cname:
                dt = "uint32"
            channels.append(
                DataLogChannel(
                    name=cname,
                    data_type=dt,
                    address=addr_str if ci == 0 else "",
                    device_name=device_name,
                    word_width=_infer_word_width(dt),
                )
            )

    return DataLogInfo(
        index=idx,
        name=name or f"DataLog_{idx}",
        mode=mode,
        interval_ms=interval_ms,
        retention_days=0,
        device_name=device_name,
        address=addr_str,
        history_folder=history_folder,
        channels=channels,
        start_offset=start_off,
        end_offset=end_off,
    )


def parse_datalogs(stream: bytes, archive_version: int = 492) -> list[DataLogInfo]:
    """解析 .cmtp/.emtp 明文流中的全部 CDataLog 资料取样组。"""
    _ = archive_version
    first = stream.find(_CDATALOG_TAG)
    if first < 2:
        return []
    count = struct.unpack_from("<H", stream, first - 2)[0]
    if count == 0 or count > 256:
        return []

    # 定位各条记录起点：第 0 条始于 _CDATALOG_TAG + len + 1（跳过 0x00 标志字节），
    # 后续记录在紧随前条末尾的 CDataFormat 通道区之后以 \xff\xfe\xff 开始或 \x80XX 引用。
    starts: list[int] = [first + len(_CDATALOG_TAG) + 1]
    if count > 1:
        # 使用 `0x00 0x09 0x00 "Local HMI"` 或 `CDataFormat` 锚点分割各组
        search_pos = starts[0]
        for _ in range(1, count):
            # 在下一个 `0x00 0x08 0x01 0x00` 或 `0x00 0x09 0x00 Local HMI` 之前不会出现新组；
            # 最稳妥锚点：下一个 `0xFF 0xFE 0xFF <len> <name>` 且紧跟 `0xFF 0xFE 0xFF <dev_len> <dev>`
            found_next = -1
            p = search_pos + 120
            limit = min(len(stream) - 40, search_pos + 8192)
            while p < limit:
                cand = stream.find(b"\xff\xfe\xff", p, limit)
                if cand < 0:
                    break
                r1 = _read_cstring_at(stream, cand)
                if r1 is not None:
                    t1, after1 = r1
                    r2 = _read_cstring_at(stream, after1)
                    if r2 is not None:
                        t2, _ = r2
                        # 第二串通常是设备名（如 "Local HMI" / "MainPLC"），且前一字节常为 0x01/0x02/class ref
                        if (
                            t2 in ("Local HMI", "MainPLC")
                            or ("PLC" in t2)
                            or ("HMI" in t2)
                        ) and cand - search_pos >= 150:
                            # 排除首组自身第 1/2/3 个 'Local HMI' 重复字段
                            if t1 != "Local HMI" or stream[cand - 1] in (0x01, 0x02, 0x00):
                                # 确认不是首组刚结束时的 3 连续 Local HMI
                                if not (len(starts) == 1 and t1 == "Local HMI" and cand - starts[0] < 100):
                                    found_next = cand
                                    break
                p = cand + 3
            if found_next < 0:
                break
            starts.append(found_next)
            search_pos = found_next

    out: list[DataLogInfo] = []
    for i, st in enumerate(starts):
        ed = starts[i + 1] if (i + 1 < len(starts)) else min(len(stream), st + 2048)
        sm_byte = int(stream[st - 1]) if st >= 1 else 0
        out.append(_parse_single_datalog_chunk(i, stream[st:ed], st, ed, sampling_mode_byte=sm_byte))
    return out


def _parse_numeric_addr(addr: str) -> tuple[str, int] | None:
    s = str(addr or "").strip()
    if not s or "." in s:
        return None
    m = _ADDR_RE.match(s)
    if not m:
        return None
    return m.group(1).upper(), int(m.group(2))


def validate_datalogs(
    datalogs: Sequence[dict[str, Any] | DataLogInfo],
    *,
    target_ext: str = ".cmtp",
) -> dict[str, Any]:
    """伯途同款资料取样能力门禁校验。"""
    ext = str(target_ext or ".cmtp").strip().lower()
    if not ext.startswith("."):
        ext = "." + ext

    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    seen_names: set[str] = set()

    for idx, raw_item in enumerate(datalogs):
        item = raw_item.to_dict() if isinstance(raw_item, DataLogInfo) else dict(raw_item)
        name = str(item.get("name") or "").strip()
        group_dev = str(item.get("device_name") or "").strip()
        interval_ms = int(item.get("interval_ms") or 1000)
        channels = list(item.get("channels") or [])

        # 1) 重名检查
        if name:
            nl = name.lower()
            if nl in seen_names:
                errors.append({"code": "DATALOG_DUPLICATE_NAME", "group_index": idx, "name": name, "message": f"取样组重名: {name}"})
            seen_names.add(nl)

        # 2) 通道数量门禁 (1..16)
        if len(channels) == 0:
            errors.append({"code": "TREND_CHANNELS_EMPTY", "group_index": idx, "name": name, "message": "取样组至少需要 1 个通道"})
        elif len(channels) > 16:
            errors.append({
                "code": "TREND_CHANNELS_EXCEED_LIMIT",
                "group_index": idx,
                "name": name,
                "count": len(channels),
                "message": f"单组通道数 {len(channels)} 超过上限 16",
            })

        # 3) 采样周期告警 (<100ms)
        if interval_ms < 100:
            warnings.append({
                "code": "TREND_SAMPLING_MS_LOW",
                "group_index": idx,
                "name": name,
                "interval_ms": interval_ms,
                "message": f"采样周期过短 ({interval_ms}ms < 100ms)",
            })

        # 4) 通道类型门禁（禁 Bool / String）
        for ci, ch in enumerate(channels):
            cd = ch if isinstance(ch, dict) else asdict(ch)
            dt = str(cd.get("data_type") or cd.get("type") or "").strip().lower()
            if dt in _NON_NUMERIC_TYPES:
                errors.append({
                    "code": "IR_TREND_TAG_NON_NUMERIC",
                    "group_index": idx,
                    "channel_index": ci,
                    "data_type": dt,
                    "message": f"通道 {ci} 类型 {dt!r} 非数值型，禁止用于趋势/取样",
                })

        # 5) .emtp 连续地址硬门禁（.cmtp 放行跨 DB 符号与非连续）
        if ext == ".emtp" and len(channels) >= 2:
            prev_dev: str | None = None
            prev_area: str | None = None
            prev_end: int | None = None
            emtp_ok = True
            reason = ""
            for ci, ch in enumerate(channels):
                cd = ch if isinstance(ch, dict) else asdict(ch)
                c_dev = str(cd.get("device_name") or group_dev).strip()
                c_addr = str(cd.get("address") or "").strip()
                c_dt = str(cd.get("data_type") or cd.get("type") or "uint16")
                c_w = int(cd.get("word_width") or _infer_word_width(c_dt))
                parsed = _parse_numeric_addr(c_addr)
                if parsed is None:
                    emtp_ok = False
                    reason = f"通道 {ci} 地址 {c_addr!r} 含符号或非数字偏移"
                    break
                area, num = parsed
                if prev_dev is not None and c_dev != prev_dev:
                    emtp_ok = False
                    reason = f"通道 {ci} 跨设备 ({prev_dev!r} -> {c_dev!r})"
                    break
                if prev_area is not None and area != prev_area:
                    emtp_ok = False
                    reason = f"通道 {ci} 跨寄存器区 ({prev_area!r} -> {area!r})"
                    break
                if prev_end is not None and num != prev_end:
                    emtp_ok = False
                    reason = f"通道 {ci} 地址不连续 (期望 {prev_area}{prev_end}, 实际 {c_addr})"
                    break
                prev_dev = c_dev
                prev_area = area
                prev_end = num + c_w
            if not emtp_ok:
                errors.append({
                    "code": "CAP_TREND_EMTP_NONCONTIGUOUS_UNSUPPORTED",
                    "group_index": idx,
                    "name": name,
                    "message": f".emtp 目标机型不支持非连续/跨设备/符号取样: {reason}",
                })

    return {
        "ok": len(errors) == 0,
        "target_ext": ext,
        "group_count": len(datalogs),
        "errors": errors,
        "warnings": warnings,
    }


def _find_datalog_index_offsets(part_blob: bytes, part_type: int) -> list[int]:
    """在 pt=41 (trend_display) / pt=57 (history_data_display) 控件字节块内精确定位全部 datalog_index 偏移。

    单变量 A/B 实证（datalog_index = 0 vs 1 vs 2）：
      - pt=41：两处同步存储，分别紧邻 `01 01 00 ff fe ff 01` 前 1B 与 `00 00 00 00 10 00 <u16 idx> 29 00 00 00 00 01`；
      - pt=57：两处同步存储，分别位于 `sub_modes[0]`（`02 01 01 01 00 00 00 01` 后 1B）与 `type_params.datalog_index`
               （`ff fe ff 00 01 00 00 01` 后紧接 `<u32 idx> 09 00 20 00`）。
    """
    pt = int(part_type)
    offs: list[int] = []
    if pt == 41:
        # 锚点 2（高置信度）：... 00 00 00 00 10 00 <idx_lo> 00 29 00 00 00 00 01
        sig2 = b"\x29\x00\x00\x00\x00\x01"
        p2 = part_blob.find(sig2, 500)
        while p2 >= 8:
            if part_blob[p2 - 8 : p2 - 2] == b"\x00\x00\x00\x00\x10\x00" and part_blob[p2 - 1] == 0:
                offs.append(p2 - 2)
                break
            p2 = part_blob.find(sig2, p2 + 1)
        # 锚点 1：... 59 40 <idx> 01 01 00 ff fe ff 01
        sig1 = b"\x01\x01\x00\xff\xfe\xff\x01"
        p1 = part_blob.find(sig1, 500)
        if p1 >= 1 and (not offs or abs((p1 - 1) - offs[0]) <= 80):
            offs.insert(0, p1 - 1)
        # 兼容老母本回退锚点
        if not offs:
            pos = part_blob.find(b"\x04\x00\x29", 1000, min(len(part_blob), 3500))
            if pos >= 0 and pos + 6 <= len(part_blob) and part_blob[pos + 4 : pos + 6] == b"\x00\x00":
                offs.append(pos + 3)
        return offs

    if pt == 57:
        # 锚点 1：sub_modes[0]（紧跟 02 01 01 01 00 00 00 01 或 01 00 00 00 01 在前缀区）
        s1 = b"\x02\x01\x01\x01\x00\x00\x00\x01"
        p1 = part_blob.find(s1, 40, min(len(part_blob), 400))
        if p1 >= 0 and p1 + len(s1) + 2 <= len(part_blob):
            offs.append(p1 + len(s1))
        # 锚点 2A：make_history_data_display 格式 (ff fe ff 00 01 00 00 01 + <u32 idx> + 09 00 20 00)
        s2 = b"\xff\xfe\xff\x00\x01\x00\x00\x01"
        p2 = part_blob.find(s2, 120, min(len(part_blob), 600))
        if p2 >= 0 and p2 + len(s2) + 8 <= len(part_blob) and part_blob[p2 + len(s2) + 4 : p2 + len(s2) + 8] in (b"\x09\x00\x20\x00", b"\x09\x00\x22\x00"):
            offs.append(p2 + len(s2))
        # 锚点 2B：真机 flat_492 raw_0x39 格式 (b4_39 4B + <u32 idx> + 09 00 22/20 00)
        if len(offs) < 2:
            for tail_sig in (b"\x09\x00\x22\x00\x02\x00", b"\x09\x00\x20\x00\x02\x00"):
                p3 = part_blob.find(tail_sig, 120, min(len(part_blob), 600))
                if p3 >= 8 and part_blob[p3 - 3 : p3] == b"\x00\x00\x00":
                    idx_off = p3 - 4
                    if idx_off not in offs:
                        offs.append(idx_off)
                    break
        if not offs:
            for anchor in (b"\x00\x02\x39", b"\x00\x39"):
                pos = part_blob.find(anchor, 200, min(len(part_blob), 1024))
                if pos >= 0:
                    idx_off = pos + len(anchor)
                    if idx_off + 4 <= len(part_blob) and part_blob[idx_off + 1 : idx_off + 3] == b"\x00\x00":
                        offs.append(idx_off)
                        break
        return offs
    return []


def _find_datalog_index_offset(part_blob: bytes, part_type: int) -> int | None:
    """在 pt=41 / pt=57 控件字节块内定位主 datalog_index 字节偏移。"""
    offs = _find_datalog_index_offsets(part_blob, part_type)
    return offs[0] if offs else None


def read_widget_datalog_index(part_blob: bytes, part_type: int) -> int | None:
    """读取 pt=41 (trend_display) 或 pt=57 (history_data_display) 的 datalog_index。"""
    offs = _find_datalog_index_offsets(part_blob, part_type)
    if not offs:
        return None
    return int(part_blob[offs[-1]])


def patch_widget_datalog_index(part_blob: bytes, part_type: int, datalog_index: int) -> bytes:
    """原地等长同步修补 pt=41 / pt=57 全部 datalog_index 字段（严禁改变字节流长度）。"""
    val = int(datalog_index)
    if not (0 <= val <= 255):
        raise ValueError(f"datalog_index 超出 u8 范围 (0..255): {val}")
    offs = _find_datalog_index_offsets(part_blob, part_type)
    if not offs:
        raise ValueError(f"未在 pt={part_type} 控件块内定位到 datalog_index 偏移")
    buf = bytearray(part_blob)
    for off in offs:
        buf[off] = val
    return bytes(buf)
