# -*- coding: utf-8 -*-
"""纯 Python 标准库轻量 EBPro Macro 解释器 / 沙盒（P4）。

支持语法子集：
  - 类型与一维数组：bool、short、unsigned short、int、unsigned int、float
  - 控制流：macro_command main() ... end macro_command、
            for i = a to b ... next i、if ... then ... else ... end if
  - 运算符：+ - * / %、== = <> != < <= > >=、and / or / not、括号、// 注释
  - 寄存器 I/O：GetData / SetData（Local HMI 的 LB/LW/RW/PLB/PLW 与外部 3x/4x/0x/1x 等，
                支持连续多字/位读写与 short / unsigned short / int / unsigned int 溢出语义）
  - 防死循环保护：max_steps 硬上限
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Any


class MacroSandboxError(Exception):
    """宏语法或运行时错误。"""


class MacroSandboxLimitError(MacroSandboxError):
    """执行步数超限（防止死循环）。"""


def _coerce_type(val: Any, vtype: str) -> Any:
    vt = vtype.lower()
    if vt == "bool":
        return 1 if bool(val) else 0
    if vt == "float":
        return float(val)
    iv = int(val)
    if vt == "short":
        iv &= 0xFFFF
        return iv - 0x10000 if iv >= 0x8000 else iv
    if vt == "unsigned short":
        return iv & 0xFFFF
    if vt == "int":
        iv &= 0xFFFFFFFF
        return iv - 0x100000000 if iv >= 0x80000000 else iv
    if vt == "unsigned int":
        return iv & 0xFFFFFFFF
    return iv


def _norm_reg_key(device: str, area: str, addr: int) -> str:
    dev = str(device or "Local HMI").strip()
    ar = str(area or "").strip().upper()
    if dev.lower() in ("local hmi", "local_hmi", "internal", ""):
        return f"{ar}{int(addr)}"
    return f"{dev}:{ar}{int(addr)}"


def parse_reg_spec_key(key: str) -> str:
    """将 'LW100' / 'LW-100' / 'PLC:4x-1' 规范化为统一键。"""
    s = str(key or "").strip()
    if ":" in s:
        dev, rest = s.split(":", 1)
        m = re.fullmatch(r"([A-Za-z0-9_]+?)-?(\d+)", rest.replace(" ", ""))
        if m:
            return _norm_reg_key(dev, m.group(1), int(m.group(2)))
        return s
    m = re.fullmatch(r"([A-Za-z0-9_]+?)-?(\d+)", s.replace(" ", ""))
    if m:
        return _norm_reg_key("Local HMI", m.group(1), int(m.group(2)))
    return s.upper()


@dataclass
class _VarSlot:
    vtype: str
    is_array: bool
    length: int
    value: Any = field(default=0)


_DECL_RE = re.compile(r"^(unsigned\s+short|unsigned\s+int|bool|short|int|float)\s+(.+)$", re.IGNORECASE)
_ARRAY_ITEM_RE = re.compile(r"^([A-Za-z_]\w*)\s*\[\s*(\d+)\s*\]$")
_FOR_RE = re.compile(r"^for\s+([A-Za-z_]\w*)\s*=\s*(.+?)\s+to\s+(.+)$", re.IGNORECASE)
_NEXT_RE = re.compile(r"^next(?:\s+([A-Za-z_]\w*))?$", re.IGNORECASE)
_IF_RE = re.compile(r"^if\s+(.+?)\s+then$", re.IGNORECASE)
_ELSE_RE = re.compile(r"^else$", re.IGNORECASE)
_ENDIF_RE = re.compile(r"^end\s+if$", re.IGNORECASE)
_GETSET_RE = re.compile(r"^(GetData|SetData)\s*\((.+)\)$", re.IGNORECASE)
_ASSIGN_RE = re.compile(r"^([A-Za-z_]\w*)(?:\s*\[\s*(.+?)\s*\])?\s*=\s*(.+)$")


def _split_top_level_args(text: str) -> list[str]:
    parts: list[str] = []
    cur: list[str] = []
    depth = 0
    in_str = False
    for ch in text:
        if ch == '"':
            in_str = not in_str
            cur.append(ch)
        elif not in_str and ch in "([":
            depth += 1
            cur.append(ch)
        elif not in_str and ch in ")]":
            depth = max(0, depth - 1)
            cur.append(ch)
        elif not in_str and depth == 0 and ch == ",":
            parts.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    if cur:
        parts.append("".join(cur).strip())
    return parts


def _expr_to_python(expr: str) -> str:
    """将 EBPro 表达式安全翻译为 Python 表达式。"""
    s = expr.strip()
    s = s.replace("<>", "!=")
    # 单等号 '=' 转为 '=='（避免影响 '==', '!=', '<=', '>='）
    s = re.sub(r"(?<![=!<>])=(?!=)", "==", s)
    s = re.sub(r"\band\b", "and", s, flags=re.IGNORECASE)
    s = re.sub(r"\bor\b", "or", s, flags=re.IGNORECASE)
    s = re.sub(r"\bnot\b", "not", s, flags=re.IGNORECASE)
    s = re.sub(r"\btrue\b", "1", s, flags=re.IGNORECASE)
    s = re.sub(r"\bfalse\b", "0", s, flags=re.IGNORECASE)
    return s


def _preprocess_lines(source: str) -> list[str]:
    lines: list[str] = []
    in_main = False
    has_main_tag = bool(re.search(r"\bmacro_command\s+main\s*\(", source, re.IGNORECASE))
    for raw in source.splitlines():
        line = re.sub(r"//.*$", "", raw).strip()
        if not line:
            continue
        if has_main_tag:
            if re.match(r"^macro_command\s+main\s*\(\s*\)$", line, re.IGNORECASE):
                in_main = True
                continue
            if re.match(r"^end\s+macro_command$", line, re.IGNORECASE):
                in_main = False
                continue
            if not in_main:
                continue
        lines.append(line)
    return lines


def _build_env_dict(vars_map: dict[str, _VarSlot]) -> dict[str, Any]:
    return {k: slot.value for k, slot in vars_map.items()}


import ast
import operator

_SAFE_BINOPS: dict[type[ast.operator], Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.BitAnd: operator.and_,
    ast.BitOr: operator.or_,
    ast.BitXor: operator.xor,
    ast.LShift: operator.lshift,
    ast.RShift: operator.rshift,
}
_SAFE_UNARYOPS: dict[type[ast.unaryop], Any] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
    ast.Not: operator.not_,
    ast.Invert: operator.invert,
}
_SAFE_CMPOPS: dict[type[ast.cmpop], Any] = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
}


def _ast_eval_node(node: ast.AST, env: dict[str, Any]) -> Any:
    if isinstance(node, ast.Expression):
        return _ast_eval_node(node.body, env)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float, bool, str)):
            return int(node.value) if isinstance(node.value, bool) else node.value
        raise MacroSandboxError(f"不允许的常量类型: {type(node.value).__name__}")
    if isinstance(node, ast.Name):
        if node.id in env:
            return env[node.id]
        raise MacroSandboxError(f"未定义变量: {node.id}")
    if isinstance(node, ast.Subscript):
        container = _ast_eval_node(node.value, env)
        if not isinstance(container, (list, tuple)):
            raise MacroSandboxError("仅允许一维数组下标访问")
        idx = int(_ast_eval_node(node.slice, env))
        return container[idx]
    if isinstance(node, ast.BinOp):
        op_fn = _SAFE_BINOPS.get(type(node.op))
        if op_fn is None:
            raise MacroSandboxError(f"不允许的二元运算符: {type(node.op).__name__}")
        lhs = _ast_eval_node(node.left, env)
        rhs = _ast_eval_node(node.right, env)
        if isinstance(node.op, ast.LShift):
            if isinstance(rhs, (int, float)) and (rhs < 0 or rhs > 64):
                raise MacroSandboxError(f"安全拦截：左移位移量越界 (0..64): {rhs}")
        if isinstance(node.op, ast.Mult):
            if isinstance(lhs, (str, list, tuple)) and isinstance(rhs, int) and len(lhs) * max(0, rhs) > 4096:
                raise MacroSandboxError("安全拦截：序列乘法长度超过上限 4096")
            if isinstance(rhs, (str, list, tuple)) and isinstance(lhs, int) and len(rhs) * max(0, lhs) > 4096:
                raise MacroSandboxError("安全拦截：序列乘法长度超过上限 4096")
        return op_fn(lhs, rhs)
    if isinstance(node, ast.UnaryOp):
        op_fn = _SAFE_UNARYOPS.get(type(node.op))
        if op_fn is None:
            raise MacroSandboxError(f"不允许的一元运算符: {type(node.op).__name__}")
        return op_fn(_ast_eval_node(node.operand, env))
    if isinstance(node, ast.BoolOp):
        if isinstance(node.op, ast.And):
            for v in node.values:
                if not _ast_eval_node(v, env):
                    return 0
            return 1
        if isinstance(node.op, ast.Or):
            for v in node.values:
                if _ast_eval_node(v, env):
                    return 1
            return 0
        raise MacroSandboxError(f"不允许的布尔运算符: {type(node.op).__name__}")
    if isinstance(node, ast.Compare):
        left = _ast_eval_node(node.left, env)
        for op, comp in zip(node.ops, node.comparators):
            cmp_fn = _SAFE_CMPOPS.get(type(op))
            if cmp_fn is None:
                raise MacroSandboxError(f"不允许的比较运算符: {type(op).__name__}")
            right = _ast_eval_node(comp, env)
            if not cmp_fn(left, right):
                return 0
            left = right
        return 1
    if isinstance(node, ast.Attribute):
        raise MacroSandboxError("安全拦截：禁止属性访问 (Attribute)")
    if isinstance(node, ast.Call):
        raise MacroSandboxError("安全拦截：禁止表达式内函数调用 (Call)")
    raise MacroSandboxError(f"安全拦截：不支持的语法节点 {type(node).__name__}")


def _eval_expr(expr: str, vars_map: dict[str, _VarSlot]) -> Any:
    py_expr = _expr_to_python(expr)
    env = _build_env_dict(vars_map)
    try:
        tree = ast.parse(py_expr, mode="eval")
        val = _ast_eval_node(tree, env)
    except MacroSandboxError:
        raise
    except Exception as exc:
        raise MacroSandboxError(f"表达式求值失败: {expr!r} ({exc})") from exc
    if isinstance(val, bool):
        return 1 if val else 0
    return val


def execute_macro(
    macro_source: str,
    initial_regs: dict[str, Any] | None = None,
    *,
    max_steps: int = 100_000,
) -> dict[str, Any]:
    """在内存虚拟寄存器沙盒中执行单次 EBPro 宏，返回执行后寄存器与步数。"""
    regs: dict[str, Any] = {}
    for k, v in (initial_regs or {}).items():
        regs[parse_reg_spec_key(k)] = v

    lines = _preprocess_lines(macro_source)
    vars_map: dict[str, _VarSlot] = {}
    steps = 0

    def _tick() -> None:
        nonlocal steps
        steps += 1
        if steps > max_steps:
            raise MacroSandboxLimitError(f"执行步数超过上限 max_steps={max_steps}")

    # 预计算结构化跳转表（for/next 与 if/else/end if）
    for_to_next: dict[int, int] = {}
    next_to_for: dict[int, int] = {}
    if_to_else: dict[int, int] = {}
    if_to_end: dict[int, int] = {}
    else_to_end: dict[int, int] = {}

    for_stack: list[int] = []
    if_stack: list[tuple[int, int | None]] = []

    for i, ln in enumerate(lines):
        if _FOR_RE.match(ln):
            for_stack.append(i)
        elif _NEXT_RE.match(ln):
            if not for_stack:
                raise MacroSandboxError(f"未匹配的 next: L{i + 1}: {ln}")
            fi = for_stack.pop()
            for_to_next[fi] = i
            next_to_for[i] = fi
        elif _IF_RE.match(ln):
            if_stack.append((i, None))
        elif _ELSE_RE.match(ln):
            if not if_stack:
                raise MacroSandboxError(f"未匹配的 else: L{i + 1}: {ln}")
            ii, _ = if_stack[-1]
            if_stack[-1] = (ii, i)
            if_to_else[ii] = i
        elif _ENDIF_RE.match(ln):
            if not if_stack:
                raise MacroSandboxError(f"未匹配的 end if: L{i + 1}: {ln}")
            ii, ei = if_stack.pop()
            if_to_end[ii] = i
            if ei is not None:
                else_to_end[ei] = i

    if for_stack:
        raise MacroSandboxError(f"存在未闭合的 for 循环 ({len(for_stack)})")
    if if_stack:
        raise MacroSandboxError(f"存在未闭合的 if 分支 ({len(if_stack)})")

    for_limits: dict[int, int] = {}
    pc = 0
    while pc < len(lines):
        _tick()
        ln = lines[pc]

        m_decl = _DECL_RE.match(ln)
        if m_decl:
            vtype = re.sub(r"\s+", " ", m_decl.group(1).lower())
            for item in _split_top_level_args(m_decl.group(2)):
                ma = _ARRAY_ITEM_RE.match(item)
                if ma:
                    name, length = ma.group(1), int(ma.group(2))
                    init_v = 0.0 if vtype == "float" else 0
                    vars_map[name] = _VarSlot(vtype, True, length, [init_v] * length)
                else:
                    name = item.strip()
                    init_v = 0.0 if vtype == "float" else 0
                    vars_map[name] = _VarSlot(vtype, False, 1, init_v)
            pc += 1
            continue

        m_for = _FOR_RE.match(ln)
        if m_for:
            vname, start_expr, end_expr = m_for.group(1), m_for.group(2), m_for.group(3)
            start_v = int(_eval_expr(start_expr, vars_map))
            end_v = int(_eval_expr(end_expr, vars_map))
            if vname not in vars_map:
                vars_map[vname] = _VarSlot("int", False, 1, start_v)
            else:
                vars_map[vname].value = _coerce_type(start_v, vars_map[vname].vtype)
            for_limits[pc] = end_v
            if start_v > end_v:
                pc = for_to_next[pc] + 1
            else:
                pc += 1
            continue

        m_next = _NEXT_RE.match(ln)
        if m_next:
            fi = next_to_for[pc]
            vname = _FOR_RE.match(lines[fi]).group(1)  # type: ignore[union-attr]
            cur_v = int(vars_map[vname].value) + 1
            limit_v = for_limits[fi]
            if cur_v <= limit_v:
                vars_map[vname].value = _coerce_type(cur_v, vars_map[vname].vtype)
                pc = fi + 1
            else:
                pc += 1
            continue

        m_if = _IF_RE.match(ln)
        if m_if:
            cond = bool(_eval_expr(m_if.group(1), vars_map))
            if cond:
                pc += 1
            elif pc in if_to_else:
                pc = if_to_else[pc] + 1
            else:
                pc = if_to_end[pc] + 1
            continue

        if _ELSE_RE.match(ln):
            pc = else_to_end[pc] + 1
            continue

        if _ENDIF_RE.match(ln):
            pc += 1
            continue

        m_gs = _GETSET_RE.match(ln)
        if m_gs:
            fn = m_gs.group(1).lower()
            args = _split_top_level_args(m_gs.group(2))
            if len(args) != 5:
                raise MacroSandboxError(f"{fn} 参数数量应为 5: {ln}")
            target_expr, dev_raw, area_raw, addr_expr, count_expr = args
            dev = dev_raw.strip().strip('"')
            area = area_raw.strip().strip('"')
            base_addr = int(_eval_expr(addr_expr, vars_map))
            count = int(_eval_expr(count_expr, vars_map))

            ma = re.fullmatch(r"([A-Za-z_]\w*)\s*\[\s*(.+?)\s*\]", target_expr)
            if ma:
                vname, idx_start = ma.group(1), int(_eval_expr(ma.group(2), vars_map))
            else:
                vname, idx_start = target_expr.strip(), 0
            slot = vars_map.get(vname)
            if slot is None:
                raise MacroSandboxError(f"未声明变量: {vname} ({ln})")

            if fn == "getdata":
                for k in range(count):
                    rk = _norm_reg_key(dev, area, base_addr + k)
                    raw_v = regs.get(rk, 0)
                    coerced = _coerce_type(raw_v, slot.vtype)
                    if slot.is_array:
                        slot.value[idx_start + k] = coerced
                    else:
                        slot.value = coerced
            else:
                for k in range(count):
                    rk = _norm_reg_key(dev, area, base_addr + k)
                    src_v = slot.value[idx_start + k] if slot.is_array else slot.value
                    regs[rk] = _coerce_type(src_v, slot.vtype)
            pc += 1
            continue

        m_as = _ASSIGN_RE.match(ln)
        if m_as:
            vname, idx_expr, rhs_expr = m_as.group(1), m_as.group(2), m_as.group(3)
            slot = vars_map.get(vname)
            if slot is None:
                raise MacroSandboxError(f"未声明变量: {vname} ({ln})")
            rhs_val = _coerce_type(_eval_expr(rhs_expr, vars_map), slot.vtype)
            if idx_expr is not None:
                idx = int(_eval_expr(idx_expr, vars_map))
                slot.value[idx] = rhs_val
            else:
                slot.value = rhs_val
            pc += 1
            continue

        raise MacroSandboxError(f"暂不支持的宏语句: L{pc + 1}: {ln}")

    return {
        "ok": True,
        "steps": steps,
        "registers": regs,
        "variables": {k: slot.value for k, slot in vars_map.items()},
    }


def run_macro_cases(
    macro_source: str,
    cases: list[dict[str, Any]],
    *,
    max_steps: int = 100_000,
) -> dict[str, Any]:
    """批量运行多组宏边界工况，返回逐条通过/失败明细与总耗时（ms）。"""
    t0 = time.perf_counter()
    results: list[dict[str, Any]] = []
    passed = 0
    failed = 0

    for idx, case in enumerate(cases):
        cname = str(case.get("name") or f"case_{idx + 1}")
        init_regs = dict(case.get("initial_regs") or case.get("regs") or {})
        expected = {parse_reg_spec_key(k): v for k, v in (case.get("expected_regs") or case.get("expect") or {}).items()}
        try:
            run = execute_macro(macro_source, init_regs, max_steps=max_steps)
            actual_regs = run["registers"]
            mismatches: list[dict[str, Any]] = []
            for rk, exp_v in expected.items():
                act_v = actual_regs.get(rk, 0)
                if act_v != exp_v:
                    mismatches.append({"reg": rk, "expected": exp_v, "actual": act_v})
            ok = len(mismatches) == 0
            if ok:
                passed += 1
            else:
                failed += 1
            results.append({
                "name": cname,
                "ok": ok,
                "steps": run["steps"],
                "after_regs": dict(actual_regs),
                "mismatches": mismatches,
            })
        except MacroSandboxError as exc:
            failed += 1
            results.append({
                "name": cname,
                "ok": False,
                "error": str(exc),
                "mismatches": [],
            })

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "ok": failed == 0,
        "total": len(cases),
        "passed": passed,
        "failed": failed,
        "elapsed_ms": elapsed_ms,
        "results": results,
    }


__all__ = [
    "MacroSandboxError",
    "MacroSandboxLimitError",
    "execute_macro",
    "parse_reg_spec_key",
    "run_macro_cases",
]
