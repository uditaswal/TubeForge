#!/usr/bin/env python
"""Capture the Black theme in an isolated, signed-in demo.

    PYTHONPATH=src python scripts/readme_screenshots.py [--out docs/images]
    PYTHONPATH=src python scripts/readme_screenshots.py --images /path/to/sample-images

Always writes studio-demo.png, publishing-demo.png, prepare-draft-demo.png,
and settings-voice-demo.png. Passing --images also writes the desktop and
390 px mobile library images. Use only pictures suitable for public docs.

Publishing and Day review use synthetic API fixtures. The app, admin, database
and unique Chromium profile are temporary. Only this demo's loopback HTTP
origin is allowed in the browser.
"""

import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import shutil
from secrets import token_urlsafe
import socket
import tempfile
import threading
import time
from urllib.parse import urlsplit

from alembic import command
from alembic.config import Config
from playwright.sync_api import expect, sync_playwright
import uvicorn

from tubeforge.api.app import create_app
from tubeforge.assets.image_catalog import ImageCatalog
from tubeforge.core import runtime_settings
from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings


REPO = Path(__file__).resolve().parents[1]
TITLE = "How a small habit changes your day"
DESCRIPTION = "A practical idea for building a daily habit."
ACCOUNT = {
    "id": "sample-account",
    "platform": "youtube",
    "display_name": "Sample channel",
    "external_account_id": "UC-demo",
    "group_id": "sample-group",
    "group_name": "Demo workspace",
    "status": "connected",
    "disabled": False,
}


def fixture_catalogue(work: Path, files: list[Path]) -> None:
    catalogue = ImageCatalog(root=work / "library")
    for index, path in enumerate(files, start=1):
        copy = work / f"sample-{index}{path.suffix.lower()}"
        shutil.copyfile(path, copy)
        source = ("ai", "ai", "ai", "stock", "stock", "upload")[index - 1]
        metadata = {"source": source, "topic": "demo-topic", "tags": ["demo", source], "used_by": "sample-video"}
        if source == "ai":
            metadata.update(prompt=f"Sample prompt {index}: a picture in the demo catalogue.", provider="sample", model="sample-model")
        elif source == "stock":
            metadata.update(search_query="sample stock search", creator="Sample Creator", provider="sample-stock", licence="CC0 (sample)")
        else:
            metadata.update(licence="Own work (sample)")
        catalogue.add(copy, metadata)


def demo_app(work: Path):
    # The migration environment also loads a configuration before applying its DB override.
    os.environ["TUBEFORGE_CONFIG"] = str(REPO / "config" / "default.yaml")
    os.environ["TUBEFORGE_IMAGE_LIBRARY"] = str(work / "library")
    os.environ["TUBEFORGE_LOG_DIR"] = str(work / "logs")
    os.environ["TMPDIR"] = str(work)
    runtime_settings._shared = runtime_settings.RuntimeSettings(work / "settings.json")
    database_url = f"sqlite:///{work / 'demo.db'}"
    migration = Config(str(REPO / "alembic.ini"), cmd_opts=argparse.Namespace(x=[f"database_url={database_url}"]))
    migration.set_main_option("script_location", str(REPO / "migrations"))
    command.upgrade(migration, "head")
    settings = Settings(
        app=AppConfig(name="TubeForge demo", environment="test"),
        database=DatabaseConfig(url=database_url),
        auth=AuthConfig(enabled=True),
    )
    settings.pipeline.voice.artifact_root = work / "artifacts"
    app = create_app(settings)
    return app


@contextmanager
def local_server(app):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 15
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.05)
            if not server.started:
                raise RuntimeError("The isolated demo server did not start")
            yield f"http://127.0.0.1:{listener.getsockname()[1]}"
        finally:
            server.should_exit = True
            thread.join(timeout=15)


def publishing_fixtures() -> dict:
    return {
        "/api/social-accounts": [ACCOUNT],
        "/api/publishing/ready-videos": [
            {"job_id": "sample-short", "title": TITLE, "state": "final_ready", "destination_intents": []}
        ],
        "/api/publishing/jobs/sample-short/suggestion": {
            "title": TITLE, "description": DESCRIPTION, "tags": ["habits", "daily routines"],
            "title_options": [], "thumbnail": {
                "url": "/sample-thumbnail.svg", "text": "Start small", "portrait": False,
                "custom": False, "frame_times": [0.0], "frame_time": 0.0, "logos": [],
            },
        },
        "/api/batch-plans/review": [{
            "id": "sample-short",
            "short": {"title": TITLE, "hook": "Start small", "beats": [], "cta": ""},
            "state": "approved", "decision": "approved", "production_state": "ready",
            "available": True, "qa_ok": True, "reviewed_identity": "a" * 64,
            "disclosure": {"eligible": True, "platform_disclosure_required": False},
            "qa": {"output": "[]"}, "thumbnail_url": None,
        }],
        "/api/batch-plans/sample-short/post-defaults": {"youtube": {"title": TITLE, "caption": DESCRIPTION}},
    }


