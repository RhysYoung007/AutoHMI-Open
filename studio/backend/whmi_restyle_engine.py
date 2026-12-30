# -*- coding: utf-8 -*-
"""存量威纶通工程结构级无损换肤引擎（纯原子可组合接口，零业务坐标硬编码）。

提供 6 个正交原子操作，供上层编排器或外部 Agent 按需组合使用：
  1. `find_unused_local_registers`     — 扫描全工程控件与宏，分配空闲 Local HMI LW/LB 寄存器号段；
  2. `replace_picture_group_states`    — 按图组+状态原位替换 Section 6 位图（内置 1x1 占位 BMP 防误改红线）；
  3. `inject_window_backdrop`          — 向任意窗口注入指定矩形底图（支持母版安全中区与装饰图元无损下沉）；
  4. `apply_widget_skins`              — 批量给无图控件/内置系统库控件绑定自定义多态皮肤（强制 state_count 对齐）；
  5. `inject_frame_sequence_animation` — 注入 N 帧序列图组 + 只读 WordLamp(pt=24) + Local HMI 周期宏动画；
  6. `apply_cjk_label_fonts`           — 统一修正 sec11 标签库字体（根治 use_label_lib 仿宋）与端口/报警内嵌字体。

所有函数均在内存 `EmtpDocument` 上操作，绝不修改原件路径，也不接触任何外部 PLC 地址绑定。
"""
from __future__ import annotations

import io
import re
import struct
from pathlib import Path
from typing import Any, Sequence

from PIL import Image

from .plugins.weintek_ebpro import validate_macro_syntax_guard

_LOCAL_MACRO_REG_RE = re.compile(
    r'"Local\s+HMI"\s*,\s*(LW|LB)\s*,\s*(\d+)',
    re.IGNORECASE,
)
_LOCAL_ADDR_NUM_RE = re.compile(r"^(LW|LB)-?(\d+)$", re.IGNORECASE)


def _norm_guid_hex(guid: bytes | bytearray | str) -> str:
    if isinstance(guid, (bytes, bytearray)):
        return bytes(guid).hex().lower()
    return str(guid).strip().replace("-", "").lower()


def _read_image_bytes(src: bytes | bytearray | str | Path) -> bytes:
    if isinstance(src, (bytes, bytearray)):
        raw = bytes(src)
    else:
        raw = Path(src).read_bytes()
    if not raw:
        raise ValueError("图片字节流不能为空")
    return raw


def _is_1x1_image(raw: bytes | None) -> bool:
    if not raw or len(raw) < 12:
        return False
    try:
        with Image.open(io.BytesIO(raw)) as im:
            return im.size == (1, 1)
    except Exception:
        return False


def _has_active_binding(obj: Any) -> bool:
    """检查对象是否携带有效的 PLC/HMI 读写绑定槽（防止无意下沉带绑定控件）。"""
    for sl in getattr(obj, "slots", None) or ():
        dev = str(getattr(sl, "device_name", "") or "").strip()
        addr = str(getattr(sl, "address_str", "") or "").strip()
        if dev and addr and addr != "0":
            return True
    return False


def style_part_labels(
    obj: Any,
    *,
    font: str | None = None,
    size: int | None = None,
    color: int | None = None,
    state_colors: Sequence[int] | None = None,
    bold: bool | None = None,
    align: int | None = None,
    text_override: str | None = None,
    strip_text: bool = False,
) -> int:
    """安全调整 CPartObject.base.state_labels 外观属性（绝不触碰 use_label_lib 与 PLC slots）。"""
    base = getattr(obj, "base", None)
    labels = getattr(base, "state_labels", None) if base is not None else None
    if not labels:
        return 0
    touched = 0
    for idx, lb in enumerate(labels):
        if font:
            lb.font_name = font
        if size is not None:
            lb.font_size = int(size)
        if state_colors is not None and idx < len(state_colors):
            lb.text_color = int(state_colors[idx])
        elif color is not None:
            lb.text_color = int(color)
        if bold is not None:
            cur = int(getattr(lb, "style_flags", 0) or 0)
            lb.style_flags = (cur | 1) if bold else (cur & ~1)
        if align is not None:
            lb.align = int(align)
        if text_override is not None:
            lb.text = text_override
        elif strip_text and isinstance(getattr(lb, "text", None), str):
            lb.text = lb.text.strip()
        touched += 1
    return touched


