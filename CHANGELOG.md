# 更新日志 (CHANGELOG)

## [1.1.1] - 2026-12-30

### Added
- **Cross-Version Safe Loader (`emtp_safe_loader.py`)**: Unified `resolve_section20_start()` automatically supporting both `archive_version=471` (`utc_idx - 13`) and `archive_version=492` (`utc_idx - 5`) across all 5 symbolic PLC drivers (Siemens `535`, CODESYS `277`, Inovance `627`, Omron `445`, Rockwell `121`), plus rollback-safe `exotic_wtk_read_guard()` preventing readback over-consumption on exotic `pt=61/74/93` objects.
- **Composable Atomic HMI Restyle Engine (`whmi_restyle_engine.py`)**: 6 zero-hardcoded, composable atomic APIs for lossless structural restyling of existing projects:
  - `find_unused_local_registers()` (scans widget slots, numeric `reg_type`/`reg_code`, `wtk_*_addr`, and existing macros while avoiding `>=9000` system registers);
  - `replace_picture_group_states()` (in-place Section 6 bitmap replacement with built-in Fail-Closed protection for `1×1` hidden placeholder BMPs);
  - `inject_window_backdrop()` (underlay-safe middle-band backdrop insertion/rebind + lossless sinking of decorative `CDrawObject` frames while blocking bound widgets);
  - `apply_widget_skins()` (multi-state PNG skinning for unskinned & built-in system library widgets with strict `state_count` alignment);
  - `inject_frame_sequence_animation()` (multi-frame `WordLamp pt=24` + syntax-guarded Local HMI periodic macro for non-JS HMI models);
  - `apply_cjk_label_fonts()` (unified `sec11.fonts_primary`, port description, event log & `pt=38` embedded font CJK hardening).
- **Multiset Binding Conservation Gate (`whmi_fidelity.py`)**: Extended `diff_bindings()` with `mode="multiset"` and `authorized_added` to support zero-binding backdrop insertion index shifts while strictly blocking external PLC drops, unauthorized downgrades to `LW/LB`, or unapproved binding additions (default `mode="index"` remains 100% backward compatible).
- **Legal, Compliance & Desensitization Hardening**: Added [LEGAL_AND_COMPLIANCE.md](LEGAL_AND_COMPLIANCE.md); removed PE/Frida binary probe (`ebpro_carchive_xray.py`) and hardcoded-offset extractor (`extract_flat_profiles_exact.py`); anonymized vendor ticket IDs, sample filenames, and customer/OEM names across `faq_rules.json`, `widget_catalog_497.json`, `native_profiles/*.json`, docs, and tests; added an automated `legal_desensitization` gate to `scripts/gate_check.py`; fixed fresh-clone `pytest` collection guards and dynamic `ROOT` resolution.

## [1.1.0] - 2026-12-29

### Added
- **34 Curated + 94 Harvested PLC Drivers**: Ethernet, COM1..3 (11 serial baud rates), Modbus Server, and single-screen multi-PLC mixing.
- **5/5 Symbolic PLC Drivers**: Siemens (`535`), Inovance (`627`), Omron (`445`), Rockwell (`121`), and CODESYS V3 (`277`) with `stABStructInfo` PID relocation.
- **Advanced Control & Subsystems**: `W0 pt=47` global PLC control, `W1 pt=52` global data transfer, `pt=67` multi-table recipes, 6 word-alarm types, UAC zero-plaintext parsing, and `0 Errors, 0 Warnings` CJK compilation.
- **Semantic HMI Composer & Proactive Copilot**: `studio/backend/semantic_hmi_composer.py`, `POST /api/plc/builder/semantic-compose`, `POST /api/plc/builder/preview-capture`, and native `JS Object (0x68)` 15×15 interactive matrix showcase (with automatic `LW-9200` degradation on non-JS models).
- **One-Click Creation Wizard (Desktop UI)**: Default semantic-compose mode, live copilot cards, and EBPro/cMT Viewer preview capture.
- **Cross-Machine Test Fixture**: Isomorphic anonymized CODESYS XML fixture in `test_v3_r4_wizard_and_codesys.py` (`0 skipped`).

