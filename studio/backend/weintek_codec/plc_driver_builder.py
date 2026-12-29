# -*- coding: utf-8 -*-
"""统一多品牌 PLC 驱动装配与外部 PLC 全能力写入引擎（V3-R1/R2/R3）。

核心能力：
  - 以本机 EBPro 6.10.02.497 真值表 (driver_reg_table.py + harvested_drivers_497.json) 为唯一权威，
    支持 34 款精标高置信驱动 + 94 款自动收割驱动（以太网 + 串口 11 档实证波特率 + MODBUS Server + 单屏多 PLC 混连）；
  - 精确对齐 EasyBuilder Pro.exe @0xE79492 / @0x3BA2B08 实证串口 CPortObject 字节布局（纠正 emtp_toolkit 串口错位）；
  - 支持 11 类产线控件（bit_switch / toggle_switch / bit_lamp / word_lamp / word_set / numeric_input /
    numeric_display / ascii_input / ascii_display / function_key / bar_graph / meter）；
  - 支持实证数值 data_format 枚举、输入上下限、线性缩放、控件级安全等级（Class A..L）与位互锁；
  - 支持全局 PLC 控制（W0 pt=47）、全局资料传输（W1 pt=52）、外部 PLC 报警/取样/标签、UAC 账户与跨 PLC 宏静态校验写入。
"""
from __future__ import annotations

import ipaddress
import json
import struct
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio.backend.paths import ROOT as _PATHS_ROOT, resolve_superebpro_python
from studio.backend.weintek_codec.archive_reader import read_weintek_archive
from studio.backend.weintek_codec.driver_reg_table import (
    get_driver_spec,
    match_driver_spec,
    query_harvested_driver,
    resolve_any_driver_area,
)
from studio.backend.weintek_codec.ebpro_advanced_codec import (
    DATA_TRANSFER_MODES,
    PLC_CONTROL_ACTIONS,
    PLC_CONTROL_TRIGGERS,
    SECURITY_CLASS_LETTERS,
    SERIAL_BAUD_CODES,
    SERIAL_INTERFACE_CODES,
    SERIAL_PARITY_CODES,
    resolve_numeric_data_format,
    validate_macro_plc_bindings,
)

DEFAULT_TEMPLATE_CMTP = _PATHS_ROOT / "assets" / "templates" / "template_cmt3169x_1920x1080.cmtp"
DEFAULT_TEMPLATE_EMTP = _PATHS_ROOT / "assets" / "templates" / "template_1024x600.emtp"

# 11 档实证波特率枚举（EasyBuilder Pro.exe @0xE79492）
_BAUD_CODE_MAP = dict(SERIAL_BAUD_CODES)
_PARITY_MAP = {
    "none": 0, "n": 0, "0": 0,
    "even": 1, "e": 1, "1": 1,
    "odd": 2, "o": 2, "2": 2,
}
_SERIAL_IFACE_MAP = {
    "rs232": 0, "rs-232": 0, "232": 0, "0": 0,
    "rs485_2w": 1, "rs-485 2w": 1, "rs485": 1, "485": 1, "1": 1, "2": 1,
    "rs485_4w": 2, "rs-485 4w": 2, "485_4w": 2, "3": 2,
}
_ALARM_COND_MAP = {
    "==": 2, "eq": 2,
    "!=": 3, "ne": 3,
    ">": 4, "gt": 4,
    "<": 5, "lt": 5,
    ">=": 6, "ge": 6,
    "<=": 7, "le": 7,
}
_DATALOG_FMT_MAP = {
    "bcd16": 0,
    "bcd32": 1,
    "uint16": 2,
    "uint32": 3,
    "int16": 4,
    "int32": 5,
    "float32": 6,
    "ascii": 7,
}
_WRITE_WIDGET_KINDS = frozenset({"bit_switch", "toggle_switch", "numeric_input", "word_set", "ascii_input"})
_BIT_WIDGET_KINDS = frozenset({"bit_switch", "toggle_switch", "bit_lamp"})
_NO_ADDR_WIDGET_KINDS = frozenset({"function_key"})


class PlcDriverConfigError(ValueError):
    """Fail-Closed PLC 驱动或地址校验异常。"""


def _parse_hex_rgb(val: str | int | None, default: int) -> int:
    if val is None:
        return default
    if isinstance(val, int):
        return int(val)
    s = str(val).strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) == 6:
        try:
            r, g, b = int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
            return (b << 16) | (g << 8) | r
        except ValueError:
            pass
    return default


def _normalize_security_class(raw: str | int | None) -> int:
    if raw is None or raw == "":
        return 0
    if isinstance(raw, int):
        if 0 <= raw <= 12:
            return raw
        raise PlcDriverConfigError(f"SECURITY_CLASS_INVALID: 安全等级须在 A..L 或 0..12 ({raw})")
    tok = str(raw).strip().upper()
    if tok in ("", "NONE", "0"):
        return 0
    if tok.startswith("CLASS"):
        tok = tok[5:].strip()
    if tok in SECURITY_CLASS_LETTERS:
        return SECURITY_CLASS_LETTERS.index(tok) + 1
    if tok.isdigit() and 0 <= int(tok) <= 12:
        return int(tok)
    raise PlcDriverConfigError(f"SECURITY_CLASS_INVALID: 不支持的安全等级 '{raw}'（支持 A..L）")


