# -*- coding: utf-8 -*-
"""P0 三件套回归单测：
  1. load_emtp_safe / resolve_section20_start (aver=471 与 aver=492，覆盖 5 大符号驱动与异形 wtk 守卫)；
  2. whmi_restyle_engine 全部 6 个可组合原子换肤接口（零业务坐标硬编码、零外部客户工程依赖）；
  3. diff_bindings(mode="multiset") 逐窗多重集绑定守恒闸门。
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio.backend.paths import resolve_superebpro_python
from studio.backend.plugins.weintek_ebpro import validate_macro_syntax_guard
from studio.backend.weintek_codec.emtp_safe_loader import (
    EXOTIC_WTK_PART_TYPES,
    resolve_section20_start,
)
from studio.backend.whmi_fidelity import (
    diff_bindings,
    extract_binding_map,
    read_weintek_archive,
)
from studio.backend.whmi_restyle_engine import build_cycle_anim_macro_source

SUPEREBPRO_PY = resolve_superebpro_python()
TPL_800X480 = ROOT / "assets" / "templates" / "template_800x480.cmtp"
SAMPLE_CODESYS_492 = ROOT / "experiments" / "out" / "prod_3169x" / "cmt3169x_25d_twin.cmtp"


# ---------------------------------------------------------------------------
# 1. Section20 偏移自动探测（aver=471 vs aver=492）
# ---------------------------------------------------------------------------

def test_resolve_section20_start_aver471_and_aver492() -> None:
    utc = "(UTC".encode("utf-16le")

    # aver=471: ... + tail(00 00) + b_1864(00) + empty str_1868(ff fe ff 00) + u32_1872(e0 01 00 00) + tz_hdr(ff fe ff 1f) + "(UTC"
    prefix = b"\xAA" * 32
    tail = b"\x00\x00"
    s20_471 = b"\x00" + b"\xff\xfe\xff\x00" + b"\xe0\x01\x00\x00" + b"\xff\xfe\xff\x1f"
    buf_471 = prefix + tail + s20_471 + utc
    utc_idx_471 = buf_471.find(utc)
    sym_end, s20_start = resolve_section20_start(buf_471, utc_idx_471)
    assert sym_end == len(prefix)
    assert s20_start == len(prefix) + 2
    assert buf_471[sym_end:s20_start] == tail
    assert utc_idx_471 - s20_start == 13

    # aver=492: ... + tail(00 00) + b_1864(00) + tz_hdr(ff fe ff 1f) + "(UTC"
    s20_492 = b"\x00" + b"\xff\xfe\xff\x1f"
    buf_492 = prefix + tail + s20_492 + utc
    utc_idx_492 = buf_492.find(utc)
    sym_end2, s20_start2 = resolve_section20_start(buf_492, utc_idx_492)
    assert sym_end2 == len(prefix)
    assert s20_start2 == len(prefix) + 2
    assert buf_492[sym_end2:s20_start2] == tail
    assert utc_idx_492 - s20_start2 == 5

    with pytest.raises(ValueError):
        resolve_section20_start(b"\x00" * 10, 4)


# ---------------------------------------------------------------------------
# 2. diff_bindings(mode="multiset") 逐窗多重集绑定守恒闸门
# ---------------------------------------------------------------------------

def test_diff_bindings_multiset_conservation_and_fail_closed() -> None:
    before = {
        "w33_obj6": "Application.HMI.xStart",
        "w33_obj7": "Application.HMI.xStatus",
        "w45_obj14": "Application.PLC.wPosX",
        "w45_obj15": "Application.PLC.wTargetX",
        "w46_obj1": "LB1",
    }

    # (a) 插入零绑定底图导致全部序号 +1 平移 + 授权新增只读 W32 LW-500 动画灯 -> 必须通过
    after_shifted = {
        "w33_obj7": "Application.HMI.xStart",
        "w33_obj8": "Application.HMI.xStatus",
        "w45_obj15": "Application.PLC.wPosX",
        "w45_obj16": "Application.PLC.wTargetX",
        "w46_obj2": "LB1",
        "w32_obj2": "LW500",
    }
    res_ok = diff_bindings(
        before,
        after_shifted,
        mode="multiset",
        authorized_added={("w32", "LW-500")},
    )
    assert res_ok["ok"] is True
    assert res_ok["mode"] == "multiset"
    assert res_ok["missing"] == []
    assert res_ok["unauthorized_added"] == []
    assert len(res_ok["added"]) == 1 and res_ok["added"][0]["authorized"] is True

    # (b) 未授权新增展示地址 -> 必须拦截
    res_unauth_add = diff_bindings(before, after_shifted, mode="multiset")
    assert res_unauth_add["ok"] is False
    assert len(res_unauth_add["unauthorized_added"]) == 1

    # (c) 外部 PLC 地址被静默降级为同窗 LW 假地址 -> 必须拦截并标出 illegal_downgrades
    after_downgrade = {
        "w33_obj7": "Application.HMI.xStart",
        "w33_obj8": "Application.HMI.xStatus",
        "w45_obj15": "LW100",
        "w45_obj16": "Application.PLC.wTargetX",
        "w46_obj2": "LB1",
    }
    res_down = diff_bindings(before, after_downgrade, mode="multiset")
    assert res_down["ok"] is False
    assert len(res_down["missing_external"]) == 1
    assert len(res_down["illegal_downgrades"]) == 1

    # (d) 默认 mode="index" 保持 100% 向后兼容
    res_idx = diff_bindings({"w10:obj1": "4x-10"}, {"w10:obj1": "LW10"})
    assert res_idx["ok"] is False
    assert "mode" not in res_idx
    assert len(res_idx["illegal_downgrades"]) == 1


def test_cycle_anim_macro_syntax_guard() -> None:
    src = build_cycle_anim_macro_source(500, 16)
    assert validate_macro_syntax_guard("restyle_anim_tick", src) == []
    with pytest.raises(ValueError):
        build_cycle_anim_macro_source(500, 1)
    with pytest.raises(ValueError):
        build_cycle_anim_macro_source(9100, 8)


# ---------------------------------------------------------------------------
# 3. 全部 5 大符号驱动 aver=471 & aver=492 合成流解析 + 异形 wtk 守卫测试
# ---------------------------------------------------------------------------

@pytest.mark.skipif(not SUPEREBPRO_PY.is_file(), reason="Tier-3 可选扩展：未配置 emtp_toolkit 运行时")
def test_five_symbolic_drivers_aver471_and_aver492_synthetic() -> None:
    assert SUPEREBPRO_PY.is_file(), f"缺少 superebpro python: {SUPEREBPRO_PY}"
    script = f"""
