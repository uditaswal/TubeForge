#!/usr/bin/env python3
"""Cut the generated pose and background sheets into the cast library (local, no model call).

    PYTHONPATH=src python scripts/build_cast_library.py --raw data/art/raw --out data/art/cast-library
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tubeforge.rendering.cutout import library_build  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--raw", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--spec", type=Path, help="JSON {\"sheets\": {name: [[character, pose, faces] x6]}, \"backgrounds\": {name: [key x4]}} for a cast other than the built-in Ramayana one")
    args = parser.parse_args()
    spec = json.loads(args.spec.read_text(encoding="utf-8")) if args.spec else {}
    manifest = library_build.build(args.raw, args.out, sheets=spec.get("sheets"), backgrounds=spec.get("backgrounds"),
                                  names=spec.get("names"), roles=spec.get("roles"), same_as=spec.get("same_as"), halo=spec.get("halo"), meta=spec.get("meta"))
    print(json.dumps({"characters": {c: sorted(p) for c, p in manifest["characters"].items()}, "backgrounds": sorted(manifest["backgrounds"])}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