def _normalize_port_spec(raw: dict[str, Any], index: int) -> dict[str, Any]:
    """按 EBPro 497 真值表归一化并校验单个 PLC 端口配置（支持以太网 + 11 档实证串口 + MODBUS Server）。"""
    drv_raw = raw.get("driver_id") if raw.get("driver_id") is not None else (raw.get("driver") or raw.get("protocol") or "")
    spec = get_driver_spec(drv_raw) or match_driver_spec(str(drv_raw))
    if spec is not None:
        if spec.driver_id == 255:
            raise PlcDriverConfigError("Local HMI (255) 为内置设备，无需作为外部 PLC 端口添加")
        driver_id = spec.driver_id
        driver_key = spec.key
        driver_name = spec.display_name
        default_port = spec.default_port
        default_station = spec.default_station
        default_iface = spec.interface
        default_smode = spec.serial_mode
    else:
        harv = None
        if str(drv_raw).strip().isdigit():
            harv = query_harvested_driver(int(str(drv_raw).strip()))
        if not harv:
            raise PlcDriverConfigError(f"UNSUPPORTED_DRIVER: 未知 PLC 驱动 {drv_raw!r}")
        driver_id = int(harv["driver_id"])
        driver_key = f"driver_{driver_id}"
        driver_name = str(harv.get("name") or f"PLC_{driver_id}")
        default_port = int(harv.get("default_port") or 502)
        default_station = int(harv.get("default_station") or 1)
        default_iface = "serial" if default_port == 0 else "ethernet"
        default_smode = 1

    name = str(raw.get("name") or raw.get("id") or f"PLC_{index + 1}").strip()
    if not name or name.lower() == "local hmi":
        raise PlcDriverConfigError(f"PLC 端口名称非法: {name!r}")

    iface = str(raw.get("interface") or default_iface).strip().lower()
    if iface not in ("ethernet", "serial"):
        raise PlcDriverConfigError(f"不支持的通讯接口类型 {iface!r}（仅支持 ethernet / serial）")

    station = int(raw.get("station", raw.get("station_no", default_station)))
    if not (0 <= station <= 255):
        raise PlcDriverConfigError(f"站号越界 ({station})，需在 0..255")

    timeout_100ms = max(1, min(600, int(raw.get("timeout_100ms", 10))))
    retry = max(0, min(10, int(raw.get("retry", 2))))
    max_read_words = max(1, min(256, int(raw.get("max_read_words", 64 if driver_id in (582, 615, 299, 477, 139) else 32))))

    out: dict[str, Any] = {
        "name": name,
        "driver_id": driver_id,
        "driver_key": driver_key,
        "driver_name": driver_name,
        "interface": iface,
        "station": station,
        "timeout_100ms": timeout_100ms,
        "retry": retry,
        "max_read_words": max_read_words,
    }

    if iface == "ethernet":
        ip_raw = str(raw.get("ip") or ("127.0.0.1" if driver_id == 54 else "")).strip()
        try:
            ipaddress.IPv4Address(ip_raw)
        except Exception as exc:
            raise PlcDriverConfigError(f"以太网 PLC {name!r} 缺少合法 IPv4 地址: {ip_raw!r}") from exc
        tcp_port = int(raw.get("port", default_port or 502))
        if not (1 <= tcp_port <= 65535):
            raise PlcDriverConfigError(f"TCP 端口越界 ({tcp_port})，需在 1..65535")
        out["ip"] = ip_raw
        out["port"] = tcp_port
        out["use_udp"] = bool(raw.get("use_udp", False))
    else:
        com_port = int(raw.get("com_port", 1))
        if not (1 <= com_port <= 3):
            raise PlcDriverConfigError(f"串口 COM 号越界 (COM{com_port})，威纶通屏通常为 COM1..COM3")
        baud = int(raw.get("baud_rate", raw.get("baud", 9600)))
        if baud not in _BAUD_CODE_MAP:
            raise PlcDriverConfigError(
                f"不支持的波特率 {baud}（支持 {sorted(_BAUD_CODE_MAP.keys())}）"
            )
        data_bits = int(raw.get("data_bits", 8))
        if data_bits not in (7, 8):
            raise PlcDriverConfigError(f"数据位仅支持 7 或 8，实际 {data_bits}")
        stop_bits = int(raw.get("stop_bits", 1))
        if stop_bits not in (1, 2):
            raise PlcDriverConfigError(f"停止位仅支持 1 或 2，实际 {stop_bits}")
        par_raw = str(raw.get("parity", "even")).strip().lower()
        if par_raw not in _PARITY_MAP:
            raise PlcDriverConfigError(f"不支持的校验位 {par_raw!r}（none/even/odd）")
        sm_raw = str(raw.get("serial_mode", raw.get("serial_interface", default_smode))).strip().lower()
        if sm_raw not in _SERIAL_IFACE_MAP:
            raise PlcDriverConfigError(f"不支持的串口接口模式 {sm_raw!r}（rs232/rs485_2w/rs485_4w）")
        out["com_port"] = com_port
        out["baud_rate"] = baud
        out["baud_rate_code"] = _BAUD_CODE_MAP[baud]
        out["data_bits"] = data_bits
        out["stop_bits"] = stop_bits
        out["parity"] = _PARITY_MAP[par_raw]
        out["serial_interface_code"] = _SERIAL_IFACE_MAP[sm_raw]
        out["serial_mode"] = out["baud_rate_code"]

    return out


def _resolve_device_addr(
    device_name: str,
    raw_addr: str,
    ports_by_name: dict[str, dict[str, Any]],
    *,
    expect_bit: bool | None = None,
    for_write: bool = False,
) -> dict[str, Any]:
    """将 (device_name, raw_addr) 严格校验并翻译为 (device, reg_code, pure_addr, is_bit)。"""
    dev = str(device_name or "Local HMI").strip() or "Local HMI"
    if dev.lower() in ("local hmi", "local_hmi", "internal", "local"):
        dev = "Local HMI"
        drv_ref: str | int = "local_hmi"
    else:
        port_cfg = ports_by_name.get(dev)
        if port_cfg is None:
            raise PlcDriverConfigError(f"UNDECLARED_DEVICE: 引用了未声明的 PLC 设备 {dev!r}（已声明: {sorted(ports_by_name)}）")
        drv_ref = port_cfg["driver_id"]

    info, pure, err = resolve_any_driver_area(drv_ref, raw_addr, expect_bit=expect_bit, for_write=for_write)
    if err or info is None or pure is None:
        raise PlcDriverConfigError(f"ADDRESS_INVALID [{dev} {raw_addr}]: {err}")
    return {
        "device": dev,
        "driver_id": int(info["driver_id"]),
        "area": info["area"],
        "reg_code": int(info["reg_code"]),
        "address": str(pure),
        "raw_address": str(raw_addr),
        "is_bit": bool(info["is_bit"]),
    }


