# AutoHMI-Open

> **Offline Industrial HMI Engineering Workbench, Clean-Room Binary Codec, Multi-Brand PLC Tag Importer & AI FAE Toolkit (v1.1.1)**
>
> **离线工业 HMI 工程工作台、洁净室二进制编解码引擎、多品牌 PLC 标签直读与 AI 工控体检工具链（v1.1.1）**

### Highlights in v1.1.1 / v1.1.1 核心升级亮点
- **Cross-Version Symbolic Safe Loader (`aver=471 & 492`)**: Unified `load_emtp_safe()` + `resolve_section20_start()` covering all 5 symbolic PLC drivers (`535/277/627/445/121`) with rollback-safe `exotic_wtk_read_guard()`.
- **Composable Atomic HMI Restyle Engine (`whmi_restyle_engine.py`)**: 6 zero-hardcoded atomic APIs for lossless structural restyling of existing HMI projects (underlay-safe backdrop injection, `1×1` BMP placeholder protection, strict `state_count` skinning, unused `LW` + periodic macro sequence animation, and `sec11` CJK font hardening).
- **Multiset Binding Conservation Gate**: `diff_bindings(..., mode="multiset", authorized_added=...)` verifies 100% PLC binding conservation even when inserting zero-binding visual layers.
- **Compliance & Desensitization Hardening**: Added dedicated [LEGAL_AND_COMPLIANCE.md](LEGAL_AND_COMPLIANCE.md) covering Clean-Room boundaries, trademark fair use, user-supplied key policy, and industrial equipment safety disclaimers.

### Highlights in v1.1.0 / v1.1.0 核心升级亮点
- **34 Curated + 94 Harvested PLC Drivers**: Ethernet + COM1..3 (11 serial baud rates) + Modbus Server + multi-PLC per screen.
- **5/5 Symbolic PLC Drivers**: Siemens S7CommPlus (`535`), Inovance Easy Tag (`627`), Omron NJ/NX (`445`), Rockwell CompactLogix (`121`), CODESYS V3 (`277`) with `stABStructInfo` PID relocation.
- **Global Controls & Subsystems**: `W0 pt=47` PLC Control, `W1 pt=52` Data Transfer, `pt=67` Multi-Table Recipe binding, 6 word-alarm modes, UAC zero-plaintext parsing, and `0 Errors, 0 Warnings` CJK compilation (`Droid Sans Fallback`).
- **16 stdio MCP Tools & Semantic HMI Copilot**: 5+ `/api/plc/builder/*` endpoints, one-click creation wizard with **Semantic Tag Auto-Compose (recommended)**, proactive copilot capability gating (`cMT3169X` T4 native `JS Object 0x68` 15×15 interactive matrix saving 449–549 widgets vs `MT8102iE` T1 `LW-9200` auto-degradation), and live EBPro/cMT Viewer preview capture.

---

> ### ⚠️ Disclaimer / 免责声明
>
> **AutoHMI-Open** is an **independent, Clean-Room open-source research and industrial engineering auxiliary project** released under the MIT License.
> - This project is **NOT affiliated with, endorsed by, or sponsored by Weintek Labs., Inc. (威纶通), Siemens, Omron, Rockwell Automation, Inovance, CODESYS, or any pharmaceutical or industrial equipment OEM**. All product names, model numbers, and trademarks belong to their respective owners and are referenced solely for interoperability.
> - This repository contains **ZERO vendor manuals, ZERO proprietary binaries/DLLs/EXEs, ZERO copyrighted project templates, ZERO encryption keys, and ZERO customer engineering files**.
> - Optional integration features (such as reading encrypted `.cmtp` containers or invoking a locally installed compiler) operate strictly on user-supplied environment variables, user-owned files, and legally installed software on the user's own machine.

---

## Feature Availability Matrix on a Fresh PC / 跨电脑功能可用性说明

To set clear, honest expectations before you clone, features are divided into **three tiers**:

| Tier / 档位 | Included Capabilities / 包含能力 | Prerequisites on Your PC / 运行前提 |
|---|---|---|
| **Tier 1 · Works Out of the Box**<br>开箱即用（Win / macOS / Linux） | • Offline Zero-CDN Web Workbench (`http://127.0.0.1:18660`)<br>• 11-Tool stdio MCP Server & `wvs_cli.py`<br>• **5-Brand Offline PLC Tag Importers**: Siemens TIA (`.ap16`–`.ap21`), Omron (`.smc2`), Rockwell (`.L5X`), Inovance (`.csv`), CODESYS (`.xml`)<br>• **114-Model HMI Capability Matrix** (`model_capability.py`) & 94-Driver Registry<br>• **Unified HMI Doctor** (`doctor_service.py` + `race_detector.py` + `safety_audit.py` + 26 FAQ rules)<br>• **AST-Safe Macro Sandbox** (`macro_sandbox.py`) & **Virtual PLC** (`virtual_plc.py`)<br>• **Offline 3D CAD & GMP PNG Skin / GIF Asset Engine** (`hmi_skin_assets.py`)<br>• **Local SQLite FTS5 Knowledge Brain** (`fae_knowledge.py`, indexes built-in model/driver/system-register metadata + optional user-supplied docs via env vars) | Python 3.11+ & `pip install -r studio/requirements.txt` (**zero external binaries or keys required**) |
| **Tier 2 · User-Supplied AES Key**<br>配置环境变量后解锁 | • Clean-Room read/parse of `.cmtp` / `.emtp` archives (`weintek_codec`)<br>• Cross-version Archive Diff (`archive_diff.py`)<br>• Bidirectional PLC ↔ HMI Dead-Tag Cross-Check<br>• Surgical In-Place Archive Patching (`archive_patcher.py`) | Set 16-byte env var `WEINVIEW_CMTP_AES_KEY` (never hardcoded or shipped in this repo) + your own `.cmtp`/`.emtp` files |
| **Tier 3 · Optional Local Extensions**<br>可选本机扩展能力 | • From-scratch `.cmtp` builders (`aim3000_demo_builder.py`, `phase3b_subsystems_builder.py`, `plc_to_hmi_builder.py`)<br>• Automated local compilation & simulator launch (`weintek_ebpro.py`) | Requires user-installed `emtp_toolkit` (`WEINVIEW_SUPEREBPRO_ROOT`), user-owned blank `.cmtp`/`.emtp` templates, and (for compile/sim on Windows) a legally installed EasyBuilder Pro (`WEINVIEW_EBPRO_DIR` or standard registry/C:\\EBpro path) |

