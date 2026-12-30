# -*- coding: utf-8 -*-
"""P7-3：从 Windows 剪贴板 EBClipboardObject 一键采集真原生 .bin 模板到 WeinviewEbpro/workspace/_templates/。

用法：
  在 EasyBuilder Pro 中选中单个原生控件按 Ctrl+C，然后运行：
    WeinviewEbpro\.venv\Scripts\python.exe studio\tools\capture_native_template.py history_data_display
  支持的缺口模板名：history_data_display | bar_graph | meter | recipe_view（或任意合法模板名）
"""
from __future__ import annotations

import base64
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
WB_ROOT = ROOT / "WeinviewEbpro"
TPL_DIR = WB_ROOT / "workspace" / "_templates"
GAP_TEMPLATES = ("history_data_display", "bar_graph", "meter", "recipe_view")


def _extract_eb_blob_from_clipboard() -> bytes:
    if str(WB_ROOT) not in sys.path:
        sys.path.insert(0, str(WB_ROOT))
    from weinview_ebpro.core.clipboard_engine import (
        EB_CLIPBOARD_FORMAT_NAME,
        capture_custom_clipboard_formats,
    )

    formats = capture_custom_clipboard_formats()
    if not formats:
        raise RuntimeError("Windows 剪贴板中未检测到任何 EBPro 自定义格式，请先在 EasyBuilder Pro 选中单个元件按 Ctrl+C")
    for fmt in formats:
        name = str(fmt.get("name") or "")
        if name == EB_CLIPBOARD_FORMAT_NAME or "EB" in name.upper() or "CLIP" in name.upper():
            raw = fmt.get("bytes")
            if isinstance(raw, (bytes, bytearray)) and len(raw) > 64:
                return bytes(raw)
            b64 = fmt.get("data_b64") or fmt.get("b64")
            if isinstance(b64, str) and b64:
                dec = base64.b64decode(b64)
                if len(dec) > 64:
                    return dec
    # 若仅有一个格式且大于 64 字节，回退取它
    first = formats[0]
    raw = first.get("bytes")
    if isinstance(raw, (bytes, bytearray)) and len(raw) > 64:
        return bytes(raw)
    raise RuntimeError(f"剪贴板未找到有效 EBClipboardObject 数据（检测到格式：{[f.get('name') for f in formats]}）")


def capture_template_from_clipboard(widget_type: str) -> dict[str, Any]:
    clean = re.sub(r"[^a-zA-Z0-9_]", "", str(widget_type or "").strip())
    if not clean:
        raise ValueError("必须指定合法模板名称，如 history_data_display / bar_graph / meter / recipe_view")
    blob = _extract_eb_blob_from_clipboard()
    TPL_DIR.mkdir(parents=True, exist_ok=True)
    dst = TPL_DIR / f"{clean}.bin"
    dst.write_bytes(blob)
    if str(WB_ROOT) not in sys.path:
        sys.path.insert(0, str(WB_ROOT))
    from weinview_ebpro.core.clipboard_engine import parse_eb_clipboard_blob

    meta: dict[str, Any] = {"widget_type": clean, "bytes": len(blob)}
    try:
        info = parse_eb_clipboard_blob(blob)
        meta["object_count"] = info.get("object_count", 0)
        objs = info.get("objects") or []
        if objs:
            o0 = objs[0]
            meta["type_id"] = getattr(o0, "type_id", None)
            meta["parsed_widget_type"] = getattr(o0, "widget_type", None)
    except Exception:
        pass
    (TPL_DIR / f"{clean}_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    ready = sorted(p.stem for p in TPL_DIR.glob("*.bin") if not p.stem.startswith("_"))
    missing = [g for g in GAP_TEMPLATES if g not in ready]
    return {
        "ok": True,
        "saved_path": str(dst),
        "bytes": len(blob),
        "meta": meta,
        "ready_templates": ready,
        "missing_gap_templates": missing,
    }


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    res = capture_template_from_clipboard(sys.argv[1])
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