def validate_plc_driver_payload(payload: dict[str, Any], *, target_ext: str = ".cmtp") -> dict[str, Any]:
    """在主进程做全量 Fail-Closed 静态校验并生成供二进制装配 Worker 消费的规范化清单。"""
    ext = str(payload.get("container_ext") or target_ext or ".cmtp").strip().lower()
    raw_ports = list(payload.get("ports") or [])
    ports: list[dict[str, Any]] = []
    ports_by_name: dict[str, dict[str, Any]] = {}
    used_com_ports: dict[int, str] = {}
    for idx, rp in enumerate(raw_ports):
        norm_p = _normalize_port_spec(rp, idx)
        if norm_p["name"] in ports_by_name:
            raise PlcDriverConfigError(f"DUPLICATE_DEVICE: 重复的 PLC 端口名 {norm_p['name']!r}")
        if norm_p["interface"] == "serial":
            cno = int(norm_p["com_port"])
            if cno in used_com_ports:
                raise PlcDriverConfigError(
                    f"DUPLICATE_COM_PORT: COM{cno} 已被串口设备 {used_com_ports[cno]!r} 占用，"
                    f"EBPro 不允许 {norm_p['name']!r} 重复绑定同一物理串口"
                )
            used_com_ports[cno] = norm_p["name"]
        ports.append(norm_p)
        ports_by_name[norm_p["name"]] = norm_p

    # 1. 校验控件列表（支持 11 类产线控件 + 安全等级 A..L + 位互锁 + 数值格式/上下限/线性缩放）
    widgets: list[dict[str, Any]] = []
    for idx, rw in enumerate(payload.get("widgets") or []):
        kind = str(rw.get("kind") or "numeric_display").strip().lower()
        rect = [int(v) for v in (rw.get("rect") or [40, 100 + idx * 70, 260, 152 + idx * 70])[:4]]
        idx_reg = int(rw.get("index_reg", 0))
        if not (0 <= idx_reg <= 31):
            raise PlcDriverConfigError(f"INDEX_REG_OUT_OF_RANGE: 索引寄存器编号须在 0..31 之间 ({idx_reg})")

        sec_cls = _normalize_security_class(rw.get("security_class"))
        hide_when_locked = bool(rw.get("hide_when_locked", rw.get("security_hide", False)))

        # 可选位互锁 / 使能控制地址
        interlock_cfg: dict[str, Any] | None = None
        il_raw = rw.get("interlock")
        if isinstance(il_raw, dict) and il_raw.get("address"):
            il_addr = _resolve_device_addr(
                str(il_raw.get("device") or "Local HMI"),
                str(il_raw["address"]),
                ports_by_name,
                expect_bit=True,
                for_write=False,
            )
            interlock_cfg = {
                "addr": il_addr,
                "enable_when_on": bool(il_raw.get("enable_when_on", True)),
                "hide_when_locked": bool(il_raw.get("hide_when_locked", hide_when_locked)),
            }
        elif rw.get("interlock_address"):
            il_addr = _resolve_device_addr(
                str(rw.get("interlock_device") or "Local HMI"),
                str(rw["interlock_address"]),
                ports_by_name,
                expect_bit=True,
                for_write=False,
            )
            interlock_cfg = {
                "addr": il_addr,
                "enable_when_on": bool(rw.get("interlock_enable_on", True)),
                "hide_when_locked": bool(rw.get("interlock_hide", hide_when_locked)),
            }

        addr_res: dict[str, Any] | None = None
        if kind not in _NO_ADDR_WIDGET_KINDS:
            is_bit_kind = kind in _BIT_WIDGET_KINDS
            for_write = kind in _WRITE_WIDGET_KINDS
            addr_res = _resolve_device_addr(
                str(rw.get("device") or "Local HMI"),
                str(rw.get("address") or ""),
                ports_by_name,
                expect_bit=is_bit_kind,
                for_write=for_write,
            )

        # 数值格式、上下限与线性缩放校验
        df_raw = rw.get("data_format")
        try:
            data_fmt = resolve_numeric_data_format(df_raw, default=6)
        except ValueError as exc:
            raise PlcDriverConfigError(str(exc)) from exc
        if ext == ".emtp" and data_fmt in (12, 13, 14):
            raise PlcDriverConfigError(f"UNSUPPORTED_64BIT_ON_EMTP: 经典屏 .emtp 不支持 64-bit 数值格式 ({df_raw})")

        low_limit = float(rw.get("low_limit", rw.get("min_limit", 0.0)))
        high_limit = float(rw.get("high_limit", rw.get("max_limit", 9999.0)))
        if kind == "numeric_input" and low_limit > high_limit:
            raise PlcDriverConfigError(f"NUMERIC_LIMIT_INVALID: low_limit ({low_limit}) > high_limit ({high_limit})")

        scaling_cfg: dict[str, float] | None = None
        sc_raw = rw.get("scaling")
        if isinstance(sc_raw, dict):
            rmin = float(sc_raw.get("raw_min", 0.0))
            rmax = float(sc_raw.get("raw_max", 4000.0))
            emin = float(sc_raw.get("eng_min", 0.0))
            emax = float(sc_raw.get("eng_max", 100.0))
            if rmin == rmax:
                raise PlcDriverConfigError("SCALING_INVALID: raw_min 与 raw_max 不可相等")
            scaling_cfg = {"raw_min": rmin, "raw_max": rmax, "eng_min": emin, "eng_max": emax}

        lbl_default = f"{addr_res['device']}:{addr_res['raw_address']}" if addr_res else str(rw.get("label") or "切换画面")
        w_rec: dict[str, Any] = {
            "window_id": int(rw.get("window_id", 10)),
            "kind": kind,
            "label": str(rw.get("label") or rw.get("text") or lbl_default),
            "rect": rect,
            "addr": addr_res,
            "index_reg": idx_reg,
            "security_class": sec_cls,
            "hide_when_locked": hide_when_locked,
            "interlock": interlock_cfg,
            "data_format": data_fmt,
            "int_digits": max(1, min(12, int(rw.get("int_digits", 5)))),
            "frac_digits": max(0, min(6, int(rw.get("frac_digits", 0)))),
            "low_limit": low_limit,
            "high_limit": high_limit,
            "scaling": scaling_cfg,
            "style": int(rw.get("style", 3)),
            "word_count": max(1, min(64, int(rw.get("word_count", 8)))),
            "unicode_str": bool(rw.get("unicode_str", False)),
            "min_val": float(rw.get("min_val", 0.0)),
            "max_val": float(rw.get("max_val", 100.0)),
            "direction": str(rw.get("direction") or "up").strip().lower(),
            "target_window": int(rw.get("target_window", 10)),
            "action": int(rw.get("action", 0)),
            "value": float(rw.get("value", 1.0)),
            "mode": int(rw.get("mode", 1)),
            "state_texts": list(rw.get("state_texts") or []),
            "state_colors": [_parse_hex_rgb(c, 0x00A000) for c in (rw.get("state_colors") or [])],
            "bar_color": _parse_hex_rgb(rw.get("bar_color"), 0xD47800),
            "bg_color": _parse_hex_rgb(rw.get("bg_color"), 0xFFFFFF),
        }
        widgets.append(w_rec)

    # 2. 校验外部/本地报警
    alarms: list[dict[str, Any]] = []
    for idx, ra in enumerate(payload.get("alarms") or []):
        kind = str(ra.get("kind") or ra.get("mode") or "bit").strip().lower()
        is_bit = kind == "bit"
        addr_res = _resolve_device_addr(
            str(ra.get("device") or "Local HMI"),
            str(ra.get("address") or ""),
            ports_by_name,
            expect_bit=is_bit,
            for_write=False,
        )
        msg = str(ra.get("message") or f"Alarm_{idx + 1}").strip()
        if not msg:
            raise PlcDriverConfigError(f"报警 #{idx} 文本不可为空")
        item: dict[str, Any] = {
            "kind": "bit" if is_bit else "word",
            "addr": addr_res,
            "message": msg[:120],
            "category": max(0, min(255, int(ra.get("category", 0)))),
        }
        if is_bit:
            item["trigger_on"] = bool(ra.get("trigger_on", True))
        else:
            cond_key = str(ra.get("condition") or ">").strip().lower()
            if cond_key not in _ALARM_COND_MAP:
                raise PlcDriverConfigError(f"不支持的字报警条件 {cond_key!r}")
            item["condition_code"] = _ALARM_COND_MAP[cond_key]
            item["threshold"] = float(ra.get("threshold", 80.0))
        alarms.append(item)

    # 3. 校验外部/本地资料取样
    datalogs: list[dict[str, Any]] = []
    for idx, rd in enumerate(payload.get("datalogs") or []):
        name = str(rd.get("name") or f"Log_{idx + 1}").strip()[:60]
        addr_res = _resolve_device_addr(
            str(rd.get("device") or "Local HMI"),
            str(rd.get("address") or ""),
            ports_by_name,
            expect_bit=False,
            for_write=False,
        )
        ch_list: list[dict[str, Any]] = []
        for ci, ch in enumerate(rd.get("channels") or [{"name": "CH1", "type": "uint16"}]):
            ct = str(ch.get("type") or "uint16").strip().lower()
            if ct not in _DATALOG_FMT_MAP:
                raise PlcDriverConfigError(f"不支持的资料取样通道类型 {ct!r}")
            ch_list.append({"name": str(ch.get("name") or f"CH{ci + 1}")[:40], "fmt_code": _DATALOG_FMT_MAP[ct]})
        dl_item: dict[str, Any] = {
            "name": name,
            "addr": addr_res,
            "channels": ch_list[:32],
            "history_folder": str(rd.get("history_folder") or f"plc_log_{idx}")[:40],
            "interval_sec": max(0.1, min(3600.0, float(rd.get("interval_sec", 1.0)))),
            "max_records": max(10, min(100000, int(rd.get("max_records", 1000)))),
        }
        if rd.get("trigger_address"):
            dl_item["trigger_addr"] = _resolve_device_addr(
                str(rd.get("trigger_device") or rd.get("device") or "Local HMI"),
                str(rd["trigger_address"]),
                ports_by_name,
                expect_bit=True,
                for_write=False,
            )
        datalogs.append(dl_item)

    # 4. 校验外部/本地地址标签
    tags: list[dict[str, Any]] = []
    seen_t: set[str] = set()
    for rt in payload.get("tags") or []:
        tname = str(rt.get("name") or "").strip()[:60]
        if not tname or tname in seen_t:
            continue
        seen_t.add(tname)
        addr_res = _resolve_device_addr(
            str(rt.get("device") or "Local HMI"),
            str(rt.get("address") or ""),
            ports_by_name,
            expect_bit=None,
            for_write=False,
        )
        tags.append(
            {
                "name": tname,
                "addr": addr_res,
                "comment": str(rt.get("comment") or "")[:100],
            }
        )

    # 5. 校验全局 PLC 控制 (W0 pt=47)
    plc_controls: list[dict[str, Any]] = []
    for idx, rc in enumerate(payload.get("plc_controls") or []):
        act_raw = rc.get("action", "change_window")
        if isinstance(act_raw, int):
            act_code = act_raw
        else:
            ak = str(act_raw).strip().lower()
            if ak not in PLC_CONTROL_ACTIONS:
                raise PlcDriverConfigError(f"PLC_CONTROL_ACTION_INVALID: 不支持的 PLC 控制动作 {act_raw!r}")
            act_code = PLC_CONTROL_ACTIONS[ak]
        trig_raw = rc.get("trigger_cond", "both_edges" if act_code == 0 else "off_to_on")
        if isinstance(trig_raw, int):
            trig_code = trig_raw
        else:
            tk = str(trig_raw).strip().lower()
            if tk not in PLC_CONTROL_TRIGGERS:
                raise PlcDriverConfigError(f"PLC_CONTROL_TRIGGER_INVALID: 不支持的触发条件 {trig_raw!r}")
            trig_code = PLC_CONTROL_TRIGGERS[tk]
        expect_bit = False if act_code in (0, 1) else True
        addr_res = _resolve_device_addr(
            str(rc.get("device") or "Local HMI"),
            str(rc.get("address") or ""),
            ports_by_name,
            expect_bit=expect_bit,
            for_write=False,
        )
        macro_id = int(rc.get("macro_id", 0)) if act_code == 6 else 0xFFFF
        if act_code == 6 and not (0 <= macro_id <= 255):
            raise PlcDriverConfigError(f"PLC_CONTROL_MACRO_ID_INVALID: macro_id 须在 0..255 ({macro_id})")
        plc_controls.append(
            {
                "action_code": act_code,
                "trigger_cond_code": trig_code,
                "macro_id": macro_id,
                "addr": addr_res,
                "description": str(rc.get("description") or f"PLC_CTRL_{idx + 1}")[:60],
            }
        )

    # 6. 校验全局资料传输 (W1 pt=52)
    data_transfers: list[dict[str, Any]] = []
    for idx, rx in enumerate(payload.get("data_transfers") or []):
        m_raw = str(rx.get("mode") or ("triggered" if rx.get("trigger_address") else "periodic")).strip().lower()
        if m_raw not in DATA_TRANSFER_MODES:
            raise PlcDriverConfigError(f"DATA_TRANSFER_MODE_INVALID: 不支持的资料传输模式 {m_raw!r}")
        mode_code = DATA_TRANSFER_MODES[m_raw]
        src_addr = _resolve_device_addr(
            str(rx.get("src_device") or rx.get("source_device") or "Local HMI"),
            str(rx.get("src_address") or rx.get("source_address") or ""),
            ports_by_name,
            expect_bit=None,
            for_write=False,
        )
        dst_addr = _resolve_device_addr(
            str(rx.get("dst_device") or rx.get("dest_device") or "Local HMI"),
            str(rx.get("dst_address") or rx.get("dest_address") or ""),
            ports_by_name,
            expect_bit=src_addr["is_bit"],
            for_write=True,
        )
        trig_addr = None
        if mode_code == 1:
            if not rx.get("trigger_address"):
                raise PlcDriverConfigError("DATA_TRANSFER_TRIGGER_REQUIRED: 触发式资料传输必须提供 trigger_address")
            trig_addr = _resolve_device_addr(
                str(rx.get("trigger_device") or "Local HMI"),
                str(rx["trigger_address"]),
                ports_by_name,
                expect_bit=True,
                for_write=False,
            )
        wcnt = max(1, min(1000, int(rx.get("word_count", 1))))
        interval_sec = max(1, min(3600, int(rx.get("interval_sec", 1))))
        data_transfers.append(
            {
                "mode_code": mode_code,
                "word_count": wcnt,
                "interval_sec": interval_sec,
                "src_addr": src_addr,
                "dst_addr": dst_addr,
                "trigger_addr": trig_addr,
                "description": str(rx.get("description") or f"XFER_{idx + 1}")[:60],
            }
        )

    # 7. 校验跨 PLC 宏指令列表（Fail-Closed 拦截未声明 PLC / 非法寄存器 / 只读区写入）
    macros: list[dict[str, Any]] = []
    for idx, rm in enumerate(payload.get("macros") or []):
        mname = str(rm.get("name") or f"macro_{idx + 1}").strip()[:48]
        msrc = str(rm.get("source") or rm.get("code") or "").strip()
        if not msrc:
            raise PlcDriverConfigError(f"MACRO_EMPTY: 宏 {mname!r} 源码不可为空")
        mval = validate_macro_plc_bindings(msrc, ports, macro_name=mname)
        if not mval["ok"]:
            first = mval["errors"][0]
            raise PlcDriverConfigError(f"{first['code']}: {first['message']}")
        macros.append(
            {
                "name": mname,
                "source": msrc,
                "macro_id": rm.get("macro_id"),
                "periodic": bool(rm.get("periodic", False)),
                "period_ms": max(100, min(600000, int(rm.get("period_ms", 1000)))),
                "run_on_init": bool(rm.get("run_on_init", False)),
            }
        )

    # 8. 校验可选 UAC 用户账户列表（Section14.strings_54，最多 12 组）
    uac_users: list[dict[str, str]] = []
    for u in (payload.get("uac_users") or [])[:12]:
        uname = str(u.get("username") or "").strip()[:32]
        pwd = str(u.get("password") or "").strip()[:32]
        if not uname:
            raise PlcDriverConfigError("UAC_USERNAME_EMPTY: 用户名不可为空")
        uac_users.append({"username": uname, "password": pwd})

    return {
        "ports": ports,
        "widgets": widgets,
        "alarms": alarms,
        "datalogs": datalogs,
        "tags": tags,
        "plc_controls": plc_controls,
        "data_transfers": data_transfers,
        "macros": macros,
        "uac_users": uac_users,
        "font_name": str(payload.get("font_name") or ("Droid Sans Fallback" if ext == ".cmtp" else "Arial")),
        "title": str(payload.get("title") or "Multi-PLC Control Screen"),
    }


