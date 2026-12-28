# -*- coding: utf-8 -*-
"""4C 换尺寸算法（auto_reflow 自动重排 vs keep_origin 保持原位 + audit）。"""
from __future__ import annotations

import copy
from typing import Any

from .ir_schema import CONTAINER_KINDS, INTERACTIVE_KINDS, compute_anchor, normalize_ir


def _clamp_int(val: float, lo: int, hi: int) -> int:
    return max(lo, min(hi, int(round(val))))


def _overlaps(a: list[int], b: list[int]) -> bool:
    return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]


def resize_preview(raw_ir: dict[str, Any], target_resolution: dict[str, Any]) -> dict[str, Any]:
    """按 specs/05 第 3 节实现 4C 换尺寸预览。"""
    src = normalize_ir(raw_ir)
    src_w = int(src["project"]["resolution"]["width"])
    src_h = int(src["project"]["resolution"]["height"])
    dst_w = int(target_resolution["width"])
    dst_h = int(target_resolution["height"])
    if dst_w < 100 or dst_h < 100:
        raise ValueError("目标分辨率非法，宽高需 ≥ 100")

    sx = dst_w / max(1, src_w)
    sy = dst_h / max(1, src_h)
    font_scale = min(sx, sy)

    # 1) keep_origin：不改控件 rect，仅更新 resolution 并检测越界
    keep_origin = copy.deepcopy(src)
    keep_origin["project"]["resolution"] = {"width": dst_w, "height": dst_h}
    keep_oob: list[dict[str, Any]] = []
    for win in keep_origin["windows"]:
        for w in win["widgets"]:
            x1, y1, x2, y2 = w["rect"]
            if x1 < 0 or y1 < 0 or x2 >= dst_w or y2 >= dst_h:
                keep_oob.append(
                    {
                        "window_id": int(win["id"]),
                        "widget_id": str(w["id"]),
                        "rect": w["rect"],
                        "mode": "keep_origin",
                    }
                )

    # 2) auto_reflow：按 anchor 等比映射 + 防误触 44×44 + 字体钳位 [12, 36] + AABB Y 轴推开
    auto_reflow = copy.deepcopy(src)
    auto_reflow["project"]["resolution"] = {"width": dst_w, "height": dst_h}
    clamped_min_touch: list[dict[str, Any]] = []
    resolved_overlaps: list[dict[str, Any]] = []
    auto_oob: list[dict[str, Any]] = []

    for win in auto_reflow["windows"]:
        wid = int(win["id"])
        for w in win["widgets"]:
            a = w["anchor"]
            kind = w["kind"]
            x1 = int(round(a["rx"] * dst_w))
            y1 = int(round(a["ry"] * dst_h))
            bw = max(16, int(round(a["rw"] * dst_w)))
            bh = max(16, int(round(a["rh"] * dst_h)))

            if kind in INTERACTIVE_KINDS:
                min_w = max(44, int(a.get("min_w", 44)))
                min_h = max(44, int(a.get("min_h", 44)))
                if bw < min_w or bh < min_h:
                    clamped_min_touch.append(
                        {
                            "window_id": wid,
                            "widget_id": str(w["id"]),
                            "before": [bw, bh],
                            "after": [max(bw, min_w), max(bh, min_h)],
                        }
                    )
                    bw = max(bw, min_w)
                    bh = max(bh, min_h)

            bw = min(bw, dst_w - 2)
            bh = min(bh, dst_h - 2)
            x1 = _clamp_int(x1, 0, dst_w - bw - 1)
            y1 = _clamp_int(y1, 0, dst_h - bh - 1)
            w["rect"] = [x1, y1, x1 + bw, y1 + bh]

            # 字体缩放钳位到 [12, 36]
            props = w.setdefault("props", {})
            if "font_size" in props and props["font_size"] is not None:
                orig_fs = float(props["font_size"])
                props["font_size"] = _clamp_int(orig_fs * font_scale, 12, 36)

        # AABB 碰撞消解：按 Y 轴顺序顺延推开非容器控件
        non_containers = [w for w in win["widgets"] if w["kind"] not in CONTAINER_KINDS]
        non_containers.sort(key=lambda item: (item["rect"][1], item["rect"][0]))
        gap = 6
        for i in range(len(non_containers)):
            cur = non_containers[i]
            for j in range(i):
                prev = non_containers[j]
                if _overlaps(prev["rect"], cur["rect"]):
                    old_rect = list(cur["rect"])
                    bw = cur["rect"][2] - cur["rect"][0]
                    bh = cur["rect"][3] - cur["rect"][1]
                    new_y1 = prev["rect"][3] + gap
                    if new_y1 + bh < dst_h:
                        cur["rect"] = [cur["rect"][0], new_y1, cur["rect"][0] + bw, new_y1 + bh]
                    else:
                        # 底部空间不足则尝试向右挪开
                        new_x1 = prev["rect"][2] + gap
                        if new_x1 + bw < dst_w:
                            cur["rect"] = [new_x1, cur["rect"][1], new_x1 + bw, cur["rect"][1] + bh]
                        else:
                            cur["rect"] = [
                                _clamp_int(cur["rect"][0], 0, dst_w - bw - 1),
                                _clamp_int(dst_h - bh - 1, 0, dst_h - bh - 1),
                                _clamp_int(cur["rect"][0], 0, dst_w - bw - 1) + bw,
                                dst_h - 1,
                            ]
                    resolved_overlaps.append(
                        {
                            "window_id": wid,
                            "moved": str(cur["id"]),
                            "avoided": str(prev["id"]),
                            "from": old_rect,
                            "to": cur["rect"],
                        }
                    )

        # 刷新锚点并二次核查越界
        for w in win["widgets"]:
            w["anchor"] = compute_anchor(w["rect"], dst_w, dst_h, w["kind"])
            x1, y1, x2, y2 = w["rect"]
            if x1 < 0 or y1 < 0 or x2 >= dst_w or y2 >= dst_h:
                auto_oob.append(
                    {"window_id": wid, "widget_id": str(w["id"]), "rect": w["rect"]}
                )

    return {
        "source_resolution": {"width": src_w, "height": src_h},
        "target_resolution": {"width": dst_w, "height": dst_h},
        "auto_reflow": auto_reflow,
        "keep_origin": keep_origin,
        "audit": {
            "overlaps": resolved_overlaps,
            "out_of_bounds": keep_oob,
            "auto_reflow_out_of_bounds": auto_oob,
            "clamped_min_touch": clamped_min_touch,
        },
    }
