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


def _read_uninstall_installs() -> list[dict[str, str]]:
    """读取 Windows Uninstall 注册表中 EasyBuilder Pro / EBpro 的 InstallLocation（兼容绿色/自定义安装目录）。"""
    if sys.platform != "win32":
        return []
    try:
        import winreg
    except ImportError:
        return []

    found: list[dict[str, str]] = []
    seen_paths: set[str] = set()
    for hive, hive_name in ((winreg.HKEY_LOCAL_MACHINE, "HKLM"), (winreg.HKEY_CURRENT_USER, "HKCU")):
        for subkey in (
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
            r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
        ):
            try:
                with winreg.OpenKey(hive, subkey) as key:
                    for i in range(winreg.QueryInfoKey(key)[0]):
                        try:
                            cname = winreg.EnumKey(key, i)
                            with winreg.OpenKey(key, cname) as item:
                                dn = ""
                                loc = ""
                                try:
                                    dn = str(winreg.QueryValueEx(item, "DisplayName")[0] or "")
                                except OSError:
                                    pass
                                try:
                                    loc = str(winreg.QueryValueEx(item, "InstallLocation")[0] or "").strip()
                                except OSError:
                                    pass
                                if loc and any(k in dn.lower() for k in ("easybuilder", "ebpro")):
                                    p = Path(loc)
                                    if p.is_dir() and str(p.resolve()).lower() not in seen_paths:
                                        seen_paths.add(str(p.resolve()).lower())
                                        found.append({"source": f"{hive_name}_Uninstall", "version_key": dn or p.name, "install_dir": str(p.resolve())})
                                        # 同步探测同级其他 EBpro 版本目录
                                        parent = p.parent
                                        if parent.is_dir():
                                            for sib in sorted(parent.iterdir()):
                                                if sib.is_dir() and "ebpro" in sib.name.lower() and (sib / "EasyBuilder Pro.exe").is_file():
                                                    sp = str(sib.resolve()).lower()
                                                    if sp not in seen_paths:
                                                        seen_paths.add(sp)
                                                        found.append({"source": f"{hive_name}_Sibling", "version_key": sib.name, "install_dir": str(sib.resolve())})
                        except OSError:
                            continue
            except OSError:
                continue
    return found


def probe_ebpro_environment(*, extra_roots: list[Path] | None = None) -> dict[str, Any]:
    """只读探测本机 EasyBuilder Pro 安装信息与原厂空白模板索引（零复制、零硬编码、无注册表优雅回退）。"""
    import os

    installs = _read_registry_installs() + _read_uninstall_installs()
    seen = {Path(x["install_dir"]).resolve() for x in installs if Path(x["install_dir"]).is_dir()}

    candidates = list(extra_roots or [])
    env_dir = os.environ.get("WEINVIEW_EBPRO_DIR", "").strip()
    if env_dir:
        candidates.insert(0, Path(env_dir))
    if sys.platform == "win32":
        for d in (
            Path(r"C:\EBpro"),
            Path(r"C:\Program Files\EBpro"),
            Path(r"C:\Program Files (x86)\EBpro"),
        ):
            candidates.append(d)
        for drive in (Path("C:\\"), Path("D:\\")):
            if drive.is_dir():
                try:
                    for sub in drive.iterdir():
                        if sub.is_dir() and "ebpro" in sub.name.lower() and (sub / "EasyBuilder Pro.exe").is_file():
                            candidates.append(sub)
                except OSError:
                    pass
    for c in candidates:
        if c.is_dir() and c.resolve() not in seen:
            seen.add(c.resolve())
            installs.append({"source": "env_or_standard", "version_key": c.name, "install_dir": str(c.resolve())})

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
