#!/usr/bin/env python3
"""
NeverRender Labs // 01-Vision-and-Color-Science
Float32 Guided-Filter Night-Sky Debanding & 35mm Film-Grain Dither Rescue

Removes 8x8 / 16x16 JPEG DCT macroblocks and 8-bit shadow stair-stepping from
dark blue-hour/night skies (such as Creative Upsampler lossy JPEG exports)
while preserving 100% of foreground architecture, rooflines, and thin 1px
winter tree silhouettes via Kaiming He's O(N) edge-preserving Guided Filter
plus a dark-silhouette twig guard and organic monochromatic luma film grain.

Zero heavy binary dependencies: requires only numpy and Pillow.

Usage:
    python sky_deband_dither_rescue.py --input upscaled.jpg --output rescued_master.png
    python sky_deband_dither_rescue.py --input upscaled.jpg --output rescued.png --diag compare.png
"""

import argparse
import os
from collections import deque
import numpy as np
from PIL import Image, ImageDraw, ImageFilter


def box_filter(img: np.ndarray, radius: int) -> np.ndarray:
    """Exact O(N) 2D box mean filter using float64 cumulative sums with edge padding."""
    pad = np.pad(img, ((radius, radius), (radius, radius)), mode="edge")
    ch = np.cumsum(pad, axis=1, dtype=np.float64)
    ch = np.pad(ch, ((0, 0), (1, 0)), mode="constant")
    w_sum = ch[:, 2 * radius + 1 :] - ch[:, : -2 * radius - 1]
    cv = np.cumsum(w_sum, axis=0, dtype=np.float64)
    cv = np.pad(cv, ((1, 0), (0, 0)), mode="constant")
    area = float((2 * radius + 1) ** 2)
    return ((cv[2 * radius + 1 :, :] - cv[: -2 * radius - 1, :]) / area).astype(np.float32)


def guided_filter(guide: np.ndarray, src: np.ndarray, radius: int, eps: float) -> np.ndarray:
    """Kaiming He O(N) edge-preserving Guided Filter (halo-free)."""
    mean_i = box_filter(guide, radius)
    mean_p = box_filter(src, radius)
    corr_i = box_filter(guide * guide, radius)
    corr_ip = box_filter(guide * src, radius)
    var_i = np.maximum(corr_i - mean_i * mean_i, 0.0)
    cov_ip = corr_ip - mean_i * mean_p
    a = cov_ip / (var_i + eps)
    b = mean_p - a * mean_i
    return box_filter(a, radius) * guide + box_filter(b, radius)


def connected_top_mask(cand: np.ndarray) -> np.ndarray:
    """4-connected flood-fill seeded strictly along y=0 so foreground regions are never touched."""
    h, w = cand.shape
    ds = cand[::2, ::2]
    dh, dw = ds.shape
    visited = np.zeros((dh, dw), dtype=bool)
    queue = deque()
    for x in range(dw):
        if ds[0, x]:
            visited[0, x] = True
            queue.append((0, x))
    while queue:
        y, x = queue.popleft()
        if y > 0 and ds[y - 1, x] and not visited[y - 1, x]:
            visited[y - 1, x] = True
            queue.append((y - 1, x))
        if y + 1 < dh and ds[y + 1, x] and not visited[y + 1, x]:
            visited[y + 1, x] = True
            queue.append((y + 1, x))
        if x > 0 and ds[y, x - 1] and not visited[y, x - 1]:
            visited[y, x - 1] = True
            queue.append((y, x - 1))
        if x + 1 < dw and ds[y, x + 1] and not visited[y, x + 1]:
            visited[y, x + 1] = True
            queue.append((y, x + 1))
    up = np.repeat(np.repeat(visited, 2, axis=0), 2, axis=1)[:h, :w]
    return up & cand


