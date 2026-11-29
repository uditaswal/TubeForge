#!/usr/bin/env python
"""Signed-in screenshots of the gameplay editor against an isolated check dir produced by gameplay_workflow_check.py."""
import json, sys, threading, time, os
from pathlib import Path
repo = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(repo / "src"))
out = Path(sys.argv[1]).resolve(); shots = Path(sys.argv[2]).resolve(); shots.mkdir(parents=True, exist_ok=True)
os.environ["TMPDIR"] = str(out / "tmp")
from tubeforge.core import runtime_settings
runtime_settings._shared = runtime_settings.RuntimeSettings(out / "runtime-settings.json")
from tubeforge.api.app import create_app
from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings
s = Settings(app=AppConfig(name="shots", environment="test"), database=DatabaseConfig(url=f"sqlite:///{out / 'check.db'}"), auth=AuthConfig(enabled=True))
s.pipeline.source_clips.enabled = True; s.pipeline.voice.artifact_root = out / "artifacts"; s.pipeline.claude.enabled = True; s.pipeline.claude.socket_path = out / "claude.sock"
app = create_app(s)
import uvicorn
PORT = 62881
server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="warning")); threading.Thread(target=server.run, daemon=True).start(); time.sleep(4)
from playwright.sync_api import sync_playwright
base = f"http://127.0.0.1:{PORT}"
with sync_playwright() as p:
    browser = p.chromium.launch(); boot = browser.new_context()
    assert boot.request.post(base + "/login", data=json.dumps({"username": "gameplay", "password": "a-long-test-password"}), headers={"content-type": "application/json"}).ok
    state = boot.storage_state()
    for label, w, h in (("390", 390, 844), ("768", 768, 1024), ("1440", 1440, 900)):
        ctx = browser.new_context(storage_state=state, viewport={"width": w, "height": h}); page = ctx.new_page(); errors = []
        page.on("pageerror", lambda e: errors.append(str(e))); page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.goto(base + "/clips"); page.wait_for_selector(".clip-editor summary", timeout=60000)
        editor = page.locator(".clip-editor").nth(1)  # clip two
        editor.locator("summary").click(); page.wait_for_selector("select[aria-label=Framing]", timeout=60000)
        page.locator("select[aria-label=Framing] >> nth=1").select_option("gameplay") if page.locator("select[aria-label=Framing]").count() > 1 else page.select_option("select[aria-label=Framing]", "gameplay")
        page.wait_for_selector(".gameplay-panel:not([hidden]) img:not([hidden])", timeout=60000)
        panel = page.locator(".gameplay-panel:not([hidden])").first
        panel.scroll_into_view_if_needed(); page.screenshot(path=str(shots / f"editor-gameplay-frame-{label}.png"), full_page=False)
        # keyboard: focus the crop and nudge it
        rect = panel.locator("div[role=group]"); rect.focus(); before = panel.locator("input[aria-label='Camera left (%)']").input_value()
        for _ in range(3): page.keyboard.press("ArrowLeft")
        after = panel.locator("input[aria-label='Camera left (%)']").input_value()
        page.keyboard.down("Alt"); page.keyboard.press("ArrowRight"); page.keyboard.up("Alt")
        width_after = panel.locator("input[aria-label='Camera width (%)']").input_value()
        panel.get_by_role("button", name="Look for a camera").click()
        page.wait_for_function("document.querySelector('.gameplay-panel:not([hidden])').innerText.includes('dashed box')||document.querySelector('.gameplay-panel:not([hidden])').innerText.includes('No webcam')||document.querySelector('.gameplay-panel:not([hidden])').innerText.includes('failed')", timeout=180000)
        page.screenshot(path=str(shots / f"editor-gameplay-proposal-{label}.png"), full_page=False)
        text_before_use = panel.inner_text()
        panel.get_by_role("button", name="Use the proposed crop").click()
        try: page.once("dialog", lambda d: d.accept())
        except Exception: pass
        page.wait_for_timeout(500)
        panel.get_by_role("button", name="Accept this layout").click(); page.wait_for_timeout(300)
        page.screenshot(path=str(shots / f"editor-gameplay-accepted-{label}.png"), full_page=False)
        overflow = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        print(label, "keyboard x%:", before, "->", after, "| width% after Alt+Right:", width_after, "| overflow px:", overflow, "| errors:", errors)
        print("   accepted line:", [l for l in panel.inner_text().split("\n") if "ccepted" in l])
        ctx.close()
    browser.close()