# ---------------------------------------------------------------------------
# 原子能力 1：全工程空闲 Local HMI 寄存器探测器
# ---------------------------------------------------------------------------

def find_unused_local_registers(
    doc: Any,
    *,
    area: str = "LW",
    start: int = 500,
    count: int = 1,
    max_addr: int = 8999,
) -> list[str]:
    """扫描全工程控件 slots 与已有宏源码，返回 `count` 个连续未占用的 Local HMI 寄存器（避开 >=9000 系统区）。"""
    area_u = str(area or "LW").strip().upper()
    if area_u not in ("LW", "LB"):
        raise ValueError(f"仅支持扫描 Local HMI LW/LB，收到: {area!r}")
    if count <= 0:
        raise ValueError("count 必须 >= 1")
    if start < 0 or start > max_addr:
        raise ValueError(f"start={start} 超出合法用户区 0..{max_addr}")

    used: set[int] = set()

    target_reg_code = 8 if area_u == "LW" else 0

    def _record_local_slot(dev_name: str, reg_code: Any, addr_str: Any) -> None:
        dev = str(dev_name or "").strip().lower()
        if dev and dev not in ("local hmi", "local_hmi"):
            return
        astr = str(addr_str or "").strip()
        if not astr:
            return
        m = _LOCAL_ADDR_NUM_RE.fullmatch(astr)
        if m:
            if m.group(1).upper() == area_u:
                used.add(int(m.group(2)))
            return
        if astr.isdigit() and int(reg_code if reg_code is not None else -1) == target_reg_code:
            # 排除未绑定空槽（dev 为空且地址 "0"）
            if dev or astr != "0":
                used.add(int(astr))

    # 1) 扫描全部窗口控件的 address slots 与 wtk_*_addr
    for win in (getattr(doc, "windows", None) or {}).values():
        for lyr in getattr(win, "layers", None) or ():
            for obj in getattr(lyr, "objects", None) or ():
                for sl in getattr(obj, "slots", None) or ():
                    _record_local_slot(
                        getattr(sl, "device_name", ""),
                        getattr(sl, "reg_type", None),
                        getattr(sl, "address_str", ""),
                    )
                for wtk_attr in ("wtk_monitor_addr", "wtk_ref_addr", "wtk_alarm_addr", "wtk_vis_addr"):
                    wa = getattr(obj, wtk_attr, None)
                    if wa is not None:
                        _record_local_slot(
                            getattr(wa, "plc_name", ""),
                            getattr(wa, "reg_code", None),
                            getattr(wa, "address", ""),
                        )

    # 2) 扫描全部已有宏指令中引用的 Local HMI LW/LB
    for m_obj in getattr(doc, "macros", None) or ():
        src = str(
            getattr(m_obj, "source", None)
            or getattr(m_obj, "code", None)
            or getattr(m_obj, "body", None)
            or ""
        )
        for m in _LOCAL_MACRO_REG_RE.finditer(src):
            if m.group(1).upper() == area_u:
                used.add(int(m.group(2)))

    # 3) 分配连续空闲号段
    run: list[int] = []
    for addr_i in range(start, max_addr + 1):
        if addr_i in used:
            run.clear()
            continue
        run.append(addr_i)
        if len(run) == count:
            return [f"{area_u}-{idx}" for idx in run]

    raise RuntimeError(f"在 {area_u}-{start}..{max_addr} 内未找到 {count} 个连续空闲寄存器")


# ---------------------------------------------------------------------------
# 原子能力 2：Section 6 图组按态原位替换（内置 1x1 占位 BMP 硬拦截）
# ---------------------------------------------------------------------------

