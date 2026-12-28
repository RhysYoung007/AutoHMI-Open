# -*- coding: utf-8 -*-
"""AutoHMI-Open 干净离线便携版 (dist/AutoHMI-Open/AutoHMI-Open.exe) 一键打包脚本。

默认执行「公开洁净模式」：
  - 仅打包纯原创前端、结构化 JSON 元数据与系统寄存器表；
  - 默认不打包本地私有知识库 (.cache/kb_497.sqlite) 与第三方模板目录 (assets/templates/)；
  - 如用户在自己本机需要附带个人私有库，可显式传入 --include-kb / --include-templates。
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _find_pyinstaller() -> Path:
    candidates = [
        Path(sys.executable).resolve().parent / "pyinstaller.exe",
        ROOT / ".venv" / "Scripts" / "pyinstaller.exe",
        ROOT / "studio" / ".venv" / "Scripts" / "pyinstaller.exe",
    ]
    for c in candidates:
        if c.is_file():
            return c
    hit = shutil.which("pyinstaller")
    if hit:
        return Path(hit)
    raise FileNotFoundError("未找到 pyinstaller（请先执行 pip install pyinstaller）")


def build_offline_release(
    *,
    app_name: str = "AutoHMI-Open",
    include_kb: bool = False,
    include_templates: bool = False,
    dist_dir: Path | None = None,
    clean: bool = True,
) -> dict:
    pyi = _find_pyinstaller()
    out_dist = (dist_dir or (ROOT / "dist")).resolve()
    work_dir = ROOT / ".cache" / "pyinstaller_build"
    spec_dir = ROOT / ".cache" / "pyinstaller_spec"
    work_dir.mkdir(parents=True, exist_ok=True)
    spec_dir.mkdir(parents=True, exist_ok=True)

    add_data: list[tuple[Path, str]] = [
        (ROOT / "studio" / "frontend", "studio/frontend"),
        (ROOT / "studio" / "backend" / "data", "studio/backend/data"),
    ]
    systag_file = ROOT / "doc" / "02_机型与硬件" / "system_tag_parsed.json"
    if systag_file.is_file():
        add_data.append((systag_file, "doc/02_机型与硬件"))
    if include_templates and (ROOT / "assets" / "templates").is_dir():
        add_data.append((ROOT / "assets" / "templates", "assets/templates"))
    kb_file = ROOT / ".cache" / "kb_497.sqlite"
    if include_kb and kb_file.is_file():
        add_data.append((kb_file, ".cache"))

    cmd: list[str] = [
        str(pyi),
        "--noconfirm",
        "--onedir",
        "--name",
        app_name,
        "--distpath",
        str(out_dist),
        "--workpath",
        str(work_dir),
        "--specpath",
        str(spec_dir),
        "--paths",
        str(ROOT),
    ]
    if clean:
        cmd.append("--clean")

    for src, dst in add_data:
        if src.exists():
            cmd.extend(["--add-data", f"{src};{dst}"])

    hidden_imports = [
        "uvicorn.logging",
        "uvicorn.loops",
        "uvicorn.loops.auto",
        "uvicorn.protocols",
        "uvicorn.protocols.http",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.http.h11_impl",
        "uvicorn.protocols.websockets",
        "uvicorn.protocols.websockets.auto",
        "uvicorn.lifespan",
        "uvicorn.lifespan.on",
        "multipart",
        "python_multipart",
        "Crypto.Cipher.AES",
        "studio.backend.app",
        "studio.backend.routers.knowledge",
    ]
    for hi in hidden_imports:
        cmd.extend(["--hidden-import", hi])

    cmd.append(str(ROOT / "studio" / "desktop_launcher.py"))
    proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"PyInstaller 打包失败 (rc={proc.returncode}):\n{(proc.stderr or proc.stdout)[-2000:]}")

    exe_path = out_dist / app_name / f"{app_name}.exe"
    if not exe_path.is_file():
        raise FileNotFoundError(f"打包完成但未找到目标可执行文件: {exe_path}")

    total_bytes = sum(p.stat().st_size for p in (out_dist / app_name).rglob("*") if p.is_file())
    return {
        "ok": True,
        "exe_path": str(exe_path),
        "exe_bytes": exe_path.stat().st_size,
        "bundle_mb": round(total_bytes / (1024 * 1024), 2),
        "bundled_kb": bool(include_kb and kb_file.is_file()),
        "bundled_templates": bool(include_templates),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="构建 AutoHMI-Open 干净离线便携版")
    parser.add_argument("--name", default="AutoHMI-Open", help="输出应用名")
    parser.add_argument("--include-kb", action="store_true", help="可选打包本地 .cache/kb_497.sqlite")
    parser.add_argument("--include-templates", action="store_true", help="可选打包本地 assets/templates")
    parser.add_argument("--no-clean", action="store_true", help="跳过 --clean 增量构建")
    args = parser.parse_args()
    res = build_offline_release(
        app_name=args.name,
        include_kb=args.include_kb,
        include_templates=args.include_templates,
        clean=not args.no_clean,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
