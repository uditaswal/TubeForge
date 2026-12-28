"""The art catalogue: every stored character pose and background across all cast libraries, named, tagged and searchable, so art is found before it is drawn.

Stored art never gets regenerated for a story that repeats its characters: a plan is checked against this catalogue first (``gaps``) and only what is
genuinely missing needs a new image. The catalogue is derived from the libraries' ``manifest.json`` files at run time (``write_index`` also writes ``catalog.json``
and the readable ``CATALOG.md`` under the art directory); nothing here calls a model.

File layout of a library (``data/art/<story>/cast-library/``): ``<character>/<pose>[-<expression>].png`` for a figure (``ganga_baby/kneel.png``) and
``backgrounds/<place>-<time>.png`` for a scene (``backgrounds/road-dawn.png``). The names are the action and the place, so ``ls`` reads like the index.
"""
from __future__ import annotations

import json
from pathlib import Path

from tubeforge.rendering.cutout import choose
from tubeforge.rendering.cutout.library import EXPRESSION_ALIAS, PLACE_ALIAS, Library
from tubeforge.rendering.cutout.rules import ART_BRIEF_PREFIX, MAX_BRIEF_CHARS  # noqa: F401  (re-exported)

PLACES = {"fort", "palace", "chamber", "courtyard", "field", "hill", "road"}


def _story(directory: Path, manifest: dict) -> str:
    return (manifest.get("meta") or {}).get("story") or directory.parent.name


def entries(art_root: Path | None = None) -> list[dict]:
    """One row per stored figure pose and background, first library winning for a repeated name (the same rule as the merged library)."""
    rows: list[dict] = []
    seen: set[tuple] = set()
    root = art_root or choose.art_root()
    for directory in choose.library_roots(root):
        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
        story = _story(directory, manifest)
        meta = (manifest.get("meta") or {}).get("characters", {})
        for character, poses in sorted(manifest.get("characters", {}).items()):
            for pose, entry in sorted(poses.items()):
                key = ("figure", character, pose)
                if key in seen:
                    continue
                seen.add(key)
                base, _, expression = pose.partition("@")
                tags = sorted({story, base, entry.get("expression", "calm"), *(meta.get(character, {}).get("tags", [])),
                               *(["child"] if manifest.get("roles", {}).get(character) == "child" else []),
                               *([f"holds-{entry['holds']}"] if entry.get("holds") else [])})
                rows.append({"kind": "figure", "id": f"{character}/{pose}", "character": character, "pose": base, "expression": entry.get("expression", "calm"),
                             "faces": entry.get("faces"), "story": story, "tags": tags, "aliases": manifest.get("names", {}).get(character, []),
                             "file": str((directory / entry["file"]).relative_to(root)) if (directory / entry["file"]).is_relative_to(root) else str(directory / entry["file"])})
        for name in sorted(manifest.get("backgrounds", {})):
            key = ("scene", name)
            if key in seen:
                continue
            seen.add(key)
            place, _, time = name.partition("-")
            file = directory / manifest["backgrounds"][name]["file"]
            rows.append({"kind": "scene", "id": name, "place": place, "time": time, "story": story, "tags": sorted({story, place, time}),
                         "file": str(file.relative_to(root)) if file.is_relative_to(root) else str(file)})
    return rows


def find(rows: list[dict], *, character: str | None = None, pose: str | None = None, tag: str | None = None, place: str | None = None, time: str | None = None) -> list[dict]:
    """Rows matching every given field; ``tag`` matches one tag, ``character`` also matches an alias."""
    out = []
    for row in rows:
        if character and row.get("character") != character and character not in row.get("aliases", []):
            continue
        if pose and row.get("pose") != pose:
            continue
        if tag and tag not in row["tags"]:
            continue
        if place and row.get("place") != place:
            continue
        if time and row.get("time") != time:
            continue
        out.append(row)
    return out


def write_index(art_root: Path | None = None) -> dict:
    """Write ``catalog.json`` and ``CATALOG.md`` under the art directory (only when content changed) and return the row counts."""
    root = art_root or choose.art_root()
    rows = entries(root)
    body = json.dumps(rows, ensure_ascii=False, indent=1)
    lines = ["# Art catalogue (generated: do not edit; run `scripts/art_catalog.py index`)", "", "Figures: one row per character and pose. Scenes: one row per place and time of day.", ""]
    for story in sorted({row["story"] for row in rows}):
        lines += [f"## {story}", "", "| kind | id | tags | file |", "|---|---|---|---|"]
        lines += [f"| {row['kind']} | {row['id']} | {', '.join(row['tags'])} | {row['file']} |" for row in rows if row["story"] == story]
        lines.append("")
    for name, text in (("catalog.json", body), ("CATALOG.md", "\n".join(lines))):
        path = root / name
        if not path.is_file() or path.read_text(encoding="utf-8") != text:
            path.write_text(text, encoding="utf-8")
    return {"figures": sum(row["kind"] == "figure" for row in rows), "scenes": sum(row["kind"] == "scene" for row in rows)}


