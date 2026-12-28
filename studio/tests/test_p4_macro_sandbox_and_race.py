# -*- coding: utf-8 -*-
"""P4 回归单测：EBPro 宏沙盒（18 路电压测试仪真实靶标）与竞态静态体检雷达。"""
from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio.backend.app import app
from studio.backend.hmi_doctor import diagnose_project
from studio.backend.macro_sandbox import (
    MacroSandboxLimitError,
    execute_macro,
    run_macro_cases,
)
from studio.backend.race_detector import audit_project_races

# 真实靶标：18 路电压测试仪（LW100..117=下限, LW120..137=上限, 3x-1..18=采集值;
# 输出 LB0=PASS, LB1=FAIL）
VOLTAGE_TESTER_MACRO = """
macro_command main()
unsigned short vals[18]
unsigned short lo[18]
unsigned short hi[18]
short i
bool has_enabled
bool all_ok

GetData(vals[0], "PLC", 3x, 1, 18)
GetData(lo[0], "Local HMI", LW, 100, 18)
GetData(hi[0], "Local HMI", LW, 120, 18)

has_enabled = false
all_ok = true

for i = 0 to 17
    if lo[i] == 0 and hi[i] == 0 then
        // 未启用通道直接跳过
    else
        has_enabled = true
        if vals[i] < lo[i] or vals[i] > hi[i] then
            all_ok = false
        end if
    end if
next i

bool pass_bit
bool fail_bit
if has_enabled == true and all_ok == true then
    pass_bit = true
    fail_bit = false
else
    if has_enabled == true and all_ok == false then
        pass_bit = false
        fail_bit = true
    else
        pass_bit = false
        fail_bit = false
    end if
end if

SetData(pass_bit, "Local HMI", LB, 0, 1)
SetData(fail_bit, "Local HMI", LB, 1, 1)
end macro_command
"""


def test_p4_macro_sandbox_18ch_voltage_tester() -> None:
    def _range_1_to_8() -> dict[str, int]:
        d: dict[str, int] = {}
        for ch in range(8):
            d[f"LW{100 + ch}"] = 1000
            d[f"LW{120 + ch}"] = 3000
        return d

    case1_idle = {
        "name": "空载全0",
        "initial_regs": {},
        "expected_regs": {"LB0": 0, "LB1": 0},
    }

    r2 = _range_1_to_8()
    r2["PLC:3X9"] = 2000  # 第 9 路有输入但未设范围，1~8 路设 1000~3000 但无输入 -> 必须判 FAIL
    case2_fail = {
        "name": "1~8路无输入+第9路2000判FAIL",
        "initial_regs": r2,
        "expected_regs": {"LB0": 0, "LB1": 1},
    }

    r3 = _range_1_to_8()
    for ch in range(8):
        r3[f"PLC:3X{1 + ch}"] = 2500
    r3["PLC:3X18"] = 60000  # 第 18 路未设范围 0~0 -> 必须忽略
    case3_ignore_disabled = {
        "name": "未设范围0~0忽略3X异常输入",
        "initial_regs": r3,
        "expected_regs": {"LB0": 1, "LB1": 0},
    }

    r4 = _range_1_to_8()
    for ch in range(8):
        r4[f"PLC:3X{1 + ch}"] = 1000 if ch % 2 == 0 else 3000  # 边界值合格
    case4_pass = {
        "name": "边界值全部合格判PASS",
        "initial_regs": r4,
        "expected_regs": {"LB0": 1, "LB1": 0},
    }

    res = run_macro_cases(VOLTAGE_TESTER_MACRO, [case1_idle, case2_fail, case3_ignore_disabled, case4_pass])
    assert res["ok"] is True, res
    assert res["passed"] == 4 and res["failed"] == 0
    assert res["elapsed_ms"] < 200.0


