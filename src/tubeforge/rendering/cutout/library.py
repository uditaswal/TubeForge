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
EXPRESSION_ALIAS = {"gentle": "calm", "proud": "calm", "determined": "calm"}   # the calm art is drawn calm-and-determined; fierce and grief have their own art


class LibraryError(RuntimeError):
    pass


@dataclass(frozen=True)
class Pose:
    character: str
    pose: str
    path: Path
    faces: str
    eyes: str
    expression: str = "calm"          # the expression this art actually has
    holds: str | None = None          # a prop drawn into the picture ("mountain")
    needs_native: bool = False        # derived by cutting something out: the hands may still be posed for what was removed


class Library:
    """One cast library directory, or several merged into one (``Library([dir_a, dir_b])``): the stored art is searched first and a character that
    exists anywhere is reused, never drawn again. In a merged library the first directory wins when two hold the same character, pose or background."""

    def __init__(self, root) -> None:
        roots = [Path(item) for item in root] if isinstance(root, (list, tuple)) else [Path(root)]
        self.roots = roots
        self.root = roots[0]
        self.manifest = {"version": 1, "characters": {}, "backgrounds": {}, "names": {}, "roles": {}, "same_as": {}, "meta": {}}
        for directory in roots:
            manifest = directory / "manifest.json"
            if not manifest.is_file():
                raise LibraryError(f"no cast library at {directory}; build it with scripts/build_cast_library.py")
            self._merge(directory, json.loads(manifest.read_text(encoding="utf-8")))

    def _merge(self, directory: Path, data: dict) -> None:
        merged = self.manifest
        for character, poses in data.get("characters", {}).items():
            slot = merged["characters"].setdefault(character, {})
            for pose, entry in poses.items():
                slot.setdefault(pose, {**entry, "file": str(directory / entry["file"])})
        for key, entry in data.get("backgrounds", {}).items():
            merged["backgrounds"].setdefault(key, {**entry, "file": str(directory / entry["file"])})
        for section in ("names", "roles", "same_as"):
            for key, value in data.get(section, {}).items():
                merged[section].setdefault(key, value)
        for key, value in data.get("meta", {}).items():
            merged["meta"].setdefault(key, value)

    def has(self, character: str, pose: str) -> bool:
        return pose in self.manifest["characters"].get(character, {})

    def names(self) -> dict[str, set[str]]:
        """character -> the Hindi words that name them (``manifest['names']``): a name here with no art for that character is still a name the picture must honour."""
        return {key: set(values) for key, values in self.manifest.get("names", {}).items()}

    def base_character(self, character: str) -> str:
        return self.manifest.get("same_as", {}).get(character, character)

    def shows_child(self, character: str) -> bool:
        return self.manifest.get("roles", {}).get(character) == "child"

    def expressions(self, character: str) -> set[str]:
        return {entry.get("expression", "calm") for entry in self.manifest["characters"].get(character, {}).values()}

    def pose(self, character: str, pose: str, expression: str = "calm") -> Pose | None:
        """The best library pose for a plan pose and expression (with fallbacks), or ``None`` when the character is not in the library at all.
        ``pose@expression`` art wins when it exists; otherwise the calm art is used and the caller can see ``Pose.expression`` differs."""
        expression = EXPRESSION_ALIAS.get(expression, expression)
        name = character if character in self.manifest["characters"] else GENERIC.get(character, character)
        poses = self.manifest["characters"].get(name)
        if not poses:
            return None
        for candidate in POSE_FALLBACK.get(pose, (pose, "stand")):
            for key in ((f"{candidate}@{expression}",) if expression != "calm" else ()) + (candidate,):
                if key in poses:
                    return self._pose(character, key, poses[key])
        key = next(iter(poses))
        return self._pose(character, "stand", poses[key])

    def _pose(self, character: str, key: str, entry: dict) -> Pose:
        return Pose(character, key.partition("@")[0], Path(entry["file"]), entry["faces"], entry["eyes"],
                    entry.get("expression", "calm"), entry.get("holds"), bool(entry.get("needs_native", False)))

    def background_key(self, place: str, time_of_day: str) -> str:
        keys = self.manifest["backgrounds"]
        for base in dict.fromkeys((place, PLACE_ALIAS.get(place, "field"))):      # the exact place first (a palace has its own art if the library has one), then its family
            for time in TIME_ORDER.get(time_of_day, TIME_ORDER["night"]):
                if f"{base}-{time}" in keys:
                    return f"{base}-{time}"
            for key in keys:
                if key.startswith(base + "-"):
                    return key
        return next(iter(keys)) if keys else ""

    def background(self, key: str) -> Image.Image:
        return _open(str(self.manifest["backgrounds"][key]["file"]), False)

    def image(self, pose: Pose) -> Image.Image:
        return _open(str(pose.path), True)


@lru_cache(maxsize=96)
def _open(path: str, rgba: bool) -> Image.Image:
    image = Image.open(path)
    image.load()
    return image.convert("RGBA" if rgba else "RGB")
