# -*- coding: utf-8 -*-
"""Card-2 ~ Card-6 多品牌占位插件（调用返回明确 NotImplementedError）。"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ..plugin_bus import BrandDescriptor, BrandDriverPlugin


class _PlannedStubPlugin(BrandDriverPlugin):
    _slot_note: str = ""

    def _raise(self) -> None:
        raise NotImplementedError(self._slot_note)

    def scan_models(self) -> dict[str, Any]:
        self._raise()

    def import_project(self, file_path: Path) -> dict[str, Any]:
        self._raise()

    def export_editable(self, ir: dict[str, Any], out_path: Path) -> dict[str, Any]:
        self._raise()

    def compile_runtime(self, editable_path: Path, out_dir: Path) -> dict[str, Any]:
        self._raise()

    def launch_simulator(
        self, editable_path: Path, capture_png: Path | None = None
    ) -> dict[str, Any]:
        self._raise()


class WeintekEbxPlugin(_PlannedStubPlugin):
    descriptor = BrandDescriptor(
        brand_id="weintek_ebx",
        display_name="威纶通 EasyBuilder X",
        editable_exts=(".ebxprj",),
        runtime_exts=(".ebxobj",),
        status="planned",
        capabilities=("scan_models", "import", "export", "compile", "simulate"),
    )
    _slot_note = "Card-2 威纶通 EBX 预留槽位，待 V1.5 接入"


class McgsProPlugin(_PlannedStubPlugin):
    descriptor = BrandDescriptor(
        brand_id="mcgs_pro",
        display_name="昆仑通态 MCGS",
        editable_exts=(".mcp",),
        runtime_exts=(".mcgrun",),
        status="planned",
        capabilities=("scan_models", "import", "export"),
    )
    _slot_note = "Card-3 昆仑通态 MCGS 预留槽位，待对接 WeinviewEbpro/core/mcgs_service.py"


class InovanceInoTouchPlugin(_PlannedStubPlugin):
    descriptor = BrandDescriptor(
        brand_id="inovance_inotouch",
        display_name="汇川 InoTouchPad",
        editable_exts=(".hmiproj",),
        runtime_exts=(".hmiobj",),
        status="planned",
        capabilities=("scan_models", "import", "export"),
    )
    _slot_note = "Card-4 汇川 InoTouchPad 预留槽位，待 V2.0 接入"


class SiemensWinccPlugin(_PlannedStubPlugin):
    descriptor = BrandDescriptor(
        brand_id="siemens_wincc",
        display_name="西门子 WinCC",
        editable_exts=(".smart", ".ap18"),
        runtime_exts=(".fwx",),
        status="planned",
        capabilities=("scan_models", "import", "export"),
    )
    _slot_note = "Card-5 西门子 WinCC 预留槽位，待 V2.0 接入"


class OpenFuxaPlugin(_PlannedStubPlugin):
    descriptor = BrandDescriptor(
        brand_id="open_fuxa",
        display_name="开源 Web SCADA (FUXA)",
        editable_exts=(".json",),
        runtime_exts=(".json",),
        status="planned",
        capabilities=("export", "simulate"),
    )
    _slot_note = "Card-6 开源 Web SCADA (FUXA) 预留槽位，待 V2.0 接入"
