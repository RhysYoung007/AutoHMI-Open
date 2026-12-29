# -*- coding: utf-8 -*-
"""Clean-Room EasyBuilder Pro 高阶原生工程特性编解码与审计引擎（V3-R2/R3）。

覆盖 5 大工厂现场核心 EBPro 原生机制（全部基于 EBPro 6.10.02.497 实证实机样本，100% Clean-Room）：
  1. 索引寄存器间接寻址（Index 0..15 → LW-9200..9215 [16-bit]，Index 16..31 → LW-9230..9260 步长 2 [32-bit]）；
  2. UAC 用户权限账户表（Section14FtpAndStrings 54 连串，18 组账户槽位，绝不明文泄露密码）；
  3. 全局 PLC 控制（W0 pt=47）与全局资料传输（W1 pt=52）Clean-Room 二进制直读；
  4. 实证枚举真值表（11 档串口波特率 @0xE79492、串口接口/校验、数值 data_format、安全权限等级 A..L 与位互锁）；
  5. 跨 PLC 宏指令 GetData/SetData 静态绑定校验（设备名、寄存器区、只读区写拦截）。
"""
from __future__ import annotations

import re
import struct
from typing import Any

from .driver_reg_table import resolve_any_driver_area
from .operation_log_codec import _locate_macro_table_end

# ── 1. 索引寄存器真值表（doc/02_机型与硬件/system_tag_parsed.json "11. 索引寄存器" 实证）──
INDEX_REG_TO_LW: dict[int, int] = {
    **{i: 9200 + i for i in range(16)},
    **{16 + i: 9230 + i * 2 for i in range(16)},
}
LW_TO_INDEX_REG: dict[int, int] = {v: k for k, v in INDEX_REG_TO_LW.items()}

# ── 2. EBPro 6.10.02.497 实证全局枚举真值表 ──────────────────────────────────
# 串口波特率枚举（EasyBuilder Pro.exe @0xE79492 反汇编 100% 实证，写入 CPortObject.serial_mode 字段）
SERIAL_BAUD_CODES: dict[int, int] = {
    300: 9,
    1200: 7,
    2400: 8,
    4800: 0,
    9600: 1,
    14400: 10,
    19200: 2,
    28800: 11,
    38400: 3,
    57600: 4,
    115200: 5,
}
SERIAL_CODE_TO_BAUD: dict[int, int] = {v: k for k, v in SERIAL_BAUD_CODES.items()}

# 串口电气接口枚举（EasyBuilder Pro.exe @0x3BA2B08 & 官方 Demo 实证，写入 CPortObject.interface_type 字段）
SERIAL_INTERFACE_CODES: dict[str, int] = {
    "rs232": 0,
    "rs-232": 0,
    "rs485_2w": 1,
    "rs-485 2w": 1,
    "rs485": 1,
    "rs485_4w": 2,
    "rs-485 4w": 2,
}

# 串口校验位枚举（实证：写入 CPortObject.stop_bits 槽位；停止位 1/2 写入 CPortObject.parity 槽位）
SERIAL_PARITY_CODES: dict[str, int] = {
    "N": 0,
    "NONE": 0,
    "E": 1,
    "EVEN": 1,
    "O": 2,
    "ODD": 2,
}

