# -*- coding: utf-8 -*-
"""WeinviewStudio 离线独立桌面入口（供 PyInstaller 打包 WeinviewStudio.exe 与本地一键启动）。"""
from __future__ import annotations

import argparse
import json
import multiprocessing
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

# 确保直接运行或冻结运行时可导入 studio 包
if not getattr(sys, "frozen", False):
    _REPO = Path(__file__).resolve().parents[1]
    if str(_REPO) not in sys.path:
        sys.path.insert(0, str(_REPO))


def _is_port_free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.25)
        return s.connect_ex((host, port)) != 0


def _pick_port(host: str, preferred: int) -> int:
    if _is_port_free(host, preferred):
        return preferred
    for p in range(preferred + 1, preferred + 40):
        if _is_port_free(host, p):
            return p
    return preferred


def _open_browser_when_ready(url: str, health_url: str) -> None:
    for _ in range(40):
        try:
            with urllib.request.urlopen(health_url, timeout=0.6) as resp:
                if resp.status == 200:
                    webbrowser.open(url)
                    return
        except Exception:
            time.sleep(0.25)


def main(argv: list[str] | None = None) -> int:
    multiprocessing.freeze_support()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    parser = argparse.ArgumentParser(prog="WeinviewStudio", description="WeinviewStudio 离线工控 HMI 工程工作台")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址（默认 127.0.0.1）")
    parser.add_argument("--port", type=int, default=18660, help="监听端口（默认 18660，若占用自动顺延）")
    parser.add_argument("--no-browser", action="store_true", help="仅启动服务，不自动打开系统浏览器")
    parser.add_argument("--check-only", action="store_true", help="仅自检离线资产、前端与 FTS5 知识库状态后退出")
    args = parser.parse_args(argv)

    from studio.backend import __version__
    from studio.backend.app import FRONTEND_DIR, app
    from studio.backend.fae_knowledge import DEFAULT_DB_PATH, build_knowledge_base
    from studio.backend.paths import ASSETS_DIR, ROOT, TEMPLATES_DIR

    if args.check_only:
        import sqlite3

        kb_ok = False
        kb_docs = 0
        kb_mb = 0.0
        if DEFAULT_DB_PATH.is_file():
            try:
                conn = sqlite3.connect(str(DEFAULT_DB_PATH))
                kb_docs = int(conn.execute("SELECT count(*) FROM doc_store").fetchone()[0])
                conn.close()
                kb_mb = round(DEFAULT_DB_PATH.stat().st_size / (1024 * 1024), 2)
                kb_ok = kb_docs > 0
            except sqlite3.Error:
                kb_ok = False
        if not kb_ok:
            kb_info = build_knowledge_base(DEFAULT_DB_PATH)
            kb_ok = bool(kb_info.get("ok"))
            kb_docs = int(kb_info.get("total_docs") or 0)
            kb_mb = float(kb_info.get("size_mb") or 0.0)
        tpl_cnt = len(list(TEMPLATES_DIR.glob("template_*.*mtp"))) if TEMPLATES_DIR.is_dir() else 0
        payload = {
            "ok": (FRONTEND_DIR / "index.html").is_file() and kb_ok,
            "version": __version__,
            "frozen": bool(getattr(sys, "frozen", False)),
            "root": str(ROOT),
            "frontend_index": (FRONTEND_DIR / "index.html").is_file(),
            "assets_dir": ASSETS_DIR.is_dir(),
            "template_count": tpl_cnt,
            "kb_total_docs": kb_docs,
            "kb_size_mb": kb_mb,
        }
        print(json.dumps(payload, ensure_ascii=False))
        return 0 if payload["ok"] else 2

    port = _pick_port(args.host, int(args.port))
    url = f"http://{args.host}:{port}/"
    health_url = f"http://{args.host}:{port}/api/health"
    print(f"[WeinviewStudio v{__version__}] 离线服务启动中: {url} (ROOT={ROOT})", flush=True)
    if not args.no_browser:
        threading.Thread(target=_open_browser_when_ready, args=(url, health_url), daemon=True).start()

    import uvicorn

    uvicorn.run(app, host=args.host, port=port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
