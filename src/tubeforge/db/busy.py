"""Tell a busy SQLite database apart from a real failure, so a polling service can wait instead of exiting."""
from __future__ import annotations

import sqlite3

from sqlalchemy.exc import OperationalError


def is_database_busy(error: BaseException) -> bool:
    """True only for SQLite's lock waits that outlasted busy_timeout (a slow disk under load)."""
    original = error.orig if isinstance(error, OperationalError) else error
    if not isinstance(original, sqlite3.OperationalError):
        return False
    message = str(original).lower()
    return "database is locked" in message or "database table is locked" in message
