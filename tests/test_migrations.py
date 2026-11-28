from argparse import Namespace
from datetime import UTC, datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text

from tubeforge.db.repositories import JobRepository
from tubeforge.db.session import create_database
from tubeforge.core.config import DatabaseConfig
from tubeforge.domain.contracts import ContentRequest, SourceReference


def test_fresh_sqlite_database_upgrades_to_head(tmp_path: Path) -> None:
    repository_root = Path(__file__).resolve().parents[1]
    database_path = tmp_path / "migrated.db"
    database_url = f"sqlite:///{database_path}"
    config = Config(str(repository_root / "alembic.ini"))
    config.set_main_option("script_location", str(repository_root / "migrations"))
    config.cmd_opts = Namespace(x=[f"database_url={database_url}"])

    command.upgrade(config, "head")

    engine = create_engine(database_url)
    try:
        with engine.connect() as connection:
            assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == ScriptDirectory.from_config(config).get_current_head()
            assert connection.execute(text("SELECT mode, preferred_model, actor FROM script_routing_policies LIMIT 0")).keys() == ["mode", "preferred_model", "actor"]
            assert connection.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name='oauth_connections'")).scalar_one() == "oauth_connections"
            assert connection.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name='publishing_assets'")).scalar_one() == "publishing_assets"
            assert connection.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name='publish_jobs'")).scalar_one() == "publish_jobs"
            assert connection.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name='destination_deliveries'")).scalar_one() == "destination_deliveries"
            assert connection.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name='delivery_attempts'")).scalar_one() == "delivery_attempts"
            assert connection.execute(text("SELECT credential_refresh_fence FROM social_accounts LIMIT 0")).keys() == ["credential_refresh_fence"]
            assert connection.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name='publisher_worker_heartbeats'")).scalar_one() == "publisher_worker_heartbeats"
            assert connection.execute(text("SELECT reviewed_identity, submitted_at, submitted_by FROM publish_jobs LIMIT 0")).keys() == ["reviewed_identity", "submitted_at", "submitted_by"]
            assert connection.execute(text("SELECT requested_action, requested_by, requested_at FROM destination_deliveries LIMIT 0")).keys() == ["requested_action", "requested_by", "requested_at"]
            assert connection.execute(text("SELECT scheduled_for, paused_from_state, youtube_schedule_audited, remote_container_id, remote_session_expires_at FROM destination_deliveries LIMIT 0")).keys() == ["scheduled_for", "paused_from_state", "youtube_schedule_audited", "remote_container_id", "remote_session_expires_at"]
            assert connection.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name='youtube_quota_charges'")).scalar_one() == "youtube_quota_charges"
            assert connection.execute(text("SELECT invocation_count, failure_json FROM generation_cache LIMIT 0")).keys() == ["invocation_count", "failure_json"]
            assert connection.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name='heavy_work_leases'")).scalar_one() == "heavy_work_leases"
            assert connection.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name='publication_observations'")).scalar_one() == "publication_observations"
            assert connection.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name='analytics_snapshots'")).scalar_one() == "analytics_snapshots"
            assert connection.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name='next_video_briefs'")).scalar_one() == "next_video_briefs"
            assert connection.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name='job_events'")).scalar_one() == "job_events"
            assert connection.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name='source_media'")).scalar_one() == "source_media"
            assert connection.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name='creator_sources'")).scalar_one() == "creator_sources"
    finally:
        engine.dispose()


def test_alembic_creates_missing_sqlite_parent(tmp_path: Path) -> None:
    repository_root = Path(__file__).resolve().parents[1]
    database_path = tmp_path / "missing" / "parent" / "migrated.db"
    config = Config(str(repository_root / "alembic.ini"))
    config.set_main_option("script_location", str(repository_root / "migrations"))
    config.cmd_opts = Namespace(x=[f"database_url=sqlite:///{database_path}"])
    command.upgrade(config, "head")
    assert database_path.is_file()


def test_upgrade_from_m4_revision(tmp_path: Path) -> None:
    repository_root = Path(__file__).resolve().parents[1]
    database_url = f"sqlite:///{tmp_path / 'upgrade.db'}"
    config = Config(str(repository_root / "alembic.ini")); config.set_main_option("script_location", str(repository_root / "migrations"))
    config.cmd_opts = Namespace(x=[f"database_url={database_url}"])
    command.upgrade(config, "20260803_0002")
    command.upgrade(config, "head")
    engine = create_engine(database_url)
    try:
        with engine.connect() as connection:
            assert connection.execute(text("SELECT attempt_count FROM pipeline_jobs")).keys() == ["attempt_count"]
    finally:
        engine.dispose()


