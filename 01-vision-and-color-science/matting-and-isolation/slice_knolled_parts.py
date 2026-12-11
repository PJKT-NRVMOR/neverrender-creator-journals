"""NeverRender Labs // Knolled Part-Sheet 4-Channel RGBA Sprite Slicer (v1.1).

Client-agnostic Python + NumPy + Pillow utility that slices isolated mechanical,
photographic, or generative hardware components off a neutral studio knolling sheet
into clean 4-channel RGBA transparent PNG sprites with zero background halo:
  - Estimates the local matte studio backdrop color vector from the crop's outer border.
  - Performs border-seeded flood-fill background segmentation using orthogonal hue
    projection so warm/cool matte studio shadows peel cleanly off brass, copper, and
    amber glass without eating metallic chrome highlights.
  - Optional enclosed-hole punching (`punch_holes`) clears trapped matte workbench paper
    inside spoked brass gears, wire loops, and hollow rail chutes.
  - Optional largest-component island pruning (`drop_islands`) removes stray corner flecks
    from tightly packed knolling grids.
  - Optional circular mask mode for dead-round rotating components (turntable platters,
    vinyl records, chrome ball bearings).
  - Outputs a checkerboard verification contact sheet and JSON manifest confirming true
    4-channel RGBA mode, exact dimensions, and alpha coverage for every extracted asset.
"""

import argparse
import json
import os
from collections import deque
import numpy as np
from PIL import Image, ImageDraw


def _keep_main_components(mask: np.ndarray, min_frac: float = 0.05) -> np.ndarray:
    h, w = mask.shape
    labels = np.zeros((h, w), dtype=np.int32)
    sizes = []
    cid = 0
    for y in range(h):
        for x in range(w):
            if mask[y, x] and labels[y, x] == 0:
                cid += 1
                q = deque([(y, x)])
                labels[y, x] = cid
                cnt = 0
                while q:
                    cy, cx = q.popleft()
                    cnt += 1
                    for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                        if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and labels[ny, nx] == 0:
                            labels[ny, nx] = cid
                            q.append((ny, nx))
                sizes.append((cid, cnt))
    if not sizes:
        return mask
    max_sz = max(s for _, s in sizes)
    keep_ids = {i for i, s in sizes if s >= max(12, int(max_sz * min_frac))}
    out = np.zeros_like(mask)
    for i in keep_ids:
        out |= (labels == i)
    return out


