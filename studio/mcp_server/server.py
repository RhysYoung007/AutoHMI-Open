# -*- coding: utf-8 -*-
"""WeinviewStudio 标准 stdio MCP Server（纯 Python 标准库 JSON-RPC 2.0，零外网依赖）。

暴露 8 个高内聚工具：
  1. inspect_project   — 读取 .cmtp/.emtp 窗口/设备/控件/原图与绑定摘要
  2. import_whmi2      — 建立 whmi/2 保真会话，返回 session_id 与 SHA-256
  3. patch_whmi2       — 向会话提交 ops[] 白名单修改清单
  4. diff_bindings     — 执行 Fail-Closed 绑定守恒审计
  5. export_whmi2      — 原位无损回写导出新 .cmtp
  6. validate_address  — 校验 Local HMI 15 类内部变量与主流 PLC 绝对地址
  7. verify_ebpro      — 调用本机 EBPro 6.10.02.497 实机编译验真
  8. list_drivers      — 返回已实证的 Local HMI 与 PLC 驱动真值清单
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio.backend.weintek_codec.archive_reader import read_weintek_archive
from studio.backend.weintek_codec.driver_reg_table import (
    DRIVER_SPECS,
    format_address_str,
    resolve_any_driver_area,
)
from studio.backend.whmi_fidelity import (
    create_fidelity_session_from_file,
    diff_bindings as run_diff_bindings,
    export_fidelity_session,
    extract_binding_map,
    get_fidelity_session,
    validate_fidelity_ops,
)

SERVER_INFO = {"name": "weinview-studio-mcp", "version": "1.0.0-p3"}
PROTOCOL_VERSION = "2024-11-05"

TOOLS: list[dict[str, Any]] = [
    {
        "name": "inspect_project",
        "description": "只读解析 .cmtp/.emtp 工程，返回窗口、underlay、设备、绑定与原图摘要",
        "inputSchema": {
            "type": "object",
            "properties": {"path": {"type": "string", "description": "本地 .cmtp/.emtp 绝对路径"}},
            "required": ["path"],
        },
    },
    {
        "name": "import_whmi2",
        "description": "以 whmi/2 保真模式导入工程，保留原件 gzip 快照与 SHA-256 指纹，返回 session_id",
        "inputSchema": {
            "type": "object",
            "properties": {"path": {"type": "string", "description": "本地 .cmtp/.emtp 绝对路径"}},
            "required": ["path"],
        },
    },
    {
        "name": "patch_whmi2",
        "description": "向指定 whmi/2 会话追加白名单修改操作 ops[]（含地址防呆校验）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string"},
                "ops": {"type": "array", "items": {"type": "object"}},
                "driver_key": {"type": "string", "default": "local_hmi"},
            },
            "required": ["session_id", "ops"],
        },
    },
    {
        "name": "diff_bindings",
        "description": "执行 Fail-Closed 绑定守恒闸门检查，拦截未授权的外部 PLC 地址被降级为 LW/LB",
        "inputSchema": {
            "type": "object",
            "properties": {
                "before": {"type": "object"},
                "after": {"type": "object"},
                "authorized_keys": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["before", "after"],
        },
    },
    {
        "name": "export_whmi2",
        "description": "按 whmi/2 原位回写策略导出新 .cmtp（不覆盖原件，自动过绑定守恒与 PNG 哈希核验）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string"},
                "out_path": {"type": "string"},
                "driver_key": {"type": "string", "default": "local_hmi"},
            },
            "required": ["session_id", "out_path"],
        },
    },
    {
        "name": "validate_address",
        "description": "基于 driver_reg_table 校验 15 类 Local HMI 与主流 PLC 地址，返回真实 reg_code 与纯编号格式",
        "inputSchema": {
            "type": "object",
            "properties": {
                "driver": {"type": "string", "description": "驱动 key 或 driver_id（如 local_hmi / mitsubishi_fx5u_eth / 427）"},
                "address": {"type": "string"},
                "for_write": {"type": "boolean", "default": False},
            },
            "required": ["driver", "address"],
        },
    },
    {
        "name": "verify_ebpro",
        "description": "调用本机 EasyBuilder Pro 6.10.02.497 对 .cmtp 执行唯一文件名防缓存实机编译验真",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "out_dir": {"type": "string"},
            },
            "required": ["path"],
        },
    },
    {
        "name": "list_drivers",
        "description": "返回已实证的 Local HMI（15 类寄存器）与高频绝对地址 PLC 驱动真值表",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "import_plc_tags",
        "description": "直读四大标签型 PLC 工程（西门子 .ap15-.ap21、欧姆龙 .smc2、罗克韦尔 .L5X、CODESYS V3 .xml），返回标准化标签摘要与 EBPro CSV",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "本地 PLC 工程/标签文件绝对路径"},
                "preview_limit": {"type": "integer", "default": 50},
                "device_name": {"type": "string", "default": "PLC"},
            },
            "required": ["path"],
        },
    },
    {
        "name": "kb_query",
        "description": "毫秒级检索本地 SQLite FTS5 知识库（2,864 篇官方文档/FAQ/机型/驱动，AND->OR 自动降级）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "limit": {"type": "integer", "default": 5},
                "source": {"type": "string", "description": "可选：faq|help|model|driver|systag|deliverable|demo_code|manual_202508"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "plc_hmi_cross_check",
        "description": "执行真实 PLC↔HMI 符号交叉核验，检出 matched / dead_in_hmi / unbound_in_plc",
        "inputSchema": {
            "type": "object",
            "properties": {
                "hmi_path": {"type": "string"},
                "plc_path": {"type": "string"},
            },
            "required": ["hmi_path", "plc_path"],
        },
    },
    {
        "name": "model_capabilities",
        "description": "查询 114 机型能力矩阵梯队/上限，并可选校验功能集兼容性与降级建议",
        "inputSchema": {
            "type": "object",
            "properties": {
                "model": {"type": "string", "description": "model_id 或机型名"},
                "features": {"type": "array", "items": {"type": "string"}},
                "runtime_targets": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["model"],
        },
    },
    {
        "name": "build_hmi_from_plc",
        "description": "直读 PLC 标签文件生成带公共母版与自动降级的多页真 .cmtp/.emtp HMI 工程",
        "inputSchema": {
            "type": "object",
            "properties": {
                "plc_path": {"type": "string"},
                "out_path": {"type": "string"},
                "model": {"type": "string", "default": "158"},
                "features": {"type": "array", "items": {"type": "string"}},
                "seed_cmtp": {"type": "string", "description": "含真 CPortObject + 真符号表的同品牌种子 .cmtp"},
                "max_pages": {"type": "integer", "default": 6},
            },
            "required": ["plc_path", "out_path"],
        },
    },
    {
        "name": "build_plc_project",
        "description": "一键生成多品牌以太网/串口 PLC 工程（34 款精标+94 款收割驱动、11 类控件、安全等级 A..L、位互锁、W0 全局控制、W1 资料传输、跨 PLC 宏与 UAC）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "out_path": {"type": "string"},
                "spec": {"type": "object", "description": "含 ports/widgets/alarms/datalogs/tags/plc_controls/data_transfers/macros/uac_users"},
                "template_path": {"type": "string"},
                "verify_readback": {"type": "boolean", "default": True},
            },
            "required": ["out_path", "spec"],
        },
    },
    {
        "name": "build_subsystems_project",
        "description": "从零二进制写入配方数据库(支持多表 pt=67 绑定)、6 种字报警、资料取样与操作日志(支持存储介质)并执行机型能力门控",
        "inputSchema": {
            "type": "object",
            "properties": {
                "out_path": {"type": "string"},
                "model": {"type": "string", "default": "158"},
                "recipes": {"type": "array", "items": {"type": "object"}},
                "alarms": {"type": "array", "items": {"type": "object"}},
                "datalogs": {"type": "array", "items": {"type": "object"}},
                "operation_log": {"type": "object"},
                "recipe_table_index": {"type": "integer", "default": 0},
                "theme_id": {"type": "string", "default": "weintek_blue"},
            },
            "required": ["out_path"],
        },
    },
    {
        "name": "validate_macro_plc",
        "description": "静态校验 EBPro 宏源码中全部 GetData/SetData 跨 PLC 设备名、寄存器区域与只读区写拦截",
        "inputSchema": {
            "type": "object",
            "properties": {
                "macro_source": {"type": "string"},
                "ports": {"type": "array", "items": {"type": "object"}},
                "macro_name": {"type": "string", "default": ""},
            },
            "required": ["macro_source"],
        },
    },
]


def _handle_tool_call(name: str, args: dict[str, Any]) -> dict[str, Any]:
    if name == "inspect_project":
        p = Path(str(args["path"])).resolve()
        arch = read_weintek_archive(p)
        sc = arch.get("scene") or {}
        biz = sc.get("windows") or []
        return {
            "ok": True,
            "format": arch.get("format"),
            "native": arch.get("native"),
            "width": sc.get("width"),
            "height": sc.get("height"),
            "business_window_count": len(biz),
            "system_window_count": len(sc.get("system_windows") or []),
            "windows": [
                {
                    "id": w.get("id"),
                    "name": w.get("name"),
                    "underlay_slots": w.get("underlay_slots") or [],
                    "object_count": len(w.get("objects") or []),
                }
                for w in biz
            ],
            "binding_count": len(extract_binding_map(arch)),
        }

    if name == "import_whmi2":
        sess = create_fidelity_session_from_file(Path(str(args["path"])))
        return {"ok": True, **sess.to_meta()}

    if name == "patch_whmi2":
        sess = get_fidelity_session(str(args["session_id"]))
        if sess is None:
            return {"ok": False, "error": f"SESSION_NOT_FOUND:{args['session_id']}"}
        valid, rejected = validate_fidelity_ops(
            list(args.get("ops") or []),
            driver_key=str(args.get("driver_key") or "local_hmi"),
        )
        sess.ops.extend(valid)
        return {
            "ok": len(rejected) == 0,
            "session_id": sess.session_id,
            "accepted_count": len(valid),
            "rejected": rejected,
            "total_ops": len(sess.ops),
        }

    if name == "diff_bindings":
        return run_diff_bindings(
            dict(args.get("before") or {}),
            dict(args.get("after") or {}),
            authorized_keys=set(args.get("authorized_keys") or []),
        )

    if name == "export_whmi2":
        sess = get_fidelity_session(str(args["session_id"]))
        if sess is None:
            return {"ok": False, "error": f"SESSION_NOT_FOUND:{args['session_id']}"}
        return export_fidelity_session(
            sess,
            Path(str(args["out_path"])),
            driver_key=str(args.get("driver_key") or "local_hmi"),
        )

    if name == "validate_address":
        drv = str(args["driver"])
        addr = str(args["address"])
        info, pure, err = resolve_any_driver_area(drv, addr, for_write=bool(args.get("for_write", False)))
        if err or info is None:
            return {"ok": False, "driver": drv, "address": addr, "error": err or "INVALID"}
        return {
            "ok": True,
            "driver": drv,
            "address": addr,
            "area": info["area"],
            "reg_code": info["reg_code"],
            "reg_code_hex": f"0x{info['reg_code']:02X}",
            "is_bit": info["is_bit"],
            "readonly": info["readonly"],
            "ebpro_address_str": pure,
        }

    if name == "verify_ebpro":
        from studio.backend.plugins.weintek_ebpro import WeintekEbproPlugin

        cmtp = Path(str(args["path"])).resolve()
        out_dir = Path(str(args.get("out_dir") or cmtp.parent)).resolve()
        return WeintekEbproPlugin().compile_runtime(cmtp, out_dir)

    if name == "list_drivers":
        return {
            "ok": True,
            "count": len(DRIVER_SPECS),
            "drivers": [
                {
                    "key": d.key,
                    "display_name": d.display_name,
                    "driver_id": d.driver_id,
                    "default_port": d.default_port,
                    "default_station": d.default_station,
                    "area_count": len(d.areas),
                    "areas": list(d.areas.keys()),
                }
                for d in DRIVER_SPECS
            ],
        }

    if name == "import_plc_tags":
        from studio.backend.plc_tag_importers import export_tags_to_ebpro_csv, import_plc_tags as _imp_tags

        res = _imp_tags(Path(str(args["path"])))
        tags = res.get("tags") or []
        lim = max(1, min(500, int(args.get("preview_limit") or 50)))
        dev = str(args.get("device_name") or "PLC")
        out = {k: v for k, v in res.items() if k != "tags"}
        out["preview_count"] = min(len(tags), lim)
        out["tags_preview"] = tags[:lim]
        out["ebpro_csv_preview"] = "\n".join(export_tags_to_ebpro_csv(tags[:lim], device_name=dev).splitlines()[:25])
        return out

    if name == "kb_query":
        from studio.backend.fae_knowledge import query_knowledge_base

        return query_knowledge_base(
            str(args["query"]),
            limit=max(1, min(20, int(args.get("limit") or 5))),
            source_filter=args.get("source") or None,
        )

    if name == "plc_hmi_cross_check":
        from studio.backend.fae_knowledge import cross_check_hmi_and_plc

        return cross_check_hmi_and_plc(str(args["hmi_path"]), str(args["plc_path"]))

    if name == "model_capabilities":
        from studio.backend.model_capability import check_feature_compatibility, get_model_capabilities

        feats = list(args.get("features") or [])
        tgs = tuple(args.get("runtime_targets") or ("hmi",))
        if feats:
            return check_feature_compatibility(args["model"], feats, runtime_targets=tgs)
        return {"ok": True, **get_model_capabilities(args["model"])}

    if name == "build_hmi_from_plc":
        from studio.backend.plc_to_hmi_builder import build_hmi_from_plc

        return build_hmi_from_plc(
            str(args["plc_path"]),
            str(args["out_path"]),
            model_id_or_name=args.get("model") or 158,
            requested_features=args.get("features"),
            seed_cmtp=args.get("seed_cmtp"),
            max_pages=int(args.get("max_pages") or 6),
        )

    if name == "build_plc_project":
        from studio.backend.weintek_codec.plc_driver_builder import build_plc_project_from_template

        return build_plc_project_from_template(
            str(args["out_path"]),
            dict(args.get("spec") or {}),
            template_path=args.get("template_path"),
            verify_readback=bool(args.get("verify_readback", True)),
        )

    if name == "build_subsystems_project":
        from studio.backend.phase3b_subsystems_builder import build_phase3b_subsystems_project

        return build_phase3b_subsystems_project(
            str(args["out_path"]),
            model_id_or_name=args.get("model") or 158,
            recipes=args.get("recipes"),
            alarms=args.get("alarms"),
            datalogs=args.get("datalogs"),
            operation_log=args.get("operation_log"),
            recipe_table_index=int(args.get("recipe_table_index") or 0),
            theme_id=str(args.get("theme_id") or "weintek_blue"),
        )

    if name == "validate_macro_plc":
        from studio.backend.weintek_codec.ebpro_advanced_codec import validate_macro_plc_bindings

        return validate_macro_plc_bindings(
            str(args.get("macro_source") or ""),
            list(args.get("ports") or []),
            macro_name=str(args.get("macro_name") or ""),
        )

    raise ValueError(f"UNKNOWN_TOOL:{name}")


def _send(obj: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def handle_request(msg: dict[str, Any]) -> dict[str, Any] | None:
    req_id = msg.get("id")
    method = str(msg.get("method") or "")
    params = msg.get("params") or {}

    if req_id is None:
        return None  # notification

    try:
        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": SERVER_INFO,
                },
            }
        if method == "ping":
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
        if method == "tools/call":
            tname = str(params.get("name") or "")
            targs = params.get("arguments") or {}
            payload = _handle_tool_call(tname, targs)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
                    "isError": not bool(payload.get("ok", True)),
                },
            }
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }
    except Exception as exc:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32000, "message": str(exc)},
        }


def main() -> None:
    for line in sys.stdin:
        raw = line.strip()
        if not raw:
            continue
        try:
            msg = json.loads(raw)
        except json.JSONDecodeError as exc:
            _send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(exc)}})
            continue
        resp = handle_request(msg)
        if resp is not None:
            _send(resp)


if __name__ == "__main__":
    main()