import json, sys
sys.path.insert(0, r"{ROOT}")
from types import SimpleNamespace
from emtp_toolkit.carchive import CArchiveError, CArchiveReader, CArchiveWriter
from emtp_toolkit.subsystems import CPortObject
from studio.backend.weintek_codec.emtp_safe_loader import emtp_safe_compat, resolve_section20_start

utc = "(UTC".encode("utf-16le")
results = []

# 构造合成缓冲分别验证 aver=471 (13B) 与 aver=492 (5B) 两种 Section20 前缀在全部 5 驱动下的精确切片与无损回写
for ver_name, s20_hdr in (
    ("aver471", b"\\x00\\xff\\xfe\\xff\\x00\\xe0\\x01\\x00\\x00\\xff\\xfe\\xff\\x1f"),
    ("aver492", b"\\x00\\xff\\xfe\\xff\\x1f"),
):
    for drv_id in (277, 627, 445, 121, 535):
        # 桩替代 CPortObject.deserialize_from / serialize_to 验证外围 compat 切片与回写
        orig_deser = CPortObject.deserialize_from
        orig_ser = CPortObject.serialize_to
        try:
            def _fake_deser(obj, ar, _drv=drv_id):
                obj.driver_id = _drv
                if _drv == 535:
                    ar.pos = 14
                    return
                ar.pos = 16
                raise CArchiveError("synthetic symbolic table")

            def _fake_ser(obj, aw):
                aw.write_bytes(b"\\x11\\x22\\x00\\x00")

            CPortObject.deserialize_from = _fake_deser
            CPortObject.serialize_to = _fake_ser

            header = b"\\xAA" * 10
            sym_body = b"\\x04\\x00\\x00\\x00\\x01\\x00SYM_" + str(drv_id).encode() + b"_DATA"
            tail = b"\\x00\\x00"
            raw_stream = header + sym_body + tail + s20_hdr + utc + b"\\x00\\x00"

            with emtp_safe_compat(guard_exotic_wtk=False):
                ar = CArchiveReader(raw_stream, archive_version=471 if ver_name == "aver471" else 492)
                port = CPortObject()
                port.deserialize_from(ar)
                expected_s20 = raw_stream.find(utc) - (13 if ver_name == "aver471" else 5)
                assert ar.pos == expected_s20, (ver_name, drv_id, ar.pos, expected_s20)

                aw = CArchiveWriter(archive_version=ar.archive_version)
                port.serialize_to(aw)
                out_bytes = bytes(aw._buf)
                assert out_bytes.endswith(tail), (ver_name, drv_id)
                assert sym_body[6:] in out_bytes, (ver_name, drv_id)
                results.append((ver_name, drv_id, True))
        finally:
            CPortObject.deserialize_from = orig_deser
            CPortObject.serialize_to = orig_ser

