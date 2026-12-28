"""How an unlisted YouTube upload becomes public: by password (default) or by itself after a review window.

The choice is the operator's. Turning automatic release on needs their password in the dashboard; agents must
never change it. Each upload is tied to the moment automatic release was turned on (``since``), so switching it
off, or off and on again, never releases something uploaded under an earlier choice.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
import json
import os
from pathlib import Path

PASSWORD = "password"
AUTO = "auto_after_24h"
MODES = (PASSWORD, AUTO)
REVIEW_WINDOW = timedelta(hours=24)


def _path(data_root: Path) -> Path:
    return Path(data_root) / "publishing" / "release-mode.json"


def read(data_root: Path) -> dict[str, str | None]:
    """A missing or damaged file means the safe choice: password."""
    try:
        stored = json.loads(_path(data_root).read_text(encoding="utf-8"))
        if stored["mode"] == AUTO and isinstance(stored["since"], str):
            return {"mode": AUTO, "since": stored["since"], "actor": stored.get("actor")}
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {"mode": PASSWORD, "since": None, "actor": None}


def write(data_root: Path, mode: str, *, actor: str, now: datetime | None = None) -> dict[str, str | None]:
    if mode not in MODES:
        raise ValueError("release mode must be password or auto_after_24h")
    current = read(data_root)
    if current["mode"] == mode:
        return current
    value = {"mode": mode, "since": (now or datetime.now(UTC)).isoformat() if mode == AUTO else None, "actor": actor[:64]}
    path = _path(data_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value) + "\n", encoding="utf-8")
    os.replace(temporary, path)
    return value