def slice_part_rgba(
    img: Image.Image,
    box: tuple,
    circular: bool = False,
    tol: float = 28.0,
    soft: float = 14.0,
    shrink_r: float = 1.5,
    inner_hole_r: float = 0.0,
    shadow_orth: float = 15.0,
    shadow_drop: float = 72.0,
    punch_holes: bool = False,
    hole_tol: float = 24.0,
    drop_islands: bool = True,
) -> Image.Image:
    crop = img.crop(box).convert("RGB")
    arr = np.array(crop, dtype=np.float32)
    h, w, _ = arr.shape

    if circular:
        yy, xx = np.mgrid[0:h, 0:w]
        cx, cy = (w - 1) * 0.5, (h - 1) * 0.5
        r_max = min(w, h) * 0.5 - shrink_r
        dist_c = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
        alpha = np.clip((r_max - dist_c) / 1.4 + 0.5, 0.0, 1.0)
        if inner_hole_r > 0.0:
            hole_a = np.clip((dist_c - inner_hole_r) / 1.2 + 0.5, 0.0, 1.0)
            alpha = np.minimum(alpha, hole_a)
        rgba = np.dstack([arr, alpha * 255.0]).astype(np.uint8)
        return Image.fromarray(rgba)

    # Estimate local matte studio sweep color from 3px border ring
    border = np.concatenate([
        arr[:3, :, :].reshape(-1, 3),
        arr[-3:, :, :].reshape(-1, 3),
        arr[:, :3, :].reshape(-1, 3),
        arr[:, -3:, :].reshape(-1, 3),
    ], axis=0)
    bg_rgb = np.median(border, axis=0)
    bg_luma = float(np.mean(bg_rgb))
    bg_unit = bg_rgb / (float(np.linalg.norm(bg_rgb)) + 1e-6)

    # Euclidean RGB distance + hue-preserving orthogonal distance from studio sweep
    diff = np.sqrt(np.mean((arr - bg_rgb[None, None, :]) ** 2, axis=2))
    proj = np.sum(arr * bg_unit[None, None, :], axis=2)
    orth = np.linalg.norm(arr - proj[:, :, None] * bg_unit[None, None, :], axis=2)
    luma = np.mean(arr, axis=2)
    chroma = np.max(arr, axis=2) - np.min(arr, axis=2)

    # Cast shadows on studio paper stay close to paper hue (low orth) and brighter than dark iron
    is_shadow_bg = (
        (orth < shadow_orth)
        & (luma > bg_luma - shadow_drop)
        & (luma < bg_luma + 42.0)
    )
    cand_bg = (diff < tol) | is_shadow_bg

    # Border-seeded BFS flood-fill so solid interior metallic highlights stay opaque
    visited = np.zeros((h, w), dtype=bool)
    q = deque()
    for x in range(w):
        for y in (0, h - 1):
            if cand_bg[y, x] and not visited[y, x]:
                visited[y, x] = True
                q.append((y, x))
    for y in range(h):
        for x in (0, w - 1):
            if cand_bg[y, x] and not visited[y, x]:
                visited[y, x] = True
                q.append((y, x))

    while q:
        cy, cx = q.popleft()
        for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
            if 0 <= ny < h and 0 <= nx < w and not visited[ny, nx] and cand_bg[ny, nx]:
                visited[ny, nx] = True
                q.append((ny, nx))

    fg_mask = ~visited

    # Optional enclosed-hole punch for gear spokes, wire loops, and hollow chutes
    if punch_holes:
        hole_bg = (
            (diff < hole_tol)
            & (orth < min(shadow_orth, 13.0))
            & (luma > bg_luma - 42.0)
            & (luma < bg_luma + 28.0)
        )
        fg_mask = fg_mask & (~hole_bg)

    if drop_islands:
        fg_mask = _keep_main_components(fg_mask, min_frac=0.05)

    fg = fg_mask.astype(np.float32)

    # Smooth 3x3 edge feathering right along the outer boundary to remove light-grey fringe
    pad = np.pad(fg, 1, mode="edge")
    nb_avg = (
        pad[:-2, :-2] + pad[:-2, 1:-1] + pad[:-2, 2:] +
        pad[1:-1, :-2] + pad[1:-1, 1:-1] + pad[1:-1, 2:] +
        pad[2:, :-2] + pad[2:, 1:-1] + pad[2:, 2:]
    ) / 9.0
    edge_mask = (fg > 0.5) & (nb_avg < 0.99)
    alpha = fg.copy()
    soft_alpha = np.clip((diff - (tol * 0.60)) / max(soft, 1.0), 0.0, 1.0)
    alpha[edge_mask] = np.minimum(
        nb_avg[edge_mask],
        np.maximum(soft_alpha[edge_mask], chroma[edge_mask] / 22.0),
    )
    alpha = np.clip(alpha, 0.0, 1.0)

    # Trim tight to non-empty alpha bounding box with 2px breathing margin
    ys, xs = np.where(alpha > 0.08)
    if len(ys) > 0:
        y0, y1 = max(0, int(ys.min()) - 2), min(h, int(ys.max()) + 3)
        x0, x1 = max(0, int(xs.min()) - 2), min(w, int(xs.max()) + 3)
        arr = arr[y0:y1, x0:x1]
        alpha = alpha[y0:y1, x0:x1]

    rgba = np.dstack([arr, alpha * 255.0]).astype(np.uint8)
    return Image.fromarray(rgba)


