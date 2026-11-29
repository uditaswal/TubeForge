"""Authenticated scheduling controls for already reviewed publishing drafts."""
from datetime import date, datetime
from typing import Literal

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from tubeforge.pipeline.publication_schedule import CadenceConfirmationRequired, default_slots


class ScheduleDraftRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    reviewed_identity: str = Field(pattern=r'^[0-9a-f]{64}$')
    scheduled_for: datetime
    cadence_override: bool = False
    confirmed_public_accounts: list[str] = Field(default_factory=list, max_length=20)
    allow_future_public_youtube: bool = False


class MetadataEditRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    reviewed_identity: str = Field(pattern=r'^[0-9a-f]{64}$')
    destination_updates: dict[str, dict[str, object]]


class DeadlineRequest(ScheduleDraftRequest):
    execute_at: datetime


class SeriesDeadlineItem(BaseModel):
    model_config = ConfigDict(extra='forbid')
    post_id: str = Field(min_length=1, max_length=64)
    reviewed_identity: str = Field(pattern=r'^[0-9a-f]{64}$')
    allow_future_public_youtube: bool = False


class SeriesDeadlineRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    items: list[SeriesDeadlineItem] = Field(min_length=1, max_length=200)


class PendingActionRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    action: Literal['pause', 'resume', 'cancel']


