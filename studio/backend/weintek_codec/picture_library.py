# -*- coding: utf-8 -*-
"""Clean-Room Section 6/7 内嵌原图库与 GUID:frame 检索提取器。

原理参考：Apache-2.0 许可公开文档（langsisi/ebpro_hmi_mcp）。
零依赖 superebpro-mcp-main；遇到非 BitmapPicture 的扩展状态安全跳过并记入 warnings。
"""
from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image

from .carchive import CArchiveError, Reader
from .window_slots import MAGIC_112233

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
JPEG_MAGIC = b"\xff\xd8\xff"
BMP_MAGIC = b"BM"
GIF_MAGIC = b"GIF8"


@dataclass
class RawImageEntry:
    guid: str
    raw_format: str
    width: int
    height: int
    png_bytes: bytes
    sha256: str
    raw_bytes_len: int = 0


@dataclass
class PictureStateRef:
    index: int
    img_guid: str
    width: int
    height: int


@dataclass
class PictureGroupEntry:
    guid: str
    name: str
    library_index: int
    states: list[PictureStateRef] = field(default_factory=list)


@dataclass
class PictureLibraryResult:
    raw_images: dict[str, RawImageEntry] = field(default_factory=dict)
    picture_groups: dict[str, PictureGroupEntry] = field(default_factory=dict)
    frame_lookup: dict[str, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def resolve_image(self, key: str) -> RawImageEntry | None:
        """支持 `group_guid:state_idx` 与纯 `img_guid` 两种键检索原图。"""
        if not key:
            return None
        k = str(key).strip().lower()
        if k in self.raw_images:
            return self.raw_images[k]
        img_guid = self.frame_lookup.get(k)
        if img_guid:
            return self.raw_images.get(img_guid)
        # 兼容无 frame 后缀时取第 0 帧
        if ":" not in k and f"{k}:0" in self.frame_lookup:
            return self.raw_images.get(self.frame_lookup[f"{k}:0"])
        return None


def _skip_sections_1_to_5(ar: Reader) -> None:
    aver = ar.archive_version
    if aver >= 0xDF:
        ar.read_u16()
    if aver >= 0xD8:
        ar.read_u32()
    if aver >= 0x7C:
        ar.read_u32()
        ar.read_u16()
        ar.read_u16()
    if aver >= 0x1C9:
        ar.read_u32()
    if aver >= 0x87:
        ar.read_u32()
    if aver >= 0x80:
        ar.read_u16()
        has_entry = ar.read_u32()
        if has_entry != 0:
            if has_entry > 256:
                raise CArchiveError(f"Section 2 条目数异常: {has_entry} (0x{ar.pos - 4:X})")
            for _ in range(has_entry):
                ar.read_u16()
                ar.read_u16()
                name_len = ar.read_u16()
                ar.read_bytes(name_len)
                ar.read_u32()
                ar.read_u16()
    ar.read_u16()
    if aver >= 0xDD:
        ar.read_u8()
    for _ in range(12):
        ar.read_u16()
    magic = ar.read_u32()
    if magic != MAGIC_112233:
        raise CArchiveError(f"Section 3 magic 异常: {magic}")
    for _ in range(10):
        ar.read_u16()
    ar.read_u32()
    ar.read_u16()
    if aver >= 0xBD:
        ar.read_byte_vec()
    # Section 5
    ar.read_u16()
    ar.read_u32()
    ar.read_u16()  # model_id
    for _ in range(6):
        ar.read_u16()
    for _ in range(12):
        ar.read_u32()
    for _ in range(12):
        ar.read_u16()
    ar.read_u16()
    ar.read_u32()
    for _ in range(20):
        ar.read_u16()
    ar.read_u16()
    ar.read_u32()
    ar.read_bytes(6)
    if (0x1A2 <= aver < 0x1AF) or (0x1B2 <= aver < 0x1C3) or (aver >= 0x1C4):
        ar.read_u8()
    ar.read_bytes(3)
    if aver >= 0x1B1:
        ar.read_u8()
        ar.read_byte_vec()
    ar.read_u8()
    if aver >= 0x16:
        ar.read_u8()
    ar.read_u32()


def _detect_format(data: bytes) -> str:
    if data.startswith(PNG_MAGIC):
        return "png"
    if data.startswith(BMP_MAGIC):
        return "bmp"
    if data.startswith(JPEG_MAGIC):
        return "jpeg"
    if data.startswith(GIF_MAGIC):
        return "gif"
    # 某些内嵌 PNG/BMP 之前可能有短前缀头
    for sig, name in ((PNG_MAGIC, "png_prefixed"), (JPEG_MAGIC, "jpeg_prefixed")):
        idx = data.find(sig, 0, min(64, len(data)))
        if idx > 0:
            return name
    return "unknown"


def _normalize_to_png(data: bytes) -> tuple[str, int, int, bytes] | None:
    fmt = _detect_format(data)
    payload = data
    if fmt == "png_prefixed":
        payload = data[data.find(PNG_MAGIC) :]
        fmt = "png"
    elif fmt == "jpeg_prefixed":
        payload = data[data.find(JPEG_MAGIC) :]
        fmt = "jpeg"

    try:
        with Image.open(io.BytesIO(payload)) as im:
            im.load()
            w, h = im.size
            if w <= 0 or h <= 0:
                return None
            if fmt == "png" and payload.startswith(PNG_MAGIC):
                return "png", w, h, payload
            out = io.BytesIO()
            mode = "RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB"
            im.convert(mode).save(out, format="PNG")
            return fmt, w, h, out.getvalue()
    except Exception:
        return None


def _read_wtk_poly_header(ar: Reader, id_to_type: dict[int, str]) -> str:
    tag = ar.read_u16()
    ar.read_u16()
    if tag == 0:
        return ""
    if tag == 1:
        n = ar.read_u16()
        tname = ar.read_bytes(n).decode("ascii")
        aid = ar.read_u16()
        id_to_type[aid] = tname
        return tname
    if tag not in id_to_type:
        raise CArchiveError(f"未知 wtk RTTI tag 0x{tag:04X} @0x{ar.pos - 4:X}")
    return id_to_type[tag]


def extract_picture_library(
    stream: bytes,
    archive_version: int,
) -> PictureLibraryResult:
    """从解压后的 .cmtp/.emtp 明文流提取 Section 6 原始位图与 Section 7 图组映射。"""
    result = PictureLibraryResult()
    if archive_version < 0x38:
        result.warnings.append(f"archive_version={archive_version} < 0x38，跳过 Section 6/7 图库")
        return result

    ar = Reader(stream, archive_version=archive_version)
    _skip_sections_1_to_5(ar)

    # Section 6: raw image store
    ar.read_u32()  # store_version
    img_count = ar.read_u32()
    for idx in range(img_count):
        present = ar.read_u8()
        if present == 0:
            continue
        guid_hex = ar.read_guid().hex().lower()
        blob = ar.read_byte_vec()
        if not blob:
            result.warnings.append(f"sec6[{idx}] guid={guid_hex[:8]} 空数据，已跳过")
            continue
        norm = _normalize_to_png(blob)
        if norm is None:
            head_l = blob.lstrip()[:64].lower()
            if (head_l.startswith(b"<?xml") or head_l.startswith(b"<svg")) and b"<svg" in blob[:512].lower():
                low_all = blob.lower()
                if not any(bad in low_all for bad in (b"<script", b"<foreignobject", b"javascript:", b"vbscript:")):
                    import re as _re
                    txt = blob.decode("utf-8", errors="ignore")
                    mvb = _re.search(r'viewBox\s*=\s*["\']\s*[-\d.]+\s+[-\d.]+\s+([\d.]+)\s+([\d.]+)', txt, _re.IGNORECASE)
                    if mvb:
                        sw, sh = int(round(float(mvb.group(1)))), int(round(float(mvb.group(2))))
                    else:
                        mw = _re.search(r'\bwidth\s*=\s*["\']([\d.]+)', txt, _re.IGNORECASE)
                        mh = _re.search(r'\bheight\s*=\s*["\']([\d.]+)', txt, _re.IGNORECASE)
                        sw = int(round(float(mw.group(1)))) if mw else 64
                        sh = int(round(float(mh.group(1)))) if mh else 64
                    norm = ("svg", max(1, sw), max(1, sh), blob)
        if norm is None:
            result.warnings.append(
                f"sec6[{idx}] guid={guid_hex[:8]} 非可解码位图 (len={len(blob)}, head={blob[:8].hex()})"
            )
            continue
        raw_fmt, w, h, png_bytes = norm
        result.raw_images[guid_hex] = RawImageEntry(
            guid=guid_hex,
            raw_format=raw_fmt,
            width=w,
            height=h,
            png_bytes=png_bytes,
            sha256=hashlib.sha256(png_bytes).hexdigest(),
            raw_bytes_len=len(blob),
        )

    # Section 7: two picture group libraries
    id_to_type: dict[int, str] = {}
    for lib_idx in range(2):
        try:
            lib_ver = ar.read_u16()
            ar.read_u16()
            ar.read_std_wstring()
            group_count = ar.read_u32()
            for g_idx in range(group_count):
                _read_wtk_poly_header(ar, id_to_type)
                g_name = ar.read_std_wstring()
                state_count = ar.read_u32()
                states: list[PictureStateRef] = []
                abort_lib = False
                for s_idx in range(state_count):
                    stype = _read_wtk_poly_header(ar, id_to_type)
                    if stype == "class BitmapPicture":
                        ar.read_u16()
                        img_guid = ar.read_guid().hex().lower()
                        ar.read_u32()
                        sw = ar.read_u32()
                        sh = ar.read_u32()
                        states.append(PictureStateRef(index=s_idx, img_guid=img_guid, width=sw, height=sh))
                    else:
                        result.warnings.append(
                            f"sec7[{lib_idx}] group={g_name!r} state={s_idx} 遇非位图类型 {stype!r}，安全中止该图组库解析"
                        )
                        abort_lib = True
                        break
                if abort_lib:
                    break
                g_guid = ar.read_guid().hex().lower()
                result.picture_groups[g_guid] = PictureGroupEntry(
                    guid=g_guid,
                    name=g_name,
                    library_index=lib_idx,
                    states=states,
                )
                for st in states:
                    result.frame_lookup[f"{g_guid}:{st.index}"] = st.img_guid
            else:
                if lib_ver >= 4:
                    ar.read_std_wstring()
                ar.read_u16()
                bank_cnt = ar.read_u32()
                for _ in range(bank_cnt):
                    if ar.read_u8() != 0:
                        ar.read_std_wstring()
                        ar.read_std_wstring()
                continue
            break
        except CArchiveError as exc:
            result.warnings.append(f"sec7[{lib_idx}] 解析提前结束: {exc}")
            break

    return result


def export_extracted_pngs(
    lib: PictureLibraryResult,
    out_dir: str | Path,
) -> dict[str, Any]:
    """将提取出的全部原始位图以 `<guid>.png` 落盘，并用 Pillow.verify() 自证完整性。"""
    dst = Path(out_dir)
    dst.mkdir(parents=True, exist_ok=True)
    written = 0
    verified = 0
    for guid_hex, entry in lib.raw_images.items():
        p = dst / f"{guid_hex}.png"
        p.write_bytes(entry.png_bytes)
        written += 1
        with Image.open(p) as im:
            im.verify()
        if entry.width > 0 and entry.height > 0:
            verified += 1
    return {
        "out_dir": str(dst),
        "raw_image_count": len(lib.raw_images),
        "group_count": len(lib.picture_groups),
        "frame_key_count": len(lib.frame_lookup),
        "written_pngs": written,
        "verified_pngs": verified,
        "warning_count": len(lib.warnings),
    }
