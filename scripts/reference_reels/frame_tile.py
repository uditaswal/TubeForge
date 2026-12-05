#!/usr/bin/env python3
"""Build contact sheets (ffmpeg tile=6x2) for each reference reel.

    python3 scripts/reference_reels/frame_tile.py --dir <checkout>/data/reference-reels [--id ID] [--hook] [--run]

Default sheet: 12 frames sampled evenly across the whole reel, arranged 6 across by 2 down.
--hook adds a second sheet: 12 frames at 4 fps from the first 3 seconds, to study the hook.
Outputs go to data/reference-reels/<id>/contact_sheet.png and hook_sheet.png.
Without --run only the commands are printed.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from manifest import discover, probe_duration  # noqa: E402

COLS = 6
ROWS = 2
FRAMES = COLS * ROWS
TILE_WIDTH = 270


def _base(src: Path) -> list[str]:
    return ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src)]


def build_tile_command(src: Path, out: Path, duration_s: float, width: int = TILE_WIDTH) -> list[str]:
    if duration_s <= 0:
        raise ValueError("duration must be positive")
    fps = FRAMES / duration_s
    vf = f"fps={fps:.6f},scale={width}:-2,tile={COLS}x{ROWS}"
    return _base(src) + ["-vf", vf, "-frames:v", "1", str(out)]


def build_hook_command(src: Path, out: Path, width: int = TILE_WIDTH) -> list[str]:
    vf = f"fps=4,scale={width}:-2,tile={COLS}x{ROWS}"
    return _base(src) + ["-t", "3", "-vf", vf, "-frames:v", "1", str(out)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dir", type=Path, required=True)
    parser.add_argument("--id", action="append", dest="ids", help="only this reel id (repeatable)")
    parser.add_argument("--hook", action="store_true", help="also build the first-3-seconds hook sheet")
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
        duration = probe_duration(mp4)
        if not duration:
            print(f"{reel_id}: could not read duration, skipped", file=sys.stderr)
            status = 1
            continue
        jobs = [build_tile_command(mp4, outdir / "contact_sheet.png", duration)]
        if args.hook:
            jobs.append(build_hook_command(mp4, outdir / "hook_sheet.png"))
        for cmd in jobs:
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
