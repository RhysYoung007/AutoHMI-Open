# -*- coding: utf-8 -*-
"""V4 单测：纯标准库只读 Modbus TCP(FC01/FC03) + 拒写断言 + 超时容错 + PLC 透视与多语言矩阵契约。"""
from __future__ import annotations

import socket
import struct
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from studio.backend.app import app
from studio.backend.modbus_monitor import (
    ALLOWED_FUNCTION_CODES,
    ModbusReadOnlyError,
    build_read_request,
    poll_modbus_tcp,
)

ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIR = ROOT / "studio" / "frontend"


class _MockModbusServer:
    """极简纯标准库 Mock Modbus TCP Server（仅响应 FC01/FC03，用于真实协议帧自证）。"""

    def __init__(self, coils: dict[int, bool], regs: dict[int, int]) -> None:
        self.coils = coils
        self.regs = regs
        self._stop = threading.Event()
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(("127.0.0.1", 0))
        self.port = self._sock.getsockname()[1]
        self._sock.listen(8)
        self._sock.settimeout(0.2)
        self._thread = threading.Thread(target=self._serve, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        try:
            self._sock.close()
        except Exception:
            pass
        self._thread.join(timeout=2.0)

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except Exception:
                continue
            with conn:
                conn.settimeout(0.5)
                while not self._stop.is_set():
                    try:
                        hdr = conn.recv(7)
                        if len(hdr) < 7:
                            break
                        tx, proto, length, unit = struct.unpack(">HHHB", hdr)
                        pdu = conn.recv(length - 1)
                        if len(pdu) < 5:
                            break
                        fc, start, qty = struct.unpack(">BHH", pdu[:5])
                        if fc == 1:
                            nbytes = (qty + 7) // 8
                            out = bytearray(nbytes)
                            for i in range(qty):
                                if self.coils.get(start + i):
                                    out[i // 8] |= 1 << (i % 8)
                            resp_pdu = struct.pack(">BB", 1, nbytes) + bytes(out)
                        elif fc == 3:
                            out = bytearray()
                            for i in range(qty):
                                out += struct.pack(">H", self.regs.get(start + i, 0) & 0xFFFF)
                            resp_pdu = struct.pack(">BB", 3, len(out)) + bytes(out)
                        else:
                            resp_pdu = struct.pack(">BB", fc | 0x80, 1)
                        mbap = struct.pack(">HHHB", tx, proto, len(resp_pdu) + 1, unit)
                        conn.sendall(mbap + resp_pdu)
                    except Exception:
                        break


def test_v4_modbus_strictly_read_only_interlock() -> None:
    assert ALLOWED_FUNCTION_CODES == frozenset({1, 3})
    for write_fc in (2, 4, 5, 6, 15, 16, 22, 23):
        with pytest.raises(ModbusReadOnlyError, match="MODBUS_WRITE_FORBIDDEN"):
            build_read_request(1, 1, write_fc, 0, 1)


def test_v4_modbus_real_tcp_fc01_fc03_and_offline_timeout() -> None:
    srv = _MockModbusServer(coils={10: True, 11: False}, regs={16: 325, 18: 1280})
    srv.start()
    try:
        res = poll_modbus_tcp("127.0.0.1", port=srv.port, unit_id=1, coil_start=0, coil_count=16, reg_start=0, reg_count=24, timeout_s=0.6)
        assert res["ok"] is True
        assert res["read_only"] is True
        assert res["coils"]["LB10"] is True
        assert res["coils"]["LB11"] is False
        assert res["registers"]["LW16"] == 325
        assert res["registers"]["LW18"] == 1280

        client = TestClient(app)
        rp = client.post("/api/live/modbus/poll", json={"host": "127.0.0.1", "port": srv.port, "unit_id": 1, "coil_count": 16, "reg_count": 24})
        assert rp.status_code == 200
        assert rp.json()["ok"] is True
        assert rp.json()["values"]["LW16"] == 325
    finally:
        srv.stop()

    # 离线/关闭端口超时安全容错（<=0.8s，不抛异常）
    off = poll_modbus_tcp("127.0.0.1", port=srv.port, unit_id=1, timeout_s=0.2)
    assert off["ok"] is False
    assert off["elapsed_ms"] < 2000


def test_v4_diff_report_json_and_frontend_contracts_zero_cdn() -> None:
    client = TestClient(app)
    r = client.post(
        "/api/archive/arc_test123456/diff-report-json",
        json={"base": {"file_name": "a.cmtp"}, "target": {"file_name": "b.cmtp"}, "summary": {"total_changes": 0, "png_identical": 10, "png_total_base": 10}},
    )
    assert r.status_code == 200
    assert "http://" not in r.text and "https://" not in r.text
    assert "HMI 双版本变更比对报告" in r.text

    html = (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")
    js = (FRONTEND_DIR / "app.js").read_text(encoding="utf-8")
    for needle in ('id="live-modbus-bar"', 'id="btn-live-modbus-toggle"', 'id="mb-host"', 'id="mb-port"'):
        assert needle in html, f"缺少 V4 HTML 契约: {needle}"
    for jn in ("pollModbusOnce", "plc-xray-card", "btn-export-diff-html", "btn-export-lang-csv", "multilang_matrix_l1_l4.csv"):
        assert jn in js, f"缺少 V4 JS 契约: {jn}"
    assert "http://" not in js and "https://" not in js