def capture(work: Path, base: str, shots: Path, images: bool, password: str, chromium: str | None) -> None:
    fixtures = {}
    thumbnail = """<svg xmlns="http://www.w3.org/2000/svg" width="480" height="270" viewBox="0 0 480 270">
<rect width="480" height="270" fill="#121c2c"/>
<path d="M50 215h110v-42h110v-42h150" fill="none" stroke="#9ac5f4" stroke-width="6"/>
<text x="50" y="96" font-family="sans-serif" font-size="44" font-weight="bold" fill="#f1f5fb">Start small</text>
</svg>"""

    def serve_demo(route):
        url = urlsplit(route.request.url)
        if f"{url.scheme}://{url.netloc}" != base or route.request.method != "GET":
            route.abort()
        elif url.path in fixtures:
            route.fulfill(json=fixtures[url.path])
        elif url.path == "/sample-thumbnail.svg":
            route.fulfill(content_type="image/svg+xml", body=thumbnail)
        else:
            route.continue_()

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch_persistent_context(
            str(work / "readme-chrome-profile"),
            executable_path=chromium,
            viewport={"width": 1440, "height": 1000},
            args=["--disable-dev-shm-usage"],
            service_workers="block",
        )
        try:
            browser.route("**/*", serve_demo)
            browser.add_init_script('localStorage.setItem("tubeforge-theme", "black")')
            response = browser.request.post(base + "/login", data={"username": "demo", "password": password})
            if not response.ok:
                raise RuntimeError("The throwaway admin could not sign in")

            page = browser.pages[0]
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))

            def show(path, heading):
                page.goto(base + path)
                expect(page.get_by_role("heading", name=heading, exact=True).first).to_be_visible()
                expect(page.locator("html")).to_have_attribute("data-theme", "black")
                page.evaluate("document.fonts.ready")

            show("/#studio", "Studio")
            page.screenshot(path=str(shots / "studio-demo.png"))

            show("/settings", "Settings")
            voice = page.get_by_text("Most characters sent to ElevenLabs per month").first
            voice.scroll_into_view_if_needed()
            page.evaluate("window.scrollBy(0, -260)")
            page.screenshot(path=str(shots / "settings-voice-demo.png"))

            if images:
                show("/library/images", "Images")
                page.locator(".img-card:has(.img-badge.ai)").first.click()
                page.wait_for_selector("#imgDialog[open] img")
                page.wait_for_function("document.querySelector('#imgDialog img').naturalWidth > 0")
                page.screenshot(path=str(shots / "library-images-demo.png"))
                page.set_viewport_size({"width": 390, "height": 844})
                show("/library/images", "Images")
                expect(page.locator(".img-card").first).to_be_visible()
                page.screenshot(path=str(shots / "library-images-demo-mobile.png"))

            fixtures.update(publishing_fixtures())
            for width, height in ((1440, 1000), (768, 1024), (390, 844)):
                page.set_viewport_size({"width": width, "height": height})
                show("/#publishing", "Publishing")
                expect(page.locator("#pkgTitle")).to_have_value(TITLE)
                page.wait_for_function("document.querySelector('#pkgThumb').naturalWidth > 0")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), f"Publishing overflows at {width}px"
                if width == 1440:
                    page.screenshot(path=str(shots / "publishing-demo.png"), full_page=True)

                show("/batch/review", "Day review")
                page.get_by_role("button", name=f"{TITLE} · approved · ready").click()
                panel = page.locator("#preparePost")
                panel.get_by_role("button", name="Choose destinations").click()
                expect(panel.get_by_text("youtube · Sample channel")).to_be_visible()
                panel.get_by_text("YouTube suggested title and description").click()
                expect(panel.get_by_text(DESCRIPTION, exact=False)).to_be_visible()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), f"Day review overflows at {width}px"
                if width == 1440:
                    panel.screenshot(path=str(shots / "prepare-draft-demo.png"))

            if errors:
                raise RuntimeError(f"Demo pages raised JavaScript errors: {errors}")
        finally:
            browser.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images", type=Path, help="public demo pictures for the optional library captures")
    parser.add_argument("--out", type=Path, default=REPO / "docs" / "images")
    parser.add_argument("--chromium", default=shutil.which("chromium"), help="Chromium executable (defaults to system Chromium if installed)")
    args = parser.parse_args()
    out = args.out.resolve()
    files = []
    if args.images:
        files = sorted(path.resolve() for path in args.images.rglob("*")
                       if path.is_file() and path.suffix.lower() in {".png", ".jpg", ".jpeg"} and ".thumbs" not in path.parts)[:6]
        if len(files) < 3:
            parser.error("--images needs at least three demo pictures")

    home_tmp = Path.home() / "tmp"
    home_tmp.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="readme-shots-", dir=home_tmp) as directory:
        work = Path(directory)
        previous_cwd = Path.cwd()
        os.chdir(work)
        try:
            for name in tuple(os.environ):
                if name.startswith(("TUBEFORGE_", "GOOGLE_", "ELEVENLABS_", "ANTHROPIC_", "OPENAI_")):
                    os.environ.pop(name)
            if files:
                fixture_catalogue(work, files)
            app = demo_app(work)
            password = token_urlsafe(24)
            app.state.runtime.auth.create_admin("demo", password)
            shots = work / "shots"
            shots.mkdir()
            with local_server(app) as base:
                capture(work, base, shots, bool(files), password, args.chromium)
            out.mkdir(parents=True, exist_ok=True)
            for shot in sorted(shots.glob("*.png")):
                shutil.copyfile(shot, out / shot.name)
                print(shot.name)
        finally:
            os.chdir(previous_cwd)


if __name__ == "__main__":
    main()
