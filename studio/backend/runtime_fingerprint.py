# -*- coding: utf-8 -*-
"""P7-G8：源码（.cmtp/.emtp）与现场运行固件（.cxob/.exob）双文件伴随指纹防错校验。"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _detect_family(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext in (".cmtp", ".cxob"):
        return "cMT"
    if ext in (".emtp", ".exob"):
        return "non_cMT"
    return "unknown"


def _role(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext in (".cmtp", ".emtp"):
        return "source"
    if ext in (".cxob", ".exob"):
        return "runtime"
    return "unknown"


def _signature_hex(data: bytes, n: int = 8) -> str:
    return data[:n].hex() if data else ""


def verify_source_runtime_pair_bytes(
    source_name: str,
    source_bytes: bytes,
    runtime_name: str,
    runtime_bytes: bytes,
    *,
    source_mtime: float | None = None,
    runtime_mtime: float | None = None,
) -> dict[str, Any]:
    """核验源码文件与现场运行固件的文件家族配对、体积、SHA256、时间差与容器签名。"""
    src_ext = Path(source_name).suffix.lower()
    rt_ext = Path(runtime_name).suffix.lower()
    src_fam = _detect_family(source_name)
    rt_fam = _detect_family(runtime_name)
    src_role = _role(source_name)
    rt_role = _role(runtime_name)

    findings: list[dict[str, str]] = []
    family_match = (
        src_fam in ("cMT", "non_cMT")
        and rt_fam == src_fam
        and src_role == "source"
        and rt_role == "runtime"
    )
    risk_level = "ok"

    if not family_match:
        risk_level = "error"
        findings.append(
            {
                "level": "error",
                "code": "family_mismatch",
                "message": f"文件家族或角色错配：{source_name} ({src_ext}/{src_fam}) ↔ {runtime_name} ({rt_ext}/{rt_fam})，严禁交叉混用",
            }
        )
    else:
        findings.append(
            {
                "level": "ok",
                "code": "family_matched",
                "message": f"家族配对一致：{src_ext} ↔ {rt_ext}（{src_fam} 系列）",
            }
        )

    src_size = len(source_bytes)
    rt_size = len(runtime_bytes)
    if src_size == 0 or rt_size == 0:
        risk_level = "error"
        findings.append(
            {
                "level": "error",
                "code": "empty_file",
                "message": f"存在空文件：源码 {src_size} B / 固件 {rt_size} B",
            }
        )

    mtime_delta_sec: float | None = None
    if source_mtime is not None and runtime_mtime is not None:
        mtime_delta_sec = round(float(source_mtime) - float(runtime_mtime), 2)
        if mtime_delta_sec < -60.0:
            if risk_level == "ok":
                risk_level = "warn"
            findings.append(
                {
                    "level": "warn",
                    "code": "source_older_than_runtime",
                    "message": f"源码修改时间早于现场固件 {abs(mtime_delta_sec):.0f}s，疑似旧版源码，请注意防改错",
                }
            )
        else:
            findings.append(
                {
                    "level": "ok",
                    "code": "mtime_ok",
                    "message": f"时间差正常（源码 - 固件 = {mtime_delta_sec:.0f}s）",
                }
            )

    src_sig = _signature_hex(source_bytes)
    rt_sig = _signature_hex(runtime_bytes)

    return {
        "ok": risk_level != "error",
        "family_match": family_match,
        "risk_level": risk_level,
        "source": {
            "name": source_name,
            "ext": src_ext,
            "family": src_fam,
            "bytes": src_size,
            "sha256": _sha256_bytes(source_bytes),
            "signature_hex": src_sig,
            "mtime": source_mtime,
        },
        "runtime": {
            "name": runtime_name,
            "ext": rt_ext,
            "family": rt_fam,
            "bytes": rt_size,
            "sha256": _sha256_bytes(runtime_bytes),
            "signature_hex": rt_sig,
            "mtime": runtime_mtime,
        },
        "mtime_delta_sec": mtime_delta_sec,
        "findings": findings,
    }


def verify_source_runtime_pair_paths(source_path: str | Path, runtime_path: str | Path) -> dict[str, Any]:
    sp = Path(source_path).resolve()
    rp = Path(runtime_path).resolve()
    if not sp.is_file():
        raise FileNotFoundError(f"源码文件不存在: {sp}")
    if not rp.is_file():
        raise FileNotFoundError(f"固件文件不存在: {rp}")
    return verify_source_runtime_pair_bytes(
        sp.name,
        sp.read_bytes(),
        rp.name,
        rp.read_bytes(),
        source_mtime=sp.stat().st_mtime,
        runtime_mtime=rp.stat().st_mtime,
    )
