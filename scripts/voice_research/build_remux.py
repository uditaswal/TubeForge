"""Fit an audition to the original Shantanu picture and reconstructed backing."""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from fractions import Fraction
from pathlib import Path

import numpy as np
import soundfile as sf

from tubeforge.media import mastering, mix

from build_candidates import BASE_GAPS, polish

LAB = Path(__file__).resolve().parents[2] / "voice-lab"
PROOF = LAB.parent.parent / "Youtube_Video_Producer/data/proofs/shantanu_v2"
ORIGINAL = PROOF / "shantanu_ganga_v3.mp4"
CUE_INPUTS = LAB.parent.parent.parent.parent / "tmp/v2"


def run(*args: str) -> str:
    return subprocess.check_output(args, text=True)


def packet_fingerprint(path: Path) -> str:
    payload = run(
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_packets",
        "-show_data_hash", "sha256", "-show_entries",
        "packet=pts_time,dts_time,duration_time,size,flags,data_hash",
        "-of", "compact", str(path),
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def read_mono(path: Path, rate: int) -> np.ndarray:
    data, source_rate = sf.read(path, dtype="float32", always_2d=True)
    return mastering.resample_soxr(data.mean(axis=1), source_rate, rate)


def align(
    source: np.ndarray, target_samples: int, rate: int,
) -> tuple[np.ndarray, float]:
    # Remove synthesis padding but keep the breath and initial/final consonant edges.
    peak = np.max(np.abs(source), initial=0.0)
    if not np.isfinite(peak) or peak == 0:
        raise ValueError("silent or invalid narration line")
    loud = np.flatnonzero(np.abs(source) >= peak * 0.01)
    start = max(0, int(loud[0]) - round(0.04 * rate))
    end = min(len(source), int(loud[-1]) + round(0.09 * rate))
    trimmed = source[start:end]
    # The filter's actual duration depends on its overlap windows. Leave a
    # short margin, then retry at a correspondingly faster tempo if needed.
    margin = round(0.045 * rate)
    tempo = len(trimmed) / (target_samples - margin)
    fitted = mastering.ffmpeg_filter(trimmed, rate, f"atempo={tempo:.9f}")
    if len(fitted) > target_samples:
        tempo *= len(fitted) / (target_samples - margin)
        fitted = mastering.ffmpeg_filter(trimmed, rate, f"atempo={tempo:.9f}")
    if len(fitted) > target_samples:
        raise ValueError("voice line does not fit without cutting its ending")
    fade = min(round(0.005 * rate), len(fitted) // 2)
    if fade:
        fitted[:fade] *= np.linspace(0, 1, fade)
        fitted[-fade:] *= np.linspace(1, 0, fade)
    return np.pad(fitted, (0, target_samples - len(fitted))), tempo


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate")
    parser.add_argument("--polish", action="store_true", help="apply the research voice chain before fitting")
    args = parser.parse_args()
    work = LAB / "review"
    timing = json.loads((CUE_INPUTS / "voice.json").read_text())
    rate = timing["rate"]
    info = json.loads(run(
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=duration,time_base", "-of", "json", str(ORIGINAL),
    ))["streams"][0]
    duration = float(info["duration"])
    timescale = Fraction(info["time_base"]).denominator
    full = round(duration * rate)
    lines = LAB / "candidates" / args.candidate
    voice = np.zeros(full, dtype=np.float32)
    starts = timing["starts"]
    stops = starts[1:] + [duration]
    fits = []
    for number, (start, stop, gap) in enumerate(zip(starts, stops, BASE_GAPS, strict=True), 1):
        begin = round(start * rate)
        end = round((stop - gap) * rate)
        source = read_mono(lines / f"{number:02}.wav", rate)
        if args.polish:
            source = polish(source, number - 1)
        voice[begin:end], tempo = align(source, end - begin, rate)
        fits.append({"line": number, "start_s": start, "speech_end_s": stop-gap, "tempo": tempo})

    backing = np.load(work / "original-backing.npy")[:full]
    if args.polish:
        replacement = voice * (mix.VOICE_PEAK / np.max(np.abs(voice)))
    else:
        replacement = mix.prepare_voice(voice, rate)
    level = max(np.max(np.abs(replacement + backing)), 1.0)
    raw = work / "audition-raw.wav"
    mastered = work / "audition-master.wav"
    sf.write(raw, (replacement + backing) / level, rate, subtype="FLOAT")
    report = mix.master_or_glue(raw, mastered, rate=rate)

    part = work / "audition.part.mp4"
    run("ffmpeg", "-nostdin", "-y", "-v", "error", "-i", str(ORIGINAL), "-i", str(mastered),
        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
        "-video_track_timescale", str(timescale), "-movflags", "+faststart", str(part))
    before = packet_fingerprint(ORIGINAL)
    after = packet_fingerprint(part)
    if before != after:
        raise ValueError("Encoded video packet data or timestamps changed")
    target = LAB / "shantanu-voice-audition.mp4"
    part.replace(target)
    evidence = {
        "candidate": args.candidate,
        "polish": args.polish,
        "lines": fits,
        "headroom_scale": float(level),
        "script_sha256": hashlib.sha256((CUE_INPUTS / "script.json").read_bytes()).hexdigest(),
        "video_packet_sha256": after,
        "video_duration_s": duration,
        "mastering": report,
    }
    (work / "audition-evidence.json").write_text(json.dumps(evidence, indent=2, default=str) + "\n")


if __name__ == "__main__":
    main()
