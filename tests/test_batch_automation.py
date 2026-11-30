from datetime import UTC, datetime, timedelta
import pytest
from tubeforge.batch_plans import BatchShort
from tubeforge.core.config import DatabaseConfig
from tubeforge.db.models import Base
from tubeforge.db.session import create_database
from tubeforge.db.repositories import JobRepository, ScheduleRepository, TopicRepository
from tubeforge.db.batch_plans import BatchPlanRepository
from tubeforge.db.batch_automation import BatchAutomationRepository
from tubeforge.scheduling.service import SchedulerService
from tubeforge.domain.states import JobState
from test_batch_queue import request


@pytest.fixture
def automation(tmp_path):
    db = create_database(DatabaseConfig(url=f"sqlite:///{tmp_path / 'automation.db'}"))
    Base.metadata.create_all(db.engine)
    plans = BatchPlanRepository(db.session_factory)
    plans.import_shorts([BatchShort(id=str(i), title=str(i), concept='Concept', beats=[{'t': 0, 'point': 'Hook'}], publish_at='2026-11-02T09:00:00+05:30') for i in range(3)], commit=True, plan_id='week')
    control = BatchAutomationRepository(db.session_factory)
    now = datetime(2026, 11, 1, 16, 0, tzinfo=UTC)  # 21:30 IST
    control.configure('week', enabled=True, start_time='22:00', timezone='Asia/Kolkata', day_offset=1, now=now)
    scheduler = SchedulerService(ScheduleRepository(db.session_factory), TopicRepository(db.session_factory), scheduler_id='test')
    scheduler.batch_request_factory = request
    yield db, plans, control, scheduler, now
    db.dispose()


def test_not_due_due_local_offset_double_fire_and_no_approval(automation):
    db, plans, control, scheduler, now = automation
    assert control.get('unknown')['enabled'] is False
    assert control.get('week')['next_run_at'] == '2026-11-01T22:00:00+05:30'
    assert scheduler.tick(now=now) == []
    result = scheduler.tick(now=now + timedelta(minutes=30))[0]
    assert result['state'] == 'done' and len(result['items']) == 3
    assert result['target_day'] == '2026-11-02'
    assert scheduler.tick(now=now + timedelta(minutes=30)) == []
    jobs = JobRepository(db.session_factory).list_recent()
    assert len(jobs) == 3 and all(job.request.review_mode == 'manual' for job in jobs)
    assert control.get('week')['last_run']['state'] == 'done'


def test_hold_blocks_scheduled_manual_creation_and_worker_claims(automation):
    db, plans, control, scheduler, now = automation
    control.hold(True)
    assert scheduler.tick(now=now + timedelta(minutes=30))[0]['reason'] == 'hold'
    with pytest.raises(ValueError, match='hold'):
        plans.produce(['0'], request)
    control.hold(False)
    plans.produce(['0'], request)
    control.hold(True)
    assert JobRepository(db.session_factory).claim_oldest_eligible('worker', now=now, lease_seconds=60) is None
    control.hold(False)
    assert JobRepository(db.session_factory).claim_oldest_eligible('worker', now=now, lease_seconds=60) is not None


def test_restart_mid_submission_reuses_jobs_and_recovers_lease(automation):
    db, plans, control, scheduler, now = automation
    class Killed(BaseException):
        pass
    calls = []
    def interrupted(short):
        calls.append(short.id)
        if short.id == '1':
            raise Killed()
        return request(short)
    scheduler.batch_request_factory = interrupted
    with pytest.raises(Killed):
        scheduler.tick(now=now + timedelta(minutes=30))
    assert len(JobRepository(db.session_factory).list_recent()) == 1
    assert control.get('week')['last_run']['state'] == 'running'
    scheduler.batch_request_factory = request
    assert scheduler.tick(now=now + timedelta(minutes=31))[0]['state'] == 'running'
    result = scheduler.tick(now=now + timedelta(minutes=36))[0]
    assert result['state'] == 'done'
    assert result['items'][0]['action'] == 'skipped'
    assert len(JobRepository(db.session_factory).list_recent()) == 3


