# -*- coding: utf-8 -*-
"""V3 第 4 轮 Pro：点表语义装配引擎、主动式副驾驶、CODESYS XML 跨机脱敏夹具与桌面端联调测试。"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

from studio.backend.app import app
from studio.backend.plc_tag_importers.codesys_symbol_xml import parse_codesys_symbol_xml
from studio.backend.semantic_hmi_composer import compose_semantic_hmi

ROOT = Path(__file__).resolve().parents[2]

# 脱敏精简版同构夹具（不含外部私有路径，确保任何电脑均可 100% 实跑不 skip）
ISOMORPHIC_CODESYS_XML = """<?xml version="1.0" encoding="utf-8"?>
<Symbolconfiguration xmlns="http://www.3s-software.com/schemas/Symbolconfiguration.xsd">
  <Header>
    <Version>3.5.14.0</Version>
    <ProjectInfo name="DemoStorage_Isomorphic" devicename="Device" appname="Application" />
  </Header>
  <TypeList>
    <TypeSimple name="T_BOOL" size="1" typeclass="Bool" iecname="BOOL" />
    <TypeSimple name="T_INT" size="2" typeclass="Int" iecname="INT" />
    <TypeSimple name="T_REAL" size="4" typeclass="Real" iecname="REAL" />
    <TypeArray name="T_ARRAY__0__224__OF_BOOL" size="225" typeclass="Array" iecname="ARRAY [0..224] OF BOOL" basetype="T_BOOL">
      <ArrayDim minrange="0" maxrange="224" />
    </TypeArray>
    <TypeArray name="T_ARRAY__0__224__OF_INT" size="450" typeclass="Array" iecname="ARRAY [0..224] OF INT" basetype="T_INT">
      <ArrayDim minrange="0" maxrange="224" />
    </TypeArray>
    <TypeArray name="T_ARRAY__0__49__OF_REAL" size="200" typeclass="Array" iecname="ARRAY [0..49] OF REAL" basetype="T_REAL">
      <ArrayDim minrange="0" maxrange="49" />
    </TypeArray>
    <TypeUserDef name="T_ST_Pos" size="8" typeclass="Userdef" iecname="ST_Pos">
      <UserDefElement iecname="X" type="T_REAL" byteoffset="0" />
      <UserDefElement iecname="Y" type="T_REAL" byteoffset="4" />
    </TypeUserDef>
    <TypeUserDef name="T_St_PlatingInitParam" size="416" typeclass="Userdef" iecname="St_PlatingInitParam">
      <UserDefElement iecname="iTotalRows" type="T_INT" byteoffset="0" />
      <UserDefElement iecname="iTotalCols" type="T_INT" byteoffset="2" />
      <UserDefElement iecname="rRowInterval" type="T_ARRAY__0__49__OF_REAL" byteoffset="4" />
      <UserDefElement iecname="rColInterval" type="T_ARRAY__0__49__OF_REAL" byteoffset="204" />
      <UserDefElement iecname="stDatumPos" type="T_ST_Pos" byteoffset="404" />
      <UserDefElement iecname="iCurDatumRow" type="T_INT" byteoffset="412" />
      <UserDefElement iecname="iCurDatumCol" type="T_INT" byteoffset="414" />
    </TypeUserDef>
  </TypeList>
  <NodeList>
    <Node name="Application">
      <Node name="HMIwlt">
        <Node name="abProcessOn" type="T_ARRAY__0__224__OF_BOOL" access="ReadWrite"><Comment> 进程使能</Comment></Node>
        <Node name="aiShowPaths" type="T_ARRAY__0__224__OF_INT" access="ReadWrite"><Comment> 显示路径</Comment></Node>
        <Node name="bBackGet" type="T_BOOL" access="ReadWrite"><Comment> 回退获取</Comment></Node>
        <Node name="bBackPath" type="T_BOOL" access="ReadWrite"><Comment> 回退路径</Comment></Node>
        <Node name="bClearGet" type="T_BOOL" access="ReadWrite"><Comment> 清空获取</Comment></Node>
        <Node name="bClearPath" type="T_BOOL" access="ReadWrite"><Comment> 清空路径</Comment></Node>
        <Node name="bGetPos" type="T_BOOL" access="ReadWrite"><Comment> 获取坐标</Comment></Node>
        <Node name="bInitValueIn" type="T_BOOL" access="ReadWrite"><Comment> 初始化赋值</Comment></Node>
        <Node name="bM80" type="T_BOOL" access="ReadWrite"><Comment> 切换为弧度</Comment></Node>
        <Node name="bPosChangeExt" type="T_BOOL" access="ReadWrite"><Comment> 坐标转换触发</Comment></Node>
        <Node name="bSavePath" type="T_BOOL" access="ReadWrite"><Comment> 保存路径</Comment></Node>
        <Node name="iCurIndex" type="T_INT" access="ReadWrite"><Comment> 点击索引</Comment></Node>
        <Node name="iGetProcess" type="T_INT" access="ReadWrite"><Comment> 获取进程</Comment></Node>
        <Node name="rRedian" type="T_REAL" access="ReadWrite"><Comment> 偏转弧度</Comment></Node>
        <Node name="rRedian1" type="T_REAL" access="ReadWrite"><Comment> 偏转弧度1</Comment></Node>
        <Node name="stCenterPos" type="T_ST_Pos" access="ReadWrite"><Comment> 中心点坐标</Comment></Node>
        <Node name="stChnagePos" type="T_ST_Pos" access="ReadWrite"><Comment> 转换坐标</Comment></Node>
        <Node name="stGetPos" type="T_ST_Pos" access="ReadWrite"><Comment> 获取坐标</Comment></Node>
        <Node name="stParam" type="T_St_PlatingInitParam" access="ReadWrite"><Comment> 摆盘参数</Comment></Node>
      </Node>
    </Node>
  </NodeList>