def apply_plc_drivers_to_project(
    base_cmtp: str | Path,
    out_cmtp: str | Path,
    spec: dict[str, Any],
    *,
    verify_readback: bool = True,
) -> dict[str, Any]:
    """将多品牌 PLC 端口、控件、全局控制/传输、外部报警/取样/标签、宏与 UAC 装配写入 .cmtp/.emtp，并做落盘回读核验。"""
    src_p = Path(base_cmtp).resolve()
    dst_p = Path(out_cmtp).resolve()
    if not src_p.is_file():
        raise FileNotFoundError(f"底包工程不存在: {src_p}")

    sup_py = resolve_superebpro_python()
    if not sup_py.is_file():
        raise RuntimeError(f"缺少底层二进制装配运行时: {sup_py}")

    norm_spec = validate_plc_driver_payload(spec, target_ext=dst_p.suffix.lower())
    worker_req = {
        "base_path": str(src_p),
        "out_path": str(dst_p),
        "spec": norm_spec,
    }
    proc = subprocess.run(
        [str(sup_py), str(Path(__file__).resolve())],
        input=json.dumps(worker_req, ensure_ascii=False),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"plc_driver_builder worker 失败: {(proc.stderr or proc.stdout).strip()[-1000:]}")
    worker_out = json.loads(proc.stdout.strip().splitlines()[-1])

    readback: dict[str, Any] = {}
    if verify_readback:
        arch = read_weintek_archive(dst_p)
        sc = arch.get("scene") or {}
        devs = sc.get("devices") or []
        got_ids = sorted({int(d["driver_id"]) for d in devs if d.get("driver_id") is not None})
        want_ids = sorted({int(p["driver_id"]) for p in norm_spec["ports"]})
        missing_ids = [did for did in want_ids if did not in got_ids]
        ext_widgets = [
            {"win": w.get("id"), "device": o.get("device"), "addr": o.get("address"), "reg_type": o.get("reg_type")}
            for w in (sc.get("windows") or [])
            for o in (w.get("objects") or [])
            if str(o.get("device") or "").strip().lower() not in ("", "local hmi")
        ]
        gc = sc.get("global_controls") or {}
        readback = {
            "devices": devs,
            "driver_ids_on_disk": got_ids,
            "missing_driver_ids": missing_ids,
            "external_widget_count": len(ext_widgets),
            "alarm_count": len(sc.get("alarms") or []),
            "datalog_count": len(sc.get("datalogs") or []),
            "macro_count": len(sc.get("macros") or []),
            "plc_control_count": int(gc.get("plc_control_count", 0)),
            "data_transfer_count": int(gc.get("data_transfer_count", 0)),
            "global_controls": gc,
            "uac_account_count": int((sc.get("uac_accounts") or {}).get("account_count", 0)),
            "ok": len(missing_ids) == 0,
        }
        if missing_ids:
            raise RuntimeError(f"落盘回读校验失败：缺失目标驱动 driver_id={missing_ids}，实际={got_ids}")

    return {
        "ok": True,
        "output_path": str(dst_p),
        "file_bytes": dst_p.stat().st_size,
        "ports_added": worker_out.get("ports_added") or [],
        "widgets_added": int(worker_out.get("widgets_added", 0)),
        "alarms_added": int(worker_out.get("alarms_added", 0)),
        "datalogs_added": int(worker_out.get("datalogs_added", 0)),
        "tags_added": int(worker_out.get("tags_added", 0)),
        "plc_controls_added": int(worker_out.get("plc_controls_added", 0)),
        "data_transfers_added": int(worker_out.get("data_transfers_added", 0)),
        "macros_added": int(worker_out.get("macros_added", 0)),
        "uac_users_written": int(worker_out.get("uac_users_written", 0)),
        "readback": readback,
    }


