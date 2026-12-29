# -*- coding: utf-8 -*-
"""Card-1 威纶通 EasyBuilder Pro 实装插件（严格遵循 specs/05 与 specs/06）。"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import re
import shutil
import subprocess
import sys
import time
import winreg
from pathlib import Path
from typing import Any

from PIL import Image, ImageGrab, ImageStat

from ..ir_schema import IR_SCHEMA, compute_anchor, make_empty_ir, normalize_ir
from ..paths import ROOT, TEMPLATES_DIR, resolve_superebpro_python, resolve_weinview_ebpro_root
from ..plugin_bus import BrandDescriptor, BrandDriverPlugin

ASSETS_TEMPLATES = TEMPLATES_DIR
SUPEREBPRO_PY = resolve_superebpro_python()
WEINVIEW_EBPRO_ROOT = resolve_weinview_ebpro_root()

USER32 = ctypes.WinDLL("user32", use_last_error=True)
USER32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, ctypes.c_void_p]
USER32.SendMessageW.restype = ctypes.c_ssize_t

WM_COMMAND = 0x0111
WM_CLOSE = 0x0010
BM_CLICK = 0x00F5
VK_RETURN = 0x0D
VK_ESCAPE = 0x1B
SW_RESTORE = 9

CMD_COMPILE = 33365      # 纯编译（严禁使用 25202 下载框）
CMD_OFFLINE_SIM = 25203  # 离线模拟
CTRL_COMPILE_BTN = 1297
CTRL_IDOK = 1
CTRL_IDNO = 7

_DPI_V2_INITIALIZED = False


def enable_per_monitor_dpi_v2() -> bool:
    """在读取任何窗口矩形前启用 Per-Monitor DPI Aware V2（解决 P0 技术债 #1 截图裁切）。"""
    global _DPI_V2_INITIALIZED
    if _DPI_V2_INITIALIZED:
        return True
    try:
        USER32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        USER32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
        ok = bool(USER32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)))
        if ok:
            _DPI_V2_INITIALIZED = True
            return True
    except Exception:
        pass
    try:
        shcore = ctypes.WinDLL("shcore", use_last_error=True)
        shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
        _DPI_V2_INITIALIZED = True
        return True
    except Exception:
        return False


def _win_text(hwnd: int) -> str:
    length = USER32.GetWindowTextLengthW(wintypes.HWND(hwnd))
    buf = ctypes.create_unicode_buffer(max(length + 2, 256))
    USER32.GetWindowTextW(wintypes.HWND(hwnd), buf, len(buf))
    return buf.value or ""


def _win_class(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(128)
    USER32.GetClassNameW(wintypes.HWND(hwnd), buf, 128)
    return buf.value or ""


def _enum_top_windows(pid: int | None = None) -> list[tuple[int, int, str, str]]:
    found: list[tuple[int, int, str, str]] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def _cb(hwnd: int, _lp: int) -> bool:
        if USER32.IsWindowVisible(wintypes.HWND(hwnd)):
            wpid = wintypes.DWORD()
            USER32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(wpid))
            if pid is None or wpid.value == pid:
                found.append((int(hwnd), int(wpid.value), _win_class(hwnd), _win_text(hwnd)))
        return True

    USER32.EnumWindows(_cb, 0)
    return found


def _enum_child_texts(dlg_hwnd: int) -> list[str]:
    texts: list[str] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def _cb(hwnd: int, _lp: int) -> bool:
        t = _win_text(hwnd).strip()
        if t:
            texts.append(t)
        return True

    USER32.EnumChildWindows(wintypes.HWND(dlg_hwnd), _cb, 0)
    return texts


def _click_ctrl(dlg_hwnd: int, ctrl_id: int) -> bool:
    ctrl = USER32.GetDlgItem(wintypes.HWND(dlg_hwnd), ctrl_id)
    if ctrl:
        USER32.PostMessageW(wintypes.HWND(ctrl), BM_CLICK, 0, 0)
        return True
    return False


def _send_key(hwnd: int, vk: int) -> None:
    USER32.SetForegroundWindow(wintypes.HWND(hwnd))
    time.sleep(0.1)
    USER32.keybd_event(vk, 0, 0, 0)
    time.sleep(0.05)
    USER32.keybd_event(vk, 0, 2, 0)