def replace_picture_group_states(
    doc: Any,
    group_guid: bytes | str,
    state_sources: Sequence[bytes | bytearray | str | Path | None],
    *,
    protected_guids: set[str] | None = None,
    protect_1x1_placeholder: bool = True,
    disable_color_key: bool = True,
) -> dict[str, Any]:
    """按 Section 7 图组 GUID 与状态序号原位替换 Section 6 图片字节。

    - `state_sources[i] is None` 表示跳过该状态原样保留；
    - 内置双重红线拦截：显式 `protected_guids` 与自动探测的 `1×1` 占位 BMP 绝不允许被实体大图覆写。
    """
    target_hex = _norm_guid_hex(group_guid)
    prot_set = {_norm_guid_hex(g) for g in (protected_guids or set())}

    grp = None
    for g in doc.picture_lib.groups:
        if _norm_guid_hex(g.group_guid) == target_hex:
            grp = g
            break
    if grp is None:
        raise KeyError(f"未在 picture_lib 中找到图组: {target_hex}")

    states = list(getattr(grp, "bitmap_states", None) or ())
    if len(states) != len(state_sources):
        raise ValueError(
            f"图组 {target_hex} 状态数不匹配: 原图组 {len(states)} 态 vs 传入 {len(state_sources)} 态"
        )

    slot_by_guid = {
        _norm_guid_hex(s.storage_guid): s
        for s in doc.raw_images.slots
        if s is not None
    }

    replaced: list[str] = []
    skipped: list[str] = []
    for si, src in enumerate(state_sources):
        st = states[si]
        sg_hex = _norm_guid_hex(st.storage_guid)
        if src is None:
            skipped.append(sg_hex)
            continue
        if sg_hex in prot_set:
            raise ValueError(f"PROTECTED_GUID_BLOCKED: 禁止覆盖受保护图片 {sg_hex}")
        slot = slot_by_guid.get(sg_hex)
        if slot is None:
            raise KeyError(f"未在 raw_images 中找到 storage_guid={sg_hex}")
        if protect_1x1_placeholder and _is_1x1_image(slot.raw_bytes):
            raise ValueError(f"PROTECTED_1X1_PLACEHOLDER: 禁止将 1x1 占位隐藏图 {sg_hex} 替换为实体图")
        new_bytes = _read_image_bytes(src)
        # 校验新图可由 Pillow 正常解码
        with Image.open(io.BytesIO(new_bytes)) as im_chk:
            im_chk.verify()
        slot.raw_bytes = new_bytes
        if disable_color_key:
            st.transparent_enable = 0
        replaced.append(sg_hex)

    return {
        "group_guid": target_hex,
        "replaced_count": len(replaced),
        "replaced_guids": replaced,
        "skipped_guids": skipped,
    }


# ---------------------------------------------------------------------------
# 原子能力 3：窗口底图注入（支持母版安全中区与装饰图元无损下沉）
# ---------------------------------------------------------------------------

def inject_window_backdrop(
    doc: Any,
    window_id: int,
    image_source: bytes | bytearray | str | Path,
    *,
    rect: tuple[int, int, int, int],
    group_name: str = "",
    sink_object_indices: Sequence[int] = (),
    rebind_existing_index: int | None = None,
    ui_font: str = "Droid Sans Fallback",
    insert_index: int | None = None,
    allow_sink_bound: bool = False,
) -> dict[str, Any]:
    """向指定窗口注入或重绑自定义底图 `pt=22`（坐标完全由调用方传入，支持母版安全中区）。

    - 若指定 `rebind_existing_index`：直接调整既有 `pt=22` 对象的 `rect` 并重绑新底图，不增加控件数；
    - 若指定 `sink_object_indices`：将指定的纯装饰对象（如旧灰色 `CDrawObject` 线框）无损下沉至底图后方，
      保留对象不删除，同时默认拒绝下沉任何带 PLC/HMI 绑定的控件。
    """
    from emtp_toolkit.objects import CPartObject

    if window_id not in doc.windows:
        raise KeyError(f"窗口不存在: {window_id}")
    win = doc.windows[window_id]
    if not getattr(win, "layers", None):
        raise ValueError(f"窗口 {window_id} 缺少有效图层")
    objs = win.layers[0].objects

    raw_bytes = _read_image_bytes(image_source)
    entry = doc.import_picture_group([raw_bytes], group_name=group_name or f"restyle_bg_w{window_id}")
    guid = entry.group_guid
    rect_t = tuple(int(v) for v in rect)
    if len(rect_t) != 4 or rect_t[2] <= rect_t[0] or rect_t[3] <= rect_t[1]:
        raise ValueError(f"非法底图矩形 rect={rect}")

    sink_set = sorted({int(i) for i in sink_object_indices})
    for idx in sink_set:
        if idx < 0 or idx >= len(objs):
            raise IndexError(f"sink_object_indices 越界: {idx} (len={len(objs)})")
        if idx == 0 and getattr(objs[0], "part_type", None) == 45:
            raise ValueError("禁止下沉 pt=45 窗口背景对象")
        if not allow_sink_bound and _has_active_binding(objs[idx]):
            raise ValueError(f"CANNOT_SINK_BOUND_WIDGET: 窗口 {window_id} 对象 [{idx}] 含有活动绑定，禁止下沉")

    if rebind_existing_index is not None:
        if rebind_existing_index < 0 or rebind_existing_index >= len(objs):
            raise IndexError(f"rebind_existing_index 越界: {rebind_existing_index}")
        bg_obj = objs[rebind_existing_index]
        if getattr(bg_obj, "part_type", None) != 22:
            raise ValueError(f"rebind_existing_index={rebind_existing_index} 不是 pt=22 图片控件")
        bg_obj.base.rect = rect_t
        bg_obj.bind_picture_group(guid, custom=True, state_count=1)
        style_part_labels(bg_obj, font=ui_font)
        if sink_set:
            sunk = [objs[i] for i in sink_set if i != rebind_existing_index]
            keep_head = [objs[0]] if (objs and getattr(objs[0], "part_type", None) == 45 and 0 != rebind_existing_index) else []
            skip_ids = set(sink_set) | {rebind_existing_index} | ({0} if keep_head else set())
            rest = [o for i, o in enumerate(objs) if i not in skip_ids]
            win.layers[0].objects = keep_head + sunk + [bg_obj] + rest
        mode = "rebound"
    else:
        bg_obj = CPartObject.make_picture(rect_t, guid)
        style_part_labels(bg_obj, font=ui_font)
        if sink_set:
            keep_head = [objs[0]] if (objs and getattr(objs[0], "part_type", None) == 45) else []
            sunk = [objs[i] for i in sink_set]
            skip_ids = set(sink_set) | ({0} if keep_head else set())
            rest = [o for i, o in enumerate(objs) if i not in skip_ids]
            win.layers[0].objects = keep_head + sunk + [bg_obj] + rest
        else:
            pos = insert_index if insert_index is not None else (1 if (objs and getattr(objs[0], "part_type", None) == 45) else 0)
            pos = max(0, min(len(objs), int(pos)))
            objs.insert(pos, bg_obj)
        mode = "inserted"

    return {
        "window_id": window_id,
        "mode": mode,
        "rect": rect_t,
        "group_guid": _norm_guid_hex(guid),
        "sunk_count": len(sink_set),
        "object_count": len(win.layers[0].objects),
    }