print(json.dumps({{"passed": len(results), "cases": results}}))
"""
    proc = subprocess.run(
        [str(SUPEREBPRO_PY), "-c", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"
    payload = json.loads(proc.stdout.strip().splitlines()[-1])
    assert payload["passed"] == 10


# ---------------------------------------------------------------------------
# 4. 端到端实测：仓内 template_800x480.cmtp (aver=492) + 合成 aver=471 往返 +
#    whmi_restyle_engine 全 6 个原子接口 + load_emtp_safe 回读 + multiset 守恒
# ---------------------------------------------------------------------------

@pytest.mark.skipif(not SUPEREBPRO_PY.is_file() or not TPL_800X480.is_file(), reason="Tier-3 可选扩展：需用户自备空白模板与 emtp_toolkit")
def test_restyle_engine_atomic_ops_and_roundtrip_aver492_and_471(tmp_path: Path) -> None:
    assert SUPEREBPRO_PY.is_file(), f"缺少 superebpro python: {SUPEREBPRO_PY}"
    assert TPL_800X480.is_file(), f"缺少仓内模板: {TPL_800X480}"
    assert EXOTIC_WTK_PART_TYPES == frozenset({61, 74, 93})

    # 生成临时测试图片（纯 Pillow 内存生成，零外部资产依赖）
    from PIL import Image

    bg_png = tmp_path / "bg_band.png"
    skin0_png = tmp_path / "skin0.png"
    skin1_png = tmp_path / "skin1.png"
    rep_png = tmp_path / "rep.png"
    bmp_1x1 = tmp_path / "placeholder_1x1.bmp"
    frames = [tmp_path / f"f{i}.png" for i in range(4)]

    Image.new("RGB", (800, 352), (235, 244, 252)).save(bg_png, "PNG")
    Image.new("RGBA", (120, 36), (255, 255, 255, 255)).save(skin0_png, "PNG")
    Image.new("RGBA", (120, 36), (0, 113, 227, 255)).save(skin1_png, "PNG")
    Image.new("RGBA", (40, 24), (16, 185, 129, 255)).save(rep_png, "PNG")
    Image.new("RGB", (1, 1), (255, 255, 255)).save(bmp_1x1, "BMP")
    for idx, fp in enumerate(frames):
        Image.new("RGB", (200, 120), (30 * idx + 40, 120, 210)).save(fp, "PNG")

    base_cmtp = tmp_path / "base_492.cmtp"
    styled_492 = tmp_path / "styled_492.cmtp"
    styled_471_rt = tmp_path / "styled_471_meta.cmtp"

    script = f"""