def test_existing_exhausted_job_not_replaced(automation):
    db, plans, control, scheduler, now = automation
    jobs = JobRepository(db.session_factory)
    original = plans.produce(['0'], request)[0]['job_id']
    jobs.update_state(original, JobState.FAILED_VALIDATION, failure_message='two-attempt allowance exhausted')
    result = scheduler.tick(now=now + timedelta(minutes=30))[0]
    assert result['items'][0]['job_id'] == original
    assert result['items'][0]['action'] == 'skipped'
    assert result['items'][0]['status'] == 'needs operator decision'
    assert jobs.get(original).failure_message == 'two-attempt allowance exhausted'


def test_hold_during_submission_stops_remaining_creations_and_can_resume(automation):
    db, plans, control, scheduler, now = automation
    calls = []
    def pausing(short):
        calls.append(short.id)
        if short.id == '1':
            control.hold(True)
        return request(short)
    scheduler.batch_request_factory = pausing
    result = scheduler.tick(now=now + timedelta(minutes=30))[0]
    assert result['state'] == 'pending'
    assert len(JobRepository(db.session_factory).list_recent()) == 1
    control.hold(False)
    scheduler.batch_request_factory = request
    assert scheduler.tick(now=now + timedelta(minutes=31))[0]['state'] == 'done'
    assert len(JobRepository(db.session_factory).list_recent()) == 3


def test_hold_migration_upgrades_existing_schema(tmp_path):
    from argparse import Namespace
    from pathlib import Path
    from alembic import command
    from alembic.config import Config
    root = Path(__file__).resolve().parents[1]
    path = tmp_path / 'migration.db'
    config = Config(str(root / 'alembic.ini'))
    config.set_main_option('script_location', str(root / 'migrations'))
    config.cmd_opts = Namespace(x=[f'database_url=sqlite:///{path}'])
    command.upgrade(config, '20261022_0030')
    command.upgrade(config, 'head')
    database = create_database(DatabaseConfig(url=f'sqlite:///{path}'))
    try:
        control = BatchAutomationRepository(database.session_factory)
        assert control.hold() is False
        assert control.hold(True) is True
    finally:
        database.dispose()


def test_pending_edit_rejects_stale_copy_and_queued_episode(automation):
    db, plans, _, _, _ = automation
    original = plans.list()[0]['short']
    replacement = BatchShort.model_validate({**original, 'description': 'Episode description',
        'ai_guidance': 'Keep the names consistent'})
    saved = plans.edit_pending(original['id'], expected=original, replacement=replacement)
    assert saved['description'] == 'Episode description'
    with pytest.raises(ValueError, match='changed'):
        plans.edit_pending(original['id'], expected=original, replacement=replacement)
    plans.produce([original['id']], request)
    with pytest.raises(ValueError, match='already queued'):
        plans.edit_pending(original['id'], expected=saved, replacement=replacement)


def test_edit_during_request_build_cannot_queue_old_episode(automation):
    db, plans, _, _, _ = automation
    original = plans.list()[0]['short']
    def racing_builder(short):
        plans.edit_pending(short.id, expected=original,
            replacement=short.model_copy(update={'concept': 'New direction'}))
        return request(short)
    with pytest.raises(ValueError, match='changed during preparation'):
        plans.produce([original['id']], racing_builder)
    assert not JobRepository(db.session_factory).list_recent()
    assert plans.list()[0]['short']['concept'] == 'New direction'


def test_profile_destinations_and_description_reach_job_and_changed_identity_is_refused(automation):
    from tubeforge.db.repositories import SocialAccountRepository
    from tubeforge.db.models import SocialAccountRecord
    from tubeforge.db.story_profiles import StoryProfile, StoryProfileRepository
    db, plans, _, _, _ = automation
    SocialAccountRepository(db.session_factory).create('yt', platform='youtube', display_name='Series channel',
        external_account_id='channel-original', auth_type='manual', credential_ciphertext=None,
        scopes=(), capabilities=())
    profiles = StoryProfileRepository(db.session_factory)
    profile = profiles.save('series', StoryProfile(name='Series', destination_account_ids=['yt'],
        description='Reviewed default description'), expected_revision=0, actor='operator')
    shorts = [profiles.apply(BatchShort(id=f'profile-{n}', title=f'Episode {n}', concept='Story'), profile) for n in range(2)]
    plans.import_shorts(shorts, commit=True, plan_id='series')
    result = plans.produce(['profile-0'], request)[0]
    jobs = JobRepository(db.session_factory)
    assert jobs.video_description(result['job_id']) == 'Reviewed default description'
    assert jobs.destination_intents(result['job_id'])[0]['account_id'] == 'yt'
    with db.session_factory.begin() as session:
        session.get(SocialAccountRecord, 'yt').external_account_id = 'different-channel'
    with pytest.raises(ValueError, match='identity changed'):
        plans.produce(['profile-1'], request)


