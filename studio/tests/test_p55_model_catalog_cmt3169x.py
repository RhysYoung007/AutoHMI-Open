# -*- coding: utf-8 -*-
"""P5.5 回归单测：EBPro 497 实采 114 款机型表、默认 cMT3169X (158) 与真 cMT3169X 底包校验。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio.backend.model_catalog import (
    DEFAULT_CMT3169X_TEMPLATE,
    DEFAULT_MODEL_ID,
    DEFAULT_MODEL_NAME,
    load_all_models,
    query_models,
)
from studio.backend.plugins.weintek_ebpro import _resolve_template_for_resolution
from studio.backend.weintek_codec.container import unpack_file
from studio.backend.weintek_codec.window_slots import parse_project_layout


def test_p55_default_model_is_true_cmt3169x() -> None:
    assert DEFAULT_MODEL_ID == 158
    assert DEFAULT_MODEL_NAME == "cMT3169X"

    res = query_models()
    assert res["source_version"] == "6.10.02.497"
    assert res["default_model_id"] == 158
    assert "cMT3169X" in res["default_model_name"]
    assert res["models"][0]["model_id"] == 158
    assert res["models"][0]["resolutions"] == [[1920, 1080]]
    assert res["models"][0]["default_template"] == DEFAULT_CMT3169X_TEMPLATE


def test_p55_cmt3169x_template_is_not_cmthd() -> None:
    tpl = ROOT / "assets" / "templates" / DEFAULT_CMT3169X_TEMPLATE
    assert tpl.is_file()
    cf = unpack_file(tpl)
    ly = parse_project_layout(cf.stream, archive_version=cf.info.archive_version, is_cmt_model=True)
    # 严禁伪装成 cMT-HDM (76) 或 cMT-HD (80)
    assert ly.model_id == 158
    assert ly.screen_w == 1920 and ly.screen_h == 1080

    resolved = _resolve_template_for_resolution(1920, 1080, ext=".cmtp", series="cMT3169X")
    assert resolved.name == DEFAULT_CMT3169X_TEMPLATE


def test_p55_harvested_models_coverage_and_mainstream_specs() -> None:
    models = {m["model_id"]: m for m in load_all_models()}
    assert len(models) >= 110

    # 核心主流机型核验（真实分辨率 + 容器后缀）
    assert models[158]["container_ext"] == ".cmtp" and models[158]["resolutions"] == [[1920, 1080]]  # cMT3169X
    assert models[156]["container_ext"] == ".cmtp" and models[156]["resolutions"] == [[1920, 1080]]  # cMT2167X
    assert models[78]["container_ext"] == ".cmtp" and models[78]["resolutions"] == [[1024, 600]]     # cMT3103
    assert models[159]["container_ext"] == ".cmtp" and "FHDX-820" in models[159]["ebpro_name"]       # cMT-FHDX-820
    assert models[96]["container_ext"] == ".emtp" and models[96]["resolutions"] == [[800, 480]]      # MT8071iE
    assert models[73]["is_gateway"] is True and models[73]["is_headless"] is True                    # cMT-G01
