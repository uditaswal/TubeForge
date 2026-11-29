"""The file-name standard: lowercase kebab fields, fixed order, so a folder listing reads like a table.

    <source>_<subject>_<mood>_<energy>_<bpm>bpm_<seconds>s_<id>.<ext>
    starplus_krishna-leela-flute_playful_medium_090bpm_0123s_a1b2c3.mp3

``bpm`` is 000 for tracks without a steady pulse; ``id`` is the first six hex digits of the file's SHA-256 (the stable identity).
"""
from __future__ import annotations

import re
import unicodedata

NOISE = re.compile(r"\b(full ?hd|hd|bgm|mp3|royalty ?free|no ?copyright|music|download|official|video|yellow ?tunes|youtube|mahabharat(?:a)?|instrumental|background|tracks?|sound ?tracks?|by)\b", re.I)
PATTERN = re.compile(r"^(?P<source>[a-z0-9]+)_(?P<subject>[a-z0-9-]+)_(?P<mood>[a-z-]+)_(?P<energy>low|medium|high)_(?P<bpm>\d{3})bpm_(?P<seconds>\d{4})s_(?P<id>[0-9a-f]{6})\.[a-z0-9]+$")


def code(text: str, *, limit: int = 16) -> str:
    """A short field value: lowercase ascii, hyphens, no noise filtering (used for source and mood)."""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return "-".join(w for w in re.split(r"[^a-z0-9]+", text) if w)[:limit].rstrip("-") or "x"


def slug(text: str, *, limit: int = 40) -> str:
    """A track's subject: noise words and [video ids] dropped, (version notes) kept, repeats and long digit runs dropped, cut at a word boundary."""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"\[[^\]]*\]", " ", text)
    text = NOISE.sub(" ", text.replace("_", " ").replace("’", "").replace("'", ""))
    out: list[str] = []
    for word in (w for w in re.split(r"[^a-z0-9]+", text.lower()) if w):
        if word not in out and not (word.isdigit() and len(word) >= 5):
            out.append(word)
    joined = ""
    for word in out:
        if len(joined) + len(word) + (1 if joined else 0) > limit:
            break
        joined += ("-" if joined else "") + word
    return joined or "untitled"


def standard_name(*, source: str, subject: str, mood: str, energy: str, bpm: float, seconds: float, sha256: str, suffix: str) -> str:
    return f"{code(source, limit=14)}_{slug(subject)}_{code(mood)}_{energy}_{int(round(bpm)):03d}bpm_{min(int(round(seconds)), 9999):04d}s_{sha256[:6]}{suffix.lower()}"


def is_standard(name: str) -> bool:
    return PATTERN.match(name) is not None
