import pytest
from tubeforge.batch_plans import BatchShort
from tubeforge.core.config import DatabaseConfig
from tubeforge.db.models import Base
from tubeforge.db.session import create_database
from tubeforge.db.story_profiles import StoryProfile, StoryProfileRepository


@pytest.fixture
def profiles(tmp_path):
    db = create_database(DatabaseConfig(url=f"sqlite:///{tmp_path / 'profiles.db'}"))
    Base.metadata.create_all(db.engine)
    yield StoryProfileRepository(db.session_factory)
    db.dispose()


def test_profile_revisions_defaults_and_explicit_episode_overrides(profiles):
    first = profiles.save('mahabharat', StoryProfile(name='Mahabharat', description='Default',
        captions_enabled=False, ai_guidance='Keep continuity'), expected_revision=0, actor='operator')
    inherited = profiles.apply(BatchShort(id='one', title='One', concept='Story'), first)
    assert inherited.description == 'Default' and not inherited.captions_enabled
    assert inherited.profile_revision == 1
    override = profiles.apply(BatchShort(id='two', title='Two', concept='Story',
        description='Custom', captions_enabled=True), first)
    assert override.description == 'Custom' and override.captions_enabled
    profiles.save('mahabharat', StoryProfile(name='New name'), expected_revision=1, actor='operator')
    assert profiles.get('mahabharat')['revision'] == 2
    assert inherited.description == 'Default'
    with pytest.raises(ValueError, match='changed'):
        profiles.save('mahabharat', StoryProfile(name='Stale'), expected_revision=1, actor='operator')


def test_profile_accounts_must_exist(profiles):
    with pytest.raises(ValueError, match='available'):
        profiles.save('series', StoryProfile(name='Series', destination_account_ids=['missing']),
            expected_revision=0, actor='operator')
    assert profiles.list() == []


def test_profile_slots_reject_duplicates():
    with pytest.raises(ValueError, match='distinct'):
        StoryProfile(name='Series', slots=['09:00', '09:00'])


def test_profile_calendar_assigns_ordered_three_daily_slots(profiles):
    from datetime import date
    from tubeforge.db.story_profiles import schedule_episodes
    profile = profiles.save('series', StoryProfile(name='Series'), expected_revision=0, actor='operator')
    shorts = [BatchShort(id=f'ep-{n}', title=f'Episode {n}', concept='Story') for n in range(1, 5)]
    planned = schedule_episodes(shorts, profile, start_date=date(2026, 12, 1), series_id='season-one')
    assert [s.episode_number for s in planned] == [1, 2, 3, 4]
    assert [s.publish_at.isoformat() for s in planned] == [
        '2026-12-01T09:00:00+05:30', '2026-12-01T13:00:00+05:30',
        '2026-12-01T19:00:00+05:30', '2026-12-02T09:00:00+05:30']
    assert all(s.series_id == 'season-one' for s in planned)
    assert shorts[0].publish_at is None


def test_profile_calendar_rejects_ambiguous_dst_and_duplicate_episodes(profiles):
    from datetime import date
    from tubeforge.db.story_profiles import schedule_episodes
    profile = profiles.save('series', StoryProfile(name='Series', timezone='America/New_York', slots=['01:30']),
        expected_revision=0, actor='operator')
    short = BatchShort(id='ep', title='Episode', concept='Story')
    with pytest.raises(ValueError, match='daylight-saving'):
        schedule_episodes([short], profile, start_date=date(2026, 11, 1), series_id='series')
    with pytest.raises(ValueError, match='unique'):
        schedule_episodes([short.model_copy(update={'episode_number': 1})] * 2,
            profile, start_date=date(2026, 12, 1), series_id='series')


def test_dispatch_defaults_snapshot_with_explicit_episode_override(profiles):
    from tubeforge.pipeline.publication_deadline import episode_dispatch_preferences
    profile = profiles.save('series', StoryProfile(name='Series', dispatch_mode='deadline', dispatch_lead_minutes=45),
        expected_revision=0, actor='operator')
    short = BatchShort(id='ep', title='Episode', concept='Story', publish_at='2026-12-01T13:00:00+05:30')
    inherited = profiles.apply(short, profile)
    preferences = episode_dispatch_preferences(inherited.model_dump(mode='json'))
    assert preferences['execute_at'] == '2026-12-01T12:15:00+05:30'
    assert preferences['profile_revision'] == 1
    override = profiles.apply(short.model_copy(update={'dispatch_mode': 'manual'}), profile)
    assert episode_dispatch_preferences(override.model_dump(mode='json'))['mode'] == 'manual'


