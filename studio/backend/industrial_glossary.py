# -*- coding: utf-8 -*-
"""P7G15-3：离线工控专业缩写多语言词典引擎（ISA-101 / IEC 60417）。

策略：
  1. 保护格式占位符（%d, %f, {0}, LW-100 等）不被拆解破坏；
  2. 精确词条匹配（含同义词）；
  3. 最长匹配优先的贪心复合词切分（如「主轴启动」→ SPDL START、「烘箱温度设定」→ OVEN TEMP SV）；
  4. 根据按钮像素宽度 / max_chars 自动在 en_abbr 与 en_full 间择优并输出超长预警。
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

GLOSSARY_PATH = Path(__file__).resolve().parent / "data" / "industrial_glossary.json"
_PLACEHOLDER_RE = re.compile(r"(%[+\-#0 ]*\d*(?:\.\d+)?[diuoxXfFeEgGsSc]|\{\d+\}|[LR][WB]\-?\d+)")


@lru_cache(maxsize=1)
def load_industrial_glossary() -> list[dict[str, Any]]:
    data = json.loads(GLOSSARY_PATH.read_text(encoding="utf-8"))
    return list(data.get("terms") or [])


@lru_cache(maxsize=1)
def _build_index() -> tuple[dict[str, dict[str, Any]], list[str]]:
    idx: dict[str, dict[str, Any]] = {}
    for t in load_industrial_glossary():
        zh = str(t.get("zh_CN") or "").strip()
        if zh:
            idx[zh] = t
        for syn in t.get("synonyms") or []:
            s = str(syn).strip()
            if s and s not in idx:
                idx[s] = t
    keys_sorted = sorted(idx.keys(), key=len, reverse=True)
    return idx, keys_sorted


def _translate_plain_segment(seg: str, *, max_chars: int = 12, prefer_abbr: bool = True) -> dict[str, Any]:
    s = seg.strip()
    if not s:
        return {"zh_CN": "", "en_US": "", "en_abbr": "", "en_full": "", "ko_KR": "", "ja_JP": "", "matched": "empty", "tokens": []}
    idx, keys_sorted = _build_index()
    if s in idx:
        t = idx[s]
        abbr = str(t["en_abbr"])
        full = str(t["en_full"])
        chosen = abbr if (prefer_abbr or len(full) > max_chars) else full
        return {
            "zh_CN": s,
            "en_US": chosen,
            "en_abbr": abbr,
            "en_full": full,
            "ko_KR": str(t["ko_KR"]),
            "ja_JP": str(t["ja_JP"]),
            "matched": "exact",
            "tokens": [s],
        }

    # 贪心最长词切分
    pos = 0
    en_abbr_parts: list[str] = []
    en_full_parts: list[str] = []
    ko_parts: list[str] = []
    ja_parts: list[str] = []
    tokens: list[str] = []
    unmatched = 0
    while pos < len(s):
        hit_key = None
        for k in keys_sorted:
            if s.startswith(k, pos):
                hit_key = k
                break
        if hit_key is not None:
            t = idx[hit_key]
            tokens.append(hit_key)
            en_abbr_parts.append(str(t["en_abbr"]))
            en_full_parts.append(str(t["en_full"]))
            ko_parts.append(str(t["ko_KR"]))
            ja_parts.append(str(t["ja_JP"]))
            pos += len(hit_key)
        else:
            ch = s[pos]
            if not ch.isspace():
                en_abbr_parts.append(ch)
                en_full_parts.append(ch)
                ko_parts.append(ch)
                ja_parts.append(ch)
                unmatched += 1
            pos += 1

    abbr = " ".join(p for p in en_abbr_parts if p).strip()
    full = " ".join(p for p in en_full_parts if p).strip()
    chosen = abbr if (prefer_abbr or len(full) > max_chars) else full
    return {
        "zh_CN": s,
        "en_US": chosen,
        "en_abbr": abbr,
        "en_full": full,
        "ko_KR": "".join(ko_parts),
        "ja_JP": "".join(ja_parts),
        "matched": "compound" if unmatched == 0 else "partial",
        "tokens": tokens,
    }


def translate_term(
    text: str,
    *,
    max_chars: int = 12,
    button_width_px: int | None = None,
    prefer_abbr: bool = True,
) -> dict[str, Any]:
    """将单条中文工控文案翻译为 4 语种紧凑缩写并检测超长。"""
    if button_width_px is not None and button_width_px > 0:
        max_chars = max(4, min(max_chars, int((button_width_px - 16) / 9)))

    raw = str(text or "")
    parts = _PLACEHOLDER_RE.split(raw)
    en_abbr_out, en_full_out, ko_out, ja_out = [], [], [], []
    modes = []
    tokens: list[str] = []
    for i, part in enumerate(parts):
        if i % 2 == 1:
            # 占位符原样保护
            en_abbr_out.append(part)
            en_full_out.append(part)
            ko_out.append(part)
            ja_out.append(part)
        elif part:
            res = _translate_plain_segment(part, max_chars=max_chars, prefer_abbr=prefer_abbr)
            en_abbr_out.append(res["en_abbr"])
            en_full_out.append(res["en_full"])
            ko_out.append(res["ko_KR"])
            ja_out.append(res["ja_JP"])
            modes.append(res["matched"])
            tokens.extend(res["tokens"])

    en_abbr = re.sub(r"\s+", " ", " ".join(p for p in en_abbr_out if p)).strip()
    en_full = re.sub(r"\s+", " ", " ".join(p for p in en_full_out if p)).strip()
    en_us = en_abbr if (prefer_abbr or len(en_full) > max_chars) else en_full
    overflow = len(en_us) > max_chars
    return {
        "zh_CN": raw,
        "en_US": en_us,
        "en_abbr": en_abbr,
        "en_full": en_full,
        "ko_KR": "".join(ko_out).strip(),
        "ja_JP": "".join(ja_out).strip(),
        "matched": modes[0] if len(modes) == 1 else ("compound" if modes else "empty"),
        "tokens": tokens,
        "max_chars": max_chars,
        "overflow_warning": overflow,
    }


def batch_auto_translate(
    items: list[str | dict[str, Any]],
    *,
    max_chars: int = 12,
    button_width_px: int | None = None,
    prefer_abbr: bool = True,
) -> dict[str, Any]:
    """批量翻译文字库条目或中文字符串列表。"""
    results: list[dict[str, Any]] = []
    overflow_count = 0
    for it in items:
        if isinstance(it, str):
            r = translate_term(it, max_chars=max_chars, button_width_px=button_width_px, prefer_abbr=prefer_abbr)
            results.append(r)
        else:
            zh = str(it.get("zh_CN") or it.get("text") or "")
            bw = it.get("button_width_px", button_width_px)
            mc = int(it.get("max_chars") or max_chars)
            r = translate_term(zh, max_chars=mc, button_width_px=bw, prefer_abbr=prefer_abbr)
            r["key"] = str(it.get("key") or it.get("name") or "")
            results.append(r)
        if r["overflow_warning"]:
            overflow_count += 1
    return {
        "ok": True,
        "glossary_size": len(load_industrial_glossary()),
        "count": len(results),
        "overflow_count": overflow_count,
        "items": results,
    }
