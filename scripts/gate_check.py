# -*- coding: utf-8 -*-
r"""AutoHMI-Open 开源仓库卫生与合规质检门禁（替代人工重复念红线）。

用法：
  studio\.venv\Scripts\python.exe scripts\gate_check.py            # 快速门禁（编码/零CDN/敏感路径/语法/残留进程）
  studio\.venv\Scripts\python.exe scripts\gate_check.py --pytest   # 全量门禁（含 pytest studio/tests）
  studio\.venv\Scripts\python.exe scripts\gate_check.py --json     # JSON 输出
"""
from __future__ import annotations

import argparse
import json
import py_compile
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND_DIR = ROOT / "studio" / "frontend"
BACKEND_DIR = ROOT / "studio" / "backend"
STUDIO_PY = ROOT / "studio" / ".venv" / "Scripts" / "python.exe"

FORBIDDEN_STAGED_PREFIXES = (
    "demo/",
    "research_refs/",
    "experiments/out/",
    "experiments/samples/",
    "experiments/re_lab/",
    "GEMINI_TASK.md",
)
FORBIDDEN_EXTS = (".cmtp", ".emtp", ".cxob", ".exob", ".flbx", ".pem", ".key")
CDN_RE = re.compile(r"""(?:src|href)\s*=\s*["']https?://""", re.IGNORECASE)
STRAY_PROCS = ("EasyBuilder Pro.exe", "cMTViewer.exe", "gui_e30.exe")


def _run(cmd: list[str], cwd: Path = ROOT) -> tuple[int, str, str]:
    p = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, p.stdout, p.stderr


def check_utf8_no_bom() -> dict:
    bad: list[str] = []
    targets = list(BACKEND_DIR.rglob("*.py")) + list((ROOT / "scripts").rglob("*.py"))
    for ext in ("*.html", "*.css", "*.js"):
        targets.extend(p for p in FRONTEND_DIR.rglob(ext) if "node_modules" not in p.parts)
    for p in targets:
        try:
            raw = p.read_bytes()
            if raw.startswith(b"\xef\xbb\xbf"):
                bad.append(f"BOM:{p.relative_to(ROOT)}")
            else:
                raw.decode("utf-8")
        except Exception as exc:
            bad.append(f"DECODE:{p.relative_to(ROOT)}:{exc}")
    return {"ok": len(bad) == 0, "checked": len(targets), "errors": bad[:20]}


def check_zero_cdn() -> dict:
    hits: list[str] = []
    for ext in ("*.html", "*.css", "*.js"):
        for p in FRONTEND_DIR.rglob(ext):
            if "node_modules" in p.parts:
                continue
            txt = p.read_text(encoding="utf-8", errors="replace")
            for m in CDN_RE.finditer(txt):
                hits.append(f"{p.relative_to(ROOT)}:{m.group(0)}")
    return {"ok": len(hits) == 0, "hits": hits[:20]}


def check_py_compile() -> dict:
    errors: list[str] = []
    py_files = list(BACKEND_DIR.rglob("*.py")) + list((ROOT / "scripts").rglob("*.py"))
    for p in py_files:
        try:
            py_compile.compile(str(p), doraise=True)
        except Exception as exc:
            errors.append(f"{p.relative_to(ROOT)}: {exc}")
    return {"ok": len(errors) == 0, "checked": len(py_files), "errors": errors[:20]}


def check_node_syntax() -> dict:
    node = shutil.which("node")
    if not node:
        return {"ok": True, "skipped": True, "reason": "node not in PATH"}
    js_files = [p for p in FRONTEND_DIR.rglob("*.js") if "node_modules" not in p.parts]
    errors: list[str] = []
    for p in js_files:
        rc, _, err = _run([node, "--check", str(p)])
        if rc != 0:
            errors.append(f"{p.relative_to(ROOT)}: {err.strip()}")
    return {"ok": len(errors) == 0, "checked": len(js_files), "errors": errors[:20]}


def check_git_staged_safety() -> dict:
    rc, out, _ = _run(["git", "diff", "--cached", "--name-only"])
    if rc != 0:
        return {"ok": True, "skipped": True, "reason": "git diff unavailable"}
    violations: list[str] = []
    for line in out.splitlines():
        rel = line.strip().replace("\\", "/")
        if not rel:
            continue
        if any(rel.startswith(pref) or rel == pref.rstrip("/") for pref in FORBIDDEN_STAGED_PREFIXES):
            violations.append(f"FORBIDDEN_PATH:{rel}")
        if rel.lower().endswith(FORBIDDEN_EXTS):
            violations.append(f"FORBIDDEN_EXT:{rel}")
    return {"ok": len(violations) == 0, "violations": violations}


