#!/usr/bin/env python3
"""Separate background music from speech in one reference reel (demucs or spleeter).

    python3 scripts/reference_reels/separate_bgm.py --wav data/reference-reels/<id>/audio_44k_stereo.wav \
        --backend demucs --i-know-this-is-heavy [--run]

This is heavy: it loads a neural network and uses several GB of RAM and a lot of CPU. The
script therefore refuses to run unless BOTH hold:
  * the flag --i-know-this-is-heavy is passed, and
  * MemAvailable in /proc/meminfo is at least 1 GiB.
Without --run it prints the command only. It is written now and must not be run before the
operator-gated final phase. Only one heavy process may run at a time on this 3.7 GiB host.
"""
from __future__ import annotations

import argparse
import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

MIN_MEM_AVAILABLE_BYTES = 1024**3
MEMINFO = Path("/proc/meminfo")


def mem_available_bytes(meminfo: Path | None = None) -> int | None:
    try:
        for line in (meminfo or MEMINFO).read_text(encoding="utf-8").splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        return None
    return None


def build_command(backend: str, wav: Path, outdir: Path) -> list[str]:
    if backend == "demucs":
        return [sys.executable, "-m", "demucs", "--two-stems=vocals", "-o", str(outdir), str(wav)]
    if backend == "spleeter":
        return ["spleeter", "separate", "-p", "spleeter:2stems", "-o", str(outdir), str(wav)]
    raise ValueError(f"unknown backend: {backend}")


def guard(i_know: bool, meminfo: Path | None = None) -> str | None:
    """Return a refusal reason, or None when the run may go ahead."""
    if not i_know:
        return "refused: pass --i-know-this-is-heavy to run source separation"
    available = mem_available_bytes(meminfo if meminfo is not None else MEMINFO)
    if available is None:
        return "refused: cannot read MemAvailable from /proc/meminfo"
    if available < MIN_MEM_AVAILABLE_BYTES:
        return f"refused: MemAvailable is {available / 1024**3:.2f} GiB, need at least 1 GiB"
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--wav", type=Path, required=True, help="44.1 kHz stereo WAV of one reel")
    parser.add_argument("--backend", choices=("demucs", "spleeter"), default="demucs")
    parser.add_argument("--out", type=Path, help="output folder (default: <wav folder>/separated)")
    parser.add_argument("--i-know-this-is-heavy", action="store_true", dest="i_know")
    parser.add_argument("--run", action="store_true", help="execute the separator (default: print the command)")
    args = parser.parse_args(argv)

    wav = args.wav.resolve()
    if not wav.is_file():
        print(f"missing WAV: {wav}", file=sys.stderr)
        return 2
    outdir = (args.out or wav.parent / "separated").resolve()
    cmd = build_command(args.backend, wav, outdir)

    if not args.run:
        print(" ".join(cmd))
        print("dry run: add --run (with --i-know-this-is-heavy) to execute", file=sys.stderr)
        return 0

    reason = guard(args.i_know)
    if reason:
        print(reason, file=sys.stderr)
        return 3
    if args.backend == "spleeter" and shutil.which("spleeter") is None:
        print("spleeter is not installed", file=sys.stderr)
        return 4
    if args.backend == "demucs" and importlib.util.find_spec("demucs") is None:
        print("demucs is not installed in this interpreter", file=sys.stderr)
        return 4
    outdir.mkdir(mode=0o700, parents=True, exist_ok=True)
    return subprocess.run(cmd, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