def gaps(plan, library: Library) -> list[dict]:
    """What the plan wants that the stored art cannot give exactly: a character with no art, a pose or expression that falls back to another, a place and time of
    day that falls back to another background. These are the only things worth generating; everything else is reused."""
    found: list[dict] = []
    seen: set[tuple] = set()
    for number, scene in enumerate(plan.scenes, 1):
        for member in scene.cast:
            if member.character_id not in library.manifest["characters"]:
                row = ("character", member.character_id, "", number)
                if row not in seen:
                    seen.add(row)
                    found.append({"scene": number, "kind": "character", "character": member.character_id, "wanted_pose": member.pose, "note": "no art stored: needs a pose sheet"})
                continue
            chosen = library.pose(member.character_id, member.pose, member.expression)
            if chosen is None:
                continue
            if chosen.pose != member.pose:
                found.append({"scene": number, "kind": "pose", "character": member.character_id, "wanted_pose": member.pose, "used_pose": chosen.pose,
                              "note": "no exact pose stored: the nearest stored pose is used"})
            wanted = EXPRESSION_ALIAS.get(member.expression, member.expression)
            if wanted not in {"calm", chosen.expression}:
                found.append({"scene": number, "kind": "expression", "character": member.character_id, "wanted_expression": member.expression,
                              "note": "no art for this expression: the calm art is used"})
        key = library.background_key(scene.setting.place, scene.setting.time_of_day)
        exact = f"{scene.setting.place}-{scene.setting.time_of_day}"
        key_place, _, key_time = key.partition("-")
        same_family = PLACE_ALIAS.get(key_place, key_place) == PLACE_ALIAS.get(scene.setting.place, scene.setting.place)
        if key != exact and not (same_family and key_time == scene.setting.time_of_day):
            found.append({"scene": number, "kind": "scene", "wanted": exact, "used": key, "note": "no exact place and time stored: the nearest stored background is used"})
    return found




def brief(art_root: Path | None = None) -> str | None:
    """The stored art as plain text for the script writer (None when nothing is stored): cast from these ids and poses so the Short is drawn from art that exists.
    The application puts this in the request (a ``notes`` entry starting ``ART_BRIEF:``) so the worker, the cache and the host runner all see the same text."""
    try:
        rows = entries(art_root)
    except (OSError, ValueError, KeyError):
        return None
    figures: dict[str, dict] = {}
    for row in rows:
        if row["kind"] != "figure":
            continue
        item = figures.setdefault(row["character"], {"poses": [], "aliases": row["aliases"], "tags": set(), "story": row["story"]})
        label = row["pose"] + ("" if row["expression"] == "calm" else f"@{row['expression']}")
        if label not in item["poses"]:
            item["poses"].append(label)
        item["tags"].update(row["tags"])
    scenes = sorted({row["id"] for row in rows if row["kind"] == "scene"})
    from tubeforge.assets.image_catalog import ImageCatalog
    designs = ImageCatalog().designs()
    if not figures and not designs:
        return None
    lines = [f"{ART_BRIEF_PREFIX} stored art for this series. Reuse it; nothing stored is ever redrawn."]
    if designs:
        lines.append("CHARACTER DESIGN RECORDS (preserve fixed traits; references identify existing library images):")
        for design in designs:
            lines.append(f"- {design['name']} [{design['category']}]: {design['description']}; fixed traits: {', '.join(design['fixed_traits'])}; references: {', '.join(design['reference_sha256s'])}")
    # Design records go first: the character list must stay directly under its own heading.
    lines.append("CHARACTERS (id: stored poses; Hindi names; tags). Use these ids in `characters` and `cast` when the story has the person, and only poses listed here (a missing pose falls back to the nearest one):")
    for character, item in sorted(figures.items()):
        tags = sorted(item["tags"] - {"calm", item["story"], *[p.partition("@")[0] for p in item["poses"]]})
        lines.append(f"- {character} [{item['story']}]: {', '.join(item['poses'])}" + (f"; names {', '.join(item['aliases'])}" if item["aliases"] else "") + (f"; {', '.join(tags)}" if tags else ""))
    lines.append("SCENES stored as place-time (place: " + ", ".join(sorted(PLACES)) + "): " + ", ".join(scenes))
    lines += ["RULES: (1) Whoever the narration names must be on screen in that scene, so cast them. (2) A line about a baby or child needs a figure whose tags include `child` (for example a mother carrying her baby). "
              "(3) If the story needs a person or place that is not listed, do not invent an id: use the closest stored one and keep the line general; the application reports the gap and it is drawn once, then stored. "
              "(4) Keep a scene to about 26 words or fewer unless the picture changes; split a long scene. (5) Ask for an expression the art lacks only when the story needs it (it falls back to calm)."]
    return "\n".join(lines)[:MAX_BRIEF_CHARS]