def build_plc_project_from_template(
    out_cmtp: str | Path,
    spec: dict[str, Any],
    *,
    template_path: str | Path | None = None,
    verify_readback: bool = True,
) -> dict[str, Any]:
    """基于空白 cMT3169X/MT8102iE 官方模板，一键构建完整多 PLC 驱动演示/生产工程。"""
    dst_p = Path(out_cmtp).resolve()
    tpl = Path(template_path).resolve() if template_path else (
        DEFAULT_TEMPLATE_EMTP if dst_p.suffix.lower() == ".emtp" else DEFAULT_TEMPLATE_CMTP
    )
    return apply_plc_drivers_to_project(tpl, dst_p, spec, verify_readback=verify_readback)


# ---------------------------------------------------------------------------
# 子进程二进制装配入口（由 SUPEREBPRO_PY 调用）
# ---------------------------------------------------------------------------
def _build_cport_object(pcfg: dict[str, Any], CPortObject: Any) -> Any:
    """以 EBPro 497 真值 driver_id 与实证串口字节布局构造 CPortObject。"""
    did = int(pcfg["driver_id"])
    name = str(pcfg["name"])
    iface = str(pcfg["interface"])
    st = int(pcfg["station"])
    timeout_100ms = int(pcfg.get("timeout_100ms", 10))
    retry = int(pcfg.get("retry", 2))

    p = CPortObject(device_name=name, driver_id=did)
    p.station_no = st
    p.plc_location = 0
    p.timeout_and_retry = (timeout_100ms & 0xFFFF) | ((retry & 0xFFFF) << 16)
    p.max_rw_gap = 16
    p.tail_entries = [0, 0, 0, 0, 0, 0, 7, 3, 131, 0, 0, 8010, 100, 0, 0, 0]

    if iface == "ethernet":
        p.port_or_mode_56 = 8000
        p.set_ip_endpoint(str(pcfg["ip"]), int(pcfg["port"]))
        p.use_udp_21 = 1 if pcfg.get("use_udp") else 0
        p.max_read_words_80 = int(pcfg.get("max_read_words", 32))
        p.block_pack_interval = 120
        if did in (477, 523):
            p.s7_symbolic_flag = 0
    else:
        # 经 EasyBuilder Pro.exe @0xE79492 / @0x3BA2B08 及官方 template_G03 / cmt_svr_demo 实证：
        #   interface_type = 0(RS-232) / 1(RS-485 2W) / 2(RS-485 4W)
        #   serial_mode 槽 = 11 档波特率枚举码 (4800:0, 9600:1, 19200:2, ..., 115200:5, 1200:7, 2400:8)
        #   stop_bits   槽 = 校验位 (0=None, 1=Even, 2=Odd)
        #   parity      槽 = 停止位 (1=1 Bit, 2=2 Bits)
        p.port_or_mode_56 = 0
        p.interface_type = int(pcfg.get("serial_interface_code", 1))
        p.com_port_no = int(pcfg.get("com_port", 1))
        p.baud_rate_code = 502
        p.serial_mode = int(pcfg.get("baud_rate_code", 1))
        p.data_bits = int(pcfg.get("data_bits", 8))
        p.stop_bits = int(pcfg.get("parity", 1))
        p.parity = int(pcfg.get("stop_bits", 1))
        p.max_read_words_80 = int(pcfg.get("max_read_words", 16))
        p.block_pack_interval = 64
        p.tail_entries = [0, 0, 0, 0, 0, 0, 7, 3, 131, 0, 0, 8010, 100, 0, 0, 0, 0]
    return p


