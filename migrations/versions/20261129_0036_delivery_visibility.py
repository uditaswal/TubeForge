"""Persist observed visibility separately from requested publishing metadata."""
from alembic import op
import sqlalchemy as sa
revision = '20261129_0036'
down_revision = '20261129_0035'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('destination_deliveries', sa.Column('observed_visibility', sa.String(32), nullable=True))


def downgrade():
    op.drop_column('destination_deliveries', 'observed_visibility')
