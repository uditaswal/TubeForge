"""Creator presets, per-job preset snapshots and per-clip posting copy."""
from alembic import op
import sqlalchemy as sa

revision = "20261125_0040"
down_revision = "20261124_0039"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("clip_presets",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("owner_user_id", sa.String(64), nullable=False),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("archived", sa.Boolean(), nullable=False),
        sa.Column("defaults_json", sa.Text(), nullable=False),
        sa.Column("copy_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_clip_presets_owner_user_id", "clip_presets", ["owner_user_id"])
    op.create_table("clip_job_presets",
        sa.Column("job_id", sa.String(64), primary_key=True),
        sa.Column("owner_user_id", sa.String(64), nullable=False),
        sa.Column("preset_id", sa.String(32)),
        sa.Column("preset_version", sa.Integer()),
        sa.Column("snapshot_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_clip_job_presets_preset_id", "clip_job_presets", ["preset_id"])
    op.create_table("clip_post_copy",
        sa.Column("job_id", sa.String(64), primary_key=True),
        sa.Column("owner_user_id", sa.String(64), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("copy_json", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False))


def downgrade():
    op.drop_table("clip_post_copy")
    op.drop_index("ix_clip_job_presets_preset_id", table_name="clip_job_presets")
    op.drop_table("clip_job_presets")
    op.drop_index("ix_clip_presets_owner_user_id", table_name="clip_presets")
    op.drop_table("clip_presets")
