import json
from types import SimpleNamespace as Row
from unittest.mock import Mock
from tubeforge.pipeline.series_release import predecessor_blocker


def session_for(number, previous, receipts):
    session = Mock()
    session.get.return_value = Row(source_job_id='current')
    session.scalar.return_value = Row(options_json=json.dumps({'batch_plan': {'series_id': 'series', 'episode_number': number}}))
    session.scalars.side_effect = [Mock(all=lambda: previous), Mock(all=lambda: receipts)]
    return session


def prior(job='prior'):
    return Row(generation_job_id=job, options_json=json.dumps({'batch_plan': {
        'series_id': 'series', 'episode_number': 1, 'destination_account_ids': ['yt', 'ig']}}))


def test_first_episode_is_not_blocked():
    assert predecessor_blocker(session_for(1, [], []), Row(asset_id='asset')) is None


def test_missing_or_unproduced_predecessor_blocks():
    assert 'missing episode 1' in predecessor_blocker(session_for(2, [], []), Row(asset_id='asset'))
    assert 'generation' in predecessor_blocker(session_for(2, [prior(None)], []), Row(asset_id='asset'))


def test_partial_and_scheduled_receipts_do_not_advance_series():
    yt = Row(state='published', remote_id='yt-1', account_id='yt', platform='youtube', observed_visibility='public')
    ig = Row(state='scheduled', remote_id='ig-1', account_id='ig', platform='instagram')
    assert 'confirmed publication' in predecessor_blocker(session_for(2, [prior()], [yt]), Row(asset_id='asset'))
    assert 'confirmed publication' in predecessor_blocker(session_for(2, [prior()], [yt, ig]), Row(asset_id='asset'))
    ig.state = 'published'
    assert predecessor_blocker(session_for(2, [prior()], [yt, ig]), Row(asset_id='asset')) is None


def test_private_youtube_receipt_is_not_public_release():
    receipts = [Row(state='published', remote_id='yt', account_id='yt', platform='youtube', observed_visibility='private'),
        Row(state='published', remote_id='ig', account_id='ig', platform='instagram')]
    assert 'confirmed publication' in predecessor_blocker(session_for(2, [prior()], receipts), Row(asset_id='asset'))


def test_archived_regeneration_does_not_replace_current_predecessor():
    current = prior(None)
    archived = prior('stale-published-job')
    options = json.loads(archived.options_json)
    options['batch_history'] = True
    archived.options_json = json.dumps(options)
    # A stale published archive must not let the unproduced current episode pass.
    assert 'generation' in predecessor_blocker(session_for(2, [current, archived], []), Row(asset_id='asset'))
    # An unproduced archive must not hold a confirmed current predecessor either.
    archived.generation_job_id = None
    receipts = [Row(state='published', remote_id='yt', account_id='yt', platform='youtube', observed_visibility='public'),
                Row(state='published', remote_id='ig', account_id='ig', platform='instagram')]
    assert predecessor_blocker(session_for(2, [prior(), archived], receipts), Row(asset_id='asset')) is None


def test_duplicate_active_predecessors_fail_closed():
    assert 'duplicate active' in predecessor_blocker(session_for(2, [prior(), prior('other')], []), Row(asset_id='asset'))
