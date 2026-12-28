# -*- coding: utf-8 -*-
"""P5-1：一次性只读提取 template_1024x600.cmtp 全部 44 个系统窗口的真实原生对象缓存。"""
from __future__ import annotations

import ast
import json
import re
import subprocess
from pathlib import Path
from typing import Any

from .paths import ROOT, TEMPLATES_DIR, resolve_superebpro_python

TEMPLATE_CMTP = TEMPLATES_DIR / "template_1024x600.cmtp"
SUPEREBPRO_PY = resolve_superebpro_python()
CACHE_PATH = Path(__file__).resolve().parent / "data" / "system_windows_cache.json"
CACHE_1080P_PATH = Path(__file__).resolve().parent / "data" / "system_windows_cache_1920x1080.json"
TEMPLATE_1080P_CMTP = TEMPLATES_DIR / "template_1920x1080.cmtp"

CORE_IDS = set(range(3, 10))
KEYPAD_IDS = set(range(50, 69))
AUTH_STD_IDS = set(range(70, 91))


def _sys_group(wid: int) -> str:
    if wid in CORE_IDS:
        return "core"
    if wid in KEYPAD_IDS:
        return "keypad"
    return "auth_std"


def build_system_windows_cache(
    template_path: Path | None = None,
    cache_path: Path | None = None,
    default_size: tuple[int, int] = (1024, 600),
) -> dict[str, Any]:
    """调用 superebpro 独立环境一次性提取 44 个系统窗口真实原生对象并写入 JSON 缓存。"""
    src_tpl = Path(template_path) if template_path else TEMPLATE_CMTP
    out_cache = Path(cache_path) if cache_path else CACHE_PATH
    dw, dh = int(default_size[0]), int(default_size[1])
    script = f"""
import json
from superebpro.server import ebpro_project_scan

scan = ebpro_project_scan({str(src_tpl)!r})
out = {{}}
for win in scan.get("windows", []):
    wid = int(win["id"])
    if not (3 <= wid <= 9 or 50 <= wid <= 68 or 70 <= wid <= 90):
        continue
    objs = []
    for idx, o in enumerate(win.get("objects") or []):
        rect = o.get("rect") or [0, 0, 0, 0]
        if len(rect) != 4:
            continue
        objs.append({{
            "index": idx,
            "class_name": o.get("class_name"),
            "part_type": o.get("part_type"),
            "rect": [int(v) for v in rect],
            "text": str(o.get("text") or ""),
            "primary_address": str(o.get("primary_address") or ""),
        }})
    sz = win.get("size") or [{dw}, {dh}]
    out[str(wid)] = {{
        "id": wid,
        "title": str(win.get("title") or f"System {{wid}}"),
        "width": int(sz[0]),
        "height": int(sz[1]),
        "object_count": len(objs),
        "objects": objs,
    }}
print(json.dumps(out, ensure_ascii=False))
"""
    proc = subprocess.run(
        [str(SUPEREBPRO_PY), "-"],
        input=script,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"提取系统窗口缓存失败: {(proc.stderr or proc.stdout).strip()[-500:]}")

    raw_map = json.loads(proc.stdout.strip().splitlines()[-1])
    windows: list[dict[str, Any]] = []
    for wid_str in sorted(raw_map.keys(), key=lambda x: int(x)):
        item = raw_map[wid_str]
        wid = int(item["id"])
        item["sys_group"] = _sys_group(wid)
        for _o in item.get("objects") or []:
            _o["primary_address"] = _extract_clean_address(_o.get("primary_address"))
        windows.append(item)

    payload = {
        "source_template": src_tpl.name,
        "resolution": [dw, dh],
        "window_count": len(windows),
        "total_objects": sum(w["object_count"] for w in windows),
        "windows": windows,
    }
    out_cache.parent.mkdir(parents=True, exist_ok=True)
    out_cache.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


_MEMORY_CACHE: dict[int, list[dict[str, Any]]] | None = None
_META_CACHE: dict[int, dict[str, Any]] | None = None
_ADDR_RE = re.compile(r"\b([A-Z]{1,4}-?\d+(?:\.\d+)?)\b")


def _extract_clean_address(raw: Any) -> str:
    """从原始 primary_address（可能是 str(dict)）中提取干净寄存器名，绝不透出 Python dict 字符串。"""
    if not raw:
        return ""
    if isinstance(raw, dict):
        return str(raw.get("address") or "").strip()
    s = str(raw).strip()
    if not s:
        return ""
    if s.startswith("{") and s.endswith("}"):
        try:
            obj = ast.literal_eval(s)
            if isinstance(obj, dict):
                return str(obj.get("address") or "").strip()
        except Exception:
            pass
        m = re.search(r"'address'\s*:\s*'([^']+)'", s)
        if m:
            return m.group(1).strip()
        return ""
    m = _ADDR_RE.search(s)
    return m.group(1) if m else s[:24]


