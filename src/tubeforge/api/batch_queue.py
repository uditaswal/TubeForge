"""Read-only Batch plans overview: what is queued, running, waiting for the operator, finished or failed.

Nothing here changes state or spends anything. The queue rule mirrored from ``JobRepository.claim_next``: batch jobs run
strictly in creation order, and a batch job waits while any earlier batch job is still unfinished. So the first
unfinished job (for example a script waiting for approval) blocks every later one.
"""
import json
import re
from datetime import UTC, datetime

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from tubeforge.db.batch_plans import BatchPlanRepository

# Same set the claim query treats as "not blocking later jobs".
FINISHED_FOR_QUEUE = frozenset({'final_ready', 'failed_validation', 'failed_exhausted', 'cancelled', 'failed_retryable', 'auth_required'})

# raw state -> (label, tone, bucket, approval). Labels follow design/DESIGN.md "Job state labels".
_STATES = {
    'topic_created': ('Queued', 'neutral', 'queued', None),
    'source_inspecting': ('Reading source', 'info', 'running', None),
    'source_acquiring': ('Reading source', 'info', 'running', None),
    'source_analyzing': ('Reading source', 'info', 'running', None),
    'clip_rendering': ('Cutting clips', 'info', 'running', None),
    'kahani_rendering': ('Rendering video', 'info', 'running', None),
    'content_generating': ('Writing script', 'info', 'running', None),
    'content_ready': ('Script written', 'info', 'running', None),
    'script_approval_required': ('Script needs review', 'warn', 'needs_you', 'Script approval in Generations'),
    'asset_acquisition': ('Gathering visuals', 'info', 'running', None),
    'assets_ready': ('Gathering visuals', 'info', 'running', None),
    'voice_generation': ('Recording voice', 'info', 'running', None),
    'voice_ready': ('Recording voice', 'info', 'running', None),
    'caption_generation': ('Recording voice', 'info', 'running', None),
    'preview_rendering': ('Rendering preview', 'info', 'running', None),
    'preview_ready': ('Preview needs review', 'warn', 'needs_you', 'Preview approval in Generations'),
    'preview_approval_required': ('Preview needs review', 'warn', 'needs_you', 'Preview approval in Generations'),
    'preview_approved': ('Rendering final', 'info', 'running', None),
    'final_rendering': ('Rendering final', 'info', 'running', None),
    'final_ready': ('Final ready', 'ok', 'finished', None),
    'publication_preparing': ('Preparing post', 'info', 'running', None),
    'publication_approval_required': ('Post needs approval', 'warn', 'needs_you', 'Post approval in Publishing'),
    'publish_approval_required': ('Post needs approval', 'warn', 'needs_you', 'Post approval in Publishing'),
    'publication_ready': ('Ready to upload', 'ok', 'finished', None),
    'private_upload_ready': ('Ready to upload', 'ok', 'finished', None),
    'publishing': ('Uploading', 'info', 'running', None),
    'private_uploading': ('Uploading', 'info', 'running', None),
    'publication_verification_pending': ('Checking upload', 'info', 'running', None),
    'publication_reconciling': ('Checking upload', 'info', 'running', None),
    'published': ('Published', 'ok', 'finished', None),
    'failed_retryable': ('Retry scheduled', 'warn', 'queued', None),
    'failed_validation': ('Failed', 'bad', 'failed', None),
    'failed_exhausted': ('Failed', 'bad', 'failed', None),
    'auth_required': ('Sign-in needed', 'warn', 'needs_you', 'Sign-in on the Accounts page'),
    'cancelled': ('Cancelled', 'neutral', 'failed', None),
}
BUCKETS = ('not_started', 'queued', 'running', 'needs_you', 'finished', 'failed')
_SLUG = re.compile(r'[^a-z0-9]+')


def describe_state(state: str | None, failure: str | None = None) -> dict:
    """Plain-language label, tone, bucket and the named approval (if any) for a raw job state."""
    if state is None:
        return {'label': 'Not produced yet', 'tone': 'neutral', 'bucket': 'not_started', 'approval': None}
    if state == 'failed_exhausted' or (failure and 'exhaust' in failure.lower()):
        return {'label': 'Needs your decision', 'tone': 'bad', 'bucket': 'failed', 'approval': None}
    label, tone, bucket, approval = _STATES.get(state, (state.replace('_', ' ').capitalize(), 'neutral', 'running', None))
    return {'label': label, 'tone': tone, 'bucket': bucket, 'approval': approval}


class TopicPackRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    count: int = Field(ge=1, le=40)
    titles: list[str] = Field(default_factory=list, max_length=40)
    plan_id: str = Field(default='default', pattern=r'^[a-z0-9-]{1,80}$')
    style_preset: str | None = Field(default=None, pattern=r'^[a-z0-9-]{1,60}$')
    length_s: int = Field(default=60, ge=30, le=120)


# What a batch of illustrated videos can cost in live calls; stated before anything is produced.
SCRIPT_CALLS_PER_VIDEO = 2
IMAGES_PER_VIDEO = 7