def build_contact_sheet(sprite_paths: list, out_path: str, cell: int = 190) -> None:
    cols = 4
    rows = (len(sprite_paths) + cols - 1) // cols
    W, H = cols * cell, rows * cell
    sheet = Image.new("RGBA", (W, H), (30, 34, 42, 255))
    draw = ImageDraw.Draw(sheet)

    sq = 12
    for y in range(0, H, sq):
        for x in range(0, W, sq):
            c = (52, 58, 68, 255) if ((x // sq + y // sq) % 2 == 0) else (36, 41, 49, 255)
            draw.rectangle([x, y, x + sq - 1, y + sq - 1], fill=c)

    for idx, (name, path) in enumerate(sprite_paths):
        r, c = divmod(idx, cols)
        x0, y0 = c * cell, r * cell
        sp = Image.open(path).convert("RGBA")
        scale = min((cell - 28) / max(sp.width, 1), (cell - 40) / max(sp.height, 1), 1.6)
        nw, nh = max(1, int(sp.width * scale)), max(1, int(sp.height * scale))
        sp_r = sp.resize((nw, nh), Image.Resampling.LANCZOS)
        px = x0 + (cell - nw) // 2
        py = y0 + (cell - 24 - nh) // 2 + 4
        sheet.alpha_composite(sp_r, (px, py))
        draw.rectangle([x0, y0, x0 + cell - 1, y0 + cell - 1], outline=(44, 229, 246, 180), width=1)
        draw.rectangle([x0 + 2, y0 + cell - 22, x0 + cell - 3, y0 + cell - 3], fill=(11, 34, 45, 220))
        draw.text((x0 + 8, y0 + cell - 18), f"{name} ({sp.width}x{sp.height})", fill=(244, 250, 252, 255))

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    sheet.convert("RGB").save(out_path, "PNG")


def main():
    p = argparse.ArgumentParser(description="NeverRender Labs v1.1 Knolled Part-Sheet 4-Channel RGBA Sprite Slicer")
    p.add_argument("--config", required=True, help="JSON list of sprite extraction specs")
    p.add_argument("--out-dir", required=True)
    p.add_argument("--contact-sheet", default="")
    args = p.parse_args()

    with open(args.config, "r", encoding="utf-8") as f:
        specs = json.load(f)

    os.makedirs(args.out_dir, exist_ok=True)
    cache = {}
    manifest = []
    sheet_items = []

    for spec in specs:
        src = spec["source"]
        if src not in cache:
            cache[src] = Image.open(src)
        sp = slice_part_rgba(
            cache[src],
            tuple(spec["box"]),
            circular=bool(spec.get("circular", False)),
            tol=float(spec.get("tol", 28.0)),
            soft=float(spec.get("soft", 14.0)),
            shrink_r=float(spec.get("shrink_r", 1.5)),
            inner_hole_r=float(spec.get("inner_hole_r", 0.0)),
            shadow_orth=float(spec.get("shadow_orth", 15.0)),
            shadow_drop=float(spec.get("shadow_drop", 72.0)),
            punch_holes=bool(spec.get("punch_holes", False)),
            hole_tol=float(spec.get("hole_tol", 24.0)),
            drop_islands=bool(spec.get("drop_islands", True)),
        )
        out_p = os.path.join(args.out_dir, f"{spec['name']}.png")
        sp.save(out_p, "PNG")
        a_arr = np.array(sp)[:, :, 3]
        manifest.append({
            "name": spec["name"],
            "path": out_p,
            "mode": sp.mode,
            "size": [sp.width, sp.height],
            "opaque_pct": round(float(np.mean(a_arr > 200)) * 100.0, 1),
            "transparent_pct": round(float(np.mean(a_arr < 15)) * 100.0, 1),
        })
        sheet_items.append((spec["name"], out_p))

    if args.contact_sheet:
        build_contact_sheet(sheet_items, args.contact_sheet)

    with open(os.path.join(args.out_dir, "sprites_manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
