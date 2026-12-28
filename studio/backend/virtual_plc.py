# -*- coding: utf-8 -*-
"""零硬件本地虚拟 Modbus TCP 从站（Virtual PLC）与自动化通电打点引擎（P5）。

纯 Python 标准库实现（socket / threading / struct），零外部依赖。
支持功能码：
  - FC01 读线圈 (0x)
  - FC02 读离散输入 (1x)
  - FC03 读保持寄存器 (4x)
  - FC04 读输入寄存器 (3x)
  - FC05 写单个线圈
  - FC06 写单个保持寄存器
  - FC15 写多个线圈
  - FC16 写多个保持寄存器
"""
from __future__ import annotations

import socket
import struct
import threading
import time
from typing import Any


def _pack_bits(bits: list[int]) -> bytes:
    n_bytes = (len(bits) + 7) // 8
    out = bytearray(n_bytes)
    for i, b in enumerate(bits):
        if b:
            out[i // 8] |= 1 << (i % 8)
    return bytes(out)


def _unpack_bits(data: bytes, count: int) -> list[int]:
    return [1 if (data[i // 8] & (1 << (i % 8))) else 0 for i in range(count)]


class VirtualModbusPLC:
    """线程安全的本地虚拟 Modbus TCP 从站（支持 0-based / 1-based 内部映射与工况注入）。"""

    def __init__(self, host: str = "127.0.0.1", port: int = 0, unit_id: int = 1) -> None:
        self.host = host
        self.requested_port = int(port)
        self.port = int(port)
        self.unit_id = int(unit_id)
        self._lock = threading.Lock()
        self.coils: dict[int, int] = {}       # 0x
        self.discretes: dict[int, int] = {}   # 1x
        self.holdings: dict[int, int] = {}    # 4x
        self.inputs: dict[int, int] = {}      # 3x
        self.request_count = 0
        self.fault_offline = False
        self._srv_sock: socket.socket | None = None
        self._accept_thread: threading.Thread | None = None
        self._running = False

    def start(self) -> int:
        if self._running:
            return self.port
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((self.host, self.requested_port))
        sock.listen(16)
        sock.settimeout(0.3)
        self.port = int(sock.getsockname()[1])
        self._srv_sock = sock
        self._running = True
        self._accept_thread = threading.Thread(target=self._accept_loop, name="VirtualModbusPLC", daemon=True)
        self._accept_thread.start()
        return self.port

    def stop(self) -> None:
        self._running = False
        if self._srv_sock is not None:
            try:
                self._srv_sock.close()
            except OSError:
                pass
            self._srv_sock = None
        if self._accept_thread is not None:
            self._accept_thread.join(timeout=2.0)
            self._accept_thread = None

    def set_values(
        self,
        *,
        coils: dict[int, int] | None = None,
        discretes: dict[int, int] | None = None,
        holdings: dict[int, int] | None = None,
        inputs: dict[int, int] | None = None,
        fault_offline: bool | None = None,
    ) -> None:
        with self._lock:
            for k, v in (coils or {}).items():
                self.coils[int(k)] = 1 if v else 0
            for k, v in (discretes or {}).items():
                self.discretes[int(k)] = 1 if v else 0
            for k, v in (holdings or {}).items():
                self.holdings[int(k)] = int(v) & 0xFFFF
            for k, v in (inputs or {}).items():
                self.inputs[int(k)] = int(v) & 0xFFFF
            if fault_offline is not None:
                self.fault_offline = bool(fault_offline)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "running": self._running,
                "host": self.host,
                "port": self.port,
                "unit_id": self.unit_id,
                "request_count": self.request_count,
                "fault_offline": self.fault_offline,
                "coils": dict(sorted(self.coils.items())),
                "discretes": dict(sorted(self.discretes.items())),
                "holdings": dict(sorted(self.holdings.items())),
                "inputs": dict(sorted(self.inputs.items())),
            }

    def export_macro_regs(self, device_name: str = "PLC") -> dict[str, int]:
        """将虚拟 PLC 的 0x/1x/3x/4x 寄存器导出为 macro_sandbox 可直接读取的 1-based 键值字典。"""
        with self._lock:
            out: dict[str, int] = {}
            for k, v in self.coils.items():
                out[f"{device_name}:0X{k + 1}"] = int(v)
            for k, v in self.discretes.items():
                out[f"{device_name}:1X{k + 1}"] = int(v)
            for k, v in self.inputs.items():
                out[f"{device_name}:3X{k + 1}"] = int(v)
            for k, v in self.holdings.items():
                out[f"{device_name}:4X{k + 1}"] = int(v)
            return out

    def _accept_loop(self) -> None:
        while self._running and self._srv_sock is not None:
            try:
                conn, _ = self._srv_sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            t = threading.Thread(target=self._handle_client, args=(conn,), daemon=True)
            t.start()

    def _recv_exact(self, conn: socket.socket, n: int) -> bytes | None:
        buf = bytearray()
        while len(buf) < n:
            chunk = conn.recv(n - len(buf))
            if not chunk:
                return None
            buf.extend(chunk)
        return bytes(buf)

    def _handle_client(self, conn: socket.socket) -> None:
        conn.settimeout(2.0)
        try:
            while self._running:
                hdr = self._recv_exact(conn, 7)
                if not hdr:
                    break
                tx_id, proto_id, length, uid = struct.unpack(">HHHB", hdr)
                if proto_id != 0 or length < 2 or length > 512:
                    break
                pdu = self._recv_exact(conn, length - 1)
                if not pdu:
                    break
                with self._lock:
                    if self.fault_offline:
                        # 模拟掉线/无响应
                        continue
                    self.request_count += 1
                    resp_pdu = self._process_pdu(pdu)
                resp_hdr = struct.pack(">HHHB", tx_id, 0, len(resp_pdu) + 1, uid)
                conn.sendall(resp_hdr + resp_pdu)
        except OSError:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def _process_pdu(self, pdu: bytes) -> bytes:
        fc = pdu[0]
        if fc in (1, 2):  # FC01 读线圈 / FC02 读离散输入
            addr, cnt = struct.unpack(">HH", pdu[1:5])
            store = self.coils if fc == 1 else self.discretes
            bits = [store.get(addr + i, 0) for i in range(cnt)]
            packed = _pack_bits(bits)
            return struct.pack(">BB", fc, len(packed)) + packed
        if fc in (3, 4):  # FC03 读保持 / FC04 读输入
            addr, cnt = struct.unpack(">HH", pdu[1:5])
            store = self.holdings if fc == 3 else self.inputs
            vals = [store.get(addr + i, 0) & 0xFFFF for i in range(cnt)]
            body = b"".join(struct.pack(">H", v) for v in vals)
            return struct.pack(">BB", fc, len(body)) + body
        if fc == 5:  # FC05 写单线圈
            addr, val = struct.unpack(">HH", pdu[1:5])
            self.coils[addr] = 1 if val == 0xFF00 else 0
            return pdu[:5]
        if fc == 6:  # FC06 写单寄存器
            addr, val = struct.unpack(">HH", pdu[1:5])
            self.holdings[addr] = val & 0xFFFF
            return pdu[:5]
        if fc == 15:  # FC15 写多线圈
            addr, cnt, byte_cnt = struct.unpack(">HHB", pdu[1:6])
            bits = _unpack_bits(pdu[6 : 6 + byte_cnt], cnt)
            for i, b in enumerate(bits):
                self.coils[addr + i] = b
            return struct.pack(">BHH", 15, addr, cnt)
        if fc == 16:  # FC16 写多寄存器
            addr, cnt, _byte_cnt = struct.unpack(">HHB", pdu[1:6])
            for i in range(cnt):
                val = struct.unpack(">H", pdu[6 + i * 2 : 8 + i * 2])[0]
                self.holdings[addr + i] = val & 0xFFFF
            return struct.pack(">BHH", 16, addr, cnt)
        # 异常响应: 非法功能码 (0x01)
        return struct.pack(">BB", fc | 0x80, 1)


class _MiniModbusTcpClient:
    """轻量 Modbus TCP 客户端，用于真实本地回环打点验收。"""

    def __init__(self, host: str, port: int, unit_id: int = 1) -> None:
        self.host = host
        self.port = port
        self.unit_id = unit_id
        self._tx = 0

    def _xfer(self, pdu: bytes) -> bytes:
        self._tx = (self._tx + 1) & 0xFFFF
        pkt = struct.pack(">HHHB", self._tx, 0, len(pdu) + 1, self.unit_id) + pdu
        with socket.create_connection((self.host, self.port), timeout=2.0) as s:
            s.sendall(pkt)
            hdr = s.recv(7)
            if len(hdr) < 7:
                raise OSError("Incomplete MBAP header")
            _tx, _proto, length, _uid = struct.unpack(">HHHB", hdr)
            resp = bytearray()
            while len(resp) < length - 1:
                chunk = s.recv(length - 1 - len(resp))
                if not chunk:
                    break
                resp.extend(chunk)
            return bytes(resp)

    def read_coils(self, addr: int, count: int) -> list[int]:
        r = self._xfer(struct.pack(">BHH", 1, addr, count))
        return _unpack_bits(r[2:], count)

    def read_discretes(self, addr: int, count: int) -> list[int]:
        r = self._xfer(struct.pack(">BHH", 2, addr, count))
        return _unpack_bits(r[2:], count)

    def read_holdings(self, addr: int, count: int) -> list[int]:
        r = self._xfer(struct.pack(">BHH", 3, addr, count))
        return [struct.unpack(">H", r[2 + i * 2 : 4 + i * 2])[0] for i in range(count)]

    def read_inputs(self, addr: int, count: int) -> list[int]:
        r = self._xfer(struct.pack(">BHH", 4, addr, count))
        return [struct.unpack(">H", r[2 + i * 2 : 4 + i * 2])[0] for i in range(count)]

    def write_coil(self, addr: int, value: bool) -> None:
        self._xfer(struct.pack(">BHH", 5, addr, 0xFF00 if value else 0x0000))

    def write_register(self, addr: int, value: int) -> None:
        self._xfer(struct.pack(">BHH", 6, addr, int(value) & 0xFFFF))

    def write_coils(self, addr: int, values: list[int]) -> None:
        packed = _pack_bits([1 if v else 0 for v in values])
        self._xfer(struct.pack(">BHHB", 15, addr, len(values), len(packed)) + packed)

    def write_registers(self, addr: int, values: list[int]) -> None:
        body = b"".join(struct.pack(">H", int(v) & 0xFFFF) for v in values)
        self._xfer(struct.pack(">BHHB", 16, addr, len(values), len(body)) + body)


def run_virtual_commissioning(
    scenarios: list[dict[str, Any]],
    *,
    macro_source: str | None = None,
    device_name: str = "PLC",
) -> dict[str, Any]:
    """启动临时虚拟 PLC，执行真实本地 TCP 回环读写 + 可选宏沙盒联动，输出《通电打点测试报告》。"""
    from .macro_sandbox import execute_macro, parse_reg_spec_key

    t0 = time.perf_counter()
    plc = VirtualModbusPLC(host="127.0.0.1", port=0)
    port = plc.start()
    client = _MiniModbusTcpClient("127.0.0.1", port)
    steps: list[dict[str, Any]] = []
    passed = 0
    failed = 0

    try:
        for idx, sc in enumerate(scenarios):
            name = str(sc.get("name") or f"step_{idx + 1}")
            st0 = time.perf_counter()
            errors: list[str] = []

            # 注入输入与保持寄存器/线圈
            if sc.get("inputs"):
                plc.set_values(inputs={int(k): int(v) for k, v in sc["inputs"].items()})
            if sc.get("discretes"):
                plc.set_values(discretes={int(k): int(v) for k, v in sc["discretes"].items()})
            if sc.get("holdings"):
                for k, v in sc["holdings"].items():
                    client.write_register(int(k), int(v))
            if sc.get("coils"):
                for k, v in sc["coils"].items():
                    client.write_coil(int(k), bool(v))

            # 回环读校验
            readbacks: dict[str, Any] = {}
            for k, exp in (sc.get("expect_holdings") or {}).items():
                act = client.read_holdings(int(k), 1)[0]
                readbacks[f"4x:{k}"] = act
                if act != int(exp):
                    errors.append(f"4x:{k} actual={act} != expected={exp}")
            for k, exp in (sc.get("expect_inputs") or {}).items():
                act = client.read_inputs(int(k), 1)[0]
                readbacks[f"3x:{k}"] = act
                if act != int(exp):
                    errors.append(f"3x:{k} actual={act} != expected={exp}")
            for k, exp in (sc.get("expect_coils") or {}).items():
                act = client.read_coils(int(k), 1)[0]
                readbacks[f"0x:{k}"] = act
                if act != (1 if exp else 0):
                    errors.append(f"0x:{k} actual={act} != expected={1 if exp else 0}")

            # 联动 EBPro 宏沙盒
            macro_regs: dict[str, Any] = {}
            if macro_source:
                init_regs = plc.export_macro_regs(device_name=device_name)
                for k, v in (sc.get("local_regs") or {}).items():
                    init_regs[parse_reg_spec_key(k)] = v
                mres = execute_macro(macro_source, init_regs)
                macro_regs = mres["registers"]
                for k, exp in (sc.get("expect_local") or {}).items():
                    nk = parse_reg_spec_key(k)
                    act = macro_regs.get(nk, 0)
                    readbacks[nk] = act
                    if act != exp:
                        errors.append(f"{nk} actual={act} != expected={exp}")

            ok = len(errors) == 0
            if ok:
                passed += 1
            else:
                failed += 1
            steps.append({
                "name": name,
                "ok": ok,
                "readbacks": readbacks,
                "errors": errors,
                "elapsed_ms": round((time.perf_counter() - st0) * 1000.0, 2),
            })
    finally:
        plc.stop()

    return {
        "ok": failed == 0,
        "port": port,
        "total": len(scenarios),
        "passed": passed,
        "failed": failed,
        "request_count": plc.request_count,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "steps": steps,
    }


_GLOBAL_PLC: VirtualModbusPLC | None = None


def get_global_plc() -> VirtualModbusPLC:
    global _GLOBAL_PLC
    if _GLOBAL_PLC is None:
        _GLOBAL_PLC = VirtualModbusPLC(host="127.0.0.1", port=0)
    return _GLOBAL_PLC


__all__ = [
    "VirtualModbusPLC",
    "_MiniModbusTcpClient",
    "get_global_plc",
    "run_virtual_commissioning",
]