# 数值控件 data_format 枚举（EasyBuilder Pro.exe @0x2369678 & 真实工程 100% 实证）
NUMERIC_DATA_FORMATS: dict[str, int] = {
    "bcd16": 0,
    "16-bit bcd": 0,
    "bcd32": 1,
    "32-bit bcd": 1,
    "hex16": 2,
    "16-bit hex": 2,
    "hex32": 3,
    "32-bit hex": 3,
    "bin16": 4,
    "16-bit binary": 4,
    "bin32": 5,
    "32-bit binary": 5,
    "uint16": 6,
    "16-bit unsigned": 6,
    "unsigned16": 6,
    "int16": 7,
    "16-bit signed": 7,
    "signed16": 7,
    "uint32": 8,
    "32-bit unsigned": 8,
    "unsigned32": 8,
    "int32": 9,
    "32-bit signed": 9,
    "signed32": 9,
    "float32": 10,
    "32-bit float": 10,
    "real": 10,
    "uint64": 12,
    "64-bit unsigned": 12,
    "int64": 13,
    "64-bit signed": 13,
    "float64": 14,
    "64-bit double": 14,
    "double": 14,
}
NUMERIC_CODE_TO_NAME: dict[int, str] = {
    0: "bcd16",
    1: "bcd32",
    2: "hex16",
    3: "hex32",
    4: "bin16",
    5: "bin32",
    6: "uint16",
    7: "int16",
    8: "uint32",
    9: "int32",
    10: "float32",
    12: "uint64",
    13: "int64",
    14: "float64",
}

# 全局 PLC 控制（W0 pt=47）动作类型与触发条件枚举
PLC_CONTROL_ACTIONS: dict[str, int] = {
    "change_window": 0,
    "change_backlight": 1,
    "screen_hardcopy": 3,
    "backlight_control": 5,
    "execute_macro": 6,
}
PLC_CONTROL_ACTION_NAMES: dict[int, str] = {v: k for k, v in PLC_CONTROL_ACTIONS.items()}

PLC_CONTROL_TRIGGERS: dict[str, int] = {
    "off_to_on": 0,
    "on_to_off": 1,
    "both_edges": 2,
    "value_change": 2,
    "on_or_change": 3,
}
PLC_CONTROL_TRIGGER_NAMES: dict[int, str] = {
    0: "off_to_on",
    1: "on_to_off",
    2: "both_edges",
    3: "on_or_change",
}

DATA_TRANSFER_MODES: dict[str, int] = {
    "periodic": 0,
    "triggered": 1,
}

SECURITY_CLASS_LETTERS: tuple[str, ...] = tuple(chr(ord("A") + i) for i in range(12))

_WEAK_PASSWORDS = frozenset({"", "0", "1", "2", "3", "4", "5", "6", "111111", "1234", "123456", "admin", "password"})


def resolve_numeric_data_format(raw: int | str | None, *, default: int = 6) -> int:
    """将人类可读数据格式名或数字码转换为 EBPro 497 真值 data_format 枚举（默认 6=uint16）。"""
    if raw is None or raw == "":
        return default
    if isinstance(raw, int):
        if raw in NUMERIC_CODE_TO_NAME:
            return raw
        raise ValueError(f"INVALID_DATA_FORMAT: 不支持的数值格式枚举 {raw}")
    s = str(raw).strip().lower()
    if s.isdigit():
        val = int(s)
        if val in NUMERIC_CODE_TO_NAME:
            return val
        raise ValueError(f"INVALID_DATA_FORMAT: 不支持的数值格式枚举 {raw}")
    if s in NUMERIC_DATA_FORMATS:
        return NUMERIC_DATA_FORMATS[s]
    raise ValueError(f"INVALID_DATA_FORMAT: 不支持的数值格式 '{raw}'，支持 {sorted(NUMERIC_DATA_FORMATS.keys())}")


def index_reg_to_sys_lw(index_reg: int) -> str | None:
    """将索引寄存器槽号 (0..31) 转换为真实 EBPro 系统寄存器地址（LW-9200..9260）。"""
    lw = INDEX_REG_TO_LW.get(int(index_reg))
    return f"LW-{lw}" if lw is not None else None


def _read_cstring_w(buf: bytes, pos: int) -> tuple[str, int] | None:
    if pos < 0 or pos + 1 > len(buf):
        return None
    if pos + 4 <= len(buf) and buf[pos : pos + 3] == b"\xff\xfe\xff":
        n = buf[pos + 3]
        if n == 0xFF:
            if pos + 6 > len(buf):
                return None
            n = struct.unpack_from("<H", buf, pos + 4)[0]
            start = pos + 6
        else:
            start = pos + 4
        end = start + n * 2
        if end > len(buf):
            return None
        try:
            s = buf[start:end].decode("utf-16-le")
        except UnicodeDecodeError:
            return None
        return s, end
    # 单字节 ANSI / 空串
    n = buf[pos]
    if n == 0:
        return "", pos + 1
    if n < 0xFF and pos + 1 + n <= len(buf):
        try:
            return buf[pos + 1 : pos + 1 + n].decode("latin1"), pos + 1 + n
        except Exception:
            return None
    return None


