"""The cast and background library on disk (``manifest.json`` written by ``library_build``) and the lookups the renderer uses."""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import Image

TIME_ORDER = {"night": ("night", "dusk", "dawn", "day"), "dusk": ("dusk", "night", "dawn", "day"), "dawn": ("dawn", "day", "dusk", "night"), "day": ("day", "dawn", "dusk", "night")}
PLACE_ALIAS = {"palace": "fort", "chamber": "fort", "courtyard": "fort", "fort": "fort", "field": "field", "hill": "hill", "road": "road"}
POSE_FALLBACK = {"stand": ("stand",), "point": ("point", "stand"), "kneel": ("kneel", "stand"), "lie": ("lie", "kneel", "stand"),
                 "ride": ("stand",), "raise_sword": ("point", "stand"), "fly": ("fly", "point", "stand"), "fly_mountain": ("fly_mountain", "fly", "stand"),
                 "crouch_lift": ("crouch_lift", "kneel", "stand"), "raise_mountain": ("raise_mountain", "point", "stand")}
GENERIC = {"soldier": "vanara"}


class LibraryError(RuntimeError):
    pass


@dataclass(frozen=True)
class Pose:
    character: str
    pose: str
    path: Path
    faces: str
    eyes: str


class Library:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        manifest = self.root / "manifest.json"
        if not manifest.is_file():
            raise LibraryError(f"no cast library at {self.root}; build it with scripts/build_cast_library.py")
        self.manifest = json.loads(manifest.read_text(encoding="utf-8"))

    def has(self, character: str, pose: str) -> bool:
        return pose in self.manifest["characters"].get(character, {})

    def pose(self, character: str, pose: str) -> Pose | None:
        """The best library pose for a plan pose (with fallbacks), or ``None`` when the character is not in the library at all."""
        poses = self.manifest["characters"].get(GENERIC.get(character, character) if character not in self.manifest["characters"] else character)
        if not poses:
            return None
        for candidate in POSE_FALLBACK.get(pose, (pose, "stand")):
            if candidate in poses:
                entry = poses[candidate]
                return Pose(character, candidate, self.root / entry["file"], entry["faces"], entry["eyes"])
        entry = next(iter(poses.values()))
        return Pose(character, "stand", self.root / entry["file"], entry["faces"], entry["eyes"])

    def background_key(self, place: str, time_of_day: str) -> str:
        keys = self.manifest["backgrounds"]
        base = PLACE_ALIAS.get(place, "field")
        for time in TIME_ORDER.get(time_of_day, TIME_ORDER["night"]):
            if f"{base}-{time}" in keys:
                return f"{base}-{time}"
        for key in keys:
            if key.startswith(base + "-"):
                return key
        return next(iter(keys)) if keys else ""

    def background(self, key: str) -> Image.Image:
        return _open(str(self.root / self.manifest["backgrounds"][key]["file"]), False)

    def image(self, pose: Pose) -> Image.Image:
        return _open(str(pose.path), True)


@lru_cache(maxsize=96)
def _open(path: str, rgba: bool) -> Image.Image:
    image = Image.open(path)
    image.load()
    return image.convert("RGBA" if rgba else "RGB")
