#!/usr/bin/env python3
"""Check forced word starts against the voice stem's own energy onsets (T7 evidence).

    PYTHONPATH=src python scripts/kahani_alignment_check.py <short dir> --json out.json

For every word that follows a clear pause (at least 100 ms below -48 dBFS right before it) the true onset is the first 10 ms frame, after that
silence began, whose level exceeds -38 dBFS. The error is the aligned start minus that onset. This is an automatic stand-in for a hand-checked
set: it only covers words after pauses (sentence starts and some commas), not words inside a flowing phrase.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

FRAME = 0.01


def levels(voice: np.ndarray, rate: int) -> np.ndarray:
    hop = int(rate * FRAME)
    frames = len(voice) // hop
    shaped = voice[: frames * hop].reshape(frames, hop)
    return 10 * np.log10(np.maximum(np.mean(shaped ** 2, axis=1), 1e-12))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--json", type=Path, required=True, dest="out")
    args = parser.parse_args()
    voice, rate = sf.read(args.folder / "reference" / "mix" / "voice.wav", dtype="float32")
    timeline = json.loads((args.folder / "timeline.json").read_text(encoding="utf-8"))
    level = levels(voice, rate)
    rows = []
    for word in timeline["words"]:
        frame = int(word["start"] / FRAME)
        window = level[max(0, frame - 25): frame + 3]
        quiet = np.flatnonzero(window[:-3] < -48)
        if len(quiet) < 10:
            continue                                   # not preceded by a clear 100 ms pause
        began = max(0, frame - 25) + int(quiet[0])
        rises = np.flatnonzero(level[began: began + 60] > -38)
        if not len(rises):
            continue
        onset = (began + int(rises[0])) * FRAME
        rows.append({"word": word["word"], "aligned_start": word["start"], "energy_onset": round(onset, 3), "error_ms": round(1000 * (word["start"] - onset), 1)})
    errors = [abs(r["error_ms"]) for r in rows]
    report = {"words_checked": len(rows), "median_abs_error_ms": round(statistics.median(errors), 1) if errors else None,
              "p90_abs_error_ms": round(float(np.percentile(errors, 90)), 1) if errors else None,
              "max_abs_error_ms": max(errors) if errors else None, "alignment": timeline.get("alignment"), "rows": rows}
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print({k: v for k, v in report.items() if k != "rows"})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
