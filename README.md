# AutoHMI-Open

> **Offline Industrial HMI Engineering Workbench, Clean-Room Binary Codec, Multi-Brand PLC Tag Importer & AI FAE Toolkit (v1.0.0)**
>
> **离线工业 HMI 工程工作台、洁净室二进制编解码引擎、多品牌 PLC 标签直读与 AI 工控体检工具链（v1.0.0）**

---

> ### ⚠️ Disclaimer / 免责声明
>
> **AutoHMI-Open** is an **independent, Clean-Room open-source research and industrial engineering auxiliary project** released under the MIT License.
> - This project is **NOT affiliated with, endorsed by, or sponsored by Weintek Labs., Inc. (威纶通), Siemens, Omron, Rockwell Automation, Inovance, CODESYS, or Bosch/Syntegon**. All product names, model numbers, and trademarks belong to their respective owners and are referenced solely for interoperability.
> - This repository contains **ZERO vendor manuals, ZERO proprietary binaries/DLLs/EXEs, ZERO copyrighted project templates, ZERO encryption keys, and ZERO customer engineering files**.
> - Optional integration features (such as reading encrypted `.cmtp` containers or invoking a locally installed compiler) operate strictly on user-supplied environment variables, user-owned files, and legally installed software on the user's own machine.

---

## 功能总览 / Feature Overview

**AutoHMI-Open** 是一套 100% 离线、零外部 CDN 的工业 HMI 工程辅助与自动化工具链，覆盖「**标签解析 → 工程建模/生成 → 二进制保真编辑 → 静态体检与安全审计 → 零硬件仿真打点 → 知识检索 → MCP/CLI 自动化**」全链路。

按运行前提分为 **3 个可用性档位**（以下均对照源码真实能力逐项列出，无虚构功能）：

| 档位 / Tier | 核心能力范围 | 运行前提 |
|---|---|---|
| **Tier 1 · 开箱即用**<br>（Win / macOS / Linux） | 离线 Web 工作台、13 工具 stdio MCP Server、`wvs_cli.py`、5 大品牌 PLC 标签直读、114 机型能力矩阵、94 驱动注册表、统一 HMI 体检引擎、竞态雷达、安全审计、AST 安全宏沙盒、零硬件虚拟 Modbus TCP PLC、动态 24 语种管理、3D CAD/PNG 皮肤渲染引擎、本地 SQLite FTS5 知识库 | Python 3.11+ 与 `pip install -r studio/requirements.txt`（**无需任何密钥或原厂软件**） |
| **Tier 2 · 配置 AES 密钥**<br>（跨平台） | Clean-Room `.cmtp/.emtp` 解包/读取、原图与叠底提取、5 大符号型 PLC 端口与符号表正向解析、跨版本二进制 Diff、PLC↔HMI 双向死标签交叉核验、`whmi/2` 原位外科手术式无损回写与 Fail-Closed 绑定守恒闸门 | 配置 16 字节环境变量 `WEINVIEW_CMTP_AES_KEY`（仓库不含密钥）+ 用户自有 `.cmtp/.emtp` 文件 |
| **Tier 3 · 本机可选扩展**<br>（Windows 为主） | 从零写入高级子系统（配方/操作日志/报警/资料取样）、带 PID 重排的 `W20+` 新窗口与 PLC 符号控件克隆注入、`plc_to_hmi_builder` / `aim3000_demo_builder`、本机编译器自动编译验真与仿真器启动 | 用户自备 `emtp_toolkit` 运行环境（`WEINVIEW_SUPEREBPRO_ROOT`）、自有空白底包模板，以及合法安装的 EasyBuilder Pro（`WEINVIEW_EBPRO_DIR`） |

---

## 详细功能清单 / Detailed Capabilities