def test_creative_defaults_are_versioned_and_episode_overrides_win(profiles):
    first = profiles.save('creative', StoryProfile(name='Series', audience='First-time viewers', visual_source='stock',
        show_source_credit=True, channel_watermark='Series'), expected_revision=0, actor='operator')
    short=profiles.apply(BatchShort(id='one',title='One',concept='Story',visual_source='generated'),first)
    assert short.audience == 'First-time viewers' and short.show_source_credit
    assert short.visual_source == 'generated' and short.channel_watermark == 'Series'
    profiles.save('creative',StoryProfile(name='Changed',slots=['08:00']),expected_revision=1,actor='operator')
    assert profiles.get('creative',1)['settings']['slots'] == ['09:00','13:00','19:00']


def test_mahabharat_uses_registry_kahani_route(profiles):
    from pathlib import Path
    from tubeforge.core.config import load_settings
    from tubeforge.pipeline import registry
    from tubeforge.scheduling.batch_requests import build_batch_request
    saved=profiles.save('mahabharat',StoryProfile(name='Mahabharat',profile='kahani'),expected_revision=0,actor='operator')
    episode=profiles.apply(BatchShort(id='kuru-one',title='Kuru story',concept='Explain Shantanu',length_s=45),saved)
    assert episode.profile=='kahani' and episode.language=='hi'
    request=build_batch_request(episode,load_settings(Path('config/default.yaml')))
    assert registry.for_request(request).key=='kahani'
    assert request.language=='hi'


def test_story_profile_links_existing_account_group(profiles):
    from datetime import UTC, datetime
    from tubeforge.db.models import AccountGroupRecord, SocialAccountRecord
    now=datetime.now(UTC)
    with profiles.sessions.begin() as session:
        session.add(AccountGroupRecord(id='brand',name='Brand',category='stories',default_description='',created_at=now,updated_at=now))
        session.add(SocialAccountRecord(id='brand-yt',group_id='brand',platform='youtube',display_name='Brand YouTube',
            auth_type='manual',scopes_json='[]',capabilities_json='[]',status='unconfigured',disabled=False,is_default=False,created_at=now,updated_at=now))
    saved=profiles.save('story',StoryProfile(name='Story',account_group_id='brand'),expected_revision=0,actor='operator')
    assert saved['settings']['destination_account_ids']==['brand-yt']
    episode=profiles.apply(BatchShort(id='one',title='One',concept='Story'),saved)
    assert episode.account_group_id=='brand' and episode.destination_account_ids==['brand-yt']


def test_voice_choices_respect_selected_pipeline():
    assert BatchShort(id='en',title='English',concept='Story',profile='standard',voice_id='af_heart').voice_id=='af_heart'
    assert StoryProfile(name='Hindi',profile='kahani',voice_id='hf_beta').language=='hi'
    with pytest.raises(ValueError,match='Kahani Hindi voice'):
        BatchShort(id='hi',title='Hindi',concept='Story',profile='kahani',voice_id='af_heart')
    with pytest.raises(ValueError,match='Kahani Hindi voice'):
        StoryProfile(name='Hindi',profile='kahani',voice_id='piper')


def test_group_platform_choice_is_explicit_and_preserves_existing_episode_snapshots(profiles):
    from datetime import UTC, datetime
    from tubeforge.db.models import AccountGroupRecord, SocialAccountRecord
    now = datetime.now(UTC)
    with profiles.sessions.begin() as session:
        session.add(AccountGroupRecord(id='both', name='Both', category='stories', default_description='', created_at=now, updated_at=now))
        for platform in ['youtube', 'instagram']:
            session.add(SocialAccountRecord(id=platform, group_id='both', platform=platform, display_name=platform,
                external_account_id='external-' + platform, auth_type='manual', status='unconfigured', created_at=now, updated_at=now))
    legacy = profiles.save('series', StoryProfile(name='Legacy', account_group_id='both'), expected_revision=0, actor='operator')
    old_episode = profiles.apply(BatchShort(id='old', title='Old', concept='Story'), legacy)
    assert set(old_episode.destination_account_ids) == {'youtube', 'instagram'}
    selected = profiles.save('series', StoryProfile(name='YouTube series', account_group_id='both', group_platforms=['youtube']), expected_revision=1, actor='operator')
    episode = profiles.apply(BatchShort(id='new', title='New', concept='Story'), selected)
    assert episode.destination_account_ids == ['youtube']
    assert episode.destination_identities == {'youtube': 'external-youtube'}
    assert set(old_episode.destination_account_ids) == {'youtube', 'instagram'}
    assert profiles.get('series', 1)['settings']['group_platforms'] is None
    with pytest.raises(ValueError, match='distinct'):
        StoryProfile(name='Invalid', group_platforms=['youtube', 'youtube'])
