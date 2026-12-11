"""NeverRender Labs // Stagecoach Wurlitzer Interactive Rube Goldberg Demo Compiler (v1.0).

Client-agnostic Python + Pillow asset bundler that packs two pixel-locked 16:9 cinema
plates (sealed base plate + cutaway mechanical plate) plus a directory of verified
4-channel RGBA PNG hardware sprites as compact inline base64 data URIs into a single
zero-CDN self-contained HTML5 application.

Supports:
  - In-place injection into an existing HTML template containing /*__NB3_ASSETS_INJECT__*/
    (preserving Antigravity ArtifactMetadata sidecars).
  - Standalone single-file HTML export for offline fullscreen Chrome demos and screen capture.
"""

import argparse
import base64
import io
import json
import os
from PIL import Image

MARKER = "/*__NB3_ASSETS_INJECT__*/"


def encode_plate_jpeg(path: str, size: tuple, quality: int = 84) -> str:
    img = Image.open(path).convert("RGB")
    if img.size != size:
        img = img.resize(size, Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality, optimize=True, progressive=True)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"


def encode_sprite_png(path: str) -> dict:
    img = Image.open(path).convert("RGBA")
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return {
        "w": img.width,
        "h": img.height,
        "src": f"data:image/png;base64,{b64}",
    }


def build_asset_payload(base_plate: str, cutaway_plate: str, sprites_dir: str, plate_size: tuple = (1344, 756), quality: int = 84) -> dict:
    payload = {
        "stage": {"w": plate_size[0], "h": plate_size[1]},
        "plates": {
            "base": encode_plate_jpeg(base_plate, plate_size, quality=quality),
            "cutaway": encode_plate_jpeg(cutaway_plate, plate_size, quality=quality),
        },
        "sprites": {},
    }
    for fname in sorted(os.listdir(sprites_dir)):
        if fname.lower().endswith(".png"):
            name = os.path.splitext(fname)[0]
            payload["sprites"][name] = encode_sprite_png(os.path.join(sprites_dir, fname))
    return payload


def inject_html(template_path: str, out_paths: list, payload: dict) -> list:
    with open(template_path, "r", encoding="utf-8") as f:
        html = f.read()

    if MARKER not in html:
        raise ValueError(f"Template {template_path} is missing injection marker {MARKER}")

    injection = "window.__NB3_ASSETS__ = " + json.dumps(payload, separators=(",", ":")) + ";"
    compiled = html.replace(MARKER, injection, 1)

    report = []
    for out_p in out_paths:
        os.makedirs(os.path.dirname(os.path.abspath(out_p)), exist_ok=True)
        with open(out_p, "w", encoding="utf-8") as f:
            f.write(compiled)
        report.append({
            "path": out_p,
            "bytes": len(compiled.encode("utf-8")),
            "kb": round(len(compiled.encode("utf-8")) / 1024.0, 1),
            "sprites": len(payload["sprites"]),
        })
    return report


def main():
    p = argparse.ArgumentParser(description="NeverRender Labs v1.0 Interactive Cutaway Demo Asset Bundler")
    p.add_argument("--base-plate", required=True, help="Sealed original cinema frame (16:9)")
    p.add_argument("--cutaway-plate", required=True, help="Pixel-locked cutaway mechanical frame (16:9)")
    p.add_argument("--sprites-dir", required=True, help="Directory of 4-channel RGBA PNG sprites")
    p.add_argument("--template", required=True, help="HTML template containing /*__NB3_ASSETS_INJECT__*/")
    p.add_argument("--out", action="append", required=True, help="Output HTML path (may be passed multiple times)")
    p.add_argument("--quality", type=int, default=84, help="JPEG quality for embedded plates (default 84)")
    args = p.parse_args()

    payload = build_asset_payload(
        base_plate=args.base_plate,
        cutaway_plate=args.cutaway_plate,
        sprites_dir=args.sprites_dir,
        plate_size=(1344, 756),
        quality=args.quality,
    )
    report = inject_html(args.template, args.out, payload)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