## [v1.0.0] - 2026-12-27

首个面向现场自动化工程师与 GitHub 发布的离线完整版本，达成 Clean-Room 解析、统一体检、5 大标签驱动直读、4 大高级子系统从零二进制写入、现代工业美学皮肤与离线免环境 `AutoHMI-Open.exe` 全闭环。

### 新增特性
- **现代工业美学皮肤体系（「拯救 HMI」）**：
  - `native_style_engine.py` 扩展全套工业画布与指挥栏视觉令牌（`weintek_blue`、`dark_industrial`、`light_minimal`）；
  - `emtp_phase3b_writer.py` 支持刷写真实 `pt=45` 画布底色、64px `CDrawObject` 实心工业指挥顶栏与强调色条、适配主题的 `pt=67/50/41/57/69` 原生检视控件，以及 `CLabelObject` 2D 双语文字库（`zh_CN` / `en_US`）真实绑定；
  - `cMT3169X (1920×1080)` 浅色与暗黑双旗舰大屏落盘 `doctor` 均达 **`94 / A`**，通过 `EBPro 6.10.02.497` 实机打开与 `0 错误` `.cxob` 编译。
- **离线可执行程序发布管线**：
  - 新增 `studio/desktop_launcher.py`（支持 `--host` / `--port` / `--no-browser` / `--check-only` 及自动打开浏览器）与 `scripts/build_release.py`（PyInstaller 一键构建 `dist/WeinviewStudio/AutoHMI-Open.exe`）；
  - `paths.py` 与 `fae_knowledge.py` 全面兼容 PyInstaller 冻结态运行，离线直读内置零 CDN 前端、模板与 FTS5 知识库。
- **4 大高级子系统从零二进制写入闭环（V2-Phase3B）**：
  - 支持多表配方数据库 (`CEBRecipeContainerS`)、位/6 种字条件报警 (`CEventLog`)、周期/触发双模式资料取样 (`CDataLog + CDataFormat`) 与结构化全局操作日志 (`Section17.a`)；
  - `operation_log_codec.py` 达到 42 套官方模板与 93 套实机工程 **100%** 覆盖与单变量 A/B `byte_exact`。
- **114 机型能力矩阵与 FTS5 本地知识大脑（V2-Phase1 ~ Phase3A）**：
  - 覆盖 T0–T5 全部 114 款机型能力门控、容量红线与降级建议；
  - SQLite FTS5 本地知识库聚合 3,650 篇手册、FAQ、系统寄存器与实战宏/JS，支持前端抽屉、CLI 与 11 工具 MCP Server。

### 关键修复
- **系统窗口视觉保真修复（方案 B 为主 + 方案 A 轻量兜底）**：
  - 修复 `archive_reader.py` `_extract_bg_color_from_pt45()` 2 字节偏移导致的系统窗荧光蓝底色（`#0000FF/#0000BD` → 还原 `#FFFFFF/#BDE6F5/#DBE6EC`）；
  - 修复 `_extract_readable_label()` 吞掉数字键帽与漏过滤 `'Arial Bold'` 的问题，`W50/W51` 完整还原 `0–9 / Clr / - / .`；
  - 为 `.cmtp` 内仅存外壳的 `pt=36` 虚拟键盘窗（`W60..W62` / `W80..W84`）新增零外链轻量矢量键盘渲染兜底。
- **位报警回读与体检误报修复**：
  - 修复 `event_log_codec.py` 通过 `reg_code` 准确区分 `LB` 位报警与 `LW` 字报警；
  - 修复 `hmi_doctor.py` 中 `FAQ-ALARM-001`（纳入 `pt=50` `eventDisplay`）与 `FAQ-DATALOG-001`（识别 `max_records`/`history_folder`）；
  - `archive_reader.py` 新增 Clean-Room `CLabelObject` 2D 文字库回读，打通落盘真验证。
- **EBPro 自动化编译稳健性**：
  - `weintek_ebpro.py` 新增 `parse_ebpro_compile_output()` 与 DPI 自适应 Qt5 Ribbon 无焦点点击，解决非前台桌面无法弹出编译框与警告漏报问题。
