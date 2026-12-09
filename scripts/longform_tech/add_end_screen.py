#!/usr/bin/env python3
"""Add the end card to an already rendered long-form video without redrawing the whole film (docs/longform-tech.md#end-screen-10-s).

    PYTHONPATH=src .venv-benchmark/bin/python scripts/longform_tech/add_end_screen.py config/longform-tech/<slug> data/longform-tech/<slug>

Needs spec ``end_screen``. Pads voice.wav with silence, appends an ``endscreen`` scene to timeline.json, renders only the tail, joins it to
video.mp4 (same encoder settings, lossless join), rebuilds the audio master with the longer bed and muxes. The previous video, timeline, voice,
master and final are kept as ``*-pre-endscreen.*``. Safe to re-run: it stops if the timeline already has the end card.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from tubeforge.pipeline import longform_tech as lf  # noqa: E402
from tubeforge.rendering.tech import frames  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("work", type=Path)
    ap.add_argument("--music-root", action="append", type=Path, default=[])
    a = ap.parse_args()
    spec = json.loads((a.folder / "spec.json").read_text(encoding="utf-8"))
    tail = lf.end_screen_seconds(spec)
    if not tail:
        raise SystemExit("spec has no end_screen")
    work = a.work.resolve()
    timeline = json.loads((work / "timeline.json").read_text(encoding="utf-8"))
    if any(s["kind"] == "endscreen" for s in timeline["scenes"]):
        raise SystemExit("timeline already has the end card")
    old_total = timeline["total"]
    for name in ("video.mp4", "timeline.json", "voice.wav", "master.wav", "final.mp4"):
        src = work / name
        if src.is_file() and not (work / f"{src.stem}-pre-endscreen{src.suffix}").exists():
            shutil.copy2(src, work / f"{src.stem}-pre-endscreen{src.suffix}")
    import numpy as np
    import soundfile as sf
    voice, _ = lf.read_wav(work / "voice.wav")
    voice = np.concatenate([voice, np.zeros(int(tail * 48000), dtype=voice.dtype)])
    sf.write(str(work / "voice.wav"), voice, 48000, subtype="PCM_16")
    timeline["scenes"].append({"i": len(timeline["scenes"]), "a": old_total, "b": round(old_total + tail, 3), "kind": "endscreen",
                               "p": {"h": spec.get("end_screen_headline", "Thanks for watching"), "sub": spec.get("end_screen_sub", f"Subscribe for more {spec.get('topic', 'tech')}")},
                               "ch": timeline["scenes"][-1]["ch"], "chTitle": ""})
    timeline["total"] = round(old_total + tail, 3)
    timeline["end_screen"] = tail
    (work / "timeline.json").write_text(json.dumps(timeline), encoding="utf-8")
    lf.copy_assets(ROOT, a.folder, work)
    page = frames.stage_page(ROOT / "src/tubeforge/rendering/tech/longform_kit.html", work, "kit.html",
                             {"BRAND": spec.get("brand", "ProtoTech"), "TOPIC": spec.get("topic", "Tech")})
    tail_mp4 = work / "tail.mp4"
    frames.render_frames(page, timeline, tail_mp4, width=1920, height=1080, crf=16, start=old_total, end=timeline["total"], log=print)
    listing = work / "join.txt"
    listing.write_text(f"file '{(work / 'video-pre-endscreen.mp4').name}'\nfile '{tail_mp4.name}'\n", encoding="utf-8")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", str(work / "video.mp4")], check=True)
    roots = a.music_root or [ROOT / "data/music"]
    report = lf.mix_audio(voice, timeline, spec, ROOT, roots, work)
    (work / "audio-report.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    from tubeforge.media import finish
    finish.mux(work / "video.mp4", work / "master.wav", work / "final.mp4", seconds=1800)
    qa = lf.check_final(work / "final.mp4", expected_seconds=timeline["total"])
    (work / "qa.json").write_text(json.dumps(qa, indent=1), encoding="utf-8")
    print("QA", qa["status"], "; ".join(f"{c['check']} {c['status']} ({c['detail']})" for c in qa["checks"]))
    return 0 if qa["status"] != "FAIL" else 1


if __name__ == "__main__":
    raise SystemExit(main())
