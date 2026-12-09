"""Capture local slides with one isolated Chromium context per export."""

import re
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode

from .export import SIZES, Capture


def render_chromium(html: str, captures: list[Capture]) -> None:
    from playwright.sync_api import sync_playwright

    from tubeforge.rendering.tech.frames import CHROMIUM, stage_page

    with TemporaryDirectory(prefix="carousel-page-") as work, TemporaryDirectory(prefix="carousel-chrome-") as profile:
        source = Path(work) / "generated.html"
        source.write_text(html, encoding="utf-8")
        staged = stage_page(source, Path(work), "slide.html")
        with sync_playwright() as playwright:
            context = playwright.chromium.launch_persistent_context(
                profile,
                executable_path=CHROMIUM,
                args=["--no-sandbox", "--disable-gpu", "--disable-background-networking"],
                offline=True,
            )
            try:
                context.route(re.compile(r"^(?:https?|wss?)://"), lambda route: route.abort())
                page = context.pages[0]
                for capture in captures:
                    width, height = SIZES[capture.ratio]
                    page.set_viewport_size({"width": width, "height": height})
                    query = urlencode({"ratio": capture.ratio, "slide": capture.position, "edit": capture.edit})
                    page.goto(f"{staged.as_uri()}?{query}")
                    page.evaluate("document.fonts.ready")
                    page.evaluate("Promise.all(Array.from(document.images, image => image.decode()))")
                    fits = page.evaluate("""() => {
                        const content = document.querySelector('.content');
                        const footer = document.querySelector('footer');
                        if (!content || !document.fonts.check('48px Inter')) return false;
                        const bounds = content.getBoundingClientRect();
                        return [...content.children].every(child => {
                            const box = child.getBoundingClientRect();
                            return box.top >= bounds.top - 1 && box.bottom <= bounds.bottom + 1
                                && child.scrollWidth <= child.clientWidth + 1;
                        }) && footer.getBoundingClientRect().bottom <= innerHeight
                            && footer.scrollWidth <= footer.clientWidth + 1;
                    }""")
                    if not fits:
                        raise ValueError(
                            f"{capture.edit} slide {capture.position} does not fit {capture.ratio}; shorten the copy"
                        )
                    page.screenshot(path=str(capture.path), type="png")
            finally:
                context.close()