def test_upgrade_from_worker_lease_revision_adds_generation_cache(tmp_path: Path) -> None:
    repository_root = Path(__file__).resolve().parents[1]
    database_url = f"sqlite:///{tmp_path / 'worker-upgrade.db'}"
    config = Config(str(repository_root / "alembic.ini")); config.set_main_option("script_location", str(repository_root / "migrations"))
    config.cmd_opts = Namespace(x=[f"database_url={database_url}"])
    command.upgrade(config, "20260803_0003")
    command.upgrade(config, "head")
    engine = create_engine(database_url)
    try:
        with engine.connect() as connection:
            assert connection.execute(text("SELECT cache_key FROM generation_cache")).keys() == ["cache_key"]
    finally:
        engine.dispose()


def test_m8_upgrade_keeps_legacy_job_states_readable_and_nonrunnable(tmp_path: Path) -> None:
    """M9/M10 must never deserialize an M8 job into an unknown enum value."""
    repository_root = Path(__file__).resolve().parents[1]
    database_path = tmp_path / "m8-upgrade.db"
    database_url = f"sqlite:///{database_path}"
    config = Config(str(repository_root / "alembic.ini")); config.set_main_option("script_location", str(repository_root / "migrations"))
    config.cmd_opts = Namespace(x=[f"database_url={database_url}"])
    command.upgrade(config, "20260803_0005")
    states = (
        "preview_approval_required", "private_upload_ready", "private_uploading",
        "publish_approval_required", "published", "final_rendering",
    )
    now = "2026-08-10 00:00:00"
    request = ContentRequest(
        topic="Rain", angle="Explainer", target_duration_seconds=60, language="en-IN",
        audience="general", prompt_version="test-v1",
        sources=(SourceReference(source_id="source-1", url="https://example.invalid/rain", title="Rain"),),
    ).model_dump_json()
    engine = create_engine(database_url)
    try:
        with engine.begin() as connection:
            for index, state in enumerate(states):
                connection.execute(text("""INSERT INTO pipeline_jobs
                    (id, request_json, state, resume_state, failure_message, created_at, updated_at, attempt_count)
                    VALUES (:id, :request, :state, NULL, NULL, :now, :now, 0)"""),
                    {"id": f"legacy-{index}", "request": request, "state": state, "now": now})
            connection.execute(text("""INSERT INTO approvals (id, job_id, gate, status, created_at)
                VALUES ('legacy-approval', 'legacy-0', 'preview', 'approved', :now)"""), {"now": now})
        command.upgrade(config, "head")
    finally:
        engine.dispose()

    database = create_database(DatabaseConfig(url=database_url))
    try:
        jobs = JobRepository(database.session_factory)
        assert [jobs.get(f"legacy-{index}").state.value for index in range(len(states))] == list(states)
        assert jobs.claim_oldest_eligible("worker", now=datetime.now(UTC), lease_seconds=60).id == "legacy-5"
        with database.engine.connect() as connection:
            assert connection.execute(text("SELECT actor, reviewed_identity, audit_json FROM approvals WHERE id = 'legacy-approval'")).one() == (None, None, None)
    finally:
        database.dispose()


def test_reference_intake_upgrade_and_downgrade_preserve_existing_tables(tmp_path):
    from sqlalchemy import inspect
    root=Path(__file__).resolve().parents[1]
    url=f"sqlite:///{tmp_path/'reference-migration.db'}"
    config=Config(str(root/'alembic.ini'));config.set_main_option('script_location',str(root/'migrations'))
    config.cmd_opts=Namespace(x=[f'database_url={url}'])
    command.upgrade(config,'20261111_0035')
    engine=create_engine(url)
    before=set(inspect(engine).get_table_names())
    command.upgrade(config,'20261108_0033')
    after=set(inspect(engine).get_table_names())
    assert after-before=={'reference_intake_revisions','reference_intake_events'}
    with engine.connect() as connection:
        assert list(connection.execute(text('SELECT claim_owner, claim_token, lease_expires_at, snapshot_sha256 FROM reference_intake_revisions LIMIT 0')).keys())==['claim_owner','claim_token','lease_expires_at','snapshot_sha256']
    command.downgrade(config,'20261111_0035')
    assert set(inspect(engine).get_table_names())==before
    command.upgrade(config,'20261108_0033')
    assert set(inspect(engine).get_table_names())==after
    engine.dispose()


