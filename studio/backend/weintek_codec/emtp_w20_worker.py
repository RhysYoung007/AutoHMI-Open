# -*- coding: utf-8 -*-
"""PID 安全的 W20+ 新建窗口与外部 PLC 符号控件克隆注入 worker（由 SUPEREBPRO_PY 子进程调用）。

实证规范：
  - 经由 emtp_toolkit.EmtpDocument.load() + 对应品牌 compat 层 + doc.save() 自动重排全部
    m_pLoadArray PID（含 CDataLog/CDataFormat/CEventLog），确保 EBPro 6.10.02.497 0 报错打开并编译；
  - 严格按位(bit) / 数值(int16/int32/real) / 字符串(string) 分桶匹配种子母本，严禁跨桶混塞；
  - 替换全部外部 PLC 地址槽（禁止 break 漏改双槽读写控件的第 2 槽，杜绝现场串控）；
  - 为每个控件旁置可读文本标签（pt=21）、页眉标题栏及 W10↔W20↔W21 导航换页键（pt=33），
    并基于种子窗口真实背景宽高（如 1920×1080 或 1024×600）布局。
"""
from __future__ import annotations

import copy
import json
import sys
import uuid
from contextlib import nullcontext
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _compat_for_driver(driver_id: int):
    if driver_id == 627:
        from studio.backend.weintek_codec.inovance_627_compat import inovance_627_compat
        return inovance_627_compat()
    if driver_id == 535:
        from studio.backend.weintek_codec.siemens_535_compat import siemens_535_compat
        return siemens_535_compat()
    if driver_id == 277:
        from studio.backend.weintek_codec.codesys_277_compat import codesys_277_compat
        return codesys_277_compat()
    if driver_id == 445:
        from studio.backend.weintek_codec.omron_445_compat import omron_445_compat
        return omron_445_compat()
    if driver_id == 121:
        from studio.backend.weintek_codec.rockwell_121_compat import rockwell_121_compat
        return rockwell_121_compat()
    return nullcontext()


def _is_ext_slot(slot: Any) -> bool:
    dname = str(getattr(slot, "device_name", "") or "").strip()
    return bool(dname) and dname.lower() != "local hmi"


def _primary_ext_slot(obj: Any) -> Any | None:
    for sl in getattr(obj, "slots", None) or []:
        if _is_ext_slot(sl):
            return sl
    return None


def _short_label(tag: str, max_len: int = 26) -> str:
    s = str(tag or "").strip()
    if "." in s:
        parts = s.split(".")
        s = ".".join(parts[-2:]) if len(parts) >= 2 and len(".".join(parts[-2:])) <= max_len else parts[-1]
    return s[:max_len]


def _pick_prototype(
    bucket: str,
    tag: str,
    driver_id: int,
    protos: dict[str, list[Any]],
) -> Any | None:
    """严格按数据桶选母本（绝不把 BOOL/STRING 塞进 pt=29 数值框）。"""
    cands = protos.get(bucket) or []
    if not cands:
        return None
    if driver_id == 535:
        is_udt = str(tag).startswith("PLC.UDTs.")
        if bucket == "bit":
            # 西门子 535：DB/Tags BOOL 优先匹配 reg_type=193（pt=25/27），UDT BOOL 优先匹配 reg_type=211（pt=23）
            want_reg = 211 if is_udt else 193
            for o in cands:
                sl = _primary_ext_slot(o)
                if sl is not None and getattr(sl, "reg_type", None) == want_reg:
                    return o
        elif bucket == "number":
            # 优先 pt=29（数字元件），其次 pt=26/28
            for o in cands:
                if getattr(o, "part_type", None) == 29:
                    return o
        elif bucket == "string":
            for o in cands:
                if getattr(o, "part_type", None) in (31, 32):
                    return o
    return cands[0]