</Symbolconfiguration>
"""


def _load_codesys_xml(tmp_path: Path) -> Path:
    env_p = os.environ.get("WEINVIEW_CODESYS_XML", "").strip()
    if env_p and Path(env_p).is_file():
        return Path(env_p)
    p = tmp_path / "isomorphic_storage.xml"
    p.write_text(ISOMORPHIC_CODESYS_XML, encoding="utf-8")
    return p


def test_p1_wizard_frontend_wiring_and_js_syntax() -> None:
    html = (ROOT / "studio" / "frontend" / "index.html").read_text(encoding="utf-8")
    js = (ROOT / "studio" / "frontend" / "app.js").read_text(encoding="utf-8")
    css = (ROOT / "studio" / "frontend" / "styles.css").read_text(encoding="utf-8")

    assert 'id="btn-open-wizard"' in html
    assert "点表语义直出（推荐）" in html
    assert 'id="wiz-copilot-box"' in html
    assert 'id="wiz-btn-preview-capture"' in html
    for step in (1, 2, 3, 4):
        assert f'data-step="{step}"' in html
    for skin in ("weintek_blue", "dark_industrial", "light_minimal"):
        assert f'data-skin="{skin}"' in html
    for med in ("hmi_memory", "usb1", "usb2", "sd_card"):
        assert f'value="{med}"' in html

    for ep in (
        "/api/brands/weintek_ebpro/models",
        "/api/models/",
        "/api/plc/builder/catalog",
        "/api/plc/builder/validate",
        "/api/plc/builder/validate-macro",
        "/api/plc/builder/build",
        "/api/plc/builder/build-subsystems",
        "/api/plc/builder/semantic-compose",
        "/api/plc/builder/preview-capture",
        "/api/plc-tags/import",
        "/api/project/doctor",
    ):
        assert ep in js, f"app.js 缺少真实后端 API 接线: {ep}"

    assert ".wiz-card" in css
    if shutil.which("node"):
        proc = subprocess.run(
            ["node", "--check", str(ROOT / "studio" / "frontend" / "app.js")],
            capture_output=True,
            text=True,
            timeout=15,
        )
        assert proc.returncode == 0, f"node --check 失败: {proc.stderr}"


def test_p1_wizard_api_e2e_flow(tmp_path: Path) -> None:
    client = TestClient(app)
    m_data = client.get("/api/brands/weintek_ebpro/models").json()
    assert m_data["total_models"] == 114
    assert m_data["default_model_id"] == 158
    assert client.get("/api/models/158/capabilities").json()["ebpro_name"] == "cMT3169X"

    cd = client.get("/api/plc/builder/catalog").json()
    assert cd["curated_count"] == 34
    assert cd["harvested_count"] >= 94
    assert len(cd["serial_baud_rates"]) == 11

    valid_spec = {
        "container_ext": ".cmtp",
        "ports": [{"name": "PLC1", "driver": "modbus_tcp", "ip": "192.168.1.10"}],
        "widgets": [
            {"window_id": 10, "kind": "numeric_display", "device": "PLC1", "address": "4x 1", "label": "转速", "rect": [40, 80, 220, 130]}
        ],
    }
    assert client.post("/api/plc/builder/validate", json={"spec": valid_spec, "target_ext": ".cmtp"}).status_code == 200
    assert client.post("/api/plc/builder/validate", json={"spec": {"ports": [{"name": "P1", "driver": "bad_drv_xyz"}]}, "target_ext": ".cmtp"}).status_code == 400
    assert client.post(
        "/api/plc/builder/validate-macro",
        json={
            "macro_source": 'macro_command main()\nshort v\nGetData(v, "PLC1", 4x, 1, 1)\nSetData(v, "Local HMI", LW, 10, 1)\nend macro_command',
            "ports": valid_spec["ports"],
            "macro_name": "main",
        },
    ).json()["ok"] is True

    # semantic-compose API
    xml_p = _load_codesys_xml(tmp_path)
    sc = client.post("/api/plc/builder/semantic-compose", json={"tag_source": str(xml_p), "model_id_or_name": 158})
    assert sc.status_code == 200
    assert sc.json()["matrix_strategy"] == "js_object_0x68"
    assert sc.json()["saved_widgets"] > 400

    # Tier 3: build / build-subsystems require user-owned .cmtp templates (not bundled in public repo)
    if (ROOT / "assets" / "templates").is_dir():
        out_plc = tmp_path / "wiz_plc.cmtp"
        assert client.post("/api/plc/builder/build", json={"out_path": str(out_plc), "spec": valid_spec, "verify_readback": True}).status_code == 200
        assert out_plc.is_file() and out_plc.stat().st_size > 10000
        out_sub = tmp_path / "wiz_sub.cmtp"
        assert client.post(
            "/api/plc/builder/build-subsystems",
            json={"out_path": str(out_sub), "model_id_or_name": 158, "theme_id": "weintek_blue", "operation_log": {"enabled": True, "storage_medium": "sd_card"}},
        ).status_code == 200
        assert out_sub.is_file() and out_sub.stat().st_size > 10000


def test_p2_isomorphic_codesys_xml_and_semantic_copilot(tmp_path: Path) -> None:
    xml_p = _load_codesys_xml(tmp_path)
    parsed = parse_codesys_symbol_xml(xml_p)
    assert parsed["ok"] is True
    assert parsed["ebpro_driver_id"] == 277
    assert parsed["type_def_count"] == 8
    assert parsed["tag_count"] == 29
    by_name = {t["tag_name"]: t for t in parsed["tags"]}
    assert by_name["Application.HMIwlt.stChnagePos.X"]["comment"] == "转换坐标"
    assert by_name["Application.HMIwlt.stParam.stDatumPos.Y"]["comment"] == "摆盘参数"
    assert by_name["Application.HMIwlt.abProcessOn"]["array_dims"] == ["ARRAY [0..224] OF BOOL"]
    assert all(t.get("comment") for t in parsed["tags"])

    # 旗舰机 cMT3169X (T4): 启用 JS Object (0x68)
    pro = compose_semantic_hmi(tag_source=xml_p, model_id_or_name=158, theme_id="weintek_blue")
    assert pro["ok"] is True
    assert pro["matrix_strategy"] == "js_object_0x68"
    assert pro["large_array_elements"] == 550  # 225 + 225 + 50 + 50
    assert pro["saved_widgets"] == 549
    assert pro["groups_summary"]["teach_commands"] == 9
    assert pro["groups_summary"]["coordinate_monitors"] == 6
    assert pro["groups_summary"]["large_arrays"] == 4
    assert any(c["action"] == "enable_js_object_0x68" for c in pro["copilot_cards"])

    # 低端机 MT8102iE (T1): 自动降级为分页 / 索引寄存器 LW-9200
    low = compose_semantic_hmi(tag_source=xml_p, model_id_or_name="MT8102iE", theme_id="weintek_blue")
    assert low["ok"] is True
    assert low["model"]["supports_js_object"] is False
    assert low["matrix_strategy"] == "paged_index_register"
    assert low["saved_widgets"] == 0
    assert any(c["action"] == "degrade_to_index_register" for c in low["copilot_cards"])
