# -*- coding: utf-8 -*-
"""wvs 统一命令行入口（V2-Phase2.5）。

支持命令：
  python -m studio.wvs_cli kb build [--force]
  python -m studio.wvs_cli kb query "<关键词>" [--limit N] [--source faq|help|model|driver|systag|deliverable|demo_code]
  python -m studio.wvs_cli kb doc <id>
  python -m studio.wvs_cli cross-check <hmi.cmtp> <plc_file>
"""
from __future__ import annotations

import argparse
import json
import sys

from studio.backend.fae_knowledge import (
    build_knowledge_base,
    cross_check_hmi_and_plc,
    get_knowledge_doc,
    query_knowledge_base,
)
from studio.backend.model_capability import check_feature_compatibility, get_model_capabilities
from studio.backend.plc_to_hmi_builder import build_hmi_from_plc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="wvs", description="WeinviewStudio 极简统一内核 CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_kb = sub.add_parser("kb", help="本地 FAE SQLite FTS5 知识大脑")
    kb_sub = p_kb.add_subparsers(dest="kb_cmd", required=True)
    p_build = kb_sub.add_parser("build", help="构建/增量更新 .cache/kb_497.sqlite")
    p_build.add_argument("--force", action="store_true")

    p_q = kb_sub.add_parser("query", help="检索官方手册/FAQ/机型/驱动/系统寄存器/踩坑文档")
    p_q.add_argument("text", help="查询关键词")
    p_q.add_argument("--limit", type=int, default=5)
    p_q.add_argument(
        "--source",
        choices=("faq", "help", "model", "driver", "systag", "deliverable", "demo_code", "manual_202508"),
        default=None,
    )

    p_doc = kb_sub.add_parser("doc", help="按文档 ID 读取完整排查正文")
    p_doc.add_argument("doc_id", type=int, help="知识库文档整数 ID")

    p_cc = sub.add_parser("cross-check", help="PLC↔HMI 正向符号双向交叉核验")
    p_cc.add_argument("hmi", help=".cmtp/.emtp 路径")
    p_cc.add_argument("plc", help="PLC 标签工程文件路径（.ap*/.smc2/.L5X/.xml/.csv）")

    p_mdl = sub.add_parser("model", help="114 机型能力矩阵查询与兼容性校验")
    mdl_sub = p_mdl.add_subparsers(dest="mdl_cmd", required=True)
    p_caps = mdl_sub.add_parser("caps", help="查看指定机型梯队、容量上限与能力表")
    p_caps.add_argument("model", help="model_id 或机型名（如 158 / cMT3169X / MT8102iE）")
    p_caps.add_argument("--features", default="", help="可选：逗号分隔待校验功能列表")
    p_caps.add_argument("--targets", default="hmi", help="可选：运行端 hmi,cmt_viewer,pc_sim")

    p_bfp = sub.add_parser("build-from-plc", help="直读 PLC 标签文件生成多页真 HMI 工程")
    p_bfp.add_argument("plc", help="PLC 标签文件路径")
    p_bfp.add_argument("out", help="输出 .cmtp/.emtp 路径")
    p_bfp.add_argument("--model", default="158", help="目标机型 ID 或名称（默认 158 cMT3169X）")
    p_bfp.add_argument("--features", default="", help="可选：逗号分隔目标功能（用于自动降级演示）")
    p_bfp.add_argument("--seed-cmtp", default=None, help="可选：含真 CPortObject + 真符号表的同品牌种子 .cmtp")
    p_bfp.add_argument("--max-pages", type=int, default=6)

    args = parser.parse_args(argv)
    if args.cmd == "kb" and args.kb_cmd == "build":
        res = build_knowledge_base(force=args.force)
    elif args.cmd == "kb" and args.kb_cmd == "query":
        res = query_knowledge_base(args.text, limit=args.limit, source_filter=args.source)
    elif args.cmd == "kb" and args.kb_cmd == "doc":
        res = get_knowledge_doc(args.doc_id)
    elif args.cmd == "cross-check":
        res = cross_check_hmi_and_plc(args.hmi, args.plc)
    elif args.cmd == "model" and args.mdl_cmd == "caps":
        feats = [x.strip() for x in args.features.split(",") if x.strip()]
        tgs = tuple(x.strip() for x in args.targets.split(",") if x.strip()) or ("hmi",)
        res = check_feature_compatibility(args.model, feats, runtime_targets=tgs) if feats else get_model_capabilities(args.model)
    elif args.cmd == "build-from-plc":
        feats = [x.strip() for x in args.features.split(",") if x.strip()]
        res = build_hmi_from_plc(
            args.plc,
            args.out,
            model_id_or_name=args.model,
            requested_features=feats or None,
            seed_cmtp=args.seed_cmtp,
            max_pages=args.max_pages,
        )
    else:
        parser.error("未知命令")
        return 2

    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
