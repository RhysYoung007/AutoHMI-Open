# -*- coding: utf-8 -*-
"""汇川 AutoShop 标签导出 CSV 直读解析器（P8-A）。

实证格式（来源：真实汇川 AutoShop 导出表 VAR1_Com.csv / VAR2_Hmi.csv / 变量表.csv）：
  编码：gb18030（兼容 utf-8-sig / utf-16）
  表头：序号,变量名,数据类型,隐藏初始值,初始值,掉电保持,网络公开,注释,软元件地址,
  支持：嵌套结构体点号展开（Pre_PLC.自动运行）、数组（HMI_启动条件[0]）、软元件绝对地址（X0/D10/Y0）。
"""
from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any

# 汇川 Easy / AutoShop 标签通讯真实驱动 ID（实证自 AutoShop标签通讯测试.cmtp）
INOVANCE_EASY_TAG_DRIVER_ID = 627
INOVANCE_H5U_MODBUS_DRIVER_ID = 582


def _read_text_auto(p: Path) -> tuple[str, str]:
    raw = p.read_bytes()
    for enc in ("utf-8-sig", "gb18030", "utf-16"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("gb18030", errors="replace"), "gb18030-replace"


def parse_inovance_autoshop_csv(path: str | Path, *, skip_containers: bool = True) -> dict[str, Any]:
    from . import make_tag

    p = Path(path).resolve()
    text, encoding_used = _read_text_auto(p)
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    if not lines:
        raise ValueError(f"汇川 CSV 文件为空: {p.name}")

    reader = csv.reader(io.StringIO("\n".join(lines)))
    header = [h.strip() for h in next(reader, [])]
    if "变量名" not in header or "数据类型" not in header:
        raise ValueError(f"非标准汇川 AutoShop 变量表表头: {header[:8]}")

    col = {name: i for i, name in enumerate(header)}
    i_name = col["变量名"]
    i_type = col["数据类型"]
    i_pub = col.get("网络公开", -1)
    i_cmt = col.get("注释", -1)
    i_addr = col.get("软元件地址", -1)

    tags: list[dict[str, Any]] = []
    seen: set[str] = set()
    nested_count = 0
    container_count = 0

    for row in reader:
        if len(row) <= max(i_name, i_type):
            continue
        tname = row[i_name].strip()
        dtype = row[i_type].strip()
        if not tname or not dtype or tname in seen:
            continue
        # 跳过纯结构体父容器/数组父行（如 Dut_io_通信信号、BOOL[50]），保留展开后的叶子变量
        is_container = dtype.upper().startswith("DUT_") or ("[" in dtype and "]" in dtype)
        if skip_containers and is_container:
            container_count += 1
            continue
        seen.add(tname)
        pub = row[i_pub].strip() if 0 <= i_pub < len(row) else ""
        cmt = row[i_cmt].strip() if 0 <= i_cmt < len(row) else ""
        abs_addr = row[i_addr].strip() if 0 <= i_addr < len(row) else ""
        if "." in tname or "[" in tname:
            nested_count += 1
        comment_merged = f"{cmt} [{abs_addr}]".strip() if abs_addr else cmt
        tags.append(
            make_tag(
                brand="Inovance",
                protocol="AutoShop (H5U/Easy)",
                source_file=p.name,
                project_version="AutoShop",
                tag_name=tname,
                data_type=dtype,
                ebpro_driver_id=INOVANCE_EASY_TAG_DRIVER_ID,
                array_dims=[],
                struct_path=tname.split(".", 1)[0] if "." in tname else "",
                access="RW",
                comment=comment_merged if not pub else (f"{comment_merged} ({pub})".strip()),
            )
        )

    return {
        "ok": True,
        "brand": "Inovance",
        "protocol": "AutoShop (H5U/Easy)",
        "source_file": p.name,
        "project_version": "AutoShop",
        "encoding": encoding_used,
        "ebpro_driver_id": INOVANCE_EASY_TAG_DRIVER_ID,
        "container_skipped": container_count,
        "nested_count": nested_count,
        "tag_count": len(tags),
        "tags": tags,
    }


__all__ = ["INOVANCE_EASY_TAG_DRIVER_ID", "INOVANCE_H5U_MODBUS_DRIVER_ID", "parse_inovance_autoshop_csv"]
