#!/usr/bin/env python3
"""Extract two WAV copies per reference reel into data/reference-reels/<id>/.

    python3 scripts/reference_reels/extract_audio.py --dir <checkout>/data/reference-reels [--id DggUShiz_yI] [--run]

Outputs per reel:
  audio_16k_mono.wav    16 kHz mono PCM, for speech recognition and timing
  audio_44k_stereo.wav  44.1 kHz stereo PCM, for music and mix analysis

Without --run the script only prints the ffmpeg commands (dry run). It is heavy enough to
leave until the operator-gated phase; nothing here runs during the code-only stage.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from manifest import discover  # noqa: E402

OUT_MONO = "audio_16k_mono.wav"
OUT_STEREO = "audio_44k_stereo.wav"


def build_commands(src: Path, outdir: Path) -> list[list[str]]:
    base = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), "-vn"]
    return [
        base + ["-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(outdir / OUT_MONO)],
        base + ["-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", str(outdir / OUT_STEREO)],
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dir", type=Path, required=True)
    parser.add_argument("--id", action="append", dest="ids", help="only this reel id (repeatable)")
    parser.add_argument("--run", action="store_true", help="execute ffmpeg (default: print commands only)")
    args = parser.parse_args(argv)

    directory = args.dir.resolve()
    pairs = [p for p in discover(directory) if not args.ids or p[0] in args.ids]
    if not pairs:
        print("no matching reels", file=sys.stderr)
        return 1
    status = 0
    for reel_id, mp4, _info in pairs:
        outdir = directory / reel_id
        for cmd in build_commands(mp4, outdir):
            if not args.run:
                print(" ".join(cmd))
                continue
            outdir.mkdir(mode=0o700, exist_ok=True)
            proc = subprocess.run(cmd, check=False)
            if proc.returncode != 0:
                status = proc.returncode
    return status


if __name__ == "__main__":
    raise SystemExit(main())