def check_stray_processes() -> dict:
    rc, out, _ = _run(["tasklist", "/FO", "CSV", "/NH"])
    if rc != 0:
        return {"ok": True, "skipped": True}
    found: list[str] = []
    for line in out.splitlines():
        name = line.split(",")[0].strip('"')
        if name in STRAY_PROCS:
            found.append(name)
    return {"ok": len(found) == 0, "stray": found}


def check_max_path_length(max_rel_len: int = 120) -> dict:
    """V4.5: 检查 studio/ 下受跟踪文件相对路径长度 ≤120 字符，杜绝 Windows MAX_PATH 暗雷。"""
    rc, out, _ = _run(["git", "ls-files", "studio"])
    if rc != 0:
        return {"ok": True, "skipped": True, "reason": "git ls-files unavailable"}
    violations: list[dict[str, object]] = []
    checked = 0
    for line in out.splitlines():
        rel = line.strip().replace("\\", "/")
        if not rel:
            continue
        checked += 1
        if len(rel) > max_rel_len:
            violations.append({"path": rel, "length": len(rel), "limit": max_rel_len})
    return {"ok": len(violations) == 0, "checked": checked, "limit": max_rel_len, "violations": violations[:20]}




DESEN_FORBIDDEN_PATTERNS = (
    ("SECRET_TOKEN", re.compile(r"(?:ghp_[A-Za-z0-9]{10,}|gho_[A-Za-z0-9]{10,}|sk-[A-Za-z0-9]{20,}|BEGIN (?:RSA |EC )?PRIVATE KEY)")),
    ("PERSONAL_WIN_PATH", re.compile(r"[A-Za-z]:\\(?:Users\\[A-Za-z0-9_]+|Ruanjian|Weinview|Kinco)", re.IGNORECASE)),
    ("CUSTOMER_OR_OEM", re.compile(r"(?:深圳公司|广州钜强|MachineArm_2025|博世|Syntegon)", re.IGNORECASE)),
    ("VENDOR_TICKET_ID", re.compile(r"(?:FAQ-\d{4}-(?:Su|Sz)-\d+|DEM-\d{4}-(?:Su|Sz)-\d+)")),
    ("RE_HOOK_TERM", re.compile(r"(?:frida\.exe|已实证破解)", re.IGNORECASE)),
)


def check_legal_desensitization() -> dict:
    """校验开源仓库零硬编码密钥、零本机个人路径、零客户/OEM 脱敏残留与零高风险逆向字样。"""
    hits: list[str] = []
    scan_exts = {".py", ".md", ".txt", ".json", ".js", ".html", ".css"}
    self_rel = "scripts/gate_check.py"
    for p in ROOT.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(ROOT).as_posix()
        if rel.startswith(".git/") or "__pycache__" in rel or "node_modules/" in rel or rel == self_rel:
            continue
        if p.suffix.lower() not in scan_exts or p.stat().st_size > 2_000_000:
            continue
        txt = p.read_text(encoding="utf-8", errors="ignore")
        for tag, rx in DESEN_FORBIDDEN_PATTERNS:
            m = rx.search(txt)
            if m:
                hits.append(f"{tag}:{rel}:{m.group(0)[:40]}")
    return {"ok": len(hits) == 0, "violations": hits[:30]}


def run_pytest() -> dict:
    py = str(STUDIO_PY) if STUDIO_PY.is_file() else sys.executable
    rc, out, err = _run([py, "-m", "pytest", "studio/tests", "-q"])
    tail = "\n".join((out + "\n" + err).strip().splitlines()[-8:])
    return {"ok": rc == 0, "exit_code": rc, "summary": tail}


def main() -> int:
    ap = argparse.ArgumentParser(description="AutoHMI-Open 开源合规与质量一键门禁质检")
    ap.add_argument("--pytest", action="store_true", help="同时运行全量 pytest studio/tests")
    ap.add_argument("--json", action="store_true", help="以 JSON 格式输出")
    args = ap.parse_args()

    results = {
        "utf8_no_bom": check_utf8_no_bom(),
        "zero_cdn": check_zero_cdn(),
        "py_compile": check_py_compile(),
        "node_check": check_node_syntax(),
        "max_path_length": check_max_path_length(),
        "git_staged_safety": check_git_staged_safety(),
        "legal_desensitization": check_legal_desensitization(),
        "stray_processes": check_stray_processes(),
    }
    if args.pytest:
        results["pytest"] = run_pytest()

    all_ok = all(bool(v.get("ok")) for v in results.values())
    payload = {"all_ok": all_ok, "checks": results}

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for k, v in results.items():
            mark = "PASS" if v.get("ok") else "FAIL"
            print(f"[{mark}] {k}: {json.dumps(v, ensure_ascii=False)}")
        print(f"=== GATE RESULT: {'ALL_OK' if all_ok else 'BLOCKED'} ===")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
