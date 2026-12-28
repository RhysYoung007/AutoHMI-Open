# -*- coding: utf-8 -*-
"""Clean-Room `whmi/2` 档案内存 LRU 缓存与原图服务。

设计要点：
  - 零依赖 superebpro-mcp-main；
  - 所有原图 PNG 在内存 LRU（默认最多保留 6 套打开的工程）中秒级响应；
  - 严格防御路径穿越：图片键仅允许 32 位十六进制 GUID 或 `<guid>:<frame_idx>`。
"""
from __future__ import annotations

import hashlib
import re
import threading
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .weintek_codec import (
    PictureLibraryResult,
    container,
    extract_picture_library,
    read_weintek_archive,
)

_SAFE_PIC_KEY_RE = re.compile(r"^[0-9a-fA-F]{32}(?::[0-9]{1,4})?$")
_MAX_CACHED_ARCHIVES = 6


class ArchiveServiceError(Exception):
    """档案服务通用异常（携带建议 HTTP 状态码）。"""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@dataclass
class CachedArchive:
    archive_id: str
    file_name: str
    source_path: str
    loaded_at: float
    payload: dict[str, Any]
    pic_lib: PictureLibraryResult


class ArchiveCacheManager:
    """线程安全的 `whmi/2` 档案 + 原图库 LRU 管理器。"""

    def __init__(self, max_items: int = _MAX_CACHED_ARCHIVES) -> None:
        self._max_items = max(1, int(max_items))
        self._lock = threading.Lock()
        self._items: OrderedDict[str, CachedArchive] = OrderedDict()

    def load_from_path(self, path: str | Path, *, display_name: str | None = None) -> dict[str, Any]:
        p = Path(path)
        if not p.is_file():
            raise ArchiveServiceError(f"工程文件不存在: {p}", status_code=404)
        ext = p.suffix.lower()
        if ext not in (".cmtp", ".emtp"):
            raise ArchiveServiceError(f"不支持的工程后缀: {ext}（仅支持 .cmtp / .emtp）", status_code=400)

        try:
            payload = read_weintek_archive(p)
        except Exception as exc:  # noqa: BLE001
            raise ArchiveServiceError(f"档案解析失败: {exc}", status_code=422) from exc

        pic_lib = PictureLibraryResult()
        try:
            cf = container.unpack_file(p)
            pic_lib = extract_picture_library(cf.stream, cf.info.archive_version)
        except Exception as exc:  # noqa: BLE001
            payload.setdefault("scene", {}).setdefault("warnings", []).append(f"原图服务降级: {exc}")

        archive_id = self._make_archive_id(payload.get("native", {}).get("sha256", ""), p.name)
        entry = CachedArchive(
            archive_id=archive_id,
            file_name=display_name or p.name,
            source_path=str(p),
            loaded_at=time.time(),
            payload=payload,
            pic_lib=pic_lib,
        )
        with self._lock:
            self._items[archive_id] = entry
            self._items.move_to_end(archive_id)
            while len(self._items) > self._max_items:
                self._items.popitem(last=False)

        return self._serialize_state(entry)

    def get_state(self, archive_id: str) -> dict[str, Any]:
        entry = self._get_entry(archive_id)
        return self._serialize_state(entry)

    def get_source_info(self, archive_id: str) -> tuple[Path, str]:
        entry = self._get_entry(archive_id)
        return Path(entry.source_path), entry.file_name

    def get_picture_png(self, archive_id: str, key: str) -> bytes:
        clean_key = (key or "").strip()
        if not _SAFE_PIC_KEY_RE.match(clean_key):
            raise ArchiveServiceError("非法图片键（防路径穿越拦截）", status_code=400)
        entry = self._get_entry(archive_id)
        img = entry.pic_lib.resolve_image(clean_key.lower())
        if img is None or not img.png_bytes:
            raise ArchiveServiceError(f"未找到原图: {clean_key}", status_code=404)
        return img.png_bytes

    def _get_entry(self, archive_id: str) -> CachedArchive:
        aid = (archive_id or "").strip()
        if not re.match(r"^[0-9a-zA-Z_-]{6,64}$", aid):
            raise ArchiveServiceError("非法 archive_id", status_code=400)
        with self._lock:
            entry = self._items.get(aid)
            if entry is None:
                raise ArchiveServiceError(f"档案不存在或已淘汰: {aid}", status_code=404)
            self._items.move_to_end(aid)
            return entry

    @staticmethod
    def _make_archive_id(sha256: str, name: str) -> str:
        if sha256 and len(sha256) >= 12:
            return f"arc_{sha256[:12]}"
        digest = hashlib.sha256(f"{name}:{uuid.uuid4().hex}".encode("utf-8")).hexdigest()[:12]
        return f"arc_{digest}"

    @staticmethod
    def _serialize_state(entry: CachedArchive) -> dict[str, Any]:
        scene = entry.payload.get("scene") or {}
        pic_count = len(entry.pic_lib.raw_images)
        return {
            "ok": True,
            "archive_id": entry.archive_id,
            "file_name": entry.file_name,
            "loaded_at": entry.loaded_at,
            "format": entry.payload.get("format", "whmi/2"),
            "native": entry.payload.get("native", {}),
            "picture_count": pic_count,
            "picture_url_prefix": f"/api/archive/{entry.archive_id}/picture/",
            "scene": scene,
        }


ARCHIVE_CACHE = ArchiveCacheManager()
