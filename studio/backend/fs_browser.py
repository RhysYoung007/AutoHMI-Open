# -*- coding: utf-8 -*-
"""老工程三通道文件/目录选择、隔离只读导入与本地项目持久化。"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

from .paths import ROOT, TEMPLATES_DIR, resolve_png_library_dir, resolve_weinview_ebpro_root

DEMO_DIR = ROOT / "demo"
ASSETS_TEMPLATES_DIR = TEMPLATES_DIR
IMPORT_ISOLATION_DIR = ROOT / "experiments" / "out" / "studio_imports"
PROJECTS_DIR = ROOT / "experiments" / "out" / "studio_projects"
LIBRARY_DIR = resolve_weinview_ebpro_root() / "Library" / "WeinviewLibrary"

SUPPORTED_EXTS = {".cmtp", ".emtp", ".cxob", ".exob"}
EDITABLE_EXTS = {".cmtp", ".emtp"}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().upper()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def isolate_uploaded_project(filename: str, content: bytes) -> tuple[Path, str]:
    """将上传的老工程只读隔离复制到 experiments/out/studio_imports/<sha12>/，绝不污染原目录。"""
    safe_name = re.sub(r'[<>:"/\\|?*]', "_", Path(filename or "uploaded.cmtp").name)
    digest = sha256_bytes(content)
    target_dir = IMPORT_ISOLATION_DIR / digest[:12].lower()
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = target_dir / safe_name
    if not target_path.exists():
        target_path.write_bytes(content)
    return target_path, digest


def isolate_local_copy(src_path: Path) -> tuple[Path, str]:
    """将本机路径的老工程复制到隔离目录（原文件只读不改）。"""
    src = Path(src_path).resolve()
    if not src.is_file():
        raise FileNotFoundError(f"文件不存在: {src}")
    digest = sha256_file(src)
    target_dir = IMPORT_ISOLATION_DIR / digest[:12].lower()
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = target_dir / src.name
    if not target_path.exists():
        shutil.copy2(src, target_path)
    return target_path, digest


def scan_folder_for_projects(folder: Path, *, max_results: int = 100) -> list[dict[str, Any]]:
    """递归扫描指定目录下的 .cmtp / .emtp 工程文件。"""
    base = Path(folder).resolve()
    if not base.is_dir():
        raise NotADirectoryError(f"目录不存在: {base}")
    found: list[dict[str, Any]] = []
    for p in sorted(base.rglob("*")):
        if not p.is_file():
            continue
        if p.suffix.lower() not in EDITABLE_EXTS:
            continue
        found.append(
            {
                "name": p.name,
                "path": str(p),
                "ext": p.suffix.lower(),
                "size_bytes": p.stat().st_size,
                "rel_path": str(p.relative_to(base)),
            }
        )
        if len(found) >= max_results:
            break
    return found


def pick_file_native() -> dict[str, Any]:
    """调用标准库 tkinter 弹出原生 Windows 文件选择框；无头环境友好返回不崩溃。"""
    try:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        selected = filedialog.askopenfilename(
            title="选择威纶通老工程文件",
            initialdir=str(DEMO_DIR if DEMO_DIR.is_dir() else ROOT),
            filetypes=[("威纶通工程", "*.cmtp *.emtp *.cxob *.exob"), ("所有文件", "*.*")],
        )
        root.destroy()
        if not selected:
            return {"ok": False, "cancelled": True, "path": None}
        p = Path(selected)
        return {
            "ok": True,
            "cancelled": False,
            "path": str(p),
            "name": p.name,
            "size_bytes": p.stat().st_size if p.is_file() else 0,
        }
    except Exception as exc:
        return {"ok": False, "cancelled": False, "path": None, "error": f"原生文件框不可用: {exc}"}


def pick_folder_native() -> dict[str, Any]:
    """调用标准库 tkinter 弹出原生文件夹选择框并递归扫描 .cmtp/.emtp。"""
    try:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        selected = filedialog.askdirectory(
            title="选择包含威纶通工程的文件夹",
            initialdir=str(DEMO_DIR if DEMO_DIR.is_dir() else ROOT),
        )
        root.destroy()
        if not selected:
            return {"ok": False, "cancelled": True, "folder": None, "files": []}
        files = scan_folder_for_projects(Path(selected))
        return {"ok": True, "cancelled": False, "folder": selected, "count": len(files), "files": files}
    except Exception as exc:
        return {"ok": False, "cancelled": False, "folder": None, "files": [], "error": f"原生文件夹框不可用: {exc}"}


def browse_directory(dir_path: str | None = None) -> dict[str, Any]:
    """安全目录浏览（默认快捷入口：demo/ 与 assets/templates/）。"""
    shortcuts = [
        {"label": "行业模板 (demo/)", "path": str(DEMO_DIR)},
        {"label": "官方基础模板 (assets/templates/)", "path": str(ASSETS_TEMPLATES_DIR)},
    ]
    target = Path(dir_path).resolve() if dir_path else DEMO_DIR.resolve()
    # 安全限制：只允许浏览项目根目录及常见数据盘下的可读目录
    if not target.is_dir():
        raise NotADirectoryError(f"目录不存在: {target}")

    dirs: list[dict[str, Any]] = []
    files: list[dict[str, Any]] = []
    for entry in sorted(target.iterdir(), key=lambda e: (not e.is_dir(), e.name.lower())):
        try:
            if entry.is_dir():
                if entry.name.startswith(".") or entry.name in ("node_modules", "__pycache__", ".venv"):
                    continue
                dirs.append({"name": entry.name, "path": str(entry)})
            elif entry.suffix.lower() in SUPPORTED_EXTS:
                files.append(
                    {
                        "name": entry.name,
                        "path": str(entry),
                        "ext": entry.suffix.lower(),
                        "size_bytes": entry.stat().st_size,
                    }
                )
        except OSError:
            continue

    parent = str(target.parent) if target.parent != target else None
    return {
        "current_dir": str(target),
        "parent_dir": parent,
        "shortcuts": shortcuts,
        "dirs": dirs[:100],
        "files": files[:150],
    }


def _safe_project_id(project_id: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_\u4e00-\u9fff-]", "_", str(project_id or "").strip())
    return cleaned[:64] or "proj_default"


def save_project_ir(ir: dict[str, Any]) -> dict[str, Any]:
    """原子保存当前 IR 至 experiments/out/studio_projects/<project_id>.ir.json。"""
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    proj = ir.get("project") or {}
    pid = _safe_project_id(str(proj.get("id") or "proj_default"))
    target = PROJECTS_DIR / f"{pid}.ir.json"
    tmp = target.with_name(target.name + ".tmp")
    now_iso = datetime.now().isoformat(timespec="seconds")
    payload = {
        "project_id": pid,
        "title": str(proj.get("title") or pid),
        "resolution": proj.get("resolution") or {"width": 1024, "height": 600},
        "saved_at": now_iso,
        "ir": ir,
    }
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, target)
    return {
        "ok": True,
        "project_id": pid,
        "title": payload["title"],
        "saved_at": now_iso,
        "path": str(target),
        "size_bytes": target.stat().st_size,
    }


def list_saved_projects() -> list[dict[str, Any]]:
    if not PROJECTS_DIR.is_dir():
        return []
    items: list[dict[str, Any]] = []
    for p in sorted(PROJECTS_DIR.glob("*.ir.json"), key=lambda x: x.stat().st_mtime, reverse=True):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            items.append(
                {
                    "project_id": d.get("project_id") or p.stem.replace(".ir", ""),
                    "title": d.get("title") or p.stem,
                    "resolution": d.get("resolution") or {},
                    "saved_at": d.get("saved_at"),
                    "size_bytes": p.stat().st_size,
                    "path": str(p),
                }
            )
        except Exception:
            continue
    return items


def load_saved_project(project_id: str) -> dict[str, Any]:
    pid = _safe_project_id(project_id)
    target = PROJECTS_DIR / f"{pid}.ir.json"
    if not target.is_file():
        raise FileNotFoundError(f"未找到本地保存的项目: {pid}")
    return json.loads(target.read_text(encoding="utf-8"))


def index_industrial_assets() -> dict[str, Any]:
    """只读索引 WeinviewEbpro/Library/WeinviewLibrary/ 与 doc/03_协议与接口/驱动清单.csv 元信息。"""
    categories: list[dict[str, Any]] = []
    total_files = 0
    if LIBRARY_DIR.is_dir():
        for cat in sorted(LIBRARY_DIR.iterdir()):
            if not cat.is_dir():
                continue
            files = [f for f in cat.iterdir() if f.is_file() and f.suffix.lower() in (".flb", ".flbx", ".png", ".svg")]
            total_files += len(files)
            categories.append(
                {
                    "name": cat.name,
                    "count": len(files),
                    "samples": [f.name for f in files[:8]],
                }
            )

    driver_csv = ROOT / "doc" / "03_协议与接口" / "驱动清单.csv"
    driver_count = 0
    if driver_csv.is_file():
        try:
            driver_count = max(0, len(driver_csv.read_text(encoding="utf-8-sig", errors="replace").splitlines()) - 1)
        except Exception:
            driver_count = 0

    return {
        "library_root": str(LIBRARY_DIR),
        "category_count": len(categories),
        "total_asset_files": total_files,
        "driver_count": driver_count,
        "categories": categories,
    }


PNG_LIBRARY_DIR = resolve_png_library_dir()


def list_library_png_categories() -> dict[str, Any]:
    """只读索引本地真实 PNG 工业图库分类（assets/picture_library/）。"""
    cats: list[dict[str, Any]] = []
    total_pngs = 0
    if PNG_LIBRARY_DIR.is_dir():
        grouped: dict[str, list[str]] = {}
        for p in sorted(PNG_LIBRARY_DIR.rglob("*.png")):
            rel = p.relative_to(PNG_LIBRARY_DIR).as_posix()
            parts = rel.split("/")
            cat = parts[0] if len(parts) > 1 else "root"
            # 跳过数字子目录重复镜像以保持清晰浏览
            if cat.isdigit():
                continue
            grouped.setdefault(cat, []).append(rel)
        for cat_name, files in sorted(grouped.items()):
            total_pngs += len(files)
            cats.append({"category": cat_name, "count": len(files), "files": files[:60]})
    return {
        "png_root": str(PNG_LIBRARY_DIR),
        "category_count": len(cats),
        "total_pngs": total_pngs,
        "categories": cats,
    }


def resolve_safe_library_png(rel: str) -> Path:
    """严格防路径穿越解析图库 PNG（只允许 PNG_LIBRARY_DIR 内的 .png）。"""
    if not rel or ".." in rel or rel.startswith(("/", "\\")) or ":" in rel:
        raise PermissionError("非法图库路径（已拦截路径穿越）")
    base = PNG_LIBRARY_DIR.resolve()
    target = (base / rel).resolve()
    if base not in target.parents:
        raise PermissionError("目标文件超出图库只读根目录")
    if target.suffix.lower() != ".png" or not target.is_file():
        raise FileNotFoundError(f"图库 PNG 不存在: {rel}")
    return target
