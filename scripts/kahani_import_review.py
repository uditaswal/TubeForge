#!/usr/bin/env python3
"""Put a finished kahani Short folder into Day review (unapproved). See src/tubeforge/pipeline/kahani_review_import.py.

    PYTHONPATH=src python scripts/kahani_import_review.py <folder> --short-id kahani-sanjeevani --db sqlite:///path.db --artifact-root data/artifacts

The live dashboard database is the operator's to touch: run this against it only on their say-so, with the worker idle.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tubeforge.core.config import AppConfig, DatabaseConfig, Settings  # noqa: E402
from tubeforge.core.runtime import create_runtime  # noqa: E402
from tubeforge.pipeline.kahani_review_import import import_for_review  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--short-id", required=True)
    parser.add_argument("--db", required=True, help="SQLAlchemy URL of the database to import into")
    parser.add_argument("--artifact-root", type=Path, required=True)
    parser.add_argument("--publish-at", default=None, help="ISO time with offset; default tomorrow 13:00 IST")
    args = parser.parse_args()
    ist = timezone(timedelta(hours=5, minutes=30))
    when = datetime.fromisoformat(args.publish_at) if args.publish_at else (datetime.now(ist) + timedelta(days=1)).replace(hour=13, minute=0, second=0, microsecond=0)
    settings = Settings(app=AppConfig(name="kahani-import", environment="development"), database=DatabaseConfig(url=args.db))
    runtime = create_runtime(settings)
    print(json.dumps(import_for_review(runtime, args.folder, short_id=args.short_id, publish_at=when, artifact_root=args.artifact_root), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
