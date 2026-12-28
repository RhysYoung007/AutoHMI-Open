# -*- coding: utf-8 -*-
"""WeinviewStudio 统一路径注册表（纯标准库，多候选回退零破坏）。"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def _resolve_root() -> Path:
    """解析工程根目录，自动兼容源码运行与 PyInstaller 离线可执行程序 (WeinviewStudio.exe)。"""
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass and (Path(meipass) / "studio" / "frontend").is_dir():
            return Path(meipass).resolve()
        exe_dir = Path(sys.executable).resolve().parent
        if (exe_dir / "_internal" / "studio" / "frontend").is_dir():
            return (exe_dir / "_internal").resolve()
        return exe_dir
    return Path(__file__).resolve().parents[2]


ROOT: Path = _resolve_root()
ASSETS_DIR: Path = ROOT / "assets"
TEMPLATES_DIR: Path = ASSETS_DIR / "templates"


def _pick_first_existing_dir(candidates: list[Path], default: Path) -> Path:
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return default


def resolve_png_library_dir() -> Path:
    """解析工业 PNG 素材库目录（优先 assets/picture_library）。"""
    candidates = [
        ASSETS_DIR / "picture_library",
        ROOT / "legacy" / "EBX" / "picture_library",
        ROOT / "EBX" / "picture_library",
    ]
    return _pick_first_existing_dir(candidates, candidates[0])


def resolve_superebpro_root() -> Path:
    """解析 superebpro-mcp-main 目录（优先环境变量 WEINVIEW_SUPEREBPRO_ROOT）。"""
    candidates: list[Path] = []
    env_root = os.environ.get("WEINVIEW_SUPEREBPRO_ROOT", "").strip()
    if env_root:
        candidates.append(Path(env_root))
    candidates.extend(
        [
            ROOT / "research_refs" / "superebpro-mcp-main",
            ROOT / "MCPdemo" / "superebpro-mcp-main",
            ROOT / "superebpro-mcp-main",
        ]
    )
    return _pick_first_existing_dir(candidates, candidates[0])


def resolve_superebpro_python() -> Path:
    """解析 superebpro 独立虚拟环境 python.exe 路径。"""
    return resolve_superebpro_root() / ".venv" / "Scripts" / "python.exe"


def resolve_weinview_ebpro_root() -> Path:
    """解析 WeinviewEbpro 核心库根目录（兼容未来迁入 legacy/）。"""
    candidates = [
        ROOT / "WeinviewEbpro",
        ROOT / "legacy" / "WeinviewEbpro",
    ]
    return _pick_first_existing_dir(candidates, candidates[0])
