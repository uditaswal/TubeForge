from datetime import UTC, datetime, timedelta
import json
import pytest
from tubeforge.core.config import DatabaseConfig
from tubeforge.db.models import Base, PublishJobRecord, PublishingAssetRecord, SocialAccountRecord
from tubeforge.db.session import create_database
from tubeforge.pipeline.manual_publish import ManualPublishService
from tubeforge.pipeline.publication_deadline import PublicationDeadlineService


@pytest.fixture
def deadline(tmp_path, monkeypatch):
    monkeypatch.setattr('tubeforge.pipeline.manual_publish.reviewed_youtube_disclosure', lambda *args: {
        'contains_synthetic_media': False, 'reviewed_identity': 'review', 'evidence_identity': 'evidence', 'record_sha256': 'record'})
    db = create_database(DatabaseConfig(url=f"sqlite:///{tmp_path / 'deadline.db'}"))
    Base.metadata.create_all(db.engine)
    now = datetime.now(UTC)
    with db.session_factory.begin() as session:
        session.add(PublishingAssetRecord(id='asset', sha256='a'*64, staged_path='unused.mp4', source_job_id='job',
            size_bytes=42, duration_seconds=30, width=1080, height=1920, state='ready', created_at=now))
        session.add(SocialAccountRecord(id='yt', platform='youtube', display_name='Channel', external_account_id='UC-one',
            auth_type='oauth', credential_ciphertext='encrypted', scopes_json='[]', status='connected', capabilities_json='[]',
            disabled=False, is_default=False, last_validated_at=now, created_at=now, updated_at=now))
    drafts = ManualPublishService(db.session_factory)
    post = drafts.create_draft('asset', {'yt': {'title':'Episode', 'caption':'Saved description', 'visibility':'private'}})
    service = PublicationDeadlineService(db.session_factory, drafts)
    yield db, drafts, post, service, now
    db.dispose()


def arm(drafts, post, service, now):
    return service.configure(post.id, reviewed_identity=drafts.review_identity(post.id), actor='operator',
        execute_at=now+timedelta(minutes=5), submission={'scheduled_for':(now+timedelta(hours=1)).isoformat()})


def test_deadline_submits_once_at_due_time_using_existing_submit(deadline):
    db, drafts, post, service, now = deadline
    arm(drafts, post, service, now)
    options = dict(supported_platforms={'youtube'}, safety_config=None, youtube_api_audited=False)
    assert service.tick(now=now, **options) == []
    assert service.tick(now=now+timedelta(minutes=5), **options) == [{'id':post.id, 'state':'submitted'}]
    assert service.tick(now=now+timedelta(minutes=6), **options) == []
    with db.session_factory() as session:
        assert session.get(PublishJobRecord, post.id).state == 'queued'


def test_automatic_preparation_checks_frozen_account_identity_in_draft_transaction(deadline):
    db, drafts, post, _, _ = deadline
    with pytest.raises(ValueError, match='destination identity changed'):
        drafts.create_draft('asset', {'yt': {'title':'Episode', 'caption':'Saved text', 'visibility':'private'}},
            source_review_identity='review', expected_destination_identities={'yt':'old-channel'})
    with db.session_factory() as session:
        assert session.query(PublishJobRecord).count() == 1
        assert session.get(PublishJobRecord, post.id).state == 'draft'


def test_cancelled_deadline_cannot_dispatch_even_with_stale_worker_grant(deadline):
    db, drafts, post, service, now = deadline
    grant = arm(drafts, post, service, now)
    service.cancel(post.id, actor='operator')
    assert service.tick(now=now+timedelta(minutes=6), supported_platforms={'youtube'}, safety_config=None, youtube_api_audited=False) == []
    with pytest.raises(ValueError, match='cancelled'):
        drafts.submit(post.id, reviewed_identity=grant['reviewed_identity'], actor='operator', supported_platforms={'youtube'},
            scheduled_for=now+timedelta(hours=1), expected_dispatch_grant=grant)