def _read_std_wstring_utf8(buf: bytes, pos: int) -> tuple[str, int] | None:
    if pos < 0 or pos + 2 > len(buf):
        return None
    n = struct.unpack_from("<H", buf, pos)[0]
    end = pos + 2 + n
    if end > len(buf):
        return None
    return buf[pos + 2 : end].decode("utf-8", errors="replace"), end


def _read_wtk_plc_address(buf: bytes, pos: int, *, has_extra_u16: bool = False) -> tuple[dict[str, Any], int] | None:
    r_plc = _read_std_wstring_utf8(buf, pos)
    if r_plc is None:
        return None
    plc_name, p = r_plc
    if p + 3 > len(buf):
        return None
    reg_code = buf[p]
    p += 1
    r_addr = _read_std_wstring_utf8(buf, p)
    if r_addr is None:
        return None
    addr_s, p = r_addr
    if p + 1 > len(buf):
        return None
    is_tag = buf[p]
    p += 1
    tag_name = ""
    if is_tag:
        r_tag = _read_std_wstring_utf8(buf, p)
        if r_tag is None:
            return None
        tag_name, p = r_tag
    if p + 6 > len(buf):
        return None
    p += 6  # flag_28, flag_29, u32 flag_32
    if has_extra_u16:
        if p + 2 > len(buf):
            return None
        p += 2
    return {
        "device": plc_name,
        "reg_type": reg_code,
        "address": addr_s,
        "is_tag": bool(is_tag),
        "tag_name": tag_name,
    }, p


def _skip_pic_scale_vec(buf: bytes, pos: int) -> int | None:
    if pos + 4 > len(buf):
        return None
    cnt = struct.unpack_from("<I", buf, pos)[0]
    p = pos + 4
    if cnt > 256:
        return None
    for _ in range(cnt):
        if p + 7 > len(buf):
            return None
        _ever, _mf, _iver, kind = struct.unpack_from("<HBHB", buf, p)
        p += 6
        if kind == 0:
            p += 2
        elif kind == 1:
            p += 6
        elif kind == 2:
            pass
        elif kind == 3:
            p += 10
        elif kind == 4:
            p += 4
        else:
            return None
        if p > len(buf):
            return None
    return p