def test_series_episode_number_cannot_be_imported_under_two_ids(automation):
    _, plans, _, _, _ = automation
    one = BatchShort(id='first', title='One', concept='Story', series_id='series', episode_number=1)
    plans.import_shorts([one], commit=True)
    with pytest.raises(ValueError, match='already assigned'):
        plans.import_shorts([one.model_copy(update={'id': 'second'})], commit=True)
    assert not any(item['short']['id'] == 'second' for item in plans.list())


def test_history_does_not_occupy_series_number_and_pending_edit_checks_active_identity(automation):
    import json
    from tubeforge.db.models import TopicRecord
    db, plans, _, _, now = automation
    archived = BatchShort(id='old', title='Old', concept='Story', series_id='series', episode_number=1)
    with db.session_factory.begin() as session:
        session.add(TopicRecord(id='batch-history-old', title='Old', options_json=json.dumps({
            'batch_plan': archived.model_dump(mode='json'), 'batch_history': True}), created_at=now, updated_at=now))
    one = archived.model_copy(update={'id': 'current'})
    two = archived.model_copy(update={'id': 'next', 'episode_number': 2})
    plans.import_shorts([one, two], commit=True)
    original = next(item['short'] for item in plans.list() if item['short']['id'] == 'next')
    with pytest.raises(ValueError, match='already assigned'):
        plans.edit_pending('next', expected=original, replacement=two.model_copy(update={'episode_number': 1}))
    assert next(item['short'] for item in plans.list() if item['short']['id'] == 'next') == original
    # A different series can use the same number; returning to this series can
    # reuse the vacated slot despite its archived copy.
    current = next(item['short'] for item in plans.list() if item['short']['id'] == 'current')
    saved = plans.edit_pending('current', expected=current, replacement=one.model_copy(update={'series_id': 'other'}))
    changed = plans.edit_pending('next', expected=original, replacement=two.model_copy(update={'episode_number': 1}))
    assert changed['episode_number'] == 1 and saved['series_id'] == 'other'


def test_missed_production_recovery_uses_persisted_dates_one_cycle_at_a_time(automation):
    db, plans, control, scheduler, now = automation
    for day in (3, 4):
        plans.import_shorts([BatchShort(id=f'day-{day}', title=f'Day {day}', concept='Story',
            publish_at=f'2026-11-0{day}T09:00:00+05:30')], commit=True, plan_id='week')
    due = control.get('week')['next_run_at']
    after_downtime = now + timedelta(days=2, hours=1)
    # Changing recovery policy alone must not erase the persisted old due date.
    control.configure('week', enabled=True, start_time='22:00', timezone='Asia/Kolkata', day_offset=1,
                      catch_up_missed=True, now=after_downtime)
    assert control.get('week')['next_run_at'] == due
    targets = []
    for _ in range(3):
        result = scheduler.tick(now=after_downtime)[0]
        targets.append(result['target_day'])
        assert result['state'] == 'done'
    assert targets == ['2026-11-02', '2026-11-03', '2026-11-04']
    assert result['recovery_pending'] is False
    assert scheduler.tick(now=after_downtime) == []
    jobs = JobRepository(db.session_factory).list_recent()
    assert len(jobs) == 5 and all(job.request.review_mode == 'manual' for job in jobs)


def test_skip_policy_records_missed_dates_instead_of_silently_losing_them(automation):
    _, _, control, scheduler, now = automation
    result = scheduler.tick(now=now + timedelta(days=2, hours=1))[0]
    assert result['target_day'] == '2026-11-02'
    assert result['skipped_production_days'] == {'from': '2026-11-03', 'through': '2026-11-04'}
    assert control.get('week')['last_run']['result']['skipped_production_days'] == result['skipped_production_days']
