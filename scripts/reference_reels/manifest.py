#!/usr/bin/env python3
"""Write a read-only manifest for the downloaded reference reels.

    python3 scripts/reference_reels/manifest.py --dir <checkout>/data/reference-reels

For every ``<id>.mp4`` with a sibling ``<id>.info.json`` it records the id, creator,
duration, size, SHA-256 and the source URL, and writes ``manifest.json`` next to them.
The videos are only opened for reading. Duration comes from the info.json when present,
otherwise from ffprobe (a light call). Nothing is downloaded, uploaded or re-encoded.

The reels live in the main checkout's git-ignored ``data/`` folder, not in worktrees, so
pass ``--dir`` explicitly when running from a worktree.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

CHUNK = 1024 * 1024
MANIFEST_NAME = "manifest.json"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


def probe_duration(path: Path) -> float | None:
    """Duration in seconds via ffprobe, or None when it cannot be read."""
    cmd = [
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "json", str(path),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    try:
        value = json.loads(proc.stdout).get("format", {}).get("duration")
        return round(float(value), 3) if value is not None else None
    except (ValueError, TypeError, AttributeError):
        return None


def discover(directory: Path) -> list[tuple[str, Path, Path]]:
    """Pairs of (reel id, mp4, info.json) sorted by id. Reels without an info.json are skipped."""
    pairs = []
    for mp4 in sorted(directory.glob("*.mp4")):
        info = directory / f"{mp4.stem}.info.json"
        if info.is_file():
            pairs.append((mp4.stem, mp4, info))
    return pairs


def build_entry(
    reel_id: str,
    mp4: Path,
    info_path: Path,
    probe: Callable[[Path], float | None] = probe_duration,
    hasher: Callable[[Path], str] = sha256_file,
) -> dict:
    info = json.loads(info_path.read_text(encoding="utf-8"))
    duration = info.get("duration")
    if duration is None:
        duration = probe(mp4)
    return {
        "id": reel_id,
        "uploader": info.get("uploader") or info.get("channel") or "",
        "channel": info.get("channel") or "",
        "title": info.get("title") or "",
        "source_url": info.get("webpage_url") or info.get("original_url") or "",
        "duration_s": round(float(duration), 3) if duration is not None else None,
        "width": info.get("width"),
        "height": info.get("height"),
        "ext": mp4.suffix.lstrip("."),
        "size_bytes": mp4.stat().st_size,
        "sha256": hasher(mp4),
        "video": mp4.name,
        "info": info_path.name,
    }


def build_manifest(
    directory: Path,
    probe: Callable[[Path], float | None] = probe_duration,
    hasher: Callable[[Path], str] = sha256_file,
) -> dict:
    reels = [build_entry(rid, mp4, info, probe, hasher) for rid, mp4, info in discover(directory)]
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "count": len(reels),
        "reels": reels,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dir", type=Path, required=True, help="folder holding <id>.mp4 and <id>.info.json")
    parser.add_argument("--out", type=Path, help="manifest path (default: <dir>/manifest.json)")
    args = parser.parse_args(argv)

    directory = args.dir.resolve()
    if not directory.is_dir():
        print(f"not a folder: {directory}", file=sys.stderr)
        return 2
    manifest = build_manifest(directory)
    if not manifest["reels"]:
        print(f"no <id>.mp4 + <id>.info.json pairs in {directory}", file=sys.stderr)
        return 1
    out = (args.out or directory / MANIFEST_NAME).resolve()
    out.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {out} ({manifest['count']} reels)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