def _clone_and_rebind(
    proto_obj: Any,
    tag: str,
    rect: list[int],
    seq_idx: int,
    *,
    short_text: str = "",
    bucket: str = "bit",
) -> Any:
    obj = copy.deepcopy(proto_obj)
    x1, y1, x2, y2 = [int(v) for v in rect[:4]]
    obj.rect = (x1, y1, x2, y2)
    if getattr(obj, "base", None) is not None:
        obj.base.rect = (x1, y1, x2, y2)
        obj.base.seq_index = int(seq_idx)
        cx = (x1 + x2) // 2
        cy = (y1 + y2) // 2
        slabels = getattr(obj.base, "state_labels", None) or []
        for idx_s, sl in enumerate(slabels):
            if hasattr(sl, "label_x"):
                sl.label_x = cx
            if hasattr(sl, "label_y"):
                sl.label_y = cy
            # 为空白位开关/指示灯补可读状态标签（绝不覆盖 pt=29/31 内部格式串 ####）
            if bucket == "bit" and hasattr(sl, "text") and not str(sl.text or "").strip():
                if len(slabels) >= 2:
                    sl.text = (short_text[:10] + (" 开" if idx_s == 1 else " 关")) if short_text else ("ON" if idx_s == 1 else "OFF")
                else:
                    sl.text = short_text[:12] or "BIT"
                if hasattr(sl, "font_size"):
                    sl.font_size = min(int(getattr(sl, "font_size", 14) or 14), 13)
    # 替换该控件内【全部】外部 PLC 符号地址槽（禁止 break 漏改双槽读写控件！）
    rebound = 0
    for slot in getattr(obj, "slots", None) or []:
        if _is_ext_slot(slot):
            slot.address_str = str(tag)
            rebound += 1
    if rebound == 0:
        raise RuntimeError(f"母本 pt={getattr(proto_obj, 'part_type', None)} 未含外部 PLC 槽位")
    return obj


def _find_free_nav_rect(win: Any, win_w: int, win_h: int) -> tuple[int, int, int, int]:
    """在 W10 寻找不与现有控件重叠的跳转按钮矩形（优先右下角，其次右上/左下）。"""
    bw, bh = 188, 44
    margin = 16
    candidates = [
        (win_w - bw - margin, win_h - bh - margin, win_w - margin, win_h - margin),
        (win_w - bw - margin, margin, win_w - margin, margin + bh),
        (margin, win_h - bh - margin, margin + bw, win_h - margin),
    ]
    existing = [
        tuple(getattr(o, "rect", (0, 0, 0, 0)))
        for o in win.all_objects
        if getattr(o, "part_type", None) != 45
    ]
    for cand in candidates:
        cx1, cy1, cx2, cy2 = cand
        if cx1 < 0 or cy1 < 0:
            continue
        hit = False
        for ex in existing:
            if len(ex) == 4 and not (cx2 < ex[0] or cx1 > ex[2] or cy2 < ex[1] or cy1 > ex[3]):
                hit = True
                break
        if not hit:
            return cand
    return candidates[0]


