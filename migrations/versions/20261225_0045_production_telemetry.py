"""Add production_runs and production_steps tables for per-stage timing, token, image, audio and GCP VM cost tracking."""
from alembic import op
import sqlalchemy as sa

revision = "20261225_0045"
down_revision = "20261130_0044"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "production_runs",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("slug", sa.String(120), nullable=False),
        sa.Column("title", sa.String(260), nullable=False, server_default=""),
        sa.Column("pipeline", sa.String(40), nullable=False),
        sa.Column("host", sa.String(40), nullable=False, server_default="local"),
        sa.Column("vm_machine_type", sa.String(64), nullable=True),
        sa.Column("job_id", sa.String(64), nullable=True),
        sa.Column("status", sa.String(24), nullable=False, server_default="running"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("total_duration_s", sa.Float(), nullable=False, server_default="0"),
        sa.Column("total_cost_usd", sa.Float(), nullable=False, server_default="0"),
        sa.Column("total_input_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_output_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_characters", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_images", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_audio_seconds", sa.Float(), nullable=False, server_default="0"),
        sa.Column("total_vm_seconds", sa.Float(), nullable=False, server_default="0"),
        sa.Column("meta_json", sa.Text(), nullable=False, server_default="{}"),
    )
    op.create_index("ix_production_runs_slug", "production_runs", ["slug"])
    op.create_index("ix_production_runs_job_id", "production_runs", ["job_id"])
    op.create_index("ix_production_runs_started_at", "production_runs", ["started_at"])

    op.create_table(
        "production_steps",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("run_id", sa.String(64), sa.ForeignKey("production_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("stage", sa.String(48), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="completed"),
        sa.Column("provider", sa.String(64), nullable=False, server_default="local"),
        sa.Column("model", sa.String(80), nullable=False, server_default=""),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_s", sa.Float(), nullable=False, server_default="0"),
        sa.Column("input_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("output_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("characters", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("images_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("audio_seconds", sa.Float(), nullable=False, server_default="0"),
        sa.Column("vm_seconds", sa.Float(), nullable=False, server_default="0"),
        sa.Column("cache_hits", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("estimated_cost_usd", sa.Float(), nullable=False, server_default="0"),
        sa.Column("cost_basis", sa.String(120), nullable=False, server_default=""),
        sa.Column("detail_json", sa.Text(), nullable=False, server_default="{}"),
    )
    op.create_index("ix_production_steps_run_id", "production_steps", ["run_id"])
    op.create_index("ix_production_steps_stage", "production_steps", ["stage"])


def downgrade():
    op.drop_index("ix_production_steps_stage", table_name="production_steps")
    op.drop_index("ix_production_steps_run_id", table_name="production_steps")
    op.drop_table("production_steps")
    op.drop_index("ix_production_runs_started_at", table_name="production_runs")
    op.drop_index("ix_production_runs_job_id", table_name="production_runs")
    op.drop_index("ix_production_runs_slug", table_name="production_runs")
    op.drop_table("production_runs")