import json, sys
from pathlib import Path
sys.path.insert(0, r"{ROOT}")
from emtp_toolkit.objects import CDrawObject, CPartObject, rgb
from studio.backend.weintek_codec.emtp_safe_loader import emtp_safe_compat, load_emtp_safe
from studio.backend.whmi_restyle_engine import (
    apply_cjk_label_fonts,
    apply_widget_skins,
    find_unused_local_registers,
    inject_frame_sequence_animation,
    inject_window_backdrop,
    replace_picture_group_states,
)

tpl = Path(r"{TPL_800X480}")
base_out = Path(r"{base_cmtp}")
out_492 = Path(r"{styled_492}")
out_471 = Path(r"{styled_471_rt}")

# 阶段 A：基于仓内 800x480 模板构建通用测试底本（含 1 个装饰线框、1 个 2 态开关、1 个已用 LW-500 数值显示、1 组含 1x1 BMP 的图组）
doc = load_emtp_safe(tpl)
w10 = doc.windows[10]
lyr = w10.layers[0]
deco_rect = CDrawObject.make_rect(20, 60, 300, 200, fill_color=rgb(240, 240, 240), border_color=rgb(170, 170, 170))
sw = CPartObject.make_bit_switch("LB-10", (40, 80, 160, 116), style=4, off_text="OFF", on_text="ON")
num = CPartObject.make_numeric_display("LW-500", (40, 130, 160, 166))
lyr.objects.extend([deco_rect, sw, num])
deco_idx = len(lyr.objects) - 3
sw_idx = len(lyr.objects) - 2

grp_with_1x1 = doc.import_picture_group([r"{skin0_png}", r"{bmp_1x1}"], group_name="test_grp_1x1")
with emtp_safe_compat():
    doc.save(str(base_out))

# 阶段 B：调用 6 个原子接口执行结构级换肤
doc2 = load_emtp_safe(base_out)

# 1) 空闲寄存器探测必须自动避开已被占用的 LW-500，分配 LW-501
free_regs = find_unused_local_registers(doc2, area="LW", start=500, count=2)
assert free_regs == ["LW-501", "LW-502"], free_regs

# 2) Section 6 图组替换：放行普通状态 + 红线拦截 1x1 占位 BMP
rep_res = replace_picture_group_states(doc2, grp_with_1x1.group_guid, [r"{rep_png}", None])
assert rep_res["replaced_count"] == 1
blocked_1x1 = False
try:
    replace_picture_group_states(doc2, grp_with_1x1.group_guid, [None, r"{rep_png}"])
except ValueError as e:
    blocked_1x1 = "PROTECTED_1X1_PLACEHOLDER" in str(e)
assert blocked_1x1 is True

# 3) 中区底图注入 + 装饰框下沉（同时验证带绑定控件拒绝下沉）
blocked_bound_sink = False
try:
    inject_window_backdrop(doc2, 10, r"{bg_png}", rect=(0, 48, 799, 399), sink_object_indices=[sw_idx])
except ValueError as e:
    blocked_bound_sink = "CANNOT_SINK_BOUND_WIDGET" in str(e)
assert blocked_bound_sink is True

bg_res = inject_window_backdrop(doc2, 10, r"{bg_png}", rect=(0, 48, 799, 399), sink_object_indices=[deco_idx])
assert bg_res["mode"] == "inserted" and bg_res["sunk_count"] == 1

# 下沉后重新定位 sw（装饰框移至底图后，新插入 1 个底图，故 sw_idx 增 1）
new_sw_idx = next(i for i, o in enumerate(doc2.windows[10].layers[0].objects) if getattr(o, "part_type", None) == 25)

# 4) 2 态皮肤换肤 + state_count 不匹配硬拦截
blocked_sc = False
try:
    apply_widget_skins(doc2, 10, [{{"object_indices": [new_sw_idx], "image_sources": [r"{skin0_png}", r"{skin1_png}", r"{rep_png}"]}}])
except ValueError as e:
    blocked_sc = "STATE_COUNT_MISMATCH" in str(e)
assert blocked_sc is True

sk_res = apply_widget_skins(
    doc2,
    10,
    [{{
        "object_indices": [new_sw_idx],
        "image_sources": [r"{skin0_png}", r"{skin1_png}"],
        "label_style": {{"font": "Droid Sans Fallback", "size": 14, "state_colors": [rgb(21, 37, 56), rgb(255, 255, 255)], "bold": True}},
    }}],
)
assert sk_res["updated_widgets"] == 1

