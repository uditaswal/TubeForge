"""The clip migrations come from two lineages (0036 -> 0037 -> 0038 and 0036 -> 0039 -> 0040) joined by 0041.

A database stamped on any point of either lineage must upgrade to the single head and gain exactly what it lacks, keeping
its data; the supported downgrade and re-upgrade are explicit. Each case uses its own isolated SQLite file.
"""
from __future__ import annotations

from argparse import Namespace
from pathlib import Path
import shutil

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text

ROOT = Path(__file__).resolve().parents[1]
BASE, UPLOADS, LIVE, REVISIONS, PRESETS, HEAD = "20261122_0036", "20261123_0037", "20261124_0038", "20261124_0039", "20261125_0040", "20261125_0041"
TABLES = {
    "uploads": {"clip_upload_sessions", "clip_upload_parts"},
    "live": {"live_recorders", "live_recordings", "live_creators", "live_segments", "live_captures"},
    "revisions": {"clip_edit_heads", "clip_edit_admissions", "clip_revisions"},
    "presets": {"clip_presets", "clip_job_presets", "clip_post_copy"},
    "triggers": {"live_triggers"},
}
ALL = set().union(*TABLES.values())
NOW = "2026-11-26 00:00:00.000000"
ROWS = {  # one retained row per lineage point, inserted when the database has that table
    "clip_upload_sessions": "INSERT INTO clip_upload_sessions (id,owner_user_id,filename,extension,size_bytes,chunk_bytes,total_chunks,state,created_at,updated_at,expires_at) VALUES ('{k}','u','a.mp4','mp4',10,10,1,'open','%s','%s','%s')" % (NOW, NOW, NOW),
    "live_recorders": "INSERT INTO live_recorders (id,heartbeat_at,started_at) VALUES ('{k}','%s','%s')" % (NOW, NOW),
    "clip_edit_heads": "INSERT INTO clip_edit_heads (job_id,clip_id,base_checksum,updated_at) VALUES ('{k}','c','%s','%s')" % ("0" * 64, NOW),
    "clip_presets": "INSERT INTO clip_presets (id,owner_user_id,name,version,archived,defaults_json,copy_json,created_at,updated_at) VALUES ('{k}','u','P',1,0,'{{}}','{{}}','%s','%s')" % (NOW, NOW),
}


def config(path: Path) -> Config:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.cmd_opts = Namespace(x=[f"database_url=sqlite:///{path}"])
    return cfg


def tables(path: Path) -> set[str]:
    return set(inspect(create_engine(f"sqlite:///{path}")).get_table_names())


def version(path: Path) -> set[str]:
    with create_engine(f"sqlite:///{path}").connect() as db:
        return {row[0] for row in db.execute(text("select version_num from alembic_version"))}


def seed(path: Path, key: str) -> list[str]:
    present, kept = tables(path), []
    with create_engine(f"sqlite:///{path}").begin() as db:
        db.execute(text("INSERT INTO account_groups (id,name,category,default_description,created_at,updated_at) VALUES (:k,'Kept','general','',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"), {"k": key})
        for table, sql in ROWS.items():
            if table in present:
                db.execute(text(sql.format(k=key)))
                kept.append(table)
    return kept


def count(path: Path, table: str, key: str) -> int:
    column = {"clip_edit_heads": "job_id"}.get(table, "id")
    with create_engine(f"sqlite:///{path}").connect() as db:
        return db.execute(text(f"select count(*) from {table} where {column}=:k"), {"k": key}).scalar_one()


def test_the_graph_has_one_head_and_the_merge_depends_on_both_lineages():
    directory = ScriptDirectory.from_config(config(Path("unused.db")))
    assert directory.get_heads() == [HEAD]
    assert set(directory.get_revision(HEAD).down_revision) == {LIVE, PRESETS}
    assert directory.get_revision(REVISIONS).down_revision == BASE              # historical meaning preserved
    assert directory.get_revision(UPLOADS).down_revision == BASE and directory.get_revision(LIVE).down_revision == UPLOADS