### 1. 离线 Web 工作台与桌面启动器（Tier 1）
- **零 CDN 纯本地前端**（`studio/frontend/`）：`http://127.0.0.1:18660`，断网环境可用。
- **清爽工作区布局**：双排顶栏（模式徽章、导入/导出/验真入口 + 8 域 Tab：画面、设备、标签、报警、采样、配方、宏/JS、图库）、窗口导航（默认业务窗 + 可切换系统窗）、高保真画布、右侧结构化属性检查器、底部状态条。
- **内嵌功能抽屉**：
  - **零硬件联调台**：一键启停本地虚拟 Modbus TCP PLC、在线读写寄存器、调用宏沙盒试跑并回显变更快照、导出「出厂点检报告」。
  - **知识伴随 & 交叉核验抽屉**：直连本地 FTS5 知识库搜索并高亮 `snippet`、点击展开全文、打开工程自动召回相关 FAQ、一键跑统一体检与 PLC↔HMI 死标签核验。
- **桌面入口**（`studio/desktop_launcher.py`）：自动探测空闲端口并启动本地 FastAPI Sidecar（支持 `--no-browser` 与 `--check-only` 自检）。

### 2. 五大品牌 PLC 标签工程离线直读（Tier 1，`studio/backend/plc_tag_importers/`）
纯 Python 离线直读，统一输出标准化 Tag Schema（`brand / protocol / tag_name / data_type / is_bit / word_size / array_dims / struct_path / access / comment / ebpro_driver_id`），并支持导出 EBPro 标签 CSV：
- **西门子 TIA Portal**（`siemens_tia_ap.py`）：直读 `.ap15`–`.ap21` 完整工程目录（`System/PEData.plf` + `PEData.idx`），按活跃索引过滤僵尸块，解析 PLC Tag Tables 与 Global DB 符号变量（未能 100% 展开的嵌套结构诚实标注 `unresolved_struct`）。
- **欧姆龙 Sysmac Studio**（`omron_sysmac_smc2.py`）：标准库 `zipfile` 直读 `.smc2`，解析 `[SLWD` 全局变量表、IEC 类型、`NetworkPublish` 属性与注释。
- **罗克韦尔 Studio 5000**（`rockwell_l5x.py`）：解析 `<RSLogix5000Content>` `.L5X` XML，展开 Controller/Program Tags、UDT 结构体与多维数组。
- **汇川 AutoShop**（`inovance_autoshop.py`）：解析汇川标签导出 `.csv` 并映射到 `driver_id=627`。
- **CODESYS V3**（`codesys_symbol_xml.py`）：解析 `Symbolconfiguration` `.xml`，递归展开 `TypeUserDef` + `TypeArray` 嵌套结构体数组。

### 3. 多品牌 PLC 地址解析、规则校验与跨品牌迁移（Tier 1）
- **地址规则与解析引擎**（`plc_address_engine.py`、`plc_driver_rules.py`、`io_catalog.py`）：
  - **Local HMI 全部 15 类内部寄存器**：位区（`LB / PLB / LW_Bit / PLW_Bit / RW_Bit / RW_A_Bit / PRW_Bit / RBI`）与字区（`LW / PLW / RW / RW_A / PRW / RWI / EM0~EM15`）。
  - **绝对地址校验**：西门子 S7（`I/Q/M/MW/MD/DBn.DB*` 字节重叠检测）、三菱 FX（`X/Y` 八进制非法拦截）、三菱 Q/iQ-R（十六进制区）、Modbus TCP/RTU（`0x/1x/3x/4x` 只读区写入拦截）、欧姆龙 FINS（`CIO/W/H/D` 位号校验）。
  - **符号寻址校验**：CODESYS / 西门子 / 汇川 / 欧姆龙 / 罗克韦尔符号变量识别，避免误报字节重叠。