def rescue_night_sky(
    arr: np.ndarray,
    sky_cutoff: float = 0.56,
    blue_minus_red_min: float = 18.0,
    grain_sigma: float = 0.95,
    twig_delta: float = 4.2,
    seed: int = 20261219,
) -> tuple[np.ndarray, dict]:
    """Deband and film-grain dither a dark night/blue-hour sky while byte-locking the foreground."""
    h, w, _ = arr.shape
    upper_h = int(h * sky_cutoff)
    upper = arr[:upper_h].copy()
    r, g, b = upper[:, :, 0], upper[:, :, 1], upper[:, :, 2]

    # Float32 BT.601 YCbCr
    y_ch = 0.299000 * r + 0.587000 * g + 0.114000 * b
    cb = -0.168736 * r - 0.331264 * g + 0.500000 * b + 128.0
    cr = 0.500000 * r - 0.418688 * g - 0.081312 * b + 128.0

    # Cool dark sky candidate connected strictly to the top border
    sky_cand = (
        (b - r >= blue_minus_red_min)
        & (b >= 18.0)
        & (b <= 115.0)
        & (r <= 42.0)
        & (g <= 78.0)
    )
    sky_core = connected_top_mask(sky_cand)

    # Edge-preserving two-pass Guided Filter on Y + chroma pass on Cb/Cr
    y_norm = y_ch / 255.0
    y_s = guided_filter(y_norm, y_ch, radius=16, eps=0.00050)
    y_s = guided_filter(y_norm, y_s, radius=24, eps=0.00035)
    cb_s = guided_filter(y_norm, cb, radius=24, eps=0.00120)
    cr_s = guided_filter(y_norm, cr, radius=24, eps=0.00120)

    cb0 = cb_s - 128.0
    cr0 = cr_s - 128.0
    r_s = y_s + 1.402000 * cr0
    g_s = y_s - 0.344136 * cb0 - 0.714136 * cr0
    b_s = y_s + 1.772000 * cb0
    upper_smooth = np.stack([r_s, g_s, b_s], axis=2)

    # Erode + feather sky border so rooflines & architectural rims remain untouched
    sky_pil = Image.fromarray((sky_core.astype(np.uint8) * 255))
    sky_eroded = sky_pil.filter(ImageFilter.MinFilter(5))
    sky_mask = np.array(sky_eroded.filter(ImageFilter.GaussianBlur(radius=3.5)), dtype=np.float32) / 255.0

    # Gradient + dark-silhouette twig guard protects 1px tree branches with zero haloing
    gx = np.abs(np.diff(y_ch, axis=1, prepend=y_ch[:, :1])) + np.abs(np.diff(y_ch, axis=1, append=y_ch[:, -1:]))
    gy = np.abs(np.diff(y_ch, axis=0, prepend=y_ch[:1, :])) + np.abs(np.diff(y_ch, axis=0, append=y_ch[-1:, :]))
    grad = np.hypot(gx, gy)
    edge_protect = np.clip(1.0 - (grad - 5.5) / 8.0, 0.0, 1.0)

    y_local = box_filter(y_ch, 16)
    twig_protect = np.clip((y_ch - (y_local - twig_delta)) / 2.2, 0.0, 1.0)

    final_mask = (sky_mask * edge_protect * twig_protect)[:, :, None]

    # Organic monochromatic 35mm film-grain dither strictly inside sky mask
    if grain_sigma > 0.0:
        rng = np.random.default_rng(seed)
        grain_raw = rng.normal(0.0, 1.0, size=(upper_h, w)).astype(np.float32)
        grain_im = Image.fromarray(np.clip(grain_raw * 32.0 + 128.0, 0, 255).astype(np.uint8))
        grain_soft = (np.array(grain_im.filter(ImageFilter.GaussianBlur(radius=0.65)), dtype=np.float32) - 128.0) / 32.0
        grain_soft = (grain_soft * (grain_sigma / max(float(grain_soft.std()), 1e-6)))[:, :, None]
    else:
        grain_soft = np.zeros((upper_h, w, 1), dtype=np.float32)

    upper_out = upper * (1.0 - final_mask) + (upper_smooth + grain_soft) * final_mask
    out = arr.copy()
    out[:upper_h] = np.clip(upper_out, 0, 255)

    lower_mae = float(np.abs(arr[upper_h:] - out[upper_h:]).mean())
    sky_coverage_pct = float(final_mask.mean() * 100.0)
    stats = {
        "resolution": f"{w}x{h}",
        "lower_foreground_mae": round(lower_mae, 4),
        "upper_sky_mask_coverage_pct": round(sky_coverage_pct, 2),
    }
    return out, stats


