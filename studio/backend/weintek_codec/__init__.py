# -*- coding: utf-8 -*-
"""WeinviewStudio Clean-Room 威纶通工程容器与窗口槽编解码库。

设计说明：
  - 100% Clean-Room 自研实现，零依赖 superebpro-mcp-main；
  - 容器头与 CArchive 公开协议原理参考 Apache-2.0 许可的 langsisi/ebpro_hmi_mcp；
  - AES-128-ECB 密钥仅从环境变量 WEINVIEW_CMTP_AES_KEY 读取，绝不硬编码或打印。
"""
from .archive_patcher import (
    PatchValidationError,
    patch_archive_bytes,
    patch_archive_file,
    validate_plc_address_edit,
)
from .archive_reader import read_weintek_archive
from .carchive import CArchiveError, Reader, Writer
from .codesys_277_compat import (
    CODESYS_DEV_NAME,
    CODESYS_DRIVER_ID,
    CODESYS_REG_TYPES,
    REG_BOOL as CODESYS_REG_BOOL,
    REG_BOOL_ARR as CODESYS_REG_BOOL_ARR,
    REG_INT as CODESYS_REG_INT,
    REG_REAL as CODESYS_REG_REAL,
    codesys_277_compat,
)
from .siemens_535_compat import (
    SIEMENS_535_DEV_NAME,
    SIEMENS_535_DRIVER_ID,
    siemens_535_compat,
)
from .omron_445_compat import (
    OMRON_445_DEV_NAME,
    OMRON_445_DRIVER_ID,
    omron_445_compat,
)
from .rockwell_121_compat import (
    ROCKWELL_121_DEV_NAME,
    ROCKWELL_121_DRIVER_ID,
    rockwell_121_compat,
)
from contextlib import ExitStack, contextmanager
from typing import Any

from .emtp_safe_loader import (
    EXOTIC_WTK_PART_TYPES,
    emtp_safe_compat,
    exotic_wtk_read_guard,
    load_emtp_safe,
    resolve_section20_start,
)
from .inovance_627_compat import (
    INOVANCE_627_DEV_NAME,
    INOVANCE_627_DRIVER_ID,
    inovance_627_compat,
)

SYMBOLIC_COMPAT_DRIVERS: dict[int, Any] = {
    CODESYS_DRIVER_ID: codesys_277_compat,
    OMRON_445_DRIVER_ID: omron_445_compat,
    SIEMENS_535_DRIVER_ID: siemens_535_compat,
    ROCKWELL_121_DRIVER_ID: rockwell_121_compat,
    INOVANCE_627_DRIVER_ID: inovance_627_compat,
}


@contextmanager
def symbolic_compat_for_drivers(driver_ids: list[int] | set[int] | None = None):
    """按 driver_id 自动挂载一个或多个标签型 PLC 无损透传兼容层（277/445/535/121/627）。"""
    ids = list(SYMBOLIC_COMPAT_DRIVERS.keys()) if driver_ids is None else sorted(set(int(d) for d in driver_ids))
    with ExitStack() as stack:
        for did in ids:
            ctx_fn = SYMBOLIC_COMPAT_DRIVERS.get(did)
            if ctx_fn is not None:
                stack.enter_context(ctx_fn())
        yield
from .driver_reg_table import (
    DRIVER_SPECS,
    DriverRegSpec,
    LOCAL_HMI_AREAS,
    RegAreaSpec,
    format_address_str,
    get_driver_spec,
    match_driver_spec,
)
from .datalog_codec import (
    CALIBRATION_META as DATALOG_CALIBRATION_META,
    DataLogChannel,
    DataLogInfo,
    parse_datalogs,
    patch_widget_datalog_index,
    read_widget_datalog_index,
    validate_datalogs,
)
from .event_log_codec import (
    EVENT_LOG_CALIBRATION_META,
    AlarmInfo,
    parse_alarms,
    validate_alarms,
)
from .macro_codec import (
    MacroInfo,
    parse_macros,
    validate_macros,
)
from .recipe_codec import (
    RECIPE_VIEW_CALIBRATION_META,
    RecipeFieldInfo,
    RecipeTableInfo,
    parse_recipes,
    read_recipe_view_table_name,
    validate_recipes,
)
from .symbol_tag_codec import (
    detect_operation_log_enabled,
    parse_devices_and_tags,
)
from .container import (
    ContainerError,
    ContainerFile,
    ContainerInfo,
    compute_archive_version,
    pack_bytes,
    parse_header,
    probe_file,
    save_file,
    unpack_bytes,
    unpack_file,
)
from .picture_library import (
    PictureGroupEntry,
    PictureLibraryResult,
    RawImageEntry,
    export_extracted_pngs,
    extract_picture_library,
)
from .window_insert_compat import (
    extract_native_pt45_safe,
    insert_window_slot_compat,
    locate_pt45_rect_offset,
    patch_pt45_safe,
)
from .window_slots import (
    ProjectLayout,
    WindowSlotInfo,
    build_pt45_background_object,
    insert_empty_window_slot,
    parse_project_layout,
)

__all__ = [
    "AlarmInfo",
    "CArchiveError",
    "CODESYS_DEV_NAME",
    "CODESYS_DRIVER_ID",
    "CODESYS_REG_BOOL",
    "CODESYS_REG_BOOL_ARR",
    "CODESYS_REG_INT",
    "CODESYS_REG_REAL",
    "CODESYS_REG_TYPES",
    "ContainerError",
    "ContainerFile",
    "ContainerInfo",
    "DATALOG_CALIBRATION_META",
    "DRIVER_SPECS",
    "DataLogChannel",
    "DataLogInfo",
    "DriverRegSpec",
    "EVENT_LOG_CALIBRATION_META",
    "LOCAL_HMI_AREAS",
    "MacroInfo",
    "PatchValidationError",
    "PictureGroupEntry",
    "PictureLibraryResult",
    "ProjectLayout",
    "RECIPE_VIEW_CALIBRATION_META",
    "EXOTIC_WTK_PART_TYPES",
    "RawImageEntry",
    "Reader",
    "RecipeFieldInfo",
    "RecipeTableInfo",
    "RegAreaSpec",
    "WindowSlotInfo",
    "Writer",
    "build_pt45_background_object",
    "codesys_277_compat",
    "compute_archive_version",
    "detect_operation_log_enabled",
    "emtp_safe_compat",
    "exotic_wtk_read_guard",
    "export_extracted_pngs",
    "extract_native_pt45_safe",
    "extract_picture_library",
    "format_address_str",
    "get_driver_spec",
    "insert_empty_window_slot",
    "insert_window_slot_compat",
    "load_emtp_safe",
    "locate_pt45_rect_offset",
    "match_driver_spec",
    "pack_bytes",
    "parse_alarms",
    "parse_datalogs",
    "parse_devices_and_tags",
    "parse_header",
    "parse_macros",
    "parse_project_layout",
    "parse_recipes",
    "patch_archive_bytes",
    "patch_archive_file",
    "patch_pt45_safe",
    "patch_widget_datalog_index",
    "probe_file",
    "read_recipe_view_table_name",
    "read_weintek_archive",
    "read_widget_datalog_index",
    "resolve_section20_start",
    "save_file",
    "unpack_bytes",
    "unpack_file",
    "validate_alarms",
    "validate_datalogs",
    "validate_macros",
    "validate_plc_address_edit",
    "validate_recipes",
]
