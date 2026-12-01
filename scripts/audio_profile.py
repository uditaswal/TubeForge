#!/usr/bin/env python3
"""Measure a finished mix and compare it with the reference reel's profile (docs/reference-audio-profile.json).

    python scripts/audio_profile.py path/to/mix.wav                      # prints the profile and the differences from the reference
    python scripts/audio_profile.py ref.mp3 --json out.json              # write a profile (this is how the reference file was made)
    python scripts/audio_profile.py mix.wav --words 148                  # adds words per second (give the spoken word count)

It measures; it cannot hear. Loudness, level steadiness, where the energy sits, the closing beat (silence, then a hit) and the share of the
runtime spent in silence are numbers a render can match or miss; whether it *sounds* right still needs a person. Needs ffmpeg, numpy, soundfile.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

REPO = Path(__file__).resolve().parents[1]
BANDS = (("sub_40_120", 40, 120), ("low_120_250", 120, 250), ("lowmid_250_500", 250, 500), ("mid_500_2k", 500, 2000), ("presence_2k_6k", 2000, 6000), ("air_6k_16k", 6000, 16000))
CLOSING_SILENCE_DB = -60.0


def rms_db(a: np.ndarray) -> float:
    return float(20 * np.log10(np.sqrt(np.mean(a ** 2)) + 1e-9)) if len(a) else -180.0


def ebur128(path: Path) -> dict:
    out = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-i", str(path), "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True).stderr
    summary = out[out.rfind("Summary:"):]
    pick = lambda key: float(re.search(rf"{key}:\s+(-?[\d.]+)", summary).group(1))
    return {"lufs": pick("I"), "lra": pick("LRA"), "true_peak_db": pick("Peak")}


def closing_beat(mono: np.ndarray, rate: int) -> dict | None:
    """The final hit after a true-silence beat, if there is one: silence seconds before it, its peak and where its energy sits."""
    win = int(0.01 * rate)
    n = len(mono) // win
    env = np.array([rms_db(mono[i * win:(i + 1) * win]) for i in range(n)])
    loud = np.where(env > -30)[0]
    if not len(loud):
        return None
    # the last loud region that follows a silent run of at least 0.2 s
    quiet = env < CLOSING_SILENCE_DB
    end = loud[-1]
    start = end
    while start > 0 and env[start - 1] > -50:
        start -= 1
    run = 0
    i = start - 1
    while i >= 0 and quiet[i]:
        run += 1
        i -= 1
    if run * 0.01 < 0.2:
        return None
    hit = mono[start * win:(end + 1) * win]
    spectrum = np.abs(np.fft.rfft(hit * np.hanning(len(hit)))) ** 2
    freqs = np.fft.rfftfreq(len(hit), 1 / rate)
    return {"silence_before_s": round(run * 0.01, 2), "hit_start_s": round(start * 0.01, 2), "hit_seconds": round((end - start + 1) * 0.01, 2),
            "hit_peak": round(float(np.max(np.abs(hit))), 3), "hit_centroid_hz": round(float((freqs * spectrum).sum() / spectrum.sum())),
            "hit_share_under_200hz": round(float(spectrum[freqs < 200].sum() / spectrum.sum()), 3)}


def profile(path: Path, words: int | None = None) -> dict:
    with tempfile.TemporaryDirectory() as folder:
        wav = Path(folder) / "m.wav"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(path), "-ar", "48000", str(wav)], check=True)
        data, rate = sf.read(wav, dtype="float32")
    mono = data.mean(1) if data.ndim > 1 else data
    beat = closing_beat(mono, rate)
    body = mono[: int((beat["hit_start_s"] - beat["silence_before_s"]) * rate)] if beat else mono
    spectrum = np.abs(np.fft.rfft(body * np.hanning(len(body)))) ** 2
    freqs = np.fft.rfftfreq(len(body), 1 / rate)
    total = spectrum[(freqs >= 40) & (freqs < 16000)].sum()
    seconds = [rms_db(body[i * rate:(i + 1) * rate]) for i in range(2, int(len(body) / rate) - 2)]
    side = data[:, 0] - data[:, 1] if data.ndim > 1 and data.shape[1] > 1 else None
    result = {"seconds": round(len(mono) / rate, 2), "body_seconds": round(len(body) / rate, 2), **{k: round(v, 2) for k, v in ebur128(path).items()},
              "bands_percent": {name: round(100 * float(spectrum[(freqs >= lo) & (freqs < hi)].sum() / total), 1) for name, lo, hi in BANDS},
              "level_std_db": round(float(np.std(seconds)), 2) if seconds else None, "mean_level_db": round(float(np.mean(seconds)), 1) if seconds else None,
              "side_below_mid_db": round(rms_db(mono) - rms_db(side), 1) if side is not None else None, "closing": beat}
    if words:
        result["words"], result["words_per_second"] = words, round(words / result["body_seconds"], 2)
    return result


def compare(measured: dict, reference: dict) -> list[str]:
    lines = []
    def row(label, a, b, unit="", tolerance=None):
        if a is None or b is None:
            return
        flag = "" if tolerance is None or abs(a - b) <= tolerance else "   <-- differs"
        lines.append(f"{label:34s} {a:>9}{unit:4s} reference {b:>9}{unit}{flag}")
    row("integrated loudness", measured["lufs"], reference["lufs"], " LU", 1.0)
    row("loudness range", measured["lra"], reference["lra"], " LU", 2.0)
    row("speech-section level steadiness", measured["level_std_db"], reference["level_std_db"], " dB", 1.0)
    for name in measured["bands_percent"]:
        row(f"energy share {name}", measured["bands_percent"][name], reference["bands_percent"][name], " %", 6.0)
    row("words per second", measured.get("words_per_second"), reference.get("words_per_second"), "", 0.4)
    a, b = measured.get("closing"), reference.get("closing")
    lines.append(f"{'closing beat (silence, then a hit)':34s} {'present' if a else 'ABSENT':>9}     reference {'present' if b else 'absent':>9}" + ("" if bool(a) == bool(b) else "   <-- differs"))
    if a and b:
        row("  silence before the hit", a["silence_before_s"], b["silence_before_s"], " s", 0.4)
        row("  hit centre of energy", a["hit_centroid_hz"], b["hit_centroid_hz"], " Hz", 40)
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("audio", type=Path)
    parser.add_argument("--json", type=Path, help="write the measured profile here")
    parser.add_argument("--words", type=int, help="spoken word count, to report words per second")
    parser.add_argument("--reference", type=Path, default=REPO / "docs" / "reference-audio-profile.json")
    args = parser.parse_args()
    measured = profile(args.audio, args.words)
    print(json.dumps(measured, indent=1))
    if args.json:
        args.json.write_text(json.dumps(measured, indent=1) + "\n")
    elif args.reference.is_file():
        print("\ncompared with the reference reel:")
        print("\n".join(compare(measured, json.loads(args.reference.read_text()))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
