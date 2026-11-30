"""Versioned content defaults for ordinary batch jobs, never account credentials."""
import json
from datetime import UTC, datetime
from zoneinfo import ZoneInfo
from typing import Literal
from pydantic import ConfigDict, Field, model_validator
from sqlalchemy import select, text
from tubeforge.db.models import AccountGroupRecord, SocialAccountRecord, StoryProfileRevisionRecord


from tubeforge.domain.studio_options import StudioCreativeOptions, CREATIVE_OPTION_KEYS


class StoryProfile(StudioCreativeOptions):
    model_config = ConfigDict(extra='forbid')
    profile: Literal['standard', 'kahani'] = 'standard'
    account_group_id: str | None = Field(default=None, max_length=64)
    group_platforms: list[Literal['youtube', 'instagram']] | None = Field(default=None, min_length=1, max_length=2)
    name: str = Field(min_length=1, max_length=200)
    destination_account_ids: list[str] = Field(default_factory=list, max_length=2)
    music_track: str | None = Field(default=None, max_length=200)
    voice_id: str | None = Field(default=None, max_length=200)
    script_model: Literal['gpt-sol', 'sonnet-medium', 'opus'] | None = None
    ai_guidance: str = Field(default='', max_length=4000)
    description: str | None = Field(default=None, min_length=1, max_length=5000)
    language: str = Field(default="en", pattern=r"^[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})?$")
    captions_enabled: bool = True
    dispatch_mode: Literal['manual', 'deadline'] = 'manual'
    prepare_draft_after_review: bool = False
    dispatch_lead_minutes: int = Field(default=30, ge=1, le=10080)
    timezone: str = 'Asia/Kolkata'
    slots: list[str] = Field(default_factory=lambda: ['09:00', '13:00', '19:00'], min_length=1, max_length=24)

    @model_validator(mode='after')
    def validate_calendar(self):
        import re
        from tubeforge.pipeline.registry import for_batch_profile
        for_batch_profile(self.profile)
        if self.profile == 'kahani':
            self.language = 'hi'
            from typing import get_args
            from tubeforge.rendering.kahani.schema import Voice
            if self.voice_id is not None and self.voice_id not in get_args(Voice):
                raise ValueError('choose a supported Kahani Hindi voice')
        try:
            ZoneInfo(self.timezone)
        except (KeyError, ValueError) as error:
            raise ValueError('choose a valid IANA timezone') from error
        if len(set(self.slots)) != len(self.slots) or any(not re.fullmatch(r'([01][0-9]|2[0-3]):[0-5][0-9]', slot) for slot in self.slots):
            raise ValueError('choose distinct HH:MM slots')
        if len(set(self.destination_account_ids)) != len(self.destination_account_ids):
            raise ValueError('destination accounts must be distinct')
        if self.group_platforms is not None and len(set(self.group_platforms)) != len(self.group_platforms):
            raise ValueError('group platforms must be distinct')
        return self


