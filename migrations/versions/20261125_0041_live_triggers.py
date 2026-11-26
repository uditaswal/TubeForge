"""Durable automatic live triggers (pending moments survive a restart)."""
from alembic import op
import sqlalchemy as sa

revision = "20261125_0041"
down_revision = "20261125_0040"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "live_triggers",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("recording_id", sa.String(32), sa.ForeignKey("live_recordings.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("event_time", sa.Float(), nullable=False),
        sa.Column("time_key", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(300), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("capture_id", sa.String(32)),
        sa.Column("error", sa.String(500)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("recording_id", "kind", "time_key", name="uq_live_trigger_moment"),
    )
    op.create_index("ix_live_triggers_recording_id", "live_triggers", ["recording_id"])
    op.create_index("ix_live_triggers_state", "live_triggers", ["state"])


def downgrade():
    op.drop_index("ix_live_triggers_state", table_name="live_triggers")
    op.drop_index("ix_live_triggers_recording_id", table_name="live_triggers")
    op.drop_table("live_triggers")
