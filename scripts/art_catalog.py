#!/usr/bin/env python3
"""Find stored art before drawing any. Local, no model call.

    PYTHONPATH=src python scripts/art_catalog.py index                         # write data/art/catalog.json and CATALOG.md
    PYTHONPATH=src python scripts/art_catalog.py ls --character ganga --pose kneel
    PYTHONPATH=src python scripts/art_catalog.py ls --tag mahabharata --kind scene
    PYTHONPATH=src python scripts/art_catalog.py gaps <content_package.json>   # what the plan needs that is NOT stored: the only art worth generating
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tubeforge.rendering.cutout import catalog, choose  # noqa: E402
from tubeforge.rendering.cutout.library import Library  # noqa: E402
from tubeforge.rendering.kahani.schema import KahaniPlan  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("index", "ls", "gaps"))
    parser.add_argument("package", nargs="?", type=Path)
    parser.add_argument("--art-root", type=Path, default=None)
    parser.add_argument("--character")
    parser.add_argument("--pose")
    parser.add_argument("--tag")
    parser.add_argument("--place")
    parser.add_argument("--time")
    parser.add_argument("--kind", choices=("figure", "scene"))
    args = parser.parse_args()
    root = args.art_root or choose.art_root()
    if args.command == "index":
        print(json.dumps(catalog.write_index(root)))
        return 0
    if args.command == "ls":
        rows = catalog.find(catalog.entries(root), character=args.character, pose=args.pose, tag=args.tag, place=args.place, time=args.time)
        for row in rows:
            if args.kind in (None, row["kind"]):
                print(f"{row['kind']:6} {row['id']:28} {', '.join(row['tags']):50} {row['file']}")
        return 0
    if not args.package:
        parser.error("gaps needs a content_package.json")
    plan = KahaniPlan.model_validate(json.loads(args.package.read_text(encoding="utf-8"))["kahani_plan"])
    libraries = choose.library_roots(root)
    if not libraries:
        print("no cast library found under", root)
        return 1
    found = catalog.gaps(plan, Library(libraries))
    for gap in found:
        print(f"scene {gap['scene']}: {gap['kind']:10} {gap.get('character') or gap.get('wanted')}: {gap['note']}")
    print(f"{len(found)} gap(s)" if found else "no gaps: every figure, pose, expression and scene is stored")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
