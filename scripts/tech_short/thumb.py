"""Render the cover (1080x1920) and the 16:9 variant (1280x720). Usage: thumb.py BUILD_DIR   (BUILD_DIR holds art/hook.png)"""
import shutil, sys
from pathlib import Path
from playwright.sync_api import sync_playwright
here = Path(__file__).parent; out = Path(sys.argv[1]).resolve()
shutil.copy(here / "thumb_jwt.html", out / "thumb.html"); shutil.copy(here / "Inter-Variable.ttf", out / "Inter-Variable.ttf")
with sync_playwright() as p:
    b = p.chromium.launch_persistent_context(str(out / "chrome-thumb-profile"), executable_path="/usr/bin/chromium", args=["--no-sandbox", "--disable-gpu"], viewport={"width": 1080, "height": 1920}, device_scale_factor=1)
    pg = b.new_page(); pg.goto((out / "thumb.html").as_uri()); pg.evaluate("document.fonts.ready"); pg.wait_for_timeout(300)
    pg.screenshot(path=str(out / "thumbnail.png"))
    pg.set_viewport_size({"width": 1280, "height": 720}); pg.goto((out / "thumb.html").as_uri() + "#land"); pg.reload(); pg.evaluate("document.fonts.ready"); pg.wait_for_timeout(300)
    pg.screenshot(path=str(out / "thumbnail_16x9.png"))
    b.close()
shutil.rmtree(out / "chrome-thumb-profile", ignore_errors=True)
