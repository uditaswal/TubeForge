"""Extract a scanned .7z into the asset library (needs py7zr; run from a separate venv).

Usage: <venv>/bin/python -I scripts/assets/extract_7z.py ARCHIVE.7z SCAN_REPORT.json DEST [--skip memes,meme]

Same contract as extract_assets.py: flagged entries go to DEST/_quarantine (0600), skipped folders are not written,
names are re-checked so nothing lands outside DEST, symlinks are never created, files are 0644.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path, PurePosixPath

import py7zr


def safe(name: str) -> list[str] | None:
    parts = [p for p in PurePosixPath(name.replace("\\", "/")).parts if p not in ("", ".", "/")]
    if not parts or any(p == ".." or ":" in p or any(ord(c) < 32 for c in p) for p in parts):
        return None
    return parts


def main() -> int:
    archive, report, dest = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]).resolve()
    skip = [s.strip().lower() for s in sys.argv[sys.argv.index("--skip") + 1].split(",")] if "--skip" in sys.argv else []
    flagged = {f["path"] for f in json.loads(report.read_text(encoding="utf-8"))["flagged"]}
    counts = {"extracted": 0, "quarantined": 0, "skipped_folder": 0, "rejected_name": 0, "symlink_skipped": 0}
    with py7zr.SevenZipFile(archive, "r") as z:
        wanted = []
        for info in z.list():
            if info.is_directory:
                continue
            parts = safe(info.filename)
            if parts is None:
                counts["rejected_name"] += 1
                continue
            if getattr(info, "is_symlink", False):
                counts["symlink_skipped"] += 1
                continue
            if any(s and s in p.lower() for s in skip for p in parts[:-1]):
                counts["skipped_folder"] += 1
                continue
            wanted.append(info.filename)
        # py7zr streams each target to memory-light file objects via a factory
        z.reset()
        z.extract(path=dest / "_unpack", targets=wanted)
    unpack = (dest / "_unpack").resolve()
    for name in wanted:
        src = (unpack / Path(*safe(name))).resolve()
        if unpack not in src.parents or not src.is_file() or src.is_symlink():
            counts["rejected_name"] += 1
            continue
        quarantine = name in flagged
        target = ((dest / "_quarantine") if quarantine else dest) / Path(*safe(name))
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(src, target)
        os.chmod(target, 0o600 if quarantine else 0o644)
        counts["quarantined" if quarantine else "extracted"] += 1
    shutil.rmtree(unpack)  # our own staging folder inside DEST
    print(json.dumps(counts))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
