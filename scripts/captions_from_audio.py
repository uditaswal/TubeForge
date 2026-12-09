#!/usr/bin/env python3
"""SRT for finished videos that have no script or word timing, by local speech recognition (faster-whisper small, CPU int8, no network).

    PYTHONPATH=src .venv-benchmark/bin/python scripts/captions_from_audio.py JOB_PREFIX [JOB_PREFIX ...] [--out data/captions-auto] [--language hi]

One video at a time (refuses when MemAvailable < 1 GiB). Writes OUT/<job>/captions.srt and OUT/<job>/captions.json (language, probability) and prints the
manifest lines for scripts/attach_generation_files.py. The text is a machine transcript: Hindi in particular can be wrong, so the files are attached
as drafts and the Generations note says so; proof-read before uploading.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def mem_gib() -> float:
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) / 1048576
    return 0.0


def stamp(t: float) -> str:
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def cues(segments, per: int = 7):
    out = []
    for seg in segments:
        words = seg.words or []
        if not words:
            out.append((seg.start, seg.end, seg.text.strip()))
            continue
        for i in range(0, len(words), per):
            chunk = words[i:i + per]
            out.append((chunk[0].start, chunk[-1].end, "".join(w.word for w in chunk).strip()))
    return [c for c in out if c[2]]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("jobs", nargs="+")
    ap.add_argument("--out", type=Path, default=ROOT / "data/captions-auto")
    ap.add_argument("--language", default=None)
    a = ap.parse_args()
    if mem_gib() < 1.0:
        print("MemAvailable < 1 GiB; free memory first", file=sys.stderr)
        return 2
    from faster_whisper import WhisperModel
    from tubeforge.media.word_timing import decode_16k
    snaps = sorted((ROOT / "data/benchmark/models/models--Systran--faster-whisper-small/snapshots").glob("*/model.bin"))
    if not snaps:
        print("whisper-small model not found under data/benchmark/models", file=sys.stderr)
        return 2
    model = WhisperModel(str(snaps[-1].parent), device="cpu", compute_type="int8", cpu_threads=2, local_files_only=True)
    db = sqlite3.connect(f"file:{ROOT / 'data/tubeforge.db'}?mode=ro", uri=True)
    manifest = []
    for prefix in a.jobs:
        rows = db.execute("select job_id, path from artifacts where job_id like ? and name='final'", (prefix + "%",)).fetchall()
        if len(rows) != 1:
            print(f"{prefix}: {len(rows)} finals, skipped")
            continue
        job, path = rows[0]
        target = a.out / job
        target.mkdir(parents=True, exist_ok=True)
        segments, info = model.transcribe(decode_16k(ROOT / path), language=a.language, word_timestamps=True, vad_filter=True)
        segments = list(segments)
        items = cues(segments)
        (target / "captions.srt").write_text("\n".join(f"{i}\n{stamp(s)} --> {stamp(e)}\n{t}\n" for i, (s, e, t) in enumerate(items, 1)), encoding="utf-8")
        (target / "captions.json").write_text(json.dumps({"language": info.language, "probability": round(info.language_probability, 3), "cues": len(items)}), encoding="utf-8")
        print(job[:8], info.language, round(info.language_probability, 2), len(items), "cues", flush=True)
        if items:
            manifest.append({"job_id": job, "files": {"captions": str((target / "captions.srt").relative_to(ROOT))}})
    (a.out / "manifest.json").write_text(json.dumps({"jobs": manifest}, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