def _synthesize_symbolic_widget(
    bucket: str,
    tag: str,
    rect: list[int],
    driver_id: int,
    dev_name: str,
    short_text: str,
    dtype: str,
    CPartObject: Any,
    Address: Any,
) -> Any:
    """当种子工程的 W10 尚未放置任何该类型外部 PLC 控件母本时，按 EBPro 497 真值符号 reg_type 合成真控件。"""
    dt_up = str(dtype or "").upper()
    if driver_id == 277:
        # CODESYS V3 (277) 实证 reg_type: BOOL=0xC1(193), INT/UINT/WORD=0xC3(195), REAL=0xCA(202), DINT=0xC4(196)
        if bucket == "bit":
            reg_t = 0xC1
        elif "REAL" in dt_up or "FLOAT" in dt_up:
            reg_t = 0xCA
        elif any(k in dt_up for k in ("DINT", "UDINT", "DWORD")):
            reg_t = 0xC4
        else:
            reg_t = 0xC3
    elif driver_id == 445:
        reg_t = 0xC1 if bucket == "bit" else 0xC4
    elif driver_id == 121:
        reg_t = 0xC1 if bucket == "bit" else 0xC4
    elif driver_id == 627:
        reg_t = 0xC1 if bucket == "bit" else 0xC3
    else:
        reg_t = 0xC1 if bucket == "bit" else 0x0B

    addr_obj = Address(device=dev_name, reg_type=reg_t, address=str(tag), data_width=1 if bucket == "bit" else 2)
    r4 = tuple(int(v) for v in rect[:4])
    if bucket == "bit":
        obj = CPartObject.make_bit_switch(
            addr_obj,
            r4,
            style=3,
            off_text=f"{short_text[:10]} 关" if short_text else "OFF",
            on_text=f"{short_text[:10]} 开" if short_text else "ON",
            font_name="Droid Sans Fallback",
            font_size=12,
        )
    else:
        obj = CPartObject.make_numeric_display(
            addr_obj,
            r4,
            data_format=6 if "REAL" in dt_up else 0,
            int_digits=5,
            frac_digits=2 if "REAL" in dt_up else 0,
            font_name="Droid Sans Fallback",
            font_size=14,
        )
    return obj