@pytest.mark.parametrize("start,expected_present", [
    (BASE, set()), (UPLOADS, TABLES["uploads"]), (LIVE, TABLES["uploads"] | TABLES["live"]), (REVISIONS, TABLES["revisions"]),
    (PRESETS, TABLES["revisions"] | TABLES["presets"]),
])
def test_a_database_on_any_lineage_point_upgrades_to_the_head_keeping_its_data(tmp_path, start, expected_present):
    path = tmp_path / "db.sqlite"
    command.upgrade(config(path), start)
    assert tables(path) & ALL == expected_present                                 # the state really is what it claims to be
    kept = seed(path, "keep" + start[-4:])
    command.upgrade(config(path), "head")
    assert version(path) == {HEAD} and ALL <= tables(path)                        # everything missing was created, nothing assumed
    assert count(path, "account_groups", "keep" + start[-4:]) == 1
    for table in kept:
        assert count(path, table, "keep" + start[-4:]) == 1, table
    command.upgrade(config(path), "head")                                         # idempotent
    assert version(path) == {HEAD}


def test_downgrade_and_reupgrade_are_explicit_and_keep_older_data(tmp_path):
    path = tmp_path / "db.sqlite"
    command.upgrade(config(path), "head")
    seed(path, "kept")
    command.downgrade(config(path), PRESETS)                                      # only the merge/trigger revision is undone
    assert "live_triggers" not in tables(path) and (TABLES["presets"] | TABLES["live"] | TABLES["uploads"]) <= tables(path)
    command.upgrade(config(path), "head")
    assert version(path) == {HEAD} and "live_triggers" in tables(path)
    command.downgrade(config(path), BASE)                                         # the supported full unwind of the clip lineages
    assert not (ALL & tables(path)) and count(path, "account_groups", "kept") == 1
    command.upgrade(config(path), "head")
    assert version(path) == {HEAD} and ALL <= tables(path)


def test_fresh_upgrade_creates_the_live_tables_before_the_trigger_table(tmp_path):
    path = tmp_path / "db.sqlite"
    order = []
    directory = ScriptDirectory.from_config(config(path))
    for revision in directory.walk_revisions("base", HEAD):
        order.append(revision.revision)
    order.reverse()
    assert order.index(LIVE) < order.index(HEAD) and order.index(PRESETS) < order.index(HEAD)


def test_a_database_built_with_the_retired_linear_head_keeps_its_schema_and_data(tmp_path):
    """Build the actual old ancestry; do not manufacture compatibility with stamp()."""
    historical = tmp_path / "historical"
    shutil.copytree(ROOT / "migrations", historical, ignore=shutil.ignore_patterns("__pycache__"))
    revisions = historical / "versions"
    revision = next(revisions.glob("*0039*"))
    original = revision.read_text()
    changed = original.replace(f'down_revision = "{BASE}"', f'down_revision = "{LIVE}"')
    assert changed != original
    revision.write_text(changed)
    merge = next(revisions.glob("*0041*"))
    original = merge.read_text()
    changed = original.replace(f'down_revision = ("{LIVE}", "{PRESETS}")', f'down_revision = "{PRESETS}"')
    assert changed != original
    merge.write_text(changed)
    path = tmp_path / "old-linear.sqlite"
    old = config(path)
    old.set_main_option("script_location", str(historical))
    command.upgrade(old, "head")
    assert version(path) == {HEAD} and ALL <= tables(path)
    kept = seed(path, "linear-kept")
    command.upgrade(config(path), "head")
    assert version(path) == {HEAD} and ALL <= tables(path)
    assert count(path, "account_groups", "linear-kept") == 1
    for table in kept:
        assert count(path, table, "linear-kept") == 1
    command.downgrade(config(path), PRESETS)
    assert "live_triggers" not in tables(path)
    command.upgrade(config(path), "head")
    assert version(path) == {HEAD} and ALL <= tables(path)
    for table in kept:
        assert count(path, table, "linear-kept") == 1
