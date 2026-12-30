# -*- coding: utf-8 -*-
"""统一安全加载层：跨版本 (aver=471/492) 5 大符号驱动兼容 + 异形 wtk 控件 (pt=61/74/93) 回读守卫。

背景：
  1. EBPro 6.10.01 (archive_version=471) 与 6.10.02 (archive_version=492) 在 Section20 时区锚点
     `"(UTC"` 前的字段长度不同：
       - aver=471: `b_1864 (1B) + 空 str_1868 (ff fe ff 00, 4B) + u32_1872 (4B) + tz_hdr (4B) = 13B`
       - aver=492: `b_1864 (1B) + tz_hdr (4B) = 5B`
     统一由 `resolve_section20_start()` 自动识别，覆盖全部 5 大标签型 PLC 符号驱动（535/277/627/445/121）。
  2. 较大 `.cmtp` 回读时，原生 `emtp_toolkit` 的 `ar.read_object()` 可能将异形 `wtk` 控件
     （`pt=61` 棒图/滑块、`pt=74` 时钟、`pt=93` 刻度框）误按传统 `CPartObject` 消费而越界吞并后续窗口；
     `exotic_wtk_read_guard()` 通过校验 `load_array` 类名 + `part_type` 字节直通 `_read_exotic_cpart_with_map_sync`，
     保障任意体积增量改造后的 `.cmtp` 均可 100% 稳定回读。
"""
from __future__ import annotations

import struct
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import Any

EXOTIC_WTK_PART_TYPES: frozenset[int] = frozenset({61, 74, 93})
_UTC_SIG = "(UTC".encode("utf-16le")


def resolve_section20_start(buf: bytes | bytearray | memoryview, utc_idx: int) -> tuple[int, int]:
    """根据 `"(UTC"` 锚点自动识别 Section20 起点与符号块尾界，兼容 aver=471 与 aver=492。

    返回 ``(sym_end, s20_start)``，其中：
      - ``buf[sym_end:s20_start]`` 为 `data_blocks` 尾部 2 字节（通常为 ``00 00``）；
      - ``s20_start`` 为 Section20 首字节 ``b_1864`` 偏移。
    """
    if utc_idx < 7:
        raise ValueError(f"非法 (UTC 锚点偏移: {utc_idx}")
    raw = bytes(buf[max(0, utc_idx - 12) : utc_idx - 8]) if utc_idx >= 13 else b""
    if utc_idx >= 13 and raw == b"\xff\xfe\xff\x00":
        s20_start = utc_idx - 13
    else:
        s20_start = utc_idx - 5
    sym_end = s20_start - 2
    if sym_end < 0:
        raise ValueError(f"解析到的符号块尾界越界: sym_end={sym_end}, utc_idx={utc_idx}")
    return sym_end, s20_start


def _is_exotic_cpart_at(ar: Any, pos: int, exotic_types: frozenset[int]) -> bool:
    """精确判定当前流位置是否为已注册 `CPartObject` 的异形 `wtk` 控件，避免误判其它 MFC 类。"""
    buf = ar._buf
    if pos + 3 > len(buf):
        return False
    w_tag = struct.unpack_from("<H", buf, pos)[0]
    if (w_tag & 0x8000) == 0 or w_tag == 0xFFFF:
        return False
    cls_idx = w_tag & 0x7FFF
    load_arr = getattr(ar, "load_array", None) or ()
    if cls_idx <= 0 or cls_idx >= len(load_arr):
        return False
    cls_info = load_arr[cls_idx]
    if getattr(cls_info, "class_name", None) != "CPartObject":
        return False
    return int(buf[pos + 2]) in exotic_types


def _has_valid_next_object_tag(ar: Any) -> bool:
    """检查当前流位置是否落在合法 MFC CObject 类标签（0xFFFF 或 0x8000|valid_idx）上。"""
    buf = ar._buf
    pos = ar.pos
    if pos + 2 > len(buf):
        return False
    w_tag = struct.unpack_from("<H", buf, pos)[0]
    if w_tag == 0xFFFF or w_tag == 0x0000:
        return True
    if (w_tag & 0x8000) != 0:
        idx = w_tag & 0x7FFF
        return 1 <= idx < len(getattr(ar, "load_array", None) or ())
    return False


