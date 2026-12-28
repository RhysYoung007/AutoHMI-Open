"""P7-G8.5 实机工程全量高保真容错导入回归测试。"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from studio.backend.plugins.weintek_ebpro import WeintekEbproPlugin

REPO_ROOT = Path(__file__).resolve().parents[2]

DEMO_CASES = [
    ("pack_sealer", "demo/包装行业封膜包装机-UI模板/包装行业封膜包装机-UI模板/包装行业封膜包装机.cmtp", 1024, 600),
    ("3c_assembly", "demo/3C行业全自动组装机-UI模板/3C行业全自动组装机-UI模板/3C行业全自动组装机.cmtp", 1024, 600),
    ("pv_compressor", "demo/光伏行业空压机-UI模板/光伏行业空压机-UI模板/光伏行业空压机.cmtp", 1024, 600),
    ("semi_polish", "demo/半导体行业研磨抛光机-UI模板/半导体行业研磨抛光机-UI模板/半导体行业研磨抛光机.cmtp", 1024, 600),
    ("li_coater", "demo/锂电行业涂布机-UI模板/锂电行业涂布机-UI模板/锂电行业涂布机-UI模板/锂电行业涂布机.cmtp", 1024, 600),
    ("li_winder", "demo/锂电行业自动卷绕机-UI模板/锂电行业自动卷绕机-UI模板/锂电行业自动卷绕机.cmtp", 1024, 600),
    ("hmitest", "demo/anli/HmiTest.cmtp", 1920, 1080),
    ("tk8072ip", "demo/28_深圳公司_广州钜强_TK8072iP.emtp", 800, 480),
]


def _assert_clean_import(res: dict) -> None:
    ir = res["ir"]
    wins = ir["windows"]
    sys_wins = [w for w in wins if w.get("window_group") == "system"]
    user_wins = [w for w in wins if w.get("window_group") != "system"]
    assert len(sys_wins) == 44, f"系统窗口应为 44，实际 {len(sys_wins)}"
    assert len(user_wins) >= 1, "至少应导入 1 个业务窗口"
    for w in user_wins:
        for wg in w.get("widgets") or []:
            assert not str(wg.get("id", "")).startswith("ro_txt_"), "禁止残留 ro_txt_ 假降级控件"
            assert "\ufffd" not in json.dumps(wg, ensure_ascii=False), "禁止出现 UTF-8 替换乱码字符"
            assert "{'device'" not in str(wg.get("address", "")), "禁止出现字典字符串脏地址"


def test_p7g85_export_roundtrip_strict_import(tmp_path: Path) -> None:
    """标准导出工程应走 strict 通道无损导入且保留 44 系统窗。"""
    plugin = WeintekEbproPlugin()
    from studio.backend.ir_schema import make_empty_ir

    ir = make_empty_ir(title="P7G85_Roundtrip", width=1024, height=600)
    ir["windows"].append(
        {
            "id": 11,
            "title": "主控画面",
            "window_group": "normal",
            "width": 1024,
            "height": 600,
            "background": "#F3F6FA",
            "widgets": [
                {
                    "id": "b1",
                    "kind": "bit_switch",
                    "rect": [100, 100, 240, 150],
                    "address": "LB10",
                    "props": {"off_text": "启动", "on_text": "运行中"},
                }
            ],
        }
    )
    out_cmtp = tmp_path / "p7g85_rt.cmtp"
    plugin.export_editable(ir, out_cmtp)
    res = plugin.import_project(out_cmtp)
    assert res["degraded"] is False
    _assert_clean_import(res)


@pytest.mark.parametrize("name,rel_path,exp_w,exp_h", DEMO_CASES)
def test_p7g85_all_demo_projects_high_fidelity_import(
    name: str, rel_path: str, exp_w: int, exp_h: int
) -> None:
    """全部 8 个真实 demo/ 工程必须高保真容错导入（0 黑屏降级、44 系统窗、0 乱码）。"""
    path = REPO_ROOT / rel_path
    if not path.exists():
        pytest.skip(f"本地未包含只读样本: {name}")
    plugin = WeintekEbproPlugin()
    res = plugin.import_project(path)
    assert res["degraded"] is False, f"{name} 不应降级: {res.get('warnings')}"
    _assert_clean_import(res)
    ir = res["ir"]
    res_info = ir["project"]["resolution"]
    assert (res_info["width"], res_info["height"]) == (exp_w, exp_h)
    user_wins = [w for w in ir["windows"] if w.get("window_group") != "system"]
    total_widgets = sum(len(w.get("widgets") or []) for w in user_wins)
    assert total_widgets >= 10, f"{name} 导入控件数过少: {total_widgets}"
    assert "skipped_objects" in res


def test_p7g85_corrupt_file_safe_light_fallback(tmp_path: Path) -> None:
    """损坏文件必须安全回退至浅色诊断页（44 系统窗、0 ro_txt_、有可读告警）。"""
    bad = tmp_path / "corrupt_sample.cmtp"
    bad.write_bytes(b"NOT_A_VALID_CMTP_CONTAINER_DATA" * 16)
    plugin = WeintekEbproPlugin()
    res = plugin.import_project(bad)
    assert res["degraded"] is True
    assert res.get("warnings"), "损坏文件必须提供可读告警"
    _assert_clean_import(res)
    user_wins = [w for w in res["ir"]["windows"] if w.get("window_group") != "system"]
    assert user_wins[0].get("background") == "#F8FAFC"