# 5) 4 帧序列动画 + 自动分配 LW-501 + 周期宏注入
anim_res = inject_frame_sequence_animation(
    doc2,
    10,
    {[str(f) for f in frames]!r},
    rect=(400, 80, 599, 199),
    lw_search_start=500,
    period_ms=220,
    macro_name="p0_anim_loop",
)
assert anim_res["lw_address"] == "LW-501"
assert anim_res["frame_count"] == 4

# 6) 全局 CJK 标签库字体修正
font_res = apply_cjk_label_fonts(doc2, "Droid Sans Fallback")
assert font_res["sec11_slots"] >= 1

with emtp_safe_compat():
    doc2.save(str(out_492))

# 二次回读验收 (aver=492)
doc_rt = load_emtp_safe(out_492)
assert len(doc_rt.macros) >= 1
assert all(f == "Droid Sans Fallback" for f in doc_rt.sec11.fonts_primary)

# 同步验证 aver=471 元数据标签安全往返（验证容器打包/解包与 load_emtp_safe 链路）
doc_rt.format_version = 471
doc_rt.format2_version = 477
doc_rt.archive_version = 471
with emtp_safe_compat():
    doc_rt.save(str(out_471))
doc_471_back = load_emtp_safe(out_471)
assert int(getattr(doc_471_back, "archive_version", 0)) == 471
assert len(doc_471_back.macros) >= 1

print(json.dumps({{
    "free_regs": free_regs,
    "anim_lw": anim_res["lw_address"],
    "sec11_slots": font_res["sec11_slots"],
    "out_492_bytes": out_492.stat().st_size,
    "out_471_bytes": out_471.stat().st_size,
}}))
"""
    proc = subprocess.run(
        [str(SUPEREBPRO_PY), "-c", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=90,
    )
    assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"
    payload = json.loads(proc.stdout.strip().splitlines()[-1])
    assert payload["anim_lw"] == "LW-501"
    assert payload["out_492_bytes"] > 0
    assert payload["out_471_bytes"] > 0

    # Clean-Room 二次回读 + diff_bindings(mode="multiset") 绑定守恒实证
    b_before = extract_binding_map(read_weintek_archive(base_cmtp))
    b_after = extract_binding_map(read_weintek_archive(styled_492))
    audit = diff_bindings(b_before, b_after, mode="multiset", authorized_added={("w10", "LW-501")})
    assert audit["ok"] is True, audit
    assert audit["missing"] == []
    assert audit["unauthorized_added"] == []


@pytest.mark.skipif(not SUPEREBPRO_PY.is_file() or not SAMPLE_CODESYS_492.is_file(), reason="Tier-3 可选外部样本测试")
def test_load_emtp_safe_codesys_492_byte_exact(tmp_path: Path) -> None:
    """用统一入口 load_emtp_safe 验证仓内 CODESYS V3 (aver=492) 工程 100% 字节精确往返。"""
    out_cmtp = tmp_path / "safe_codesys_rt.cmtp"
    script = f"""
import json, sys
from pathlib import Path
sys.path.insert(0, r"{ROOT}")
from emtp_toolkit.crypto import unpack_emtp
from studio.backend.weintek_codec.emtp_safe_loader import emtp_safe_compat, load_emtp_safe

src = Path(r"{SAMPLE_CODESYS_492}")
dst = Path(r"{out_cmtp}")
raw_in, _ = unpack_emtp(src)
doc = load_emtp_safe(src)
with emtp_safe_compat():
    rt_stream = doc.to_archive_stream()
    doc.save(str(dst))
print(json.dumps({{"delta": len(rt_stream) - len(raw_in), "byte_exact": raw_in == rt_stream}}))
"""
    proc = subprocess.run(
        [str(SUPEREBPRO_PY), "-c", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"
    payload = json.loads(proc.stdout.strip().splitlines()[-1])
    assert payload["delta"] == 0
    assert payload["byte_exact"] is True