---

## Quick Start / 快速上手

### Option 1: Run from Source (Recommended / 推荐源码运行)

```bash
# 1. Clone & create virtual environment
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

Open `http://127.0.0.1:18660/` in your browser (100% offline, zero external CDN).

### Option 2: CLI & Offline Verification / 命令行与核心自测

```bash
# Query built-in knowledge index (114 models, 94 drivers, system registers)
python -m studio.wvs_cli kb query "cMT3169X"

# Generate white GMP PNG skin assets & 16-frame 3D CAD animation frames + GIF
python -c "from studio.backend.hmi_skin_assets import generate_aim3000_assets; print(generate_aim3000_assets('.cache/aim3000_assets')['stage_3d_gif'])"

# Run core offline unit tests (external sample tests automatically skip when absent)
python -m pytest studio/tests/test_p4_macro_sandbox_and_race.py studio/tests/test_v2_phase3a_capability_and_builder.py -q

# Run repository hygiene & safety gate
python scripts/gate_check.py
```

### Option 3: Windows Portable Executable / 离线便携版

Download `AutoHMI-Open-v1.1.1-win64-portable.zip` from GitHub Releases (clean build containing zero vendor manuals and zero templates), unzip, and run `AutoHMI-Open.exe`, or build your own locally:

```powershell
python scripts/build_release.py
```

---

## Optional Environment Variables / 可选环境变量

| Variable | Purpose |
|---|---|
| `WEINVIEW_CMTP_AES_KEY` | 16-byte key for Clean-Room `.cmtp` container decryption/encryption (Tier 2) |
| `WEINVIEW_EBPRO_DIR` | Custom EasyBuilder Pro install directory on Windows (Tier 3, auto-detected via Registry & `C:\EBpro*` if unset) |
| `WEINVIEW_SUPEREBPRO_ROOT` | Path to optional `emtp_toolkit` runtime environment (Tier 3) |
| `WEINVIEW_FAQ_DIR` / `WEINVIEW_MANUAL_PATH` | Optional local directories for indexing your own Markdown FAQs/manuals into the local FTS5 SQLite DB |

---

## Repository Structure / 目录结构

```text
AutoHMI-Open/
├── LICENSE                             # MIT License
├── LEGAL_AND_COMPLIANCE.md             # Legal, trademark & industrial safety notice
├── README.md                           # Documentation & compatibility tiers
├── CHANGELOG.md                        # Version history
├── studio/
│   ├── requirements.txt                # Clean cross-platform Python dependencies
│   ├── desktop_launcher.py             # Offline desktop entry point (127.0.0.1:18660)
│   ├── wvs_cli.py                      # Unified CLI (kb / doctor / cross-check)
│   ├── backend/
│   │   ├── app.py                      # FastAPI offline server
│   │   ├── paths.py                    # Source & frozen-exe path registry
│   │   ├── doctor_service.py           # Unified industrial HMI doctor
│   │   ├── hmi_doctor.py               # Layout, addressing, multilang & FAQ rules engine
│   │   ├── race_detector.py            # PLC/HMI write-race auditor
│   │   ├── safety_audit.py             # Pre-commissioning safety auditor
│   │   ├── macro_sandbox.py            # AST-whitelisted macro simulator (zero eval())
│   │   ├── virtual_plc.py              # Zero-hardware virtual PLC register simulator
│   │   ├── model_capability.py         # 114-model 6-tier capability & degradation matrix
│   │   ├── hmi_skin_assets.py          # Offline 2x-supersampled GMP skins & 3D CAD renderer
│   │   ├── fae_knowledge.py            # Local SQLite FTS5 knowledge brain
│   │   ├── weintek_codec/              # Clean-Room .cmtp/.emtp binary codecs
│   │   ├── plc_tag_importers/          # 5-brand offline PLC tag importers
│   │   ├── plugins/                    # Brand plugin bus & optional EBPro adapter
│   │   ├── routers/                    # Modular FastAPI routers
│   │   └── data/                       # Sanitized JSON catalogs & capability matrices
│   ├── frontend/                       # Zero-CDN pure local HTML/CSS/JS workbench
│   ├── mcp_server/                     # Stdio JSON-RPC 2.0 MCP Server (11 tools)
│   └── tests/                          # Automated test suite
├── doc/
│   ├── 02_机型与硬件/system_tag_parsed.json
│   └── 05_设计规范/hmi_design_constitution.md
└── scripts/
    ├── gate_check.py                   # UTF-8 / Zero-CDN / syntax / safety gate
    └── build_release.py                # Clean portable PyInstaller builder
```

---

## License

Released under the [MIT License](LICENSE).
