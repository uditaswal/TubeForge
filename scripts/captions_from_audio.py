#!/usr/bin/env python3
"""SRT for finished videos that have no script or word timing, by local speech recognition (faster-whisper small, CPU int8, no network).

    PYTHONPATH=src .venv-benchmark/bin/python scripts/captions_from_audio.py JOB_PREFIX [JOB_PREFIX ...] [--out data/captions-auto] [--language hi]

One video at a time (refuses when MemAvailable < 1 GiB). Writes OUT/<job>/captions.srt and OUT/<job>/captions.json (language, probability) and prints the
manifest lines for scripts/attach_generation_files.py. Without a content package the text is a machine transcript (Hindi in particular can be wrong): proof-read before uploading.
With one (batch jobs) the approved narration is used and only the timing inside the speech span is estimated.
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


def package_narration(db, job: str) -> list[str]:
    """Approved narration of a batch job (content_package.script_sections), or []: exact text beats a machine transcript, especially in Hindi."""
    row = db.execute("select path from artifacts where job_id=? and name='content_package'", (job,)).fetchone()
    if not row or not (ROOT / row[0]).is_file():
        return []
    try:
        sections = json.loads((ROOT / row[0]).read_text(encoding="utf-8")).get("script_sections") or []
    except ValueError:
        return []
    return [str(x.get("narration", "")).strip() for x in sections if str(x.get("narration", "")).strip()]


def cues_from_text(lines: list[str], start: float, end: float, per: int = 6):
    """Approved words spread over the measured speech span (first to last recognised word) in proportion to their length: the text is exact, the timing inside the span is an estimate."""
    words = [w for line in lines for w in line.split()]
    chunks = [words[i:i + per] for i in range(0, len(words), per)]
    if len(chunks) > 1 and len(chunks[-1]) < 3:
        chunks[-2] += chunks.pop()
    weights = [sum(len(w) + 1 for w in c) for c in chunks]
    total, pos, out = float(sum(weights)) or 1.0, 0.0, []
    for c, w in zip(chunks, weights):
        out.append((start + (end - start) * pos / total, start + (end - start) * (pos + w) / total, " ".join(c)))
        pos += w
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("jobs", nargs="+")
    ap.add_argument("--out", type=Path, default=ROOT / "data/captions-auto")
    ap.add_argument("--language", default=None)
    a = ap.parse_args()
    a.out = a.out.absolute()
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
        text_source = "machine transcript"
        narration = package_narration(db, job)
        if narration and items:
            items = cues_from_text(narration, items[0][0], items[-1][1])
            text_source = "approved script text, estimated timing inside the measured speech span"
        (target / "captions.srt").write_text("\n".join(f"{i}\n{stamp(s)} --> {stamp(e)}\n{t}\n" for i, (s, e, t) in enumerate(items, 1)), encoding="utf-8")
        (target / "captions.json").write_text(json.dumps({"language": info.language, "probability": round(info.language_probability, 3), "cues": len(items), "text": text_source}), encoding="utf-8")
        print(job[:8], info.language, round(info.language_probability, 2), len(items), "cues", text_source, flush=True)
        if items:
            manifest.append({"job_id": job, "files": {"captions": str(target / "captions.srt")}})
    (a.out / "manifest.json").write_text(json.dumps({"jobs": manifest}, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
