"""Rights gate for the operator's imported asset pack (docs/assets-library.md, task T6).

The pack has no licence of its own. Whole folders are known to hold other people's material (commercial songs, Pinterest downloads, another
creator's Instagram assets) and must never reach a render; a few more are skipped by default because of origin or template look.
"""
from __future__ import annotations

from pathlib import PurePosixPath

DO_NOT_USE = (
    "new one/Music",            # commercial songs and YouTube rips: Content ID claims and strikes
    "new motin bg",             # Pinterest downloads: other people's videos
    "Assets/Character PNG",     # another creator's Instagram assets
    "Assets/drive-download",    # "vibe cutter" pack, same source
    "_quarantine",              # archives and executable-container files set aside at import
    "_staging",
)
AVOID_BY_DEFAULT = (
    "All sfx/Anime SFX", "All sfx/Fart", "NEW SFX ALL/Fart",   # meme sounds
    "Assets/Emojis", "Assets/Shadow emojiS", "Assets/glowing icons", "Assets/White Icons", "Assets/Money Assets",
    "Assets/Green Screen Animations", "Assets/3d Hands",       # unknown origin, template look
)
LEGACY_HINDI_FONTS = ("kruti", "chanakya")  # non-Unicode encoding that breaks shaping


class RightsError(ValueError):
    """The file is in a folder that must not be used in a render."""


def _relative(path: str | PurePosixPath, root: str | None = None) -> str:
    text = str(path).replace("\\", "/")
    if root:
        root = root.replace("\\", "/").rstrip("/") + "/"
        if text.startswith(root):
            text = text[len(root):]
    marker = "assets-library/library/"
    if marker in text:
        text = text.split(marker, 1)[1]
    return text.lstrip("/")


def _under(rel: str, prefixes: tuple[str, ...]) -> str | None:
    low = rel.lower()
    for prefix in prefixes:
        if low.startswith(prefix.lower()):
            return prefix
    return None


def verdict(path: str | PurePosixPath, root: str | None = None) -> str:
    """``"blocked"`` (never use), ``"avoid"`` (only with an explicit override) or ``"ok"`` (operator-supplied, licence unverified)."""
    rel = _relative(path, root)
    if _under(rel, DO_NOT_USE):
        return "blocked"
    if ".." in rel.split("/"):
        return "blocked"
    if _under(rel, AVOID_BY_DEFAULT) or any(word in rel.lower() for word in LEGACY_HINDI_FONTS):
        return "avoid"
    return "ok"


def assert_usable(path: str | PurePosixPath, *, root: str | None = None, allow_avoided: bool = False) -> None:
    rel = _relative(path, root)
    if ".." in rel.split("/"):
        raise RightsError(f"path escapes the library: {rel}")
    state = verdict(path, root)
    if state == "blocked":
        raise RightsError(f"{rel}: in a do-not-use folder of the asset pack (docs/assets-library.md)")
    if state == "avoid" and not allow_avoided:
        raise RightsError(f"{rel}: avoided by default (unknown origin, meme or template look); pass allow_avoided to override")
