"""Series migrations must extend dev's 0042 chain and preserve existing data."""
from argparse import Namespace
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


def test_series_migrations_roundtrip_from_dev_head(tmp_path):
    path=tmp_path/'series.db'
    config=Config('alembic.ini')
    config.cmd_opts=Namespace(x=[f'database_url=sqlite:///{path}'])
    command.upgrade(config,'20261129_0042')
    engine=create_engine(f'sqlite:///{path}')
    with engine.begin() as connection:
        connection.exec_driver_sql('CREATE TABLE series_test_sentinel (id INTEGER PRIMARY KEY, value TEXT)')
        connection.exec_driver_sql("INSERT INTO series_test_sentinel VALUES (1, 'preserved')")
    engine.dispose()
    for target in ['20261130_0044','20261129_0042','20261130_0044']:
        (command.downgrade if target=='20261129_0042' else command.upgrade)(config,target)
    engine=create_engine(f'sqlite:///{path}')
    try:
        with engine.connect() as connection:
            assert connection.exec_driver_sql('SELECT value FROM series_test_sentinel').scalar()=='preserved'
            assert 'story_profile_revisions' in inspect(connection).get_table_names()
            assert 'observed_visibility' in {column['name'] for column in inspect(connection).get_columns('destination_deliveries')}
            assert connection.exec_driver_sql('PRAGMA integrity_check').scalar()=='ok'
            assert not connection.exec_driver_sql('PRAGMA foreign_key_check').fetchall()
    finally:
        engine.dispose()
