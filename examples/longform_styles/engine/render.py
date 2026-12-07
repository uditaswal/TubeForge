#!/usr/bin/env python3
"""Render one style page (GSAP timeline, SVG) frame by frame in Chromium, then mux the shared Chirp narration with the media spine.

    PYTHONPATH=src .venv-benchmark/bin/python examples/longform_styles/engine/render.py STYLE_DIR OUT_DIR [--stills 1,5,9 ...] [--fps 30]

STYLE_DIR holds index.html; it may use ../../vendor/gsap.min.js, ../../engine/common.js and the fonts in vendor/.
The page exposes window.setT(seconds) and reads window.TL = {total, fps, env}. env is the narration's loudness per frame (0..1) for lip sync.
No network, no paid call: the narration is the committed audio/master.wav (Google Chirp 3 HD Charon, synthesized once).
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import time
from pathlib import Path

import numpy as np
import soundfile as sf

from tubeforge.media import finish

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
MASTER = ROOT / "audio" / "master.wav"
W, H = 1280, 720


def envelope(fps: int) -> tuple[list[float], float]:
    audio, rate = sf.read(str(MASTER), dtype="float32")
    audio = audio if audio.ndim == 1 else audio.mean(1)
    step = rate // fps
    frames = len(audio) // step + 1
    rms = np.array([np.sqrt(np.mean(audio[i * step:(i + 1) * step] ** 2)) if i * step < len(audio) else 0 for i in range(frames)])
    level = rms / max(float(np.percentile(rms, 95)), 1e-6)
    smooth = np.convolve(np.clip(level, 0, 1.2), [0.25, 0.5, 0.25], mode="same")
    return [round(float(x), 3) for x in np.clip(smooth, 0, 1)], len(audio) / rate


def launch(playwright, profile: Path):
    return playwright.chromium.launch_persistent_context(str(profile), executable_path="/usr/bin/chromium", args=["--no-sandbox", "--disable-gpu"], viewport={"width": W, "height": H})


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("style", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--stills", help="comma-separated seconds: write a contact sheet and stop")
    a = ap.parse_args()
    from playwright.sync_api import sync_playwright
    out = a.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    env, total = envelope(a.fps)
    timeline = {"total": total, "fps": a.fps, "env": env}
    page = (a.style / "index.html").resolve()
    profile = out / "chrome-longform-profile"
    t0 = time.time()
    try:
        with sync_playwright() as p:
            browser = launch(p, profile)
            try:
                tab = browser.new_page()
                tab.goto(page.as_uri())
                tab.evaluate("document.fonts.ready")
                tab.evaluate(f"window.TL={json.dumps(timeline)}; window.init && window.init()")
                if a.stills:
                    paths = []
                    for i, s in enumerate(float(x) for x in a.stills.split(",")):
                        tab.evaluate(f"setT({s})")
                        paths.append(out / f"still{i:02d}.png")
                        tab.screenshot(path=str(paths[-1]))
                    cols = 4
                    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-pattern_type", "glob", "-i", str(out / "still*.png"), "-vf", f"scale=480:-1,tile={cols}x{-(-len(paths) // cols)}", str(out / "sheet.png")], check=True)
                    return 0
                silent = out / "picture.mp4"
                enc = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(a.fps), "-c:v", "mjpeg", "-i", "-", "-c:v", "libx264",
                                        "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(a.fps), str(silent)], stdin=subprocess.PIPE)
                try:
                    for f in range(int(total * a.fps)):
                        tab.evaluate(f"setT({f / a.fps})")
                        enc.stdin.write(tab.screenshot(type="jpeg", quality=93))
                finally:
                    enc.stdin.close()
                    enc.wait()
            finally:
                browser.close()
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    final = finish.mux(silent, MASTER, out / "final.mp4")
    loud = finish.encoded_loudness(final)
    report = {"seconds": round(total, 2), "render_seconds": round(time.time() - t0, 1), "loudness": loud, "gate": finish.within_shorts_gate(loud)}
    (out / "report.json").write_text(json.dumps(report, indent=1))
    print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