class StoryProfileRepository:
    def __init__(self, sessions):
        self.sessions = sessions

    def _latest(self, session, profile_id):
        return session.scalar(select(StoryProfileRevisionRecord).where(StoryProfileRevisionRecord.profile_id == profile_id).order_by(StoryProfileRevisionRecord.revision.desc()).limit(1))

    @staticmethod
    def snapshot(row):
        return dict(profile_id=row.profile_id, revision=row.revision, settings=json.loads(row.settings_json), actor=row.actor)

    def get(self, profile_id, revision=None):
        with self.sessions() as session:
            row = self._latest(session, profile_id) if revision is None else session.scalar(select(StoryProfileRevisionRecord).where(StoryProfileRevisionRecord.profile_id == profile_id, StoryProfileRevisionRecord.revision == revision))
            if row is None:
                raise KeyError(profile_id)
            return self.snapshot(row)

    def list(self):
        with self.sessions() as session:
            ids = session.scalars(select(StoryProfileRevisionRecord.profile_id).distinct().order_by(StoryProfileRevisionRecord.profile_id)).all()
            return [self.snapshot(self._latest(session, key)) for key in ids]

    def save(self, profile_id, settings, *, expected_revision, actor):
        with self.sessions() as session:
            session.execute(text('BEGIN IMMEDIATE'))
            latest = self._latest(session, profile_id)
            if (latest.revision if latest else 0) != expected_revision:
                raise ValueError('profile changed; reload before saving')
            account_ids = settings.destination_account_ids
            if settings.account_group_id:
                if session.get(AccountGroupRecord, settings.account_group_id) is None:
                    raise ValueError('account group not found')
                account_ids = list(session.scalars(select(SocialAccountRecord.id).where(SocialAccountRecord.group_id == settings.account_group_id, SocialAccountRecord.disabled.is_(False), SocialAccountRecord.platform.in_(settings.group_platforms or ['youtube','instagram'])).order_by(SocialAccountRecord.platform)))
                if settings.group_platforms and not account_ids:
                    raise ValueError('selected account group has no available connection for these platforms')
                if settings.destination_account_ids and set(settings.destination_account_ids) != set(account_ids):
                    raise ValueError('destination accounts differ from the selected account group')
            platforms = set()
            identities = {}
            for account_id in account_ids:
                account = session.get(SocialAccountRecord, account_id)
                if account is None or account.disabled or account.platform not in {'youtube', 'instagram'}:
                    raise ValueError('choose available YouTube or Instagram accounts')
                if account.platform in platforms:
                    raise ValueError('choose one account per platform')
                platforms.add(account.platform)
                identities[account_id] = account.external_account_id
            payload = settings.model_dump(mode='json')
            payload['destination_account_ids'] = account_ids
            payload['destination_identities'] = identities
            row = StoryProfileRevisionRecord(profile_id=profile_id, revision=expected_revision + 1,
                settings_json=json.dumps(payload, sort_keys=True), actor=actor, created_at=datetime.now(UTC))
            session.add(row)
            session.flush()
            result = self.snapshot(row)
            session.commit()
            return result

    def apply(self, short, profile):
        """Resolve defaults once at import. Explicit episode fields win."""
        settings = profile['settings']
        values = short.model_dump(mode='json')
        for key in ('music_track', 'voice_id', 'script_model', 'ai_guidance', 'description', 'captions_enabled', 'destination_account_ids', 'language'):
            if key not in short.model_fields_set:
                values[key] = settings[key]
        if 'dispatch_mode' not in short.model_fields_set:
            values['dispatch_mode'] = settings.get('dispatch_mode', 'manual')
        if 'prepare_draft_after_review' not in short.model_fields_set:
            values['prepare_draft_after_review'] = settings.get('prepare_draft_after_review', False)
        if 'dispatch_lead_minutes' not in short.model_fields_set:
            values['dispatch_lead_minutes'] = settings.get('dispatch_lead_minutes', 30)
        for key in CREATIVE_OPTION_KEYS:
            if key not in short.model_fields_set and key in settings:
                values[key] = settings[key]
        values['profile'] = settings.get('profile', 'standard')
        values['account_group_id'] = settings.get('account_group_id')
        if values['profile'] == 'kahani':
            values['language'] = 'hi'
        values['profile_id'] = profile['profile_id']
        values['profile_revision'] = profile['revision']
        values['destination_identities'] = settings['destination_identities']
        return type(short).model_validate(values)


def schedule_episodes(shorts, profile, *, start_date, series_id):
    """Materialize profile-local slots into explicit batch timestamps once at import."""
    from datetime import timedelta, time
    zone = ZoneInfo(profile['settings']['timezone'])
    slots = sorted(profile['settings']['slots'])
    numbers = [short.episode_number or index for index, short in enumerate(shorts, 1)]
    if len(set(numbers)) != len(numbers):
        raise ValueError('episode numbers must be unique')
    result = []
    for short, number in zip(shorts, numbers):
        if short.series_id and short.series_id != series_id:
            raise ValueError('episode belongs to a different series')
        day = start_date + timedelta(days=(number - 1) // len(slots))
        stamp = datetime.combine(day, time.fromisoformat(slots[(number - 1) % len(slots)]), tzinfo=zone)
        # Reject nonexistent/ambiguous local times rather than shift them silently.
        roundtrip = stamp.astimezone(UTC).astimezone(zone)
        if roundtrip.replace(tzinfo=None) != stamp.replace(tzinfo=None) or stamp.replace(fold=1).utcoffset() != stamp.utcoffset():
            raise ValueError('slot falls in a daylight-saving transition; choose a different slot')
        if short.publish_at is not None and short.publish_at != stamp:
            raise ValueError('episode publish_at conflicts with the profile calendar')
        result.append(short.model_copy(update={'series_id': series_id, 'episode_number': number, 'publish_at': stamp}))
    return result