def test_long_form_writing_migration_round_trip_is_isolated(tmp_path):
    from sqlalchemy import inspect
    root=Path(__file__).resolve().parents[1];url=f"sqlite:///{tmp_path/'lf2-migration.db'}"
    config=Config(str(root/'alembic.ini'));config.set_main_option('script_location',str(root/'migrations'))
    config.cmd_opts=Namespace(x=[f'database_url={url}'])
    command.upgrade(config,'20261108_0033');engine=create_engine(url)
    before=set(inspect(engine).get_table_names());command.upgrade(config,'20261108_0034')
    expected={'long_form_writing_runs','long_form_stage_calls','long_form_writing_decisions','long_form_writing_events'}
    assert set(inspect(engine).get_table_names())-before==expected
    constraints=inspect(engine).get_unique_constraints('long_form_stage_calls')
    assert {tuple(item['column_names']) for item in constraints}=={('run_id','stage'),('run_id','ordinal')}
    command.downgrade(config,'20261108_0033');assert set(inspect(engine).get_table_names())==before
    command.upgrade(config,'20261108_0034');assert set(inspect(engine).get_table_names())==before|expected
    engine.dispose()


def test_clip_revision_migration_round_trip_preserves_prior_data(tmp_path):
    from sqlalchemy import inspect
    from tubeforge.db.models import Base
    root = Path(__file__).resolve().parents[1]
    url = f"sqlite:///{tmp_path/'clip-revisions.db'}"
    config = Config(str(root/'alembic.ini'))
    config.set_main_option('script_location', str(root/'migrations'))
    config.cmd_opts = Namespace(x=[f'database_url={url}'])
    command.upgrade(config, '20261122_0036')
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(text("INSERT INTO account_groups (id,name,category,default_description,created_at,updated_at) VALUES ('retained','Retained','general','',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"))
    before = set(inspect(engine).get_table_names())
    command.upgrade(config, '20261124_0039')
    assert set(inspect(engine).get_table_names()) - before == {'clip_edit_heads', 'clip_edit_admissions', 'clip_revisions'}
    for name in ('clip_edit_heads', 'clip_edit_admissions', 'clip_revisions'):
        columns = {item['name']: (str(item['type']), item['nullable']) for item in inspect(engine).get_columns(name)}
        expected = {item.name: (str(item.type), item.nullable) for item in Base.metadata.tables[name].columns}
        assert columns == expected
    assert inspect(engine).get_pk_constraint('clip_edit_heads')['constrained_columns'] == ['job_id', 'clip_id']
    assert {tuple(item['column_names']) for item in inspect(engine).get_unique_constraints('clip_revisions')} == {('request_key',)}
    command.downgrade(config, '20261122_0036')
    assert set(inspect(engine).get_table_names()) == before
    with engine.connect() as connection:
        assert connection.execute(text("SELECT name FROM account_groups WHERE id='retained'")).scalar_one() == 'Retained'
    command.upgrade(config, '20261124_0039')
    engine.dispose()


def test_reference_only_migration_round_trip(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    url = f"sqlite:///{tmp_path / 'reference.db'}"
    config = Config(str(root / 'alembic.ini'))
    config.set_main_option('script_location', str(root / 'migrations'))
    config.cmd_opts = Namespace(x=[f'database_url={url}'])
    command.upgrade(config, 'head')
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            assert 'reference_only' in {row[1] for row in connection.execute(text('PRAGMA table_info(pipeline_jobs)'))}
        command.downgrade(config, '20261125_0041')
        with engine.connect() as connection:
            assert 'reference_only' not in {row[1] for row in connection.execute(text('PRAGMA table_info(pipeline_jobs)'))}
        command.upgrade(config, 'head')
        with engine.connect() as connection:
            assert 'reference_only' in {row[1] for row in connection.execute(text('PRAGMA table_info(pipeline_jobs)'))}
    finally:
        engine.dispose()