- **驱动真值注册表**（`weintek_codec/driver_reg_table.py` + `data/harvested_drivers_497.json`）：收录 **94 款**主流驱动元数据与寄存器编码规则。
- **工程辅助构建**：`udt_builder.py`（UDT 构建）、`fb_blocks.py`（功能块模板）、`tag_remap_service.py`（批量重映射）、`bulk_refactor.py`（批量重构）。

### 4. Clean-Room `.cmtp/.emtp` 二进制编解码与 `whmi/2` 无损保真引擎（Tier 2，`studio/backend/weintek_codec/`）
- **容器与归档层**：`container.py`（头解析与 AES-128-ECB 加解密，密钥仅从环境变量 `WEINVIEW_CMTP_AES_KEY` 读取）、`carchive.py`（MFC `CArchive` 读写）。
- **窗口与对象解析**（`window_slots.py`、`archive_reader.py`）：
  - 自动区分业务窗与系统窗（44 个内置系统窗），精确解析 `underlay_slots` 底层背景窗叠底关系；
  - 提取 `CPartObject` 的 `part_type`、坐标 `rect`、文本、颜色、字体，以及真实 `device` / `address` / `reg_type`；
  - 兼容大屏多锚点 `ShapePicture`、6.08–6.10 JS Object (`0x68`) 版本字与 `co\x01\x00` AES-128-ECB 脚本信封解密。
- **内嵌原图提取**（`picture_library.py`）：解析 `.cmtp` 内嵌图库区，建立 `GUID:frame -> PNG bytes / data URI` 映射，支持多状态按钮/图片帧渲染。
- **5 大符号型 PLC 无损兼容层**（均实现 `delta == 0` 原位透传与正向符号提取，`symbol_tag_codec.py`）：
  - `277` CODESYS V3 (`codesys_277_compat.py`)
  - `535` Siemens S7-1200/1500 Symbolic (`siemens_535_compat.py`)
  - `445` OMRON EtherNet/IP NJ/NX (`omron_445_compat.py`)
  - `121` Rockwell CompactLogix Free Tag (`rockwell_121_compat.py`)
  - `627` Inovance Easy Tag (`inovance_627_compat.py`)
- **原位外科手术式回写与绑定守恒**（`archive_patcher.py`、`whmi_fidelity.py`、`surgical_ops.py`、`inplace_reskin.py`、`archive_diff.py`）：
  - 支持改文字（变长 `CStringW` 自动重算长度头）、改坐标尺寸、改配色、改地址（含位/字错配与系统保留区写入拦截）；
  - **Fail-Closed 绑定守恒闸门（`diff_bindings`）**：严禁未授权的外部 PLC 地址被静默替换为 `Local HMI` / `LW/LB` 假地址；
  - 导出前/后核验图库 PNG SHA-256 哈希一致，支持跨版本 `.cmtp/.emtp` 二进制差分（`archive_diff.py`）。
- **子系统解析器**：`recipe_codec.py`（`CEBRecipeContainerS`）、`event_log_codec.py`（`CEventLog`）、`datalog_codec.py`（`CDataLog` + `CDataFormat`）、`operation_log_codec.py`（全局操作日志开关与保留上限，实测 `byte_exact` 回写）、`macro_codec.py`（宏提取）。
- **PLC↔HMI 双向交叉核验**（`fae_knowledge.py:cross_check_hmi_and_plc`）：对真实 `.cmtp` 与 PLC 标签工程做正向集合差集，精准检出 `matched`、`dead_in_hmi`（死标签）与 `unbound_in_plc`（未绑定标签）。