def _wait_closed(hwnd: int, timeout_s: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if not USER32.IsWindow(wintypes.HWND(hwnd)) or not USER32.IsWindowVisible(wintypes.HWND(hwnd)):
            return True
        time.sleep(0.25)
    return False


def _find_dialog(pid: int, keywords: tuple[str, ...], timeout_s: float = 15.0) -> tuple[int, str] | None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        for hwnd, _, cls, title in _enum_top_windows(pid):
            if cls == "#32770" and any(k.lower() in title.lower() for k in keywords):
                return hwnd, title
        time.sleep(0.25)
    return None


def _read_dialog_via_uia(dlg_hwnd: int) -> list[str]:
    code = (
        "import json; from pywinauto import Desktop; "
        f"d = Desktop(backend='uia').window(handle={int(dlg_hwnd)}); "
        "rows = [e.element_info.name for e in d.descendants() if e.element_info.name]; "
        "print(json.dumps(rows, ensure_ascii=False))"
    )
    try:
        proc = subprocess.run(
            [str(SUPEREBPRO_PY), "-c", code],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return [str(x).strip() for x in json.loads(proc.stdout.strip().splitlines()[-1]) if str(x).strip()]
    except Exception:
        pass
    return []


def _import_native_bridge():
    if str(WEINVIEW_EBPRO_ROOT) not in sys.path:
        sys.path.insert(0, str(WEINVIEW_EBPRO_ROOT))
    from weinview_ebpro.core import native_bridge
    return native_bridge


def _discover_ebpro_installs() -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    registry_clues: list[dict[str, str]] = []
    for hive, sub in (
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    ):
        try:
            with winreg.OpenKey(hive, sub) as key:
                for i in range(winreg.QueryInfoKey(key)[0]):
                    try:
                        name = winreg.EnumKey(key, i)
                        with winreg.OpenKey(key, name) as item:
                            vals = {}
                            for vn in ("DisplayName", "DisplayVersion", "InstallLocation"):
                                try:
                                    vals[vn], _ = winreg.QueryValueEx(item, vn)
                                except FileNotFoundError:
                                    vals[vn] = ""
                            dn = str(vals["DisplayName"])
                            if any(k in dn.lower() for k in ("easybuilder", "ebpro")):
                                registry_clues.append(
                                    {
                                        "display_name": dn,
                                        "display_version": str(vals["DisplayVersion"]),
                                        "install_location": str(vals["InstallLocation"]),
                                    }
                                )
                    except OSError:
                        continue
        except OSError:
            continue

    installs: list[dict[str, str]] = []
    seen_dirs: set[str] = set()
    try:
        nb = _import_native_bridge()
    except Exception:
        nb = None

    def _register_dir(d: Path) -> None:
        if not d.is_dir():
            return
        exe = d / "EasyBuilder Pro.exe"
        if not exe.is_file():
            return
        key = str(d.resolve()).lower()
        if key in seen_dirs:
            return
        seen_dirs.add(key)
        m = re.search(r"(\d+\.\d+\.\d+\.\d+)", d.name)
        installs.append(
            {
                "dir_name": d.name,
                "install_dir": str(d.resolve()),
                "exe_path": str(exe.resolve()),
                "pe_file_version": nb.read_pe_file_version(str(exe)) if nb is not None else "",
                "build_version": m.group(1) if m else "",
            }
        )

    import os as _os

    env_eb = _os.environ.get("WEINVIEW_EBPRO_DIR", "").strip()
    if env_eb:
        _register_dir(Path(env_eb))

    # 1) 优先从 Uninstall 注册表 InstallLocation 及其同级 EBpro* 目录发现（零硬编码）
    for clue in registry_clues:
        loc = str(clue.get("install_location") or "").strip()
        if not loc:
            continue
        p_loc = Path(loc)
        _register_dir(p_loc)
        if p_loc.parent.is_dir():
            try:
                for sib in sorted(p_loc.parent.iterdir()):
                    if sib.is_dir() and "ebpro" in sib.name.lower():
                        _register_dir(sib)
            except OSError:
                pass

    # 2) 扫描 Windows 常见标准安装路径
    for cand in (Path(r"C:\EBpro"), Path(r"C:\Program Files\EBpro"), Path(r"C:\Program Files (x86)\EBpro")):
        _register_dir(cand)
    for drive in (Path("C:\\"), Path("D:\\")):
        if drive.is_dir():
            try:
                for sub in sorted(drive.iterdir()):
                    if sub.is_dir() and "ebpro" in sub.name.lower():
                        _register_dir(sub)
            except OSError:
                pass

    return registry_clues, installs


def _pick_ebpro_exe() -> dict[str, str]:
    _, installs = _discover_ebpro_installs()
    if not installs:
        raise RuntimeError("未在本机发现任何 EasyBuilder Pro 安装目录")

    def _ver_key(item: dict[str, str]) -> tuple[int, ...]:
        parts = re.findall(r"\d+", item.get("build_version") or item.get("dir_name") or "0")
        return tuple(int(p) for p in parts[:4])

    return sorted(installs, key=_ver_key, reverse=True)[0]


def parse_ebpro_compile_output(raw_output: str) -> dict[str, Any]:
    """准确解析 EBPro 6.10 编译弹窗文本（支持 '0 错误, 1 警告'、分段 '错误 :/警告 :' 列表与英文输出）。"""
    text = str(raw_output or "")
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    ui_noise = {"错误列表", "错误 :", "错误:", "警告列表", "警告 :", "警告:", "导出", "关闭", "开始编译"}
    errors_list: list[str] = []
    warnings_list: list[str] = []
    # 严禁使用 \s* 跨行匹配，防止 "窗口 90\n错误 :" 被误判为 90 错误
    summary_re = re.compile(
        r"^(?P<e>\d+)[ \t]*个?[ \t]*(?:错误|errors?)[ \t]*[,，][ \t]*(?P<w>\d+)[ \t]*个?[ \t]*(?:警告|warnings?)$",
        re.I,
    )
    line_err_re = re.compile(r"(?<!\d)(\d+)[ \t]*个?[ \t]*(?:错误|errors?)(?!\s*[:：])", re.I)
    line_warn_re = re.compile(r"(?<!\d)(\d+)[ \t]*个?[ \t]*(?:警告|warnings?)(?!\s*[:：])", re.I)

    parsed_err: int | None = None
    parsed_warn: int | None = None
    section: str | None = None

    for ln in lines:
        low = ln.lower()
        m_sum = summary_re.match(ln)
        if m_sum:
            parsed_err = int(m_sum.group("e"))
            parsed_warn = int(m_sum.group("w"))
            section = None
            continue
        if ln in ("错误 :", "错误:", "Error :", "Error:", "Errors :", "Errors:"):
            section = "error"
            continue
        if ln in ("警告 :", "警告:", "Warning :", "Warning:", "Warnings :", "Warnings:"):
            section = "warning"
            continue
        if ln in ("成功", "失败", "导出", "关闭", "错误列表", "Succeeded", "Failed", "Export", "Close"):
            section = None
            continue
        if section == "error" and re.match(r"^\d+\.\s+", ln):
            errors_list.append(ln)
            continue
        if section == "warning" and re.match(r"^\d+\.\s+", ln):
            warnings_list.append(ln)
            continue
        if ln in ui_noise:
            continue
        me = line_err_re.search(ln)
        if me:
            parsed_err = int(me.group(1))
        mw = line_warn_re.search(ln)
        if mw:
            parsed_warn = int(mw.group(1))
        if re.match(r"^\d+\.\s*\[.*\]", ln):
            if "警告" in ln or "warning" in low:
                warnings_list.append(ln)
            else:
                errors_list.append(ln)

    err_cnt = max(parsed_err if parsed_err is not None else 0, len(errors_list))
    warn_cnt = max(parsed_warn if parsed_warn is not None else 0, len(warnings_list))
    has_fail = any(ln in ("失败", "Failed") for ln in lines)
    has_ok = any(ln in ("成功", "Succeeded") for ln in lines) or (err_cnt == 0 and not has_fail and bool(lines))
    compile_ok = (err_cnt == 0) and (not has_fail) and has_ok
    return {
        "compile_ok": compile_ok,
        "error_count": err_cnt,
        "warning_count": warn_cnt,
        "errors": err_cnt if not errors_list else errors_list,
        "warnings": warn_cnt if not warnings_list else warnings_list,
        "error_details": errors_list,
        "warning_details": warnings_list,
        "raw_output": text,
    }


def _dismiss_startup_dialogs(pid: int) -> list[str]:
    """P7A-2：自动清理启动恢复、软件更新及任意标题为 EasyBuilder Pro 的 #32770 提示窗（点 IDOK=1 或 Enter）。"""
    dismissed: list[str] = []
    for hwnd, _, cls, title in _enum_top_windows(pid):
        if cls != "#32770":
            continue
        child_joined = " ".join(_enum_child_texts(hwnd))
        if any(k in title for k in ("回复工程文件", "恢复", "工程文件迁移报告", "迁移报告")) or any(k in child_joined for k in ("回复前一次", "保留其他工程")):
            dismissed.append(f"{title} | {child_joined[:120]}")
            # EBPro 6.10 的「回复工程文件 / 工程文件迁移报告」为 Qt5 嵌套对话框，WM_CLOSE 可直接关闭并放行目标工程
            USER32.PostMessageW(wintypes.HWND(hwnd), WM_CLOSE, 0, 0)
            time.sleep(0.5)
            if USER32.IsWindowVisible(wintypes.HWND(hwnd)):
                if not _click_ctrl(hwnd, CTRL_IDNO):
                    if not _click_ctrl(hwnd, 2):  # IDCANCEL
                        _send_key(hwnd, VK_ESCAPE)
                time.sleep(0.35)
            continue
        if (
            title.strip() == "EasyBuilder Pro"
            or "软件更新" in title
            or any(k in child_joined for k in ("其他路径", "最新版本", "剪贴簿"))
        ):
            dismissed.append(f"{title} | {child_joined[:120]}")
            if not _click_ctrl(hwnd, CTRL_IDOK):
                _send_key(hwnd, VK_RETURN)
            time.sleep(0.35)
            if USER32.IsWindowVisible(wintypes.HWND(hwnd)):
                if not _click_ctrl(hwnd, CTRL_IDNO):
                    _send_key(hwnd, VK_RETURN)
            time.sleep(0.35)
    return dismissed


def _wait_ebpro_project_window(pid: int, project_stem: str, timeout_s: float = 60.0):
    nb = _import_native_bridge()
    deadline = time.monotonic() + timeout_s
    dismissed: list[str] = []
    last_title = ""
    while time.monotonic() < deadline:
        dismissed.extend(_dismiss_startup_dialogs(pid))
        for w in nb.list_ebpro_windows():
            if w.pid == pid:
                last_title = w.title or ""
                if project_stem.lower() in last_title.lower():
                    time.sleep(1.5)
                    dismissed.extend(_dismiss_startup_dialogs(pid))
                    return w, dismissed
        time.sleep(0.5)
    raise RuntimeError(f"等待 EBPro 加载 {project_stem} 超时 (last_title={last_title!r})")


def _close_ebpro_and_viewer(ebpro_pid: int, viewer_hwnd: int | None = None) -> None:
    if viewer_hwnd and USER32.IsWindow(wintypes.HWND(viewer_hwnd)):
        USER32.PostMessageW(wintypes.HWND(viewer_hwnd), WM_CLOSE, 0, 0)
        _wait_closed(viewer_hwnd, timeout_s=8.0)

    nb = _import_native_bridge()
    wins = [w for w in nb.list_ebpro_windows() if w.pid == ebpro_pid]
    if wins:
        USER32.PostMessageW(wintypes.HWND(wins[0].hwnd), WM_CLOSE, 0, 0)
        deadline = time.monotonic() + 12.0
        while time.monotonic() < deadline:
            for h, _, cls, _ in _enum_top_windows(ebpro_pid):
                if cls == "#32770":
                    child_txt = " ".join(_enum_child_texts(h))
                    if any(k in child_txt for k in ("保存", "Save")):
                        _click_ctrl(h, CTRL_IDNO)
            if not any(w.pid == ebpro_pid for w in nb.list_ebpro_windows()):
                return
            time.sleep(0.4)


def _find_cmtviewer_window(timeout_s: float = 60.0) -> tuple[int, int, str] | None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        for hwnd, wpid, _, title in _enum_top_windows(None):
            if "cMT Viewer" in title and "Simulation" in title:
                return hwnd, wpid, title
        time.sleep(0.5)
    return None


def _capture_full_client_png(hwnd: int, out_png: Path) -> tuple[list[int], bool, list[int]]:
    """Per-Monitor DPI Aware V2 下截取 cMT Viewer 完整客户区（修复 599×379 裁切）。"""
    enable_per_monitor_dpi_v2()
    USER32.ShowWindow(wintypes.HWND(hwnd), SW_RESTORE)
    USER32.SetForegroundWindow(wintypes.HWND(hwnd))
    time.sleep(1.5)

    client = wintypes.RECT()
    USER32.GetClientRect(wintypes.HWND(hwnd), ctypes.byref(client))
    pt_tl = wintypes.POINT(0, 0)
    pt_br = wintypes.POINT(client.right, client.bottom)
    USER32.ClientToScreen(wintypes.HWND(hwnd), ctypes.byref(pt_tl))
    USER32.ClientToScreen(wintypes.HWND(hwnd), ctypes.byref(pt_br))

    bbox = (int(pt_tl.x), int(pt_tl.y), int(pt_br.x), int(pt_br.y))
    img = ImageGrab.grab(bbox=bbox, all_screens=True).convert("RGB")
    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_png)
    stat = ImageStat.Stat(img)
    non_blank = sum(stat.stddev) > 2.0
    return list(img.size), non_blank, list(bbox)


def _normalize_emtp_series(series: str) -> str:
    su = str(series or "").upper()
    if "TK" in su:
        return "TK"
    if "IP" in su:
        return "iP"
    if "WIFI" in su or "WI-FI" in su:
        return "wifi"
    if "IE" in su:
        return "iE"
    return ""


def _resolve_template_for_resolution(width: int, height: int, ext: str = ".cmtp", series: str = "") -> Path:
    # P7G5.5: 按容器后缀与机型系列路由，复用 assets/templates/ 现有 29 套 .emtp 与本机 EBPro 模板
    norm_ext = ".emtp" if str(ext or "").lower().endswith("emtp") else ".cmtp"
    if norm_ext == ".emtp":
        sk = _normalize_emtp_series(series)
        if sk:
            by_series = ASSETS_TEMPLATES / f"template_{sk}_{width}x{height}.emtp"
            if by_series.is_file():
                return by_series
        exact_e = ASSETS_TEMPLATES / f"template_{width}x{height}.emtp"
        if exact_e.is_file():
            return exact_e
        try:
            from ..ebpro_env_probe import probe_ebpro_environment
            target_res = f"{int(width)}x{int(height)}"
            env = probe_ebpro_environment()
            for t in env.get("templates") or []:
                if t.get("ext") == ".emtp" and t.get("resolution") == target_res:
                    tp = Path(t["path"])
                    if tp.is_file():
                        return tp
        except Exception:
            pass
        fallback_e = ASSETS_TEMPLATES / "template_800x480.emtp"
        if fallback_e.is_file():
            return fallback_e
        raise FileNotFoundError(f"未找到可用非 cMT .emtp 模板: {exact_e}")

    s_low = str(series or "").lower()
    if "cmt3169x" in s_low or (int(width) == 1920 and int(height) == 1080 and ("hdm" not in s_low)):
        cmt3169x_tpl = ASSETS_TEMPLATES / "template_cmt3169x_1920x1080.cmtp"
        if cmt3169x_tpl.is_file():
            return cmt3169x_tpl
    exact = ASSETS_TEMPLATES / f"template_{width}x{height}.cmtp"
    if exact.is_file():
        return exact
    try:
        from ..ebpro_env_probe import probe_ebpro_environment
        target_res = f"{int(width)}x{int(height)}"
        env = probe_ebpro_environment()
        for t in env.get("templates") or []:
            if t.get("ext") == ".cmtp" and t.get("resolution") == target_res:
                tp = Path(t["path"])
                if tp.is_file():
                    return tp
    except Exception:
        pass
    cmt3169x_default = ASSETS_TEMPLATES / "template_cmt3169x_1920x1080.cmtp"
    if cmt3169x_default.is_file():
        return cmt3169x_default
    fallback = ASSETS_TEMPLATES / "template_1024x600.cmtp"
    if fallback.is_file():
        return fallback
    raise FileNotFoundError(f"未找到可用官方模板: {exact}")


def _is_light_hex(hex_color: str) -> bool:
    s = str(hex_color or "").strip().lstrip("#")
    if len(s) != 6:
        return True
    try:
        r, g, b = int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
        return (0.299 * r + 0.587 * g + 0.114 * b) >= 140
    except ValueError:
        return True


# P7-D v16.2：alarm_display / event_display / trend_display / recipe_view 均通过 EmtpDocument + _write_with_mfc_sync
# 100% 离线精准直插扁平无银边真原生 Profile（0 假占位框、0 DLL、0 剪贴板）；
# history_data_display 及尚未完成差分标定的复杂控件诚实记入 pending_offline_profiles。
NATIVE_OFFLINE_KINDS: frozenset[str] = frozenset(
    {
        "text",
        "rectangle",
        "ascii_display",
        "ascii_input",
        "numeric_display",
        "numeric_input",
        "word_set",
        "set_word",
        "bit_switch",
        "toggle_switch",
        "set_bit",
        "bit_lamp",
        "word_lamp",
        "navigation",
        "function_key",
        "login_button",
        "language_switch_button",
        "alarm_display",
        "event_display",
        "history_data_display",
        "trend_display",
        "trend_card",
        "recipe_view",
        "multi_state_switch",
        "js_object",
        "operation_log_view",
    }
)

FLAT_DIRECT_INSERT_KIND_MAP: dict[str, str] = {
    "alarm_display": "alarm_display",
    "history_data_display": "history_data_display",
    "event_display": "event_display",  # P7-F2 真 pt=50 独立归位
    "trend_display": "trend_display",
    "trend_card": "trend_display",
    "recipe_view": "recipe_view",
    "ascii_display": "ascii_display",
    "ascii_input": "ascii_input",
    "js_object": "js_object",
    "operation_log_view": "operation_log_view",
}

PENDING_NATIVE_INJECTION_KINDS: frozenset[str] = frozenset(
    {
        "bar_graph",
        "bar_graph_h",
        "meter",
        "meter_display",
    }
)

REMOVED_WIDGET_KINDS: frozenset[str] = frozenset({"alarm_bar"})


def _clean_sub_text(val: Any, fallback: str = "", maxlen: int = 120) -> str:
    s = str(val if val is not None else fallback).replace("\r", " ").replace("\n", " ").replace("\0", "").strip()
    if not s:
        s = fallback
    s = "".join(ch for ch in s if ord(ch) <= 65535)
    return s[:maxlen]


_LOCAL_ADDR_RE = re.compile(
    r"^(RW_A_Bit|PLW_Bit|PRW_Bit|LW_Bit|RW_Bit|RW_A|PLB|PLW|PRW|RBI|RWI|EM(?:1[0-5]|[0-9])|LB|LW|RW)-?([0-9A-Fa-f]+)$",
    re.IGNORECASE,
)
_LOCAL_BIT_AREAS = {"LB", "PLB", "LW_BIT", "PLW_BIT", "RW_BIT", "RW_A_BIT", "PRW_BIT", "RBI"}
_LOCAL_HEX_BIT_AREAS = {"RW_BIT", "RW_A_BIT", "RBI"}
_LOCAL_DEC_BIT_AREAS = {"LW_BIT", "PLW_BIT", "PRW_BIT"}
_LOCAL_MAX_RANGES: dict[str, int] = {
    "LB": 12895,
    "PLB": 12399,
    "LW": 12900,
    "PLW": 12300,
    "RW": 524287,
    "RW_A": 65535,
    "PRW": 524287,
    "RWI": 65535,
    "LW_BIT": 1290015,
    "PLW_BIT": 1230015,
    "PRW_BIT": 52428715,
    "RW_BIT": 524287,
    "RW_A_BIT": 65535,
    "RBI": 65535,
}
_LOCAL_CANON_AREA = {
    "LB": "LB", "PLB": "PLB", "LW_BIT": "LW_Bit", "PLW_BIT": "PLW_Bit",
    "RW_BIT": "RW_Bit", "RW_A_BIT": "RW_A_Bit", "PRW_BIT": "PRW_Bit", "RBI": "RBI",
    "LW": "LW", "PLW": "PLW", "RW": "RW", "RW_A": "RW_A", "PRW": "PRW", "RWI": "RWI",
    **{f"EM{i}": f"EM{i}" for i in range(16)},
}
_MACRO_MAX_BYTES = 3072  # 单宏 3 KB 硬上限
_MODBUS_ADDR_RE = re.compile(r"^([0134][xX])-?(\d+)$")
_S7_ADDR_RE = re.compile(r"^(?:DB(\d+)\.(DBX|DBB|DBW|DBD)(\d+(?:\.[0-7])?)|([IQM])([BWD])?(\d+(?:\.[0-7])?))$", re.IGNORECASE)


def _norm_local_addr_strict(raw: Any, expect_bit: bool | None = None) -> str | None:
    """校验并规范化 Local HMI 全部 15 类内部寄存器地址（不含不存在的 RB）。"""
    s = str(raw or "").replace(" ", "").strip()
    m = _LOCAL_ADDR_RE.fullmatch(s)
    if not m:
        return None
    area_u = m.group(1).upper()
    num_s = m.group(2)
    is_bit = area_u in _LOCAL_BIT_AREAS
    if expect_bit is True and not is_bit:
        return None
    if expect_bit is False and is_bit:
        return None

    canon = _LOCAL_CANON_AREA[area_u]
    if area_u in _LOCAL_HEX_BIT_AREAS:
        if not re.fullmatch(r"[0-9A-Fa-f]+", num_s):
            return None
        word_idx = 0 if len(num_s) == 1 else int(num_s[:-1], 10)
        if word_idx > _LOCAL_MAX_RANGES[area_u]:
            return None
        return f"{canon}-{num_s.lower()}"
    if area_u in _LOCAL_DEC_BIT_AREAS:
        if not num_s.isdigit():
            return None
        val = int(num_s)
        if val > _LOCAL_MAX_RANGES[area_u]:
            return None
        bit_dd = int(num_s[-2:]) if len(num_s) >= 2 else val
        if not (0 <= bit_dd <= 15):
            return None
        return f"{canon}-{num_s}"
    if not num_s.isdigit():
        return None
    idx = int(num_s)
    max_idx = 1073741823 if area_u.startswith("EM") else _LOCAL_MAX_RANGES.get(area_u, 65535)
    if idx > max_idx:
        return None
    sep = "-" if area_u.startswith("EM") else ""
    return f"{canon}{sep}{idx}"


from ..weintek_codec.driver_reg_table import (
    format_address_str as _format_plc_address_str,
    match_driver_spec as _match_plc_driver_spec,
)


def _norm_external_plc_addr(raw: Any, device_driver: str, expect_bit: bool | None = None) -> tuple[str | None, str | None]:
    """校验外部 PLC 绝对地址（统一查 driver_reg_table.py，不再硬编码只放行 58/477）。返回 (normalized, error)。"""
    s = str(raw or "").replace(" ", "").strip()
    if not s:
        return None, "EMPTY_ADDR"
    drv = (device_driver or "").strip()
    spec = _match_plc_driver_spec(drv) if drv else None
    if spec is None and not drv:
        if _MODBUS_ADDR_RE.fullmatch(s):
            spec = _match_plc_driver_spec("modbus_tcp")
        elif _S7_ADDR_RE.fullmatch(s):
            spec = _match_plc_driver_spec("siemens_s7_1200_1500")
    if spec is None or spec.driver_id == 255:
        return None, f"UNSUPPORTED_DRIVER:{device_driver}:{s}"
    area, pure_addr, err = _format_plc_address_str(spec.key, s, expect_bit=expect_bit)
    if err or area is None or pure_addr is None:
        return None, err or f"INVALID_ADDR:{s}"
    return s, None


def validate_macro_syntax_guard(name: str, code: str) -> list[str]:
    """宏语法预检红线：拦截 else if、顶层 return、保留字 step 与单宏 > 3 KB。"""
    errors: list[str] = []
    if not code:
        return errors
    size_bytes = len(code.encode("utf-8"))
    if size_bytes > _MACRO_MAX_BYTES:
        errors.append(f"MACRO_SIZE_LIMIT: {name} 大小 {size_bytes}B 超过 3KB ({_MACRO_MAX_BYTES}B) 上限")
    # 去除注释与字符串字面量后做关键字检查
    stripped_lines: list[str] = []
    in_main = False
    for lineno, raw_line in enumerate(code.splitlines(), start=1):
        line = re.sub(r"//.*$", "", raw_line)
        line_no_str = re.sub(r'"[^"]*"', '""', line)
        if re.search(r"\belse\s+if\b", line_no_str, re.IGNORECASE):
            errors.append(f"MACRO_SYNTAX_ELSE_IF: {name}:L{lineno} 禁止使用 'else if'（EBPro 宏需拆分为 else / if 或 select case）")
        if re.search(r"\bstep\b", line_no_str, re.IGNORECASE):
            errors.append(f"MACRO_RESERVED_STEP: {name}:L{lineno} 禁止使用保留字 'step'")
        if re.match(r"^\s*macro_command\s+main\s*\(", line_no_str, re.IGNORECASE):
            in_main = True
        elif re.match(r"^\s*end\s+macro_command\b", line_no_str, re.IGNORECASE):
            in_main = False
        elif in_main and re.search(r"^\s*return\b", line_no_str, re.IGNORECASE):
            errors.append(f"MACRO_TOPLEVEL_RETURN: {name}:L{lineno} 禁止在 macro_command main() 顶层使用 return")
        stripped_lines.append(line_no_str)
    return errors


def _resolve_subsystem_addr(
    raw_addr: Any,
    device_name: str,
    driver_by_name: dict[str, str],
    *,
    expect_bit: bool | None = None,
) -> tuple[str | None, str | None, str | None]:
    """统一解析子系统地址（支持 Local HMI 15 类 + Modbus TCP + S7-1200/1500）。

    返回 (normalized_addr, resolved_device_name, error_code)。
    Fail-Closed：外部 PLC 变量若不支持，绝不静默降级为 LW/LB 假地址。
    """
    dev_clean = str(device_name or "").strip()
    is_local_dev = not dev_clean or dev_clean.lower() in ("local hmi", "local_hmi", "internal", "local")
    if is_local_dev:
        loc = _norm_local_addr_strict(raw_addr, expect_bit=expect_bit)
        if loc:
            return loc, "Local HMI", None
        # 无显式 device 时，若地址形态是外部 PLC (Modbus / S7)，按其驱动推断
        if not dev_clean:
            ext, err = _norm_external_plc_addr(raw_addr, "", expect_bit=expect_bit)
            if ext:
                inferred = "MODBUS TCP/IP" if _MODBUS_ADDR_RE.fullmatch(str(raw_addr or "").replace(" ", "")) else "Siemens S7-1200/S7-1500 (Ethernet)"
                return ext, inferred, None
        return None, None, f"BINDING_INVALID_LOCAL:{raw_addr}"

    drv = driver_by_name.get(dev_clean, dev_clean)
    if drv.lower() in ("internal", "local_hmi", "local hmi"):
        loc = _norm_local_addr_strict(raw_addr, expect_bit=expect_bit)
        return (loc, "Local HMI", None) if loc else (None, None, f"BINDING_INVALID_LOCAL:{raw_addr}")
    ext, err = _norm_external_plc_addr(raw_addr, drv, expect_bit=expect_bit)
    if ext:
        return ext, dev_clean, None
    return None, None, f"BINDING_UNSUPPORTED:{dev_clean}:{err}"


def _map_ir_subsystems_to_superebpro(ir: dict[str, Any]) -> tuple[dict[str, list[dict[str, Any]]], list[str]]:
    """P6.5-1：严格按 superebpro/project_subsystems.py 契约映射全部 7 大子系统。"""
    import ipaddress

    sub = ir.get("subsystems") or {}
    out: dict[str, list[dict[str, Any]]] = {
        "ports": [],
        "tags": [],
        "labels": [],
        "alarms": [],
        "datalogs": [],
        "recipes": [],
        "macros": [],
    }
    warnings: list[str] = []

    # 1) ports（统一查 driver_reg_table.py，不再硬编码只放行 58 / 477）
    seen_ports: set[str] = set()
    for d in ir.get("devices") or []:
        drv_raw = str(d.get("driver") or d.get("protocol") or "").strip().lower()
        if drv_raw in ("internal", "local_hmi", ""):
            continue
        spec = _match_plc_driver_spec(drv_raw)
        if spec is None or spec.driver_id == 255:
            warnings.append(f"ports: 跳过离线不支持的驱动 {drv_raw}")
            continue
        driver = spec.key
        def_port = spec.default_port
        def_station = spec.default_station
        name = _clean_sub_text(d.get("name") or d.get("id"), f"PLC_{len(out['ports']) + 1}", 60)
        if name in seen_ports:
            continue
        ip_raw = str(d.get("ip") or d.get("params", {}).get("ip") or "").strip()
        try:
            ipaddress.IPv4Address(ip_raw)
        except Exception:
            warnings.append(f"ports: {name} 缺少合法 IPv4 ({ip_raw!r})，跳过")
            continue
        try:
            port_no = int(d.get("port") or d.get("params", {}).get("port") or def_port)
            port_no = port_no if 1 <= port_no <= 65535 else def_port
        except Exception:
            port_no = def_port
        try:
            station = int(d.get("station_no") or d.get("params", {}).get("station") or def_station)
            station = station if 0 <= station <= 255 else def_station
        except Exception:
            station = def_station
        out["ports"].append({"name": name, "driver": driver, "ip": ip_raw, "port": port_no, "station": station})
        seen_ports.add(name)

    # 2) tags（已解除 Local HMI 硬编码拦截，支持 Local 15 类 + Modbus TCP + S7-1200/1500 绝对地址）
    driver_by_name = {
        str(d.get("name") or d.get("id") or "").strip(): str(d.get("driver") or d.get("protocol") or "").strip()
        for d in (ir.get("devices") or [])
    }
    seen_tags: set[str] = set()
    for t in ir.get("tags") or []:
        raw_addr = t.get("address")
        dev_name = str(t.get("device") or "").strip()
        addr, resolved_dev, err = _resolve_subsystem_addr(raw_addr, dev_name, driver_by_name)
        if not addr:
            warnings.append(f"tags: Fail-Closed 拦截地址 {raw_addr!r} ({err})")
            continue
        name = _clean_sub_text(t.get("name"), "", 60)
        if not name or name in seen_tags:
            continue
        row: dict[str, Any] = {"name": name, "address": addr}
        if resolved_dev and resolved_dev != "Local HMI":
            row["device"] = resolved_dev
        cmt = _clean_sub_text(t.get("comment"), "", 100)
        if cmt:
            row["comment"] = cmt
        out["tags"].append(row)
        seen_tags.add(name)

    # 3) labels（P7F3-1 修复：严格保留 4 语种固定槽位 [zh_CN, en_US, ko_KR, ja_JP]，严禁过滤空语种导致 LW-9134 串列）
    seen_labels: set[str] = set()
    for lbl in sub.get("strings") or []:
        name = _clean_sub_text(lbl.get("key") or lbl.get("name"), "", 60)
        if not name or name in seen_labels:
            continue
        zh = _clean_sub_text(lbl.get("zh_CN"), "", 120) or name
        en = _clean_sub_text(lbl.get("en_US"), "", 120) or zh
        ko = _clean_sub_text(lbl.get("ko_KR"), "", 120) or zh
        ja = _clean_sub_text(lbl.get("ja_JP"), "", 120) or zh
        out["labels"].append({"name": name, "texts": [zh, en, ko, ja]})
        seen_labels.add(name)

    # 4) alarms（已解除 Local HMI 硬编码拦截，支持 Modbus TCP + S7-1200/1500 绝对地址）
    for alm in sub.get("alarms") or []:
        kind_raw = str(alm.get("kind") or "").strip().lower()
        raw_addr = str(alm.get("address") or "").strip()
        dev_name = str(alm.get("device") or "").strip()
        if not kind_raw:
            up = raw_addr.upper()
            if up.startswith(("LW", "RW", "PLW", "PRW", "RWI", "EM", "3X", "4X", "MW", "MD", "IW", "QW")):
                kind_raw = "word"
            elif ".DBW" in up or ".DBD" in up or ".DBB" in up:
                kind_raw = "word"
            else:
                kind_raw = "bit"
        is_bit = kind_raw == "bit"
        addr, resolved_dev, err = _resolve_subsystem_addr(raw_addr, dev_name, driver_by_name, expect_bit=is_bit)
        if not addr:
            warnings.append(f"alarms: Fail-Closed 拦截地址 {raw_addr!r} ({err})")
            continue
        msg = _clean_sub_text(alm.get("message"), "报警事件", 120)
        if is_bit:
            row = {"kind": "bit", "address": addr, "message": msg, "trigger_on": bool(alm.get("trigger_on", True))}
            ack_raw = alm.get("ack_address")
            if ack_raw:
                ack, _ack_dev, _ack_err = _resolve_subsystem_addr(ack_raw, dev_name, driver_by_name, expect_bit=True)
                if ack:
                    row["ack_address"] = ack
        else:
            cond = str(alm.get("condition") or "gt").lower()
            if cond not in ("lt", "gt", "eq", "ne", "le", "ge"):
                cond = "gt"
            try:
                th = float(alm.get("threshold", 80))
                if not (-32768 <= th <= 65535):
                    th = 80
            except Exception:
                th = 80
            row = {"kind": "word", "address": addr, "message": msg, "condition": cond, "threshold": th}
        if resolved_dev and resolved_dev != "Local HMI":
            row["device"] = resolved_dev
        out["alarms"].append(row)

    # 5) datalogs（已解除 Local HMI 硬编码拦截，支持 Modbus TCP + S7-1200/1500 绝对地址）
    seen_dl: set[str] = set()
    for smp in sub.get("sampling") or []:
        name = _clean_sub_text(smp.get("name") or smp.get("id"), f"Log_{len(out['datalogs']) + 1}", 60)
        if name in seen_dl:
            name = f"{name}_{len(out['datalogs']) + 1}"[:60]
        raw_addr = smp.get("address") or ((smp.get("channels") or [{}])[0].get("address") if isinstance(smp.get("channels"), list) else "")
        dev_name = str(smp.get("device") or "").strip()
        addr, resolved_dev, err = _resolve_subsystem_addr(raw_addr, dev_name, driver_by_name, expect_bit=False)
        if not addr:
            warnings.append(f"datalogs: {name} Fail-Closed 拦截地址 {raw_addr!r} ({err})")
            continue
        ch_out: list[dict[str, str]] = []
        seen_ch: set[str] = set()
        for idx, ch in enumerate(smp.get("channels") or [{"name": "CH1", "type": "float32"}]):
            cname = _clean_sub_text(ch.get("name"), f"CH{idx + 1}", 40)
            if cname in seen_ch:
                cname = f"{cname}_{idx + 1}"[:40]
            ctype = str(ch.get("type") or "float32").lower()
            if ctype not in ("uint16", "int16", "uint32", "int32", "float32"):
                ctype = "float32"
            ch_out.append({"name": cname, "type": ctype})
            seen_ch.add(cname)
        if not ch_out:
            ch_out = [{"name": "CH1", "type": "float32"}]
        row = {"name": name, "address": addr, "channels": ch_out[:32]}
        if resolved_dev and resolved_dev != "Local HMI":
            row["device"] = resolved_dev
        trig_raw = smp.get("trigger_address")
        if trig_raw:
            trig, _trig_dev, _trig_err = _resolve_subsystem_addr(trig_raw, dev_name, driver_by_name, expect_bit=True)
        else:
            trig = None
        if trig:
            row["trigger_address"] = trig
        else:
            try:
                sec = float(smp.get("interval_sec") or (float(smp.get("interval_ms", 1000)) / 1000.0))
                sec = max(0.1, min(3600.0, sec))
            except Exception:
                sec = 1.0
            row["interval_sec"] = sec
        out["datalogs"].append(row)
        seen_dl.add(name)

    # 6) recipes
    seen_rcp: set[str] = set()
    for rcp in sub.get("recipes") or []:
        name = _clean_sub_text(rcp.get("name") or rcp.get("id"), f"Recipe_{len(out['recipes']) + 1}", 60)
        if name in seen_rcp:
            continue
        cols_in = rcp.get("columns") or rcp.get("fields") or []
        cols_out: list[dict[str, Any]] = []
        seen_cols: set[str] = set()
        for c in cols_in[:32]:
            if isinstance(c, str):
                cname, ctype_raw = _clean_sub_text(c, "", 40), "float32"
            else:
                cname = _clean_sub_text(c.get("name"), "", 40)
                ctype_raw = str(c.get("type") or "float32").lower()
            if not cname or cname in seen_cols:
                continue
            ctype = ctype_raw if ctype_raw in ("uint16", "int16", "uint32", "float32") else "float32"
            cols_out.append({"name": cname, "type": ctype, "decimals": 1 if ctype == "float32" else 0, "display_width": 10})
            seen_cols.add(cname)
        if not cols_out:
            continue
        recs_out: list[dict[str, Any]] = []
        for rec in (rcp.get("records") or rcp.get("rows") or [])[:1000]:
            if not isinstance(rec, dict):
                continue
            row_d: dict[str, Any] = {}
            for c in cols_out:
                raw_v = rec.get(c["name"], 0)
                try:
                    row_d[c["name"]] = float(raw_v) if c["type"] == "float32" else int(float(raw_v))
                except Exception:
                    row_d[c["name"]] = 0.0 if c["type"] == "float32" else 0
            recs_out.append(row_d)
        out["recipes"].append({"name": name, "columns": cols_out, "records": recs_out})
        seen_rcp.add(name)

    # 7) macros
    used_mids: set[int] = set()
    seen_mnames: set[str] = set()
    for idx, m in enumerate(sub.get("macros") or []):
        name = _clean_sub_text(m.get("name") or m.get("id"), f"Macro_{idx}", 60)
        if name in seen_mnames:
            name = f"{name}_{idx}"[:60]
        code = str(m.get("code") or "").replace("\0", "").strip()
        if not code:
            continue
        macro_errs = validate_macro_syntax_guard(name, code)
        if macro_errs:
            warnings.extend(macro_errs)
            continue
        raw_id = m.get("macro_id")
        try:
            mid = int(raw_id) if raw_id is not None else idx
        except Exception:
            mid = idx
        while mid in used_mids or not (0 <= mid <= 255):
            mid = (mid + 1) % 256
        out["macros"].append(
            {
                "name": name,
                "id": mid,
                "code": code[:32000],
                "run_on_init": bool(m.get("run_on_init") or m.get("trigger") == "startup"),
                "periodic": bool(m.get("periodic") or m.get("trigger") == "periodic"),
                "period_ms": max(100, min(3600000, int(m.get("period_ms") or 1000))),
            }
        )
        used_mids.add(mid)
        seen_mnames.add(name)

    return out, warnings


def _list_available_plaintext_templates() -> set[str]:
    """只读检查 WeinviewEbpro workspace/_templates 下可用的明文 .bin 原生模板。"""
    try:
        wb_root = str(WEINVIEW_EBPRO_ROOT)
        if wb_root not in sys.path:
            sys.path.insert(0, wb_root)
        from weinview_ebpro.core.template_store import TemplateStore
        return set(TemplateStore().list_available_binary_templates())
    except Exception:
        return set()


def _pick_ebpro_exe_prefer_421s() -> dict[str, str]:
    """当需要原生注入时优先选择与 ebpro_bridge_v3.dll 匹配的 Ebpro6.10.02.421s。"""
    _, installs = _discover_ebpro_installs()
    if not installs:
        raise RuntimeError("未在本机发现任何 EasyBuilder Pro 安装目录")
    for item in installs:
        if "421" in item.get("dir_name", "") or "421" in item.get("build_version", ""):
            return item
    return _pick_ebpro_exe()


def _build_widget_export_report(ir: dict[str, Any]) -> dict[str, Any]:
    """P7-1：诚实分级报告——区分离线原生控件、待 WeinviewEbpro 注入真控件、缺失明文模板控件（零假占位）。"""
    avail_tpls = _list_available_plaintext_templates()
    native_offline: list[dict[str, Any]] = []
    pending_inject: list[dict[str, Any]] = []
    missing_templates: list[dict[str, Any]] = []
    for win in ir.get("windows") or []:
        if win.get("window_group") == "system":
            continue
        wid = int(win["id"])
        for w in win.get("widgets") or []:
            k = str(w.get("kind") or "")
            if k in REMOVED_WIDGET_KINDS:
                continue
            item = {
                "window_id": wid,
                "widget_id": str(w.get("id")),
                "kind": k,
                "rect": w.get("rect"),
                "address": str(w.get("address") or ""),
                "props": w.get("props") or {},
            }
            if k in PENDING_NATIVE_INJECTION_KINDS:
                tpl_name = (
                    "trend_display" if k == "trend_card"
                    else ("meter" if k == "meter_display"
                    else ("bar_graph" if k == "bar_graph_h" else k))
                )
                item["template_name"] = tpl_name
                item["template_available"] = tpl_name in avail_tpls
                if tpl_name in avail_tpls:
                    item["reason"] = "待末端通过 WeinviewEbpro EBProNativeBridge 注入真原生模板"
                    pending_inject.append(item)
                else:
                    item["reason"] = f"模板库缺少明文 {tpl_name}.bin（未设置 WEINVIEW_TEMPLATE_VAULT_KEY），严禁生成假占位框"
                    missing_templates.append(item)
            elif k in NATIVE_OFFLINE_KINDS:
                native_offline.append(item)
            else:
                item["template_name"] = k
                item["template_available"] = k in avail_tpls
                if k in avail_tpls:
                    item["reason"] = "待末端通过 WeinviewEbpro EBProNativeBridge 注入"
                    pending_inject.append(item)
                else:
                    item["reason"] = f"缺少明文 {k}.bin，不生成假占位框"
                    missing_templates.append(item)
    return {
        "native_offline_count": len(native_offline),
        "pending_native_injection_count": len(pending_inject),
        "pending_offline_profiles_count": len(pending_inject) + len(missing_templates),
        "missing_native_templates_count": len(missing_templates),
        "fake_placeholder_count": 0,
        "native_offline_widgets": native_offline,
        "pending_native_injection": pending_inject,
        "pending_offline_profiles": pending_inject + missing_templates,
        "missing_native_templates": missing_templates,
    }


def _map_ir_to_superebpro_spec(ir: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """将 Canonical HMI IR v1（跳过 system 窗口，normal+popup 顺序平铺 + 高对比显色修复）映射为 superebpro.project.v1。"""
    norm = normalize_ir(ir)
    proj = norm["project"]
    pages: list[dict[str, Any]] = []
    sampling_channels: list[dict[str, Any]] = []

    # 1) 过滤只读系统窗口，收集 normal + popup 按正常 EBPro 窗口号顺序平铺（10, 11, 12, ...）
    exportable: list[dict[str, Any]] = [
        win for win in norm["windows"] if win.get("window_group") != "system"
    ]
    exportable.sort(key=lambda w: (0 if w.get("window_group", "normal") == "normal" else 1, int(w["id"])))

    # 仅保留 10..49 合法 EBPro 导出编号（若 popup 为 50 则顺延分配至 16 等紧邻号）
    id_map: dict[int, int] = {}
    used_ids: set[int] = set()
    next_id = 10
    for win in exportable:
        orig_id = int(win["id"])
        if 10 <= orig_id <= 49 and orig_id not in used_ids:
            new_id = orig_id
        else:
            while next_id in used_ids:
                next_id += 1
            new_id = next_id
        id_map[orig_id] = new_id
        used_ids.add(new_id)

    # 识别 IR 中已显式配置通讯端点（IP 或串口）的绝对地址/串口 PLC 设备（排除符号型 535/627/277/445/121 与无端点导入占位设备，后者继续严格 Fail-Closed）
    _SYMBOLIC_DIDS = {121, 277, 445, 535, 627}
    abs_plc_devs: dict[str, str] = {}
    for _dev in norm.get("devices") or []:
        _dname = str(_dev.get("name") or _dev.get("id") or "").strip()
        if not _dname or _dname.lower() in ("local hmi", "local_hmi", "internal", "local"):
            continue
        _did_raw = _dev.get("driver_id")
        if _did_raw is not None and int(_did_raw) in _SYMBOLIC_DIDS:
            continue
        _drv_ref = _did_raw if _did_raw is not None else (_dev.get("driver") or _dev.get("protocol") or "")
        _spec = _match_plc_driver_spec(str(_drv_ref))
        if _spec is None or _spec.driver_id == 255 or _spec.driver_id in _SYMBOLIC_DIDS:
            continue
        _params = _dev.get("params") if isinstance(_dev.get("params"), dict) else {}
        _has_ip = bool(str(_dev.get("ip") or _params.get("ip") or "").strip())
        _has_serial = bool(_dev.get("com_port") or _params.get("com_port") or str(_dev.get("interface") or _params.get("interface") or "").lower() == "serial")
        if _has_ip or _has_serial or _spec.driver_id == 54:
            abs_plc_devs[_dname] = _spec.key

    for win in exportable:
        orig_id = int(win["id"])
        wid = id_map[orig_id]
        win_bg = str(win.get("background") or "#F3F6FA")
        light_bg = _is_light_hex(win_bg)
        default_text_fg = "#0F172A" if light_bg else "#F8FAFC"
        default_card_bg = "#FFFFFF" if light_bg else "#1E293B"
        default_card_bd = "#CBD5E1" if light_bg else "#334155"
        default_val_bg = "#E2E8F0" if light_bg else "#0B1120"
        default_val_fg = "#005BAC" if light_bg else "#38BDF8"

        eb_objs: list[dict[str, Any]] = []
        for w in win.get("widgets") or []:
            if w.get("hidden"):
                continue
            kind = w["kind"]
            cid = str(w["id"])
            rect = [int(v) for v in w["rect"]]
            props = w.get("props") or {}
            addr = str(w.get("address") or "").strip()
            dev_name = str(
                w.get("device")
                or (w.get("binding") or {}).get("device")
                or props.get("device")
                or "Local HMI"
            ).strip()
            is_external_dev = bool(dev_name and dev_name.lower() != "local hmi")
            is_symbolic = bool((w.get("binding") or {}).get("symbolic") or props.get("symbolic"))
            _is_bit_kind = kind in ("bit_switch", "bit_lamp", "toggle_switch", "set_bit")
            _a_up = addr.upper().replace(" ", "")
            if is_external_dev or is_symbolic:
                if (not is_symbolic) and (dev_name in abs_plc_devs) and addr:
                    _ext_ok, _ext_err = _norm_external_plc_addr(addr, abs_plc_devs[dev_name], expect_bit=_is_bit_kind)
                    if _ext_ok and not _ext_err:
                        # 已显式配置端点且地址合法的绝对地址/串口 PLC 控件交由 plc_driver_builder 统一装配
                        continue
                # V2-Phase3A-Fix Fail-Closed：严禁将未声明/无端点/非法地址或符号型外部 PLC 设备静默洗成 LB0/LW0！
                if addr and kind in (
                    "numeric_display", "numeric_input", "word_set", "set_word",
                    "multi_state_switch", "bit_switch", "bit_lamp", "toggle_switch", "set_bit",
                ):
                    raise ValueError(
                        f"FAIL_CLOSED_UNSUPPORTED_PLC_EXPORT: 控件 {cid} (W{wid}) 绑定外部设备 "
                        f"{dev_name!r} 地址 {addr!r}；当前 superebpro.project_generate 路径无法写入真实 "
                        "PLC CPortObject 与符号表，禁止静默降级为 Local HMI LB0/LW0。"
                        "请改用 --seed-cmtp 保真种子工程通道。"
                    )
            elif _a_up.startswith(("LW-", "LB-")):
                addr = _a_up[:2] + _a_up[3:]
            elif ":" not in _a_up and not (
                (_a_up.startswith("LB") and _a_up[2:].isdigit())
                or (_a_up.startswith("LW") and _a_up[2:].isdigit())
            ):
                _digits = "".join(ch for ch in _a_up.split(".")[0] if ch.isdigit())
                addr = (f"LB{_digits}" if _is_bit_kind else f"LW{_digits}") if _digits else ("LB0" if _is_bit_kind else "LW0")
            if (not is_external_dev and not is_symbolic):
                if _is_bit_kind and addr.upper().startswith("LW") and addr[2:].isdigit():
                    addr = f"LB{addr[2:]}"
                elif (not _is_bit_kind) and kind in ("numeric_display", "numeric_input", "word_set") and addr.upper().startswith("LB") and addr[2:].isdigit():
                    addr = f"LW{addr[2:]}"

            if kind == "rectangle":
                eb_objs.append(
                    {
                        "id": cid,
                        "type": "rectangle",
                        "rect": rect,
                        "fill_color": props.get("fill_color", default_card_bg),
                        "border_color": props.get("border_color", default_card_bd),
                        "filled": bool(props.get("filled", True)),
                        "line_width": int(props.get("line_width", 1)),
                        "corner_radius": int(props.get("corner_radius", 4)),
                    }
                )
            elif kind == "text":
                raw_t = "".join(ch if (ord(ch) <= 0xFFFF and ch not in "\r\n\0") else " " for ch in str(props.get("text", cid)))
                raw_t = " ".join(raw_t.split())[:120]
                if not raw_t:
                    continue
                eb_objs.append(
                    {
                        "id": cid,
                        "type": "text",
                        "rect": rect,
                        "text": raw_t,
                        "font_size": int(props.get("font_size", 16)),
                        "text_color": props.get("text_color", default_text_fg),
                        "bold": bool(props.get("bold", False)),
                    }
                )
            elif kind == "numeric_display":
                eb_objs.append(
                    {
                        "id": cid,
                        "type": "numeric_display",
                        "rect": rect,
                        "address": addr or "LW0",
                        "data_format": int(props.get("data_format", 6)),
                        "int_digits": int(props.get("int_digits", 4)),
                        "frac_digits": int(props.get("frac_digits", 1)),
                        "font_size": int(props.get("font_size", 20)),
                        "text_color": props.get("text_color", default_val_fg),
                        "bg_color": props.get("bg_color", default_val_bg),
                        "flat": True,
                        "bold": True,
                        "align": 1,
                    }
                )
            elif kind == "numeric_input":
                eb_objs.append(
                    {
                        "id": cid,
                        "type": "numeric_input",
                        "rect": rect,
                        "address": addr or "LW10",
                        "data_format": int(props.get("data_format", 6)),
                        "int_digits": int(props.get("int_digits", 4)),
                        "frac_digits": int(props.get("frac_digits", 1)),
                        "low_limit": props.get("low_limit", 0),
                        "high_limit": props.get("high_limit", 9999),
                        "font_size": int(props.get("font_size", 18)),
                        "text_color": props.get("text_color", default_text_fg),
                        "bg_color": props.get("bg_color", default_card_bg),
                        "flat": True,
                        "bold": True,
                        "align": 1,
                    }
                )
            elif kind in ("word_set", "set_word", "multi_state_switch"):
                eb_objs.append(
                    {
                        "id": cid,
                        "type": "word_set",
                        "rect": rect,
                        "address": addr or "LW20",
                        "value": props.get("value", 1),
                        "label": str(props.get("label", props.get("on_text", "设定")))[:120],
                        "font_size": int(props.get("font_size", 16)),
                        "text_color": props.get("text_color", "#FFFFFF"),
                        "bg_color": props.get("bg_color", "#005BAC"),
                        "bold": True,
                        "align": 1,
                    }
                )
            elif kind in ("bit_switch", "toggle_switch", "set_bit"):
                eb_objs.append(
                    {
                        "id": cid,
                        "type": "bit_switch",
                        "rect": rect,
                        "address": addr or "LB100",
                        "style": 4,
                        "off_text": str(props.get("off_text", props.get("label", "开启")))[:120],
                        "on_text": str(props.get("on_text", props.get("label", "运行中")))[:120],
                        "off_color": props.get("off_color", "#16A34A"),
                        "on_color": props.get("on_color", "#DC2626"),
                        "font_size": int(props.get("font_size", 16)),
                        "text_color": props.get("text_color", "#FFFFFF"),
                        "bold": True,
                        "align": 1,
                    }
                )
            elif kind in ("bit_lamp", "word_lamp"):
                eb_objs.append(
                    {
                        "id": cid,
                        "type": "bit_lamp",
                        "rect": rect,
                        "address": addr or ("LB10" if kind == "bit_lamp" else "LW10"),
                        "off_text": str(props.get("off_text", "待机"))[:120],
                        "on_text": str(props.get("on_text", "运行"))[:120],
                        "off_color": props.get("off_color", "#475569"),
                        "on_color": props.get("on_color", "#22C55E"),
                        "font_size": int(props.get("font_size", 14)),
                        "text_color": props.get("text_color", "#FFFFFF"),
                        "bold": True,
                        "align": 1,
                    }
                )
            elif kind in ("navigation", "function_key", "login_button", "language_switch_button"):
                if kind == "language_switch_button":
                    eb_objs.append(
                        {
                            "id": cid,
                            "type": "word_set",
                            "rect": rect,
                            "address": "LW9134",
                            "value": int(props.get("lang_index", 0)),
                            "label": str(props.get("label", "语言切换"))[:120],
                            "font_size": int(props.get("font_size", 14)),
                            "text_color": props.get("text_color", "#FFFFFF"),
                            "bg_color": props.get("bg_color", "#0A74DA"),
                            "bold": True,
                            "align": 1,
                        }
                    )
                else:
                    raw_target = 70 if kind == "login_button" else int(props.get("target_window", orig_id))
                    mapped_target = 70 if kind == "login_button" else id_map.get(raw_target, wid)
                    eb_objs.append(
                        {
                            "id": cid,
                            "type": "navigation",
                            "rect": rect,
                            "target_window": mapped_target,
                            "label": str(props.get("label", "用户登录" if kind == "login_button" else "切换画面"))[:120],
                            "font_size": int(props.get("font_size", 15)),
                            "text_color": props.get("text_color", "#FFFFFF"),
                            "bg_color": props.get("bg_color", "#005BAC"),
                            "bold": True,
                            "align": 1,
                        }
                    )
            elif kind in FLAT_DIRECT_INSERT_KIND_MAP:
                # P7-D v16.2：alarm_display / event_display / trend_display / recipe_view 统一在
                # ebpro_project_generate() 之后通过 EmtpDocument + _write_with_mfc_sync 精准直插扁平真原生 Profile，
                # 彻底避免写入旧 3D 银边 alarm_display 或任何假占位框。
                if kind in ("trend_display", "trend_card"):
                    sampling_channels.append(
                        {"widget_id": cid, "title": str(props.get("title", "趋势监控"))[:120], "address": addr or "LW100", "window_id": wid}
                    )
                continue
            elif kind in PENDING_NATIVE_INJECTION_KINDS or kind in REMOVED_WIDGET_KINDS:
                # P7-1 红线：严禁向 .cmtp 写入 DW 矩形 + TX 文字假占位框！
                # 所有复杂原生控件统一交由 P7-2 WeinviewEbpro EBProNativeBridge 真原生模板注入；
                # 缺失明文 .bin 的诚实列入 missing_native_templates。
                if kind in ("trend_display", "trend_card"):
                    sampling_channels.append(
                        {"widget_id": cid, "title": str(props.get("title", "趋势监控"))[:120], "address": addr or "LW100", "window_id": wid}
                    )
                continue
            elif kind in ("ascii_display", "ascii_input"):
                # P7F-1：真原生 ASCII 显示/输入控件（PART_ASCII_DISPLAY=32 / PART_ASCII_INPUT=31）
                # 统一在 ebpro_project_generate() 之后经 EmtpDocument 调用 CPartObject.make_ascii_* 精准直插
                continue
            elif kind in (
                "picture", "picture_view", "svg_artwork", "ellipse", "line",
                "option_list", "slider",
                "pie_chart", "js_object", "pdf_reader", "media_player", "video_in",
            ):
                # 仅对基础几何图元（ellipse/line）保留矢量形状，其余复杂控件不伪造假占位框
                if kind not in ("ellipse", "line"):
                    continue
                x1, y1, x2, y2 = rect
                card_bg = props.get("fill_color") or props.get("bg_color") or default_card_bg
                card_bd = props.get("border_color") or default_card_bd
                radius = min(max(0, (x2 - x1) // 2), max(0, (y2 - y1) // 2)) if kind == "ellipse" else 0
                eb_objs.append(
                    {
                        "id": f"{cid}_shape",
                        "type": "rectangle",
                        "rect": [x1, y1, x2, y2],
                        "fill_color": card_bg,
                        "border_color": card_bd,
                        "filled": kind != "line",
                        "line_width": 1,
                        "corner_radius": radius,
                    }
                )

        pages.append(
            {
                "id": wid,
                "title": str(win.get("title", f"画面 {wid}"))[:120],
                "background": win_bg,
                "mode": "replace",
                "objects": eb_objs,
            }
        )

    startup_mapped = id_map.get(int(proj.get("startup_window", 10)), 10)
    mapped_sub, _sub_warns = _map_ir_subsystems_to_superebpro(ir)
    spec: dict[str, Any] = {
        "schema": "superebpro.project.v1",
        "project_title": re.sub(r"[^\w\u4e00-\u9fff_-]", "_", str(proj.get("title", "StudioProject")))[:40] or "StudioProject",
        "startup_window": startup_mapped,
        "pages": pages,
    }
    if any(mapped_sub.values()):
        spec["subsystems"] = mapped_sub
    return spec, sampling_channels


class WeintekEbproPlugin(BrandDriverPlugin):
    descriptor = BrandDescriptor(
        brand_id="weintek_ebpro",
        display_name="威纶通 EasyBuilder Pro",
        editable_exts=(".cmtp", ".emtp"),
        runtime_exts=(".cxob", ".exob"),
        status="ready",
        capabilities=("scan_models", "import", "export", "compile", "simulate"),
    )

    def scan_models(self) -> dict[str, Any]:
        registry_clues, installs = _discover_ebpro_installs()
        index_path = ASSETS_TEMPLATES / "index.json"
        templates: list[dict[str, Any]] = []
        if index_path.is_file():
            data = json.loads(index_path.read_text(encoding="utf-8"))
            templates = data.get("entries") or []
        resolutions = sorted({str(t.get("resolution")) for t in templates if t.get("resolution")})
        return {
            "brand_id": self.descriptor.brand_id,
            "registry_clues": registry_clues,
            "installs": installs,
            "template_count": len(templates),
            "resolutions": resolutions,
            "models": templates,
        }

    def import_project(self, file_path: Path) -> dict[str, Any]:
        """优先 superebpro.project_scan；遇 WTK74 / CDataLog v2 优雅降级不崩溃（解决 P0 技术债 #2）。"""
        p = Path(file_path).resolve()
        if not p.is_file():
            raise FileNotFoundError(f"工程文件不存在: {p}")

        # 通过子进程调用 superebpro 独立环境
        code = f"""
import json, re
from superebpro import alarm_profile, direct, parser_compat, project_builder
from superebpro.server import ebpro_project_inspect, ebpro_project_scan

def _scan_with_tolerant_alarm(p):
    import struct
    from emtp_toolkit.carchive import CArchiveReader
    from emtp_toolkit.objects import CBaseObjectData, CPartObject
    _orig = alarm_profile.try_read
    _orig_d = CPartObject.deserialize_from
    def _tolerant(obj, reader):
        if not reader.remaining or reader._buf[reader.pos] != 38:
            return False
        start = reader.pos
        try:
            return _orig(obj, reader)
        except ValueError:
            if reader.archive_version != 492 or reader.remaining < 716:
                raise
            reader.pos = start
            reader.read_bytes(716)
            obj.part_type = 38
            obj.is_wtk_object = False
            obj.use_label_lib = 0
            obj.base = CBaseObjectData.read_from(reader, use_label_lib=0)
            if obj.base.obj_type == 38 and reader.remaining >= 1:
                reader.read_u8()
            obj._raw_payload = bytes(reader._buf[start:reader.pos])
            obj._raw_nested_cobjects = []
            obj._alarm_profile = True
            return True
    def _tolerant_deserialize(obj, ar):
        if ar.remaining and ar._buf[ar.pos] == 74:
            body = ar.pos
            try:
                return _orig_d(obj, ar)
            except Exception:
                ar.pos = body
                obj.part_type = ar.read_u8()
                ar.read_u16(); ar.read_u16()
                obj._read_eb_mini_header(ar)
                ar.read_bytes(8 + 155)
                buf = bytes(ar._buf[ar.pos:ar.pos + 1024])
                cur = ar.pos
                if len(buf) >= 16 and buf[:2] == bytes.fromhex("0500"):
                    flen = int.from_bytes(buf[14:16], "little")
                    if 0 <= flen <= 64 and 14 + 2 + flen + 6 <= len(buf):
                        ar.pos = cur + 14 + 2 + flen + 6
                        obj._raw_payload = bytes(ar._buf[body:ar.pos])
                        obj._raw_nested_cobjects = []
                        return
                nxt = buf.find(bytes.fromhex("0180"))
                while nxt != -1:
                    pt_next = buf[nxt + 2] if nxt + 2 < len(buf) else -1
                    if pt_next in (21, 22, 23, 24, 25, 26, 29, 30, 31, 32, 33, 38, 41, 45, 48, 50, 57, 64, 67, 69, 74, 104, 112):
                        ar.pos = cur + nxt
                        obj._raw_payload = bytes(ar._buf[body:ar.pos])
                        obj._raw_nested_cobjects = []
                        return
                    nxt = buf.find(bytes.fromhex("0180"), nxt + 2)
                raise
        return _orig_d(obj, ar)
    def _recover_rect_from_raw(raw, pt, cw, ch):
        if not raw:
            return None
        if pt in (69, 104) and len(raw) >= 52:
            x1, y1, x2, y2 = struct.unpack_from("<4h", raw, 44)
            if 0 <= x1 < x2 <= max(cw + 16, 4000) and 0 <= y1 < y2 <= max(ch + 16, 4000):
                return [int(x1), int(y1), int(x2), int(y2)]
        for off in range(0, max(0, len(raw) - 24)):
            if raw[off] == pt:
                try:
                    rr = CArchiveReader(raw[off:], archive_version=492)
                    rr.is_cmt_model = True
                    bb = CBaseObjectData.read_from(rr, use_label_lib=0)
                    if bb.obj_type == pt and 0 <= bb.rect[0] < bb.rect[2] <= max(cw + 16, 4000) and 0 <= bb.rect[1] < bb.rect[3] <= max(ch + 16, 4000):
                        return [int(v) for v in bb.rect]
                except Exception:
                    pass
        return None
    from contextlib import contextmanager as _cm
    _orig_compat = parser_compat.compatibility
    @_cm
    def _tolerant_compat(records=None):
        with _orig_compat(records) as ev:
            _wrapped_d = CPartObject.deserialize_from
            def _td(obj, ar):
                if ar.remaining and ar._buf[ar.pos] == 74:
                    body = ar.pos
                    try:
                        return _wrapped_d(obj, ar)
                    except Exception:
                        ar.pos = body
                        obj.part_type = ar.read_u8()
                        ar.read_u16(); ar.read_u16()
                        obj._read_eb_mini_header(ar)
                        ar.read_bytes(8 + 155)
                        buf = bytes(ar._buf[ar.pos:ar.pos + 1024])
                        cur = ar.pos
                        if len(buf) >= 16 and buf[:2] == bytes.fromhex("0500"):
                            flen = int.from_bytes(buf[14:16], "little")
                            if 0 <= flen <= 64 and 14 + 2 + flen + 6 <= len(buf):
                                ar.pos = cur + 14 + 2 + flen + 6
                                obj._raw_payload = bytes(ar._buf[body:ar.pos])
                                obj._raw_nested_cobjects = []
                                return
                        nxt = buf.find(bytes.fromhex("0180"))
                        while nxt != -1:
                            pt_next = buf[nxt + 2] if nxt + 2 < len(buf) else -1
                            if pt_next in (21, 22, 23, 24, 25, 26, 29, 30, 31, 32, 33, 38, 41, 45, 48, 50, 57, 64, 67, 69, 74, 104, 112):
                                ar.pos = cur + nxt
                                obj._raw_payload = bytes(ar._buf[body:ar.pos])
                                obj._raw_nested_cobjects = []
                                return
                            nxt = buf.find(bytes.fromhex("0180"), nxt + 2)
                        raise
                return _wrapped_d(obj, ar)
            CPartObject.deserialize_from = _td
            yield ev
    alarm_profile.try_read = _tolerant
    parser_compat.try_read = _tolerant
    parser_compat.compatibility = _tolerant_compat
    project_builder.compatibility = _tolerant_compat
    try:
        res = project_builder.inspect(p)
        cw, ch = (res.get("canvas") or [1920, 1080])[:2]
        _, _, doc, _ = project_builder._load(p)
        for sw in (res.get("windows") or []):
            wid = int(sw.get("id", -1))
            if not (10 <= wid < 50):
                continue
            win = doc.get_window(wid)
            if not win:
                continue
            raw_objs = [o for ly in (win.layers or []) for o in (ly.objects or [])]
            for i, odict in enumerate(sw.get("objects") or []):
                rect = odict.get("rect")
                pt = odict.get("part_type")
                if rect == [0, 0, 100, 40] and pt in (38, 41, 67, 69, 104) and i < len(raw_objs):
                    raw = getattr(raw_objs[i], "_raw_payload", None) or b""
                    rec = _recover_rect_from_raw(raw, int(pt), int(cw), int(ch))
                    if rec:
                        odict["rect"] = rec
        return res
    finally:
        alarm_profile.try_read = _orig
        parser_compat.try_read = _orig
        parser_compat.compatibility = _orig_compat
        project_builder.compatibility = _orig_compat
        CPartObject.deserialize_from = _orig_d

def _clean_text(s):
    if not s:
        return ""
    s = str(s).replace("\ufffd", "")
    s = "".join(ch for ch in s if ch >= " " or ch in ("\t",))
    return s.strip()

def _scan_layers_direct(p):
    from emtp_toolkit.carchive import CArchiveReader
    from emtp_toolkit.objects import CBaseObjectData
    import struct
    _, _, stream, meta = direct.unpack(p)
    ver = int((meta or {{}}).get("format") or (meta or {{}}).get("version_num") or 492)
    is_cmt = str(p).lower().endswith(".cmtp")
    markers = [
        bytes.fromhex("0700") + b"Layer 1",
        bytes.fromhex("0800") + "阶层 1".encode("utf-8"),
        bytes.fromhex("0800") + "图层 1".encode("utf-8"),
        bytes.fromhex("0800") + "圖層 1".encode("utf-8"),
    ]
    hits = []
    for mk in markers:
        pos = 0
        while True:
            idx = stream.find(mk, pos)
            if idx == -1:
                break
            hits.append(idx)
            pos = idx + len(mk)
    hits.sort()
    dedup = []
    for h in hits:
        if not dedup or h - dedup[-1] >= 64:
            dedup.append(h)
    if not dedup:
        return {{"canvas": [1024, 600], "windows": [], "skipped_objects": 0, "stage": "layer_direct"}}

    # First pass: detect canvas resolution from pt=45 background plates
    cw, ch = 1024, 600
    res_counts = {{}}
    known_pts = set(range(1, 121))
    obj_sig = bytes.fromhex("0180")
    for li, start in enumerate(dedup):
        end = dedup[li + 1] if li + 1 < len(dedup) else len(stream)
        seg = stream[start:end]
        p_pos = seg.find(obj_sig + bytes([45]))
        if p_pos != -1:
            chunk = seg[p_pos:min(len(seg), p_pos + 1600)]
            for off in range(2, min(len(chunk) - 24, 600)):
                if chunk[off] == 45:
                    try:
                        rr = CArchiveReader(chunk[off:], archive_version=ver)
                        rr.is_cmt_model = is_cmt
                        bb = CBaseObjectData.read_from(rr, use_label_lib=0)
                        if bb.obj_type == 45:
                            w = int(bb.rect[2]) - int(bb.rect[0]) + 1
                            h = int(bb.rect[3]) - int(bb.rect[1]) + 1
                            if w in (480, 640, 800, 1024, 1280, 1366, 1440, 1600, 1920) and h in (272, 480, 600, 720, 768, 800, 900, 1080):
                                res_counts[(w, h)] = res_counts.get((w, h), 0) + 1
                                break
                    except Exception:
                        pass
    if res_counts:
        cw, ch = max(res_counts.items(), key=lambda kv: kv[1])[0]

    # Second pass: decode objects per layer slice
    windows = []
    total_skipped = 0
    next_wid = 10
    for li, start in enumerate(dedup):
        end = dedup[li + 1] if li + 1 < len(dedup) else len(stream)
        seg = stream[start:end]
        # Skip system-style layers at tail? We collect all non-empty slices, keeping business windows cleanly
        objs = []
        skipped_here = 0
        # Find all 0x01 0x80 <pt> object markers
        opos = 0
        markers_in_seg = []
        while True:
            idx = seg.find(obj_sig, opos)
            if idx == -1 or idx + 3 > len(seg):
                break
            pt = seg[idx + 2]
            if pt in known_pts and (idx + 6 <= len(seg)):
                markers_in_seg.append((idx, pt))
            opos = idx + 2
        if not markers_in_seg:
            continue
        for mi, (o_idx, pt) in enumerate(markers_in_seg):
            if pt == 45:
                continue
            o_end = markers_in_seg[mi + 1][0] if mi + 1 < len(markers_in_seg) else min(len(seg), o_idx + 4096)
            chunk = seg[o_idx:min(o_end, o_idx + 4096)]
            rect = None
            txt = ""
            # Fast path: CBaseObjectData
            if pt in (21, 22, 23, 24, 25, 26, 29, 30, 31, 32, 33, 38, 41, 48, 50, 57, 64, 67, 69, 74, 104, 112):
                lim = min(len(chunk) - 24, 1200)
                for off in range(3, max(3, lim)):
                    if chunk[off] == pt:
                        try:
                            rr = CArchiveReader(chunk[off:], archive_version=ver)
                            rr.is_cmt_model = is_cmt
                            bb = CBaseObjectData.read_from(rr, use_label_lib=0)
                            if bb.obj_type == pt:
                                r = [int(v) for v in bb.rect]
                                if 0 <= r[0] < r[2] <= max(cw + 16, 4000) and 0 <= r[1] < r[3] <= max(ch + 16, 3000) and (r[2] - r[0]) >= 4 and (r[3] - r[1]) >= 4:
                                    rect = r
                                    for lb in (getattr(bb, "state_labels", None) or []):
                                        cand = _clean_text(getattr(lb, "text", ""))
                                        if cand:
                                            txt = cand
                                            break
                                    break
                        except Exception:
                            pass
            if rect is None and pt in (69, 104) and len(chunk) >= 54:
                for off_r in (44, 46, 48):
                    if off_r + 8 <= len(chunk) - 2:
                        r = list(struct.unpack_from("<4h", chunk, off_r + 2))
                        if 0 <= r[0] < r[2] <= max(cw + 16, 4000) and 0 <= r[1] < r[3] <= max(ch + 16, 3000) and (r[2] - r[0]) >= 20 and (r[3] - r[1]) >= 20:
                            rect = [int(v) for v in r]
                            break
            if rect is None:
                skipped_here += 1
                continue
            objs.append({{
                "part_type": int(pt),
                "rect": rect,
                "text": txt,
                "primary_address": "",
            }})
        total_skipped += skipped_here
        if not objs:
            continue
        # Only keep plausible business windows (filter out tiny/system duplicates when already have many? No, keep all non-empty slices)
        wid = next_wid
        next_wid += 1
        if next_wid == 50:
            next_wid = 100
        windows.append({{
            "id": wid,
            "title": f"窗口 {{wid}}",
            "objects": objs,
            "skipped_objects": skipped_here,
        }})
    return {{"canvas": [int(cw), int(ch)], "windows": windows, "skipped_objects": int(total_skipped), "stage": "layer_direct", "layer_count": len(dedup)}}

path = {str(p)!r}
out = {{"inspect": ebpro_project_inspect(path), "skipped_objects": 0, "stage": "strict"}}
try:
    out["scan"] = ebpro_project_scan(path)
    out["degraded"] = False
except Exception as exc:
    msg = str(exc).strip().splitlines()[-1]
    stage2_ok = False
    try:
        s2 = _scan_with_tolerant_alarm(path)
        s2_user_objs = sum(len(w.get("objects") or []) for w in (s2.get("windows") or []) if 10 <= int(w.get("id", -1)) < 50)
        if s2_user_objs > 0:
            out["scan"] = s2
            out["degraded"] = False
            out["stage"] = "tolerant_emtp"
            out["stage1_error"] = msg
            stage2_ok = True
        else:
            msg = f"{{msg}} (Stage 2 returned 0 user widgets)"
    except Exception as exc2:
        msg = f"{{msg}} | Stage2: {{str(exc2).strip().splitlines()[-1]}}"
    if not stage2_ok:
        try:
            s3 = _scan_layers_direct(path)
            if (s3.get("windows") or []):
                out["scan"] = s3
                out["degraded"] = False
                out["stage"] = "layer_direct"
                out["skipped_objects"] = int(s3.get("skipped_objects") or 0)
                out["stage1_error"] = msg
            else:
                out["degraded"] = True
                out["scan_error"] = msg
        except Exception as exc3:
            out["degraded"] = True
            out["scan_error"] = f"{{msg}} | Stage3: {{str(exc3).strip().splitlines()[-1]}}"
print(json.dumps(out, ensure_ascii=False))
"""
        proc = subprocess.run(
            [str(SUPEREBPRO_PY), "-"],
            input=code,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"导入工程失败: {(proc.stderr or proc.stdout).strip()[-400:]}")

        payload = json.loads(proc.stdout.strip().splitlines()[-1])
        inspect_info = payload.get("inspect") or {}
        warnings: list[str] = []
        ir = make_empty_ir(
            title=p.stem,
            brand=self.descriptor.brand_id,
            width=1024,
            height=600,
            version_family=str(inspect_info.get("version") or "6.10.02")[:7],
        )

        if not payload.get("degraded"):
            scan = payload["scan"]
            cw, ch = (scan.get("canvas") or [1024, 600])[:2]
            ir["project"]["resolution"] = {"width": int(cw), "height": int(ch)}

            from ..system_windows_loader import _extract_clean_address
            from ..ir_schema import DEFAULT_SYSTEM_WINDOWS
            import ast as _ast

            def _extract_dev_and_addr(raw_pa: Any) -> tuple[str, str]:
                addr_clean = _extract_clean_address(raw_pa)
                dev_name = "Local HMI"
                if isinstance(raw_pa, dict):
                    dev_name = str(raw_pa.get("device") or "Local HMI")
                elif isinstance(raw_pa, str) and raw_pa.strip().startswith("{"):
                    try:
                        d_obj = _ast.literal_eval(raw_pa.strip())
                        if isinstance(d_obj, dict) and d_obj.get("device"):
                            dev_name = str(d_obj["device"])
                    except Exception:
                        pass
                return dev_name, addr_clean

            def _map_pt_to_widget(pt: Any, txt: str, addr: str) -> tuple[str, dict[str, Any]]:
                if pt == 21:
                    return "text", {"text": txt or "", "font_size": 15, "text_color": "#0F172A"}
                if pt in (23, 25, 26, 33):
                    return "bit_switch", {"off_text": txt or addr or "按钮", "on_text": txt or addr or "按钮", "off_color": "#005BAC", "text_color": "#FFFFFF", "font_size": 14}
                if pt == 24:
                    return "bit_lamp", {"off_text": txt or addr or "指示灯", "on_text": txt or addr or "指示灯", "off_color": "#475569", "text_color": "#FFFFFF", "font_size": 13}
                if pt == 29:
                    return "numeric_display", {"bg_color": "#FFFFFF", "border_color": "#94A3B8", "text_color": "#005BAC", "font_size": 15}
                if pt == 30:
                    return "numeric_input", {"bg_color": "#FFFFFF", "border_color": "#005BAC", "text_color": "#0F172A", "font_size": 15}
                if pt == 31:
                    return "ascii_input", {"bg_color": "#FFFFFF", "border_color": "#005BAC", "text_color": "#0F172A", "font_size": 14}
                if pt == 32:
                    return "ascii_display", {"bg_color": "#F8FAFC", "border_color": "#CBD5E1", "text_color": "#0F172A", "font_size": 14}
                if pt == 38:
                    return "alarm_display", {"bg_color": "#FFFFFF", "border_color": "#005BAC"}
                if pt == 41:
                    return "trend_display", {"bg_color": "#FFFFFF", "border_color": "#005BAC", "title": txt or "趋势曲线"}
                if pt == 50:
                    return "event_display", {"bg_color": "#FFFFFF", "border_color": "#005BAC"}
                if pt == 57:
                    return "history_data_display", {"bg_color": "#FFFFFF", "border_color": "#005BAC"}
                if pt == 67:
                    return "recipe_view", {"bg_color": "#FFFFFF", "border_color": "#005BAC"}
                if pt == 69:
                    return "operation_log_view", {"bg_color": "#FFFFFF", "border_color": "#005BAC"}
                if pt == 104:
                    return "js_object", {"bg_color": "#FFFFFF", "border_color": "#005BAC", "title": txt or "JS 动态元件 (0x68)"}
                if txt and not addr:
                    return "text", {"text": txt, "font_size": 14, "text_color": "#0F172A"}
                return "rectangle", {"fill_color": "#FFFFFF", "border_color": "#CBD5E1"}

            seen_devices: dict[str, dict[str, Any]] = {}
            user_wins: list[dict[str, Any]] = []
            skipped_objects = int(payload.get("skipped_objects") or 0)
            import_stage = str(payload.get("stage") or "strict")
            if import_stage != "strict":
                s1e = str(payload.get("stage1_error") or "").strip()
                if import_stage == "layer_direct":
                    warnings.append(
                        f"已启用层流直读容错解码（跳过 {skipped_objects} 个未识别对象）"
                        + (f"；原因为：{s1e[:160]}" if s1e else "")
                    )
                elif import_stage == "tolerant_emtp":
                    warnings.append(
                        "已启用 EmtpDocument 容错解码"
                        + (f"；原因为：{s1e[:160]}" if s1e else "")
                    )
            for sw in (scan.get("windows") or []):
                w_id = int(sw.get("id", 10))
                if not ((10 <= w_id < 50) or w_id >= 100):
                    continue
                widgets = []
                for idx, obj in enumerate(sw.get("objects") or []):
                    rect = obj.get("rect") or [0, 0, 100, 40]
                    if len(rect) != 4 or rect[2] <= rect[0] or rect[3] <= rect[1]:
                        continue
                    pt = obj.get("part_type")
                    if pt == 45:
                        continue  # 跳过整窗底板对象避免遮挡画布
                    txt = str(obj.get("text") or "").replace("\ufffd", "")
                    txt = "".join(ch for ch in txt if ch >= " " or ch == "\t").strip()
                    dev_name, addr_clean = _extract_dev_and_addr(obj.get("primary_address"))
                    if dev_name and dev_name not in seen_devices:
                        seen_devices[dev_name] = {
                            "id": f"dev_{len(seen_devices) + 1}",
                            "name": dev_name,
                            "driver": dev_name,
                            "protocol": "internal" if "local" in dev_name.lower() else "plc",
                            "params": {},
                        }
                    kind, props = _map_pt_to_widget(pt, txt, addr_clean)
                    if dev_name and dev_name != "Local HMI":
                        props["device"] = dev_name
                    widgets.append(
                        {
                            "id": f"imp_{w_id}_{idx}",
                            "kind": kind,
                            "rect": [int(v) for v in rect],
                            "address": addr_clean,
                            "device": dev_name,
                            "anchor": compute_anchor(rect, int(cw), int(ch), kind),
                            "z_index": 10 + idx,
                            "props": props,
                        }
                    )
                user_wins.append(
                    {
                        "id": w_id,
                        "title": str(sw.get("title") or f"窗口 {w_id}"),
                        "window_group": "normal",
                        "width": int(cw),
                        "height": int(ch),
                        "background": "#F3F6FA",
                        "widgets": widgets,
                    }
                )
            if user_wins:
                import copy as _copy
                ir["windows"] = _copy.deepcopy(DEFAULT_SYSTEM_WINDOWS) + user_wins
                first_rich = next((w for w in user_wins if len(w.get("widgets") or []) >= 1), user_wins[0])
                ir["project"]["startup_window"] = first_rich["id"]
            if seen_devices:
                ir["devices"] = list(seen_devices.values())
            ir["extensions"]["import_summary"] = {
                "source_file": str(p),
                "stage": import_stage,
                "user_window_count": len(user_wins),
                "total_user_widgets": sum(len(w["widgets"]) for w in user_wins),
                "skipped_objects": skipped_objects,
                "devices_detected": list(seen_devices.keys()),
            }
        else:
            import copy as _copy
            from ..ir_schema import DEFAULT_SYSTEM_WINDOWS
            err_msg = str(payload.get("scan_error") or "未知解析限制")
            warnings.append(f"该工程未能解码业务窗口（已安全回退至浅色诊断页）：{err_msg}")
            ir["windows"] = _copy.deepcopy(DEFAULT_SYSTEM_WINDOWS) + [
                {
                    "id": 10,
                    "title": f"{p.stem}（导入诊断）",
                    "window_group": "normal",
                    "width": 1024,
                    "height": 600,
                    "background": "#F8FAFC",
                    "widgets": [
                        {
                            "id": "imp_diag_title",
                            "kind": "text",
                            "rect": [48, 48, 920, 96],
                            "anchor": compute_anchor([48, 48, 920, 96], 1024, 600, "text"),
                            "z_index": 10,
                            "props": {
                                "text": f"未能从 {p.name} 解码出业务窗口，请检查文件是否损坏或受密码保护",
                                "font_size": 18,
                                "text_color": "#0F172A",
                            },
                        },
                        {
                            "id": "imp_diag_detail",
                            "kind": "text",
                            "rect": [48, 112, 920, 180],
                            "anchor": compute_anchor([48, 112, 920, 180], 1024, 600, "text"),
                            "z_index": 11,
                            "props": {
                                "text": f"诊断摘要：{err_msg[:180]}",
                                "font_size": 14,
                                "text_color": "#475569",
                            },
                        },
                    ],
                }
            ]
            ir["project"]["startup_window"] = 10
            ir["extensions"]["weintek_ebpro"] = {
                "degraded": True,
                "source_path": str(p),
                "container": inspect_info,
                "unsupported_reason": err_msg,
            }
            ir["extensions"]["import_summary"] = {
                "source_file": str(p),
                "stage": "diagnostic_fallback",
                "user_window_count": 1,
                "total_user_widgets": 0,
                "skipped_objects": 0,
                "devices_detected": [],
            }

        return {
            "ir": ir,
            "degraded": bool(payload.get("degraded")),
            "warnings": warnings,
            "skipped_objects": int(payload.get("skipped_objects") or 0),
            "stage": str(payload.get("stage") or "strict"),
            "container": inspect_info,
        }

    def export_editable(self, ir: dict[str, Any], out_path: Path) -> dict[str, Any]:
        """纯离线导出 .cmtp / .emtp（严禁打开 EBPro），并执行回读核验。"""
        t0 = time.perf_counter()
        norm = normalize_ir(ir)
        w = int(norm["project"]["resolution"]["width"])
        h = int(norm["project"]["resolution"]["height"])
        proj_ext = str(norm["project"].get("file_ext") or "").lower()
        req_path = Path(out_path).resolve()
        is_emtp = req_path.suffix.lower() == ".emtp" or proj_ext == ".emtp"
        target_ext = ".emtp" if is_emtp else ".cmtp"
        series = str(norm["project"].get("series") or norm["project"].get("model") or "")
        template = _resolve_template_for_resolution(w, h, ext=target_ext, series=series)
        dst = req_path.with_suffix(target_ext) if req_path.suffix.lower() in (".cmtp", ".emtp") else req_path
        dst.parent.mkdir(parents=True, exist_ok=True)
        for stale in (dst, dst.with_suffix(f"{target_ext}.build.json")):
            if stale.exists():
                stale.unlink()

        emtp_warnings: list[str] = []
        export_ir = norm
        if is_emtp:
            import copy as _copy
            export_ir = _copy.deepcopy(norm)
            skipped_js = 0
            for win in export_ir.get("windows") or []:
                if win.get("window_group") == "system":
                    continue
                kept = []
                for wg in win.get("widgets") or []:
                    if str(wg.get("kind") or "") == "js_object":
                        skipped_js += 1
                        continue
                    kept.append(wg)
                win["widgets"] = kept
            if skipped_js:
                emtp_warnings.append(f"目标为非 cMT (.emtp)，已自动跳过 {skipped_js} 个 cMT 专属 js_object (0x68) 控件")
            emtp_warnings.append("目标为非 cMT (.emtp)，已跳过仅针对 cMT fmt=492 标定的扁平原生直插与换肤修补")

        spec, sampling_channels = _map_ir_to_superebpro_spec(export_ir)
        # V3-R1：将所有外部 PLC 端口、控件与外部子系统分离交由统一 plc_driver_builder 装配，
        # 彻底根治 superebpro 仅支持 2 驱动 + 仅支持 LW/LB 导致的 10 款 PLC 驱动崩溃问题。
        _ext_plc_payload: dict[str, Any] = {"ports": [], "widgets": [], "alarms": [], "datalogs": [], "tags": []}
        _ext_port_names: set[str] = set()
        for _d in export_ir.get("devices") or []:
            _dn = str(_d.get("name") or _d.get("id") or "").strip()
            _drv = _d.get("driver_id") if _d.get("driver_id") is not None else (_d.get("driver") or _d.get("protocol") or "")
            if not _dn or _dn.lower() in ("local hmi", "local_hmi", "internal", "local") or str(_drv).strip().lower() in ("", "internal", "local_hmi"):
                continue
            _sp_drv = _match_plc_driver_spec(str(_drv))
            if _sp_drv is None or _sp_drv.driver_id == 255:
                continue
            _params = _d.get("params") if isinstance(_d.get("params"), dict) else {}
            _iface = str(_d.get("interface") or _params.get("interface") or _sp_drv.interface).strip().lower()
            _ip_val = str(_d.get("ip") or _params.get("ip") or ("127.0.0.1" if _sp_drv.driver_id == 54 else "")).strip()
            _com_val = _d.get("com_port") or _params.get("com_port")
            if _iface == "ethernet" and not _ip_val:
                continue
            if _iface == "serial" and not _com_val and str(_d.get("interface") or _params.get("interface") or "").lower() != "serial":
                continue
            _p_item: dict[str, Any] = {
                "name": _dn,
                "driver": _sp_drv.key,
                "driver_id": _sp_drv.driver_id,
                "interface": _iface,
                "station": int(_d.get("station_no", _d.get("station", _params.get("station", _sp_drv.default_station)))),
            }
            if _iface == "ethernet":
                _p_item["ip"] = _ip_val
                _p_item["port"] = int(_d.get("port") or _params.get("port") or _sp_drv.default_port or 502)
            else:
                _p_item["com_port"] = int(_com_val or 1)
                _p_item["baud_rate"] = int(_d.get("baud_rate") or _params.get("baud_rate") or 9600)
                _p_item["data_bits"] = int(_d.get("data_bits") or _params.get("data_bits") or 8)
                _p_item["stop_bits"] = int(_d.get("stop_bits") or _params.get("stop_bits") or 1)
                _p_item["parity"] = str(_d.get("parity") or _params.get("parity") or "none")
                _p_item["serial_mode"] = str(_d.get("serial_mode") or _params.get("serial_mode") or _sp_drv.serial_mode)
            if _dn not in _ext_port_names:
                _ext_plc_payload["ports"].append(_p_item)
                _ext_port_names.add(_dn)

        if _ext_port_names:
            # 映射业务窗 ID 与 _map_ir_to_superebpro_spec 保持一致
            _exp_wins = [w for w in export_ir.get("windows") or [] if w.get("window_group") != "system"]
            _exp_wins.sort(key=lambda w: (0 if w.get("window_group", "normal") == "normal" else 1, int(w["id"])))
            _wid_map: dict[int, int] = {}
            _used_wids: set[int] = set()
            _nw = 10
            for _w in _exp_wins:
                _oid = int(_w["id"])
                if 10 <= _oid <= 49 and _oid not in _used_wids:
                    _nid = _oid
                else:
                    while _nw in _used_wids:
                        _nw += 1
                    _nid = _nw
                _wid_map[_oid] = _nid
                _used_wids.add(_nid)
            for _w in _exp_wins:
                _mapped_w = _wid_map[int(_w["id"])]
                for _wg in _w.get("widgets") or []:
                    if _wg.get("hidden"):
                        continue
                    _pr = _wg.get("props") or {}
                    _dv = str(_wg.get("device") or (_wg.get("binding") or {}).get("device") or _pr.get("device") or "").strip()
                    _ad = str(_wg.get("address") or "").strip()
                    if _dv in _ext_port_names and _ad:
                        _ext_plc_payload["widgets"].append(
                            {
                                "window_id": _mapped_w,
                                "kind": str(_wg.get("kind") or "numeric_display"),
                                "device": _dv,
                                "address": _ad,
                                "rect": [int(v) for v in (_wg.get("rect") or [40, 80, 220, 130])[:4]],
                                "label": str(_pr.get("label") or _pr.get("off_text") or _wg.get("id") or _ad),
                                "data_format": int(_pr.get("data_format", 0)),
                                "int_digits": int(_pr.get("int_digits", 5)),
                                "frac_digits": int(_pr.get("frac_digits", 0)),
                            }
                        )
            _raw_sub = spec.get("subsystems") or {}
            # 抽离全部 ports 以及含外部 device 的 tags/alarms/datalogs，避免 superebpro 崩溃
            if _raw_sub.get("ports"):
                _raw_sub["ports"] = []
            for _k_sub in ("tags", "alarms", "datalogs"):
                _kept_sub: list[dict[str, Any]] = []
                for _item in _raw_sub.get(_k_sub) or []:
                    _idev = str(_item.get("device") or "").strip()
                    if _idev and _idev in _ext_port_names:
                        _ext_plc_payload[_k_sub].append(_item)
                    elif _idev and _idev.lower() != "local hmi":
                        _ext_plc_payload[_k_sub].append(_item)
                    else:
                        _kept_sub.append(_item)
                _raw_sub[_k_sub] = _kept_sub
            if not any(_raw_sub.values()):
                spec.pop("subsystems", None)

        if len(spec.get("pages") or []) > 40:
            total_pg = len(spec["pages"])
            su_wid = int(spec.get("startup_window", 10))
            kept_pg = spec["pages"][:40]
            if not any(int(pg.get("id", -1)) == su_wid for pg in kept_pg):
                su_match = next((pg for pg in spec["pages"] if int(pg.get("id", -1)) == su_wid), None)
                if su_match is not None:
                    kept_pg[-1] = su_match
            spec["pages"] = kept_pg
            emtp_warnings.append(f"工程含 {total_pg} 个业务页，受底层生成上限 (40 页) 限制已导出前 40 个业务页")
        # P7-G7: 统一清洗所有单行 BMP 文本字段（off_text/on_text/label/text），防止实机导入老工程换行/空串导致导出失败
        for _pg in spec.get("pages") or []:
            for _obj in _pg.get("objects") or []:
                for _tk in ("text", "off_text", "on_text", "label"):
                    if _tk in _obj and _obj[_tk] is not None:
                        _cl = "".join(ch if (ord(ch) <= 0xFFFF and ch not in "\r\n\0") else " " for ch in str(_obj[_tk]))
                        _cl = " ".join(_cl.split())[:120]
                        _obj[_tk] = _cl or (_obj.get("id") or "BTN")
        _, sub_warnings = _map_ir_subsystems_to_superebpro(export_ir)
        widget_report = _build_widget_export_report(export_ir)
        spec_path = dst.with_suffix(".spec.json")
        spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")

        if is_emtp:
            code = (
                "import json; "
                "from superebpro.server import ebpro_project_generate; "
                f"gen = ebpro_project_generate({str(spec_path)!r}, {str(template)!r}, {str(dst)!r}); "
                "print(json.dumps({'gen': gen, 'scan': {'windows': [], 'subsystems': {}}}, ensure_ascii=False))"
            )
        else:
            code = (
                "import json; "
                "from superebpro.server import ebpro_project_generate, ebpro_project_scan; "
                f"gen = ebpro_project_generate({str(spec_path)!r}, {str(template)!r}, {str(dst)!r}); "
                f"scan = ebpro_project_scan({str(dst)!r}, window={int(spec['startup_window'])}); "
                "print(json.dumps({'gen': gen, 'scan': scan}, ensure_ascii=False))"
            )
        proc = subprocess.run(
            [str(SUPEREBPRO_PY), "-c", code],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"离线导出 .cmtp 失败: {(proc.stderr or proc.stdout).strip()[-600:]}")

        payload = json.loads(proc.stdout.strip().splitlines()[-1])
        # V3-R1：将分离出的全品牌/多 PLC/串口端口、控件及外部 PLC 子系统经统一 plc_driver_builder 写入 .cmtp 并落盘回读验真
        plc_driver_overlay: dict[str, Any] = {"applied": False}
        if any(_ext_plc_payload.values()):
            from ..weintek_codec.plc_driver_builder import apply_plc_drivers_to_project

            tmp_plc = dst.with_name(f".{dst.stem}.plc_drv.cmtp")
            plc_driver_overlay = apply_plc_drivers_to_project(
                dst,
                tmp_plc,
                _ext_plc_payload,
                verify_readback=True,
            )
            plc_driver_overlay["applied"] = True
            if tmp_plc.is_file():
                tmp_plc.replace(dst)
        # P7-D v16.2：一次 EmtpDocument.load() 批量将所有窗口的已通关扁平真原生控件（alarm/event/trend/recipe）按精确 rect 离线直插进 .cmtp
        direct_insert_results: list[dict[str, Any]] = []
        try:
            from ..native_object_inserter import insert_native_objects_batch_into_cmtp
            export_wins = [win for win in (norm.get("windows") or []) if win.get("window_group") != "system"]
            if not export_wins:
                export_wins = list(norm.get("windows") or [])[:1]
            id_map: dict[int, int] = {}
            for idx_w, win in enumerate(export_wins):
                id_map[int(win["id"])] = 10 + idx_w
            by_window: dict[int, list[dict[str, Any]]] = {}
            label_bindings: list[dict[str, Any]] = []
            operation_log_configs: list[dict[str, Any]] = []
            for win in export_wins:
                mapped_wid = id_map[int(win["id"])]
                ins_items: list[dict[str, Any]] = []
                for wg in win.get("widgets") or []:
                    w_props = wg.get("props") if isinstance(wg.get("props"), dict) else {}
                    lkey_raw = str(w_props.get("label_key") or "").strip()
                    if lkey_raw and str(wg.get("kind") or "") not in FLAT_DIRECT_INSERT_KIND_MAP:
                        lkey = lkey_raw[9:] if lkey_raw.startswith("String://") else lkey_raw
                        lrect = wg.get("rect") or []
                        if lkey and len(lrect) == 4:
                            label_bindings.append({"window_id": mapped_wid, "label_key": lkey, "rect": [int(v) for v in lrect]})
                    op_cfg = wg.get("operation_log") or w_props.get("operation_log")
                    if isinstance(op_cfg, dict) and str(wg.get("kind") or "") not in FLAT_DIRECT_INSERT_KIND_MAP:
                        orect = wg.get("rect") or []
                        if len(orect) == 4:
                            operation_log_configs.append({
                                "window_id": mapped_wid,
                                "rect": [int(v) for v in orect],
                                "enabled": bool(op_cfg.get("enabled", True)),
                                "source": str(op_cfg.get("source") or "object_desc"),
                                "label_name": str(op_cfg.get("label_name") or ""),
                                "description": str(op_cfg.get("description") or ""),
                            })
                    pk = FLAT_DIRECT_INSERT_KIND_MAP.get(str(wg.get("kind") or ""))
                    if not pk:
                        continue
                    rect = wg.get("rect") or [0, 0, 100, 100]
                    if len(rect) == 4 and int(rect[2]) > int(rect[0]) and int(rect[3]) > int(rect[1]):
                        merged_style: dict[str, Any] = {}
                        if isinstance(wg.get("props"), dict):
                            merged_style.update(wg["props"])
                        if isinstance(wg.get("style"), dict):
                            merged_style.update(wg["style"])
                        ins_items.append({
                            "kind": pk,
                            "rect": [int(v) for v in rect],
                            "address": str(wg.get("address") or ""),
                            "style": merged_style,
                        })
                if ins_items:
                    by_window[mapped_wid] = ins_items
            target_model_id: int | None = None
            raw_mid = norm.get("project", {}).get("model_id")
            if raw_mid is not None:
                try:
                    target_model_id = int(raw_mid)
                except (TypeError, ValueError):
                    target_model_id = None
            if target_model_id is None:
                raw_mname = str(
                    norm.get("project", {}).get("model_name")
                    or norm.get("project", {}).get("model")
                    or ""
                ).strip().lower()
                if raw_mname:
                    try:
                        from ..model_catalog import load_all_models
                        for _m in load_all_models():
                            if str(_m.get("name") or "").strip().lower() == raw_mname:
                                target_model_id = int(_m["model_id"])
                                break
                    except Exception:
                        pass
            from ..ir_schema import resolve_project_languages
            _proj_langs = resolve_project_languages(norm)
            labels_2d: list[dict[str, Any]] = []
            for _lbl in (norm.get("subsystems", {}).get("strings") or []):
                _lname = _clean_sub_text(_lbl.get("key") or _lbl.get("name"), "", 60)
                if not _lname:
                    continue
                _states = _lbl.get("states")
                _fallback_zh = _clean_sub_text(_lbl.get("zh_CN"), "", 120) or _lname
                if isinstance(_states, dict):
                    _lmap = {
                        _li: [str(x) for x in (_states.get(_lc) or [_lbl.get(_lc) or _fallback_zh])]
                        for _li, _lc in enumerate(_proj_langs)
                    }
                elif isinstance(_states, list) and _states:
                    _lmap = {
                        _li: [_clean_sub_text(st.get(_lc) or _fallback_zh, "", 120) or _lname for st in _states if isinstance(st, dict)]
                        for _li, _lc in enumerate(_proj_langs)
                    }
                else:
                    _lmap = {
                        _li: [_clean_sub_text(_lbl.get(_lc), "", 120) or _fallback_zh]
                        for _li, _lc in enumerate(_proj_langs)
                    }
                labels_2d.append({"name": _lname, "lang_map": _lmap, "description": str(_lbl.get("description") or "")})

            has_ov0 = any(it.get("kind") == "operation_log_view" for items in by_window.values() for it in items)
            goplog_cfg = norm.get("subsystems", {}).get("operation_log")
            global_oplog_enabled: bool | None = None
            if isinstance(goplog_cfg, dict) and "enabled" in goplog_cfg:
                global_oplog_enabled = bool(goplog_cfg["enabled"])
            elif has_ov0 or operation_log_configs:
                global_oplog_enabled = True

            if (not is_emtp) and (by_window or target_model_id is not None or label_bindings or labels_2d or operation_log_configs or global_oplog_enabled is not None):
                proj_theme = str(norm.get("project", {}).get("theme") or "weintek_blue")
                tmp_ins = dst.with_name(f".{dst.stem}.ins_batch.cmtp")
                ins_info = insert_native_objects_batch_into_cmtp(
                    dst,
                    tmp_ins,
                    by_window,
                    theme_id=proj_theme,
                    replace_existing_part_types=[38],
                    target_model_id=target_model_id,
                    label_bindings=label_bindings,
                    labels_2d=labels_2d,
                    operation_log_configs=operation_log_configs,
                    global_oplog_enabled=global_oplog_enabled,
                )
                if ins_info.get("ok") and tmp_ins.is_file():
                    tmp_ins.replace(dst)
                elif tmp_ins.exists():
                    tmp_ins.unlink()
                direct_insert_results.append(ins_info)
        except Exception as exc:
            direct_insert_results.append({"ok": False, "error": str(exc)})
            raise RuntimeError(f"P7-D 扁平真原生对象直插失败: {exc}") from exc

        # P7B-1：对刚生成的 .cmtp 执行外科手术去亮青色 Caption 条校验修补（新扁平 Profile 默认 0 亮青命中）
        reskin_info: dict[str, Any] = {"ok": False, "skipped": True}
        loaded_profiles: list[Any] = []
        if not is_emtp:
            try:
                from ..inplace_reskin import inplace_reskin_cmtp
                from ..native_profiles import list_flat_native_profiles
                theme_str = str(norm.get("project", {}).get("theme") or "weintek_light")
                reskin_theme = "industrial_dark" if "dark" in theme_str.lower() else "weintek_light"
                tmp_dst = dst.with_name(f".{dst.stem}.reskin_tmp.cmtp")
                reskin_info = inplace_reskin_cmtp(dst, tmp_dst, theme_id=reskin_theme)
                if reskin_info.get("ok") and tmp_dst.is_file():
                    tmp_dst.replace(dst)
                elif tmp_dst.exists():
                    tmp_dst.unlink()
                loaded_profiles = [p.get("kind") for p in list_flat_native_profiles()]
            except Exception as exc:
                reskin_info = {"ok": False, "error": str(exc)}
                loaded_profiles = []
        scan_win = (payload["scan"].get("windows") or [{}])[0]
        scan_sub = payload["scan"].get("subsystems") or {}
        sub_summary = {
            "ports": (len(scan_sub.get("ports") or []) if isinstance(scan_sub.get("ports"), list) else int(scan_sub.get("ports") or 0)) + len(plc_driver_overlay.get("ports_added") or []),
            "tags": (int(scan_sub.get("tags") or 0) if not isinstance(scan_sub.get("tags"), list) else len(scan_sub["tags"])) + int(plc_driver_overlay.get("tags_added") or 0),
            "labels": int(scan_sub.get("labels") or 0) if not isinstance(scan_sub.get("labels"), list) else len(scan_sub["labels"]),
            "alarms": (int(scan_sub.get("alarms") or 0) if not isinstance(scan_sub.get("alarms"), list) else len(scan_sub["alarms"])) + int(plc_driver_overlay.get("alarms_added") or 0),
            "datalogs": (int(scan_sub.get("datalogs") or 0) if not isinstance(scan_sub.get("datalogs"), list) else len(scan_sub["datalogs"])) + int(plc_driver_overlay.get("datalogs_added") or 0),
            "recipes": int(scan_sub.get("recipes") or 0) if not isinstance(scan_sub.get("recipes"), list) else len(scan_sub["recipes"]),
            "macros": len(scan_sub.get("macros") or []) if isinstance(scan_sub.get("macros"), list) else int(scan_sub.get("macros") or 0),
        }
        inserted_total = sum(int(r.get("inserted_count") or 0) for r in direct_insert_results if r.get("ok"))
        return {
            "ok": True,
            "output_path": str(dst),
            "output_bytes": dst.stat().st_size,
            "file_ext": target_ext,
            "template": str(template),
            "warnings": emtp_warnings,
            "model_id": direct_insert_results[-1].get("model_id") if direct_insert_results else norm.get("project", {}).get("model_id"),
            "elapsed_sec": round(time.perf_counter() - t0, 3),
            "sampling_channels": sampling_channels,
            "subsystems_summary": sub_summary,
            "subsystem_warnings": sub_warnings,
            "plc_driver_overlay": plc_driver_overlay,
            "widget_export_report": widget_report,
            "flat_direct_insert": direct_insert_results,
            "flat_direct_insert_count": inserted_total,
            "flat_skin_patch": reskin_info,
            "flat_profiles_loaded": loaded_profiles,
            "readback_window_title": scan_win.get("title"),
            "readback_object_count": len(scan_win.get("objects") or []) + inserted_total + int(plc_driver_overlay.get("widgets_added") or 0),
            "full_parser_roundtrip_exact": payload["gen"].get("full_parser_roundtrip_exact"),
        }

    def compile_runtime(self, editable_path: Path, out_dir: Path) -> dict[str, Any]:
        """复用 P0-F 实测方案：WM_COMMAND 33365 纯编译 + ctrl_id=1297 + Esc 关框。

        防缓存红线：每次编译前将源工程复制为带时间戳与随机后缀的唯一临时文件，
        严禁复用同名文件触发 EasyBuilder Pro 自动恢复旧缓存。
        """
        import secrets

        orig_cmtp = Path(editable_path).resolve()
        out_dir = Path(out_dir).resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        install = _pick_ebpro_exe()
        ebpro_exe = Path(install["exe_path"])

        nb = _import_native_bridge()
        if nb.list_ebpro_windows():
            raise RuntimeError("检测到 EasyBuilder Pro 正在运行，请先手动关闭后再执行编译")

        import tempfile

        stamp = f"{time.strftime('%H%M%S')}_{secrets.token_hex(2)}"
        short_dir = Path(tempfile.gettempdir()) / "wv_eb"
        short_dir.mkdir(parents=True, exist_ok=True)
        # 避免超长路径触发 EBPro '文件不存在 !' 弹窗
        cmtp = short_dir / f"p_{stamp}{orig_cmtp.suffix}"
        shutil.copy2(orig_cmtp, cmtp)

        enable_per_monitor_dpi_v2()
        rt_ext = ".exob" if orig_cmtp.suffix.lower() == ".emtp" else ".cxob"
        cxob = cmtp.with_suffix(rt_ext)
        if cxob.exists():
            cxob.unlink()

        proc = subprocess.Popen([str(ebpro_exe), str(cmtp)])
        try:
            win, dismissed = _wait_ebpro_project_window(proc.pid, cmtp.stem, timeout_s=60.0)
            if USER32.IsIconic(wintypes.HWND(win.hwnd)):
                USER32.ShowWindow(wintypes.HWND(win.hwnd), SW_RESTORE)
            USER32.SetForegroundWindow(wintypes.HWND(win.hwnd))
            time.sleep(2.5)
            dismissed.extend(_dismiss_startup_dialogs(proc.pid))
            USER32.PostMessageW(wintypes.HWND(win.hwnd), WM_COMMAND, CMD_COMPILE, 0)
            found = _find_dialog(win.pid, ("编译", "Compile"), timeout_s=5.0)
            if not found:
                # 回退 1：清理迟到的迁移报告/提示框后通过 Qt5 Ribbon 无焦点点击「工程文件 -> 编译」（兼容锁屏/非前台桌面）
                dismissed.extend(_dismiss_startup_dialogs(win.pid))
                wrc = wintypes.RECT()
                USER32.GetWindowRect(wintypes.HWND(win.hwnd), ctypes.byref(wrc))
                rib_list: list[tuple[int, int, int]] = []

                @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
                def _find_rib(h, _lp):
                    cb = ctypes.create_unicode_buffer(128)
                    USER32.GetClassNameW(h, cb, 128)
                    if cb.value == "Qt5QWindowIcon" and USER32.IsWindowVisible(h):
                        r = wintypes.RECT()
                        USER32.GetWindowRect(h, ctypes.byref(r))
                        rw, rh = r.right - r.left, r.bottom - r.top
                        if (r.top - wrc.top) < 180 and rw > 700 and 80 <= rh <= 360:
                            rib_list.append((int(h), rw, rh))
                    return True

                USER32.EnumChildWindows(wintypes.HWND(win.hwnd), _find_rib, 0)
                if rib_list:
                    rhwnd, _rw, rh = rib_list[0]
                    scale = rh / 204.0
                    WM_MM, WM_LBD, WM_LBU = 0x0200, 0x0201, 0x0202

                    def _click_qt_rib(px: int, py: int) -> None:
                        lp = (int(py * scale) << 16) | int(px * scale)
                        USER32.PostMessageW(wintypes.HWND(rhwnd), WM_MM, 0, lp)
                        time.sleep(0.08)
                        USER32.PostMessageW(wintypes.HWND(rhwnd), WM_LBD, 1, lp)
                        time.sleep(0.08)
                        USER32.PostMessageW(wintypes.HWND(rhwnd), WM_LBU, 0, lp)

                    _click_qt_rib(385, 20)
                    time.sleep(0.55)
                    _click_qt_rib(248, 95)
                    found = _find_dialog(win.pid, ("编译", "Compile"), timeout_s=6.0)
            if not found:
                # 回退 2：重新前置主窗并重发 WM_COMMAND 33365
                dismissed.extend(_dismiss_startup_dialogs(win.pid))
                USER32.SetForegroundWindow(wintypes.HWND(win.hwnd))
                time.sleep(0.6)
                USER32.PostMessageW(wintypes.HWND(win.hwnd), WM_COMMAND, CMD_COMPILE, 0)
                found = _find_dialog(win.pid, ("编译", "Compile"), timeout_s=5.0)
            if not found:
                # 回退 3：Ctrl+F7 / F7 快捷键
                USER32.SetForegroundWindow(wintypes.HWND(win.hwnd))
                time.sleep(0.2)
                USER32.keybd_event(0x11, 0, 0, 0)
                USER32.keybd_event(0x76, 0, 0, 0)
                time.sleep(0.05)
                USER32.keybd_event(0x76, 0, 2, 0)
                USER32.keybd_event(0x11, 0, 2, 0)
                found = _find_dialog(win.pid, ("编译", "Compile"), timeout_s=3.5)
            if not found:
                _send_key(win.hwnd, 0x76)
                found = _find_dialog(win.pid, ("编译", "Compile"), timeout_s=3.5)
            if not found:
                raise RuntimeError("WM_COMMAND 33365、Ribbon 点击及快捷键回退均未弹出编译框")
            dlg, dlg_title = found
            btn = USER32.GetDlgItem(wintypes.HWND(dlg), CTRL_COMPILE_BTN)
            if not btn:
                raise RuntimeError("编译框未找到 ctrl_id=1297")

            started = time.time()
            USER32.PostMessageW(wintypes.HWND(btn), BM_CLICK, 0, 0)
            raw_texts: list[str] = []
            deadline = time.monotonic() + 120.0
            while time.monotonic() < deadline:
                time.sleep(1.2)
                fresh = cxob.exists() and cxob.stat().st_mtime >= started - 1.0
                enabled = bool(USER32.IsWindowEnabled(wintypes.HWND(btn)))
                if fresh and enabled:
                    time.sleep(0.8)
                    raw_texts = _read_dialog_via_uia(dlg) or _enum_child_texts(dlg)
                    break
                raw_texts = _read_dialog_via_uia(dlg)
                joined = "\n".join(raw_texts)
                if any(k in joined for k in ("0 错误", "个错误", "编译完成", "成功", "失败")):
                    break

            joined_final = "\n".join(raw_texts)
            parsed = parse_ebpro_compile_output(joined_final)

            _send_key(dlg, VK_ESCAPE)
            closed = _wait_closed(dlg, timeout_s=5.0)
            log_path = out_dir / f"{orig_cmtp.stem}_compile.log"
            log_path.write_text(
                json.dumps(
                    {
                        "dialog": dlg_title,
                        "closed": closed,
                        "dismissed": dismissed,
                        "temp_cmtp": str(cmtp),
                        **parsed,
                        "raw_texts": raw_texts,
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            runtime_out = out_dir / f"{orig_cmtp.stem}{rt_ext}"
            if cxob.exists() and cxob.resolve() != runtime_out.resolve():
                shutil.copy2(cxob, runtime_out)
            return {
                "ok": parsed.get("errors") == 0 and cxob.exists(),
                "errors": parsed.get("errors"),
                "warnings": parsed.get("warnings"),
                "runtime_path": str(runtime_out if runtime_out.exists() else cxob),
                "runtime_bytes": runtime_out.stat().st_size if runtime_out.exists() else (cxob.stat().st_size if cxob.exists() else 0),
                "log_path": str(log_path),
                "temp_cmtp": str(cmtp),
                "ebpro_version": install["dir_name"],
            }
        finally:
            _close_ebpro_and_viewer(proc.pid)
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                pass
            # 清理唯一命名临时编译副本，避免堆积
            for tmp_f in (cmtp, cxob):
                try:
                    if tmp_f.exists() and tmp_f.resolve() != orig_cmtp.resolve() and tmp_f.resolve() != (out_dir / f"{orig_cmtp.stem}{rt_ext}").resolve():
                        tmp_f.unlink()
                except OSError:
                    pass

    def launch_simulator(
        self, editable_path: Path, capture_png: Path | None = None
    ) -> dict[str, Any]:
        """独立调用离线模拟（含 DPI V2 完整客户区截图）。"""
        cmtp = Path(editable_path).resolve()
        install = _pick_ebpro_exe()
        ebpro_exe = Path(install["exe_path"])
        nb = _import_native_bridge()
        if nb.list_ebpro_windows():
            raise RuntimeError("检测到 EasyBuilder Pro 正在运行，请先手动关闭后再启动离线模拟")

        enable_per_monitor_dpi_v2()
        proc = subprocess.Popen([str(ebpro_exe), str(cmtp)])
        viewer_hwnd: int | None = None
        try:
            win, _ = _wait_ebpro_project_window(proc.pid, cmtp.stem, timeout_s=60.0)
            USER32.PostMessageW(wintypes.HWND(win.hwnd), WM_COMMAND, CMD_OFFLINE_SIM, 0)
            viewer = _find_cmtviewer_window(timeout_s=60.0)
            if not viewer:
                raise RuntimeError("未检测到 cMT Viewer ( Simulation ) 窗口")
            viewer_hwnd, viewer_pid, viewer_title = viewer
            result: dict[str, Any] = {
                "ok": True,
                "viewer_pid": viewer_pid,
                "viewer_title": viewer_title,
                "dpi_v2_enabled": _DPI_V2_INITIALIZED,
            }
            if capture_png is not None:
                time.sleep(2.0)
                sz, non_blank, bbox = _capture_full_client_png(viewer_hwnd, Path(capture_png))
                result.update({"capture_png": str(capture_png), "size": sz, "non_blank": non_blank, "bbox": bbox})
            return result
        finally:
            _close_ebpro_and_viewer(proc.pid, viewer_hwnd)
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                pass

    def _inject_native_widgets_via_bridge(
        self, pid: int, pending_items: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """P7-2：通过 WeinviewEbpro TemplateStore + widget_compiler + merge_eb_clipboard_blobs + EBProNativeBridge 注入真原生控件。"""
        injected: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []
        injectable = [it for it in pending_items if it.get("template_available")]
        for it in pending_items:
            if not it.get("template_available"):
                skipped.append({"widget_id": it.get("widget_id"), "kind": it.get("kind"), "reason": it.get("reason")})
        if not injectable:
            return {
                "ok": True,
                "bridge_attached": False,
                "injected_count": 0,
                "objects_added": 0,
                "injected": [],
                "skipped": skipped,
                "bridge_error": None,
            }
        try:
            wb_root = str(WEINVIEW_EBPRO_ROOT)
            if wb_root not in sys.path:
                sys.path.insert(0, wb_root)
            from weinview_ebpro.core import native_bridge as nb
            from weinview_ebpro.core.clipboard_engine import merge_eb_clipboard_blobs
            from weinview_ebpro.core.template_store import TemplateStore
            from weinview_ebpro.core.widget_compiler import encode_widget_blob, translate_eb_clipboard_blob

            ts = TemplateStore()
            bridge = nb.EBProNativeBridge()
            if not bridge.is_available():
                reason = "ebpro_bridge_v3.dll / ebpro_attach.exe 不可用"
                for it in injectable:
                    skipped.append({"widget_id": it.get("widget_id"), "kind": it.get("kind"), "reason": reason})
                return {"ok": False, "bridge_attached": False, "injected_count": 0, "objects_added": 0, "injected": [], "skipped": skipped, "bridge_error": reason}

            bridge.ensure_attached(pid)
            by_win: dict[int, list[dict[str, Any]]] = {}
            for it in injectable:
                by_win.setdefault(int(it.get("window_id", 10)), []).append(it)

            total_added = 0
            window_checks: list[dict[str, Any]] = []
            for wid, items in by_win.items():
                bridge.switch_window(pid, wid)
                time.sleep(0.35)
                before_objs = bridge.enumerate_canvas_objects(pid, wid)
                single_blobs: list[bytes] = []
                meta: list[dict[str, Any]] = []
                for it in items:
                    tname = str(it.get("template_name"))
                    raw_blob = ts.get_template_blob(tname)
                    if not raw_blob:
                        skipped.append({"widget_id": it.get("widget_id"), "kind": it.get("kind"), "reason": f"模板 {tname}.bin 为空"})
                        continue
                    rect = it.get("rect") or [40, 80, 440, 260]
                    x1, y1, x2, y2 = [int(v) for v in rect]
                    bw, bh = max(24, x2 - x1), max(24, y2 - y1)
                    try:
                        patched = encode_widget_blob(
                            tname,
                            raw_blob,
                            {
                                "x": x1,
                                "y": y1,
                                "width": bw,
                                "height": bh,
                                "address": str(it.get("address") or "LW100"),
                                "border_color": "#005BAC",
                                "bg_color": "#FFFFFF",
                            },
                        )
                    except Exception:
                        patched = translate_eb_clipboard_blob(raw_blob, x1, y1, bw, bh)
                    single_blobs.append(patched)
                    meta.append(it)
                if single_blobs:
                    bridge.paste_blobs(pid, single_blobs, window_no=wid)
                    time.sleep(0.45)
                    after_objs = bridge.enumerate_canvas_objects(pid, wid)
                    added = max(0, len(after_objs) - len(before_objs))
                    total_added += added
                    window_checks.append(
                        {"window_id": wid, "before": len(before_objs), "after": len(after_objs), "added": added}
                    )
                    injected.extend(meta)
            return {
                "ok": len(injected) > 0 and total_added > 0,
                "bridge_attached": True,
                "injected_count": len(injected),
                "objects_added": total_added,
                "window_checks": window_checks,
                "injected": [{"widget_id": m.get("widget_id"), "kind": m.get("kind"), "template_name": m.get("template_name"), "window_id": m.get("window_id")} for m in injected],
                "skipped": skipped,
                "bridge_error": None,
            }
        except Exception as exc:
            reason = f"EBProNativeBridge 注入异常: {exc}"
            for it in injectable:
                if it not in injected:
                    skipped.append({"widget_id": it.get("widget_id"), "kind": it.get("kind"), "reason": reason})
            return {"ok": False, "bridge_attached": False, "injected_count": len(injected), "objects_added": 0, "injected": [], "skipped": skipped, "bridge_error": reason}

    def compile_and_simulate_deliver(
        self,
        editable_path: Path,
        out_dir: Path,
        target_resolution: tuple[int, int],
        pending_native_injection: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """P7A-1 末端单次 EBPro6.10.02.497 会话：纯编译 (33365) + 离线模拟 (25203) + DPI V2 完整客户区截图 + Pillow PDF（已弃用 DLL/剪贴板注入）。"""
        cmtp = Path(editable_path).resolve()
        out_dir = Path(out_dir).resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        install = _pick_ebpro_exe()
        ebpro_exe = Path(install["exe_path"])

        nb = _import_native_bridge()
        if nb.list_ebpro_windows():
            raise RuntimeError("检测到 EasyBuilder Pro 正在运行，请先手动关闭后再执行 4 合 1 交付")

        enable_per_monitor_dpi_v2()
        rt_ext = ".exob" if cmtp.suffix.lower() == ".emtp" else ".cxob"
        cxob = cmtp.with_suffix(rt_ext)
        if cxob.exists():
            cxob.unlink()

        proc = subprocess.Popen([str(ebpro_exe), str(cmtp)])
        viewer_hwnd: int | None = None
        try:
            win, dismissed = _wait_ebpro_project_window(proc.pid, cmtp.stem, timeout_s=60.0)
            native_injection_res = {
                "ok": True,
                "mode": "offline_only_dll_deprecated",
                "bridge_attached": False,
                "injected_count": 0,
                "pending_offline_profiles": [
                    {"widget_id": it.get("widget_id"), "kind": it.get("kind"), "reason": "等待 P7-B 离线差分标定"}
                    for it in (pending_native_injection or [])
                ],
                "bridge_error": None,
            }
            # 等待 MFC 命令路由就绪（避免标题刚出现时丢弃 WM_COMMAND）
            time.sleep(2.5)
            # 1) 纯编译 WM_COMMAND 33365（最多重发 1 次）
            USER32.PostMessageW(wintypes.HWND(win.hwnd), WM_COMMAND, CMD_COMPILE, 0)
            found = _find_dialog(win.pid, ("编译", "Compile"), timeout_s=12.0)
            if not found:
                _dismiss_startup_dialogs(win.pid)
                USER32.SetForegroundWindow(wintypes.HWND(win.hwnd))
                time.sleep(1.0)
                USER32.PostMessageW(wintypes.HWND(win.hwnd), WM_COMMAND, CMD_COMPILE, 0)
                found = _find_dialog(win.pid, ("编译", "Compile"), timeout_s=15.0)
            if not found:
                raise RuntimeError("WM_COMMAND 33365 未弹出编译框")
            dlg, dlg_title = found
            btn = USER32.GetDlgItem(wintypes.HWND(dlg), CTRL_COMPILE_BTN)
            if not btn:
                raise RuntimeError("编译框未找到 ctrl_id=1297")

            started = time.time()
            USER32.PostMessageW(wintypes.HWND(btn), BM_CLICK, 0, 0)
            raw_texts: list[str] = []
            deadline = time.monotonic() + 120.0
            while time.monotonic() < deadline:
                time.sleep(1.2)
                fresh = cxob.exists() and cxob.stat().st_mtime >= started - 1.0
                enabled = bool(USER32.IsWindowEnabled(wintypes.HWND(btn)))
                if fresh and enabled:
                    time.sleep(0.8)
                    raw_texts = _read_dialog_via_uia(dlg) or _enum_child_texts(dlg)
                    break
                raw_texts = _read_dialog_via_uia(dlg)
                joined = "\n".join(raw_texts)
                if any(k in joined for k in ("0 错误", "个错误", "编译完成", "成功", "失败")):
                    break

            joined_final = "\n".join(raw_texts)
            parsed = parse_ebpro_compile_output(joined_final)

            _send_key(dlg, VK_ESCAPE)
            closed = _wait_closed(dlg, timeout_s=5.0)

            compile_log = out_dir / "compile.log"
            compile_log.write_text(
                json.dumps({"dialog": dlg_title, "closed": closed, "dismissed": dismissed, **parsed, "raw_texts": raw_texts}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

            # 2) 离线模拟 WM_COMMAND 25203 + DPI V2 完整客户区截图
            sim_png = out_dir / "sim_capture.png"
            sim_pdf = out_dir / "sim_preview.pdf"
            sim_info: dict[str, Any] = {"ok": False}
            if parsed.get("errors") == 0 and cxob.exists():
                USER32.PostMessageW(wintypes.HWND(win.hwnd), WM_COMMAND, CMD_OFFLINE_SIM, 0)
                viewer = _find_cmtviewer_window(timeout_s=60.0)
                if not viewer:
                    raise RuntimeError("未检测到 cMT Viewer ( Simulation ) 窗口")
                viewer_hwnd, viewer_pid, viewer_title = viewer
                time.sleep(5.5)  # 等待 Local HMI 模拟驱动完成首次地址读取，确保数值与位开关全部显色
                sz, non_blank, bbox = _capture_full_client_png(viewer_hwnd, sim_png)
                Image.open(sim_png).convert("RGB").save(sim_pdf, "PDF", resolution=150.0)
                tw, th = target_resolution
                ratio_ok = abs((sz[0] / max(1, sz[1])) - (tw / max(1, th))) < 0.08
                sim_info = {
                    "ok": non_blank,
                    "viewer_pid": viewer_pid,
                    "viewer_title": viewer_title,
                    "dpi_v2_enabled": _DPI_V2_INITIALIZED,
                    "size": sz,
                    "bbox": bbox,
                    "non_blank": non_blank,
                    "ratio_matches_target": ratio_ok,
                    "png_path": str(sim_png),
                    "pdf_path": str(sim_pdf),
                    "pdf_bytes": sim_pdf.stat().st_size,
                }

            deliver_cmtp = out_dir / cmtp.name
            deliver_cxob = out_dir / cxob.name
            if cmtp.resolve() != deliver_cmtp.resolve():
                shutil.copy2(cmtp, deliver_cmtp)
            if cxob.exists() and cxob.resolve() != deliver_cxob.resolve():
                shutil.copy2(cxob, deliver_cxob)

            return {
                "ok": bool(parsed.get("errors") == 0 and cxob.exists() and sim_info.get("ok")),
                "ebpro_version": install["dir_name"],
                "native_injection": native_injection_res,
                "compile": {
                    "errors": parsed.get("errors"),
                    "warnings": parsed.get("warnings"),
                    "dialog_closed": closed,
                    "cxob_bytes": cxob.stat().st_size if cxob.exists() else 0,
                    "log_path": str(compile_log),
                },
                "simulation": sim_info,
                "deliver_dir": str(out_dir),
                "files": sorted(p.name for p in out_dir.iterdir() if p.is_file()),
            }
        finally:
            _close_ebpro_and_viewer(proc.pid, viewer_hwnd)
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                pass