def save_gain_diagnostic(before: np.ndarray, after: np.ndarray, diag_path: str) -> None:
    """Save a 4-quadrant 6x / 4.5x exposure-boost forensic comparison PNG."""
    def crop_norm(a: np.ndarray, x0: float, y0: float, x1: float, y1: float) -> np.ndarray:
        hh, ww, _ = a.shape
        return a[int(hh * y0) : int(hh * y1), int(ww * x0) : int(ww * x1)]

    tile_w, tile_h = 680, 440
    canvas = Image.new("RGB", (tile_w * 2 + 30, tile_h * 2 + 90), (14, 18, 22))
    draw = ImageDraw.Draw(canvas)

    b1 = Image.fromarray(np.clip(crop_norm(before, 0.04, 0.02, 0.36, 0.30) * 6.0, 0, 255).astype(np.uint8)).resize((tile_w, tile_h), Image.LANCZOS)
    a1 = Image.fromarray(np.clip(crop_norm(after, 0.04, 0.02, 0.36, 0.30) * 6.0, 0, 255).astype(np.uint8)).resize((tile_w, tile_h), Image.LANCZOS)
    b2 = Image.fromarray(np.clip(crop_norm(before, 0.72, 0.14, 0.99, 0.42) * 4.5, 0, 255).astype(np.uint8)).resize((tile_w, tile_h), Image.LANCZOS)
    a2 = Image.fromarray(np.clip(crop_norm(after, 0.72, 0.14, 0.99, 0.42) * 4.5, 0, 255).astype(np.uint8)).resize((tile_w, tile_h), Image.LANCZOS)

    canvas.paste(b1, (10, 35))
    canvas.paste(a1, (tile_w + 20, 35))
    canvas.paste(b2, (10, tile_h + 75))
    canvas.paste(a2, (tile_w + 20, tile_h + 75))

    draw.text((14, 12), "BEFORE: Source Sky @ 6x Gain", fill=(255, 160, 120))
    draw.text((tile_w + 24, 12), "AFTER: Guided-Filter Deband + 35mm Film Grain @ 6x Gain", fill=(110, 255, 190))
    draw.text((14, tile_h + 52), "BEFORE: Upper-Right Silhouette & Roofline @ 4.5x Gain", fill=(255, 160, 120))
    draw.text((tile_w + 24, tile_h + 52), "AFTER: Fine Silhouettes Preserved + Smooth Sky @ 4.5x Gain", fill=(110, 255, 190))
    canvas.save(diag_path, format="PNG")


def main() -> None:
    parser = argparse.ArgumentParser(description="NRL Float32 Guided-Filter Night-Sky Debander & 35mm Film-Grain Dither Rescue")
    parser.add_argument("--input", required=True, help="Path to source image (JPEG/PNG)")
    parser.add_argument("--output", required=True, help="Path to lossless output PNG")
    parser.add_argument("--sky-cutoff", type=float, default=0.56, help="Normalized vertical cutoff below which pixels remain byte-locked (default: 0.56)")
    parser.add_argument("--blue-minus-red", type=float, default=18.0, help="Minimum B - R delta for cool night-sky detection (default: 18.0)")
    parser.add_argument("--grain", type=float, default=0.95, help="Monochromatic 35mm luma grain sigma in 0..255 space (default: 0.95)")
    parser.add_argument("--twig-delta", type=float, default=4.2, help="Local luma dip below background protected as dark twig silhouette (default: 4.2)")
    parser.add_argument("--seed", type=int, default=20261219, help="Deterministic RNG seed for film grain")
    parser.add_argument("--diag", default=None, help="Optional output path for 6x/4.5x forensic comparison PNG")
    args = parser.parse_args()

    im = Image.open(args.input).convert("RGB")
    arr = np.array(im, dtype=np.float32)
    out, stats = rescue_night_sky(
        arr,
        sky_cutoff=args.sky_cutoff,
        blue_minus_red_min=args.blue_minus_red,
        grain_sigma=args.grain,
        twig_delta=args.twig_delta,
        seed=args.seed,
    )
    out_u8 = np.rint(out).astype(np.uint8)
    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
    Image.fromarray(out_u8).save(args.output, format="PNG", compress_level=6)
    print(f"Saved: {args.output} ({os.path.getsize(args.output):,} bytes) | {stats}")

    if args.diag:
        os.makedirs(os.path.dirname(os.path.abspath(args.diag)), exist_ok=True)
        save_gain_diagnostic(arr, out, args.diag)
        print(f"Saved diagnostic: {args.diag}")


if __name__ == "__main__":
    main()
