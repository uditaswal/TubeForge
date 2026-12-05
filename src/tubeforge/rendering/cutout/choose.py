"""Which picture look a Kahani plan gets: the cast-library cut-out look when the stored libraries together hold every character of the plan, else the HyperFrames look.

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


def library_for(plan, root: Path | None = None) -> list[Path] | None:
    """All the cast libraries, merged, when together they have art for every character id the plan casts (a character stored once is reused wherever the story
    needs them, even in another story's library); else None. The result goes straight to ``Library`` / ``CutoutRenderer``."""
    if plan is None:
        return None
    needed = {member.character_id for scene in plan.scenes for member in scene.cast}
    roots = library_roots(root)
    have: set[str] = set()
    for directory in roots:
        try:
            have |= set(json.loads((directory / "manifest.json").read_text(encoding="utf-8"))["characters"])
        except (OSError, ValueError, KeyError):
            continue
    return roots if roots and needed <= have else None