def _make_global_plc_control_pt47(
    cfg: dict[str, Any],
    CPartObject: Any,
    PartAddressSlot: Any,
    CBaseObjectData: Any,
    StateLabel: Any,
    PicScaleEntry: Any,
    ui_font: str,
) -> Any:
    """构造 W0 pt=47 全局 PLC 控制对象（切换窗口 / 执行宏 / 屏幕硬拷贝 / 背光控制）。"""
    ad = cfg["addr"]
    act = int(cfg["action_code"])
    trig = int(cfg["trigger_cond_code"])
    macro_id = int(cfg.get("macro_id", 0xFFFF))

    obj = CPartObject(47)
    obj.description = str(cfg.get("description") or "")
    obj.ctrl_flags = (1, 0, 4 if act == 6 else 0)
    obj.sub_modes = (trig, macro_id if act == 6 else 5, act)
    obj.vis_sec_flags = (0, 2, 64, 0)
    obj.kbd_params = (0, 1, 0)
    obj.ext_flags = (0, 0, 0, 0)
    obj.ext_u32s = (0, 0)
    obj.slots[0] = PartAddressSlot(
        device_name=ad["device"],
        reg_type=int(ad["reg_code"]),
        address_str=str(ad["address"]),
        data_width=1 if ad["is_bit"] else 2,
        addr_aux=1,
    )
    obj.slots[1] = PartAddressSlot(device_name="Local HMI", reg_type=8, address_str="0", data_width=2, addr_aux=1)
    obj.slots[2] = PartAddressSlot(device_name="Local HMI", reg_type=8, address_str="0", data_width=2, addr_aux=1)
    obj.slots[3] = PartAddressSlot(device_name="Local HMI", reg_type=0, address_str="0", data_width=2, addr_aux=1)
    obj.type_params["raw_0x2f"] = struct.pack("<HHHH", 6, 0, macro_id & 0xFFFF, 0)
    obj.pic_scale_vec = [PicScaleEntry(kind=2)]
    obj.base = CBaseObjectData(
        obj_type=47,
        state_count=1,
        rect=(0, 0, 1, 1),
        fill_lock_flags=0,
        state_colors=[(0, 0)] * 3,
        state_labels=[StateLabel("", ui_font, 12, 0, 0)],
    )
    return obj


def _make_global_data_transfer_pt52(
    cfg: dict[str, Any],
    CPartObject: Any,
    PartAddressSlot: Any,
    CBaseObjectData: Any,
    StateLabel: Any,
    PicScaleEntry: Any,
    WtkPlcAddress: Any,
    CArchiveWriter: Any,
    ui_font: str,
    archive_version: int,
) -> Any:
    """构造 W1 pt=52 全局资料传输对象（周期式 / 触发式，支持跨多 PLC 位/字搬运）。

    EBPro 6.10.02.497 实机标定：
      - sub_modes = (count, interval_sec, 0=BIT | 1=WORD)
      - ctrl_flags = (0, 0, 0) 周期式 / (1, 0, 4) 触发式
      - emtp_toolkit 写头部时先写 slots[1].device_name 再写 slots[0].device_name，
        而 EBPro 对 pt=52 将线序第 1 个设备名配给 reg0/addr0(源)、第 2 个设备名配给 reg1/addr1(目标)，
        因此此处 slots[0] 放 (dst_dev, src_reg, src_addr)，slots[1] 放 (src_dev, dst_reg, dst_addr)。
    """
    src = cfg["src_addr"]
    dst = cfg["dst_addr"]
    mode_code = int(cfg["mode_code"])
    wcnt = int(cfg["word_count"])
    interval_sec = int(cfg["interval_sec"])
    is_bit = bool(src["is_bit"])

    obj = CPartObject(52)
    obj.description = str(cfg.get("description") or "")
    obj.ctrl_flags = (1, 0, 4) if mode_code == 1 else (0, 0, 0)
    obj.sub_modes = (wcnt, interval_sec, 0 if is_bit else 1)
    obj.vis_sec_flags = (0, 0, 64, 0) if is_bit else (0, 0, 0, 0)
    obj.kbd_params = (1, 1, 0)
    obj.ext_flags = (0, 0, 0, 0)
    obj.ext_u32s = (0, 0)
    obj.dev_slot6 = "0"
    obj.slots[0] = PartAddressSlot(
        device_name=dst["device"],
        reg_type=int(src["reg_code"]),
        address_str=str(src["address"]),
        data_width=2,
        addr_aux=1,
    )
    obj.slots[1] = PartAddressSlot(
        device_name=src["device"],
        reg_type=int(dst["reg_code"]),
        address_str=str(dst["address"]),
        data_width=2,
        addr_aux=1,
    )
    obj.slots[2] = PartAddressSlot(device_name="Local HMI", reg_type=0, address_str="0", data_width=2, addr_aux=1)
    obj.slots[3] = PartAddressSlot(device_name="Local HMI", reg_type=0, address_str="0", data_width=2, addr_aux=1)

    trig = cfg.get("trigger_addr")
    wtk_trig = (
        WtkPlcAddress(trig["device"], int(trig["reg_code"]), str(trig["address"]), flag_32=2)
        if trig is not None
        else WtkPlcAddress("Local HMI", 0, "0", flag_32=2)
    )
    w = CArchiveWriter(archive_version=archive_version)
    w.write_u16(1)  # _v34
    w.write_u16(0)  # _f34
    w.write_u8(0)   # m34
    wtk_trig.write_to(w, has_extra_u16=False)
    obj.type_params["raw_0x34"] = w.to_bytes()
    obj.pic_scale_vec = [PicScaleEntry(kind=2)]
    obj.base = CBaseObjectData(
        obj_type=52,
        state_count=1,
        rect=(0, 0, 1, 1),
        fill_lock_flags=0,
        state_colors=[(0, 0)] * 3,
        state_labels=[StateLabel("", ui_font, 12, 0, 0)],
    )
    return obj