def _parse_single_cpart_w0_w1(
    buf: bytes, pos: int, archive_version: int, expected_pt: int
) -> tuple[dict[str, Any], int] | None:
    """从 W0/W1 窗口字节切片中顺序解析单个 CPartObject (pt=47 或 pt=52) 头部与专属字段。"""
    if pos + 10 > len(buf) or buf[pos] != expected_pt:
        return None
    ver = int(archive_version)
    p = pos + 1
    r = _read_cstring_w(buf, p)
    if r is None:
        return None
    desc, p = r
    if ver >= 90:
        p += 1
    if 331 <= ver < 432:
        p += 1
        r = _read_cstring_w(buf, p)
        if r is None:
            return None
        _, p = r
    elif ver >= 432:
        p += 1
        r = _read_std_wstring_utf8(buf, p)
        if r is None:
            return None
        _, p = r
        p += 2
        r = _read_std_wstring_utf8(buf, p)
        if r is None:
            return None
        _, p = r
        p += 4
    r1 = _read_cstring_w(buf, p)
    if r1 is None:
        return None
    dev1, p = r1
    r0 = _read_cstring_w(buf, p)
    if r0 is None:
        return None
    dev0, p = r0
    r2 = _read_cstring_w(buf, p)
    if r2 is None:
        return None
    dev2, p = r2
    if ver >= 56:
        p += 20  # 16B guid + 4B flags
    if p + 3 > len(buf):
        return None
    reg0, reg1, reg2 = buf[p], buf[p + 1], buf[p + 2]
    p += 3
    addrs: list[str] = []
    for _ in range(3):
        ra = _read_cstring_w(buf, p)
        if ra is None:
            return None
        addrs.append(ra[0])
        p = ra[1]
    if p + 16 > len(buf):
        return None
    p += 6  # 3*data_width + 3*addr_aux
    p += 1  # lamp_bit_packed
    ctrl_flags = (buf[p], buf[p + 1], buf[p + 2])
    p += 3
    sub_modes = struct.unpack_from("<HHH", buf, p)
    p += 6
    if ver >= 166:
        np = _skip_pic_scale_vec(buf, p)
        if np is None:
            return None
        p = np
    if p + 4 > len(buf):
        return None
    p += 4  # use_label_lib
    rl = _read_cstring_w(buf, p)
    if rl is None:
        return None
    _, p = rl
    p += 12  # 3*tag_type
    for _ in range(3):
        rt = _read_cstring_w(buf, p)
        if rt is None:
            return None
        _, p = rt
    # 12B pad + 5*(2B) + sec_touch(9B) + vis_sec(4B) + kbd(6B+16B) + ext_flags(4B) + ext_u32s(8B) = 69B
    if p + 69 > len(buf):
        return None
    p += 69
    rs6 = _read_cstring_w(buf, p)
    if rs6 is None:
        return None
    _, p = rs6

    if expected_pt == 47:
        macro_id: int | None = None
        if ver >= 122 and p + 4 <= len(buf):
            wv, wf = struct.unpack_from("<HH", buf, p)
            q = p + 4
            if wf == 0 and wv >= 4 and q + 2 <= len(buf):
                aux = struct.unpack_from("<H", buf, q)[0]
                if aux != 0xFFFF:
                    macro_id = int(aux)
        action_code = int(sub_modes[2])
        if action_code == 6 and macro_id is None:
            macro_id = int(sub_modes[1])
        return {
            "window_id": 0,
            "part_type": 47,
            "action_code": action_code,
            "action": PLC_CONTROL_ACTION_NAMES.get(action_code, f"action_{action_code}"),
            "trigger_cond_code": int(sub_modes[0]),
            "trigger_cond": PLC_CONTROL_TRIGGER_NAMES.get(int(sub_modes[0]), f"cond_{sub_modes[0]}"),
            "macro_id": macro_id,
            "device": dev0 or "Local HMI",
            "reg_type": int(reg0),
            "address": addrs[0],
            "sub_modes": list(sub_modes),
            "ctrl_flags": list(ctrl_flags),
            "description": desc,
        }, p

    # expected_pt == 52 (Global Data Transfer)
    # 实机 EBPro 6.10.02.497 实证：W1 pt=52 线序第 1 个设备串(dev1)配 reg0/addr0 作为源，第 2 个设备串(dev0)配 reg1/addr1 作为目标；
    # sub_modes[2] 为 0=BIT / 1=WORD；ctrl_flags[0] 为 0=periodic / 1=triggered。
    trig_addr: dict[str, Any] | None = None
    if ver >= 150 and p + 5 <= len(buf):
        _v34, _f34, m34 = struct.unpack_from("<HHB", buf, p)
        rt = _read_wtk_plc_address(buf, p + 5, has_extra_u16=(m34 & 1) != 0)
        if rt is not None:
            trig_addr = rt[0]
            p = rt[1]
    data_kind_code = int(sub_modes[2])
    mode_code = 1 if int(ctrl_flags[0]) == 1 else 0
    return {
        "window_id": 1,
        "part_type": 52,
        "mode": "triggered" if mode_code == 1 else "periodic",
        "mode_code": mode_code,
        "data_kind": "bit" if data_kind_code == 0 else "word",
        "word_count": int(sub_modes[0]),
        "interval_sec": int(sub_modes[1]),
        "src_device": dev1 or "Local HMI",
        "src_reg_type": int(reg0),
        "src_address": addrs[0],
        "dst_device": dev0 or "Local HMI",
        "dst_reg_type": int(reg1),
        "dst_address": addrs[1],
        "trigger": trig_addr,
        "sub_modes": list(sub_modes),
        "ctrl_flags": list(ctrl_flags),
        "description": desc,
    }, p


