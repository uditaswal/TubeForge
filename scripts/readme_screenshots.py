#!/usr/bin/env python
"""Screenshots for the README, taken against an ISOLATED in-process app: a throwaway database, a throwaway admin login,
no accounts, tokens or real settings. The Images page shows a COPY of a few images in a temporary catalogue with sample
prompts and licences (nothing from the real catalogue's metadata). Read-only: no AI, paid or network calls.

    PYTHONPATH=src python scripts/readme_screenshots.py [--images DIR] [--out docs/images]

Writes library-images-demo.png (1440, detail dialog open), library-images-demo-mobile.png (390, grid),
studio-demo.png (1440) and settings-voice-demo.png (1440, voice rows) to --out. Chromium's temporary profile lives under
$HOME/tmp/readme-shots-* (TMPDIR) and is closed on exit.
"""
import argparse, json, os, shutil, sys, tempfile, threading, time
from pathlib import Path

repo = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(repo / "src"))
ap = argparse.ArgumentParser()
ap.add_argument("--images", default=str(repo / "data" / "library" / "images"), help="folder with source images (copied, never modified)")
ap.add_argument("--out", default=str(repo / "docs" / "images"))
args = ap.parse_args()
shots = Path(args.out).resolve(); shots.mkdir(parents=True, exist_ok=True)
home_tmp = Path.home() / "tmp"; home_tmp.mkdir(exist_ok=True)
work = Path(tempfile.mkdtemp(prefix="readme-shots-", dir=home_tmp))
os.environ["TMPDIR"] = str(work)
os.environ["TUBEFORGE_IMAGE_LIBRARY"] = str(work / "library")

SAMPLES = [  # (prompt, source, provider, model, licence, creator, topic, tags); texts are placeholders, not the real prompts of these pictures
    ("Sample prompt 1: the catalogue stores the exact prompt used for each generated picture.", "ai", "sample", "sample-model", None, None, "demo-topic", ["demo", "ai"]),
    ("Sample prompt 2: a repeat of this prompt reuses the saved picture instead of paying again.", "ai", "sample", "sample-model", None, None, "demo-topic", ["demo", "ai"]),
    ("Sample prompt 3: search by prompt, tag, topic or creator.", "ai", "sample", "sample-model", None, None, "demo-topic", ["demo", "ai"]),
    ("sample stock search", "stock", "sample-stock", None, "CC0 (sample)", "Sample Creator", "demo-topic", ["demo", "stock"]),
    ("sample stock search two", "stock", "sample-stock", None, "CC0 (sample)", "Sample Creator", "demo-topic", ["demo", "stock"]),
    ("sample upload", "upload", None, None, "Own work (sample)", None, "demo-topic", ["demo", "upload"]),
]
files = sorted(p for p in Path(args.images).rglob("*") if p.suffix.lower() in (".png", ".jpg", ".jpeg") and ".thumbs" not in p.parts)[: len(SAMPLES)]
if len(files) < 3:
    sys.exit("need at least 3 source images under --images")
copies = work / "copies"; copies.mkdir()
from tubeforge.assets.image_catalog import ImageCatalog
catalog = ImageCatalog(root=work / "library")
for src, (prompt, source, provider, model, licence, creator, topic, tags) in zip(files, SAMPLES):
    dst = copies / f"sample-{src.stem[:6]}{src.suffix.lower()}"; shutil.copyfile(src, dst)
    catalog.add(dst, {"prompt": prompt if source == "ai" else None, "search_query": None if source == "ai" else prompt, "source": source,
                      "provider": provider, "model": model, "licence": licence, "creator": creator, "topic": topic, "tags": tags,
                      "used_by": "sample-video"})

from tubeforge.core import runtime_settings
runtime_settings._shared = runtime_settings.RuntimeSettings(work / "rs.json")
from argparse import Namespace
from alembic import command
from alembic.config import Config
cfg = Config(str(repo / "alembic.ini")); cfg.set_main_option("script_location", str(repo / "migrations")); cfg.cmd_opts = Namespace(x=[f"database_url=sqlite:///{work / 'u.db'}"]); command.upgrade(cfg, "head")
from tubeforge.api.app import create_app
from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings
s = Settings(app=AppConfig(name="readme-shots", environment="test"), database=DatabaseConfig(url=f"sqlite:///{work / 'u.db'}"), auth=AuthConfig(enabled=True))
s.pipeline.voice.artifact_root = work / "artifacts"
app = create_app(s)
app.state.runtime.auth.create_admin("demo", "a-long-demo-password")
import uvicorn
PORT = 62884
server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="warning"))
threading.Thread(target=server.run, daemon=True).start(); time.sleep(4)
from playwright.sync_api import sync_playwright
base = f"http://127.0.0.1:{PORT}"; report = {}
try:
    with sync_playwright() as p:
        browser = p.chromium.launch()  # profile goes under TMPDIR (a readme-shots-* folder under ~/tmp)
        boot = browser.new_context()
        assert boot.request.post(base + "/login", data=json.dumps({"username": "demo", "password": "a-long-demo-password"}), headers={"content-type": "application/json"}).ok
        state = boot.storage_state()

        def open_page(w, h):
            ctx = browser.new_context(storage_state=state, viewport={"width": w, "height": h}); page = ctx.new_page()
            errors = []; page.on("pageerror", lambda e: errors.append(str(e)))
            return ctx, page, errors

        for label, w, h in (("desktop", 1440, 900), ("mobile", 390, 844)):
            ctx, page, errors = open_page(w, h)
            page.goto(base + "/library/images"); page.wait_for_selector(".img-card", timeout=30000); page.wait_for_timeout(1500)
            notes = {"cards": page.locator(".img-card").count(), "overflow_px": page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")}
            if label == "mobile":
                page.screenshot(path=str(shots / "library-images-demo-mobile.png"))
            else:
                page.locator(".img-card:has(.img-badge.ai)").first.click(); page.wait_for_selector("#imgDialog[open] img", timeout=15000); page.wait_for_timeout(1200)
                notes["dialog_text"] = page.locator("#imgDialog").inner_text()[:400]
                page.screenshot(path=str(shots / "library-images-demo.png"))
            notes["errors"] = errors; report["images-" + label] = notes; ctx.close()

        ctx, page, errors = open_page(1440, 900)
        page.goto(base + "/"); page.wait_for_timeout(3000)
        page.screenshot(path=str(shots / "studio-demo.png")); report["studio"] = {"errors": errors, "h1": page.evaluate("[...document.querySelectorAll('h1,h2')].map(h=>h.textContent.trim()).slice(0,12)")}
        ctx.close()

        ctx, page, errors = open_page(1440, 900)
        page.goto(base + "/settings"); page.wait_for_timeout(2500)
        voice = page.evaluate("[...document.querySelectorAll('h2,h3,label,legend')].map(e=>e.textContent.trim()).filter(t=>/voice|elevenlabs|google/i.test(t))")
        report["settings"] = {"voice_labels": voice, "errors": errors}
        target = page.get_by_text("Most characters sent to ElevenLabs per month").first
        if target.count():
            target.scroll_into_view_if_needed(); page.evaluate("window.scrollBy(0,-260)"); page.wait_for_timeout(500)
            page.screenshot(path=str(shots / "settings-voice-demo.png"))
        ctx.close(); browser.close()
finally:
    server.should_exit = True; time.sleep(1)
    shutil.rmtree(work, ignore_errors=True)
print(json.dumps(report, indent=2)[:3000])