def live_call_estimate(count: int) -> dict:
    return {'videos': count, 'script_calls_max': SCRIPT_CALLS_PER_VIDEO * count, 'images': IMAGES_PER_VIDEO * count,
            'script_calls_per_video_max': SCRIPT_CALLS_PER_VIDEO, 'images_per_video': IMAGES_PER_VIDEO,
            'spends_now': False,
            'note': ('Importing spends nothing. Writer calls and image generation happen only when you choose '
                     'Produce selected shorts, and each script and preview still needs your approval.')}


def topic_slug(source_id: str) -> str:
    return _SLUG.sub('-', source_id.casefold()).strip('-')[:80] or 'episode'


def build_topic_pack_markdown(count: int, titles, *, length_s: int = 60, preset=None) -> tuple[str, list[dict]]:
    """Plan markdown for ``count`` Mahabharat episodes. Strings go through json.dumps (valid YAML double-quoted scalars)."""
    from tubeforge.providers.content.illustrated import mahabharat_topic_pack
    topics = mahabharat_topic_pack(count, list(titles) or None)
    blocks, items = [], []
    for topic in topics:
        short_id = topic_slug(topic.source_id)
        lines = ['id: ' + short_id, 'title: ' + json.dumps(topic.title, ensure_ascii=False),
                 'concept: ' + json.dumps(topic.brief, ensure_ascii=False), f'length_s: {length_s}',
                 'language: ' + json.dumps(getattr(preset, 'language', None) or 'hi'),
                 'sources: [' + json.dumps(topic.source_url) + ']']
        visual = getattr(preset, 'visual_style', None)
        if visual:
            lines.append('visual_style: ' + json.dumps(visual))
        if preset is not None and getattr(preset, 'id', None):
            # Naming the preset is what routes an illustrated preset to the Illustrated pipeline (batch_plans sets profile from it).
            lines.append('style_preset: ' + json.dumps(preset.id))
            if getattr(preset, 'audio_preset', None):
                lines.append('audio_preset: ' + json.dumps(preset.audio_preset))
        blocks.append(f'## {topic.title}\n```yaml\n' + '\n'.join(lines) + '\n```\n')
        items.append({'id': short_id, 'title': topic.title, 'source_note': topic.source_note})
    return '\n'.join(blocks), items


