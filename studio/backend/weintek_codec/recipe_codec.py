# -*- coding: utf-8 -*-
"""Clean-Room 配方数据库 (CEBRecipeContainerS) 解析、门禁与 pt=67 标定模块。

设计说明：
  - 100% Clean-Room 自研，零依赖 superebpro-mcp-main；
  - 经实测 sample_c1024.cmtp / HmiTest.cmtp / p7f3 样本，
    CEBRecipeContainerS 为列式存储且字符串采用 u16 len + UTF-8/ASCII (std::wstring)；
  - 未获单变量 A/B 样本证实的 pt=67 子字段诚实标记为 "uncalibrated"。
"""
from __future__ import annotations

import struct
from dataclasses import asdict, dataclass, field
from typing import Any, Sequence

_RECIPE_TAG = b"\xff\xff\x01\x00\x13\x00CEBRecipeContainerS"
_SYSTEM_COLS = frozenset({"Selection", "Count", "Command", "Result"})

_COL_TYPE_MAP: dict[int, str] = {
    0x05: "int16",
    0x06: "uint16",
    0x07: "int32",
    0x08: "uint32",
    0x0A: "float32",
    0x0B: "ascii",
    0x0C: "unicode",
}

RECIPE_VIEW_CALIBRATION_META: dict[str, Any] = {
    "pt67_recipe_view": {
        "recipe_name": "uncalibrated",
        "selection_slot": "slots[1] (WtkPlcAddress, e.g. Local HMI LW-500)",
        "recipe_table_slot": "slots[0] (Local HMI, reg_type=125 / 0x7D, address_str=str(first_user_col_id))",
        "multi_table_switch_offset": "calibrated_verified_497",
        "note": "经 配方数据库.emtp / sample_recipe_demo / MT8102iE 实证：pt=67 内部不存明文表名，而是通过 slots[0] (reg_type=125) 指向目标配方表的首个用户列 col_id（表1默认='4'，多表按前序表列数累加），已过 EBPro 497 0错误0警告实机验证",
    }
}


@dataclass
class RecipeFieldInfo:
    name: str
    data_type: str
    raw_type_code: int = 0x06
    storage_size: int = 2
    decimals: int = 0
    display_width: int = 5
    is_system_column: bool = False
    min_value: float | None = None
    max_value: float | None = None


@dataclass
class RecipeTableInfo:
    name: str
    table_id: int = 1
    row_count: int = 0
    fields: list[RecipeFieldInfo] = field(default_factory=list)
    rows: list[dict[str, str]] = field(default_factory=list)
    start_offset: int = 0
    end_offset: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _read_u16(buf: bytes, pos: int) -> tuple[int, int]:
    return struct.unpack_from("<H", buf, pos)[0], pos + 2


def _read_u32(buf: bytes, pos: int) -> tuple[int, int]:
    return struct.unpack_from("<I", buf, pos)[0], pos + 4


def _read_wstr(buf: bytes, pos: int) -> tuple[str, int]:
    ln, pos = _read_u16(buf, pos)
    if pos + ln > len(buf):
        raise ValueError(f"std::wstring 越界 @0x{pos:X} (len={ln})")
    s = buf[pos : pos + ln].decode("utf-8", errors="replace")
    return s, pos + ln


def parse_recipes(stream: bytes, archive_version: int = 492) -> list[RecipeTableInfo]:
    """解析 .cmtp/.emtp 明文流中的全部 CEBRecipeContainerS 配方表。"""
    _ = archive_version
    pos = stream.find(_RECIPE_TAG)
    if pos < 0:
        return []

    start_root = pos
    pos += len(_RECIPE_TAG)
    try:
        _, pos = _read_u16(stream, pos)  # container_ver (=1)
        table_count, pos = _read_u16(stream, pos)
        _, pos = _read_u32(stream, pos)  # reserved (=0)
    except struct.error:
        return []

    if table_count == 0 or table_count > 128:
        return []

    tables: list[RecipeTableInfo] = []
    for _ in range(table_count):
        tbl_start = pos
        try:
            _, pos = _read_u16(stream, pos)  # tbl_ver (=2)
            row_count, pos = _read_u16(stream, pos)
            tbl_id_or_flag, pos = _read_u16(stream, pos)  # tbl_id (1-based)
            t_name, pos = _read_wstr(stream, pos)
            col_count, pos = _read_u16(stream, pos)
            _, pos = _read_u32(stream, pos)  # reserved (=0)
            if col_count > 128 or row_count > 20000:
                break

            fields: list[RecipeFieldInfo] = []
            col_values: list[list[str]] = []
            for _ in range(col_count):
                _, pos = _read_u16(stream, pos)  # col_ver (=3)
                _, pos = _read_u16(stream, pos)  # col_idx
                raw_type = stream[pos]
                pos += 1
                storage_sz, pos = _read_u16(stream, pos)
                c_name, pos = _read_wstr(stream, pos)
                decimals = stream[pos]
                pos += 1
                disp_w, pos = _read_u16(stream, pos)
                c_rows, pos = _read_u16(stream, pos)
                _, pos = _read_u16(stream, pos)  # pad (=0)
                vals: list[str] = []
                for _ in range(c_rows):
                    v, pos = _read_wstr(stream, pos)
                    vals.append(v)
                _, pos = _read_u32(stream, pos)  # col_tail (=0)

                fields.append(
                    RecipeFieldInfo(
                        name=c_name,
                        data_type=_COL_TYPE_MAP.get(raw_type, f"type_0x{raw_type:02X}"),
                        raw_type_code=int(raw_type),
                        storage_size=int(storage_sz),
                        decimals=int(decimals),
                        display_width=int(disp_w),
                        is_system_column=c_name in _SYSTEM_COLS,
                    )
                )
                col_values.append(vals)

            _, pos = _read_u16(stream, pos)  # tbl_tail (=0)
            rows: list[dict[str, str]] = []
            for r_i in range(row_count):
                row_d: dict[str, str] = {}
                for f_i, fld in enumerate(fields):
                    vals = col_values[f_i]
                    row_d[fld.name] = vals[r_i] if r_i < len(vals) else ""
                rows.append(row_d)

            tables.append(
                RecipeTableInfo(
                    name=t_name,
                    table_id=int(tbl_id_or_flag) if tbl_id_or_flag else (len(tables) + 1),
                    row_count=row_count,
                    fields=fields,
                    rows=rows,
                    start_offset=tbl_start if tables else start_root,
                    end_offset=pos,
                )
            )
        except Exception:
            break
    return tables


