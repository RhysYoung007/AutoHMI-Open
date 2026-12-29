# -*- coding: utf-8 -*-
"""wvs-knowledge：纯 Python 标准库 SQLite FTS5 本地 FAE 知识大脑（V2-Phase2.5）。

索引源（全部原地只读，零拷贝）：
  - doc/01_官方手册/ebpro_help/           （官方手册 Markdown）
  - 环境变量 WEINVIEW_FAQ_DIR 或默认 07-FAQ-Demo-MD（428 篇官方 FAQ/DEM）
  - studio/backend/data/hmi_models_497.json （114 款机型）
  - studio/backend/data/harvested_drivers_497.json（94 款驱动）
  - doc/02_机型与硬件/system_tag_parsed.json（42 类 / 1,558 条系统寄存器 LB/LW-9xxx）
  - deliverables/*.md                      （实战踩坑与交付总结）
  - WEINVIEW_DEMO_DIR（可选环境变量，缺目录优雅跳过）：用户本地工程实战宏与脚本（source="demo_code"）
  - WEINVIEW_MANUAL_PATH（可选环境变量，缺文件优雅跳过）：用户本地手册按章/节切片（source="manual_202508"）
索引落盘：.cache/kb_497.sqlite（单文件，支持增量校验、FTS5 snippet 高亮摘要与按 doc_id 只读正文）。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any

from .paths import ROOT

DEFAULT_DB_PATH = ROOT / ".cache" / "kb_497.sqlite"
DEFAULT_FAQ_DIR = Path(
    os.environ.get("WEINVIEW_FAQ_DIR", "").strip()
    or str(ROOT / ".local_docs" / "faq")
)
DEFAULT_DEMO_DIR = Path(
    os.environ.get("WEINVIEW_DEMO_DIR", "").strip()
    or str(ROOT / ".local_docs" / "demos")
)
DEFAULT_MANUAL_PATH = Path(
    os.environ.get("WEINVIEW_MANUAL_PATH", "").strip()
    or str(ROOT / ".local_docs" / "manual.md")
)
_OFFICIAL_DEMO_ENV = os.environ.get("WEINVIEW_OFFICIAL_DEMO_DIR", "").strip()
DEFAULT_OFFICIAL_DEMO_DIR: Path | None = Path(_OFFICIAL_DEMO_ENV) if _OFFICIAL_DEMO_ENV else None
DEFAULT_DEMO_CACHE = ROOT / ".cache" / "demo_mining" / "demo_code_corpus.json"
DEFAULT_HELP_DIR = ROOT / "doc" / "01_官方手册" / "ebpro_help"
DEFAULT_MODELS_JSON = ROOT / "studio" / "backend" / "data" / "hmi_models_497.json"
DEFAULT_DRIVERS_JSON = ROOT / "studio" / "backend" / "data" / "harvested_drivers_497.json"
DEFAULT_SYSTAG_JSON = ROOT / "doc" / "02_机型与硬件" / "system_tag_parsed.json"
DEFAULT_DELIVERABLES_DIR = ROOT / "deliverables"

_SCHEMA_VER = "v3.0"
_MANUAL_HEADING_RE = re.compile(
    r"^(?:第\s*\d+\s*章\s*.*|附录\s*[A-D]\s+.*|\d+\.\d+(?:\.\d+)?\s+\S.*)$"
)
_MANUAL_PAGE_RE = re.compile(r"^##\s*第\s*(\d+)\s*页")
_SKIP_DIR_NAMES = {".venv", "venv", "site-packages", "node_modules", "__pycache__", ".git"}
_SYS_REG_RE = re.compile(r"\b(?:LW|LB|PLW|PLB)-?(?:9\d{3}|1[012]\d{3})\b", re.IGNORECASE)
_LOCAL_ADDR_RE = re.compile(r"^(?:LW|LB|PLW|PLB|RW|RW_A|PRW|RWI|RBI|EM\d+|LW_Bit|PLW_Bit|RW_Bit|PRW_Bit)-?\d+(?:\.\d+)?$", re.IGNORECASE)
_ABS_PLC_RE = re.compile(r"^(?:[0134][xX]-?\d+|[XYMDVWQIC][BWD]?-?\d+(?:\.\d+)?|DB\d+\.DB[XBWD]\d+(?:\.\d+)?)$", re.IGNORECASE)


def _resolve_faq_dir(explicit: Path | None = None) -> Path:
    if explicit is not None:
        return Path(explicit)
    env_dir = os.environ.get("WEINVIEW_FAQ_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    return DEFAULT_FAQ_DIR


def _tokenize_cjk(text: str) -> str:
    """CJK 单字切分 + 保留 ASCII 单词，适配 SQLite FTS5 unicode61 分词器。"""
    return re.sub(r"([\u4e00-\u9fff])", r" \1 ", str(text or "").lower())


def _clean_cjk_snippet(snip: str) -> str:
    """将 FTS5 吐出的单字空格 CJK 片段还原为自然中文阅读排版，合并相邻【高亮】标记。"""
    s = re.sub(r"([\u4e00-\u9fff【】])\s+(?=[\u4e00-\u9fff【】])", r"\1", str(snip or ""))
    s = s.replace("】【", "")
    return re.sub(r"\s{2,}", " ", s).strip()


def _extract_query_tokens(query: str) -> list[str]:
    spaced = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", " ", str(query or ""))
    raw_toks = _tokenize_cjk(spaced).split()
    out: list[str] = []
    seen: set[str] = set()
    for t in raw_toks:
        clean = t.strip()
        if not clean:
            continue
        is_cjk = len(clean) == 1 and "\u4e00" <= clean <= "\u9fff"
        is_word = clean.isalnum() and len(clean) >= 2
        if (is_cjk or is_word) and clean not in seen:
            seen.add(clean)
            out.append(clean)
    return out[:14]


def _resolve_demo_dir(explicit: Path | None = None) -> Path:
    if explicit is not None:
        return Path(explicit)
    env_dir = os.environ.get("WEINVIEW_DEMO_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    return DEFAULT_DEMO_DIR


def _is_skipped_path(p: Path) -> bool:
    return any(part.lower() in _SKIP_DIR_NAMES for part in p.parts)


def _infer_code_tags(text: str, topic: str, kind: str) -> list[str]:
    low = f"{topic}\n{text}".lower()
    tags: list[str] = []
    checks = (
        ("宏指令 读写寄存器", ("getdata", "setdata")),
        ("JS Object 读写寄存器", ("this.config", "driver.", "getdata", "setdata", "onresponse", "subscription")),
        ("Canvas 绘图", ("new canvas", "fillrect", "strokestyle")),
        ("MouseArea 触摸交互", ("mousearea",)),
        ("Chart.js 图表", ("chart.js", "new chart")),
        ("动态修改 PLC IP", ("lw-9600", "lw9600", "修改plc ip", "network renew", "ip地址")),
        ("索引寄存器 间接寻址", ("lw-9200", "lw9200", "索引寄存器", "间接寻址", "index function")),
        ("多屏互锁 控制权", ("互锁", "锁屏", "解锁", "control token", "waiting", "request")),
        ("配方传输", ("配方", "recipe", "command")),
        ("SQL 数据库", ("sql", "database")),
        ("安全权限 UAC", ("uac", "密码", "安全", "登录")),
        ("FTP / 数据上传", ("ftp", "上传")),
        ("冗余连接", ("冗余",)),
    )
    for label, kws in checks:
        if kind == "js" and label.startswith("宏指令"):
            continue
        if kind in ("macro", "ebm") and label.startswith("JS Object"):
            continue
        if any(kw in low for kw in kws):
            tags.append(label)
    return tags


def _collect_demo_code_entries(
    demo_dir: Path,
    *,
    official_dir: Path | None = None,
    cache_path: Path | None = None,
    force_rescan: bool = False,
) -> list[dict[str, Any]]:
    """原地只读提取实机工程中的内嵌宏、解密 JS Object、独立 .ebm/.js 与专题配置（支持签名缓存）。"""
    if not demo_dir.is_dir():
        return []

    project_files: list[Path] = []
    standalone_files: list[Path] = []
    for p in sorted(demo_dir.rglob("*")):
        if not p.is_file() or _is_skipped_path(p):
            continue
        ext = p.suffix.lower()
        if ext in (".cmtp", ".emtp"):
            project_files.append(p)
        elif ext in (".ebm", ".js"):
            standalone_files.append(p)

    if official_dir is not None and official_dir.is_dir():
        for p in sorted(official_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".cmtp", ".emtp") and not p.name.lower().startswith("template_"):
                project_files.append(p)

    sig_raw = "|".join(
        [
            _SCHEMA_VER,
            str(demo_dir),
            str(len(project_files)),
            str(sum(p.stat().st_size for p in project_files)),
            str(len(standalone_files)),
            str(sum(p.stat().st_size for p in standalone_files)),
        ]
    )
    sig_hash = hashlib.sha256(sig_raw.encode("utf-8")).hexdigest()[:16]
    cpath = cache_path or DEFAULT_DEMO_CACHE
    if not force_rescan and cpath.is_file():
        try:
            cached = json.loads(cpath.read_text(encoding="utf-8"))
            if cached.get("sig") == sig_hash and isinstance(cached.get("entries"), list):
                return cached["entries"]
        except Exception:
            pass

    from .weintek_codec.archive_reader import read_weintek_archive

    entries: list[dict[str, Any]] = []
    code_by_hash: dict[str, dict[str, Any]] = {}

    def _topic_of(p: Path) -> str:
        try:
            rel = p.relative_to(demo_dir)
            return "/".join(rel.parts[:-1]) if len(rel.parts) > 1 else rel.stem
        except ValueError:
            return f"official_demo/{p.stem}"

    def _register_code(kind: str, topic: str, proj_name: str, item_name: str, code: str, ref_path: str) -> None:
        cleaned = code.strip()
        if len(cleaned) < 12:
            return
        norm_h = hashlib.sha256(re.sub(r"\s+", " ", cleaned).encode("utf-8")).hexdigest()[:16]
        if norm_h in code_by_hash:
            rec = code_by_hash[norm_h]
            if proj_name not in rec["projects"]:
                rec["projects"].append(proj_name)
            return
        tags = _infer_code_tags(cleaned, f"{topic} {proj_name} {item_name}", kind)
        prefix = {"macro": "宏", "js": "JS", "ebm": "EBM"}[kind]
        rec = {
            "kind": kind,
            "title": f"[{prefix}] {topic} · {proj_name} · {item_name}",
            "ref_path": ref_path,
            "projects": [proj_name],
            "topic": topic,
            "tags": tags,
            "code": cleaned,
        }
        code_by_hash[norm_h] = rec

    # 1. 原地只读扫描独立 .ebm / .js（已跳过 .venv / site-packages）
    for sp in standalone_files:
        topic = _topic_of(sp)
        raw = sp.read_bytes()
        txt = ""
        for enc in ("utf-8-sig", "gb18030", "utf-16"):
            try:
                txt = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if not txt:
            txt = raw.decode("utf-8", errors="ignore")
        kind = "ebm" if sp.suffix.lower() == ".ebm" else "js"
        _register_code(kind, topic, sp.parent.name, sp.name, txt, str(sp))

    # 2. 原地只读扫描全部 .cmtp / .emtp 提取内嵌宏、解密 JS Object 与专题配置指纹
    for p in project_files:
        topic = _topic_of(p)
        try:
            arch = read_weintek_archive(p)
        except Exception:
            continue
        sc = arch.get("scene") or {}
        for m in sc.get("macros") or []:
            src = str(m.get("source") or "").strip()
            if src:
                mname = str(m.get("name") or f"Macro_{m.get('sequence', 0)}")
                _register_code("macro", topic, p.name, mname, src, f"{p}#macro:{mname}")

        for idx, jcode in enumerate(sc.get("js_scripts") or [], 1):
            if str(jcode).strip():
                _register_code("js", topic, p.name, f"JS#{idx:02d}", str(jcode), f"{p}#js:{idx}")

        # 提炼专题工程配置摘要（覆盖靠系统寄存器/多窗互锁实现、无需宏的官方专题如 D23/D39/多屏互锁）
        all_wins = list(sc.get("windows") or []) + [
            sw for sw in (sc.get("system_windows") or [])
            if sw.get("name") and not any(sw["name"].startswith(k) for k in ("Keypad", "System ", "Common Window", "Monitor Mode", "Fast Selection", "PLC ", "Device ", "HMI ", "Password ", "Storage ", "Backup", "EasyAccess", "ASCII"))
        ]
        win_names = [f"W{w.get('id')} {w.get('name')}" for w in all_wins[:16] if w.get("name")]
        addrs: list[str] = []
        sys_regs: list[str] = []
        labels: list[str] = []
        seen_a: set[str] = set()
        seen_l: set[str] = set()
        for w in all_wins[:20]:
            for o in w.get("objects") or []:
                a = str(o.get("address") or "").strip()
                if a and a not in seen_a:
                    seen_a.add(a)
                    addrs.append(a)
                    if _SYS_REG_RE.search(a):
                        sys_regs.append(a)
                tx = str(o.get("text") or "").strip()
                if tx and 2 <= len(tx) <= 36 and tx not in seen_l and tx not in ("Arial", "Arial Bold", "Droid Sans Fallback", "华文琥珀", "####"):
                    seen_l.add(tx)
                    labels.append(tx)
        devs = [f"{d.get('name')}(did={d.get('driver_id')})" for d in (sc.get("devices") or [])]
        cfg_tags = _infer_code_tags(
            " ".join(win_names + sys_regs + labels[:25]),
            f"{topic} {p.name}",
            "config",
        )
        cfg_lines = [
            f"# 实战专题工程配置：{topic} / {p.name}",
            f"- 路径：{p}",
            f"- 机型与规格：model_id={sc.get('model_id')} | 分辨率 {sc.get('width', 0)}×{sc.get('height', 0)} | 驱动：{', '.join(devs)}",
            f"- 规模：业务窗 {len(sc.get('windows') or [])} | 宏 {len(sc.get('macros') or [])} | JS {len(sc.get('js_scripts') or [])} | 报警 {len(sc.get('alarms') or [])} | 配方 {len(sc.get('recipes') or [])} | 取样 {len(sc.get('datalogs') or [])}",
        ]
        if cfg_tags:
            cfg_lines.append(f"- 专题关键词：{' / '.join(cfg_tags)}")
        if win_names:
            cfg_lines.append(f"- 关键窗口：{', '.join(win_names[:14])}")
        if sys_regs:
            cfg_lines.append(f"- 关键系统寄存器：{', '.join(sys_regs[:24])}")
        if addrs:
            cfg_lines.append(f"- 绑定地址样本：{', '.join(addrs[:30])}")
        if labels:
            cfg_lines.append(f"- 画面关键文案：{', '.join(labels[:24])}")
        entries.append(
            {
                "kind": "topic_config",
                "title": f"[专题配置] {topic} · {p.name}",
                "ref_path": str(p),
                "body": "\n".join(cfg_lines),
            }
        )

    # 拼装去重后的代码文档（宏 / JS / EBM 排在专题配置前）
    final_entries: list[dict[str, Any]] = []
    for rec in code_by_hash.values():
        hdr = [
            f"# {rec['title']}",
            f"- 来源路径：{rec['ref_path']}",
            f"- 归属专题：{rec['topic']} | 关联工程：{', '.join(rec['projects'][:5])}",
        ]
        if rec["tags"]:
            hdr.append(f"- 实战能力标签：{' / '.join(rec['tags'])}")
        hdr.append("")
        hdr.append(rec["code"])
        final_entries.append(
            {
                "kind": rec["kind"],
                "title": rec["title"],
                "ref_path": rec["ref_path"],
                "body": "\n".join(hdr),
            }
        )
    final_entries.extend(entries)

    try:
        cpath.parent.mkdir(parents=True, exist_ok=True)
        cpath.write_text(
            json.dumps({"sig": sig_hash, "count": len(final_entries), "entries": final_entries}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError:
        pass
    return final_entries


def _resolve_manual_path(explicit: Path | None = None) -> Path:
    if explicit is not None:
        return Path(explicit)
    env_p = os.environ.get("WEINVIEW_MANUAL_PATH", "").strip()
    if env_p:
        return Path(env_p)
    return DEFAULT_MANUAL_PATH


def _chunk_manual_202508(manual_path: Path, *, max_chunk_chars: int = 7500) -> list[tuple[str, str, str]]:
    """原地只读将 EasyBuilder Pro 202508 使用手册按章/节/附录切分为 FTS5 文档块。

    返回列表元素：(title, ref_path, body)。文件不存在时返回空列表（兼容 CI）。
    """
    if not manual_path.is_file():
        return []
    text = manual_path.read_text(encoding="utf-8", errors="ignore")
    chunks: list[tuple[str, str, str]] = []
    cur_title = "EasyBuilder Pro 202508 使用手册 导言"
    cur_line = 1
    cur_page = 1
    buf: list[str] = []
    buf_len = 0
    current_chapter = ""

    def _flush() -> None:
        nonlocal buf, buf_len
        body = "\n".join(buf).strip()
        if len(body) >= 40:
            title = f"{current_chapter} / {cur_title}" if (current_chapter and current_chapter not in cur_title and not cur_title.startswith("附录")) else cur_title
            chunks.append((title[:140], f"{manual_path.name}#L{cur_line}", body))
        buf = []
        buf_len = 0

    for lineno, raw_line in enumerate(text.splitlines(), 1):
        s = raw_line.strip()
        mp = _MANUAL_PAGE_RE.match(s)
        if mp:
            cur_page = int(mp.group(1))
            continue
        if s == "---":
            continue
        if _MANUAL_HEADING_RE.match(s) and len(s) <= 80:
            # 跳过纯目录页点线行
            if "...." in s or "……" in s or "......" in s:
                continue
            if s.startswith("第") and "章" in s:
                current_chapter = s[:40].strip()
            if buf_len >= 120:
                _flush()
            if not buf:
                cur_line = lineno
            cur_title = f"{s} (p.{cur_page})"
            buf.append(s)
            buf_len += len(s) + 1
            continue
        if not buf:
            cur_line = lineno
        buf.append(raw_line)
        buf_len += len(raw_line) + 1
        if buf_len >= max_chunk_chars:
            _flush()
            cur_line = lineno + 1

    _flush()
    return chunks


def _source_signature(
    faq_dir: Path,
    help_dir: Path,
    models_json: Path,
    drivers_json: Path,
    systag_json: Path,
    deliv_dir: Path,
    demo_dir: Path,
    manual_path: Path | None = None,
) -> str:
    parts: list[str] = [_SCHEMA_VER]
    for p in (models_json, drivers_json, systag_json):
        parts.append(f"{p.name}:{int(p.stat().st_mtime) if p.is_file() else 0}")
    for d, recursive in ((faq_dir, False), (help_dir, True), (deliv_dir, False)):
        if d.is_dir():
            cnt = sum(1 for _ in (d.rglob("*.md") if recursive else d.glob("*.md")))
            parts.append(f"{d.name}:{cnt}")
        else:
            parts.append(f"{d.name}:0")
    if demo_dir.is_dir():
        dcnt = sum(
            1
            for p in demo_dir.rglob("*")
            if p.is_file() and not _is_skipped_path(p) and p.suffix.lower() in (".cmtp", ".emtp", ".ebm", ".js")
        )
        parts.append(f"demo:{dcnt}")
    else:
        parts.append("demo:0")
    if manual_path is not None and manual_path.is_file():
        st = manual_path.stat()
        parts.append(f"manual202508:{st.st_size}:{int(st.st_mtime)}")
    else:
        parts.append("manual202508:0")
    return "|".join(parts)


def build_knowledge_base(
    db_path: Path | None = None,
    *,
    faq_dir: Path | None = None,
    help_dir: Path | None = None,
    models_json: Path | None = None,
    drivers_json: Path | None = None,
    systag_json: Path | None = None,
    deliverables_dir: Path | None = None,
    demo_dir: Path | None = None,
    manual_path: Path | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """构建或增量校验 SQLite FTS5 单文件知识库，返回构建统计。"""
    target = Path(db_path or DEFAULT_DB_PATH)
    f_dir = _resolve_faq_dir(faq_dir)
    h_dir = Path(help_dir or DEFAULT_HELP_DIR)
    m_json = Path(models_json or DEFAULT_MODELS_JSON)
    d_json = Path(drivers_json or DEFAULT_DRIVERS_JSON)
    s_json = Path(systag_json or DEFAULT_SYSTAG_JSON)
    dl_dir = Path(deliverables_dir or DEFAULT_DELIVERABLES_DIR)
    dm_dir = _resolve_demo_dir(demo_dir)
    mn_path = _resolve_manual_path(manual_path)

    is_frozen = bool(getattr(sys, "frozen", False))
    sig = _source_signature(f_dir, h_dir, m_json, d_json, s_json, dl_dir, dm_dir, mn_path)
    if target.is_file() and not force:
        try:
            conn = sqlite3.connect(str(target))
            row = conn.execute("SELECT value FROM meta WHERE key='sig'").fetchone()
            cnt = conn.execute("SELECT count(*) FROM doc_store").fetchone()[0]
            sys_row = conn.execute("SELECT value FROM meta WHERE key='systag_tags'").fetchone()
            conn.close()
            if cnt > 0 and (is_frozen or (row and row[0] == sig)):
                return {
                    "ok": True,
                    "rebuilt": False,
                    "db_path": str(target),
                    "total_docs": int(cnt),
                    "systag_tags": int(sys_row[0]) if sys_row else 0,
                    "size_mb": round(target.stat().st_size / (1024 * 1024), 2),
                }
        except sqlite3.Error:
            pass

    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".sqlite.tmp")
    if tmp.exists():
        tmp.unlink()

    t0 = time.perf_counter()
    conn = sqlite3.connect(str(tmp))
    conn.execute("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)")
    conn.execute(
        "CREATE TABLE doc_store("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "source TEXT NOT NULL, "
        "title TEXT NOT NULL, "
        "ref_path TEXT NOT NULL, "
        "raw_body TEXT NOT NULL)"
    )
    conn.execute(
        "CREATE VIRTUAL TABLE docs USING fts5("
        "source, raw_title, title, body, tokenize='unicode61')"
    )

    store_rows: list[tuple[str, str, str, str]] = []
    fts_rows: list[tuple[int, str, str, str, str]] = []
    counts = {
        "faq": 0,
        "help": 0,
        "models": 0,
        "drivers": 0,
        "systag_classes": 0,
        "systag_tags": 0,
        "deliverables": 0,
        "demo_code": 0,
        "manual_202508": 0,
    }

    def _add_doc(source: str, title: str, ref_path: str, raw_body: str, fts_body_limit: int = 12000) -> None:
        doc_id = len(store_rows) + 1
        store_rows.append((source, title, ref_path, raw_body[:32000]))
        fts_rows.append((doc_id, source, title, _tokenize_cjk(title), _tokenize_cjk(raw_body[:fts_body_limit])))

    if f_dir.is_dir():
        for p in sorted(f_dir.glob("*.md")):
            txt = p.read_text(encoding="utf-8", errors="ignore")
            _add_doc("faq", p.name, p.name, txt, 12000)
            counts["faq"] += 1

    if h_dir.is_dir():
        for p in sorted(h_dir.rglob("*.md")):
            txt = p.read_text(encoding="utf-8", errors="ignore")
            rel = str(p.relative_to(h_dir)).replace("\\", "/")
            _add_doc("help", p.name, f"ebpro_help/{rel}", txt, 8000)
            counts["help"] += 1

    if m_json.is_file():
        mdata = json.loads(m_json.read_text(encoding="utf-8"))
        for m in mdata.get("models") or []:
            rtitle = f"{m.get('ebpro_name', '')} mid={m.get('model_id')}"
            raw_b = json.dumps(m, ensure_ascii=False, indent=2)
            _add_doc("model", rtitle, f"hmi_models_497.json#{m.get('model_id')}", raw_b, 4000)
            counts["models"] += 1

    if d_json.is_file():
        ddata = json.loads(d_json.read_text(encoding="utf-8"))
        drv_list = ddata.get("drivers") if isinstance(ddata, dict) else ddata
        if isinstance(drv_list, dict):
            drv_list = list(drv_list.values())
        for d in drv_list or []:
            if not isinstance(d, dict):
                continue
            rtitle = f"{d.get('name', d.get('display_name', ''))} did={d.get('driver_id')}"
            slim = {k: v for k, v in d.items() if k != "areas"}
            areas_brief = [a.get("name", "") for a in (d.get("areas") or []) if isinstance(a, dict)][:30]
            slim["areas_preview"] = areas_brief
            raw_b = json.dumps(slim, ensure_ascii=False, indent=2)
            _add_doc("driver", rtitle, f"harvested_drivers_497.json#{d.get('driver_id')}", raw_b, 4000)
            counts["drivers"] += 1

    # 42 类 / 1,558 条系统寄存器（LB/LW/PLB/PLW-9xxx）
    if s_json.is_file():
        sdata = json.loads(s_json.read_text(encoding="utf-8"))
        for cls in sdata.get("classes") or []:
            cname = str(cls.get("name") or "系统寄存器")
            addrs_map = cls.get("addresses") or {}
            lines = [f"# 系统寄存器分类：{cname}", f"总计 {cls.get('tag_count', 0)} 条系统寄存器："]
            tag_cnt = 0
            if isinstance(addrs_map, dict):
                for dev, nums in addrs_map.items():
                    if isinstance(nums, list):
                        tag_cnt += len(nums)
                        formatted = [f"{dev}{n} {dev}-{n}" for n in nums]
                        lines.append(f"- {dev} ({len(nums)} 条): " + ", ".join(formatted))
            body = "\n".join(lines)
            _add_doc("systag", f"系统寄存器 {cname} ({tag_cnt} 条)", f"system_tag_parsed.json#{cname}", body, 200000)
            counts["systag_classes"] += 1
            counts["systag_tags"] += tag_cnt

    # 项目实战踩坑与交付总结文档（deliverables/*.md）
    if dl_dir.is_dir():
        for p in sorted(dl_dir.glob("*.md")):
            if p.name.lower() == "readme.md":
                continue
            txt = p.read_text(encoding="utf-8", errors="ignore")
            _add_doc("deliverable", p.name, f"deliverables/{p.name}", txt, 16000)
            counts["deliverables"] += 1

    # 87+6 套实机 Demo 实战宏、解密 JS Object 与专题配置（WEINVIEW_DEMO_DIR 缺失时优雅跳过）
    off_dir = DEFAULT_OFFICIAL_DEMO_DIR if demo_dir is None else None
    demo_entries = _collect_demo_code_entries(dm_dir, official_dir=off_dir)
    for item in demo_entries:
        _add_doc("demo_code", item["title"], item["ref_path"], item["body"], 16000)
        counts["demo_code"] += 1

    # EasyBuilder Pro 202508 使用手册（WEINVIEW_MANUAL_PATH 缺失时优雅跳过）
    for title, ref_p, body in _chunk_manual_202508(mn_path):
        _add_doc("manual_202508", title, ref_p, body, 16000)
        counts["manual_202508"] += 1

    conn.executemany(
        "INSERT INTO doc_store(source, title, ref_path, raw_body) VALUES (?, ?, ?, ?)",
        store_rows,
    )
    conn.executemany(
        "INSERT INTO docs(rowid, source, raw_title, title, body) VALUES (?, ?, ?, ?, ?)",
        fts_rows,
    )
    conn.execute("INSERT INTO meta(key, value) VALUES ('sig', ?)", (sig,))
    conn.execute("INSERT INTO meta(key, value) VALUES ('systag_tags', ?)", (str(counts["systag_tags"]),))
    conn.execute("INSERT INTO docs(docs) VALUES('optimize')")
    conn.commit()
    conn.close()
    tmp.replace(target)

    dt_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    return {
        "ok": True,
        "rebuilt": True,
        "db_path": str(target),
        "build_ms": dt_ms,
        "total_docs": len(store_rows),
        **counts,
        "size_mb": round(target.stat().st_size / (1024 * 1024), 2),
    }


def _ensure_kb_ready(target: Path) -> None:
    if not target.is_file():
        build_knowledge_base(target)
        return
    try:
        conn = sqlite3.connect(str(target))
        row = conn.execute("SELECT value FROM meta WHERE key='sig'").fetchone()
        conn.close()
        if not row or not str(row[0]).startswith(f"{_SCHEMA_VER}|"):
            build_knowledge_base(target, force=True)
    except sqlite3.Error:
        build_knowledge_base(target, force=True)


def query_knowledge_base(
    query: str,
    *,
    limit: int = 5,
    source_filter: str | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """FTS5 检索：原生 snippet 高亮摘要 + AND 优先 -> OR 初筛 30 条重排降级。"""
    target = Path(db_path or DEFAULT_DB_PATH)
    _ensure_kb_ready(target)
    toks = _extract_query_tokens(query)
    if not toks:
        return {"ok": True, "query": query, "mode": "empty", "elapsed_ms": 0.0, "hits": []}

    t0 = time.perf_counter()
    conn = sqlite3.connect(str(target))
    try:
        def _exec(fts_expr: str, fetch_limit: int) -> list[tuple[Any, ...]]:
            if source_filter:
                return conn.execute(
                    "SELECT rowid, source, raw_title, bm25(docs), "
                    "snippet(docs, 3, '【', '】', '…', 24) "
                    "FROM docs WHERE docs MATCH ? AND source = ? "
                    "ORDER BY bm25(docs) LIMIT ?",
                    (fts_expr, source_filter, fetch_limit),
                ).fetchall()
            return conn.execute(
                "SELECT rowid, source, raw_title, bm25(docs), "
                "snippet(docs, 3, '【', '】', '…', 24) "
                "FROM docs WHERE docs MATCH ? "
                "ORDER BY bm25(docs) LIMIT ?",
                (fts_expr, fetch_limit),
            ).fetchall()

        mode = "and"
        rows = _exec(" AND ".join(f'"{t}"' for t in toks), limit)
        if not rows and len(toks) >= 2:
            mode = "or_fallback"
            # 先取 LIMIT max(30, limit*6) 再按标题与正文命中词数重排，彻底消除早截断
            raw_rows = _exec(" OR ".join(f'"{t}"' for t in toks), max(30, limit * 6))
            scored: list[tuple[int, int, float, int, str, str, str]] = []
            for doc_id, src, rtitle, score, snip in raw_rows:
                low_t = str(rtitle).lower()
                low_s = str(snip or "").lower()
                title_hits = sum(1 for tk in toks if tk in low_t)
                snip_hits = sum(1 for tk in toks if tk in low_s)
                scored.append((-title_hits, -snip_hits, float(score), int(doc_id), str(src), str(rtitle), str(snip or "")))
            scored.sort()
            rows = [(did, s, rt, sc, sn) for _, _, sc, did, s, rt, sn in scored[:limit]]
    finally:
        conn.close()

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    doc_ids = [int(r[0]) for r in rows]
    ref_map: dict[int, str] = {}
    if doc_ids:
        conn2 = sqlite3.connect(str(target))
        try:
            ph = ",".join("?" for _ in doc_ids)
            for rid, rpath in conn2.execute(f"SELECT id, ref_path FROM doc_store WHERE id IN ({ph})", doc_ids).fetchall():
                ref_map[int(rid)] = str(rpath)
        finally:
            conn2.close()
    hits = [
        {
            "id": int(doc_id),
            "source": str(src),
            "title": str(rtitle),
            "ref_path": ref_map.get(int(doc_id), ""),
            "bm25": round(float(sc), 3),
            "snippet": _clean_cjk_snippet(str(snip or "")),
        }
        for doc_id, src, rtitle, sc, snip in rows
    ]
    return {
        "ok": True,
        "query": query,
        "mode": mode,
        "elapsed_ms": elapsed_ms,
        "hits": hits,
    }


def get_knowledge_doc(doc_id: int, *, db_path: Path | None = None) -> dict[str, Any]:
    """按整数 doc_id 安全只读返回完整排查正文（零路径穿越风险）。"""
    target = Path(db_path or DEFAULT_DB_PATH)
    _ensure_kb_ready(target)
    conn = sqlite3.connect(str(target))
    try:
        row = conn.execute(
            "SELECT id, source, title, ref_path, raw_body FROM doc_store WHERE id = ?",
            (int(doc_id),),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return {"ok": False, "error": f"DOC_NOT_FOUND:{doc_id}"}
    return {
        "ok": True,
        "id": int(row[0]),
        "source": str(row[1]),
        "title": str(row[2]),
        "ref_path": str(row[3]),
        "content": str(row[4]),
    }


def recall_for_project(
    *,
    model_id: int | None = None,
    driver_ids: list[int] | None = None,
    features: list[str] | None = None,
    limit_per_topic: int = 3,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """按工程指纹（model_id / driver_id / 特性）自动召回相关官方 FAQ 与实战摘要。"""
    driver_topic_map = {
        535: "西门子 标签通讯",
        99: "西门子 标签导入",
        477: "西门子 绝对地址",
        277: "CODESYS 枚举数组",
        445: "欧姆龙 标签导入",
        121: "Rockwell L5X",
        176: "Rockwell L5X",
        627: "汇川 标签导入",
        582: "汇川 H5U",
        573: "信捷 标签错乱",
        574: "信捷 标签错乱",
        58: "modbus 数据转换",
    }
    topics: list[str] = []
    for did in driver_ids or []:
        t = driver_topic_map.get(int(did))
        if t and t not in topics:
            topics.append(t)
    for feat in features or []:
        f = str(feat).strip()
        if f and f not in topics:
            topics.append(f)
    if not topics:
        topics.append("宏指令 除错")

    recalled: dict[str, list[dict[str, Any]]] = {}
    for tp in topics:
        res = query_knowledge_base(tp, limit=limit_per_topic, source_filter="faq", db_path=db_path)
        if not res["hits"]:
            res = query_knowledge_base(tp, limit=limit_per_topic, db_path=db_path)
        recalled[tp] = res["hits"]
    return {
        "ok": True,
        "model_id": model_id,
        "driver_ids": list(driver_ids or []),
        "topics": topics,
        "recalled": recalled,
    }


def _is_symbolic_binding(addr: str) -> bool:
    s = str(addr or "").strip()
    if not s:
        return False
    if _LOCAL_ADDR_RE.fullmatch(s) or _ABS_PLC_RE.fullmatch(s):
        return False
    return ("." in s) or s.lower().startswith(("var://", "program:", "application."))


def cross_check_hmi_and_plc(hmi_path: str | Path, plc_path: str | Path) -> dict[str, Any]:
    """PLC↔HMI 正向符号双向交叉核验（严禁拿 PLC 表反扫 .cmtp；真实检出 dead_in_hmi）。"""
    from .plc_tag_importers import import_plc_tags
    from .weintek_codec.archive_reader import read_weintek_archive

    hp = Path(hmi_path).resolve()
    pp = Path(plc_path).resolve()
    t0 = time.perf_counter()

    arch = read_weintek_archive(hp)
    plc = import_plc_tags(pp)

    def _norm(s: str) -> str:
        t = str(s or "").strip().replace('"', "").strip()
        for pref in ("var://", "program:", "application."):
            if t.lower().startswith(pref):
                t = t[len(pref) :]
        return t.lower()

    # 100% 正向提取 HMI 侧真实符号：来自 symbol_tag_codec 端口符号区正向解析 + 控件符号绑定
    hmi_raw: set[str] = set()
    scene = arch.get("scene") or {}
    for st in scene.get("symbolic_tags") or []:
        nm = str(st.get("name") or "").strip()
        if nm:
            hmi_raw.add(nm)
    for w in scene.get("windows") or []:
        for obj in w.get("objects") or []:
            addr = str((obj.get("binding") or {}).get("address") or obj.get("address") or "").strip()
            if _is_symbolic_binding(addr):
                hmi_raw.add(addr)

    plc_tags = plc.get("tags") or []
    plc_map = {_norm(str(t.get("tag_name") or "")): str(t.get("tag_name") or "") for t in plc_tags if t.get("tag_name")}
    hmi_map = {_norm(x): x for x in hmi_raw if _norm(x)}

    # 双向集合差集（对带 block.leaf 形式的 HMI 符号，若精确键未命中则检查其叶名是否已由同一条目匹配）
    matched_keys: list[str] = []
    dead_keys: list[str] = []
    plc_matched_keys: set[str] = set()

    for hk, h_orig in sorted(hmi_map.items()):
        if hk in plc_map:
            matched_keys.append(hk)
            plc_matched_keys.add(hk)
        elif "." in hk and hk.rsplit(".", 1)[-1] in plc_map:
            leaf = hk.rsplit(".", 1)[-1]
            # 同一符号区已存在叶名匹配，不重复误报为死标签
            plc_matched_keys.add(leaf)
        else:
            dead_keys.append(hk)

    unbound_keys = sorted(set(plc_map.keys()) - plc_matched_keys)
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)

    return {
        "ok": True,
        "hmi_file": hp.name,
        "plc_file": pp.name,
        "hmi_drivers": [d.get("driver_id") for d in (scene.get("devices") or []) if d.get("driver_id") is not None],
        "hmi_symbol_count": len(hmi_map),
        "plc_symbol_count": len(plc_map),
        "matched_count": len(matched_keys),
        "matched_sample": [plc_map[k] for k in matched_keys[:15]],
        "dead_in_hmi_count": len(dead_keys),
        "dead_in_hmi_sample": [hmi_map[k] for k in dead_keys[:20]],
        "unbound_in_plc_count": len(unbound_keys),
        "unbound_in_plc_sample": [plc_map[k] for k in unbound_keys[:15]],
        "elapsed_ms": elapsed_ms,
    }


__all__ = [
    "DEFAULT_DB_PATH",
    "build_knowledge_base",
    "cross_check_hmi_and_plc",
    "get_knowledge_doc",
    "query_knowledge_base",
    "recall_for_project",
]
