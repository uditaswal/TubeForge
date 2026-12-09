"""Saved narration examples shown in Media tools ("Voice examples").

Each example is a folder under ``data/voice-examples/<slug>/`` holding ``meta.json`` (title, engine, voice, verdict ...) and
``voice.m4a`` or ``voice.wav``. They exist to compare voices (for example the local Kokoro narration the operator ruled out for
uploads on 8 Dec 2026); nothing renders from them.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Callable

SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,80}$")
AUDIO_NAMES = ("voice.m4a", "voice.wav")


def audio_path(root: Path, slug: str) -> Path | None:
    """The example's audio file, or None (unknown slug, bad slug, or no audio). Never leaves ``root``."""
    if not SLUG.match(slug):
        return None
    folder = (root / slug).resolve()
    if folder.parent != root.resolve():
        return None
    return next((folder / name for name in AUDIO_NAMES if (folder / name).is_file()), None)


def listing(root: Path, locate: Callable[[Path], dict] | None = None) -> list[dict]:
    rows = []
    if not root.is_dir():
        return rows
    for folder in sorted(p for p in root.iterdir() if p.is_dir() and SLUG.match(p.name)):
        audio = audio_path(root, folder.name)
        if audio is None:
            continue
        try:
            meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            meta = {}
        row = {"slug": folder.name, "title": str(meta.get("title") or folder.name), "engine": meta.get("engine"), "voice": meta.get("voice"),
               "made": meta.get("made"), "duration_seconds": meta.get("duration_seconds"), "verdict": meta.get("verdict"),
               "size_bytes": audio.stat().st_size, "url": f"/api/voice-examples/{folder.name}/audio",
               "download_url": f"/api/voice-examples/{folder.name}/audio?download=true"}
        if locate:
            row.update({k: v for k, v in locate(audio).items() if k in ("host_path", "scp")})
        rows.append(row)
    return rows