def parse_global_w0_w1_from_stream(
    stream: bytes,
    archive_version: int,
    w3_offset: int,
) -> dict[str, Any]:
    """Clean-Room 定位并解析 W3 之前的 W0 (pt=47 PLC Control) 与 W1 (pt=52 Data Transfer)。"""
    if w3_offset <= 64 or w3_offset > len(stream):
        return {"plc_controls": [], "data_transfers": []}

    lo = max(0, w3_offset - 131072)
    # W0/W1/W2 共同锚点：紧邻 W3 之前存在 3 个窗口，均含 <u16 nlen=7>"Layer 1"<u32 widget_count>
    # （W0 在老 .emtp 可能有标题如 "窗口_0"，W1/W2 常为空标题，统一按图层名锚定最稳健）
    layer_sig = b"\x07\x00Layer 1"
    pre_wins: list[tuple[int, int, int]] = []  # (win_approx_start, body_off, widget_count)
    pos = lo
    while pos < w3_offset:
        i = stream.find(layer_sig, pos, w3_offset)
        if i < 0:
            break
        if i >= 40 and i + 13 <= w3_offset:
            # 校验 layer_flags (u16 <= 0x0F) 位于 i-18 处，layer_count (u32 1..16) 位于 i-22 处
            lflags = struct.unpack_from("<H", stream, i - 18)[0]
            lcnt = struct.unpack_from("<I", stream, i - 22)[0]
            wcnt = struct.unpack_from("<I", stream, i + 9)[0]
            if lflags <= 0x0F and 1 <= lcnt <= 16 and wcnt <= 500:
                pre_wins.append((i - 40, i + 13, wcnt))
                pos = i + 13
                continue
        pos = i + 9

    if len(pre_wins) >= 3:
        pre_wins = pre_wins[-3:]

    plc_controls: list[dict[str, Any]] = []
    data_transfers: list[dict[str, Any]] = []

    def _scan_pts(chunk: bytes, expected_pt: int) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        cpart_tag = b"\xff\xff\x01\x00\x0b\x00CPartObject"
        idx = 0
        while idx < len(chunk) - 32:
            cand_pos = -1
            if chunk[idx : idx + len(cpart_tag)] == cpart_tag:
                cand_pos = idx + len(cpart_tag)
            elif (
                (chunk[idx + 1] & 0x80) != 0
                and chunk[idx + 2] == expected_pt
                and chunk[idx + 3 : idx + 6] == b"\xff\xfe\xff"
            ):
                cand_pos = idx + 2
            if cand_pos >= 0 and cand_pos < len(chunk) and chunk[cand_pos] == expected_pt:
                parsed = _parse_single_cpart_w0_w1(chunk, cand_pos, archive_version, expected_pt)
                if parsed is not None:
                    item, next_p = parsed
                    item["index"] = len(out)
                    out.append(item)
                    idx = max(next_p, cand_pos + 16)
                    continue
            idx += 1
        return out

    if len(pre_wins) >= 1:
        w0_body = pre_wins[0][1]
        w0_end = pre_wins[1][0] if len(pre_wins) >= 2 else w3_offset
        if pre_wins[0][2] > 0:
            plc_controls = _scan_pts(stream[w0_body:w0_end], 47)

    if len(pre_wins) >= 2:
        w1_body = pre_wins[1][1]
        w1_end = pre_wins[2][0] if len(pre_wins) >= 3 else w3_offset
        if pre_wins[1][2] > 0:
            data_transfers = _scan_pts(stream[w1_body:w1_end], 52)

    return {
        "plc_controls": plc_controls,
        "data_transfers": data_transfers,
    }


