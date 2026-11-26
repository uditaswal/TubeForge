#!/usr/bin/env python
"""Signed-in screenshots and checks of the combined Clips workflow at 390/768/1440 px against an isolated check directory
(produced by upload_workflow_check.py): upload panel, presets picker, editor with gameplay and caption language, export with a
selected revision, live panel, allowance line, and the presets and outcomes pages."""
import json, os, sys, threading, time
from pathlib import Path
repo = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(repo / "src"))
out, shots = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(); shots.mkdir(parents=True, exist_ok=True)
os.environ["TMPDIR"] = str(out / "tmp"); os.environ["TUBEFORGE_CLIP_UPLOAD_ROOT"] = str(out / "uploads")
from tubeforge.core import runtime_settings
runtime_settings._shared = runtime_settings.RuntimeSettings(out / "rs.json")
from tubeforge.api.app import create_app
from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings
s = Settings(app=AppConfig(name="shots", environment="test"), database=DatabaseConfig(url=f"sqlite:///{out / 'u.db'}"), auth=AuthConfig(enabled=True))
s.pipeline.source_clips.enabled = True; s.pipeline.voice.artifact_root = out / "artifacts"; s.pipeline.claude.enabled = True; s.pipeline.claude.socket_path = out / "claude.sock"
app = create_app(s)
import uvicorn
PORT = 62883
server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="warning")); threading.Thread(target=server.run, daemon=True).start(); time.sleep(5)
from playwright.sync_api import sync_playwright
base = f"http://127.0.0.1:{PORT}"; report = {}
with sync_playwright() as p:
    browser = p.chromium.launch(); boot = browser.new_context()
    assert boot.request.post(base + "/login", data=json.dumps({"username": "operator", "password": "a-long-test-password"}), headers={"content-type": "application/json"}).ok
    state = boot.storage_state()
    for label, w, h in (("390", 390, 844), ("768", 768, 1024), ("1440", 1440, 900)):
        ctx = browser.new_context(storage_state=state, viewport={"width": w, "height": h}); page = ctx.new_page(); errors = []
        page.on("pageerror", lambda e: errors.append(str(e))); page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.goto(base + "/clips"); page.wait_for_selector("#clipJobs .job", timeout=60000); page.wait_for_timeout(2500)
        notes = {}
        notes["panels"] = page.evaluate("[...document.querySelectorAll('section.panel h2')].map(h=>h.textContent)")
        notes["allowance_line"] = page.evaluate("[...document.querySelectorAll('#engineStrip li')].map(l=>l.textContent).find(t=>t.startsWith('AI allowance'))")
        notes["preset_picker"] = page.locator("#presetSelect").count()
        page.screenshot(path=str(shots / f"clips-top-{label}.png"), full_page=False)
        jobs = page.locator("#clipJobs")
        notes["export_version_selects"] = page.locator("select[aria-label^='Which version of clip']").count()
        page.screenshot(path=str(shots / f"clips-jobs-{label}.png"), full_page=True)
        # editor open + unsaved input survives silent polling
        editor = page.locator(".clip-editor").first; editor.locator("summary").click(); page.wait_for_selector("select[aria-label='Caption language']", timeout=60000)
        page.select_option("select[aria-label='Caption language']", "english"); page.select_option("select[aria-label='Spoken language']", "hi")
        page.fill("textarea[aria-label='On-screen hook']", "Typed while polling")
        notes["caption_note"] = page.locator("select[aria-label='Caption language']").locator("xpath=../following-sibling::p[1]").inner_text()
        page.wait_for_timeout(6500)
        notes["polling_kept_open_editor_and_input"] = page.is_visible("select[aria-label='Caption language']") and page.input_value("textarea[aria-label='On-screen hook']") == "Typed while polling"
        page.select_option("select[aria-label='Framing']", "gameplay"); page.wait_for_timeout(1500)
        notes["gameplay_panel_text"] = page.locator(".gameplay-panel:not([hidden])").first.inner_text()[:240] if page.locator(".gameplay-panel:not([hidden])").count() else None
        editor.scroll_into_view_if_needed(); page.screenshot(path=str(shots / f"clips-editor-{label}.png"), full_page=False)
        # keyboard: tab moves through controls without trapping
        page.keyboard.press("Tab"); notes["focus_after_tab"] = page.evaluate("document.activeElement.tagName+':'+(document.activeElement.getAttribute('aria-label')||document.activeElement.textContent||'').slice(0,40)")
        for path, name in (("/clip-presets", "presets"), ("/clip-outcomes", "outcomes")):
            page.goto(base + path); page.wait_for_timeout(1500); page.screenshot(path=str(shots / f"{name}-{label}.png"), full_page=True)
            notes[name + "_overflow_px"] = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        page.goto(base + "/clips"); page.wait_for_selector("#clipJobs .job", timeout=60000)
        notes["clips_overflow_px"] = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        notes["console_errors"] = errors
        report[label] = notes; ctx.close()
    browser.close()
(shots / "report.json").write_text(json.dumps(report, indent=2)); print(json.dumps(report, indent=2)[:4500])
