# -*- coding: utf-8 -*-
"""P5 回归单测：零硬件虚拟 Modbus TCP PLC + 通电打点 + 自动驱动收割机知识库。"""
from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio.backend.app import app
from studio.backend.virtual_plc import (
    VirtualModbusPLC,
    _MiniModbusTcpClient,
    run_virtual_commissioning,
)
from studio.backend.weintek_codec.driver_reg_table import (
    list_harvested_drivers,
    query_harvested_driver,
)


def test_p5_virtual_plc_all_function_codes_loopback() -> None:
    plc = VirtualModbusPLC(host="127.0.0.1", port=0)
    port = plc.start()
    try:
        cli = _MiniModbusTcpClient("127.0.0.1", port)
        # FC05 / FC01
        cli.write_coil(3, True)
        assert cli.read_coils(3, 1) == [1]
        # FC15 / FC01
        cli.write_coils(10, [1, 0, 1, 1])
        assert cli.read_coils(10, 4) == [1, 0, 1, 1]
        # FC02
        plc.set_values(discretes={5: 1, 6: 0, 7: 1})
        assert cli.read_discretes(5, 3) == [1, 0, 1]
        # FC06 / FC03
        cli.write_register(100, 12345)
        assert cli.read_holdings(100, 1) == [12345]
        # FC16 / FC03
        cli.write_registers(200, [111, 222, 65535])
        assert cli.read_holdings(200, 3) == [111, 222, 65535]
        # FC04
        plc.set_values(inputs={0: 2500, 1: 3100})
        assert cli.read_inputs(0, 2) == [2500, 3100]
        snap = plc.snapshot()
        assert snap["running"] is True and snap["request_count"] >= 9
    finally:
        plc.stop()


def test_p5_virtual_commissioning_with_macro_sandbox() -> None:
    macro = """
macro_command main()
unsigned short v0
bool alarm_bit
GetData(v0, "PLC", 3x, 1, 1)
if v0 > 3000 then
    alarm_bit = true
else
    alarm_bit = false
end if
SetData(alarm_bit, "Local HMI", LB, 1, 1)
end macro_command
"""
    rep = run_virtual_commissioning(
        [
            {"name": "正常电压", "inputs": {0: 2400}, "expect_inputs": {0: 2400}, "expect_local": {"LB1": 0}},
            {"name": "超压报警", "inputs": {0: 3500}, "expect_inputs": {0: 3500}, "expect_local": {"LB1": 1}},
        ],
        macro_source=macro,
    )
    assert rep["ok"] is True
    assert rep["passed"] == 2 and rep["failed"] == 0
    assert rep["request_count"] >= 2


def test_p5_virtual_plc_api_and_harvested_drivers() -> None:
    client = TestClient(app)
    r_start = client.post("/api/virtual-plc/start", json={})
    assert r_start.status_code == 200 and r_start.json()["running"] is True
    try:
        r_set = client.post("/api/virtual-plc/set", json={"holdings": {"10": 888}})
        assert r_set.status_code == 200 and r_set.json()["holdings"]["10"] == 888
        r_st = client.get("/api/virtual-plc/state")
        assert r_st.status_code == 200 and r_st.json()["running"] is True
    finally:
        r_stop = client.post("/api/virtual-plc/stop")
        assert r_stop.status_code == 200 and r_stop.json()["running"] is False

    # 自动收割知识库 >= 50 款
    harvested = list_harvested_drivers()
    assert len(harvested) >= 50
    # 优先返回高置信已实证表
    q427 = query_harvested_driver(427)
    assert q427 is not None and q427["source"] == "curated_verified" and q427["ebpro_verified"] is True
    # 亦可查全量收割库
    q38 = query_harvested_driver(38)
    assert q38 is not None and q38["default_port"] == 9094
