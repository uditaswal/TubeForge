#!/usr/bin/env python3
"""Queue a Kahani Short from a plan that already exists; the worker renders it, no folder import.

    docker compose exec -T web python scripts/kahani_submit_plan.py <content_package.json> --short-id mahabharata-ep04 --publish-at 2026-12-06T10:00:00+05:30

The package supplies ``kahani_plan`` and ``request.sources`` (``docs/mahabharata-day1/build_plans.py`` writes one). The plan is checked first (writer craft checks, source binding,
cast-library picture checks); a plan that fails is refused with every problem listed and nothing is written. Otherwise the job waits at script approval in Generations:
the operator approves the exact script, the worker renders and runs QA, and the Short lands in Day review. Nothing is approved or published here.
See src/tubeforge/pipeline/kahani_supplied_plan.py. Use ``--check-only`` to see the verdict without touching the database.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tubeforge.pipeline import kahani_supplied_plan as supplied  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("package", type=Path)
    parser.add_argument("--short-id", required=True)
    parser.add_argument("--publish-at", default=None, help="ISO time with offset (placeholder; Day review decides); default tomorrow 13:00 IST")
    parser.add_argument("--db", default="sqlite:////app/data/tubeforge.db")
    parser.add_argument("--artifact-root", type=Path, default=Path("/app/data/artifacts"))
    parser.add_argument("--record-prefix", default="data/artifacts")
    parser.add_argument("--art-root", type=Path, default=None, help="directory holding cast libraries (default data/art or TUBEFORGE_ART_DIR)")
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()
    package = json.loads(args.package.read_text(encoding="utf-8"))
    sources = package["request"]["sources"]
    try:
        plan, _, library = supplied.check(package["kahani_plan"], sources, art_root=args.art_root)
    except supplied.SuppliedPlanError as error:
        print("REFUSED, nothing written:")
        for problem in error.problems:
            print(" -", problem)
        return 1
    print(f"plan ok: {plan.title!r}, {plan.word_count} words, look {'cast-library (' + str(len(library)) + ' libraries merged)' if library else 'hyperframes'}")
    if library:
        from tubeforge.rendering.cutout import catalog
        from tubeforge.rendering.cutout.library import Library
        for gap in catalog.gaps(plan, Library(library)):
            print(f"  art gap, scene {gap['scene']}: {gap['kind']} {gap.get('character') or gap.get('wanted')}: {gap['note']}")
    if args.check_only:
        return 0
    from tubeforge.core.config import AppConfig, DatabaseConfig, Settings
    from tubeforge.core.runtime import create_runtime
    ist = timezone(timedelta(hours=5, minutes=30))
    when = datetime.fromisoformat(args.publish_at) if args.publish_at else (datetime.now(ist) + timedelta(days=1)).replace(hour=13, minute=0, second=0, microsecond=0)
    runtime = create_runtime(Settings(app=AppConfig(name="kahani-submit", environment="development"), database=DatabaseConfig(url=args.db)))
    print(json.dumps(supplied.submit(runtime, package["kahani_plan"], sources, short_id=args.short_id, publish_at=when, artifact_root=args.artifact_root,
                                     record_prefix=args.record_prefix, art_root=args.art_root), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