def validate_recipes(tables: Sequence[dict[str, Any] | RecipeTableInfo]) -> dict[str, Any]:
    """伯途同款配方数据库能力门禁校验。"""
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    seen_tables: set[str] = set()

    for ti, raw_tbl in enumerate(tables):
        tbl = raw_tbl.to_dict() if isinstance(raw_tbl, RecipeTableInfo) else dict(raw_tbl)
        t_name = str(tbl.get("name") or "").strip()
        fields = list(tbl.get("fields") or tbl.get("columns") or [])
        rows = list(tbl.get("rows") or tbl.get("records") or [])

        # 1) 表名重复拦截
        if t_name:
            tl = t_name.lower()
            if tl in seen_tables:
                errors.append({"code": "RECIPE_DUPLICATE_TABLE_NAME", "table_index": ti, "name": t_name, "message": f"配方表重名: {t_name}"})
            seen_tables.add(tl)

        # 2) 列数门禁 (1..32)
        if len(fields) == 0:
            errors.append({"code": "RECIPE_COLUMNS_EMPTY", "table_index": ti, "name": t_name, "message": "配方表至少需要 1 列"})
        elif len(fields) > 32:
            errors.append({"code": "RECIPE_COLUMNS_EXCEED_LIMIT", "table_index": ti, "name": t_name, "count": len(fields), "message": f"列数 {len(fields)} 超过上限 32"})

        # 3) 行数上限 (<=10000)
        if len(rows) > 10000:
            errors.append({"code": "RECIPE_ROWS_EXCEED_LIMIT", "table_index": ti, "name": t_name, "count": len(rows), "message": f"行数 {len(rows)} 超过上限 10000"})

        seen_cols: set[str] = set()
        ascii_cols: set[str] = set()
        for ci, raw_f in enumerate(fields):
            fld = raw_f if isinstance(raw_f, dict) else asdict(raw_f)
            c_name = str(fld.get("name") or "").strip()
            dt = str(fld.get("data_type") or fld.get("type") or "").strip().lower()
            st_sz = int(fld.get("storage_size", 2) or 2)
            min_v = fld.get("min_value")
            max_v = fld.get("max_value")

            if c_name:
                cl = c_name.lower()
                if cl in seen_cols:
                    errors.append({"code": "RECIPE_DUPLICATE_COLUMN_NAME", "table_index": ti, "column": c_name, "message": f"配方表 {t_name} 存在重复列 {c_name}"})
                seen_cols.add(cl)

            if st_sz <= 0:
                errors.append({"code": "RECIPE_INVALID_STORAGE_SIZE", "table_index": ti, "column": c_name, "storage_size": st_sz, "message": f"列 {c_name} storage_size 须 > 0"})

            if min_v is not None and max_v is not None:
                try:
                    if float(min_v) > float(max_v):
                        errors.append({"code": "RECIPE_RANGE_INVALID", "table_index": ti, "column": c_name, "message": f"列 {c_name} min_value ({min_v}) > max_value ({max_v})"})
                except Exception:
                    pass

            if dt.startswith("ascii"):
                ascii_cols.add(c_name)

        # 4) ascii 列严禁中文/非 ASCII 字符（unicode 列放行）
        for ri, row in enumerate(rows):
            if not isinstance(row, dict):
                continue
            for col in ascii_cols:
                val = str(row.get(col, "") or "")
                if any(ord(ch) > 127 for ch in val):
                    errors.append({
                        "code": "RECIPE_ASCII_NON_ASCII_FORBIDDEN",
                        "table_index": ti,
                        "table": t_name,
                        "row_index": ri,
                        "column": col,
                        "message": f"ascii 列 {col!r} 含非 ASCII 字符，请改用 unicode 类型",
                    })

    return {
        "ok": len(errors) == 0,
        "table_count": len(tables),
        "errors": errors,
        "warnings": warnings,
    }


def read_recipe_view_table_name(part_blob: bytes) -> str | None:
    """尝试从 pt=67 (recipe_view) 控件字节块读取绑定配方表名（未实证则返回 None）。"""
    _ = part_blob
    return None
