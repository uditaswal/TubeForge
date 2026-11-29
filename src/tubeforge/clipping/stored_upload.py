"""Marker URLs for operator uploads.

``ContentRequest.source_url`` is a frozen http(s) contract, so a stored upload is carried as
``https://uploads.tubeforge.invalid/<id>`` (a reserved TLD that never resolves) and turned into the clip
engine's ``upload://<id>.<ext>`` reference only where the engine is called. No dependencies: the clip engine side
(``tubeforge/clips``) must not import this module.
"""
from __future__ import annotations

import re
from urllib.parse import urlsplit

MARKER_HOST = "uploads.tubeforge.invalid"
UPLOAD_ID = re.compile(r"^[0-9a-f]{32}$")
EXTENSIONS = ("mp4", "mov", "mkv", "webm", "m4v")


def stored_upload_url(upload_id: str) -> str:
    if not UPLOAD_ID.fullmatch(upload_id):
        raise ValueError("invalid upload id")
    return f"https://{MARKER_HOST}/{upload_id}"


def parse_stored_upload_url(url: object) -> str | None:
    """The upload id when ``url`` is a marker URL, else None."""
    parts = urlsplit(str(url or ""))
    if parts.scheme != "https" or (parts.hostname or "") != MARKER_HOST:
        return None
    upload_id = parts.path.lstrip("/")
    return upload_id if UPLOAD_ID.fullmatch(upload_id) else None


def engine_reference(upload_id: str, extension: str) -> str:
    """The reference the clip engine resolves through ``clips/media/upload_ingest.py``."""
    if not UPLOAD_ID.fullmatch(upload_id) or extension not in EXTENSIONS:
        raise ValueError("invalid upload reference")
    return f"upload://{upload_id}.{extension}"


def stored_moment(url: object) -> dict | None:
    """The moment an operator already chose for a stored source (a live capture writes ``<id>.moment.json`` next to it).

    When present, the clip adapter renders exactly that moment and makes no AI selection call. None for any other source.
    """
    import json
    import os
    from pathlib import Path

    upload_id = parse_stored_upload_url(url)
    if upload_id is None:
        return None
    root = Path(os.environ.get("TUBEFORGE_CLIP_UPLOAD_ROOT") or "data/clip-uploads") / "sources"
    sidecar, media = root / f"{upload_id}.moment.json", root / f"{upload_id}.mp4"
    if not sidecar.is_file() or not media.is_file():
        return None
    try:
        data = json.loads(sidecar.read_text(encoding="utf-8"))
        start, end = float(data["start"]), float(data["end"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not 0 <= start < end:
        return None
    return {**data, "start": start, "end": end, "path": str(media), "upload_id": upload_id}