def main() -> None:
    req = json.loads(sys.stdin.read())
    seed_path = str(req["seed_path"])
    out_path = str(req["out_path"])
    driver_id = int(req["driver_id"])
    brand_label = str(req.get("brand_label") or f"PLC(did={driver_id})")
    pages: list[dict[str, Any]] = list(req["pages"])

    from emtp_toolkit import Address, EmtpDocument
    from emtp_toolkit.objects import CPartObject, rgb

    with _compat_for_driver(driver_id):
        doc = EmtpDocument.load(seed_path)
        ext_port = next((p for p in doc.ports if int(getattr(p, "driver_id", -1)) == driver_id), None)
        ext_dev_name = str(getattr(ext_port, "device_name", "") or "").strip() if ext_port is not None else ""

        src_win = None
        for wid in sorted(doc.windows.keys()):
            if not (10 <= int(wid) < 50):
                continue
            cand = doc.windows[wid]
            if any(_primary_ext_slot(o) is not None for o in cand.all_objects):
                src_win = cand
                break
        if src_win is None and 10 in doc.windows and ext_dev_name:
            src_win = doc.windows[10]
        if src_win is None:
            raise RuntimeError("种子工程业务窗中未找到含外部 PLC 绑定的母本窗口或目标驱动端口")

        bg_proto = next((o for o in src_win.all_objects if getattr(o, "part_type", None) == 45), None)
        # 真实画布尺寸优先取 W10 背景矩形 / 窗口宽高（绝不被头部 1024x768 误导）
        if bg_proto is not None and len(getattr(bg_proto, "rect", ())) == 4:
            win_w = int(bg_proto.rect[2]) - int(bg_proto.rect[0]) + 1
            win_h = int(bg_proto.rect[3]) - int(bg_proto.rect[1]) + 1
        else:
            win_w = int(getattr(src_win, "width", 1024) or 1024)
            win_h = int(getattr(src_win, "height", 600) or 600)

        # 按类型分桶收集全部外部 PLC 控件母本（跨所有业务窗搜集，覆盖 bit / number / string）
        protos: dict[str, list[Any]] = {"bit": [], "number": [], "string": []}
        for wid in sorted(doc.windows.keys()):
            if not (10 <= int(wid) < 50):
                continue
            for o in doc.windows[wid].all_objects:
                sl = _primary_ext_slot(o)
                if sl is None:
                    continue
                if not ext_dev_name:
                    ext_dev_name = str(getattr(sl, "device_name", "") or "").strip()
                pt = getattr(o, "part_type", None)
                if pt in (23, 25, 27):
                    protos["bit"].append(o)
                elif pt in (29, 26, 28):
                    protos["number"].append(o)
                elif pt in (31, 32):
                    protos["string"].append(o)

        if not any(protos.values()) and not ext_dev_name:
            raise RuntimeError("种子工程中未找到任何外部 PLC 控件母本或目标驱动端口")

        created: list[int] = []
        skipped_type_mismatch: list[dict[str, str]] = []
        page_slots = [int(pg["slot_id"]) for pg in pages]
        src_wid = int(getattr(src_win, "slot_index", 10) or 10)

        # 按真实画布尺寸重新计算零重叠工业卡片栅格
        hdr_h = 56 if win_h <= 640 else 68
        cols = 2 if win_w < 1400 else 3
        margin_x = 28
        gap_x = 24
        gap_y = 20
        cell_w = (win_w - margin_x * 2 - gap_x * (cols - 1)) // cols
        lbl_h = 26 if win_h <= 640 else 30
        ctrl_h = 54 if win_h <= 640 else 68
        row_h = lbl_h + ctrl_h + gap_y

        for pg_idx, pg in enumerate(pages):
            slot_id = int(pg["slot_id"])
            title = str(pg["title"])
            specs = list(pg["widgets"])

            new_win = copy.deepcopy(src_win)
            new_win.slot_index = slot_id
            new_win.title = title
            new_win.width = win_w
            new_win.height = win_h
            for lyr in new_win.layers:
                if hasattr(lyr, "guid"):
                    lyr.guid = uuid.uuid4().bytes_le
                if hasattr(lyr, "objects"):
                    lyr.objects.clear()
            if not new_win.layers:
                new_win.ensure_layer("Layer 1")
            target_lyr = new_win.layers[0]
            if bg_proto is not None:
                bg_clone = copy.deepcopy(bg_proto)
                bg_clone.rect = (0, 0, win_w - 1, win_h - 1)
                if getattr(bg_clone, "base", None) is not None:
                    bg_clone.base.rect = (0, 0, win_w - 1, win_h - 1)
                target_lyr.objects.append(bg_clone)

            # 1. 页眉深藏青高对比标题 + 返回/翻页导航键
            hdr_text = f"WeinviewStudio · {brand_label} · W{slot_id} ({title}) [{win_w}x{win_h}]"
            target_lyr.objects.append(
                CPartObject.make_text(
                    hdr_text,
                    (margin_x, 12, win_w - 480 if win_w >= 1400 else win_w - 172, hdr_h - 8),
                    font_name="Droid Sans Fallback",
                    font_size=15 if win_h <= 640 else 18,
                    text_color=rgb(15, 23, 42),
                    align=0,
                    bold=True,
                )
            )
            nav_y1, nav_y2 = 8, hdr_h - 9
            target_lyr.objects.append(
                CPartObject.make_function_key(
                    (win_w - 156, nav_y1, win_w - 12, nav_y2),
                    target_window=src_wid,
                    label=f"返回 W{src_wid}",
                    bg_color=rgb(51, 65, 85),
                    text_color=rgb(255, 255, 255),
                    font_name="Droid Sans Fallback",
                    font_size=13,
                )
            )
            if pg_idx + 1 < len(page_slots):
                nxt_wid = page_slots[pg_idx + 1]
                target_lyr.objects.append(
                    CPartObject.make_function_key(
                        (win_w - 308, nav_y1, win_w - 168, nav_y2),
                        target_window=nxt_wid,
                        label=f"下一页 W{nxt_wid}",
                        bg_color=rgb(37, 99, 235),
                        text_color=rgb(255, 255, 255),
                        font_name="Droid Sans Fallback",
                        font_size=13,
                    )
                )
            if pg_idx > 0:
                prv_wid = page_slots[pg_idx - 1]
                x_off = 460 if (pg_idx + 1 < len(page_slots)) else 308
                target_lyr.objects.append(
                    CPartObject.make_function_key(
                        (win_w - x_off, nav_y1, win_w - x_off + 140, nav_y2),
                        target_window=prv_wid,
                        label=f"上一页 W{prv_wid}",
                        bg_color=rgb(37, 99, 235),
                        text_color=rgb(255, 255, 255),
                        font_name="Droid Sans Fallback",
                        font_size=13,
                    )
                )

            # 2. 按严格类型分桶克隆 PLC 控件 + 旁置可读名称/类型标签（缺该桶母本且为 277/445/121/627 时安全合成真控件）
            placed = 0
            for sp in specs:
                tag = str(sp["tag"])
                bucket = str(sp.get("bucket") or ("bit" if sp.get("is_bit", True) else "number"))
                dtype = str(sp.get("data_type") or bucket.upper())
                proto = _pick_prototype(bucket, tag, driver_id, protos)
                can_synth = (proto is None) and bool(ext_dev_name) and (driver_id in (277, 445, 121, 627)) and (bucket in ("bit", "number"))
                if proto is None and not can_synth:
                    skipped_type_mismatch.append({"tag": tag, "bucket": bucket, "data_type": dtype})
                    continue

                r_i = placed // cols
                c_i = placed % cols
                x1 = margin_x + c_i * (cell_w + gap_x)
                y_lbl = hdr_h + 18 + r_i * row_h
                y_ctrl = y_lbl + lbl_h + 2
                if y_ctrl + ctrl_h >= win_h - 8:
                    break

                s_lbl = _short_label(tag, max_len=28 if cols == 2 else 32)
                # 顶部标签说明条（含可读点名 + 真实数据类型）
                target_lyr.objects.append(
                    CPartObject.make_text(
                        f"{s_lbl}  [{dtype}]",
                        (x1, y_lbl, x1 + cell_w - 1, y_lbl + lbl_h - 1),
                        font_name="Droid Sans Fallback",
                        font_size=12 if win_h <= 640 else 14,
                        text_color=rgb(15, 23, 42),
                        bg_color=rgb(226, 232, 240),
                        align=0,
                        bold=True,
                    )
                )
                ctrl_w = min(220, cell_w - 1) if bucket == "bit" else (cell_w - 1)
                ctrl_rect = [x1, y_ctrl, x1 + ctrl_w, y_ctrl + ctrl_h - 1]
                placed += 1
                if proto is not None:
                    target_lyr.objects.append(
                        _clone_and_rebind(
                            proto,
                            tag,
                            ctrl_rect,
                            placed,
                            short_text=_short_label(tag, max_len=12),
                            bucket=bucket,
                        )
                    )
                else:
                    target_lyr.objects.append(
                        _synthesize_symbolic_widget(
                            bucket,
                            tag,
                            ctrl_rect,
                            driver_id,
                            ext_dev_name,
                            _short_label(tag, max_len=12),
                            dtype,
                            CPartObject,
                            Address,
                        )
                    )

            if placed > 0:
                doc.windows[slot_id] = new_win
                created.append(slot_id)

        # 3. 在源 W10 空白角落放一个跳转至 W20 的入口按钮，让真机操作员能点进新监控页
        nav_added_on_src = False
        if created and src_win.layers:
            nav_rect = _find_free_nav_rect(src_win, win_w, win_h)
            src_win.layers[0].objects.append(
                CPartObject.make_function_key(
                    nav_rect,
                    target_window=created[0],
                    label=f"进入 W{created[0]} 监控页",
                    bg_color=rgb(37, 99, 235),
                    text_color=rgb(255, 255, 255),
                    font_name="Droid Sans Fallback",
                    font_size=14,
                    bold=True,
                )
            )
            nav_added_on_src = True

        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        doc.save(out_path)

    print(
        json.dumps(
            {
                "ok": True,
                "created": created,
                "canvas": [win_w, win_h],
                "nav_added_on_src": nav_added_on_src,
                "skipped_type_mismatch": skipped_type_mismatch,
                "proto_counts": {k: len(v) for k, v in protos.items()},
                "out_path": out_path,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
