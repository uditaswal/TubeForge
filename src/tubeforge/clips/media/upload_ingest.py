"""Local file sources. A stored upload is already durable on the data volume, so nothing is copied or restored.

The host (``tubeforge.pipeline.clip_uploads``) writes finished uploads to ``<root>/sources/<id>.<ext>``; the clip engine
refers to them as ``upload://<id>.<ext>``. ``<root>`` comes from ``TUBEFORGE_CLIP_UPLOAD_ROOT`` (default
``data/clip-uploads``), which both the web and worker containers see. This module imports nothing from the rest of TubeForge.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

_NAME = re.compile(r"^[0-9a-f]{32}\.(?:mp4|mov|mkv|webm|m4v)$")
PREFIX = "upload://"


def upload_root() -> Path:
    return Path(os.environ.get("TUBEFORGE_CLIP_UPLOAD_ROOT") or "data/clip-uploads")


def _stored_path(url: str) -> Path | None:
    """The durable file for an upload reference, or None for any other string (never a path outside the store)."""
    if not str(url).startswith(PREFIX):
        return None
    name = str(url)[len(PREFIX):]
    if not _NAME.fullmatch(name):
        return None
    return upload_root() / "sources" / name


def read_upload_reference(path: Path) -> str | None:
    return None  # no separate object store: the file itself is the durable copy


async def upload_needs_remote_copy(url: str) -> bool:
    return False


async def materialize_stored_upload(url: str) -> Path | None:
    """Where the stored upload for ``url`` lives now, after any restart; None when it is not stored (or was reclaimed)."""
    path = _stored_path(url)
    return path if path is not None and path.is_file() else None


async def persist_local_upload(*args, **kwargs) -> None:
    return None  # already persisted by the host before the job was created


async def ensure_local_upload_durable(path: Path) -> None:
    return None
