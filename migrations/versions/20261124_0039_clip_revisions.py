"""Persist immutable clip edit admission independently of the current final."""
from alembic import op
import sqlalchemy as sa

revision = "20261124_0039"
down_revision = "20261122_0036"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("clip_edit_heads",
        sa.Column("job_id", sa.String(64), primary_key=True),
        sa.Column("clip_id", sa.String(80), primary_key=True),
        sa.Column("base_checksum", sa.String(64), nullable=False),
        sa.Column("base_revision_id", sa.String(32)),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False))
    op.create_table("clip_edit_admissions",
        sa.Column("clip_id", sa.String(80), primary_key=True),
        sa.Column("active_revision_id", sa.String(32)),
        sa.Column("last_admitted_at", sa.DateTime(timezone=True)),
        sa.Column("last_started_at", sa.DateTime(timezone=True)),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False))
    op.create_table("clip_revisions",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("job_id", sa.String(64), nullable=False),
        sa.Column("clip_id", sa.String(80), nullable=False),
        sa.Column("clip_name", sa.String(120), nullable=False),
        sa.Column("base_checksum", sa.String(64), nullable=False),
        sa.Column("base_revision_id", sa.String(32)),
        sa.Column("request_key", sa.String(64), nullable=False, unique=True),
        sa.Column("edit_json", sa.Text(), nullable=False),
        sa.Column("source_identity_checksum", sa.String(64), nullable=False),
        sa.Column("actor", sa.String(64), nullable=False),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False))
    for column in ("job_id", "clip_id", "state"):
        op.create_index("ix_clip_revisions_" + column, "clip_revisions", [column])


def downgrade():
    for column in ("job_id", "clip_id", "state"):
        op.drop_index("ix_clip_revisions_" + column, table_name="clip_revisions")
    op.drop_table("clip_revisions")
    op.drop_table("clip_edit_admissions")
    op.drop_table("clip_edit_heads")
