"""Contact sheet: one still per scene at a chosen offset. Usage: stills.py TIMELINE.json OUT.png [offset_seconds]"""
import json, sys, subprocess
from pathlib import Path
from playwright.sync_api import sync_playwright
tl = json.load(open(sys.argv[1])); out = Path(sys.argv[2]); off = float(sys.argv[3]) if len(sys.argv) > 3 else 5.0
import shutil; d = out.parent / "stills"; d.mkdir(exist_ok=True); shutil.copy(Path(__file__).with_name("scenes_jwt.html"), out.parent / "scenes.html"); shutil.copy(Path(__file__).with_name("Inter-Variable.ttf"), out.parent / "Inter-Variable.ttf"); html = out.parent / "scenes.html"
with sync_playwright() as p:
    b = p.chromium.launch_persistent_context(str(d / "chrome-stills-profile"), executable_path="/usr/bin/chromium", args=["--no-sandbox", "--disable-gpu"], viewport={"width": 1080, "height": 1920})
    pg = b.new_page(); pg.goto(html.as_uri()); pg.evaluate("document.fonts.ready"); pg.evaluate(f"window.TL={json.dumps(tl)}")
    for i, s in enumerate(tl["scenes"]):
        t = min(s["b"] - 0.2, s["a"] + off); pg.evaluate(f"setT({t})"); pg.screenshot(path=str(d / f"s{i+1:02d}.png"))
    b.close()
subprocess.run(f"rm -rf {d}/chrome-stills-profile; ffmpeg -y -loglevel error -pattern_type glob -i '{d}/s*.png' -vf scale=360:-1,tile=5x2 {out}", shell=True, check=True)
