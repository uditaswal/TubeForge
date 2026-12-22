"""Run every stage for one episode, resumable: a stage whose outputs exist is skipped.

    PYTHONPATH=src python -m scripts.series.run_episode data/series/mahabharata/ep01 [--from video] [--redo audio]
        [--model <faster-whisper snapshot dir>] [--max-chars 800] [--max-images 7] [--plan]

Order: voice (Google Chirp 3 HD, cached) -> stills (Codex image provider, image library reuse) -> thumbnail -> video -> audio -> qa.
`--redo STEP` renames that stage's outputs to `<name>.old-<timestamp>` (nothing is deleted) and runs it again. `--plan` prints what would
run. Never publishes. Writes epNN/report.json with each stage's status, seconds and command.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

from scripts.series.episode_spec import load_episode, video_work_lock

PY = sys.executable
STAGES = ("voice", "stills", "thumbnail", "video", "audio", "qa")


def outputs(stage: str, ep) -> list[Path]:
    d = ep.directory
    ids = [s["id"] for s in ep.data["stills"]]
    return {"voice": [d / "work/voice.npy", d / "work/voice.json"],
            "stills": [d / "stills" / f"{i}.png" for i in ids],
            "thumbnail": [d / "thumb_1280x720.jpg", d / "thumb_1080x1920.jpg"],
            "video": [d / "work/video.mp4", d / "work/cuts.json", d / "work/video-filter.txt", d / "work/timeline.json"],
            "audio": [d / "work/final.wav", d / "final.mp4"],
            "qa": [d / "qa/report.json", d / "qa/contact.png"]}[stage]


def command(stage: str, folder: Path, a) -> list[str]:
    base = [PY, "-m", f"scripts.series.{ {'voice': 'make_voice', 'stills': 'make_stills', 'thumbnail': 'make_thumbnail', 'video': 'make_video', 'audio': 'make_audio', 'qa': 'qa_episode'}[stage] }", str(folder)]
    extra = {"voice": ["--provider", a.provider, "--max-chars", str(a.max_chars)],
             "stills": ["--yes", "--max-images", str(a.max_images)],
             "thumbnail": [],
             "video": ["--fps", str(a.fps)] + (["--model", str(a.model)] if a.model else []) + (["--living"] if a.living else []) + (["--classic"] if a.classic else []),
             "audio": [],
             "qa": (["--model", str(a.model)] if a.model else [])}[stage]
    return base + extra


def done(stage: str, ep) -> bool:
    """Return True if all outputs for ``stage`` exist and are non-empty.

    For ``video``:
    - Returns False whenever ``work/.video-promoting`` exists (interrupted promotion).
    - If ``work/video.done.json`` exists, validates that it is a readable JSON object naming all 4 outputs.
    - Legacy compatibility: episodes rendered before ``video.done.json`` was introduced (no ``video.done.json``
      and no ``.video-promoting``) are considered complete when all 4 video outputs exist and are non-empty.
    """
    if stage == "video":
        work = ep.directory / "work"
        if (work / ".video-promoting").exists():
            return False
        done_marker = work / "video.done.json"
        if done_marker.exists():
            try:
                meta = json.loads(done_marker.read_text(encoding="utf-8"))
                expected = {p.name for p in outputs("video", ep)}
                if not isinstance(meta, dict) or not expected.issubset(set(meta.get("files") or [])):
                    return False
            except (OSError, ValueError, TypeError):
                return False
    return all(p.is_file() and p.stat().st_size > 0 for p in outputs(stage, ep))


def set_aside(stage: str, ep) -> None:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    if stage == "video":
        work = ep.directory / "work"
        if not work.exists():
            return
        with video_work_lock(work):
            targets = list(outputs(stage, ep)) + [work / "video.done.json"]
            for p in targets:
                if p.exists():
                    p.rename(p.with_name(f"{p.name}.old-{stamp}"))
            for stale in (work / ".video-promoting", work / "video.done.json.part"):
                if stale.exists():
                    stale.unlink()
        return
    for p in outputs(stage, ep):
        if p.exists():
            p.rename(p.with_name(f"{p.name}.old-{stamp}"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("episode", type=Path)
    ap.add_argument("--from", dest="start", choices=STAGES, default="voice")
    ap.add_argument("--redo", choices=STAGES, action="append", default=[])
    ap.add_argument("--model", type=Path)
    ap.add_argument("--provider", choices=("chirp", "gemini", "kokoro", "synthetic"), default="chirp")
    ap.add_argument("--fps", type=int, default=30, choices=(24, 30))
    ap.add_argument("--max-chars", type=int, default=800)
    ap.add_argument("--max-images", type=int, default=7)
    ap.add_argument("--living", action="store_true")
    ap.add_argument("--classic", action="store_true")
    ap.add_argument("--plan", action="store_true")
    a = ap.parse_args(argv)
    ep = load_episode(a.episode)
    report_path = ep.directory / "report.json"
    report = json.loads(report_path.read_text()) if report_path.is_file() else {"stages": {}}
    for stage in STAGES[STAGES.index(a.start):]:
        if stage in a.redo and not a.plan:
            set_aside(stage, ep)
        if done(stage, ep):
            print(f"{stage}: done, skipped")
            report["stages"].setdefault(stage, {"status": "skipped (outputs exist)"})
            continue
        cmd = command(stage, ep.directory, a)
        print(f"{stage}: {'would run' if a.plan else 'running'}: {' '.join(cmd[1:])}", flush=True)
        if a.plan:
            continue
        t0 = time.time()
        code = subprocess.run(cmd).returncode
        report["stages"][stage] = {"status": "ok" if code == 0 else f"failed ({code})", "seconds": round(time.time() - t0, 1), "command": cmd[2:]}
        report_path.write_text(json.dumps(report, indent=1))
        if code:
            print(f"{stage} failed with exit code {code}; fix it and run again (finished stages are skipped).")
            return code
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
