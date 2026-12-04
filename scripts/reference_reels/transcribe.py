#!/usr/bin/env python3
"""Sequential faster-whisper transcript of reference reels (one at a time, int8, 2 threads).

Writes <dir>/<id>/transcript.json with segments (start, end, text) and word times.
Heavy: refuses if MemAvailable < 1 GiB. Run with PYTHONPATH=src from the main checkout venv.
"""
from __future__ import annotations
import argparse, json, sys, time
from pathlib import Path


def mem_available_gib() -> float:
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) / 1048576
    return 0.0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True, type=Path)
    ap.add_argument("--model", required=True, help="faster-whisper model name or local path")
    ap.add_argument("--ids", nargs="*")
    ap.add_argument("--language", default="auto", help="auto = detect per reel (Hindi/Hinglish and English both work); or a code like hi/en")
    a = ap.parse_args()
    if mem_available_gib() < 1.0:
        print("MemAvailable < 1 GiB; free memory first", file=sys.stderr)
        return 2
    from faster_whisper import WhisperModel
    from tubeforge.media.word_timing import decode_16k
    model = WhisperModel(a.model, device="cpu", compute_type="int8", cpu_threads=2)
    ids = a.ids or sorted(p.stem for p in a.dir.glob("*.mp4"))
    for rid in ids:
        out = a.dir / rid / "transcript.json"
        if out.exists():
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        t0 = time.time()
        segs, info = model.transcribe(decode_16k(a.dir / f"{rid}.mp4"), language=None if a.language == "auto" else a.language, word_timestamps=True, vad_filter=False)
        data = {"id": rid, "language": info.language, "duration": info.duration, "segments": [
            {"start": s.start, "end": s.end, "text": s.text.strip(),
             "words": [{"w": w.word, "s": w.start, "e": w.end} for w in (s.words or [])]} for s in segs]}
        out.write_text(json.dumps(data, ensure_ascii=False, indent=1))
        print(rid, f"{time.time() - t0:.0f}s", len(data["segments"]), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
