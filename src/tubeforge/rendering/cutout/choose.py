"""Which picture look a Kahani plan gets: the cast-library cut-out look when a library holds every character of the plan, else the HyperFrames look.

The worker calls this so a plan with art in ``data/art/**/cast-library`` (the Ramayana library, the Mahabharata one, ...) is drawn from that art without
anyone choosing it per job. A plan with a character that has no art keeps the older SVG look; it is never half-drawn.
"""
from __future__ import annotations

import json
import os
from pathlib import Path


def art_root() -> Path:
    return Path(os.environ.get("TUBEFORGE_ART_DIR", "data/art"))


def library_roots(root: Path | None = None) -> list[Path]:
    root = root or art_root()
    found = [root / "cast-library"] if (root / "cast-library" / "manifest.json").is_file() else []
    found += sorted(path.parent for path in root.glob("*/cast-library/manifest.json")) if root.is_dir() else []
    return found


def library_for(plan, root: Path | None = None) -> Path | None:
    """The first library whose manifest has art for every character id the plan casts, or None."""
    needed = {member.character_id for scene in plan.scenes for member in scene.cast}
    for directory in library_roots(root):
        try:
            characters = set(json.loads((directory / "manifest.json").read_text(encoding="utf-8"))["characters"])
        except (OSError, ValueError, KeyError):
            continue
        if needed <= characters:
            return directory
    return None
