#!/usr/bin/env python3
"""T4 spike: render reel scene 4 in HyperFrames from the reel's own TSX and compare with the Remotion reel's frames.

    PYTHONPATH=src NODE_PATH=<dir with esbuild, react, react-dom> HYPERFRAMES_BIN=<hyperframes> \
        python scripts/kahani_hf_spike.py --reel-video final.mp4 --out artifacts/review/kahani-t4

Writes the HyperFrames project, renders it, records seconds of render time per video second, and builds a side-by-side sheet
(Remotion on the left, HyperFrames on the right) at 0.5, 2, 4 and 6 s into the scene.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from tubeforge.rendering.hyperframes_proto import cli  # noqa: E402

ASSETS = REPO / "src/tubeforge/assets/hyperframes"
SPIKE = ASSETS / "kahani" / "spike"
REEL_SRC = REPO / "reels/rani-lakshmibai/src"
TIMELINE = REPO / "tests/fixtures/kahani/rani_timeline.json"
SAMPLE_TIMES = (0.5, 2.0, 4.0, 6.0)
W, H, FPS = 1080, 1920, 30

INDEX_HTML = """<!doctype html>
<html lang="hi"><head><meta charset="UTF-8"/><meta name="viewport" content="width=1080, height=1920"/>
<script src="assets/gsap.min.js"></script>
<style>*{margin:0;padding:0;box-sizing:border-box}html,body{width:1080px;height:1920px;overflow:hidden;background:#000}
#root{position:relative;width:1080px;height:1920px;overflow:hidden}#stage{position:absolute;inset:0}</style></head>
<body>
<div id="root" class="clip" data-composition-id="kahani-scene4" data-start="0" data-duration="%(duration).3f" data-width="1080" data-height="1920" data-fps="30">
  <div id="stage" class="clip" data-start="0" data-duration="%(duration).3f" data-track-index="1"></div>
</div>
<script src="assets/scene.js"></script>
<script>
(function () {
  window.__timelines = window.__timelines || {};
  var proxy = { t: 0 };
  var tl = gsap.timeline({ paused: true });
  // One tween from 0 to the end: every seek calls onUpdate with the exact time, and the scene is a pure function of it.
  tl.to(proxy, { t: %(duration).3f, duration: %(duration).3f, ease: "none", onUpdate: function () { window.kahaniDraw(proxy.t); } }, 0);
  window.__timelines["kahani-scene4"] = tl;
  tl.seek(0);
})();
</script></body></html>
"""


def run(command: list[str], **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run(command, check=True, capture_output=True, text=True, **kwargs)


def build_project(project: Path, duration: float) -> None:
    (project / "assets").mkdir(parents=True, exist_ok=True)
    shutil.copy(ASSETS / "gsap.min.js", project / "assets" / "gsap.min.js")
    run(["node", str(SPIKE / "build.mjs"), str(REEL_SRC), str(TIMELINE), str(project / "assets" / "scene.js")])
    (project / "index.html").write_text(INDEX_HTML % {"duration": duration}, encoding="utf-8")
    (project / "hyperframes.json").write_text(json.dumps({
        "$schema": "https://hyperframes.heygen.com/schema/hyperframes.json",
        "paths": {"blocks": "compositions", "components": "compositions/components", "assets": "assets"},
        "media": {"autoProxy": False},
    }, indent=2), encoding="utf-8")


def frame_at(video: Path, seconds: float, target: Path, ffmpeg: str = "ffmpeg") -> None:
    run([ffmpeg, "-y", "-v", "error", "-ss", f"{seconds:.3f}", "-i", str(video), "-frames:v", "1", "-vf", f"scale={W // 2}:{H // 2}", str(target)])


def stop_helpers() -> None:
    """`hyperframes check` leaves a warm-check helper (and its headless Chrome) running for up to 5 minutes: stop it, we started it."""
    subprocess.run(["pkill", "-f", "hyperframes/dist/warmCheck"], check=False)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reel-video", type=Path, required=True, help="the Remotion reel's final.mp4")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--hyperframes", default=os.environ.get("HYPERFRAMES_BIN", "hyperframes"))
    parser.add_argument("--quality", default="draft")
    parser.add_argument("--seconds", type=float, default=6.5, help="seconds of the scene to render")
    args = parser.parse_args()
    timeline = json.loads(TIMELINE.read_text(encoding="utf-8"))["scenes"][3]
    scene_start = timeline["from"] / FPS
    args.out.mkdir(parents=True, exist_ok=True)
    project = args.out / "project"
    if project.exists():
        shutil.rmtree(project)
    build_project(project, args.seconds)
    report: dict = {"scene": 4, "scene_start_s": scene_start, "duration_s": args.seconds, "quality": args.quality}
    started = time.monotonic()
    try:
        report["check"] = cli.check(project, hyperframes_bin=args.hyperframes, timeout=300)
    finally:
        stop_helpers()
    report["check_seconds"] = round(time.monotonic() - started, 1)
    started = time.monotonic()
    video = args.out / "scene4-hyperframes.mp4"
    cli.render(project, video, quality=args.quality, hyperframes_bin=args.hyperframes, timeout=1800, workers=1)
    report["render_seconds"] = round(time.monotonic() - started, 1)
    report["render_seconds_per_video_second"] = round(report["render_seconds"] / args.seconds, 2)
    frames = args.out / "frames"
    frames.mkdir(exist_ok=True)
    for t in SAMPLE_TIMES:
        frame_at(args.reel_video, scene_start + t, frames / f"remotion-{t}.png")
        frame_at(video, t, frames / f"hyperframes-{t}.png")
    (args.out / "report.json").write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "check"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
