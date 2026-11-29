"""Owner-bound upload sessions and their parts for local clip sources."""
from alembic import op
import sqlalchemy as sa

revision = '20261123_0037'
down_revision = '20261122_0036'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'clip_upload_sessions',
        sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('owner_user_id', sa.String(64), nullable=False),
        sa.Column('filename', sa.String(255), nullable=False),
        sa.Column('extension', sa.String(8), nullable=False),
        sa.Column('size_bytes', sa.Integer(), nullable=False),
        sa.Column('chunk_bytes', sa.Integer(), nullable=False),
        sa.Column('total_chunks', sa.Integer(), nullable=False),
        sa.Column('state', sa.String(16), nullable=False),
        sa.Column('error', sa.String(500)),
        sa.Column('sha256', sa.String(64)),
        sa.Column('duration_seconds', sa.Float()),
        sa.Column('job_id', sa.String(64)),
        sa.Column('finalizing_since', sa.DateTime(timezone=True)),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_clip_upload_sessions_owner_user_id', 'clip_upload_sessions', ['owner_user_id'])
    op.create_index('ix_clip_upload_sessions_state', 'clip_upload_sessions', ['state'])
    op.create_index('ix_clip_upload_sessions_job_id', 'clip_upload_sessions', ['job_id'])
    op.create_index('ix_clip_upload_sessions_expires_at', 'clip_upload_sessions', ['expires_at'])
    op.create_table(
        'clip_upload_parts',
        sa.Column('session_id', sa.String(32), sa.ForeignKey('clip_upload_sessions.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('idx', sa.Integer(), primary_key=True),
        sa.Column('size_bytes', sa.Integer(), nullable=False),
        sa.Column('sha256', sa.String(64), nullable=False),
    )


def downgrade():
    op.drop_table('clip_upload_parts')
    for name in ('expires_at', 'job_id', 'state', 'owner_user_id'):
        op.drop_index(f'ix_clip_upload_sessions_{name}', table_name='clip_upload_sessions')
    op.drop_table('clip_upload_sessions')
