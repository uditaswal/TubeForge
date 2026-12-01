"""Versioned storyline profiles above existing destination accounts."""
from alembic import op
import sqlalchemy as sa
revision = '20261130_0043'
down_revision = '20261129_0042'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('story_profile_revisions',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('profile_id', sa.String(80), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('settings_json', sa.Text(), nullable=False),
        sa.Column('actor', sa.String(128), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('profile_id', 'revision', name='uq_story_profile_revision'))
    op.create_index('ix_story_profile_revisions_profile_id', 'story_profile_revisions', ['profile_id'])


def downgrade():
    op.drop_index('ix_story_profile_revisions_profile_id', table_name='story_profile_revisions')
    op.drop_table('story_profile_revisions')
