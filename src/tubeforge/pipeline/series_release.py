"""Series ordering fence evaluated within the existing delivery claim transaction."""
import json
from sqlalchemy import select, or_
from tubeforge.db.models import TopicRecord, PublishingAssetRecord, DestinationDeliveryRecord


def predecessor_blocker(session, delivery):
    asset = session.get(PublishingAssetRecord, delivery.asset_id)
    if asset is None or not asset.source_job_id:
        return None
    topic = session.scalar(select(TopicRecord).where(TopicRecord.generation_job_id == asset.source_job_id))
    if topic is None:
        return None
    episode = json.loads(topic.options_json).get('batch_plan', {})
    series, number = episode.get('series_id'), episode.get('episode_number')
    if not series or not number or number == 1:
        return None
    # All earlier numbered episodes must exist and have confirmed required receipts.
    prior = session.scalars(select(TopicRecord).where(
        TopicRecord.id.like('batch-%'),
        or_(TopicRecord.generation_job_id.is_(None), TopicRecord.generation_job_id != asset.source_job_id),
    )).all()
    episodes = {}
    for row in prior:
        options = json.loads(row.options_json)
        if options.get('batch_history'):
            continue
        short = options.get('batch_plan', {})
        if short.get('series_id') == series and short.get('episode_number', number) < number:
            if short['episode_number'] in episodes:
                return f"episode {short['episode_number']} has duplicate active series entries"
            episodes[short['episode_number']] = (row, short)
    for expected in range(1, number):
        if expected not in episodes:
            return f'waiting for missing episode {expected}'
        previous, short = episodes[expected]
        if not previous.generation_job_id:
            return f'waiting for episode {expected} generation'
        receipts = session.scalars(select(DestinationDeliveryRecord).join(
            PublishingAssetRecord, PublishingAssetRecord.id == DestinationDeliveryRecord.asset_id,
        ).where(PublishingAssetRecord.source_job_id == previous.generation_job_id,
                DestinationDeliveryRecord.required.is_(True))).all()
        required_ids = set(short.get('destination_account_ids', []))
        if not receipts or any(r.state != 'published' or not r.remote_id or (r.platform == 'youtube' and r.observed_visibility != 'public') for r in receipts) or required_ids - {r.account_id for r in receipts}:
            return f'waiting for episode {expected} confirmed publication'
    return None