@contextmanager
def exotic_wtk_read_guard(
    exotic_part_types: frozenset[int] = EXOTIC_WTK_PART_TYPES,
    *,
    max_exotic_bytes: int = 8192,
):
    """保护 `emtp_toolkit` 图层读回：仅在异形 `wtk` 控件发生越界吞流或异常时回滚并直通 `_read_exotic_cpart_with_map_sync`。

    先让原生 `ar.read_object()` 正常尝试解析（保留 `aver=492` 合法 wtk 控件的 `load_array` 注册），
    仅当检测到异形控件 `pt in (61, 74, 93)` 消费超过 `max_exotic_bytes` 或落地不在合法 MFC 对象标签上时，
    精确回滚 `ar.pos` 与 `ar.load_array` 后转交 `_read_exotic_cpart_with_map_sync`，零误伤。
    """
    from emtp_toolkit import sections as sec_mod

    orig_reader = sec_mod._read_layer_objects_resilient

    def _safe_read_layer(
        ar: Any,
        obj_count: int,
        *,
        remaining_layers: int = 0,
        remaining_win_slots: int = 0,
    ) -> list[Any]:
        objs: list[Any] = []
        for idx in range(obj_count):
            p0 = ar.pos
            la_len = len(ar.load_array)
            rem_in_layer = obj_count - 1 - idx
            suspect_exotic = _is_exotic_cpart_at(ar, p0, exotic_part_types)
            try:
                obj = ar.read_object()
            except Exception:
                ar.pos = p0
                del ar.load_array[la_len:]
                objs.append(
                    sec_mod._read_exotic_cpart_with_map_sync(
                        ar,
                        remaining_in_layer=rem_in_layer,
                        remaining_layers=remaining_layers,
                        remaining_win_slots=remaining_win_slots,
                    )
                )
                continue

            if suspect_exotic:
                consumed = ar.pos - p0
                runaway = (consumed > max_exotic_bytes) or (rem_in_layer > 0 and not _has_valid_next_object_tag(ar))
                if runaway:
                    ar.pos = p0
                    del ar.load_array[la_len:]
                    objs.append(
                        sec_mod._read_exotic_cpart_with_map_sync(
                            ar,
                            remaining_in_layer=rem_in_layer,
                            remaining_layers=remaining_layers,
                            remaining_win_slots=remaining_win_slots,
                        )
                    )
                    continue

            objs.append(obj)
        return objs

    sec_mod._read_layer_objects_resilient = _safe_read_layer
    try:
        yield
    finally:
        sec_mod._read_layer_objects_resilient = orig_reader


@contextmanager
def emtp_safe_compat(*, guard_exotic_wtk: bool = True):
    """一键激活全部 5 大符号驱动跨版本兼容层（535/277/627/445/121）与异形 `wtk` 读回守卫。"""
    from .codesys_277_compat import codesys_277_compat
    from .inovance_627_compat import inovance_627_compat
    from .omron_445_compat import omron_445_compat
    from .rockwell_121_compat import rockwell_121_compat
    from .siemens_535_compat import siemens_535_compat

    with ExitStack() as stack:
        # siemens_535 位于最内层（先执行 orig_read 再按 driver_id==535 拦截），其余 4 驱动按 CArchiveError 精确分流
        stack.enter_context(siemens_535_compat())
        stack.enter_context(codesys_277_compat())
        stack.enter_context(inovance_627_compat())
        stack.enter_context(omron_445_compat())
        stack.enter_context(rockwell_121_compat())
        if guard_exotic_wtk:
            stack.enter_context(exotic_wtk_read_guard())
        yield


def load_emtp_safe(path: str | Path, *, guard_exotic_wtk: bool = True) -> Any:
    """使用全量跨版本符号驱动兼容层与异形控件守卫安全加载 `.cmtp`/`.emtp`。"""
    from emtp_toolkit import EmtpDocument

    with emtp_safe_compat(guard_exotic_wtk=guard_exotic_wtk):
        return EmtpDocument.load(str(Path(path)))


__all__ = [
    "EXOTIC_WTK_PART_TYPES",
    "emtp_safe_compat",
    "exotic_wtk_read_guard",
    "load_emtp_safe",
    "resolve_section20_start",
]
