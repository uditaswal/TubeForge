#!/usr/bin/env python3
"""Organize loose data/tubeforge.db.bak-* files into data/backups/ (dry-run by default).

Usage:
    python scripts/cleanup_backups.py            # dry-run: show what would move
    python scripts/cleanup_backups.py --apply    # move loose backups into data/backups/
"""
from __future__ import annotations

import argparse
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def find_loose_backups(data_dir: Path) -> list[Path]:
    if not data_dir.is_dir():
        return []
    return sorted(p for p in data_dir.iterdir() if p.is_file() and ".db.bak" in p.name)


def move_backups(data_dir: Path, *, apply: bool = False) -> list[tuple[Path, Path]]:
    dest_dir = data_dir / "backups"
    moves: list[tuple[Path, Path]] = []
    for src in find_loose_backups(data_dir):
        dst = dest_dir / src.name
        moves.append((src, dst))
        if apply:
            dest_dir.mkdir(parents=True, exist_ok=True)
            if not dst.exists():
                shutil.move(str(src), str(dst))
    return moves


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--apply", action="store_true", help="actually move files (default is dry-run)")
    args = parser.parse_args(argv)
    moves = move_backups(args.data_dir, apply=args.apply)
    mode = "Moved" if args.apply else "Would move"
    for src, dst in moves:
        print(f"{mode}: {src.name} -> {dst}")
    print(f"Total: {len(moves)} backup file(s)." + ("" if args.apply or not moves else " Re-run with --apply to move."))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