def test_p4_macro_sandbox_unsigned_overflow_and_step_guard() -> None:
    src = """
macro_command main()
unsigned short u
short s
GetData(u, "PLC", 4x, 1, 1)
GetData(s, "PLC", 4x, 1, 1)
SetData(u, "Local HMI", LW, 10, 1)
SetData(s, "Local HMI", LW, 11, 1)
end macro_command
"""
    out = execute_macro(src, {"PLC:4X1": 40000})
    assert out["registers"]["LW10"] == 40000
    assert out["registers"]["LW11"] == -25536

    loop_src = """
macro_command main()
int i
int acc
for i = 0 to 10000
    acc = acc + i
next i
end macro_command
"""
    try:
        execute_macro(loop_src, {}, max_steps=50)
        assert False, "应触发 max_steps 防死循环保护"
    except MacroSandboxLimitError:
        pass


def test_p4_race_detector_async_visibility_and_merged_fix() -> None:
    # 存在竞态的靶标：宏2写 LB4（显隐位），宏3写 LB1（结果位），且两个宏都写 LW50
    bad_ir = {
        "windows": [
            {
                "id": 10,
                "widgets": [
                    {
                        "id": "lamp_fail",
                        "kind": "bit_lamp",
                        "address": "LB1",
                        "visibility_address": "LB4",
                    }
                ],
            }
        ],
        "subsystems": {
            "macros": [
                {
                    "name": "Macro2_Vis",
                    "periodic": True,
                    "code": (
                        "macro_command main()\n"
                        "bool v\nshort tmp\n"
                        'GetData(tmp, "PLC", 3x, 1, 1)\n'
                        'SetData(v, "Local HMI", LB, 4, 1)\n'
                        'SetData(tmp, "Local HMI", LW, 50, 1)\n'
                        "end macro_command"
                    ),
                },
                {
                    "name": "Macro3_Result",
                    "periodic": True,
                    "code": (
                        "macro_command main()\n"
                        "bool r\nshort tmp\n"
                        'SetData(r, "Local HMI", LB, 1, 1)\n'
                        'SetData(tmp, "Local HMI", LW, 50, 1)\n'
                        "end macro_command"
                    ),
                },
            ]
        },
    }
    res_bad = audit_project_races(bad_ir)
    codes = {i["code"] for i in res_bad["issues"]}
    assert "ASYNC_VISIBILITY_RACE" in codes
    assert "MULTI_WRITER_CONFLICT" in codes
    assert "ADDR_WIDTH_OR_ZERO_TRAP" in codes

    # 修复版：合并进单个周期宏，改用 unsigned short 且带 0~0 判断
    fixed_ir = {
        "windows": bad_ir["windows"],
        "subsystems": {
            "macros": [
                {
                    "name": "Macro_Merged",
                    "periodic": True,
                    "code": (
                        "macro_command main()\n"
                        "bool r\nbool v\nunsigned short tmp\n"
                        'GetData(tmp, "PLC", 3x, 1, 1)\n'
                        'SetData(r, "Local HMI", LB, 1, 1)\n'
                        'SetData(v, "Local HMI", LB, 4, 1)\n'
                        'SetData(tmp, "Local HMI", LW, 50, 1)\n'
                        "end macro_command"
                    ),
                }
            ]
        },
    }
    res_fixed = audit_project_races(fixed_ir)
    assert res_fixed["ok"] is True, res_fixed

    # 验证 hmi_doctor 集成 + FastAPI 路由
    doc_res = diagnose_project(bad_ir)
    doc_cats = {i["category"] for i in doc_res["issues"]}
    assert "ASYNC_VISIBILITY_RACE" in doc_cats

    client = TestClient(app)
    r_sim = client.post(
        "/api/macro/simulate",
        json={
            "code": VOLTAGE_TESTER_MACRO,
            "cases": [{"name": "idle", "initial_regs": {}, "expected_regs": {"LB0": 0, "LB1": 0}}],
        },
    )
    assert r_sim.status_code == 200 and r_sim.json()["ok"] is True

    r_race = client.post("/api/project/race-audit", json={"ir": bad_ir})
    assert r_race.status_code == 200 and r_race.json()["issue_count"] >= 3
