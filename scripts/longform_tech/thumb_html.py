#!/usr/bin/env python3
"""Capture a local 1280×720 thumbnail with Playwright and system Chromium."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("html", type=Path)
    parser.add_argument("png", type=Path)
    args = parser.parse_args()

    with TemporaryDirectory(prefix="thumb-chrome-") as profile, sync_playwright() as playwright:
        context = playwright.chromium.launch_persistent_context(
            profile,
            executable_path="/usr/bin/chromium",
            args=["--disable-gpu", "--disable-webgl"],
            viewport={"width": 1280, "height": 720},
            device_scale_factor=1,
            offline=True,
        )
        try:
            page = context.pages[0]
            page.goto(args.html.resolve().as_uri())
            page.evaluate("document.fonts.ready")
            args.png.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=args.png, type="png")
        finally:
            context.close()

    print(args.png)


if __name__ == "__main__":
    main()
