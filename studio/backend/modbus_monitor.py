# -*- coding: utf-8 -*-
"""纯标准库只读 Modbus TCP 旁路采集器（严格仅允许 FC01 / FC03，禁止任何写功能码）。

安全红线：
  - 仅依赖 Python 标准库 socket / struct / time（零第三方重型依赖）；
  - 源码级白名单 ALLOWED_FUNCTION_CODES = frozenset({1, 3})，任何写功能码立即抛异常；
  - 硬限单次请求超时 <= 0.8s，绝不阻塞主服务或挂死线程。
"""
from __future__ import annotations

import socket
import struct
import time
from typing import Any

ALLOWED_FUNCTION_CODES = frozenset({1, 3})  # FC01 Read Coils / FC03 Read Holding Registers
MAX_TIMEOUT_S = 0.8


class ModbusReadOnlyError(ValueError):
    """尝试使用非只读功能码或非法参数时抛出。"""


def build_read_request(tx_id: int, unit_id: int, func_code: int, start_addr: int, count: int) -> bytes:
    """构建标准 MBAP + Read PDU 帧；严格拒绝 FC01/FC03 以外的功能码。"""
    if func_code not in ALLOWED_FUNCTION_CODES:
        raise ModbusReadOnlyError(f"MODBUS_WRITE_FORBIDDEN: 仅允许只读功能码 FC01/FC03，已拦截 FC{func_code:02d}")
    if not (0 <= unit_id <= 255):
        raise ModbusReadOnlyError(f"非法 Unit ID: {unit_id}")
    if not (0 <= start_addr <= 65535):
        raise ModbusReadOnlyError(f"非法起始地址: {start_addr}")
    max_qty = 2000 if func_code == 1 else 125
    if not (1 <= count <= max_qty):
        raise ModbusReadOnlyError(f"非法读取数量 {count}（上限 {max_qty}）")
    pdu = struct.pack(">BHH", func_code, start_addr, count)
    mbap = struct.pack(">HHHB", tx_id & 0xFFFF, 0, len(pdu) + 1, unit_id & 0xFF)
    return mbap + pdu


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    chunks: list[bytes] = []
    got = 0
    while got < n:
        part = sock.recv(n - got)
        if not part:
            raise ConnectionError("Modbus TCP 对端提前关闭连接")
        chunks.append(part)
        got += len(part)
    return b"".join(chunks)


def _send_read_pdu(sock: socket.socket, tx_id: int, unit_id: int, func_code: int, start_addr: int, count: int) -> bytes:
    frame = build_read_request(tx_id, unit_id, func_code, start_addr, count)
    sock.sendall(frame)
    mbap = _recv_exact(sock, 7)
    r_tx, r_proto, r_len, _r_unit = struct.unpack(">HHHB", mbap)
    if r_tx != (tx_id & 0xFFFF) or r_proto != 0 or r_len < 2:
        raise RuntimeError(f"Modbus MBAP 响应头异常: tx={r_tx} proto={r_proto} len={r_len}")
    pdu = _recv_exact(sock, r_len - 1)
    r_fc = pdu[0]
    if r_fc & 0x80:
        exc_code = pdu[1] if len(pdu) > 1 else 0
        raise RuntimeError(f"Modbus 异常响应: fc=0x{r_fc:02X} code={exc_code}")
    if r_fc != func_code:
        raise RuntimeError(f"Modbus 功能码不匹配: 期望 {func_code} 实际 {r_fc}")
    return pdu


def poll_modbus_tcp(
    host: str,
    port: int = 502,
    unit_id: int = 1,
    *,
    coil_start: int = 0,
    coil_count: int = 32,
    reg_start: int = 0,
    reg_count: int = 48,
    timeout_s: float = 0.6,
) -> dict[str, Any]:
    """只读旁路轮询 Modbus TCP（FC01 线圈 + FC03 保持寄存器），返回 LB/LW 映射字典。"""
    t0 = time.perf_counter()
    safe_timeout = min(MAX_TIMEOUT_S, max(0.1, float(timeout_s)))
    coils_out: dict[str, bool] = {}
    regs_out: dict[str, int] = {}
    values: dict[str, int | bool] = {}

    try:
        with socket.create_connection((str(host).strip(), int(port)), timeout=safe_timeout) as sock:
            sock.settimeout(safe_timeout)
            tx = 1
            if coil_count > 0:
                pdu = _send_read_pdu(sock, tx, unit_id, 1, coil_start, coil_count)
                tx += 1
                byte_cnt = pdu[1]
                payload = pdu[2 : 2 + byte_cnt]
                for i in range(coil_count):
                    b_idx = i // 8
                    bit_idx = i % 8
                    val = bool((payload[b_idx] >> bit_idx) & 1) if b_idx < len(payload) else False
                    key = f"LB{coil_start + i}"
                    coils_out[key] = val
                    values[key] = val
            if reg_count > 0:
                pdu = _send_read_pdu(sock, tx, unit_id, 3, reg_start, reg_count)
                byte_cnt = pdu[1]
                payload = pdu[2 : 2 + byte_cnt]
                for i in range(min(reg_count, len(payload) // 2)):
                    val = struct.unpack_from(">H", payload, i * 2)[0]
                    key = f"LW{reg_start + i}"
                    regs_out[key] = val
                    values[key] = val
        return {
            "ok": True,
            "read_only": True,
            "host": host,
            "port": port,
            "unit_id": unit_id,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
            "coils": coils_out,
            "registers": regs_out,
            "values": values,
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "read_only": True,
            "host": host,
            "port": port,
            "unit_id": unit_id,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
            "coils": {},
            "registers": {},
            "values": {},
            "error": str(exc),
        }
