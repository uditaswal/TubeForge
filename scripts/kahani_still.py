#!/usr/bin/env python3
"""Preview single frames of a kahani plan without rendering a video (fake voice, real templates, headless Chromium).

    PYTHONPATH=src NODE_PATH=<esbuild, react, react-dom> python scripts/kahani_still.py --plan plan.json --out dir 3.0 12.5 20

Each time is project seconds; writes <out>/still-<t>.png at 1080x1920 (about 10-20 s each). Chromium is started with its own profile in a
new process group and stopped afterwards.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO))

from tubeforge.pipeline import kahani_short  # noqa: E402
from tubeforge.rendering.kahani import captions, hyperframes_renderer as hf  # noqa: E402
from tubeforge.rendering.kahani.schema import KahaniPlan  # noqa: E402

SOURCES = [{"source_id": "s1", "url": "https://example.org/x", "title": "preview", "excerpt": "A short preview excerpt for the still tool, not a real source."}]


def fake_tts(text: str, voice: str):
    rate = 24000
    seconds = 0.33 * max(1, len(text.split()))
    t = np.arange(int(seconds * rate)) / rate
    return (0.25 * np.sin(2 * np.pi * 180 * t)).astype(np.float32), rate


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("times", nargs="+", type=float)
    parser.add_argument("--sources", type=Path, help="sources.json with source_id/url/title/excerpt (default: one placeholder)")
    parser.add_argument("--node-path", default=os.environ.get("NODE_PATH", ""))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    plan = KahaniPlan.model_validate(json.loads(args.plan.read_text(encoding="utf-8")))
    captured = {}

    def capture(render, silent):
        captured["render"] = render
        kahani_short.stub_renderer(render, silent)

    with tempfile.TemporaryDirectory() as scratch:
        kahani_short.produce(plan, Path(scratch) / "p", sources=json.loads(args.sources.read_text(encoding="utf-8")) if args.sources else SOURCES, tts=fake_tts, renderer=capture, width=270, height=480)
    render = captured["render"]
    project = args.out / "still-project"
    shutil.rmtree(project, ignore_errors=True)
    (project / "assets" / "fonts").mkdir(parents=True)
    (project / "data").mkdir()
    (project / "data" / "timeline.json").write_text(json.dumps(hf.reel_timeline(render), ensure_ascii=False), encoding="utf-8")
    (project / "data" / "beats.json").write_text(json.dumps(hf.reel_beats(plan), ensure_ascii=False), encoding="utf-8")
    for name in captions.FONT_FILES.values():
        shutil.copy(captions.FONT_DIR / name, project / "assets" / "fonts" / name)
    env = {**os.environ, "ENTRY": "reel-entry.tsx", "NODE_PATH": args.node_path, "ESBUILD_PATH": str(Path(args.node_path) / "esbuild")}
    subprocess.run(["node", str(hf.SPIKE / "build.mjs"), str(hf.DEFAULT_REEL_SRC), str(project / "data/timeline.json"), str(project / "assets/scene.js"),
                    str(project / "data/beats.json")], check=True, env=env, capture_output=True)
    fonts = "\n".join(f"@font-face{{font-family:'{captions.FONT_FAMILY}';font-weight:{w};src:url('assets/fonts/{n}') format('truetype');}}" for w, n in captions.FONT_FILES.items())
    for t in args.times:
        page = project / f"still-{t}.html"
        page.write_text(f"""<!doctype html><meta charset=utf-8><style>{fonts}*{{margin:0}}html,body{{width:1080px;height:1920px;overflow:hidden;background:#000}}#stage{{position:absolute;inset:0}}</style>
<div id="stage"></div><script src="assets/scene.js"></script><script>document.fonts.load("700 96px NotoDev").then(function(){{window.kahaniDraw({t});document.title="ready";}});</script>""", encoding="utf-8")
        png = (args.out / f"still-{t}.png").resolve()
        png.unlink(missing_ok=True)  # a stale file from an earlier run must not count as done
        profile = Path(tempfile.mkdtemp(prefix="kahani-still-chrome-"))
        proc = subprocess.Popen(["chromium", "--headless=new", "--no-sandbox", "--disable-gpu", f"--user-data-dir={profile}", "--window-size=1080,1920",
                                 "--virtual-time-budget=4000", f"--screenshot={png}", f"file://{page.resolve()}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        try:
            # /usr/bin/chromium is a wrapper that forks: wait for the file, not for the process
            deadline = time.monotonic() + 150
            while time.monotonic() < deadline and not (png.is_file() and png.stat().st_size > 1000):
                time.sleep(0.5)
            if not png.is_file():
                raise SystemExit(f"Chromium did not write {png}")
            time.sleep(0.5)
        finally:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            shutil.rmtree(profile, ignore_errors=True)
        print(png)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
