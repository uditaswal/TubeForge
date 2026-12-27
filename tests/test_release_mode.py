"""The release rule and the busy-database check."""
from __future__ import annotations

from datetime import UTC, datetime
import sqlite3

import pytest
from sqlalchemy.exc import OperationalError

from tubeforge.db.busy import is_database_busy
from tubeforge.pipeline import release_mode


def test_release_mode_defaults_to_password_and_a_damaged_file_stays_safe(tmp_path):
    assert release_mode.read(tmp_path)["mode"] == "password"
    (tmp_path / "publishing").mkdir()
    (tmp_path / "publishing" / "release-mode.json").write_text('{"mode": "auto_after_24h"}', encoding="utf-8")
    assert release_mode.read(tmp_path)["mode"] == "password"
    with pytest.raises(ValueError):
        release_mode.write(tmp_path, "public", actor="x")


def test_switching_off_and_on_starts_a_new_period(tmp_path):
    first = release_mode.write(tmp_path, release_mode.AUTO, actor="a", now=datetime(2026, 1, 1, tzinfo=UTC))
    assert release_mode.write(tmp_path, release_mode.AUTO, actor="b")["since"] == first["since"]
    release_mode.write(tmp_path, release_mode.PASSWORD, actor="a")
    again = release_mode.write(tmp_path, release_mode.AUTO, actor="a", now=datetime(2026, 1, 2, tzinfo=UTC))
    assert again["since"] != first["since"]


def test_only_a_lock_wait_counts_as_busy():
    locked = sqlite3.OperationalError("database is locked")
    assert is_database_busy(OperationalError("BEGIN IMMEDIATE", {}, locked))
    assert not is_database_busy(OperationalError("x", {}, sqlite3.OperationalError("no such table: jobs")))
    assert not is_database_busy(RuntimeError("database is locked"))
