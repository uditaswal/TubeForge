#!/usr/bin/env python3
"""Render a 1280×720 documentary thumbnail from HTML, a local font and stored art."""
from __future__ import annotations

import argparse
from html import escape
import json
from pathlib import Path
import tempfile

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SIZE = (1280, 720)

PAGE = """<!doctype html>
<html lang="hi">
<head>
<meta charset="utf-8">
<title>Documentary thumbnail</title>
<style>
  @font-face {{
    font-family: Cover;
    src: url("{font}");
    font-weight: 400 800;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    width: 1280px; height: 720px; margin: 0; overflow: hidden;
    background: #18101a;
    color: #fff9f0; font-family: Cover, sans-serif;
  }}
  .art {{
    position: absolute; inset: 0 0 0 230px;
    background: url("{image}") center center / cover no-repeat;
  }}
  .plate {{
    position: absolute; inset: 0;
    background:
      linear-gradient(90deg, #171018 2%, #171018 18%, #1c121ae8 33%,
                              #251519b8 46%, #25151940 61%, transparent 73%),
      linear-gradient(0deg, #1c101b85, transparent 28%);
  }}
  .copy {{ position: absolute; top: 126px; left: 61px; }}
  h1 {{ margin: 0; font-size: 116px; font-weight: 800; line-height: 1.02; }}
  h1 span {{ display: block; white-space: nowrap; }}
  h1 span:first-child {{ color: #ffc360; font-size: 144px; }}
  p {{ margin: 25px 0 0; font-size: 42px; font-weight: 650; color: #f3dbb6; }}
  .stamp {{
    position: absolute; left: 66px; bottom: 65px;
    transform: rotate(-7deg); border-radius: 21px;
    padding: 8px 21px 0; background: #ffd178; color: #381c19;
    box-shadow: 0 9px 20px #110a12a0;
    font-size: 60px; font-weight: 800; line-height: 1.24;
  }}
</style>
</head>
<body>
<div class="art"></div><div class="plate"></div>
<div class="copy">
  <h1><span>{first}</span><span>{second}</span></h1>
  <p>{subline}</p>
</div>
<div class="stamp">{stamp}</div>
</body>
</html>
"""


def page_html(directory: Path, config: dict) -> str:
    first, second = config["headline"]
    return PAGE.format(
        image=escape((directory / config["image"]).resolve(strict=True).as_uri()),
        font=escape((ROOT / config["font"]).resolve(strict=True).as_uri()),
        first=escape(first),
        second=escape(second),
        subline=escape(config["subline"]),
        stamp=escape(config["stamp"]),
    )


def capture(page: Path, png: Path, profile: Path) -> None:
    """Screenshot the page with Playwright (the repo's renderers use it; the bare headless CLI can hang on this host)."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        context = playwright.chromium.launch_persistent_context(
            str(profile), executable_path="/usr/bin/chromium", args=["--no-sandbox", "--disable-gpu"],
            viewport={"width": SIZE[0], "height": SIZE[1]})
        try:
            browser_page = context.new_page()
            browser_page.goto(page.as_uri())
            browser_page.evaluate("document.fonts.ready")
            browser_page.wait_for_timeout(500)
            browser_page.screenshot(path=str(png))
        finally:
            context.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("config", type=Path)
    parser.add_argument("--out", type=Path, help="JPEG output (default: DIRECTORY/thumbnail.jpg)")
    parser.add_argument("--preview", type=Path, help="Optional 168 px PNG preview of the encoded JPEG")
    parser.add_argument("--scratch", type=Path, default=Path.home() / "tmp", help="Directory for the unique browser profile")
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    target = args.out or args.directory / "thumbnail.jpg"
    with tempfile.TemporaryDirectory(prefix="docu-thumb-chrome-", dir=args.scratch.resolve()) as work:
        work = Path(work)
        page, png = work / "cover.html", work / "cover.png"
        page.write_text(page_html(args.directory, config), encoding="utf-8")
        capture(page, png, work / "profile")
        jpeg = work / "cover.jpg"
        with Image.open(png) as cover:
            if cover.size != SIZE:
                raise ValueError(f"Expected {SIZE}, got {cover.size}")
            cover.convert("RGB").save(jpeg, quality=92, optimize=True)
        if jpeg.stat().st_size >= 2_000_000:
            raise ValueError("JPEG exceeds the 2 MB limit")
        target.write_bytes(jpeg.read_bytes())
        if args.preview:
            with Image.open(jpeg) as cover:
                cover.resize((168, 95), Image.Resampling.LANCZOS).save(args.preview)


if __name__ == "__main__":
    main()
