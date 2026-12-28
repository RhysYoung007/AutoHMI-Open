# -*- coding: utf-8 -*-
"""CODESYS V3 (driver_id=277) 无损透传兼容层单元测试。"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio.backend.weintek_codec.codesys_277_compat import (
    CODESYS_DEV_NAME,
    CODESYS_DRIVER_ID,
    CODESYS_REG_TYPES,
    REG_BOOL,
    REG_BOOL_ARR,
    REG_INT,
    REG_REAL,
)

SUPEREBPRO_PY = ROOT / "research_refs" / "superebpro-mcp-main" / ".venv" / "Scripts" / "python.exe"
SAMPLE_CMTP = ROOT / "experiments" / "out" / "prod_3169x" / "cmt3169x_25d_twin.cmtp"


def test_codesys_277_reg_type_constants() -> None:
    assert CODESYS_DRIVER_ID == 277
    assert CODESYS_DEV_NAME == "CODESYS V3 (Ethernet)"
    assert REG_BOOL == 0xC1
    assert REG_BOOL_ARR == 0xD3
    assert REG_INT == 0xC3
    assert REG_REAL == 0xCA
    assert CODESYS_REG_TYPES == {
        "BOOL": 0xC1,
        "BOOL[]": 0xD3,
        "INT": 0xC3,
        "REAL": 0xCA,
    }


def test_codesys_277_roundtrip_byte_exact(tmp_path: Path) -> None:
    assert SUPEREBPRO_PY.is_file(), f"缺少 superebpro python: {SUPEREBPRO_PY}"
    assert SAMPLE_CMTP.is_file(), f"缺少样本工程: {SAMPLE_CMTP}"

    out_cmtp = tmp_path / "codesys_rt.cmtp"
    script = f"""
import json, sys
from pathlib import Path
sys.path.insert(0, r"{ROOT}")
from emtp_toolkit import EmtpDocument
from emtp_toolkit.crypto import unpack_emtp
from studio.backend.weintek_codec.codesys_277_compat import codesys_277_compat

src = Path(r"{SAMPLE_CMTP}")
dst = Path(r"{out_cmtp}")
raw_in = src.read_bytes()
raw_archive, _meta = unpack_emtp(src)
with codesys_277_compat():
    doc = EmtpDocument.load(src)
    ports = [p for p in doc.ports if getattr(p, "driver_id", None) == 277]
    rt_archive = doc.to_archive_stream()
    doc.save(dst)
byte_exact = (raw_archive == rt_archive)
delta = len(rt_archive) - len(raw_archive)
print(json.dumps({{
    "port_count_277": len(ports),
    "blob_len": len(getattr(ports[0], "_compat_codesys_blob", b"")) if ports else 0,
    "byte_exact": byte_exact,
    "delta": delta,
    "file_exists": dst.is_file(),
    "raw_in_len": len(raw_in),
    "raw_out_len": dst.stat().st_size if dst.is_file() else 0,
}}, ensure_ascii=False))
"""
    proc = subprocess.run(
        [str(SUPEREBPRO_PY), "-c", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    assert proc.returncode == 0, f"roundtrip failed:\nstdout={proc.stdout}\nstderr={proc.stderr}"
    payload = json.loads(proc.stdout.strip().splitlines()[-1])
    assert payload["port_count_277"] >= 1
    assert payload["blob_len"] > 0
    assert payload["delta"] == 0
    assert payload["byte_exact"] is True
    assert payload["file_exists"] is True
