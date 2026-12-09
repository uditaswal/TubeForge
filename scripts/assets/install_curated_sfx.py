#!/usr/bin/env python3
"""Copy the curated SFX takes into TubeForge's own asset folder and point the catalogue at the copies.

The operator approved using these sound effects on 10 Dec 2026 (rights table: docs/assets-library.md). After this runs, videos no longer
depend on the imported pack folder: ``data/assets-library/curated-sfx.json`` has ``"library": "data/assets/sfx/library"`` and the same relative
paths, so the rights gate (which keys on the pack-relative path) and ``longform_tech.curated_takes`` keep working unchanged.

    python scripts/assets/install_curated_sfx.py            # copy, rewrite catalogue (re-run safe)
    python scripts/assets/install_curated_sfx.py --dry-run
Run ``build_curated_sfx.py`` first when the picks change; it resets ``library`` to the pack, then run this again.
"""
import argparse
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEST = "data/assets/sfx/library"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--catalogue", type=Path, default=ROOT / "data/assets-library/curated-sfx.json")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    data = json.loads(a.catalogue.read_text(encoding="utf-8"))
    src_root = ROOT / "data/assets-library/library"
    dest_root = ROOT / DEST
    copied = skipped = missing = 0
    for takes in data["families"].values():
        for t in takes:
            src, dst = src_root / t["path"], dest_root / t["path"]
            if not src.is_file() and not dst.is_file():
                missing += 1
                continue
            if dst.is_file() and dst.stat().st_size == (src.stat().st_size if src.is_file() else dst.stat().st_size):
                skipped += 1
                continue
            if not a.dry_run:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
            copied += 1
    if missing:
        print(f"error: {missing} takes missing in both places; nothing rewritten")
        return 1
    if not a.dry_run:
        data["library"] = DEST
        data["licence"] = "operator-approved for use in TubeForge videos (10 Dec 2026); licence documents not held"
        a.catalogue.write_text(json.dumps(data, indent=1), encoding="utf-8")
    print(f"copied {copied}, already present {skipped}; catalogue library -> {DEST}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
