#!/usr/bin/env python3
"""Build an offline carousel bundle from a JSON spec."""

import argparse
import sys
from pathlib import Path

# Support direct invocation from a source checkout without installing TubeForge.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from tubeforge.carousel import build  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", type=Path)
    parser.add_argument("out_dir", type=Path)
    args = parser.parse_args()
    try:
        archive = build(args.spec, args.out_dir)
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        parser.exit(1, f"Carousel export failed: {error}\n")
    print(archive)


if __name__ == "__main__":
    main()
