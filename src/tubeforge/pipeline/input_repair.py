"""Deterministic repair of small input mistakes, before a job is allowed to fail on them.

Every function is pure: it returns a repaired copy and a list of plain-language notes (what was fixed), never raises on
a trivial mistake and never invents content. A real structural problem (no readable fields, wrong types that cannot be
read, a missing narration) is left untouched so the normal validation still fails it with a line number.

* ``repair_short_input``: one Batch short's fields (trim, id slug, length clamp, unknown optional keys, profile casing,
  preset ids, characters that break captions).
* ``repair_illustrated_plan``: an Illustrated Cuts plan (caption lines re-wrapped at word boundaries, characters that break
  ffmpeg drawtext removed).
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Collection, Iterable

SHORT_STEPS = ("trim", "control", "profile", "presets", "id", "length", "unknown")
MIN_LENGTH_S, MAX_LENGTH_S = 30, 90
_SCALAR_KEYS = ("id", "title", "channel", "hook", "cta", "profile", "style_preset", "audio_preset", "voice_id")
_PRESET_KEYS = ("style_preset", "audio_preset")
# Control characters, zero-width characters, BOM and line/paragraph separators: invisible, and they break caption layout.
_BREAKS_CAPTIONS = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f​-‏  ‪-‮⁠﻿]")
_OPTIONAL_KEEP = {"script"}


def _slug(value: str) -> str:
    return re.sub(r"-{2,}", "-", re.sub(r"[^a-z0-9]+", "-", str(value).lower())).strip("-")[:120]


def repair_short_input(raw: dict, *, known_fields: Collection[str] | None = None,
                       steps: Iterable[str] | None = None) -> tuple[dict, list[str]]:
    """Return ``(fixed, notes)`` for one batch short mapping. ``steps`` limits which repairs run (default all);
    ``known_fields`` enables the ``unknown`` step (unknown keys are dropped with a note instead of failing)."""
    active = set(SHORT_STEPS if steps is None else steps)
    fixed = dict(raw)
    notes: list[str] = []

    if "trim" in active:
        for key in _SCALAR_KEYS:
            value = fixed.get(key)
            if isinstance(value, str) and value != value.strip():
                fixed[key] = value.strip()
                notes.append(f"trimmed spaces around `{key}`")
    if "control" in active:
        for key in ("title", "hook", "cta"):
            value = fixed.get(key)
            if isinstance(value, str) and _BREAKS_CAPTIONS.search(value):
                fixed[key] = " ".join(unicodedata.normalize("NFC", _BREAKS_CAPTIONS.sub(" ", value)).split())
                notes.append(f"removed characters that break captions from `{key}`")
    if "profile" in active and isinstance(fixed.get("profile"), str):
        tidy = fixed["profile"].strip().lower()
        if tidy != fixed["profile"]:
            notes.append(f"profile `{fixed['profile']}` written as `{tidy}`")
            fixed["profile"] = tidy
    if "presets" in active:
        for key in _PRESET_KEYS:
            value = fixed.get(key)
            if isinstance(value, str):
                tidy = re.sub(r"[\s_]+", "-", value.strip().lower())
                if tidy != value:
                    notes.append(f"`{key}` `{value}` written as `{tidy}`")
                    fixed[key] = tidy
    if "id" in active and not str(fixed.get("id") or "").strip():
        title = str(fixed.get("title") or "").strip()
        slug = _slug(title)
        if slug:
            fixed["id"] = slug
            notes.append(f"no id: made `{slug}` from the title")
    if "length" in active and "length_s" in fixed and not isinstance(fixed["length_s"], bool):
        try:
            seconds = float(str(fixed["length_s"]).strip().rstrip("sS").strip()) if not isinstance(fixed["length_s"], (int, float)) else float(fixed["length_s"])
        except ValueError:
            seconds = None
        if seconds is not None:
            clamped = int(round(min(max(seconds, MIN_LENGTH_S), MAX_LENGTH_S)))
            if clamped != fixed["length_s"]:
                notes.append(f"length_s set to {clamped} (the allowed range is {MIN_LENGTH_S} to {MAX_LENGTH_S})")
                fixed["length_s"] = clamped
    if "unknown" in active and known_fields is not None:
        for key in [k for k in fixed if k not in known_fields and k not in _OPTIONAL_KEEP]:
            del fixed[key]
            notes.append(f"ignored the unknown field `{key}`")
    return fixed, notes


MAX_LINE_CHARS = 24
MAX_LINES_PER_PHRASE = 2


def _wrap(words: list[str], notes: list[str]) -> list[str]:
    """Greedy word-boundary wrap into lines of at most 24 characters; an over-long single word is cut."""
    lines: list[str] = []
    current = ""
    for word in words:
        while len(word) > MAX_LINE_CHARS:
            if current:
                lines.append(current)
                current = ""
            lines.append(word[:MAX_LINE_CHARS])
            word = word[MAX_LINE_CHARS:]
            notes.append("cut a caption word longer than 24 characters")
        if not current:
            current = word
        elif len(current) + 1 + len(word) <= MAX_LINE_CHARS:
            current += " " + word
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def repair_illustrated_plan(raw: dict) -> tuple[dict, list[str]]:
    """Return ``(fixed, notes)`` for an Illustrated Cuts plan mapping: every caption phrase is cleaned of characters that
    break the ffmpeg drawtext filter and re-wrapped at word boundaries (<= 24 characters a line, two lines a phrase).
    Anything else (Devanagari narration, scene count, missing fields) is left for the strict schema to judge."""
    from tubeforge.rendering.illustrated.schema import clean_caption_text

    fixed = dict(raw)
    notes: list[str] = []
    scenes = raw.get("scenes")
    if not isinstance(scenes, list):
        return fixed, notes
    out_scenes = []
    for number, scene in enumerate(scenes, 1):
        if not isinstance(scene, dict) or not isinstance(scene.get("caption_lines"), list):
            out_scenes.append(scene)
            continue
        phrases: list[str] = []
        scene_notes: list[str] = []
        for phrase in scene["caption_lines"]:
            if not isinstance(phrase, str):
                phrases.append(phrase)
                continue
            plain = _BREAKS_CAPTIONS.sub(" ", phrase)
            cleaned_lines = [clean_caption_text(line) for line in plain.split("|")]
            cleaned_lines = [line for line in cleaned_lines if line]
            if not cleaned_lines:
                scene_notes.append("dropped an empty caption phrase")
                continue
            if any(len(line) > MAX_LINE_CHARS for line in cleaned_lines) or len(cleaned_lines) > MAX_LINES_PER_PHRASE:
                lines = _wrap(" ".join(cleaned_lines).split(), scene_notes)
                scene_notes.append("re-wrapped a caption phrase at word boundaries")
            else:
                lines = cleaned_lines
            for i in range(0, len(lines), MAX_LINES_PER_PHRASE):
                phrases.append("|".join(lines[i:i + MAX_LINES_PER_PHRASE]))
            if "|".join(lines) != phrase and not any("re-wrapped" in n for n in scene_notes[-1:]):
                scene_notes.append("removed characters that break captions")
        new_scene = {**scene, "caption_lines": phrases}
        out_scenes.append(new_scene)
        for note in dict.fromkeys(scene_notes):
            notes.append(f"scene {number}: {note}")
    fixed["scenes"] = out_scenes
    return fixed, notes
