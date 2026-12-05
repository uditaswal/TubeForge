"""The database lock wait is a /settings value read when a connection opens."""
from tubeforge.core import runtime_settings as rs
from tubeforge.core.config import DatabaseConfig, load_settings
from tubeforge.db.session import create_database


def _timeout(tmp_path):
    database = create_database(DatabaseConfig(url=f"sqlite:///{tmp_path / 'x.db'}"))
    try:
        with database.engine.connect() as connection:
            return connection.exec_driver_sql("PRAGMA busy_timeout").scalar()
    finally:
        database.dispose()


def test_default_is_thirty_seconds_and_the_setting_overrides_it(tmp_path, monkeypatch):
    store = rs.RuntimeSettings(tmp_path / "rs.json")
    monkeypatch.setattr(rs, "_shared", store)
    assert _timeout(tmp_path) == 30_000
    store.update("database.busy_timeout_ms", 12_000, "test", load_settings())
    assert _timeout(tmp_path) == 12_000
