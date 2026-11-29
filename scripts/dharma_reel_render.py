#!/usr/bin/env python3
"""Render the drawn (Rani-style) version of a Dharma Darpan reel: reels/dharma-darpan/src through HyperFrames, muxed with the mastered mix.

Scene timings and the audio come from an earlier `docu_make.py render` of the same plan (so both versions share narration, music and length):

    PYTHONPATH=src .venv-benchmark/bin/python scripts/dharma_reel_render.py --run data/docu/dharma01 --out data/docu/dharma01/drawn \
        --node-path ~/tmp/kahani-spike/node_modules --hyperframes ~/tmp/kahani-spike/node_modules/.bin/hyperframes
Run through scripts/with_disk_tmp.sh; one Chromium capture at a time (see AGENTS.md).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from tubeforge.rendering.hyperframes_proto import cli  # noqa: E402
from tubeforge.rendering.kahani import captions, hyperframes_renderer as hf  # noqa: E402

FPS = 30
OVERLAP = 12


def project_timeline(run: Path) -> tuple[dict, float]:
    data = json.loads((run / "timeline.json").read_text(encoding="utf-8"))
    duration = float(data["duration"])
    plan = json.loads((run / "plan.json").read_text(encoding="utf-8"))
    ids = [scene["id"] for chapter in plan["chapters"] for scene in chapter["scenes"]]
    starts = [round(data["scene_starts"][i] * FPS) for i in ids]
    starts[0] = 0
    total = round(duration * FPS)
    scenes = [{"id": n + 1, "from": start, "to": starts[n + 1] if n + 1 < len(starts) else total} for n, start in enumerate(starts)]
    return {"fps": FPS, "totalFrames": total, "overlap": OVERLAP, "scenes": scenes}, duration


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", type=Path, required=True, help="a docu_make render folder (plan.json, timeline.json, mix.wav)")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--reel-src", type=Path, default=REPO / "reels" / "dharma-darpan" / "src")
    parser.add_argument("--node-path", default=os.environ.get("NODE_PATH", ""))
    parser.add_argument("--hyperframes", default=os.environ.get("HYPERFRAMES_BIN", "hyperframes"))
    parser.add_argument("--quality", default="draft", help="hyperframes quality (draft is 720x1280; the final pass uses standard)")
    parser.add_argument("--timeout", type=float, default=2400.0)
    parser.add_argument("--build-only", action="store_true", help="bundle the page and stop (for stills; no Chromium capture)")
    args = parser.parse_args()
    args.out, args.run, args.reel_src = args.out.resolve(), args.run.resolve(), args.reel_src.resolve()

    timeline, duration = project_timeline(args.run)
    project = args.out / "hf-project"
    if project.exists():
        shutil.rmtree(project)
    (project / "assets" / "fonts").mkdir(parents=True)
    (project / "data").mkdir()
    (project / "data" / "timeline.json").write_text(json.dumps(timeline), encoding="utf-8")
    shutil.copy(hf.ASSETS / "gsap.min.js", project / "assets" / "gsap.min.js")
    for name in captions.FONT_FILES.values():
        shutil.copy(captions.FONT_DIR / name, project / "assets" / "fonts" / name)
    env = {**os.environ, "ENTRY": "reel-entry.tsx", "NODE_PATH": args.node_path, "ESBUILD_PATH": str(Path(args.node_path) / "esbuild")}
    build = cli._run(["node", str(hf.SPIKE / "build.mjs"), str(args.reel_src), str(project / "data" / "timeline.json"), str(project / "assets" / "scene.js")],
                     cwd=project, timeout=300, extra_env=env)
    if build.returncode:
        print(build.stdout[-3000:], build.stderr[:3000])
        return 2
    fonts = "\n".join(f"@font-face{{font-family:'{captions.FONT_FAMILY}';font-weight:{w};src:url('assets/fonts/{n}') format('truetype');}}" for w, n in captions.FONT_FILES.items())
    (project / "index.html").write_text(hf.INDEX_HTML % {"fonts": fonts, "duration": duration, "fps": FPS}, encoding="utf-8")
    (project / "hyperframes.json").write_text(json.dumps({"$schema": "https://hyperframes.heygen.com/schema/hyperframes.json",
                                                         "paths": {"blocks": "compositions", "components": "compositions/components", "assets": "assets"},
                                                         "media": {"autoProxy": False}}, indent=2), encoding="utf-8")
    if args.build_only:
        print(f"project: {project}")
        return 0
    silent = args.out / "silent.mp4"
    print("checking the page ...", flush=True)
    cli.check(project, hyperframes_bin=args.hyperframes, timeout=args.timeout)
    print(f"rendering {duration:.1f} s ({args.quality}) ...", flush=True)
    cli.render(project, silent, quality=args.quality, hyperframes_bin=args.hyperframes, timeout=args.timeout, workers=1)
    final = args.out / "final.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(silent), "-i", str(args.run / "mix.wav"), "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-shortest", "-movflags", "+faststart", str(final)], check=True, timeout=600)
    silent.unlink(missing_ok=True)
    print(f"final: {final}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