### 5. 114 机型能力矩阵与分级门控（Tier 1，`model_capability.py`）
基于 `data/hmi_models_497.json` 与 `data/hmi_capability_matrix_202508.json`，实现 **114/114 款机型零漏网分级**（8 档：`T0 / T1 / T2 / T3 / T4 / T5a / T5b / T5c`）：
- 查询任意机型的梯队、工程体积上限（`22.5 / 32 / 64 MB`）与完整能力画像（`get_model_capabilities`）。
- 功能兼容性检查与**显式降级建议**（`check_feature_compatibility`）：
  - 拦截不支持功能并给出替身方案（如 `MT8102iE` 禁 `动作触发`、`cMT1107X` 禁 `JS 元件`、`cMT2109X` 禁 `事件甘特图`、`cMT-G01` 无配方/操作记录等）；
  - 拦截硬互斥规则（`plc_web_browser` 与 `codesys` 不可同时启用）；
  - 校验 `64-bit`（`int64/uint64/double`）跨系列边界（非 cMT 报错阻断，cMT 提示 `±2^48` 截断/精度风险）；
  - 校验 `cmt_viewer` 与 `pc_sim` 运行端限制。
- 在 `model_catalog.py` 中默认排序首位为 `cMT3169X`（`model_id=158`, `1920×1080`, `T4`），并透出 `tier`、`max_project_mb` 与 `capabilities_summary`。

### 6. 统一工控体检引擎、竞态雷达与安全审计（Tier 1）
收口于 `doctor_service.py`（兼容 `whmi/2` `.cmtp` `objects` 与 `whmi/3` IR `widgets` 双向归一化，零漏扫）：
- **常规工程体检**（`hmi_doctor.py`）：越界检查、寄存器冲突与 32-bit 跨字占用、系统保留区（`LW/LB-9xxx`）误写拦截、PLC 地址语法/只读区/字节重叠检查、多语言未绑定与超框检查、**26 条高频踩坑规则**（`data/faq_rules.json`，区分 `defect` 硬缺陷与 `advisory` 工程提醒）。
- **空壳一致性与容量红线**：检出 `pt=69` 未开操作记录、`pt=67` 无配方、`pt=41/57` 无资料取样、报警/事件显示无报警条目；工程体积达上限 `85%` 警告、超 `100%` 硬缺陷阻断。
- **宏与控件竞态静态体检雷达**（`race_detector.py`）：构建寄存器读写依赖图，检出跨宏显隐竞态（`ASYNC_VISIBILITY_RACE`）、同寄存器多写冲突（`MULTI_WRITER_CONFLICT`）、位宽/未启用保护陷阱（`ADDR_WIDTH_OR_ZERO_TRAP`）。
- **出厂前安全审计**（`safety_audit.py`）：检查未绑定控件、危险系统区写入、高风险写操作缺确认/权限等。
- **真实评分门禁**：存在任意 `critical / error` 硬缺陷时严禁评为 A 级。

### 7. 零硬件虚拟 PLC 与 AST 安全宏沙盒（Tier 1）
- **EBPro 宏沙盒解释器**（`macro_sandbox.py`）：
  - 纯 Python 标准库实现，**完全基于 `ast.parse(..., mode="eval")` 白名单求值器（零 `eval()`）**，具备位移量（`<=64`）、序列乘法（`<=4096`）与执行步数防死循环保护；
  - 支持常见宏类型与语句（`bool / short / unsigned short / int / unsigned int / float`、一维数组、`for...next`、`if...then...else...end if`、`GetData / SetData` 及 `unsigned short` 溢出语义）；
  - 提供 `run_macro_cases(macro_source, cases)` 批量边界工况断言与 `after_regs` 快照返回。
- **零硬件虚拟 Modbus TCP 从站**（`virtual_plc.py`、`modbus_monitor.py`）：
  - 纯标准库 `socket / threading / struct` 实现本地回环 Modbus TCP Server，支持标准功能码 **`FC01 / FC02 / FC03 / FC04 / FC05 / FC06 / FC15 / FC16`**；
  - 支持实时读写快照、批量注入测试工况剧本与自动化通电打点验收报告（`run_virtual_commissioning`），可与 `macro_sandbox.py` 联动试跑。

