"""Release schedule editor for a batch plan: assigns ``publish_at`` metadata to unproduced shorts, in queue order.

Metadata only. Nothing here uploads, schedules a platform post, creates a job or calls a provider. Preview computes the
slots and runs the existing cadence check; apply recomputes the same slots and writes them only when every short still
has the ``publish_at`` the preview showed (optimistic concurrency, like the episode editor).
"""
import json
import re
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import text

from tubeforge.db.batch_plans import BatchPlanRepository
from tubeforge.db.models import TopicRecord

_HHMM = re.compile(r'^([01][0-9]|2[0-3]):[0-5][0-9]$')


class ScheduleRule(BaseModel):
    model_config = ConfigDict(extra='forbid')
    plan_id: str = Field(default='default', pattern=r'^[a-z0-9-]{1,80}$')
    per_day: int = Field(ge=1, le=12)
    slots: list[str] = Field(min_length=1, max_length=12)
    start_date: date
    timezone: str = 'Asia/Kolkata'
    short_ids: list[str] | None = Field(default=None, max_length=500)  # None: every unproduced short of the plan

    @field_validator('slots')
    @classmethod
    def valid_slots(cls, value):
        if any(not _HHMM.match(item) for item in value):
            raise ValueError('slot times must look like 09:00')
        if len(set(value)) != len(value):
            raise ValueError('slot times must be different')
        return sorted(value)

    @field_validator('timezone')
    @classmethod
    def valid_zone(cls, value):
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as error:
            raise ValueError('unknown time zone') from error
        return value


class ScheduleApply(ScheduleRule):
    # {short id: publish_at the preview showed, or null}. Any difference means the plan changed since the preview.
    expected: dict[str, str | None]


def plan_slots(rule: ScheduleRule, count: int) -> list[datetime]:
    """The next ``count`` slots: ``per_day`` per day from start_date, using the first ``per_day`` slot times."""
    if len(rule.slots) != rule.per_day:
        raise ValueError(f'enter {rule.per_day} slot time{"" if rule.per_day == 1 else "s"} to match uploads per day (you entered {len(rule.slots)})')
    zone = ZoneInfo(rule.timezone)
    out, day = [], rule.start_date
    while len(out) < count:
        for slot in rule.slots:
            hour, minute = int(slot[:2]), int(slot[3:])
            out.append(datetime.combine(day, time(hour, minute), tzinfo=zone))
            if len(out) == count:
                break
        day += timedelta(days=1)
    return out


def _canonical(value: str | None):
    """Compare publish_at values by instant, so equivalent spellings of one time do not look like a change."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace('Z', '+00:00')).astimezone(UTC).isoformat()
    except ValueError:
        return str(value)


def register_batch_schedule_routes(app, runtime):
    repository = BatchPlanRepository(runtime.database.session_factory)

    def require_session(request: Request):
        if runtime.auth.session(request.cookies.get('tubeforge_session')) is None:
            raise HTTPException(401, detail='Studio sign-in is required')

    def unproduced(rule: ScheduleRule):
        rows = [row for row in repository.list() if row['plan_id'] == rule.plan_id]
        free = [row for row in rows if not row['job_id'] and row['status'] == 'ready']
        if rule.short_ids is not None:
            wanted = set(rule.short_ids)
            unknown = wanted - {row['short']['id'] for row in free}
            if unknown:
                raise HTTPException(422, detail='These shorts are not in the plan or already produced: ' + ', '.join(sorted(unknown)))
            free = [row for row in free if row['short']['id'] in wanted]
        return rows, free  # repository.list() is already in queue order (created_at, id)

    def compute(rule: ScheduleRule):
        rows, free = unproduced(rule)
        if not free:
            raise HTTPException(422, detail='No unproduced shorts in this plan to schedule. Add videos first, or choose a plan that has some.')
        try:
            slots = plan_slots(rule, len(free))
        except ValueError as error:
            raise HTTPException(422, detail=str(error)) from error
        changes = [{'id': row['short']['id'], 'title': row['short']['title'], 'channel': row['short'].get('channel'),
                    'current': row['short'].get('publish_at'), 'publish_at': slot.isoformat()} for row, slot in zip(free, slots)]
        return rows, changes

    def report(rows, changes):
        from tubeforge.pipeline.channel_reports import cadence_report, scope_cadence_to_ids
        new = {c['id']: c['publish_at'] for c in changes}
        # Every plan counts: the channel limits are per channel and day, whichever plan a short belongs to.
        shorts = [{**row['short'], 'publish_at': new.get(row['short']['id'], row['short'].get('publish_at'))} for row in repository.list()]
        cadence = scope_cadence_to_ids(cadence_report(shorts, app.state.settings.channel_safety), list(new))
        now = datetime.now(UTC)
        past = [c['id'] for c in changes if datetime.fromisoformat(c['publish_at']) < now]
        warnings = list(cadence['warnings'])
        if past:
            warnings.append({'code': 'slot_in_the_past', 'severity': 'warn', 'ids': past})
        return {**cadence, 'warnings': warnings}

    @app.post('/api/batch-schedule/preview', tags=['batch'])
    def preview(value: ScheduleRule, request: Request):
        require_session(request)
        rows, changes = compute(value)
        return {'plan_id': value.plan_id, 'changes': changes, 'cadence': report(rows, changes),
                'meaning': 'Publish dates are metadata only. Applying uploads nothing and schedules no platform post.'}

    @app.post('/api/batch-schedule/apply', tags=['batch'])
    def apply(value: ScheduleApply, request: Request):
        require_session(request)
        rows, changes = compute(value)
        if set(value.expected) != {c['id'] for c in changes} or any(_canonical(value.expected[c['id']]) != _canonical(c['current']) for c in changes):
            raise HTTPException(409, detail='The plan changed since the preview. Preview the schedule again before applying.')
        with runtime.database.session_factory() as session:
            session.execute(text('BEGIN IMMEDIATE'))
            records = {}
            for change in changes:
                row = session.get(TopicRecord, 'batch-' + change['id'])
                options = json.loads(row.options_json) if row else {}
                saved = options.get('batch_plan') or {}
                if (row is None or row.generation_job_id or row.status != 'ready'
                        or _canonical(saved.get('publish_at')) != _canonical(change['current'])):
                    session.rollback()
                    raise HTTPException(409, detail=f'"{change["title"]}" changed or was produced since the preview. Nothing was saved; preview again.')
                records[change['id']] = (row, options)
            now = datetime.now(UTC)
            for change in changes:
                row, options = records[change['id']]
                options['batch_plan']['publish_at'] = change['publish_at']
                row.options_json = json.dumps(options, sort_keys=True)
                row.updated_at = now
            session.commit()
        return {'plan_id': value.plan_id, 'applied': len(changes), 'changes': changes, 'cadence': report(rows, changes),
                'meaning': 'Saved as publish metadata. Nothing was uploaded or scheduled on a platform.'}