def _ensure_loaded() -> None:
    global _MEMORY_CACHE, _META_CACHE
    if _MEMORY_CACHE is not None and _META_CACHE is not None:
        return
    _MEMORY_CACHE = {}
    _META_CACHE = {}
    if not CACHE_PATH.is_file():
        return
    data = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    for win in data.get("windows") or []:
        w_id = int(win["id"])
        win_w = int(win.get("width") or 320)
        win_h = int(win.get("height") or 240)
        _META_CACHE[w_id] = {
            "id": w_id,
            "title": str(win.get("title") or f"System {w_id}"),
            "width": win_w,
            "height": win_h,
            "sys_group": win.get("sys_group") or _sys_group(w_id),
        }
        converted: list[dict[str, Any]] = []
        for idx, o in enumerate(win.get("objects") or []):
            rect = o.get("rect") or [0, 0, 20, 20]
            if len(rect) != 4 or rect[2] <= rect[0] or rect[3] <= rect[1]:
                continue
            x1, y1, x2, y2 = [int(v) for v in rect]
            bw = max(1, x2 - x1 + 1)
            bh = max(1, y2 - y1 + 1)
            pt = o.get("part_type")
            cls = str(o.get("class_name") or "")
            txt = str(o.get("text") or "").strip()
            addr = _extract_clean_address(o.get("primary_address"))

            # pt=45 为窗口底板背景对象，若与整窗同尺寸则渲染为柔和底框，不遮挡后续控件
            if pt == 45:
                kind = "rectangle"
                props: dict[str, Any] = {
                    "fill_color": "#F8FAFC",
                    "border_color": "#CBD5E1",
                    "corner_radius": 0,
                }
            elif pt == 21 or (txt and not addr and pt not in (23, 25, 26, 29, 30, 31, 32, 33)):
                kind = "text"
                props = {
                    "text": txt,
                    "font_size": min(14, max(9, int(bh * 0.62))),
                    "text_color": "#0F172A",
                }
            elif pt == 33:
                # EBPro 功能键（键盘按键 / Close / Enter / BS / Del）
                kind = "bit_switch"
                props = {
                    "off_text": txt,
                    "on_text": txt,
                    "off_color": "#FFFFFF",
                    "border_color": "#94A3B8",
                    "text_color": "#0F172A",
                    "font_size": min(13, max(10, int(bh * 0.42))),
                    "corner_radius": 4,
                }
            elif pt in (23, 25, 26):
                kind = "bit_switch"
                props = {
                    "off_text": txt,
                    "on_text": txt,
                    "off_color": "#EEF2F7",
                    "border_color": "#94A3B8",
                    "text_color": "#0F172A",
                    "font_size": min(13, max(10, int(bh * 0.42))),
                    "corner_radius": 4,
                }
            elif pt in (29, 30, 31, 32):
                kind = "numeric_display"
                props = {
                    "bg_color": "#FFFFFF",
                    "border_color": "#94A3B8",
                    "text_color": "#005BAC",
                    "font_size": min(13, max(9, int(bh * 0.52))),
                    "sys_preview": True,
                }
            elif pt == 22:
                # 原厂图元/图标覆盖层（如退格箭头、警示图标），用透明占位避免实心灰块遮挡下方按键
                kind = "picture"
                props = {
                    "bg_color": "transparent",
                    "border_color": "transparent",
                    "title": "",
                }
            elif pt == 43:
                # 直接/间接窗口占位框（如 Common Window 弹窗区）
                kind = "rectangle"
                props = {
                    "fill_color": "rgba(0,91,172,0.06)",
                    "border_color": "#93C5FD",
                    "corner_radius": 4,
                }
            elif pt is None and cls == "CDrawObject":
                # 矢量装饰条/边框线（如 Device Response 左侧 4px 警示色条）
                is_stripe = bw <= 8 or bh <= 8
                kind = "rectangle"
                props = {
                    "fill_color": "#005BAC" if is_stripe else "#E2E8F0",
                    "border_color": "transparent" if is_stripe else "#CBD5E1",
                    "corner_radius": 0,
                }
            else:
                kind = "rectangle"
                props = {
                    "fill_color": "#F1F5F9",
                    "border_color": "#CBD5E1",
                    "corner_radius": 2,
                }

            converted.append(
                {
                    "id": f"sys_{w_id}_{idx}",
                    "kind": kind,
                    "rect": [x1, y1, x2, y2],
                    "address": addr,
                    "locked": True,
                    "props": props,
                }
            )
        _MEMORY_CACHE[w_id] = converted


def load_system_window_meta(wid: int) -> dict[str, Any] | None:
    """返回系统窗口在原厂模板中的真实尺寸与标题。"""
    _ensure_loaded()
    assert _META_CACHE is not None
    m = _META_CACHE.get(int(wid))
    return dict(m) if m else None


def load_system_window_widgets(wid: int) -> list[dict[str, Any]]:
    """将缓存中某个系统窗口的原生对象转换为只读 IR widgets[]。"""
    _ensure_loaded()
    assert _MEMORY_CACHE is not None
    return [dict(w) for w in _MEMORY_CACHE.get(int(wid), [])]


def load_system_windows_cache_for_resolution(width: int, height: int) -> dict[str, Any]:
    """P7-G8: 按分辨率路由加载系统窗口缓存（1920×1080 走专属缓存，其余回退 1024×600 缓存）。"""
    target = CACHE_1080P_PATH if (int(width) >= 1920 and int(height) >= 1080 and CACHE_1080P_PATH.is_file()) else CACHE_PATH
    if not target.is_file():
        return {"window_count": 0, "windows": []}
    return json.loads(target.read_text(encoding="utf-8"))


if __name__ == "__main__":
    res = build_system_windows_cache()
    print(f"SAVED: {CACHE_PATH} | windows={res['window_count']} total_objects={res['total_objects']}")
    w53 = next((w for w in res["windows"] if w["id"] == 53), None)
    print(f"Win53 objects={w53['object_count'] if w53 else 0}")