# ---------------------------------------------------------------------------
# 原子能力 4：无图/内置系统库控件多态换肤（强制 state_count 校验）
# ---------------------------------------------------------------------------

def apply_widget_skins(
    doc: Any,
    window_id: int,
    bindings: Sequence[dict[str, Any]],
    *,
    strict_state_count: bool = True,
) -> dict[str, Any]:
    """批量将窗口内指定控件重绑为自定义多态 PNG 皮肤，并可选调整文字样式与 `sub_modes`。

    每条 binding 字典字段：
      - ``object_indices``: 目标控件索引列表（必填）
      - ``image_sources`` 或 ``group_guid``: 皮肤图片序列或已导入图组 GUID（可选，仅调文字时可省略）
      - ``state_count``: 期望状态数（默认按图片数或控件原生 `base.state_count`；开启 `strict_state_count` 时强制匹配原生状态数）
      - ``group_name``: 新导入图组名（可选）
      - ``label_style``: 传给 `style_part_labels()` 的关键字字典（可选）
      - ``sub_modes``: 如需修正 `pt=22` 图标状态索引可传入 3 元组（可选）
    """
    if window_id not in doc.windows:
        raise KeyError(f"窗口不存在: {window_id}")
    objs = doc.windows[window_id].layers[0].objects

    updated = 0
    imported_groups: list[str] = []

    for rule in bindings:
        indices = [int(i) for i in (rule.get("object_indices") or ())]
        if not indices:
            continue

        guid_bytes: bytes | None = None
        img_sources = rule.get("image_sources")
        if img_sources is not None:
            raws = [_read_image_bytes(s) for s in img_sources]
            entry = doc.import_picture_group(raws, group_name=str(rule.get("group_name") or f"restyle_skin_w{window_id}"))
            guid_bytes = entry.group_guid
            imported_groups.append(_norm_guid_hex(guid_bytes))
            skin_states = len(raws)
        elif rule.get("group_guid") is not None:
            g = rule["group_guid"]
            guid_bytes = bytes.fromhex(_norm_guid_hex(g)) if isinstance(g, str) else bytes(g)
            skin_states = rule.get("state_count")
        else:
            skin_states = None

        req_sc = rule.get("state_count")
        lbl_style = rule.get("label_style")
        sub_modes = rule.get("sub_modes")

        for idx in indices:
            if idx < 0 or idx >= len(objs):
                raise IndexError(f"窗口 {window_id} 控件索引越界: {idx} (len={len(objs)})")
            obj = objs[idx]
            if guid_bytes is not None:
                native_sc = int(getattr(getattr(obj, "base", None), "state_count", 1) or 1)
                eff_sc = int(req_sc if req_sc is not None else (skin_states if skin_states is not None else native_sc))
                if strict_state_count and eff_sc != native_sc:
                    raise ValueError(
                        f"STATE_COUNT_MISMATCH: W{window_id}[{idx}] 原生 state_count={native_sc}，禁止绑定 {eff_sc} 态皮肤"
                    )
                obj.bind_picture_group(guid_bytes, custom=True, state_count=eff_sc)
            if sub_modes is not None:
                obj.sub_modes = tuple(int(v) for v in sub_modes)
            if isinstance(lbl_style, dict) and lbl_style:
                style_part_labels(obj, **lbl_style)
            updated += 1

    return {
        "window_id": window_id,
        "updated_widgets": updated,
        "imported_groups": imported_groups,
    }


