"""Live clipping: recorder presence, recordings, rolling-buffer segments and captures."""
from alembic import op
import sqlalchemy as sa

revision = '20261124_0038'
down_revision = '20261123_0037'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'live_recorders',
        sa.Column('id', sa.String(64), primary_key=True),
        sa.Column('heartbeat_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('detail', sa.String(300)),
    )
    op.create_table(
        'live_recordings',
        sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('owner_user_id', sa.String(64), nullable=False),
        sa.Column('source_ref', sa.String(2000), nullable=False),
        sa.Column('provider', sa.String(32), nullable=False),
        sa.Column('title', sa.String(200), nullable=False),
        sa.Column('creator_id', sa.String(32)),
        sa.Column('origin', sa.String(16), nullable=False, server_default='manual'),
        sa.Column('state', sa.String(16), nullable=False),
        sa.Column('stop_requested', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('error', sa.String(500)),
        sa.Column('segment_seconds', sa.Integer(), nullable=False),
        sa.Column('lease_owner', sa.String(64)),
        sa.Column('lease_fence', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('lease_expires_at', sa.DateTime(timezone=True)),
        sa.Column('next_seq', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('media_end', sa.Float(), nullable=False, server_default='0'),
        sa.Column('gaps_json', sa.Text(), nullable=False, server_default='[]'),
        sa.Column('run_wall_start', sa.Float()),
        sa.Column('run_media_base', sa.Float(), nullable=False, server_default='0'),
        sa.Column('reconnects', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('bytes_on_disk', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('analyzed_seq', sa.Integer(), nullable=False, server_default='-1'),
        sa.Column('analysis_json', sa.Text(), nullable=False, server_default='{}'),
        sa.Column('last_segment_at', sa.DateTime(timezone=True)),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('stopped_at', sa.DateTime(timezone=True)),
    )
    op.create_index('ix_live_recordings_owner_user_id', 'live_recordings', ['owner_user_id'])
    op.create_index('ix_live_recordings_creator_id', 'live_recordings', ['creator_id'])
    op.create_index('ix_live_recordings_state', 'live_recordings', ['state'])
    op.create_index('ix_live_recordings_lease_expires_at', 'live_recordings', ['lease_expires_at'])
    op.create_table(
        'live_creators',
        sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('owner_user_id', sa.String(64), nullable=False),
        sa.Column('name', sa.String(200), nullable=False),
        sa.Column('platform', sa.String(32), nullable=False),
        sa.Column('channel_ref', sa.String(2000), nullable=False),
        sa.Column('account_group_id', sa.String(64)),
        sa.Column('monitoring_enabled', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('prefs_json', sa.Text(), nullable=False, server_default='{}'),
        sa.Column('monitor_state', sa.String(16), nullable=False, server_default='off'),
        sa.Column('monitor_error', sa.String(500)),
        sa.Column('consecutive_failures', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('current_recording_id', sa.String(32)),
        sa.Column('last_checked_at', sa.DateTime(timezone=True)),
        sa.Column('last_live_at', sa.DateTime(timezone=True)),
        sa.Column('next_check_at', sa.DateTime(timezone=True)),
        sa.Column('check_lease_until', sa.DateTime(timezone=True)),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('owner_user_id', 'channel_ref', name='uq_live_creator_channel'),
    )
    op.create_index('ix_live_creators_owner_user_id', 'live_creators', ['owner_user_id'])
    op.create_index('ix_live_creators_next_check_at', 'live_creators', ['next_check_at'])
    op.create_table(
        'live_segments',
        sa.Column('recording_id', sa.String(32), sa.ForeignKey('live_recordings.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('seq', sa.Integer(), primary_key=True),
        sa.Column('filename', sa.String(64), nullable=False),
        sa.Column('start_offset', sa.Float(), nullable=False),
        sa.Column('duration', sa.Float(), nullable=False),
        sa.Column('size_bytes', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        'live_captures',
        sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('recording_id', sa.String(32), sa.ForeignKey('live_recordings.id', ondelete='CASCADE'), nullable=False),
        sa.Column('owner_user_id', sa.String(64), nullable=False),
        sa.Column('request_key', sa.String(64), nullable=False),
        sa.Column('reason', sa.String(300), nullable=False, server_default='manual'),
        sa.Column('trigger_kind', sa.String(24), nullable=False, server_default='manual'),
        sa.Column('seconds_requested', sa.Integer(), nullable=False),
        sa.Column('start_offset', sa.Float(), nullable=False),
        sa.Column('end_offset', sa.Float(), nullable=False),
        sa.Column('has_gap', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('state', sa.String(16), nullable=False),
        sa.Column('error', sa.String(500)),
        sa.Column('lease_owner', sa.String(64)),
        sa.Column('lease_expires_at', sa.DateTime(timezone=True)),
        sa.Column('attempts', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('upload_id', sa.String(32)),
        sa.Column('job_id', sa.String(64)),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('owner_user_id', 'request_key', name='uq_live_capture_request'),
    )
    op.create_index('ix_live_captures_recording_id', 'live_captures', ['recording_id'])
    op.create_index('ix_live_captures_owner_user_id', 'live_captures', ['owner_user_id'])
    op.create_index('ix_live_captures_state', 'live_captures', ['state'])
    op.create_index('ix_live_captures_job_id', 'live_captures', ['job_id'])


def downgrade():
    op.drop_index('ix_live_creators_next_check_at', table_name='live_creators')
    op.drop_index('ix_live_creators_owner_user_id', table_name='live_creators')
    op.drop_table('live_creators')
    for table, indexes in (('live_captures', ('job_id', 'state', 'owner_user_id', 'recording_id')),):
        for name in indexes:
            op.drop_index(f'ix_{table}_{name}', table_name=table)
    op.drop_table('live_captures')
    op.drop_table('live_segments')
    for name in ('lease_expires_at', 'state', 'creator_id', 'owner_user_id'):
        op.drop_index(f'ix_live_recordings_{name}', table_name='live_recordings')
    op.drop_table('live_recordings')
    op.drop_table('live_recorders')
