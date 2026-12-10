#!/usr/bin/env python3
"""Attach description, tags, credits, thumbnail, captions, chapters, storyboard, research, audio (with and without music) and
template/style notes and study notes ZIPs to existing generations, for the dashboard's "Description & files" panel.
Guide: docs/generation-details.md

    PYTHONPATH=src .venv-benchmark/bin/python scripts/attach_generation_files.py docs/generation-files/<manifest>.json --dry-run
    PYTHONPATH=src .venv-benchmark/bin/python scripts/attach_generation_files.py docs/generation-files/<manifest>.json

Manifest: {"jobs": [{"job_id": "<full id or unique prefix>", "files": {"description": "path", "audio_voice": "path", ...}}]}
Run from the repo root of the dashboard checkout. Re-running is safe; changed files replace the old ones. A database backup is written first.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tubeforge.core.config import DatabaseConfig  # noqa: E402
from tubeforge.db.repositories import ArtifactRepository, JobRepository  # noqa: E402
from tubeforge.db.session import create_database  # noqa: E402
from tubeforge.reference import generation_extras as gx  # noqa: E402
from tubeforge.reference import manual_import as mi  # noqa: E402


def resolve_job(database, prefix: str) -> str:
    from sqlalchemy import select
    from tubeforge.db.models import PipelineJobRecord
    with database.session_factory() as session:
        ids = list(session.scalars(select(PipelineJobRecord.id).where(PipelineJobRecord.id.like(prefix + "%")).limit(2)))
    if len(ids) != 1:
        raise SystemExit(f"error: job prefix {prefix!r} matches {len(ids)} jobs")
    return ids[0]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--db", default=f"sqlite:///{Path.cwd() / 'data' / 'tubeforge.db'}")
    parser.add_argument("--artifact-root", type=Path, default=Path("data/artifacts"))
    parser.add_argument("--base", type=Path, default=Path.cwd(), help="folder relative file paths are relative to")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-backup", action="store_true", help="skip the database backup (tests only)")
    parser.add_argument("--ffmpeg", default="ffmpeg")
    args = parser.parse_args(argv)

    db_file = mi.sqlite_path(args.db)
    if db_file is not None and not db_file.is_file():
        print(f"error: no database at {db_file}; run from the repo root of the dashboard checkout or pass --db")
        return 2
    data = json.loads(args.manifest.read_text(encoding="utf-8"))
    database = create_database(DatabaseConfig(url=args.db))
    runtime = SimpleNamespace(jobs=JobRepository(database.session_factory), artifacts=ArtifactRepository(database.session_factory))
    if not args.dry_run and not args.no_backup:
        backup = mi.backup_database(args.db)
        print(f"database backup: {backup}" if backup else "database backup: skipped (not a SQLite file)")
    for entry in data.get("jobs", []):
        job_id = resolve_job(database, entry["job_id"])
        files = {name: (Path(p) if Path(p).is_absolute() else args.base / p) for name, p in entry.get("files", {}).items() if p}
        for item in gx.attach(runtime, job_id, files, args.artifact_root, ffmpeg=args.ffmpeg, dry_run=args.dry_run):
            print(f"{job_id[:12]}  {item.action:12}  {item.name:14} {item.path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
