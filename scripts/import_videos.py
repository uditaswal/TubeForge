#!/usr/bin/env python3
"""Track finished videos in Generations as read-only entries (manual insert). Guide: docs/importing-videos.md

    PYTHONPATH=src .venv-benchmark/bin/python scripts/import_videos.py docs/manual-imports-20261201.json --dry-run
    PYTHONPATH=src .venv-benchmark/bin/python scripts/import_videos.py docs/manual-imports-20261201.json
    PYTHONPATH=src .venv-benchmark/bin/python scripts/import_videos.py --remove <job_id> --yes

Run from the repo root of the checkout whose dashboard you want to change (paths in the database are relative to it).
Re-running is safe: a video whose bytes are already tracked is skipped. A database backup is written first.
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
from tubeforge.db.telemetry import sync_telemetry_file_to_db
from tubeforge.db.models import PublishingAssetRecord, PublishJobRecord
from sqlalchemy import select  # noqa: E402
from tubeforge.reference import manual_import as mi  # noqa: E402


def backfill_entries(database, runs_roots: list[Path]) -> list[mi.Entry]:
    """Discover publication assets and completed production runs in selected roots."""
    entries = []
    with database.session_factory() as session:
        rows = session.execute(select(PublishingAssetRecord, PublishJobRecord.created_at)
                               .join(PublishJobRecord, PublishJobRecord.asset_id == PublishingAssetRecord.id)
                               .order_by(PublishJobRecord.created_at)).all()
        for asset, created in rows:
            entries.append(mi.Entry(Path(asset.staged_path), f"Publication {asset.sha256[:12]}", created_at=created, extra={"expected_sha256": asset.sha256}))
    for root in runs_roots:
        if not root.is_dir():
            raise mi.ImportProblem(f"production runs root not found: {root}")
        for telemetry in sorted(root.rglob("telemetry.json")):
            try:
                run = json.loads(telemetry.read_text(encoding="utf-8"))
                if run.get("status") != "completed" or run.get("job_id"):
                    continue
                final = telemetry.parent / "final.mp4"
                if not final.is_file():
                    entries.append(mi.Entry(final, str(run.get("title") or run.get("slug") or final.parent.name)[:500]))
                    continue
                manifest = telemetry.parent / "manifest.json"
                if manifest.is_file():
                    entries.extend(mi.load_manifest(manifest))
                else:
                    entries.append(mi.Entry(final, str(run.get("title") or run.get("slug") or final.parent.name)[:500]))
            except (ValueError, OSError) as error:
                raise mi.ImportProblem(f"invalid production run {telemetry}: {error}") from error
    return entries


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("manifest", nargs="?", type=Path, help='JSON file: {"videos": [{"path": ..., "title": ...}]}')
    parser.add_argument("--db", default=f"sqlite:///{Path.cwd() / 'data' / 'tubeforge.db'}", help="SQLAlchemy URL (default: data/tubeforge.db under the current directory)")
    parser.add_argument("--artifact-root", type=Path, default=Path("data/artifacts"))
    parser.add_argument("--base", type=Path, default=Path.cwd(), help="folder that relative manifest paths are relative to (default: current directory)")
    parser.add_argument("--backfill", action="store_true", help="import existing publication assets and selected production runs")
    parser.add_argument("--runs-root", type=Path, action="append", default=[], help="directory containing production output folders (repeatable)")
    parser.add_argument("--dry-run", action="store_true", help="show what would be imported; change nothing")
    parser.add_argument("--no-backup", action="store_true", help="skip the database backup (tests only)")
    parser.add_argument("--remove", metavar="JOB_ID", help="delete one imported read-only entry and its files")
    parser.add_argument("--yes", action="store_true", help="confirm --remove")
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--ffprobe", default="ffprobe")
    args = parser.parse_args(argv)
    if args.backfill and (args.manifest or args.remove):
        parser.error("--backfill cannot be combined with a manifest or --remove")
    if not args.manifest and not args.remove and not args.backfill:
        parser.error("give a manifest file or --remove JOB_ID")

    db_file = mi.sqlite_path(args.db)
    if db_file is not None and not db_file.is_file():
        print(f"error: no database at {db_file}; run from the repo root of the dashboard checkout or pass --db")
        return 2
    database = create_database(DatabaseConfig(url=args.db))
    runtime = SimpleNamespace(database=database, jobs=JobRepository(database.session_factory), artifacts=ArtifactRepository(database.session_factory))
    try:
        if args.remove:
            if not args.yes:
                print(f"refusing: add --yes to delete {args.remove}")
                return 2
            print(mi.remove_imported(runtime, args.remove, args.artifact_root))
            return 0
        entries = backfill_entries(database, args.runs_root) if args.backfill else mi.load_manifest(args.manifest, args.base)
        if not args.dry_run and not args.no_backup:
            backup = mi.backup_database(args.db)
            print(f"database backup: {backup}" if backup else "database backup: skipped (not a SQLite file)")
        results = mi.import_entries(runtime, entries, args.artifact_root, dry_run=args.dry_run, ffmpeg=args.ffmpeg, ffprobe=args.ffprobe, log=print)
        for entry, item in zip(entries, results):
            print(f"{item.status:16} {item.title}" + (f"  [{item.job_id}]" if item.job_id else "") + (f"  {item.detail}" if item.detail else ""))
            if not args.dry_run and item.job_id:
                src_dir = entry.path if entry.path.is_dir() else entry.path.parent
                for cand in (src_dir / "telemetry.json", src_dir.parent / "telemetry.json"):
                    if cand.is_file():
                        sync_telemetry_file_to_db(cand, database.session_factory, job_id=item.job_id)
                        break
        return 1 if any(item.status == "failed" for item in results) else 0
    except mi.ImportProblem as error:
        print(f"error: {error}")
        return 2
    finally:
        database.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