def _worker_main() -> None:
    req = json.loads(sys.stdin.read())
    base_path = Path(req["base_path"])
    out_path = Path(req["out_path"])
    spec = req["spec"]

    from emtp_toolkit import (
        Address,
        CDataLog,
        CEventLog,
        CPartObject,
        CPortObject,
        CTagObject,
        EmtpDocument,
    )
    from emtp_toolkit.address import PartAddressSlot
    from emtp_toolkit.carchive import CArchiveWriter
    from emtp_toolkit.objects import CBaseObjectData, PicScaleEntry, StateLabel, rgb
    from emtp_toolkit.wtk import WtkPlcAddress

    doc = EmtpDocument.load(str(base_path))
    is_cmtp = out_path.suffix.lower() == ".cmtp"
    ui_font = str(spec.get("font_name") or ("Droid Sans Fallback" if is_cmtp else "Arial"))
    if hasattr(doc, "sec11") and getattr(doc.sec11, "fonts_primary", None):
        doc.sec11.fonts_primary = [ui_font] * len(doc.sec11.fonts_primary)
    for _ep in getattr(doc, "ports", None) or []:
        if str(getattr(_ep, "font_or_desc_800", "") or "").strip().lower() == "arial":
            _ep.font_or_desc_800 = ui_font
    for _ev in getattr(doc, "eventlogs", None) or []:
        _ev.font_name = ui_font

    # 1. 追加/替换外部 PLC CPortObject（绝不覆盖 Local HMI port 0）
    existing_ports = {str(getattr(p, "device_name", "")): idx for idx, p in enumerate(doc.ports)}
    ports_added: list[dict[str, Any]] = []
    for pcfg in spec.get("ports") or []:
        cport = _build_cport_object(pcfg, CPortObject)
        if str(getattr(cport, "font_or_desc_800", "") or "").strip().lower() == "arial":
            cport.font_or_desc_800 = ui_font
        pname = pcfg["name"]
        if pname in existing_ports:
            doc.ports[existing_ports[pname]] = cport
            p_idx = existing_ports[pname]
        else:
            p_idx = len(doc.ports)
            doc.ports.append(cport)
            existing_ports[pname] = p_idx
        ports_added.append({"name": pname, "driver_id": pcfg["driver_id"], "port_index": p_idx, "interface": pcfg["interface"]})

    # 2. 注入 11 类产线控件（含安全等级 A..L、位互锁、实证数据格式、上下限与线性缩放）
    widgets_added = 0
    for wg in spec.get("widgets") or []:
        wid = int(wg.get("window_id", 10))
        if wid not in doc.windows:
            continue
        win = doc.windows[wid]
        lyr = win.layers[0] if win.layers else win.ensure_layer("Layer 1")
        rect = tuple(int(v) for v in wg["rect"])
        kind = str(wg["kind"])
        lbl = str(wg.get("label") or "")

        a_obj = None
        if wg.get("addr") is not None:
            ad = wg["addr"]
            a_obj = Address(
                device=ad["device"],
                reg_type=int(ad["reg_code"]),
                address=str(ad["address"]),
                data_width=1 if ad["is_bit"] else 2,
                index_reg=int(wg.get("index_reg", 0)),
            )

        if kind == "bit_switch":
            obj = CPartObject.make_bit_switch(
                a_obj,
                rect,
                style=int(wg.get("style", 3)),
                off_text=f"{lbl} OFF" if lbl else "OFF",
                on_text=f"{lbl} ON" if lbl else "ON",
                font_name=ui_font,
                font_size=13,
            )
        elif kind == "toggle_switch":
            obj = CPartObject.make_toggle_switch(
                a_obj,
                rect,
                style=int(wg.get("style", 4)),
                off_text=f"{lbl} OFF" if lbl else "OFF",
                on_text=f"{lbl} ON" if lbl else "ON",
                font_name=ui_font,
                font_size=13,
            )
        elif kind == "bit_lamp":
            obj = CPartObject.make_bit_lamp(
                a_obj,
                rect,
                off_text=f"{lbl} 0" if lbl else "0",
                on_text=f"{lbl} 1" if lbl else "1",
                font_name=ui_font,
                font_size=13,
            )
        elif kind == "word_lamp":
            st_texts = list(wg.get("state_texts") or ["待机", "运行", "故障"])
            st_cols = list(wg.get("state_colors") or [rgb(148, 163, 184), rgb(34, 197, 94), rgb(220, 38, 38)])
            obj = CPartObject.make_word_lamp(
                a_obj,
                rect,
                state_texts=st_texts,
                state_colors=st_cols,
                font_name=ui_font,
                font_size=13,
            )
        elif kind == "word_set":
            obj = CPartObject.make_word_set(
                a_obj,
                rect,
                value=float(wg.get("value", 1.0)),
                mode=int(wg.get("mode", 1)),
                label=lbl or "写入",
                font_name=ui_font,
                font_size=13,
            )
        elif kind == "ascii_input":
            obj = CPartObject.make_ascii_input(
                a_obj,
                rect,
                word_count=int(wg.get("word_count", 8)),
                unicode_str=bool(wg.get("unicode_str", False)),
                font_name=ui_font,
                font_size=13,
                allow_input=True,
            )
        elif kind == "ascii_display":
            obj = CPartObject.make_ascii_display(
                a_obj,
                rect,
                word_count=int(wg.get("word_count", 8)),
                unicode_str=bool(wg.get("unicode_str", False)),
                font_name=ui_font,
                font_size=13,
            )
        elif kind == "function_key":
            obj = CPartObject.make_function_key(
                rect,
                target_window=int(wg.get("target_window", 10)),
                action=int(wg.get("action", 0)),
                label=lbl or "切换画面",
                font_name=ui_font,
                font_size=14,
            )
        elif kind == "bar_graph":
            obj = CPartObject.make_linear_bar_graph(
                a_obj,
                rect,
                min_val=float(wg.get("min_val", 0.0)),
                max_val=float(wg.get("max_val", 100.0)),
                direction=str(wg.get("direction") or "up"),
                bar_color=int(wg.get("bar_color", rgb(0, 120, 212))),
                bg_color=int(wg.get("bg_color", rgb(241, 245, 249))),
            )
        elif kind == "meter":
            obj = CPartObject.make_meter_display(
                a_obj,
                rect,
                min_val=float(wg.get("min_val", 0.0)),
                max_val=float(wg.get("max_val", 100.0)),
                bar_color=int(wg.get("bar_color", rgb(0, 120, 212))),
                bg_color=int(wg.get("bg_color", rgb(255, 255, 255))),
            )
        elif kind == "numeric_input":
            obj = CPartObject.make_numeric_input(
                a_obj,
                rect,
                data_format=int(wg.get("data_format", 6)),
                int_digits=int(wg.get("int_digits", 5)),
                frac_digits=int(wg.get("frac_digits", 0)),
                low_limit=float(wg.get("low_limit", 0.0)),
                high_limit=float(wg.get("high_limit", 9999.0)),
                font_name=ui_font,
                font_size=15,
            )
        else:
            obj = CPartObject.make_numeric_display(
                a_obj,
                rect,
                data_format=int(wg.get("data_format", 6)),
                int_digits=int(wg.get("int_digits", 5)),
                frac_digits=int(wg.get("frac_digits", 0)),
                font_name=ui_font,
                font_size=15,
            )

        # 应用线性缩放 (经 贪吃蛇0611(1).cmtp 实证：device_frac_digits=1, limits=(raw_min, raw_max, eng_min, eng_max))
        if kind in ("numeric_input", "numeric_display") and isinstance(wg.get("scaling"), dict):
            sc = wg["scaling"]
            obj.type_params["device_frac_digits"] = 1
            obj.type_params["limits"] = (
                float(sc["raw_min"]),
                float(sc["raw_max"]),
                float(sc["eng_min"]),
                float(sc["eng_max"]),
            )

        # 应用控件级安全等级（Class A..L，禁用 0x20|idx 或 隐藏 0x40|idx）
        sec_cls = int(wg.get("security_class", 0))
        hide_locked = bool(wg.get("hide_when_locked", False))
        if sec_cls > 0 and hasattr(obj, "set_security"):
            obj.set_security(sec_cls, hide_when_locked=hide_locked)

        # 应用位互锁 / 使能控制（slots[2] = 控制位，vis_sec_flags[1] = 3[ON使能] / 11[OFF使能]）
        il = wg.get("interlock")
        if isinstance(il, dict) and il.get("addr"):
            iad = il["addr"]
            obj.slots[2] = PartAddressSlot(
                device_name=iad["device"],
                reg_type=int(iad["reg_code"]),
                address_str=str(iad["address"]),
                data_width=1,
                addr_aux=1,
            )
            il_b1 = 3 if bool(il.get("enable_when_on", True)) else 11
            il_hide = bool(il.get("hide_when_locked", hide_locked))
            mode_bits = 64 if il_hide else 32
            cur_v = tuple(obj.vis_sec_flags)
            cls_bits = (cur_v[2] & 31) if sec_cls > 0 else 0
            obj.vis_sec_flags = (cur_v[0], il_b1, mode_bits | cls_bits, cur_v[3])

        # 统一清理所有子标签 Arial 防警告
        for lb in getattr(getattr(obj, "base", None), "state_labels", []) or []:
            if str(getattr(lb, "font_name", "") or "").strip().lower() == "arial":
                lb.font_name = ui_font

        lyr.objects.append(obj)
        widgets_added += 1

    # 3. 写入外部/本地 CEventLog 报警
    alarms_added = 0
    for alm in spec.get("alarms") or []:
        ad = alm["addr"]
        a_obj = Address(
            device=ad["device"],
            reg_type=int(ad["reg_code"]),
            address=str(ad["address"]),
            data_width=1 if ad["is_bit"] else 2,
        )
        if alm["kind"] == "bit":
            ev = CEventLog.make_bit_alarm(
                a_obj,
                alm["message"],
                trigger_on=bool(alm.get("trigger_on", True)),
                category=int(alm.get("category", 0)),
                text_color=rgb(220, 38, 38),
            )
        else:
            ev = CEventLog.make_word_alarm(
                a_obj,
                alm["message"],
                condition=int(alm["condition_code"]),
                threshold=float(alm["threshold"]),
                text_color=rgb(234, 88, 12),
            )
        if hasattr(ev, "font_name"):
            ev.font_name = ui_font
        doc.eventlogs.append(ev)
        alarms_added += 1

    # 4. 写入外部/本地 CDataLog 资料取样
    datalogs_added = 0
    for dl in spec.get("datalogs") or []:
        ad = dl["addr"]
        a_obj = Address(
            device=ad["device"],
            reg_type=int(ad["reg_code"]),
            address=str(ad["address"]),
            data_width=2,
        )
        ch_tuples = [(c["name"], int(c["fmt_code"])) for c in dl["channels"]]
        if dl.get("trigger_addr"):
            tad = dl["trigger_addr"]
            ta_obj = Address(
                device=tad["device"],
                reg_type=int(tad["reg_code"]),
                address=str(tad["address"]),
                data_width=1,
            )
            dl_obj = CDataLog.make_triggered(
                dl["name"],
                a_obj,
                ta_obj,
                max_records=int(dl.get("max_records", 500)),
                history_folder=str(dl.get("history_folder", "trig_log")),
                channels=ch_tuples,
            )
        else:
            dl_obj = CDataLog.make_periodic(
                dl["name"],
                a_obj,
                interval_sec=float(dl.get("interval_sec", 1.0)),
                max_records=int(dl.get("max_records", 1000)),
                history_folder=str(dl.get("history_folder", "process_log")),
                channels=ch_tuples,
            )
        doc.datalogs.append(dl_obj)
        datalogs_added += 1

    # 5. 写入外部/本地 CTagObject 地址标签
    tags_added = 0
    existing_tags = {str(getattr(t, "tag_name", "")) for t in doc.tags}
    for tg in spec.get("tags") or []:
        if tg["name"] in existing_tags:
            continue
        ad = tg["addr"]
        p_idx = existing_ports.get(ad["device"], 0)
        tag_obj = CTagObject(
            tag_name=tg["name"],
            plc_name=ad["device"],
            reg_type=int(ad["reg_code"]),
            address_str=str(ad["address"]),
            port_index=p_idx,
            comment=str(tg.get("comment") or ""),
        )
        doc.tags.append(tag_obj)
        existing_tags.add(tg["name"])
        tags_added += 1

    # 6. 写入经过跨 PLC 绑定静态校验的宏指令（供 W0 pt=47 execute_macro 联动）
    macros_added = 0
    for mc in spec.get("macros") or []:
        doc.add_macro(
            mc["name"],
            mc["source"],
            macro_id=mc.get("macro_id"),
            periodic=bool(mc.get("periodic", False)),
            period_ms=int(mc.get("period_ms", 1000)),
            run_on_init=bool(mc.get("run_on_init", False)),
        )
        macros_added += 1

    # 7. 写入全局 PLC 控制 (W0 pt=47)
    plc_controls_added = 0
    if spec.get("plc_controls") and 0 in doc.windows:
        w0 = doc.windows[0]
        lyr0 = w0.layers[0] if w0.layers else w0.ensure_layer("Layer 1")
        for pc in spec["plc_controls"]:
            obj47 = _make_global_plc_control_pt47(
                pc, CPartObject, PartAddressSlot, CBaseObjectData, StateLabel, PicScaleEntry, ui_font
            )
            lyr0.objects.append(obj47)
            plc_controls_added += 1

    # 8. 写入全局资料传输 (W1 pt=52)
    data_transfers_added = 0
    if spec.get("data_transfers") and 1 in doc.windows:
        w1 = doc.windows[1]
        lyr1 = w1.layers[0] if w1.layers else w1.ensure_layer("Layer 1")
        for dx in spec["data_transfers"]:
            obj52 = _make_global_data_transfer_pt52(
                dx,
                CPartObject,
                PartAddressSlot,
                CBaseObjectData,
                StateLabel,
                PicScaleEntry,
                WtkPlcAddress,
                CArchiveWriter,
                ui_font,
                int(getattr(doc, "archive_version", 492) or 492),
            )
            lyr1.objects.append(obj52)
            data_transfers_added += 1

    # 9. 可选写入 UAC 用户账户 (Section14.strings_54)
    uac_written = 0
    if spec.get("uac_users") and hasattr(doc, "sec14") and getattr(doc.sec14, "strings_54", None):
        arr = list(doc.sec14.strings_54)
        for ui, u in enumerate(spec["uac_users"]):
            base_i = ui * 3
            if base_i + 1 < len(arr):
                arr[base_i] = u["username"]
                arr[base_i + 1] = u["password"]
                uac_written += 1
        doc.sec14.strings_54 = arr

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))
    print(
        json.dumps(
            {
                "ok": True,
                "ports_added": ports_added,
                "widgets_added": widgets_added,
                "alarms_added": alarms_added,
                "datalogs_added": datalogs_added,
                "tags_added": tags_added,
                "plc_controls_added": plc_controls_added,
                "data_transfers_added": data_transfers_added,
                "macros_added": macros_added,
                "uac_users_written": uac_written,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    _worker_main()
