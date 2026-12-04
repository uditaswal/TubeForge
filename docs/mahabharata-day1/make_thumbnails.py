#!/usr/bin/env python3
"""Cut the three Codex poster panels and compose each episode's 1080x1920 thumbnail (title in the calm top fifth). Local, no model call.

    PYTHONPATH=src python docs/mahabharata-day1/make_thumbnails.py --posters sheet-posters.png --out <dir containing ep01..ep03>
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from tubeforge.media import finish  # noqa: E402
from tubeforge.media.watermark import load_font  # noqa: E402

TITLES = {1: "शंतनु का वचन", 2: "नदी में क्यों?", 3: "आठवाँ बच्चा"}


def compose(poster: Image.Image, title: str, size=(1080, 1920)) -> Image.Image:
    width, height = size
    canvas = ImageOps.fit(poster.convert("RGB"), size, Image.Resampling.LANCZOS)
    shade = round(height * 0.30)
    mask = Image.linear_gradient("L").resize((width, shade)).transpose(Image.Transpose.FLIP_TOP_BOTTOM).point(lambda v: int(v * 0.72))
    canvas.paste(Image.new("RGB", (width, shade), (10, 8, 24)), (0, 0), mask)
    draw = ImageDraw.Draw(canvas)
    lines, pixels = finish._wrap_title(title, width - 150, draw, lambda px: load_font("inter", 800, px, title))
    face = load_font("inter", 800, pixels, title)
    y = round(height * 0.085) + pixels // 2
    for index, line in enumerate(lines):
        draw.text((width // 2, y), line, font=face, fill=finish.TITLE_GOLD if index == len(lines) - 1 else (255, 255, 255), anchor="mm",
                  stroke_width=max(4, pixels // 14), stroke_fill=(12, 8, 22))
        y += round(pixels * 1.32)
    return canvas


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--posters", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    sheet = Image.open(args.posters).convert("RGB")
    panel = sheet.width / 3
    for number, title in TITLES.items():
        poster = sheet.crop((round((number - 1) * panel) + 6, 4, round(number * panel) - 4, sheet.height - 4))
        image = compose(poster, title)
        target = args.out / f"ep{number:02d}" / "thumbnail.jpg"
        image.save(target, quality=92)
        print(target, image.size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