# ---------------------------------------------------------------------------
# 原子能力 5：空闲 LW + 周期宏 + 多帧 WordLamp 序列动画注入
# ---------------------------------------------------------------------------

def build_cycle_anim_macro_source(lw_index: int, frame_count: int) -> str:
    """生成 100% 符合 EBPro Macro C 语法的紧凑序列帧循环宏（零 else if / 零 step / 零顶层 return）。"""
    if frame_count < 2:
        raise ValueError("序列帧数 frame_count 必须 >= 2")
    if lw_index < 0 or lw_index > 8999:
        raise ValueError(f"动画寄存器索引 LW-{lw_index} 必须位于用户区 0..8999")
    return (
        "macro_command main()\n"
        "short idx = 0\n"
        f'GetData(idx, "Local HMI", LW, {lw_index}, 1)\n'
        "idx = idx + 1\n"
        f"if idx >= {frame_count} then\n"
        "    idx = 0\n"
        "end if\n"
        f'SetData(idx, "Local HMI", LW, {lw_index}, 1)\n'
        "end macro_command\n"
    )


def inject_frame_sequence_animation(
    doc: Any,
    window_id: int,
    frame_sources: Sequence[bytes | bytearray | str | Path],
    *,
    rect: tuple[int, int, int, int],
    lw_address: str | None = None,
    lw_search_start: int = 500,
    period_ms: int = 220,
    macro_name: str = "restyle_anim_tick",
    macro_id: int | None = None,
    group_name: str = "",
    ui_font: str = "Droid Sans Fallback",
    insert_index: int | None = None,
) -> dict[str, Any]:
    """向指定窗口注入多帧序列图组 + 只读 WordLamp(pt=24) + Local HMI 周期宏（适配不支持 JS 0x68 的机型）。"""
    from emtp_toolkit.objects import CPartObject

    if window_id not in doc.windows:
        raise KeyError(f"窗口不存在: {window_id}")
    frame_count = len(frame_sources)
    if frame_count < 2:
        raise ValueError("序列动画至少需要 2 帧图片")
    rect_t = tuple(int(v) for v in rect)
    if len(rect_t) != 4 or rect_t[2] <= rect_t[0] or rect_t[3] <= rect_t[1]:
        raise ValueError(f"非法动画矩形 rect={rect}")

    if lw_address is None:
        resolved_addr = find_unused_local_registers(doc, area="LW", start=lw_search_start, count=1)[0]
    else:
        m = _LOCAL_ADDR_NUM_RE.fullmatch(str(lw_address).strip())
        if not m or m.group(1).upper() != "LW":
            raise ValueError(f"序列动画仅允许绑定 Local HMI LW 寄存器，收到: {lw_address!r}")
        resolved_addr = f"LW-{int(m.group(2))}"

    lw_num = int(resolved_addr.split("-", 1)[1])
    code = build_cycle_anim_macro_source(lw_num, frame_count)
    syntax_errors = validate_macro_syntax_guard(macro_name, code)
    if syntax_errors:
        raise ValueError(f"动画宏语法红线校验失败: {syntax_errors}")

    raw_frames = [_read_image_bytes(fp) for fp in frame_sources]
    entry = doc.import_picture_group(raw_frames, group_name=group_name or f"restyle_anim_w{window_id}")

    wl = CPartObject.make_word_lamp(
        resolved_addr,
        rect_t,
        state_texts=[""] * frame_count,
        font_name=ui_font,
        font_size=12,
    )
    wl.lamp_bit_packed = 0
    wl.bind_picture_group(entry.group_guid, custom=True, state_count=frame_count)
    style_part_labels(wl, font=ui_font)

    objs = doc.windows[window_id].layers[0].objects
    pos = insert_index if insert_index is not None else (1 if (objs and getattr(objs[0], "part_type", None) == 45) else 0)
    pos = max(0, min(len(objs), int(pos)))
    objs.insert(pos, wl)

    macro = doc.add_macro(
        macro_name,
        code,
        macro_id=macro_id,
        periodic=True,
        period_ms=int(period_ms),
        run_on_init=False,
    )

    return {
        "window_id": window_id,
        "rect": rect_t,
        "lw_address": resolved_addr,
        "frame_count": frame_count,
        "group_guid": _norm_guid_hex(entry.group_guid),
        "macro_name": macro_name,
        "macro_id": getattr(macro, "macro_id", macro_id),
        "period_ms": int(period_ms),
    }