def test_expired_slot_needs_attention_without_retry_loop(deadline):
    db, drafts, post, service, now = deadline
    arm(drafts, post, service, now)
    options = dict(supported_platforms={'youtube'}, safety_config=None, youtube_api_audited=False)
    assert service.tick(now=now+timedelta(hours=2), **options)[0]['state'] == 'needs_attention'
    assert service.tick(now=now+timedelta(hours=3), **options) == []


def test_metadata_edit_invalidates_armed_deadline_and_stale_review(deadline):
    db, drafts, post, service, now = deadline
    grant = arm(drafts, post, service, now)
    result = drafts.edit_metadata(post.id, reviewed_identity=grant['reviewed_identity'],
        destination_updates={'yt': {'caption': 'Selected new description', 'tags': ['Mahabharat']}}, actor='operator')
    assert result['reviewed_identity'] != grant['reviewed_identity']
    assert drafts.deliveries(post.id)[0].metadata_json.find('Selected new description') >= 0
    assert service.tick(now=now+timedelta(minutes=6), supported_platforms={'youtube'}, safety_config=None, youtube_api_audited=False) == []
    with db.session_factory() as session:
        assert json.loads(session.get(PublishJobRecord, post.id).metadata_json)['dispatch_deadline']['state'] == 'needs_review'
    with pytest.raises(ValueError, match='reload'):
        drafts.edit_metadata(post.id, reviewed_identity=grant['reviewed_identity'], destination_updates={'yt': {'caption':'Stale'}}, actor='operator')


def test_metadata_validation_is_atomic_and_disclosure_is_locked(deadline):
    db, drafts, post, service, now = deadline
    identity = drafts.review_identity(post.id)
    with pytest.raises(ValueError, match='title and tags only'):
        drafts.edit_metadata(post.id, reviewed_identity=identity, destination_updates={'yt': {'contains_synthetic_media': True}}, actor='operator')
    assert drafts.review_identity(post.id) == identity
    with pytest.raises(ValueError, match='description'):
        drafts.edit_metadata(post.id, reviewed_identity=identity, destination_updates={'yt': {'caption':'<invalid>'}}, actor='operator')
    assert drafts.review_identity(post.id) == identity


def test_sql_series_barrier_requires_confirmed_public_predecessor(deadline):
    from types import SimpleNamespace
    from sqlalchemy import select
    from tubeforge.db.models import TopicRecord, DestinationDeliveryRecord
    from tubeforge.pipeline.series_release import predecessor_blocker
    db, drafts, post, service, now = deadline
    with db.session_factory.begin() as session:
        for number, job in [(1, 'job'), (2, 'job-two')]:
            session.add(TopicRecord(id=f'batch-ep-{number}', title='Episode', notes='Story', status='generating',
                generation_job_id=job, options_json=json.dumps({'batch_plan': {'series_id':'series',
                    'episode_number':number, 'destination_account_ids':['yt']}}), priority=0, attempts=1, created_at=now, updated_at=now))
        session.add(PublishingAssetRecord(id='next-asset', sha256='b'*64, staged_path='next.mp4', source_job_id='job-two',
            size_bytes=42, duration_seconds=30, width=1080, height=1920, state='ready', created_at=now))
    with db.session_factory.begin() as session:
        delivery = SimpleNamespace(asset_id='next-asset')
        assert 'confirmed publication' in predecessor_blocker(session, delivery)
        previous = session.scalar(select(DestinationDeliveryRecord).where(DestinationDeliveryRecord.publish_job_id==post.id))
        previous.state, previous.remote_id, previous.observed_visibility = 'published', 'remote', 'private'
        session.flush()
        assert 'confirmed publication' in predecessor_blocker(session, delivery)
        previous.observed_visibility='public'
        session.flush()
        assert predecessor_blocker(session, delivery) is None


