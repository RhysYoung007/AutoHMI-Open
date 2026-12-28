# -*- coding: utf-8 -*-
"""P7-G5 离线视觉回归比对引擎（仅依赖 Pillow + numpy + hashlib，零外网、零新依赖）。"""
from __future__ import annotations

import hashlib
import shutil
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
BASELINE_DIR = Path(__file__).resolve().parent / "baselines" / "canvas"
DEFAULT_DIFF_OUT_DIR = ROOT / "experiments" / "out" / "p7g5_canvas_test"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _compute_block_ssim(gray_a: np.ndarray, gray_b: np.ndarray, block: int = 16) -> float:
    """计算灰度图分块均值 SSIM（纯 numpy 实现，不依赖 scikit-image）。"""
    h, w = gray_a.shape
    c1 = (0.01 * 255.0) ** 2
    c2 = (0.03 * 255.0) ** 2
    bh = max(1, h // block)
    bw = max(1, w // block)
    trimmed_h = bh * block
    trimmed_w = bw * block
    if trimmed_h == 0 or trimmed_w == 0:
        a = gray_a.ravel()
        b = gray_b.ravel()
        mu_a, mu_b = a.mean(), b.mean()
        var_a, var_b = a.var(), b.var()
        cov = ((a - mu_a) * (b - mu_b)).mean()
        num = (2 * mu_a * mu_b + c1) * (2 * cov + c2)
        den = (mu_a ** 2 + mu_b ** 2 + c1) * (var_a + var_b + c2)
        return float(num / den) if den != 0 else 1.0

    a_blocks = gray_a[:trimmed_h, :trimmed_w].reshape(bh, block, bw, block).transpose(0, 2, 1, 3).reshape(-1, block * block)
    b_blocks = gray_b[:trimmed_h, :trimmed_w].reshape(bh, block, bw, block).transpose(0, 2, 1, 3).reshape(-1, block * block)

    mu_a = a_blocks.mean(axis=1)
    mu_b = b_blocks.mean(axis=1)
    var_a = a_blocks.var(axis=1)
    var_b = b_blocks.var(axis=1)
    cov = ((a_blocks - mu_a[:, None]) * (b_blocks - mu_b[:, None])).mean(axis=1)

    num = (2.0 * mu_a * mu_b + c1) * (2.0 * cov + c2)
    den = (mu_a ** 2 + mu_b ** 2 + c1) * (var_a + var_b + c2)
    ssim_map = np.where(den != 0, num / den, 1.0)
    return float(ssim_map.mean())


def compare_with_baseline(
    actual_path: str | Path,
    baseline_name: str | None = None,
    *,
    baseline_dir: Path = BASELINE_DIR,
    diff_out_dir: Path = DEFAULT_DIFF_OUT_DIR,
    delta_threshold: int = 12,
    max_diff_ratio: float = 0.015,
    min_ssim: float = 0.985,
    create_if_missing: bool = True,
) -> dict[str, Any]:
    """与基线图执行 SHA256 秒过 + RGB 容差像素差异率 + 分块灰度 SSIM + 红色高亮差异图。"""
    actual = Path(actual_path).resolve()
    if not actual.is_file():
        raise FileNotFoundError(f"待比对截图不存在: {actual}")

    bname = baseline_name or actual.name
    baseline_dir = Path(baseline_dir)
    baseline_dir.mkdir(parents=True, exist_ok=True)
    diff_out_dir = Path(diff_out_dir)
    diff_out_dir.mkdir(parents=True, exist_ok=True)
    baseline = baseline_dir / bname

    if not baseline.exists():
        if not create_if_missing:
            raise FileNotFoundError(f"基线图不存在: {baseline}")
        shutil.copy2(actual, baseline)
        return {
            "name": bname,
            "baseline_path": str(baseline),
            "actual_path": str(actual),
            "baseline_created": True,
            "sha256_fast_path": True,
            "match": True,
            "diff_ratio": 0.0,
            "ssim": 1.0,
            "diff_pixels": 0,
            "total_pixels": 0,
            "diff_image_path": None,
        }

    # 1) SHA256 秒过
    sha_a = sha256_file(actual)
    sha_b = sha256_file(baseline)
    if sha_a == sha_b:
        return {
            "name": bname,
            "baseline_path": str(baseline),
            "actual_path": str(actual),
            "baseline_created": False,
            "sha256_fast_path": True,
            "match": True,
            "diff_ratio": 0.0,
            "ssim": 1.0,
            "diff_pixels": 0,
            "total_pixels": 0,
            "diff_image_path": None,
            "sha256": sha_a,
        }

    # 2) RGB 最大通道差（delta <= delta_threshold 视为抗锯齿容差）
    img_a = Image.open(actual).convert("RGB")
    img_b = Image.open(baseline).convert("RGB")
    if img_a.size != img_b.size:
        img_a = img_a.resize(img_b.size, Image.Resampling.BILINEAR)

    arr_a = np.asarray(img_a, dtype=np.int16)
    arr_b = np.asarray(img_b, dtype=np.int16)
    max_delta = np.abs(arr_a - arr_b).max(axis=2)
    mask = max_delta > delta_threshold
    diff_pixels = int(mask.sum())
    total_pixels = int(mask.size)
    diff_ratio = diff_pixels / float(total_pixels) if total_pixels else 0.0

    # 3) 灰度分块 SSIM
    gray_a = np.asarray(img_a.convert("L"), dtype=np.float64)
    gray_b = np.asarray(img_b.convert("L"), dtype=np.float64)
    ssim_val = _compute_block_ssim(gray_a, gray_b, block=16)

    match = bool(diff_ratio <= max_diff_ratio and ssim_val >= min_ssim)

    # 4) 红色高亮差异图
    diff_path: str | None = None
    if diff_pixels > 0:
        faded = (arr_a.astype(np.float32) * 0.45 + 140.0 * 0.55).clip(0, 255).astype(np.uint8)
        faded[mask] = np.array([239, 68, 68], dtype=np.uint8)
        out_diff = diff_out_dir / f"{actual.stem}_diff.png"
        Image.fromarray(faded, mode="RGB").save(out_diff)
        diff_path = str(out_diff)

    return {
        "name": bname,
        "baseline_path": str(baseline),
        "actual_path": str(actual),
        "baseline_created": False,
        "sha256_fast_path": False,
        "match": match,
        "diff_ratio": round(diff_ratio, 6),
        "ssim": round(ssim_val, 6),
        "diff_pixels": diff_pixels,
        "total_pixels": total_pixels,
        "diff_image_path": diff_path,
        "sha256_actual": sha_a,
        "sha256_baseline": sha_b,
    }


def compare_canvas_vs_sim(
    canvas_png: str | Path,
    sim_png: str | Path,
    out_diff_png: str | Path,
) -> dict[str, Any]:
    """P7-G6 双孪生视觉对拍：比较画布设计图与 cMT Viewer 模拟截图（输出 ssim、edge_corr 与并排差异图）。"""
    c_path = Path(canvas_png).resolve()
    s_path = Path(sim_png).resolve()
    out_path = Path(out_diff_png).resolve()
    if not c_path.is_file():
        raise FileNotFoundError(f"画布截图不存在: {c_path}")
    if not s_path.is_file():
        raise FileNotFoundError(f"模拟截图不存在: {s_path}")

    img_c = Image.open(c_path).convert("RGB")
    img_s = Image.open(s_path).convert("RGB")
    if img_s.size != img_c.size:
        img_s = img_s.resize(img_c.size, Image.Resampling.BILINEAR)

    gray_c = np.asarray(img_c.convert("L"), dtype=np.float64)
    gray_s = np.asarray(img_s.convert("L"), dtype=np.float64)
    ssim_val = _compute_block_ssim(gray_c, gray_s, block=16)

    # 简化 Sobel 梯度幅值相关系数（纯 numpy，零 OpenCV/scipy）
    gx_c = np.abs(np.diff(gray_c, axis=1, prepend=gray_c[:, :1]))
    gy_c = np.abs(np.diff(gray_c, axis=0, prepend=gray_c[:1, :]))
    edge_c = (gx_c + gy_c).ravel()
    gx_s = np.abs(np.diff(gray_s, axis=1, prepend=gray_s[:, :1]))
    gy_s = np.abs(np.diff(gray_s, axis=0, prepend=gray_s[:1, :]))
    edge_s = (gx_s + gy_s).ravel()
    std_c = float(edge_c.std())
    std_s = float(edge_s.std())
    if std_c < 1e-6 or std_s < 1e-6:
        edge_corr = 1.0 if std_c < 1e-6 and std_s < 1e-6 else 0.0
    else:
        edge_corr = float(np.corrcoef(edge_c, edge_s)[0, 1])

    arr_c = np.asarray(img_c, dtype=np.int16)
    arr_s = np.asarray(img_s, dtype=np.int16)
    mask = np.abs(arr_c - arr_s).max(axis=2) > 24
    diff_vis = (arr_s.astype(np.float32) * 0.5 + 120.0 * 0.5).clip(0, 255).astype(np.uint8)
    diff_vis[mask] = np.array([239, 68, 68], dtype=np.uint8)

    w, h = img_c.size
    side_by_side = Image.new("RGB", (w * 3, h), (15, 23, 42))
    side_by_side.paste(img_c, (0, 0))
    side_by_side.paste(img_s, (w, 0))
    side_by_side.paste(Image.fromarray(diff_vis, mode="RGB"), (w * 2, 0))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    side_by_side.save(out_path)

    return {
        "ssim": round(ssim_val, 6),
        "edge_corr": round(edge_corr, 6),
        "diff_ratio": round(float(mask.sum()) / float(mask.size or 1), 6),
        "out_diff_png": str(out_path),
        "size": [w, h],
    }