# ---------------------------------------------------------------------------
# 原子能力 6：全局 sec11 标签库 / 端口 / 报警控件 CJK 安全字体修正
# ---------------------------------------------------------------------------

def apply_cjk_label_fonts(
    doc: Any,
    font_name: str = "Droid Sans Fallback",
    *,
    fix_sec11: bool = True,
    fix_ports: bool = True,
    fix_events: bool = True,
    fix_pt38_raw_alarm: bool = True,
    pt38_header_rgb: tuple[int, int, int] | None = None,
) -> dict[str, int]:
    """统一修正 sec11 全部语种字体（解决 use_label_lib 仿宋/Arial 顽疾）、端口与报警控件内嵌字体。"""
    stats = {"sec11_slots": 0, "ports": 0, "eventlogs": 0, "pt38_patched": 0}

    if fix_sec11 and hasattr(doc, "sec11") and getattr(doc.sec11, "fonts_primary", None):
        n_slots = len(doc.sec11.fonts_primary)
        doc.sec11.fonts_primary = [font_name] * n_slots
        stats["sec11_slots"] = n_slots

    if fix_ports:
        for port in getattr(doc, "ports", None) or ():
            cur = str(getattr(port, "font_or_desc_800", "") or "").strip().lower()
            if cur in ("arial", "仿宋", "simsun", "宋体"):
                port.font_or_desc_800 = font_name
                stats["ports"] += 1

    if fix_events:
        for ev in getattr(doc, "eventlogs", None) or ():
            ev.font_name = font_name
            stats["eventlogs"] += 1

    if fix_pt38_raw_alarm:
        fb = font_name.encode("ascii", errors="ignore") or b"Droid Sans Fallback"
        for win in (getattr(doc, "windows", None) or {}).values():
            for lyr in getattr(win, "layers", None) or ():
                for obj in getattr(lyr, "objects", None) or ():
                    if getattr(obj, "part_type", None) != 38:
                        continue
                    tp = getattr(obj, "type_params", None)
                    if not isinstance(tp, dict) or "raw_alarm" not in tp:
                        continue
                    ra = bytes(tp["raw_alarm"])
                    changed = False
                    if b"\x05\x00Arial" in ra:
                        ra = ra.replace(b"\x05\x00Arial", struct.pack("<H", len(fb)) + fb, 1)
                        changed = True
                    if pt38_header_rgb is not None and len(ra) >= 16 and ra[13:16] == b"\xc8\xc8\xc8":
                        r, g, b = [int(v) & 0xFF for v in pt38_header_rgb]
                        ra = ra[:13] + bytes([r, g, b]) + ra[16:]
                        changed = True
                    if changed:
                        tp["raw_alarm"] = ra
                        tp["alarm_font"] = font_name
                        stats["pt38_patched"] += 1

    return stats


__all__ = [
    "apply_cjk_label_fonts",
    "apply_widget_skins",
    "build_cycle_anim_macro_source",
    "find_unused_local_registers",
    "inject_frame_sequence_animation",
    "inject_window_backdrop",
    "replace_picture_group_states",
    "style_part_labels",
]
