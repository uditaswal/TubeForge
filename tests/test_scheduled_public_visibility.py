from datetime import UTC, datetime, timedelta
from types import SimpleNamespace as Row
from tubeforge.pipeline.delivery_executor import DeliveryExecutor


def test_scheduled_youtube_matches_public_only_after_due_and_exact_metadata():
    claim = Row(platform='youtube', external_account_id='channel')
    metadata = dict(title='Episode', caption='Description', visibility='private', expect_publish_at=True,
        scheduled_for=(datetime.now(UTC) - timedelta(minutes=1)).isoformat())
    observed = Row(external_account_id='channel', title='Episode', caption='Description', privacy='public', publish_at=None)
    assert DeliveryExecutor._matches(claim, metadata, observed)
    observed.caption = 'Changed'
    assert not DeliveryExecutor._matches(claim, metadata, observed)
    observed.caption = 'Description'
    metadata['scheduled_for'] = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    assert not DeliveryExecutor._matches(claim, metadata, observed)


def test_private_scheduled_receipt_still_requires_matching_publish_time():
    stamp = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    claim = Row(platform='youtube', external_account_id='channel')
    metadata = dict(title='Episode', caption='Description', visibility='private', expect_publish_at=True, scheduled_for=stamp)
    observed = Row(external_account_id='channel', title='Episode', caption='Description', privacy='private', publish_at=stamp)
    assert DeliveryExecutor._matches(claim, metadata, observed)
    observed.publish_at = None
    assert not DeliveryExecutor._matches(claim, metadata, observed)