### 8. 动态 24 语种多语言底座（Tier 1，`ir_schema.py`、`subsystems_manager.py`）
- 解除 4 语种硬编码，兼容默认 `zh_CN / en_US / ko_KR / ja_JP`，支持通过 `languages: list[str]` 动态扩展至 **1~24 语种**（按序映射威纶通 `LW-9134 = 0..23`）；超过 24 语种显式报错（`LANGUAGE_LIMIT_EXCEEDED`）。
- 全链路动态支持：自动扫描提取控件文案回绑 `String://`、`.lbl` 二进制导出与回读、CSV 导出/回导往返、多语言爆框检测（`detect_multilang_overflow`）与一键自动缩字（`auto_fit_label_overflow`）。
- 内置非 OS 默认语系检测（`vi_VN / th_TH / ru_RU / ar_SA` 等），在 `doctor_service.py` 自动预警提醒勾选「完整字体文件下载」并关注 `22.5 / 64 MB` 容量红线。

### 9. 本地 SQLite FTS5 知识大脑（Tier 1，`fae_knowledge.py`）
- 纯 Python 标准库 `sqlite3` FTS5 单文件索引（默认落盘 `.cache/kb_497.sqlite`），支持增量签名校验与懒加载建库。
- 默认内置索引：114 款机型、94 款驱动、`doc/02_机型与硬件/system_tag_parsed.json` 系统寄存器定义；可选通过环境变量挂载本地 Markdown FAQ（`WEINVIEW_FAQ_DIR`）与使用手册（`WEINVIEW_MANUAL_PATH`，按章/节/附录切片）。
- 支持 CJK 单字切分、`AND → OR` 自动重排降级查询、原生 FTS5 `snippet` 中文高亮摘要、`get_knowledge_doc(doc_id)` 安全全文读取，以及 `recall_for_project()` 按工程指纹（`model_id / driver_id / features`）自动召回相关条目。

### 10. 离线 3D CAD / GMP 皮肤引擎与工程自动化生成（Tier 1 / Tier 3）
- **离线皮肤与动画资产渲染**（`hmi_skin_assets.py`）：纯离线 2× 超采样渲染工业 GMP 风格 PNG 皮肤素材、16 帧 3D CAD 动画帧与 GIF（无需外部图片服务）。
- **JS Object (`0x68`) 与 HTML 导出**：`js_object_generator.py`（原生 Canvas JS 元件模板）、`html_demo_exporter.py`（离线交互演示页）、`layout_resize.py`（跨分辨率等比缩放）、`window_cloner.py`（窗口克隆）、`project_upgrader.py`（跨机型升级管道）。
- **工程生成与高级子系统写入（Tier 3）**：
  - `plc_to_hmi_builder.py`：直读 PLC 标签文件生成多页 HMI 工程（支持 `--seed-cmtp` 走 `emtp_w20_worker.py` 做 PID 安全 `W20+` 克隆注入真 PLC 符号控件，含 `ThemeConfig` 预留口与落盘文件级真校验；无种子时 Fail-Closed 拦截）；
  - `phase3b_subsystems_builder.py` + `emtp_phase3b_writer.py`：经 `model_capability.py` 门控后从零写入 `CEBRecipeContainerS`（配方）、全局操作日志开关与保留上限、`CEventLog`（位/字阈值报警）、`CDataLog + CDataFormat`（资料取样）；
  - `aim3000_demo_builder.py` / `prod_3169x_builder.py`：标准工业示范工程构建器。

