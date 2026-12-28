# -*- coding: utf-8 -*-
"""BrandDriverPlugin 抽象基类与 PluginRegistry 总线（严格遵循 specs/06）。"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class BrandDescriptor:
    brand_id: str
    display_name: str
    editable_exts: tuple[str, ...]
    runtime_exts: tuple[str, ...]
    status: str  # "ready" | "planned"
    capabilities: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class BrandDriverPlugin(ABC):
    descriptor: BrandDescriptor

    @abstractmethod
    def scan_models(self) -> dict[str, Any]:
        """自动扫描本机软件版本、可用机型与分辨率清单。"""

    @abstractmethod
    def import_project(self, file_path: Path) -> dict[str, Any]:
        """读取老工程并转换为 Canonical HMI IR v1（含不支持控件的只读跳过摘要）。"""

    @abstractmethod
    def export_editable(self, ir: dict[str, Any], out_path: Path) -> dict[str, Any]:
        """将 Canonical HMI IR v1 离线导出为可编辑工程文件（不开原厂 GUI）。"""

    @abstractmethod
    def compile_runtime(self, editable_path: Path, out_dir: Path) -> dict[str, Any]:
        """调用原厂编译器生成无错下载运行文件。"""

    @abstractmethod
    def launch_simulator(
        self, editable_path: Path, capture_png: Path | None = None
    ) -> dict[str, Any]:
        """启动离线模拟；若提供 capture_png 则执行 Per-Monitor DPI Aware V2 完整客户区截图。"""


class PluginRegistry:
    """多品牌触摸屏插件注册表（万用背板）。"""

    def __init__(self) -> None:
        self._plugins: dict[str, BrandDriverPlugin] = {}

    def register(self, plugin: BrandDriverPlugin) -> None:
        bid = plugin.descriptor.brand_id
        if bid in self._plugins:
            raise ValueError(f"品牌插件重复注册: {bid}")
        self._plugins[bid] = plugin

    def get(self, brand_id: str) -> BrandDriverPlugin:
        if brand_id not in self._plugins:
            raise KeyError(f"未注册的品牌插件: {brand_id}")
        return self._plugins[brand_id]

    def list_descriptors(self) -> list[dict[str, Any]]:
        return [p.descriptor.to_dict() for p in self._plugins.values()]

    def ready_brand_ids(self) -> list[str]:
        return [
            bid for bid, p in self._plugins.items() if p.descriptor.status == "ready"
        ]