def parse_uac_accounts(stream: bytes) -> dict[str, Any]:
    """从 Section14FtpAndStrings 精确读取 UAC 账户元数据（严禁返回明文密码，仅输出安全特征）。"""
    macro_end = _locate_macro_table_end(stream, len(stream))
    hi = macro_end if macro_end > 0 else len(stream)
    lo = max(0, hi - 65536)
    anchor_pos = -1
    for uname in ("admin", "Admin", "ADMIN"):
        sig = b"\xff\xfe\xff" + bytes([len(uname)]) + uname.encode("utf-16-le")
        cand = stream.rfind(sig, lo, hi)
        if cand >= 0:
            p = cand
            ok_cnt = 0
            for _ in range(18):
                r = _read_cstring_w(stream, p)
                if r is None:
                    break
                _, p = r
                ok_cnt += 1
            if ok_cnt >= 12:
                anchor_pos = cand
                break

    if anchor_pos < 0:
        return {"found": False, "account_count": 0, "accounts": [], "weak_password_users": [], "duplicate_users": []}

    raw_strs: list[str] = []
    p = anchor_pos
    for _ in range(54):
        r = _read_cstring_w(stream, p)
        if r is None:
            break
        s, p = r
        raw_strs.append(s.strip())

    accounts: list[dict[str, Any]] = []
    weak_users: list[str] = []
    seen_names: set[str] = set()
    dup_users: list[str] = []

    for slot in range(len(raw_strs) // 3):
        uname = raw_strs[slot * 3]
        pwd = raw_strs[slot * 3 + 1]
        if not uname:
            continue
        is_weak = pwd.lower() in _WEAK_PASSWORDS
        if is_weak:
            weak_users.append(uname)
        low = uname.lower()
        if low in seen_names:
            dup_users.append(uname)
        seen_names.add(low)
        accounts.append(
            {
                "slot": slot,
                "username": uname,
                "has_password": bool(pwd),
                "password_length": len(pwd),
                "is_weak_password": is_weak,
            }
        )

    return {
        "found": True,
        "offset": anchor_pos,
        "account_count": len(accounts),
        "accounts": accounts,
        "weak_password_users": weak_users,
        "duplicate_users": dup_users,
    }


def extract_index_register_usage(
    windows: list[dict[str, Any]],
    macros: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """统计工程中全部间接寻址（index_reg > 0）与直接写 LW-9200..9260 索引寄存器的使用情况。"""
    used_indices: list[dict[str, Any]] = []
    written_lw_indices: set[int] = set()
    invalid_indices: list[dict[str, Any]] = []

    lw_re = re.compile(r"\b(?:LW|PLW)-?(92[0-6]\d)\b", re.IGNORECASE)

    for win in windows or []:
        wid = win.get("id")
        for obj in (win.get("objects") or win.get("widgets") or []):
            idx_raw = obj.get("index_reg")
            if idx_raw is None and isinstance(obj.get("props"), dict):
                idx_raw = obj["props"].get("index_reg")
            if idx_raw is not None:
                try:
                    idx_i = int(idx_raw)
                except Exception:
                    idx_i = -1
                if idx_i < 0 or idx_i > 31:
                    invalid_indices.append({"window_id": wid, "object_id": obj.get("id"), "index_reg": idx_raw})
                elif idx_i > 0:
                    used_indices.append(
                        {
                            "window_id": wid,
                            "object_id": obj.get("id"),
                            "address": obj.get("address") or "",
                            "index_reg": idx_i,
                            "sys_lw": index_reg_to_sys_lw(idx_i),
                            "width_bits": 32 if idx_i >= 16 else 16,
                        }
                    )
            addr_s = str(obj.get("address") or "")
            for m in lw_re.finditer(addr_s):
                lw_num = int(m.group(1))
                if lw_num in LW_TO_INDEX_REG:
                    written_lw_indices.add(LW_TO_INDEX_REG[lw_num])

    for mc in macros or []:
        src = str(mc.get("source") or mc.get("code") or "")
        for m in lw_re.finditer(src):
            lw_num = int(m.group(1))
            if lw_num in LW_TO_INDEX_REG:
                written_lw_indices.add(LW_TO_INDEX_REG[lw_num])

    return {
        "indirect_widget_count": len(used_indices),
        "used_index_regs": sorted({int(x["index_reg"]) for x in used_indices}),
        "written_index_regs": sorted(written_lw_indices),
        "invalid_indices": invalid_indices,
        "usages": used_indices[:64],
    }


def parse_global_plc_controls_and_transfers(
    system_windows: list[dict[str, Any]],
    *,
    stream: bytes | None = None,
    archive_version: int = 492,
    w3_offset: int = 0,
) -> dict[str, Any]:
    """合并 W0 (pt=47 PLC Control) 与 W1 (pt=52 Data Transfer) 提取结果（优先 Clean-Room 流直读）。"""
    plc_controls: list[dict[str, Any]] = []
    data_transfers: list[dict[str, Any]] = []

    if stream is not None and w3_offset > 0:
        direct = parse_global_w0_w1_from_stream(stream, archive_version, w3_offset)
        plc_controls.extend(direct.get("plc_controls") or [])
        data_transfers.extend(direct.get("data_transfers") or [])

    if not plc_controls and not data_transfers:
        for sw in system_windows or []:
            wid = int(sw.get("id") if sw.get("id") is not None else -1)
            for idx, obj in enumerate(sw.get("objects") or []):
                pt = int(obj.get("part_type") or 0)
                if wid == 0 and pt == 47:
                    plc_controls.append(
                        {
                            "index": idx,
                            "window_id": wid,
                            "part_type": pt,
                            "device": obj.get("device") or "Local HMI",
                            "address": obj.get("address") or "",
                        }
                    )
                elif wid == 1 and pt == 52:
                    data_transfers.append(
                        {
                            "index": idx,
                            "window_id": wid,
                            "part_type": pt,
                            "src_device": obj.get("device") or "",
                            "src_address": obj.get("address") or "",
                        }
                    )

    return {
        "plc_control_count": len(plc_controls),
        "data_transfer_count": len(data_transfers),
        "plc_controls": plc_controls,
        "data_transfers": data_transfers,
    }


# ── 5. 跨 PLC 宏指令 GetData / SetData 静态绑定校验 ──────────────────────────
_MACRO_IO_RE = re.compile(
    r"\b(?P<fn>GetDataEx|SetDataEx|GetData|SetData)\s*\(\s*"
    r"(?P<var>[^,]+?)\s*,\s*"
    r"\"(?P<dev>[^\"]+)\"\s*,\s*"
    r"(?P<area>[A-Za-z0-9_%]+)\s*,\s*"
    r"(?P<addr>[^,]+?)\s*,\s*"
    r"(?P<cnt>[^)]+?)\s*\)",
    re.IGNORECASE,
)


def validate_macro_plc_bindings(
    macro_source: str,
    ports: list[dict[str, Any]] | None = None,
    *,
    macro_name: str = "",
) -> dict[str, Any]:
    """静态校验 EBPro 宏中全部 GetData/SetData 跨 PLC 绑定（设备存在性、区域合法性、只读区写拦截）。"""
    # 建立 设备名 -> driver_key_or_id 映射（始终内置 Local HMI = 255）
    port_map: dict[str, str | int] = {"Local HMI": 255, "local hmi": 255}
    for p in ports or []:
        name = str(p.get("name") or p.get("device_name") or "").strip()
        drv = p.get("driver") or p.get("driver_id")
        if name and drv is not None:
            port_map[name] = drv
            port_map[name.lower()] = drv

    calls: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    # 剔除 // 单行注释
    cleaned_lines = [re.sub(r"//.*$", "", ln) for ln in (macro_source or "").splitlines()]
    cleaned = "\n".join(cleaned_lines)

    for lineno, ln in enumerate(cleaned_lines, 1):
        for m in _MACRO_IO_RE.finditer(ln):
            fn = m.group("fn")
            is_write = fn.lower().startswith("setdata")
            dev = m.group("dev").strip()
            area_tok = m.group("area").strip()
            addr_expr = m.group("addr").strip()
            cnt_expr = m.group("cnt").strip()

            call_rec: dict[str, Any] = {
                "line": lineno,
                "fn": fn,
                "is_write": is_write,
                "device": dev,
                "area": area_tok,
                "address_expr": addr_expr,
                "count_expr": cnt_expr,
            }
            calls.append(call_rec)

            drv = port_map.get(dev) or port_map.get(dev.lower())
            if drv is None:
                errors.append(
                    {
                        "code": "MACRO_UNKNOWN_PLC_DEVICE",
                        "line": lineno,
                        "macro": macro_name,
                        "device": dev,
                        "message": f"宏 {macro_name or '<unnamed>'} 第 {lineno} 行 {fn}() 引用未配置设备 '{dev}'",
                    }
                )
                continue

            # 若地址表达式为纯数字/位字面量，连同 area 一起完整校验；否则用 "0" / "1" 校验区域名与只读性
            lit_addr = addr_expr if re.fullmatch(r"[0-9A-Fa-f]+(?:\.[0-9A-Fa-f]+)?", addr_expr) else ("1" if area_tok.lower() in ("0x", "1x", "3x", "4x") else "0")
            probe_str = f"{area_tok}{lit_addr}"
            area_d, _pure, err = resolve_any_driver_area(drv, probe_str, for_write=is_write)
            if err or area_d is None:
                # 若原地址为 0 且 1-based Modbus 报越界，再尝试 1
                if err and "OUT_OF_RANGE" in err and not re.fullmatch(r"[0-9A-Fa-f]+", addr_expr):
                    area_d, _pure, err = resolve_any_driver_area(drv, f"{area_tok}1", for_write=is_write)
            if err or area_d is None:
                code = "MACRO_READONLY_WRITE" if (err and "READONLY" in err) else "MACRO_INVALID_PLC_AREA"
                errors.append(
                    {
                        "code": code,
                        "line": lineno,
                        "macro": macro_name,
                        "device": dev,
                        "area": area_tok,
                        "message": f"宏 {macro_name or '<unnamed>'} 第 {lineno} 行 {fn}('{dev}', {area_tok}, {addr_expr}) 校验失败: {err}",
                    }
                )
            else:
                call_rec["driver"] = drv
                call_rec["reg_code"] = area_d["reg_code"]
                call_rec["readonly"] = bool(area_d.get("readonly", False))

    return {
        "ok": len(errors) == 0,
        "macro_name": macro_name,
        "call_count": len(calls),
        "calls": calls,
        "errors": errors,
        "warnings": warnings,
    }


__all__ = [
    "DATA_TRANSFER_MODES",
    "INDEX_REG_TO_LW",
    "LW_TO_INDEX_REG",
    "NUMERIC_CODE_TO_NAME",
    "NUMERIC_DATA_FORMATS",
    "PLC_CONTROL_ACTIONS",
    "PLC_CONTROL_ACTION_NAMES",
    "PLC_CONTROL_TRIGGERS",
    "PLC_CONTROL_TRIGGER_NAMES",
    "SECURITY_CLASS_LETTERS",
    "SERIAL_BAUD_CODES",
    "SERIAL_CODE_TO_BAUD",
    "SERIAL_INTERFACE_CODES",
    "SERIAL_PARITY_CODES",
    "extract_index_register_usage",
    "index_reg_to_sys_lw",
    "parse_global_plc_controls_and_transfers",
    "parse_global_w0_w1_from_stream",
    "parse_uac_accounts",
    "resolve_numeric_data_format",
    "validate_macro_plc_bindings",
]
