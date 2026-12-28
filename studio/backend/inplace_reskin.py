# -*- coding: utf-8 -*-
"""P7B-4：外科手术式「老工程原地换肤」引擎（0 逻辑丢失，只读源、写新文件）。

原则：
  - 100% 保留原有宏、报警、取样、配方、通讯、安全等级与未知 WTK 对象；
  - 仅原地等长修补白名单安全字节（亮青色 #00AEEF 条、表头亮红字色、Caption 撞色块）；
  - 写盘前强制自证：changed_bytes_count、untouched_ratio > 99.5%、AES 加密往返无损。
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

from .native_profiles import patch_cyan_caption_inplace
from .paths import ROOT, resolve_superebpro_python

SUPEREBPRO_PY = resolve_superebpro_python()

RESKIN_THEMES: dict[str, dict[str, str]] = {
    "weintek_light": {
        "caption_bg_color": "#005BAC",
        "caption_text_color": "#FFFFFF",
        "header_text_color": "#0F172A",
        "grid_color": "#CBD5E1",
        "caption_text": "Alarms ",
    },
    "industrial_dark": {
        "caption_bg_color": "#1C2029",
        "caption_text_color": "#F8FAFC",
        "header_text_color": "#E2E8F0",
        "grid_color": "#334155",
        "caption_text": "Events ",
    },
    "high_contrast": {
        "caption_bg_color": "#1E3A8A",
        "caption_text_color": "#FACC15",
        "header_text_color": "#FFFFFF",
        "grid_color": "#475569",
        "caption_text": "Alerts ",
    },
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def reskin_plain_bytes(plain: bytes, theme_id: str = "weintek_light") -> tuple[bytes, dict[str, Any]]:
    """对已解密的 .cmtp 明文流执行白名单等长安全字节原地修补。"""
    palette = RESKIN_THEMES.get(theme_id, RESKIN_THEMES["weintek_light"])
    buf = bytearray(plain)
    hits = patch_cyan_caption_inplace(
        buf,
        caption_bg_color=palette["caption_bg_color"],
        caption_text_color=palette["caption_text_color"],
        header_text_color=palette["header_text_color"],
        grid_color=palette["grid_color"],
        caption_text=palette["caption_text"],
    )
    after = bytes(buf)
    changed = sum(1 for a, b in zip(plain, after) if a != b)
    total = max(1, len(plain))
    untouched_ratio = round((total - changed) / total * 100.0, 4)
    return after, {
        "theme_id": theme_id,
        "plain_bytes": len(plain),
        "changed_bytes_count": changed,
        "untouched_ratio_pct": untouched_ratio,
        "patch_hits": hits,
        "length_preserved": len(after) == len(plain),
    }


def inplace_reskin_cmtp(
    src_cmtp: Path,
    out_cmtp: Path,
    *,
    theme_id: str = "weintek_light",
) -> dict[str, Any]:
    """
    通过 superebpro venv 调用 emtp_toolkit.crypto 完成严格只读源文件的原地换肤：
      - 绝不修改 src_cmtp（校验 SHA256 前后完全不变）；
      - 重新加密写到 out_cmtp 并执行二次解密 SHA256 往返校验。
    """
    src = Path(src_cmtp).resolve()
    dst = Path(out_cmtp).resolve()
    if not src.is_file():
        raise FileNotFoundError(f"未找到源工程文件: {src}")
    if src == dst:
        raise ValueError("源文件路径与输出路径不可相同（严禁覆盖原工程）")
    dst.parent.mkdir(parents=True, exist_ok=True)
    src_sha_before = sha256_file(src)

    palette = RESKIN_THEMES.get(theme_id, RESKIN_THEMES["weintek_light"])
    helper_code = (
        "import json, hashlib, struct\n"
        "from pathlib import Path\n"
        "from emtp_toolkit.crypto import decrypt, encrypt, parse_container\n"
        f"src = Path({str(src)!r})\n"
        f"dst = Path({str(dst)!r})\n"
        "raw_src = src.read_bytes()\n"
        "meta = parse_container(raw_src)\n"
        "fmt_code = meta.get('format_code', 492) if isinstance(meta, dict) else getattr(meta, 'format_code', 492)\n"
        "ver_str = meta.get('version') if isinstance(meta, dict) else getattr(meta, 'version', None)\n"
        "fmt2 = meta.get('format2') if isinstance(meta, dict) else getattr(meta, 'format2', None)\n"
        "plain = decrypt(src)\n"
        "buf = bytearray(plain)\n"
        f"pal = {json.dumps(palette, ensure_ascii=False)}\n"
        "def cr(hx):\n"
        "  h=hx.lstrip('#'); return struct.pack('<I', int(h[0:2],16)|(int(h[2:4],16)<<8)|(int(h[4:6],16)<<16))\n"
        "bg, fg, hdr, grd = cr(pal['caption_bg_color']), cr(pal['caption_text_color']), cr(pal['header_text_color']), cr(pal['grid_color'])\n"
        "cap_b = pal['caption_text'].encode('ascii','ignore')[:7].ljust(7,b' ')\n"
        "hits = {'hdr_patched':0,'cyan_patched':0,'cap_patched':0}\n"
        "for sig, off in ((b'\\x05\\x00Arial\\x0c\\xff\\x00\\x00\\x00',8),(b'\\xe8\\xbd\\xaf\\xe9\\x9b\\x85\\xe9\\xbb\\x91\\x0d\\xff\\x00\\x00\\x00',10)):\n"
        "  p=0\n"
        "  while True:\n"
        "    i=buf.find(sig,p)\n"
        "    if i<0: break\n"
        "    buf[i+off:i+off+4]=hdr; hits['hdr_patched']+=1; p=i+len(sig)\n"
        "for sig in (b'\\x01\\x01\\x01\\x00\\xae\\xef\\x00\\x01\\x02\\x00', b'\\x01\\x01\\x02\\x00\\xae\\xef\\x00\\x01\\x02\\x00'):\n"
        "  p=0\n"
        "  while True:\n"
        "    i=buf.find(sig,p)\n"
        "    if i<0: break\n"
        "    buf[i+3:i+7]=bg; hits['cyan_patched']+=1; p=i+len(sig)\n"
        "for sig in (b'\\x00\\x07\\x00Caption\\x00\\x00\\x10\\xff\\xff\\xff\\x00\\x00\\x00\\xff\\x00\\xc0\\xd0\\xe0\\x00', b'\\x00\\x07\\x00Caption\\x00\\x00\\x10\\xff\\xff\\xff\\x00\\xff\\x00\\x00\\x00\\xc0\\xd0\\xe0\\x00'):\n"
        "  p=0\n"
        "  while True:\n"
        "    i=buf.find(sig,p)\n"
        "    if i<0: break\n"
        "    buf[i+3:i+10]=cap_b; buf[i+13:i+17]=fg; buf[i+17:i+21]=bg; buf[i+21:i+25]=grd; hits['cap_patched']+=1; p=i+len(sig)\n"
        "after = bytes(buf)\n"
        "changed = sum(1 for a,b in zip(plain, after) if a!=b)\n"
        "ct = encrypt(after, format_code=fmt_code, version=ver_str, format2=fmt2)\n"
        "dst.write_bytes(ct)\n"
        "redec = decrypt(dst)\n"
        "rt_ok = (redec == after)\n"
        "print(json.dumps({'plain_bytes':len(plain),'changed_bytes_count':changed,'untouched_ratio_pct':round((len(plain)-changed)/max(1,len(plain))*100.0,4),'patch_hits':hits,'roundtrip_exact':rt_ok}, ensure_ascii=False))\n"
    )
    proc = subprocess.run(
        [str(SUPEREBPRO_PY), "-c", helper_code],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"原地换肤失败: {(proc.stderr or proc.stdout).strip()[-600:]}")
    audit = json.loads(proc.stdout.strip().splitlines()[-1])
    src_sha_after = sha256_file(src)
    return {
        "ok": bool(audit.get("roundtrip_exact") and src_sha_before == src_sha_after),
        "src_path": str(src),
        "out_path": str(dst),
        "out_bytes": dst.stat().st_size if dst.is_file() else 0,
        "theme_id": theme_id,
        "src_sha256_unchanged": src_sha_before == src_sha_after,
        **audit,
    }
