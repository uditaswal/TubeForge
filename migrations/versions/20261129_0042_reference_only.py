"""Mark imported reference jobs as non-runnable."""
from alembic import op
import sqlalchemy as sa

revision = "20261129_0042"
down_revision = "20261125_0041"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("pipeline_jobs", sa.Column("reference_only", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    op.drop_column("pipeline_jobs", "reference_only")