def register_publishing_schedule_routes(app, runtime, presence, drafts, queue):
    from tubeforge.pipeline.publication_deadline import PublicationDeadlineService
    deadlines = PublicationDeadlineService(runtime.database.session_factory, drafts)

    @app.post('/api/publishing/series/{profile_id}/deadlines')
    def arm_series(profile_id: str, value: SeriesDeadlineRequest, request: Request):
        login = runtime.auth.session(request.cookies.get('tubeforge_session'))
        if login is None:
            raise HTTPException(401, detail='Studio sign-in is required')
        try:
            return {'items': deadlines.configure_many([item.model_dump() for item in value.items],
                actor=login.user_id, profile_id=profile_id)}
        except (ValueError, KeyError) as error:
            raise HTTPException(409, detail=str(error)) from error

    @app.patch('/api/publishing/drafts/{post_id}/metadata')
    def edit_metadata(post_id: str, value: MetadataEditRequest, request: Request):
        login = runtime.auth.session(request.cookies.get('tubeforge_session'))
        if login is None:
            raise HTTPException(401, detail='Studio sign-in is required')
        try:
            return drafts.edit_metadata(post_id, reviewed_identity=value.reviewed_identity,
                destination_updates=value.destination_updates, actor=login.user_id)
        except (ValueError, KeyError) as error:
            raise HTTPException(409, detail=str(error)) from error

    @app.put('/api/publishing/drafts/{post_id}/deadline')
    def arm_deadline(post_id: str, value: DeadlineRequest, request: Request):
        login = runtime.auth.session(request.cookies.get('tubeforge_session'))
        if login is None:
            raise HTTPException(401, detail='Studio sign-in is required')
        options = value.model_dump(mode='json', exclude={'execute_at', 'reviewed_identity'})
        try:
            return deadlines.configure(post_id, reviewed_identity=value.reviewed_identity, actor=login.user_id,
                execute_at=value.execute_at, submission=options)
        except (ValueError, KeyError) as error:
            raise HTTPException(409, detail=str(error)) from error

    @app.delete('/api/publishing/drafts/{post_id}/deadline')
    def cancel_deadline(post_id: str, request: Request):
        login = runtime.auth.session(request.cookies.get('tubeforge_session'))
        if login is None:
            raise HTTPException(401, detail='Studio sign-in is required')
        try:
            return deadlines.cancel(post_id, actor=login.user_id)
        except (ValueError, KeyError) as error:
            raise HTTPException(409, detail=str(error)) from error

    @app.get('/api/publishing/slots', tags=['publishing'])
    def slots(day: date, post_id: str | None = None):
        if post_id:
            import json
            from datetime import UTC, time
            from zoneinfo import ZoneInfo
            from tubeforge.db.models import PublishJobRecord
            from tubeforge.db.story_profiles import StoryProfileRepository
            with runtime.database.session_factory() as session:
                post = session.get(PublishJobRecord, post_id)
                if post is None:
                    raise HTTPException(404, detail='publishing draft not found')
                preferences = json.loads(post.metadata_json).get('dispatch_preferences') or {}
            if preferences.get('profile_id'):
                try:
                    profile = StoryProfileRepository(runtime.database.session_factory).get(preferences['profile_id'], preferences['profile_revision'])
                except KeyError:
                    raise HTTPException(409, detail='saved profile revision is unavailable')
                settings = profile['settings']
                zone = ZoneInfo(settings['timezone'])
                values = []
                for slot in sorted(settings['slots']):
                    stamp = datetime.combine(day, time.fromisoformat(slot), tzinfo=zone)
                    if stamp.astimezone(UTC).astimezone(zone).replace(tzinfo=None) != stamp.replace(tzinfo=None) or stamp.replace(fold=1).utcoffset() != stamp.utcoffset():
                        raise HTTPException(409, detail='profile slot falls in a daylight-saving transition')
                    values.append(stamp.isoformat())
                return {'timezone': settings['timezone'], 'slots': values}
        return {'timezone': 'Asia/Kolkata', 'slots': [value.isoformat() for value in default_slots(day)]}

    @app.post('/api/publishing/drafts/{post_id}/schedule', tags=['publishing'])
    def schedule(post_id: str, value: ScheduleDraftRequest, request: Request):
        login = runtime.auth.session(request.cookies.get('tubeforge_session'))
        if login is None:
            raise HTTPException(401, detail='Studio sign-in is required')
        supported = presence.live_platforms() if runtime.token_cipher else set()
        if not supported:
            raise HTTPException(503, detail='publisher worker is unavailable')
        if len(set(value.confirmed_public_accounts)) != len(value.confirmed_public_accounts):
            raise HTTPException(422, detail='public confirmation accounts must be distinct')
        try:
            post = drafts.submit(post_id, reviewed_identity=value.reviewed_identity, actor=login.user_id,
                supported_platforms=supported, confirmed_public_accounts=frozenset(value.confirmed_public_accounts),
                scheduled_for=value.scheduled_for, cadence_override=value.cadence_override,
                safety_config=app.state.settings.channel_safety,
                youtube_api_audited=app.state.settings.pipeline.youtube.youtube_api_audited,
                allow_future_public_youtube=value.allow_future_public_youtube)
        except CadenceConfirmationRequired as error:
            raise HTTPException(409, detail={'message': str(error), 'warnings': error.warnings}) from error
        except KeyError as error:
            raise HTTPException(404, detail='publishing draft not found') from error
        except ValueError as error:
            raise HTTPException(409, detail=str(error)) from error
        return {'id': post.id, 'state': post.state, 'scheduled_for': post.scheduled_at.isoformat(),
                'destinations': [{'id': item.id, 'account_id': item.account_id, 'state': item.state} for item in drafts.deliveries(post.id)]}

    @app.post('/api/publishing/deliveries/{delivery_id}/pending-action', tags=['publishing'])
    def pending_action(delivery_id: str, value: PendingActionRequest, request: Request):
        login = runtime.auth.session(request.cookies.get('tubeforge_session'))
        if login is None:
            raise HTTPException(401, detail='Studio sign-in is required')
        try:
            result = queue.pending_action(delivery_id, value.action, login.user_id)
        except KeyError as error:
            raise HTTPException(404, detail='publishing delivery not found') from error
        except ValueError as error:
            raise HTTPException(409, detail=str(error)) from error
        return {'delivery_id': delivery_id, 'state': result}
