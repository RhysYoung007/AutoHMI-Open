# -*- coding: utf-8 -*-
"""P7F2-3：本机 EasyBuilder Pro 注册表自动探测与 17 分辨率原厂模板索引（仅标准库、零复制、只读）。"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import Any

_RES_RE = re.compile(r"(\d{3,4})x(\d{3,4})", re.IGNORECASE)
_EXCLUDED_PREFIXES = ("template_g0", "template_ctrl01")


def _read_registry_installs() -> list[dict[str, str]]:
    """读取 HKCU / HKLM 下 Weintek EasyBuilder Pro InstalledInfo，无注册表或非 Windows 优雅返回 []。"""
    if sys.platform != "win32":
        return []
    try:
        import winreg
    except ImportError:
        return []

    found: list[dict[str, str]] = []
    seen_paths: set[str] = set()
    subkeys = (
        r"SOFTWARE\Weintek\EasyBuilder Pro\InstalledInfo",
        r"SOFTWARE\WOW6432Node\Weintek\EasyBuilder Pro\InstalledInfo",
    )
    for hive, hive_name in ((winreg.HKEY_CURRENT_USER, "HKCU"), (winreg.HKEY_LOCAL_MACHINE, "HKLM")):
        for subkey in subkeys:
            try:
                with winreg.OpenKey(hive, subkey) as key:
                    idx = 0
                    while True:
                        try:
                            name, value, _ = winreg.EnumValue(key, idx)
                            idx += 1
                            if isinstance(value, str) and value.strip():
                                norm = str(Path(value.strip()))
                                if norm.lower() not in seen_paths and Path(norm).is_dir():
                                    seen_paths.add(norm.lower())
                                    found.append({"source": hive_name, "version_key": name, "install_dir": norm})
                        except OSError:
                            break
                    # 同时检查子键形式（不同版本安装包可能按版本建子键）
                    sidx = 0
                    while True:
                        try:
                            child_name = winreg.EnumKey(key, sidx)
                            sidx += 1
                            with winreg.OpenKey(key, child_name) as ckey:
                                for vname in ("Path", "InstallDir", "InstallPath", ""):
                                    try:
                                        val, _ = winreg.QueryValueEx(ckey, vname)
                                        if isinstance(val, str) and val.strip():
                                            norm = str(Path(val.strip()))
                                            if norm.lower() not in seen_paths and Path(norm).is_dir():
                                                seen_paths.add(norm.lower())
                                                found.append({"source": hive_name, "version_key": child_name, "install_dir": norm})
                                    except OSError:
                                        continue
                        except OSError:
                            break
            except OSError:
                continue
    return found


def index_project_templates(project_dir: Path) -> dict[str, Any]:
    """扫描 EBPro project/ 目录生成分辨率×系列原厂模板索引（排除网关 template_G0* / template_CTRL01）。"""
    templates: list[dict[str, Any]] = []
    excluded: list[str] = []
    resolutions: set[str] = set()
    if not project_dir.is_dir():
        return {"templates": [], "excluded": [], "template_count": 0, "resolution_count": 0, "resolutions": []}

    for p in sorted(project_dir.iterdir()):
        if not p.is_file():
            continue
        lname = p.name.lower()
        if not lname.startswith("template_") or p.suffix.lower() not in (".cmtp", ".emtp"):
            continue
        if any(lname.startswith(pfx) for pfx in _EXCLUDED_PREFIXES):
            excluded.append(p.name)
            continue
        m = _RES_RE.search(p.name)
        res = f"{m.group(1)}x{m.group(2)}" if m else "unknown"
        if m:
            resolutions.add(res)
        series = "cMT" if p.suffix.lower() == ".cmtp" else "MT/TK/eMT"
        templates.append(
            {
                "name": p.name,
                "path": str(p),
                "ext": p.suffix.lower(),
                "series": series,
                "resolution": res,
                "bytes": p.stat().st_size,
            }
        )

    return {
        "templates": templates,
        "excluded": excluded,
        "template_count": len(templates),
        "resolution_count": len(resolutions),
        "resolutions": sorted(resolutions),
    }


def probe_ebpro_environment(*, extra_roots: list[Path] | None = None) -> dict[str, Any]:
    """只读探测本机 EasyBuilder Pro 安装信息与原厂空白模板索引（零复制、无注册表优雅回退）。"""
    installs = _read_registry_installs()
    seen = {Path(x["install_dir"]).resolve() for x in installs if Path(x["install_dir"]).is_dir()}

    # 补充扫描调用方或本机常见路径（保持纯只读）
    candidates = list(extra_roots or [])
    if sys.platform == "win32":
        for d in (
            Path(os.environ.get("WEINVIEW_EBPRO_DIR", "").strip() or r"C:\EBpro"),
            Path(r"C:\Program Files (x86)\EBpro"),
        ):
            candidates.append(d)
    for c in candidates:
        if c.is_dir() and c.resolve() not in seen:
            seen.add(c.resolve())
            installs.append({"source": "fallback_dir", "version_key": c.name, "install_dir": str(c)})

    primary = installs[0] if installs else None
    idx_info = (
        index_project_templates(Path(primary["install_dir"]) / "project")
        if primary
        else {"templates": [], "excluded": [], "template_count": 0, "resolution_count": 0, "resolutions": []}
    )
    # 若主目录未含 template_*，顺延查其余安装目录
    if idx_info["template_count"] == 0:
        for inst in installs[1:]:
            alt = index_project_templates(Path(inst["install_dir"]) / "project")
            if alt["template_count"] > 0:
                idx_info = alt
                primary = inst
                break

    return {
        "ok": True,
        "installed": bool(installs),
        "registry_hits": sum(1 for x in installs if x["source"] in ("HKCU", "HKLM")),
        "installs": installs,
        "primary_install": primary,
        "template_count": idx_info["template_count"],
        "resolution_count": idx_info["resolution_count"],
        "resolutions": idx_info["resolutions"],
        "excluded_gateways": idx_info["excluded"],
        "templates": idx_info["templates"],
    }
