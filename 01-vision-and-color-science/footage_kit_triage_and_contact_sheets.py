"""
NeverRender Labs // Client-Agnostic Footage Kit Triage & Contact Sheet Utility

Capabilities:
1. Optional extraction from a source archive when the target folder is missing
   or incomplete, skipping macOS AppleDouble (._*) and __MACOSX entries.
2. Recursive removal of macOS ._ resource fork files and __MACOSX directories
   so NLE media pools never register offline ghost clips.
3. Parallel ffprobe metadata extraction (resolution, FPS, duration, codec,
   chroma/bit depth, color tags, audio streams) plus empirical luma and
   saturation telemetry to distinguish flat Log plates from Rec.709 footage.
4. Pure-Python embedded JPEG preview carving from Sony .ARW RAW stills with
   EXIF orientation handling.
5. High-legibility labeled studio contact sheets (15% / 50% / 85% video frames
   and still grids), individual mid-frame plates, JSON telemetry, and a
   Markdown shot manifest.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime
import io
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

VIDEO_EXTS = {".mp4", ".mov", ".mxf"}
RAW_STILL_EXTS = {".arw", ".dng"}
STD_STILL_EXTS = {".jpg", ".jpeg", ".png"}
ALL_MEDIA_EXTS = VIDEO_EXTS | RAW_STILL_EXTS | STD_STILL_EXTS


def natural_sort_key(text: str) -> list[Any]:
    return [int(tok) if tok.isdigit() else tok.lower() for tok in re.split(r"(\d+)", text)]


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return slug or "root"


def is_junk_path(path: Path) -> bool:
    return path.name.startswith("._") or "__MACOSX" in path.parts


def count_real_media(root: Path) -> int:
    if not root.exists():
        return 0
    total = 0
    for item in root.rglob("*"):
        if item.is_file() and not is_junk_path(item) and item.suffix.lower() in ALL_MEDIA_EXTS:
            total += 1
    return total


def find_fallback_zip(target_dir: Path, explicit_zip: Path | None) -> Path | None:
    candidates: list[Path] = []
    if explicit_zip is not None:
        candidates.append(explicit_zip)
    candidates.append(target_dir.with_suffix(".zip"))
    if target_dir.parent.exists():
        for z in sorted(target_dir.parent.glob("*.zip")):
            candidates.append(z)
    for cand in candidates:
        if cand and cand.is_file():
            return cand
    return None


def ensure_extracted_and_sanitized(
    target_dir: Path,
    fallback_zip: Path | None,
    expected_count: int,
) -> dict[str, Any]:
    existing_count = count_real_media(target_dir)
    extracted_files = 0
    used_zip: str | None = None

    if not target_dir.exists() or existing_count < expected_count:
        zip_path = find_fallback_zip(target_dir, fallback_zip)
        if zip_path is None:
            if not target_dir.exists() or existing_count == 0:
                raise FileNotFoundError(
                    f"Target directory has {existing_count} media files and no fallback zip was found."
                )
        else:
            used_zip = str(zip_path)
            target_dir.mkdir(parents=True, exist_ok=True)
            print(f"[*] Extracting real media from {zip_path.name} into {target_dir}...")
            with zipfile.ZipFile(zip_path, "r") as zf:
                members = [
                    m for m in zf.infolist()
                    if not m.is_dir()
                    and not Path(m.filename).name.startswith("._")
                    and "__MACOSX" not in Path(m.filename).parts
                ]
                for info in members:
                    rel_parts = [p for p in Path(info.filename).parts if p not in ("", ".", "..")]
                    dest_path = target_dir.joinpath(*rel_parts)
                    if dest_path.exists() and dest_path.stat().st_size == info.file_size:
                        continue
                    dest_path.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(info, "r") as src, open(dest_path, "wb") as dst:
                        shutil.copyfileobj(src, dst, length=1024 * 1024)
                    extracted_files += 1

    junk_files_removed = 0
    junk_dirs_removed = 0
    if target_dir.exists():
        macosx_dirs = [p for p in target_dir.rglob("__MACOSX") if p.is_dir()]
        for d in sorted(macosx_dirs, key=lambda x: len(x.parts), reverse=True):
            if d.exists():
                shutil.rmtree(d, ignore_errors=True)
                junk_dirs_removed += 1

        for item in list(target_dir.rglob("._*")):
            if item.is_file():
                try:
                    item.unlink()
                    junk_files_removed += 1
                except OSError:
                    pass

    final_count = count_real_media(target_dir)
    return {
        "existing_count_before": existing_count,
        "extracted_files": extracted_files,
        "used_zip": used_zip,
        "junk_files_removed": junk_files_removed,
        "junk_dirs_removed": junk_dirs_removed,
        "final_real_media_count": final_count,
    }


def parse_fraction(frac: str | None) -> float:
    if not frac or frac in ("0/0", "N/A"):
        return 0.0
    if "/" in frac:
        num_s, den_s = frac.split("/", 1)
        try:
            den = float(den_s)
            return round(float(num_s) / den, 2) if den else 0.0
        except ValueError:
            return 0.0
    try:
        return round(float(frac), 2)
    except ValueError:
        return 0.0


def extract_rotation(v_stream: dict[str, Any]) -> int:
    tags = v_stream.get("tags") or {}
    if "rotate" in tags:
        try:
            return int(float(tags["rotate"])) % 360
        except ValueError:
            pass
    for sd in v_stream.get("side_data_list") or []:
        if "rotation" in sd:
            try:
                return int(float(sd["rotation"])) % 360
            except ValueError:
                pass
    return 0


def compute_image_color_stats(img: Image.Image) -> dict[str, Any]:
    rgb = np.asarray(img.convert("RGB"), dtype=np.float32)
    luma = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
    p5 = float(np.percentile(luma, 5))
    p50 = float(np.percentile(luma, 50))
    p95 = float(np.percentile(luma, 95))
    spread = p95 - p5

    hsv = np.asarray(img.convert("HSV"), dtype=np.float32)
    mean_sat_pct = float(np.mean(hsv[:, :, 1]) / 255.0 * 100.0)
    return {
        "p5_luma": round(p5, 1),
        "p50_luma": round(p50, 1),
        "p95_luma": round(p95, 1),
        "dynamic_spread": round(spread, 1),
        "mean_sat_pct": round(mean_sat_pct, 1),
    }


def classify_color_profile(color_transfer: str, stats: dict[str, Any]) -> str:
    ct = (color_transfer or "").lower()
    if any(tok in ct for tok in ("log", "arib-std-b67", "smpte2084", "hlg", "pq")):
        return f"HDR/Log ({color_transfer})"
    spread = stats.get("dynamic_spread", 200.0)
    p5 = stats.get("p5_luma", 0.0)
    p95 = stats.get("p95_luma", 255.0)
    sat = stats.get("mean_sat_pct", 50.0)
    if spread < 135.0 and sat < 24.0:
        return "Likely Flat/Log"
    if p5 > 28.0 and p95 < 215.0 and sat < 28.0:
        return "Likely Flat/Log"
    return "Rec.709 / Graded"


def run_ffmpeg_frame(video_path: Path, timestamp: float, out_path: Path, scale_w: int, quality: int = 3) -> bool:
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-ss",
        f"{max(0.0, timestamp):.3f}",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        "-vf",
        f"scale={scale_w}:-2",
        "-q:v",
        str(quality),
        str(out_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode == 0 and out_path.exists() and out_path.stat().st_size > 0:
        return True
    fallback_cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        "-vf",
        f"scale={scale_w}:-2",
        "-q:v",
        str(quality),
        str(out_path),
    ]
    res2 = subprocess.run(fallback_cmd, capture_output=True, text=True)
    return res2.returncode == 0 and out_path.exists() and out_path.stat().st_size > 0


def probe_and_extract_video(
    video_path: Path,
    group_name: str,
    thumbs_dir: Path,
    frames_dir: Path,
) -> dict[str, Any]:
    cmd = [
        "ffprobe",
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(video_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        return {
            "group": group_name,
            "filename": video_path.name,
            "path": str(video_path),
            "error": res.stderr.strip() or "ffprobe failed",
        }

    meta = json.loads(res.stdout)
    streams = meta.get("streams", [])
    fmt = meta.get("format", {})

    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    if not v_stream:
        return {
            "group": group_name,
            "filename": video_path.name,
            "path": str(video_path),
            "error": "No video stream found",
        }

    width = int(v_stream.get("width") or 0)
    height = int(v_stream.get("height") or 0)
    rotation = extract_rotation(v_stream)
    disp_w, disp_h = (height, width) if rotation in (90, 270) else (width, height)

    fps = parse_fraction(v_stream.get("r_frame_rate")) or parse_fraction(v_stream.get("avg_frame_rate"))
    duration = 0.0
    for dur_src in (fmt.get("duration"), v_stream.get("duration")):
        if dur_src:
            try:
                duration = round(float(dur_src), 2)
                break
            except ValueError:
                pass

    codec = str(v_stream.get("codec_name") or "unknown")
    profile = str(v_stream.get("profile") or "")
    pix_fmt = str(v_stream.get("pix_fmt") or "unknown")
    color_space = str(v_stream.get("color_space") or "unspecified")
    color_transfer = str(v_stream.get("color_transfer") or "unspecified")
    color_primaries = str(v_stream.get("color_primaries") or "unspecified")
    color_range = str(v_stream.get("color_range") or "unspecified")
    bitrate_mbps = round(float(fmt.get("bit_rate") or 0) / 1_000_000.0, 1)

    if a_stream:
        a_codec = a_stream.get("codec_name", "audio")
        a_ch = a_stream.get("channels", "?")
        a_sr = a_stream.get("sample_rate", "?")
        audio_summary = f"{a_codec} {a_ch}ch {a_sr}Hz"
    else:
        audio_summary = "None"

    stem_key = f"{slugify(group_name)}_{video_path.stem}"
    t_marks = [
        ("15", round(duration * 0.15, 3)),
        ("50", round(duration * 0.50, 3)),
        ("85", round(duration * 0.85, 3)),
    ]

    thumb_paths: dict[str, str] = {}
    for pct, ts in t_marks:
        tp = thumbs_dir / f"{stem_key}_{pct}.jpg"
        ok = run_ffmpeg_frame(video_path, ts, tp, scale_w=640, quality=3)
        if ok:
            thumb_paths[pct] = str(tp)

    mid_frame_path = frames_dir / f"{video_path.stem}_mid.jpg"
    mid_ok = run_ffmpeg_frame(video_path, round(duration * 0.50, 3), mid_frame_path, scale_w=1280, quality=2)

    color_stats: dict[str, Any] = {}
    if "50" in thumb_paths:
        with Image.open(thumb_paths["50"]) as im:
            color_stats = compute_image_color_stats(im)

    color_flag = classify_color_profile(color_transfer, color_stats)
    size_mb = round(video_path.stat().st_size / (1024 * 1024), 2)

    return {
        "group": group_name,
        "filename": video_path.name,
        "path": str(video_path),
        "size_mb": size_mb,
        "width": width,
        "height": height,
        "rotation": rotation,
        "display_resolution": f"{disp_w}x{disp_h}",
        "orientation": "Vertical" if disp_h > disp_w else "Horizontal",
        "fps": fps,
        "duration_sec": duration,
        "codec": codec,
        "profile": profile,
        "pix_fmt": pix_fmt,
        "bitrate_mbps": bitrate_mbps,
        "color_space": color_space,
        "color_transfer": color_transfer,
        "color_primaries": color_primaries,
        "color_range": color_range,
        "audio": audio_summary,
        "color_stats": color_stats,
        "color_profile_flag": color_flag,
        "thumbs": thumb_paths,
        "mid_frame_path": str(mid_frame_path) if mid_ok else None,
    }


def apply_exif_orientation_code(img: Image.Image, orientation: int | None) -> Image.Image:
    if orientation == 3:
        return img.transpose(Image.Transpose.ROTATE_180)
    if orientation == 6:
        return img.transpose(Image.Transpose.ROTATE_270)
    if orientation == 8:
        return img.transpose(Image.Transpose.ROTATE_90)
    return img


def extract_raw_still_preview(still_path: Path, group_name: str, arw_out_dir: Path) -> dict[str, Any]:
    size_mb = round(still_path.stat().st_size / (1024 * 1024), 2)
    root_orientation: int | None = None
    try:
        with Image.open(still_path) as raw_tif:
            exif = raw_tif.getexif()
            if exif and 274 in exif:
                root_orientation = int(exif[274])
    except Exception:
        root_orientation = None

    raw_bytes = still_path.read_bytes()
    pos = 0
    best_img: Image.Image | None = None
    best_pixels = -1
    best_had_exif_orient = False

    while True:
        idx = raw_bytes.find(b"\xff\xd8\xff", pos)
        if idx == -1:
            break
        try:
            cand = Image.open(io.BytesIO(raw_bytes[idx:]))
            cand.load()
            px = cand.size[0] * cand.size[1]
            if px > best_pixels:
                cand_exif = cand.getexif()
                best_had_exif_orient = bool(cand_exif and 274 in cand_exif)
                best_img = cand.copy()
                best_pixels = px
        except Exception:
            pass
        pos = idx + 3

    if best_img is None:
        return {
            "group": group_name,
            "filename": still_path.name,
            "path": str(still_path),
            "size_mb": size_mb,
            "error": "No embedded JPEG preview found",
        }

    if best_had_exif_orient:
        best_img = ImageOps.exif_transpose(best_img)
    elif root_orientation is not None:
        best_img = apply_exif_orientation_code(best_img, root_orientation)

    best_img = best_img.convert("RGB")
    out_jpg = arw_out_dir / f"{still_path.stem}.jpg"
    best_img.save(out_jpg, "JPEG", quality=92)
    stats = compute_image_color_stats(best_img)

    return {
        "group": group_name,
        "filename": still_path.name,
        "path": str(still_path),
        "size_mb": size_mb,
        "preview_path": str(out_jpg),
        "preview_resolution": f"{best_img.size[0]}x{best_img.size[1]}",
        "orientation": "Vertical" if best_img.size[1] > best_img.size[0] else "Horizontal",
        "root_exif_orientation": root_orientation,
        "color_stats": stats,
    }


def load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        r"C:\Windows\Fonts\consola.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\segoeui.ttf",
    ]
    for fp in candidates:
        if os.path.exists(fp):
            try:
                return ImageFont.truetype(fp, size)
            except OSError:
                pass
    return ImageFont.load_default()


def fit_image_into_box(img: Image.Image, box_w: int, box_h: int, bg_color: tuple[int, int, int]) -> Image.Image:
    canvas = Image.new("RGB", (box_w, box_h), bg_color)
    copy_img = img.copy()
    copy_img.thumbnail((box_w, box_h), Image.Resampling.LANCZOS)
    ox = (box_w - copy_img.width) // 2
    oy = (box_h - copy_img.height) // 2
    canvas.paste(copy_img, (ox, oy))
    return canvas


def render_video_contact_sheets(
    group_name: str,
    records: list[dict[str, Any]],
    sheets_dir: Path,
    max_per_sheet: int = 11,
) -> list[str]:
    valid_records = [r for r in records if not r.get("error")]
    if not valid_records:
        return []

    font_title = load_font(22)
    font_row = load_font(15)
    font_badge = load_font(13)

    bg_canvas = (20, 23, 26)
    bg_header = (32, 37, 43)
    bg_tile = (12, 14, 16)
    fg_text = (247, 245, 242)
    fg_accent = (179, 90, 94)

    pad = 16
    col_gap = 10
    tile_w = 480
    sheet_w = pad * 2 + tile_w * 3 + col_gap * 2
    header_h = 54
    bar_h = 34
    row_gap = 14

    output_sheets: list[str] = []
    chunks = [valid_records[i : i + max_per_sheet] for i in range(0, len(valid_records), max_per_sheet)]

    for sheet_idx, chunk in enumerate(chunks, start=1):
        row_heights: list[int] = []
        for rec in chunk:
            if rec.get("orientation") == "Vertical":
                row_heights.append(360)
            else:
                row_heights.append(270)

        total_h = header_h + pad + sum(bar_h + rh + row_gap for rh in row_heights) + pad
        sheet = Image.new("RGB", (sheet_w, total_h), bg_canvas)
        draw = ImageDraw.Draw(sheet)

        draw.rectangle([(0, 0), (sheet_w, header_h)], fill=bg_header)
        title_txt = (
            f"STUDIO TRIAGE SHEET // {group_name.upper()} "
            f"(Part {sheet_idx}/{len(chunks)} | {len(chunk)} clips)"
        )
        draw.text((pad, 14), title_txt, fill=fg_text, font=font_title)

        y_cursor = header_h + pad
        for rec, tile_h in zip(chunk, row_heights):
            draw.rectangle([(pad, y_cursor), (sheet_w - pad, y_cursor + bar_h)], fill=bg_header)
            cs = rec.get("color_stats") or {}
            luma_str = f"Luma p5-p95: {cs.get('p5_luma', '?')}-{cs.get('p95_luma', '?')} | Sat: {cs.get('mean_sat_pct', '?')}%"
            label = (
                f"{rec['filename']} | {rec['display_resolution']} | {rec['fps']}fps | "
                f"{rec['duration_sec']}s | {rec['pix_fmt']} | {rec['color_profile_flag']} | "
                f"Aud: {rec['audio']} | {luma_str}"
            )
            draw.text((pad + 8, y_cursor + 8), label, fill=fg_text, font=font_row)
            y_cursor += bar_h

            thumbs = rec.get("thumbs") or {}
            for col_idx, pct in enumerate(("15", "50", "85")):
                tx = pad + col_idx * (tile_w + col_gap)
                tp = thumbs.get(pct)
                if tp and os.path.exists(tp):
                    with Image.open(tp) as raw_t:
                        fitted = fit_image_into_box(raw_t, tile_w, tile_h, bg_tile)
                    sheet.paste(fitted, (tx, y_cursor))
                else:
                    draw.rectangle([(tx, y_cursor), (tx + tile_w, y_cursor + tile_h)], fill=bg_tile)
                    draw.text((tx + 16, y_cursor + 16), "FRAME MISSING", fill=fg_accent, font=font_row)

                badge_txt = f"{pct}%"
                draw.rectangle([(tx + 6, y_cursor + 6), (tx + 54, y_cursor + 26)], fill=(12, 14, 16))
                draw.text((tx + 12, y_cursor + 9), badge_txt, fill=fg_text, font=font_badge)

            y_cursor += tile_h + row_gap

        out_file = sheets_dir / f"contact_sheet_{slugify(group_name)}_{sheet_idx:02d}.jpg"
        sheet.save(out_file, "JPEG", quality=90)
        output_sheets.append(str(out_file))

    return output_sheets


def render_stills_contact_sheet(
    group_name: str,
    stills: list[dict[str, Any]],
    sheets_dir: Path,
) -> list[str]:
    valid = [s for s in stills if s.get("preview_path") and os.path.exists(s["preview_path"])]
    if not valid:
        return []

    font_title = load_font(22)
    font_label = load_font(15)

    bg_canvas = (20, 23, 26)
    bg_header = (32, 37, 43)
    bg_tile = (12, 14, 16)
    fg_text = (247, 245, 242)

    cols = 3 if len(valid) >= 3 else max(1, len(valid))
    rows = (len(valid) + cols - 1) // cols
    pad = 16
    gap = 14
    cell_w = 500
    cell_h = 360
    bar_h = 32
    header_h = 54

    sheet_w = pad * 2 + cols * cell_w + (cols - 1) * gap
    sheet_h = header_h + pad + rows * (bar_h + cell_h + gap) + pad

    sheet = Image.new("RGB", (sheet_w, sheet_h), bg_canvas)
    draw = ImageDraw.Draw(sheet)
    draw.rectangle([(0, 0), (sheet_w, header_h)], fill=bg_header)
    draw.text(
        (pad, 14),
        f"STUDIO TRIAGE SHEET // {group_name.upper()} ({len(valid)} RAW stills)",
        fill=fg_text,
        font=font_title,
    )

    for idx, st in enumerate(valid):
        r = idx // cols
        c = idx % cols
        x = pad + c * (cell_w + gap)
        y = header_h + pad + r * (bar_h + cell_h + gap)

        draw.rectangle([(x, y), (x + cell_w, y + bar_h)], fill=bg_header)
        cs = st.get("color_stats") or {}
        lbl = f"{st['filename']} | {st['preview_resolution']} | {st['size_mb']} MB | Sat {cs.get('mean_sat_pct', '?')}%"
        draw.text((x + 8, y + 7), lbl, fill=fg_text, font=font_label)

        with Image.open(st["preview_path"]) as pim:
            fitted = fit_image_into_box(pim, cell_w, cell_h, bg_tile)
        sheet.paste(fitted, (x, y + bar_h))

    out_file = sheets_dir / f"contact_sheet_{slugify(group_name)}_01.jpg"
    sheet.save(out_file, "JPEG", quality=92)
    return [str(out_file)]


def write_markdown_manifest(
    md_path: Path,
    sanitize_info: dict[str, Any],
    videos_by_group: dict[str, list[dict[str, Any]]],
    stills_by_group: dict[str, list[dict[str, Any]]],
    contact_sheets: list[str],
) -> None:
    all_videos = [v for grp in videos_by_group.values() for v in grp if not v.get("error")]
    all_stills = [s for grp in stills_by_group.values() for s in grp if not s.get("error")]
    total_dur = round(sum(v.get("duration_sec", 0.0) for v in all_videos), 2)
    total_gb = round(
        (sum(v.get("size_mb", 0.0) for v in all_videos) + sum(s.get("size_mb", 0.0) for s in all_stills)) / 1024.0,
        2,
    )

    fps_counts: dict[str, int] = {}
    pix_counts: dict[str, int] = {}
    color_counts: dict[str, int] = {}
    orient_counts: dict[str, int] = {}
    for v in all_videos:
        fk = f"{v['fps']}fps"
        fps_counts[fk] = fps_counts.get(fk, 0) + 1
        pk = v["pix_fmt"]
        pix_counts[pk] = pix_counts.get(pk, 0) + 1
        ck = v["color_profile_flag"]
        color_counts[ck] = color_counts.get(ck, 0) + 1
        ok = f"{v['orientation']} ({v['display_resolution']})"
        orient_counts[ok] = orient_counts.get(ok, 0) + 1

    lines: list[str] = [
        "# Footage Kit Triage & Telemetry Manifest",
        "",
        f"- **Generated:** {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"- **Total Real Media Assets:** `{sanitize_info['final_real_media_count']}` (`{len(all_videos)}` videos, `{len(all_stills)}` RAW stills)",
        f"- **Total Media Footprint:** `{total_gb} GB`",
        f"- **Total Video Runtime:** `{total_dur}s` (`{round(total_dur / 60.0, 2)} min`)",
        f"- **AppleDouble / Junk Removed:** `{sanitize_info['junk_files_removed']}` `._*` files, `{sanitize_info['junk_dirs_removed']}` `__MACOSX` folders",
        f"- **Extracted From Archive This Run:** `{sanitize_info['extracted_files']}` files",
        "",
        "## Camera & Color Telemetry Summary",
        "",
        f"- **Frame Rates:** {', '.join(f'`{k}`: {v}' for k, v in sorted(fps_counts.items()))}",
        f"- **Pixel Formats / Bit Depth:** {', '.join(f'`{k}`: {v}' for k, v in sorted(pix_counts.items()))}",
        f"- **Resolution & Orientation:** {', '.join(f'`{k}`: {v}' for k, v in sorted(orient_counts.items()))}",
        f"- **Empirical Color Profile:** {', '.join(f'`{k}`: {v}' for k, v in sorted(color_counts.items()))}",
        "",
        "## Generated Contact Sheets",
        "",
    ]
    for cs in contact_sheets:
        lines.append(f"- `{Path(cs).name}`")

    for group_name, vlist in videos_by_group.items():
        lines.extend([
            "",
            f"## Video Group: {group_name} ({len(vlist)} clips)",
            "",
            "| Filename | Res | Orient | FPS | Dur (s) | Size (MB) | Codec / PixFmt | Color Tags (CS / TR / PR) | Empirical Look | Luma p5-p95 | Sat % | Audio |",
            "| :--- | :--- | :--- | ---: | ---: | ---: | :--- | :--- | :--- | :--- | ---: | :--- |",
        ])
        for v in vlist:
            if v.get("error"):
                lines.append(f"| `{v['filename']}` | ERROR | | | | | {v['error']} | | | | | |")
                continue
            cs = v.get("color_stats") or {}
            ctags = f"{v['color_space']} / {v['color_transfer']} / {v['color_primaries']}"
            luma_rng = f"{cs.get('p5_luma', '?')}-{cs.get('p95_luma', '?')}"
            lines.append(
                f"| `{v['filename']}` | {v['display_resolution']} | {v['orientation']} | "
                f"{v['fps']} | {v['duration_sec']} | {v['size_mb']} | "
                f"`{v['codec']}` / `{v['pix_fmt']}` | `{ctags}` | {v['color_profile_flag']} | "
                f"{luma_rng} | {cs.get('mean_sat_pct', '?')} | {v['audio']} |"
            )

    for group_name, slist in stills_by_group.items():
        lines.extend([
            "",
            f"## Still Group: {group_name} ({len(slist)} RAW stills)",
            "",
            "| Filename | Preview Res | Orient | Size (MB) | Luma p5-p95 | Sat % | Preview File |",
            "| :--- | :--- | :--- | ---: | :--- | ---: | :--- |",
        ])
        for s in slist:
            if s.get("error"):
                lines.append(f"| `{s['filename']}` | ERROR | | {s['size_mb']} | | | {s['error']} |")
                continue
            cs = s.get("color_stats") or {}
            luma_rng = f"{cs.get('p5_luma', '?')}-{cs.get('p95_luma', '?')}"
            lines.append(
                f"| `{s['filename']}` | {s['preview_resolution']} | {s['orientation']} | "
                f"{s['size_mb']} | {luma_rng} | {cs.get('mean_sat_pct', '?')} | "
                f"`{Path(s['preview_path']).name}` |"
            )

    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Unpack, sanitize, probe, and build studio contact sheets for a media footage kit."
    )
    parser.add_argument("--target-dir", required=True, help="Directory holding extracted footage or extraction destination.")
    parser.add_argument("--fallback-zip", default=None, help="Optional source zip archive if target-dir is missing or incomplete.")
    parser.add_argument("--expected-count", type=int, default=1, help="Minimum expected real media file count before extracting fallback zip.")
    parser.add_argument("--output-dir", required=True, help="Directory where contact sheets, frames, and manifests will be saved.")
    parser.add_argument("--max-workers", type=int, default=8, help="Parallel worker count for ffprobe/ffmpeg.")
    args = parser.parse_args()

    target_dir = Path(args.target_dir)
    fallback_zip = Path(args.fallback_zip) if args.fallback_zip else None
    output_dir = Path(args.output_dir)

    sanitize_info = ensure_extracted_and_sanitized(target_dir, fallback_zip, args.expected_count)
    print(
        f"[OK] Media ready: {sanitize_info['final_real_media_count']} real assets "
        f"(extracted={sanitize_info['extracted_files']}, junk_files_removed={sanitize_info['junk_files_removed']})"
    )

    sheets_dir = output_dir / "contact_sheets"
    frames_dir = output_dir / "video_frames"
    thumbs_dir = output_dir / "_tmp_thumbs"
    arw_dir = output_dir / "arw_previews"
    for d in (sheets_dir, frames_dir, thumbs_dir, arw_dir):
        d.mkdir(parents=True, exist_ok=True)

    video_files_by_group: dict[str, list[Path]] = {}
    raw_stills_by_group: dict[str, list[Path]] = {}

    for item in target_dir.rglob("*"):
        if not item.is_file() or is_junk_path(item):
            continue
        ext = item.suffix.lower()
        grp = item.parent.name
        if ext in VIDEO_EXTS:
            video_files_by_group.setdefault(grp, []).append(item)
        elif ext in RAW_STILL_EXTS:
            raw_stills_by_group.setdefault(grp, []).append(item)

    for grp in video_files_by_group:
        video_files_by_group[grp].sort(key=lambda p: natural_sort_key(p.name))
    for grp in raw_stills_by_group:
        raw_stills_by_group[grp].sort(key=lambda p: natural_sort_key(p.name))

    videos_by_group: dict[str, list[dict[str, Any]]] = {g: [] for g in sorted(video_files_by_group.keys())}
    tasks: list[tuple[str, Path]] = []
    for grp in sorted(video_files_by_group.keys()):
        for vp in video_files_by_group[grp]:
            tasks.append((grp, vp))

    print(f"[*] Probing and extracting frames for {len(tasks)} video clips with {args.max_workers} workers...")
    video_results_map: dict[str, dict[str, Any]] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.max_workers) as pool:
        future_map = {
            pool.submit(probe_and_extract_video, vp, grp, thumbs_dir, frames_dir): (grp, vp)
            for grp, vp in tasks
        }
        for fut in concurrent.futures.as_completed(future_map):
            grp, vp = future_map[fut]
            video_results_map[str(vp)] = fut.result()

    for grp, vp in tasks:
        videos_by_group[grp].append(video_results_map[str(vp)])

    stills_by_group: dict[str, list[dict[str, Any]]] = {}
    total_stills = sum(len(v) for v in raw_stills_by_group.values())
    print(f"[*] Carving embedded JPEG previews from {total_stills} RAW stills...")
    for grp in sorted(raw_stills_by_group.keys()):
        stills_by_group[grp] = [
            extract_raw_still_preview(sp, grp, arw_dir) for sp in raw_stills_by_group[grp]
        ]

    contact_sheets: list[str] = []
    for grp, records in videos_by_group.items():
        contact_sheets.extend(render_video_contact_sheets(grp, records, sheets_dir, max_per_sheet=11))
    for grp, srecords in stills_by_group.items():
        contact_sheets.extend(render_stills_contact_sheet(grp, srecords, sheets_dir))

    shutil.rmtree(thumbs_dir, ignore_errors=True)

    telemetry_payload = {
        "generated_at": datetime.datetime.now().isoformat(),
        "sanitize_info": sanitize_info,
        "contact_sheets": contact_sheets,
        "videos_by_group": videos_by_group,
        "stills_by_group": stills_by_group,
    }
    json_path = output_dir / "manifest_telemetry.json"
    json_path.write_text(json.dumps(telemetry_payload, indent=2), encoding="utf-8")

    md_path = output_dir / "SHOT_MANIFEST.md"
    write_markdown_manifest(md_path, sanitize_info, videos_by_group, stills_by_group, contact_sheets)

    print(f"[OK] Contact sheets generated: {len(contact_sheets)}")
    for cs in contact_sheets:
        print(f"     -> {cs}")
    print(f"[OK] Manifest saved: {md_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
