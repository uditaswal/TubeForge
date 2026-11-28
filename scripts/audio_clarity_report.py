#!/usr/bin/env python3
"""Measure how clear a narrated mix is. See src/tubeforge/rendering/kahani/clarity.py for the metrics.

    PYTHONPATH=src .venv-benchmark/bin/python scripts/audio_clarity_report.py mix.wav \
        --voice voice.wav --script script.json --json out.json [--model small|medium] [--no-transcribe]

Run it through scripts/with_disk_tmp.sh; the Whisper step needs about 1 GB of RAM (small, int8, CPU).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tubeforge.rendering.kahani import clarity  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mix", type=Path)
    parser.add_argument("--voice", type=Path, help="voice stem, same sample rate and length as the mix")
    parser.add_argument("--script", type=Path, help="script.json (scenes[].lines[].text or scenes[].narration)")
    parser.add_argument("--json", type=Path, required=True, dest="out")
    parser.add_argument("--model", default="small", choices=("small", "medium"))
    parser.add_argument("--language", default="hi")
    parser.add_argument("--reuse-transcript", type=Path, help="an earlier report.json: reuse its transcript instead of running Whisper again")
    parser.add_argument("--no-transcribe", action="store_true", help="skip the Whisper intelligibility (CER) step")
    parser.add_argument("--ffmpeg", default="ffmpeg")
    args = parser.parse_args()
    transcript = None
    if args.reuse_transcript:
        transcript = json.loads(args.reuse_transcript.read_text(encoding="utf-8"))["intelligibility"]["transcript"]
    report = clarity.build_report(
        args.mix,
        voice_path=args.voice,
        script_path=args.script,
        transcribe_mix=not args.no_transcribe,
        model=args.model,
        language=args.language,
        ffmpeg=args.ffmpeg,
        transcript=transcript,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    cer = report.get("intelligibility", {}).get("cer")
    print(
        f"{args.mix.name}: {report['loudness']['lufs']} LUFS, TP {report['loudness']['true_peak_db']}, "
        f"presence/mud {report['mix_presence_to_mud_db']} dB"
        + (f", speech/bg {report['speech_to_background_db']} dB" if "speech_to_background_db" in report else "")
        + (f", CER {cer}" if cer is not None else "")
    )
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