def test_day_review_single_youtube_uses_saved_description_and_dispatch_preferences(deadline, monkeypatch):
    from types import SimpleNamespace as Row
    from tubeforge.db.models import TopicRecord
    from tubeforge.pipeline.publication_crosspost import DayReviewCrosspost
    db, drafts, _, service, now = deadline
    digest = 'c' * 64
    with db.session_factory.begin() as session:
        session.add(TopicRecord(id='batch-single', title='Single', notes='Story', status='generating', generation_job_id='single-job',
            options_json=json.dumps({'batch_plan': {'description':'Selected episode description','tags':['Mahabharat'],
                'dispatch_mode':'deadline', 'dispatch_lead_minutes':45, 'publish_at':'2026-12-01T13:00:00+05:30'}}),
            priority=0, attempts=1, created_at=now, updated_at=now))
        session.add(PublishingAssetRecord(id='single-asset', sha256=digest, staged_path='unused-single.mp4', source_job_id='single-job',
            size_bytes=42, duration_seconds=30, width=1080, height=1920, state='ready', created_at=now))
    snapshot = dict(available=True, qa_ok=True, state='approved', decision='approved', reviewed_identity='review',
        checksum=digest, script={}, reviewed_checksums={'final':digest}, job_id='single-job')
    reviews = Row(_snapshot=lambda session, topic: snapshot)
    assets = Row(register_final=lambda job: Row(id='single-asset', sha256=digest))
    monkeypatch.setattr('tubeforge.pipeline.publication_crosspost.ContentPackage', Row(model_validate=lambda package: package))
    monkeypatch.setattr('tubeforge.pipeline.publication_crosspost.suggest', lambda package: {'title':'Episode', 'description':'Generated default', 'tags':[]})
    post = DayReviewCrosspost(db.session_factory, reviews, assets, drafts).prepare('single','review',['yt'])
    metadata = json.loads(drafts.deliveries(post.id)[0].metadata_json)
    assert metadata['caption'] == 'Selected episode description'
    assert metadata['tags'] == ['Mahabharat']
    assert json.loads(post.metadata_json)['dispatch_preferences']['execute_at'] == '2026-12-01T12:15:00+05:30'


def series_posts(deadline):
    db,drafts,first,service,now=deadline
    with db.session_factory.begin() as session:
        session.add(PublishingAssetRecord(id='asset-two',sha256='d'*64,staged_path='unused-two.mp4',source_job_id='job-two',
            size_bytes=42,duration_seconds=30,width=1080,height=1920,state='ready',created_at=now))
    second=drafts.create_draft('asset-two',{'yt':{'title':'Episode two','caption':'Description two','visibility':'private'}})
    with db.session_factory.begin() as session:
        for post in (first,second):
            row=session.get(PublishJobRecord,post.id)
            data=json.loads(row.metadata_json)
            data['dispatch_preferences']={'profile_id':'series','mode':'deadline',
                'execute_at':(now+timedelta(minutes=5)).isoformat(),'scheduled_for':(now+timedelta(hours=1)).isoformat()}
            row.metadata_json=json.dumps(data)
    entries=[dict(post_id=post.id,reviewed_identity=drafts.review_identity(post.id)) for post in (first,second)]
    return db,service,entries


def test_series_deadlines_are_atomic_for_stale_exact_identity(deadline):
    db,service,entries=series_posts(deadline)
    entries[1]['reviewed_identity']='0'*64
    with pytest.raises(ValueError,match='draft changed'):
        service.configure_many(entries,actor='operator',profile_id='series')
    with db.session_factory() as session:
        assert all('dispatch_deadline' not in json.loads(session.get(PublishJobRecord,e['post_id']).metadata_json) for e in entries)


def test_series_deadlines_use_saved_preferences_and_runtime_limit(deadline,monkeypatch):
    from types import SimpleNamespace
    db,service,entries=series_posts(deadline)
    monkeypatch.setattr('tubeforge.core.runtime_settings.shared',lambda:SimpleNamespace(value=lambda key,default:1))
    with pytest.raises(ValueError,match='1–1'):
        service.configure_many(entries,actor='operator',profile_id='series')
    monkeypatch.setattr('tubeforge.core.runtime_settings.shared',lambda:SimpleNamespace(value=lambda key,default:30))
    armed=service.configure_many(entries,actor='operator',profile_id='series')
    assert len(armed)==2
    assert all(item['deadline']['submission']['allow_future_public_youtube'] is False for item in armed)
    assert all(item['deadline']['actor']=='operator' for item in armed)
    with pytest.raises(ValueError,match='does not use this series'):
        service.configure_many(entries,actor='operator',profile_id='other-series')