### 11. 13 工具标准 stdio MCP Server 与统一 CLI（Tier 1）
- **MCP Server**（`studio/mcp_server/server.py`，纯标准库 JSON-RPC 2.0，共 **13 个工具**）：
  1. `inspect_project` — 只读解析 `.cmtp/.emtp` 窗口/设备/控件/原图与绑定摘要
  2. `import_whmi2` — 建立 `whmi/2` 保真会话并返回 `session_id` 与 SHA-256
  3. `patch_whmi2` — 追加白名单修改操作 `ops[]`（含地址防呆）
  4. `diff_bindings` — Fail-Closed 绑定守恒审计
  5. `export_whmi2` — 原位无损回写导出新 `.cmtp`
  6. `validate_address` — 校验 15 类 Local HMI 与主流 PLC 地址及 `reg_code`
  7. `verify_ebpro` — 调用本机 EBPro 实机编译验真（Tier 3）
  8. `list_drivers` — 返回已实证的 Local HMI 与 PLC 驱动真值表
  9. `import_plc_tags` — 直读 5 大品牌 PLC 标签工程并返回预览与 CSV
  10. `kb_query` — 毫秒级检索本地 SQLite FTS5 知识库
  11. `plc_hmi_cross_check` — PLC↔HMI 正向符号双向交叉核验
  12. `model_capabilities` — 查询 114 机型能力矩阵与降级策略
  13. `build_hmi_from_plc` — 直读 PLC 标签生成多页真 `.cmtp/.emtp`（支持 `seed_cmtp`）
- **统一 CLI**（`studio/wvs_cli.py`）：
  - `kb build [--force]` / `kb query "<关键词>" [--limit N] [--source ...]` / `kb doc <id>`
  - `cross-check <hmi.cmtp> <plc_file>`
  - `model caps <model> [--features ...] [--targets ...]`
  - `build-from-plc <plc> <out> [--model 158] [--features ...] [--seed-cmtp ...] [--max-pages 6]`

---

## Quick Start / 快速上手

### 方式 1：源码运行（推荐）

```bash
# 1. 克隆并创建虚拟环境
git clone https://github.com/RhysYoung007/AutoHMI-Open.git
cd AutoHMI-Open
python -m venv .venv

# Windows PowerShell:
.\.venv\Scripts\python.exe -m pip install -r studio\requirements.txt
.\.venv\Scripts\python.exe studio\desktop_launcher.py

# Linux / macOS:
./.venv/bin/python -m pip install -r studio/requirements.txt
./.venv/bin/python studio/desktop_launcher.py --no-browser
```

浏览器打开 `http://127.0.0.1:18660/` 即可使用（纯本地离线，零外网 CDN）。

### 方式 2：CLI 与核心自测

```bash
# 检索内置知识库（114 机型 / 94 驱动 / 系统寄存器）
python -m studio.wvs_cli kb query "cMT3169X"

# 查询机型能力矩阵并校验互斥/运行端限制
python -m studio.wvs_cli model caps 158 --features "plc_web_browser,codesys,int64" --targets "hmi,cmt_viewer,pc_sim"

# 生成离线 GMP 风格 PNG 皮肤与 16 帧 3D CAD 动画 GIF
python -c "from studio.backend.hmi_skin_assets import generate_aim3000_assets; print(generate_aim3000_assets('.cache/aim3000_assets')['stage_3d_gif'])"

# 运行核心离线单测（缺失外部样本时自动 skip）
python -m pytest studio/tests/test_p4_macro_sandbox_and_race.py -q

# 运行仓库卫生与安全门禁（UTF-8 无 BOM / 零 CDN / 语法 / 残留进程）
python scripts/gate_check.py
```

### 方式 3：Windows 离线便携版

从 GitHub Releases 下载纯净构建的 `AutoHMI-Open-v1.0.0-win64-portable.zip`（零厂商手册、零模板、零预建库），解压后双击 `AutoHMI-Open.exe`；也可在本地自行打包：

```powershell
python scripts/build_release.py
```

---

## Optional Environment Variables / 可选环境变量

