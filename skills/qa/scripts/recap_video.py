#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["pillow"]
# ///
"""Turn a thread's own screenshots and clips into one captioned recap video, 60 s at most.

No new recording and no editing: each shot gets a caption bar and a fixed slot, after a
title card. Images hold 4 s, clips play their first 8 s; both shrink to fit 60 s.

usage: recap_video.py OUT.mp4 --title "What this thread did" SHOT::caption [SHOT::caption ...]
  SHOT is an image (.png .jpg .jpeg .webp) or a clip (.mp4 .mov .webm .gif), absolute path.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys
import tempfile
import textwrap

from PIL import Image, ImageDraw, ImageFont

W, H, BAR, FPS = 1280, 720, 96, 30
TITLE_S, IMAGE_S, CLIP_S, MIN_S, MAX_TOTAL = 2.5, 4.0, 8.0, 2.0, 60.0
BG, FG, BAR_BG = (17, 17, 17), (240, 240, 236), (32, 32, 32)
IMAGES = {".png", ".jpg", ".jpeg", ".webp"}
CLIPS = {".mp4", ".mov", ".webm", ".gif"}
FONTS = ["/System/Library/Fonts/SFNS.ttf", "/System/Library/Fonts/Helvetica.ttc",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]


def font(size: int) -> ImageFont.ImageFont:
    for path in FONTS:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size)


def caption_bar(canvas: Image.Image, text: str) -> None:
    draw = ImageDraw.Draw(canvas)
    draw.rectangle([0, H - BAR, W, H], fill=BAR_BG + ((255,) if canvas.mode == "RGBA" else ()))
    lines = textwrap.wrap(text, 70)[:2]
    face = font(30)
    for i, line in enumerate(lines):
        y = H - BAR + (BAR - 38 * len(lines)) // 2 + 38 * i
        draw.text((40, y), line, font=face, fill=FG)


def still(image: Path | None, caption: str, out: Path, title: str = "") -> None:
    canvas = Image.new("RGB", (W, H), BG)
    if image:
        shot = Image.open(image).convert("RGB")
        shot.thumbnail((W, H - BAR))
        canvas.paste(shot, ((W - shot.width) // 2, (H - BAR - shot.height) // 2))
        caption_bar(canvas, caption)
    else:
        draw = ImageDraw.Draw(canvas)
        for i, line in enumerate(textwrap.wrap(title, 36)[:3]):
            draw.text((80, 240 + 72 * i), line, font=font(60), fill=FG)
        draw.text((80, 240 + 72 * 3 + 20), caption, font=font(30), fill=(160, 160, 155))
    canvas.save(out)


def run(args: list[str]) -> None:
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], check=True)


def duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                          "default=nw=1:nk=1", str(path)], capture_output=True, text=True)
    try:
        return float(out.stdout.strip())
    except ValueError:
        return 0.0


ENCODE = ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(FPS), "-an"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out", type=Path)
    parser.add_argument("--title", required=True)
    parser.add_argument("shots", nargs="+", help="PATH::caption")
    opts = parser.parse_args()
    items = []
    for raw in opts.shots:
        path, _, caption = raw.partition("::")
        shot = Path(path).expanduser()
        kind = "image" if shot.suffix.lower() in IMAGES else "clip" if shot.suffix.lower() in CLIPS else ""
        if not kind or not shot.exists():
            print(f"skip {raw}: not an existing image or clip", file=sys.stderr)
            continue
        slot = IMAGE_S if kind == "image" else min(CLIP_S, duration(shot) or CLIP_S)
        items.append([kind, shot, caption.strip() or shot.stem, slot])
    if not items:
        print("no usable shots", file=sys.stderr)
        return 2
    total = TITLE_S + sum(item[3] for item in items)
    if total > MAX_TOTAL:  # shrink every slot evenly, never below MIN_S
        scale = (MAX_TOTAL - TITLE_S) / (total - TITLE_S)
        for item in items:
            item[3] = max(MIN_S, item[3] * scale)
    with tempfile.TemporaryDirectory() as tmp:
        work, parts = Path(tmp), []
        title = work / "title.png"
        still(None, f"{len(items)} shots", title, opts.title)
        parts.append(work / "00.mp4")
        run(["-loop", "1", "-t", str(TITLE_S), "-i", str(title), *ENCODE, str(parts[-1])])
        for n, (kind, shot, caption, slot) in enumerate(items, 1):
            part = work / f"{n:02}.mp4"
            if kind == "image":
                frame = work / f"{n:02}.png"
                still(shot, caption, frame)
                run(["-loop", "1", "-t", f"{slot:.2f}", "-i", str(frame), *ENCODE, str(part)])
            else:
                bar = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                caption_bar(bar, caption)
                overlay = work / f"{n:02}-bar.png"
                bar.save(overlay)
                fit = (f"[0:v]scale={W}:{H - BAR}:force_original_aspect_ratio=decrease,"
                       f"pad={W}:{H}:(ow-iw)/2:({H - BAR}-ih)/2:color=0x111111,fps={FPS}[v];"
                       "[v][1:v]overlay=0:0")
                run(["-t", f"{slot:.2f}", "-i", str(shot), "-i", str(overlay),
                     "-filter_complex", fit, *ENCODE, str(part)])
            parts.append(part)
        listing = work / "list.txt"
        listing.write_text("".join(f"file '{p}'\n" for p in parts))
        opts.out.parent.mkdir(parents=True, exist_ok=True)
        run(["-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", str(opts.out)])
    print(f"{opts.out.resolve()}  {duration(opts.out):.1f} s, {len(items)} shots")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