def register_batch_queue_routes(app, runtime):
    repository = BatchPlanRepository(runtime.database.session_factory)

    def measured_eta(items):
        """ETA only from measured elapsed times of finished batch jobs; never a guess."""
        finished = [x for x in items if x['state'] == 'final_ready'][-20:]
        durations = []
        for x in finished:
            events = runtime.events.list_for_job(x['job_id'], limit=1000)
            seconds = sum(float(e.details.get('elapsed_seconds', 0)) for e in events if e.event_type == 'batch_run_finished')
            if seconds:
                durations.append(seconds)
        remaining = sum(1 for x in items if x['bucket'] in {'queued', 'running'})
        needs_you = sum(1 for x in items if x['bucket'] == 'needs_you')
        if not remaining:
            return {'seconds': None, 'reason': 'Nothing is waiting to run.', 'measured_from': len(durations)}
        if not durations:
            return {'seconds': None, 'reason': 'No finished video has been timed yet, so there is no measured estimate.', 'measured_from': 0}
        if needs_you:
            return {'seconds': None, 'reason': 'Approvals are pending, so the time depends on when you approve.', 'measured_from': len(durations)}
        return {'seconds': round(sum(durations) / len(durations) * remaining), 'measured_from': len(durations),
                'reason': f'Average of {len(durations)} measured finished video{"" if len(durations) == 1 else "s"} times {remaining} remaining.'}

    @app.get('/api/batch-queue', tags=['batch'])
    def batch_queue(plan_id: str | None = None):
        rows = repository.list()
        entries = []
        for row in rows:
            job, state, failure, created = None, None, None, None
            if row['job_id']:
                try:
                    job = runtime.jobs.get(row['job_id'])
                    state, failure, created = job.state.value, job.failure_message, job.created_at
                    if created is not None and created.tzinfo is None:
                        created = created.replace(tzinfo=UTC)   # SQLite returns naive UTC timestamps
                except KeyError:
                    state, failure = 'cancelled', 'The linked generation no longer exists.'
            short = row['short']
            info = describe_state(state, failure)
            entries.append({'id': short['id'], 'title': short['title'], 'plan_id': row['plan_id'], 'job_id': row['job_id'],
                            'state': state, 'failure': failure, 'publish_at': short.get('publish_at'),
                            'channel': short.get('channel'), '_created': created, **info})
        # Queue order is job creation time, then job id: the claim query's own ordering, across every plan.
        produced = sorted((e for e in entries if e['job_id'] and e['state']),
                          key=lambda e: (e['_created'] or datetime.min.replace(tzinfo=UTC), e['job_id']))
        head = next((e for e in produced if e['state'] not in FINISHED_FOR_QUEUE), None)
        behind = []
        if head:
            behind = [e for e in produced[produced.index(head) + 1:] if e['state'] not in FINISHED_FOR_QUEUE]
        hold = False
        try:
            from tubeforge.db.batch_automation import is_held
            with runtime.database.session_factory() as session:
                hold = is_held(session)
        except Exception:  # the overview must still render if the hold table is unreadable
            hold = False
        positions = {e['job_id']: n for n, e in enumerate(produced, 1)}
        behind_ids = {e['job_id'] for e in behind}
        for e in entries:
            e['queue_position'] = positions.get(e['job_id'])
            # The claim query holds back every unfinished job that has an unfinished earlier batch job.
            e['blocked_by'] = head['id'] if head and e['job_id'] in behind_ids else None
        queue = {'hold': hold, 'head': None, 'waiting_behind': len(behind), 'message': None}
        if hold:
            queue['message'] = 'Batch production is on hold in Overnight production. Nothing new starts until you turn the hold off.'
        if head:
            queue['head'] = {k: head[k] for k in ('id', 'title', 'plan_id', 'job_id', 'state', 'label', 'bucket', 'approval')}
            if head['bucket'] == 'needs_you':
                what = head['approval'] or head['label']
                queue['message'] = (f'The queue is strictly first in, first out. "{head["title"]}" is waiting for {what}, so '
                                    + (f'{len(behind)} later video{" waits" if len(behind) == 1 else "s wait"} behind it.' if behind else 'no later video is waiting yet.')
                                    + ' Approve it, or delete the job, to release them. Rejecting does not release them.')
            elif head['bucket'] in {'running', 'queued'} and not hold:
                queue['message'] = f'"{head["title"]}" is first in the queue ({head["label"].lower()}); {len(behind)} later video{"" if len(behind) == 1 else "s"} follow it in order.'
        selected = [e for e in entries if not plan_id or e['plan_id'] == plan_id]
        plans = {}
        for e in selected:
            plan = plans.setdefault(e['plan_id'], {'plan_id': e['plan_id'], 'total': 0, 'counts': dict.fromkeys(BUCKETS, 0), 'shorts': []})
            plan['total'] += 1
            plan['counts'][e['bucket']] += 1
            plan['shorts'].append({k: v for k, v in e.items() if not k.startswith('_')})
        totals = dict.fromkeys(BUCKETS, 0)
        for e in selected:
            totals[e['bucket']] += 1
        return {'totals': totals, 'plans': sorted(plans.values(), key=lambda p: p['plan_id']), 'queue': queue,
                'eta': measured_eta([e for e in entries if e['job_id']]),
                'generated_at': datetime.now(UTC).isoformat()}

    @app.get('/api/batch-queue/presets', tags=['batch'])
    def preset_availability():
        """Which style presets a new job can use today, with a plain reason when not (from the pipeline registry)."""
        from tubeforge.domain.style_presets import load_style_presets
        from tubeforge.pipeline import registry
        out = {}
        for preset in load_style_presets().values():
            try:
                spec = registry.spec(preset.pipeline)
            except KeyError:
                out[preset.id] = {'selectable': False, 'reason': 'Its video pipeline is not registered.'}
                continue
            out[preset.id] = {'selectable': bool(spec.selectable), 'pipeline': spec.label,
                              'reason': None if spec.selectable else f'{spec.label} is not selectable from the dashboard yet.'}
        return out

    @app.get('/api/batch-queue/topic-pack', tags=['batch'])
    def topic_pack(plan_id: str = 'default'):
        from tubeforge.providers.content import illustrated
        existing = {row['short']['id'] for row in repository.list() if row['plan_id'] == plan_id}
        available = [{'title': t.title, 'id': topic_slug(t.source_id), 'exists': topic_slug(t.source_id) in existing}
                     for t in illustrated.mahabharat_topic_pack(len(illustrated._MAHABHARATA))]
        return {'plan_id': plan_id, 'available': available, 'estimate_per_video': live_call_estimate(1)}

    @app.post('/api/batch-queue/topic-pack/plan', tags=['batch'])
    def topic_pack_plan(value: TopicPackRequest, request: Request):
        """Builds plan markdown only. It imports nothing and calls no writer or image provider."""
        if runtime.auth.session(request.cookies.get('tubeforge_session')) is None:
            raise HTTPException(401, detail='Studio sign-in is required')
        preset = None
        if value.style_preset:
            from tubeforge.domain.style_presets import get_preset
            try:
                preset = get_preset(value.style_preset)
            except KeyError as error:
                raise HTTPException(422, detail=str(error)) from error
        try:
            markdown, items = build_topic_pack_markdown(value.count, value.titles, length_s=value.length_s, preset=preset)
        except ValueError as error:
            raise HTTPException(422, detail=str(error)) from error
        return {'markdown': markdown, 'items': items, 'plan_id': value.plan_id, 'style_preset': value.style_preset,
                'live_calls': live_call_estimate(len(items))}
