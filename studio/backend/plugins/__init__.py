# -*- coding: utf-8 -*-
"""品牌插件集合。"""
from ..plugin_bus import PluginRegistry
from .stubs import (
    InovanceInoTouchPlugin,
    McgsProPlugin,
    OpenFuxaPlugin,
    SiemensWinccPlugin,
    WeintekEbxPlugin,
)
from .weintek_ebpro import WeintekEbproPlugin


def build_default_registry() -> PluginRegistry:
    """构建默认 6 槽位插件总线（Card-1 实装，Card-2~6 预留）。"""
    reg = PluginRegistry()
    reg.register(WeintekEbproPlugin())
    reg.register(WeintekEbxPlugin())
    reg.register(McgsProPlugin())
    reg.register(InovanceInoTouchPlugin())
    reg.register(SiemensWinccPlugin())
    reg.register(OpenFuxaPlugin())
    return reg