| 环境变量 | 用途 |
|---|---|
| `WEINVIEW_CMTP_AES_KEY` | 16 字节 AES-128-ECB 密钥，用于 Clean-Room `.cmtp` 容器加解密（Tier 2） |
| `WEINVIEW_EBPRO_DIR` | Windows 本机 EasyBuilder Pro 安装目录（Tier 3；未设置时自动探测注册表与常见目录） |
| `WEINVIEW_SUPEREBPRO_ROOT` | 可选 `emtp_toolkit` 运行环境目录（Tier 3） |
| `WEINVIEW_FAQ_DIR` / `WEINVIEW_MANUAL_PATH` | 可选：挂载您本地合法持有的 Markdown FAQ 目录或手册文件，增量索引进 `.cache/kb_497.sqlite` |
| `WEINVIEW_DEMO_DIR` | 可选：挂载您本地工程目录用于提取宏/JS 片段至 FTS5 知识库 |

---

## Repository Structure / 目录结构

```text
AutoHMI-Open/
├── LICENSE                             # MIT License
├── README.md                           # 完整功能说明与跨机可用性矩阵
├── CHANGELOG.md                        # 版本变更记录
├── studio/
│   ├── requirements.txt                # 跨平台纯净 Python 依赖
│   ├── desktop_launcher.py             # 离线桌面启动入口 (127.0.0.1:18660)
│   ├── wvs_cli.py                      # 统一 CLI (kb / cross-check / model caps / build-from-plc)
│   ├── backend/
│   │   ├── app.py                      # FastAPI 离线服务主入口
│   │   ├── paths.py                    # 源码与 frozen exe 统一路径注册表
│   │   ├── doctor_service.py           # 统一工控体检引擎
│   │   ├── hmi_doctor.py               # 布局/地址/多语言与 26 条 FAQ 规则引擎
│   │   ├── race_detector.py            # 宏与控件竞态静态体检雷达
│   │   ├── safety_audit.py             # 出厂前安全审计
│   │   ├── macro_sandbox.py            # AST 白名单安全宏沙盒（零 eval()）
│   │   ├── virtual_plc.py              # 零硬件虚拟 Modbus TCP PLC 从站
│   │   ├── model_capability.py         # 114 机型 8 档能力矩阵与降级规则
│   │   ├── model_catalog.py            # 机型目录与模板匹配（默认 cMT3169X）
│   │   ├── subsystems_manager.py       # 动态 24 语种 / 配方 / 报警 / 取样管理
│   │   ├── plc_to_hmi_builder.py       # PLC 直出多页工程生成器（含 Fail-Closed 验真）
│   │   ├── phase3b_subsystems_builder.py # 4 大高级子系统从零写入总控
│   │   ├── hmi_skin_assets.py          # 离线 2× 超采样 GMP 皮肤与 3D CAD 渲染器
│   │   ├── fae_knowledge.py            # 本地 SQLite FTS5 知识大脑与交叉核验
│   │   ├── whmi_fidelity.py            # whmi/2 保真会话与 Fail-Closed 绑定守恒闸门
│   │   ├── weintek_codec/              # Clean-Room .cmtp/.emtp 编解码与 5 大符号兼容层
│   │   ├── plc_tag_importers/          # 5 大品牌 PLC 标签离线直读解析器
│   │   ├── plugins/                    # 品牌插件总线与可选 EBPro 适配器
│   │   ├── routers/                    # 模块化 FastAPI 路由
│   │   └── data/                       # 脱敏 JSON 目录、能力矩阵与 26 条 FAQ 规则
│   ├── frontend/                       # 零 CDN 纯本地 HTML/CSS/JS 工作台
│   ├── mcp_server/                     # Stdio JSON-RPC 2.0 MCP Server（13 工具）
│   └── tests/                          # 自动化测试套件
├── doc/
│   ├── 02_机型与硬件/system_tag_parsed.json
│   └── 05_设计规范/hmi_design_constitution.md
└── scripts/
    ├── gate_check.py                   # UTF-8 / 零 CDN / 语法 / 安全门禁
    └── build_release.py                # 纯净便携版 PyInstaller 构建脚本
```

---

## License

Released under the [MIT License](LICENSE).
