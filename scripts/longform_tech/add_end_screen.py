#!/usr/bin/env python3
"""Add the end card to an already rendered long-form video without redrawing the whole film (docs/longform-tech.md#end-screen-10-s).

    PYTHONPATH=src .venv-benchmark/bin/python scripts/longform_tech/add_end_screen.py config/longform-tech/<slug> data/longform-tech/<slug>

    ... --replace     swap an existing end card (for example the old 10 s one) for the current one

Needs spec ``end_screen``. Pads voice.wav with silence, appends an ``endscreen`` scene to timeline.json, renders only the tail, joins it to
video.mp4 (same encoder settings, lossless join), rebuilds the audio master with the longer bed and muxes. The previous video, timeline, voice,
master and final are kept as ``*-pre-endscreen.*``. Safe to re-run: it stops if the timeline already has the end card, unless ``--replace`` is given. ``--replace`` cuts the video at the last
keyframe before the old card, draws the rest again with the current kit and keeps the previous files as ``*-pre-replace.*``.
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


def without_end_screen(timeline: dict) -> float:
    """Remove the final end card from ``timeline`` and return where the narration part ends."""
    last = timeline["scenes"].pop()
    if last["kind"] != "endscreen":
        raise SystemExit("the timeline has no end card to replace")
    timeline["total"] = last["a"]
    timeline.pop("end_screen", None)
    return last["a"]


def keyframe_at_or_before(video: Path, seconds: float) -> int:
    """Frame number of the last keyframe at or before ``seconds``: the stream can be cut there without re-encoding."""
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=pts_time,flags", "-of", "csv=p=0", str(video)],
                         check=True, capture_output=True, text=True).stdout
    keys = [float(row.split(",")[0]) for row in out.splitlines() if "K" in row.partition(",")[2]]
    return round(max((t for t in keys if t <= seconds + 1e-3), default=0.0) * lf.FPS)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("work", type=Path)
    ap.add_argument("--music-root", action="append", type=Path, default=[])
    ap.add_argument("--replace", action="store_true", help="swap the existing end card for the current one")
    a = ap.parse_args(argv)
    spec = json.loads((a.folder / "spec.json").read_text(encoding="utf-8"))
    tail = lf.end_screen_seconds(spec)
    if not tail:
        raise SystemExit("spec has no end_screen")
    work = a.work.resolve()
    timeline = json.loads((work / "timeline.json").read_text(encoding="utf-8"))
    has_card = any(s["kind"] == "endscreen" for s in timeline["scenes"])
    if has_card and not a.replace:
        raise SystemExit("timeline already has the end card (use --replace to swap it)")
    if a.replace and not has_card:
        raise SystemExit("the timeline has no end card to replace")
    label = "pre-replace" if a.replace else "pre-endscreen"
    for name in ("video.mp4", "timeline.json", "voice.wav", "master.wav", "final.mp4"):
        src = work / name
        if src.is_file() and not (work / f"{src.stem}-{label}{src.suffix}").exists():
            shutil.copy2(src, work / f"{src.stem}-{label}{src.suffix}")
    old_total = without_end_screen(timeline) if a.replace else timeline["total"]
    import numpy as np
    import soundfile as sf
    voice, _ = lf.read_wav(work / "voice.wav")
    if a.replace:
        voice = voice[: int(round(old_total * 48000))]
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
    head, start = work / f"video-{label}.mp4", old_total
    if a.replace:  # the old card is inside the stream: keep whole frames up to a keyframe and draw everything after it again
        cut = keyframe_at_or_before(head, old_total)
        head, start = work / "head.mp4", cut / lf.FPS
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(work / f"video-{label}.mp4"), "-map", "0:v:0", "-frames:v", str(cut),
                        "-c", "copy", str(head)], check=True)
    frames.render_frames(page, timeline, tail_mp4, width=1920, height=1080, crf=16, start=start, end=timeline["total"], log=print)
    listing = work / "join.txt"
    listing.write_text(f"file '{head.name}'\nfile '{tail_mp4.name}'\n", encoding="utf-8")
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
