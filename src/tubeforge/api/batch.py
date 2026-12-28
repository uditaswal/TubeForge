"""Authenticated batch endpoints inherit the application's auth/CSRF middleware."""
from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field
from datetime import date
import json
from typing import Literal
from tubeforge.batch_plans import BatchShort, parse_batch
from tubeforge.rendering.kahani.schema import Voice as KahaniVoice
from tubeforge.db.batch_plans import BatchPlanRepository


class BatchImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    markdown: str = Field(max_length=2_000_000)
    commit: bool = False
    plan_id: str = Field(default="default", pattern=r"^[a-z0-9-]{1,80}$")
    # Applies to shorts that have a script and do not set script_mode themselves.
    profile_id: str | None = Field(default=None, pattern=r"^[a-z0-9-]{1,80}$")
    start_date: date | None = None
    script_mode: Literal["assist", "exact"] | None = None
    profile: Literal["standard", "kahani", "illustrated"] | None = None
    kahani_voice: KahaniVoice | None = None
    # Plan-level defaults for Illustrated Cuts shorts that do not set their own (ids from config/style-presets.json and
    # config/audio-presets.json). Unknown ids are refused with the known ids named.
    style_preset: str | None = Field(default=None, pattern=r"^[a-z0-9-]{1,60}$")
    audio_preset: str | None = Field(default=None, pattern=r"^[a-z0-9-]{1,60}$")


class BatchEditRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected: dict
    replacement: BatchShort


class BatchProduceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[str] = Field(min_length=1, max_length=200)


class BatchReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    disclosure_required: bool | None = None
    action: Literal['approve', 'reject', 'ready', 'regenerate']
    reviewed_identity: str = Field(pattern=r'^[a-f0-9]{64}$')


class CrosspostDraftRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    reviewed_identity: str = Field(pattern=r'^[a-f0-9]{64}$')
    destination_account_ids: list[str] = Field(min_length=1, max_length=20)


class BatchAutomationRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    enabled: bool = False
    start_time: str = Field(default='22:00', pattern=r'^([01][0-9]|2[0-3]):[0-5][0-9]$')
    timezone: str = 'Asia/Kolkata'
    day_offset: int = Field(default=1, ge=0, le=7)
    catch_up_missed: bool = False


class BatchHoldRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    hold: bool


class ScriptFitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str | None = Field(default=None, max_length=24_000)
    sections: list[str] | None = Field(default=None, max_length=500)
    length_s: int = Field(default=60, ge=30, le=120)
    exact: bool = False   # preview the script as exact mode will use it: re-cut, length matched, sentences dropped


def register_batch_routes(app, runtime, build_request):
    repository = BatchPlanRepository(runtime.database.session_factory)

    @app.put('/api/batch-plans/episodes/{short_id}', tags=['batch'])
    def edit_episode(short_id: str, value: BatchEditRequest):
        try:
            return repository.edit_pending(short_id, expected=value.expected, replacement=value.replacement)
        except KeyError:
            raise HTTPException(404, detail='episode not found')
        except ValueError as error:
            raise HTTPException(409, detail=str(error)) from error

    @app.post('/api/script-fit', tags=['batch'])
    def script_fit(value: ScriptFitRequest):
        """Word/time fit of an operator-written script against a Short length (no AI call)."""
        from tubeforge.pipeline.script_fit import analyze_script
        if value.text is None and value.sections is None:
            raise HTTPException(422, detail='provide text or sections')
        script = value.sections if value.sections is not None else value.text
        if value.exact:
            from tubeforge.pipeline.exact_fit import fit_exact_script
            fitted = fit_exact_script(script if isinstance(script, str) else "\n\n".join(script), value.length_s)
            result = analyze_script(fitted.text, fitted.length_s, check_numbers=False)
            return {**result, "exact_fit": {"notes": list(fitted.notes), "length_s": fitted.length_s, "changed": fitted.changed}}
        return analyze_script(script, value.length_s)

    @app.get('/api/script-guide', tags=['batch'])
    def script_guide(length_s: int = 60, kind: Literal['guide', 'format'] = 'guide'):
        """Copyable markdown: the plan format alone, or a full brief for another AI agent, sized for the length."""
        from tubeforge.pipeline.script_fit import plan_template, script_guide as build_guide
        if not 30 <= length_s <= 120:
            raise HTTPException(422, detail='length_s must be 30-120')
        return {'length_s': length_s, 'kind': kind, 'markdown': plan_template(length_s) if kind == 'format' else build_guide(length_s)}

    @app.post('/api/batch-plans/import', tags=['batch'])
    def import_plan(value: BatchImportRequest):
        plan = parse_batch(value.markdown)
        if plan.errors:
            raise HTTPException(422, detail=[error.model_dump() for error in plan.errors])
        from tubeforge.pipeline.channel_reports import cadence_report
        if value.style_preset or value.audio_preset:
            from tubeforge.batch_plans import apply_default_presets
            try:
                apply_default_presets(plan.shorts, value.style_preset, value.audio_preset)
            except ValueError as error:
                raise HTTPException(422, detail=str(error)) from error
        if value.profile:
            for short in plan.shorts:
                if short.profile is None:
                    short.profile = value.profile
        if value.kahani_voice:
            for short in plan.shorts:
                if short.profile == "kahani" and short.voice_id is None:
                    short.voice_id = value.kahani_voice
        if value.script_mode:
            for short in plan.shorts:
                if short.narration and short.narration.strip() and short.script_mode is None:
                    short.script_mode = value.script_mode
        if value.profile_id:
            from tubeforge.db.story_profiles import StoryProfileRepository
            profiles = StoryProfileRepository(runtime.database.session_factory)
            try:
                profile = profiles.get(value.profile_id)
            except KeyError:
                raise HTTPException(404, detail='series profile not found')
            plan.shorts = [profiles.apply(short, profile) for short in plan.shorts]
            if value.start_date:
                from tubeforge.db.story_profiles import schedule_episodes
                try:
                    plan.shorts = schedule_episodes(plan.shorts, profile, start_date=value.start_date, series_id=value.plan_id)
                except ValueError as error:
                    raise HTTPException(422, detail=str(error)) from error
        elif value.start_date:
            raise HTTPException(422, detail='select a series profile to assign release slots')
        try:
            results = repository.import_shorts(plan.shorts, commit=value.commit, plan_id=value.plan_id)
        except ValueError as error:
            raise HTTPException(409, detail=str(error)) from error
        incoming = {r['id']: r['short'] for r in results if r['action'] in {'created', 'updated'}}
        combined = {item['short']['id']: item['short'] for item in repository.list()}
        combined.update(incoming)
        cadence = cadence_report(list(combined.values()), app.state.settings.channel_safety)
        from tubeforge.pipeline.channel_reports import scope_cadence_to_ids
        # Only warn about the shorts in this import; older shorts' warnings stay on the Batch plans page.
        cadence = scope_cadence_to_ids(cadence, [short.id for short in plan.shorts])
        from tubeforge.pipeline.script_fit import analyze_script
        from tubeforge.core import runtime_settings as runtime_values
        from tubeforge.pipeline.exact_fit import fit_exact_script
        by_default = runtime_values.shared().value('script.exact_by_default', False)
        fits = {}
        for s in plan.shorts:
            if not (s.narration and s.narration.strip()):
                continue
            if s.script_mode == 'exact' or (s.script_mode is None and by_default):
                fitted = fit_exact_script(s.narration, s.length_s)
                entry = {k: v for k, v in analyze_script(fitted.text, fitted.length_s, check_numbers=False).items() if k != 'sections'}
                entry.update(exact=True, exact_notes=list(fitted.notes))
            else:
                entry = {k: v for k, v in analyze_script(s.narration, s.length_s).items() if k != 'sections'}
            fits[s.id] = entry
        return {'committed': value.commit, 'items': results, 'cadence': cadence, 'script_fit': fits,
                'parse_notes': [note.model_dump() for note in plan.warnings]}

    @app.get('/api/batch-plans', tags=['batch'])
    def list_plans(day: date | None = None, plan_id: str | None = None):
        items = repository.list()
        if plan_id:
            items = [item for item in items if item['plan_id'] == plan_id]
        if day:
            items = [item for item in items if (item['short'].get('publish_at') or '')[:10] == day.isoformat()]
        from tubeforge.api.batch_stage import stage_for
        saved_review = {}
        for item in items:
            item['qa'] = None
            item['thumbnail_url'] = None
            if item['job_id']:
                try:
                    job = runtime.jobs.get(item['job_id'])
                except KeyError:  # the generation was deleted; one dangling topic must not blank the whole page
                    item['status'] = 'job missing'
                    item['failure_message'] = 'The linked generation no longer exists.'
                    continue
                item['status'] = job.state.value
                item['failure_message'] = job.failure_message
                if job.failure_message and 'exhaust' in job.failure_message.lower():
                    item['status'] = 'needs operator decision'
                options = repository.for_job(job.id) or {}
                item['qa'] = options.get('batch_qa')
                saved_review[item['id']] = (options.get('batch_review') or {}).get('state')
                if any(a.name == 'thumbnail' for a in runtime.artifacts.list_for_job(job.id)):
                    item['thumbnail_url'] = f'/api/jobs/{job.id}/artifacts/thumbnail'
                item['activity_url'] = f'/api/jobs/{job.id}/events'
        # Approved/Ready come from the identity-checked Day review snapshot, never from the raw saved decision.
        verified = {entry['id']: entry['state'] for entry in reviews.list_day()} if any(state in {'approved', 'ready'} for state in saved_review.values()) else {}
        for item in items:
            item['review_state'] = verified.get(item['short']['id'])
            item['stage'] = stage_for(item['status'] if item['job_id'] else None, item['review_state'])
        finished = [item for item in items if item['status'] == 'final_ready']
        durations = []
        for item in finished:
            events = runtime.events.list_for_job(item['job_id'], limit=1000)
            seconds = sum(float(e.details.get('elapsed_seconds', 0)) for e in events if e.event_type == 'batch_run_finished')
            if seconds:
                durations.append(seconds)
        remaining = sum(bool(item['job_id']) and item['status'] not in {'final_ready', 'failed_validation', 'failed_exhausted', 'cancelled', 'needs operator decision', 'job missing'} for item in items)
        waiting = any(item['status'] in {'script_approval_required', 'preview_ready'} for item in items)
        eta = round(sum(durations) / len(durations) * remaining) if durations and not waiting else None
        # ETA is unknown until completed jobs supply measured timings.
        for item in items:
            item['progress'] = {'finished': len(finished), 'total': sum(bool(value['job_id']) for value in items), 'eta_seconds': eta}
        return items

    @app.get('/batch', response_class=HTMLResponse, include_in_schema=False)
    def batch_page(request: Request):
        from tubeforge.api.batch_ui import render_batch_html
        session = runtime.auth.session(request.cookies.get('tubeforge_session'))
        return render_batch_html(runtime.auth.username_for(session.user_id) if session else None)

    @app.post('/api/batch-plans/produce', tags=['batch'])
    def produce(value: BatchProduceRequest):
        if len(set(value.ids)) != len(value.ids):
            raise HTTPException(422, detail='duplicate short ids')
        try:
            items = repository.produce(value.ids, build_request)
        except ValueError as error:
            raise HTTPException(422, detail=str(error)) from error
        for item in items:
            if item['action'] == 'created':
                runtime.events.append(item['job_id'], 'batch_job_created', short_id=item['id'])
                notes = runtime.jobs.get(item['job_id']).request.script_fit_notes
                if notes:
                    runtime.events.append(item['job_id'], 'script_fitted', notes=list(notes), exact_script=True)
        return {'items': items}

    from tubeforge.db.batch_review import BatchReviewRepository
    reviews = BatchReviewRepository(runtime.database.session_factory, runtime.orchestrator.artifact_root, runtime.orchestrator.music_catalog)

    @app.get('/api/batch-plans/review', tags=['batch'])
    def day_review(day: date | None = None):
        return reviews.list_day(day.isoformat() if day else None)

    @app.get('/api/batch-plans/{short_id}/post-defaults', tags=['batch'])
    def crosspost_defaults(short_id: str, reviewed_identity: str, request: Request):
        if runtime.auth.session(request.cookies.get('tubeforge_session')) is None:
            raise HTTPException(401, detail='Studio sign-in is required')
        from tubeforge.pipeline.publication_crosspost import DayReviewCrosspost
        try:
            return DayReviewCrosspost(runtime.database.session_factory, reviews, None, None).preview(short_id, reviewed_identity)
        except KeyError as error:
            raise HTTPException(404, detail='reviewed short not found') from error
        except (ValueError, OSError) as error:
            raise HTTPException(409, detail=str(error)) from error

    @app.post('/api/batch-plans/{short_id}/prepare-post', status_code=201, tags=['batch'])
    def prepare_crosspost(short_id: str, value: CrosspostDraftRequest, request: Request):
        if runtime.auth.session(request.cookies.get('tubeforge_session')) is None:
            raise HTTPException(401, detail='Studio sign-in is required')
        from tubeforge.pipeline.manual_publish import ManualPublishService
        from tubeforge.pipeline.publication_crosspost import DayReviewCrosspost
        from tubeforge.pipeline.publishing_assets import PublishingAssetRegistry
        settings = app.state.settings
        assets = PublishingAssetRegistry(runtime.database.session_factory, runtime.jobs, runtime.artifacts,
            settings.pipeline.voice.artifact_root, ffprobe=str(settings.pipeline.voice.ffprobe_executable))
        drafts = ManualPublishService(runtime.database.session_factory, review_repository=reviews)
        try:
            post = DayReviewCrosspost(runtime.database.session_factory, reviews, assets, drafts).prepare(
                short_id, value.reviewed_identity, value.destination_account_ids)
        except KeyError as error:
            raise HTTPException(404, detail='reviewed short not found') from error
        except (ValueError, OSError) as error:
            raise HTTPException(409, detail=str(error)) from error
        return {'id': post.id, 'state': post.state, 'asset_id': post.asset_id,
                'source_review_identity': value.reviewed_identity,
                'reviewed_identity': drafts.review_identity(post.id),
                'destinations': [{'id': item.id, 'account_id': item.account_id, 'platform': item.platform,
                                  'state': item.state, 'metadata': json.loads(item.metadata_json)}
                                 for item in drafts.deliveries(post.id)]}

    @app.get('/api/batch-plans/safety-report', tags=['batch'])
    def safety_report(day: date | None = None):
        from tubeforge.pipeline.channel_reports import cadence_report, repetition_report, scope_cadence, similar_and_close
        items = reviews.list_day()
        config = app.state.settings.channel_safety
        shorts = [item['short'] for item in items]
        repetition = repetition_report(items, config, day.isoformat() if day else None)
        cadence = cadence_report(shorts, config)
        if day:  # cadence is computed over every plan; narrow it to the reviewed day and say so
            cadence = scope_cadence(cadence, day.isoformat(), [item['short']['id'] for item in reviews.list_day(day.isoformat())])
        return {'repetition': repetition, 'cadence': cadence, 'similar_and_close': similar_and_close(repetition, shorts, config)}

    @app.post('/api/batch-plans/{short_id}/review', tags=['batch'])
    def review_decision(short_id: str, value: BatchReviewRequest, request: Request):
        session = runtime.auth.session(request.cookies.get('tubeforge_session'))
        actor = str(session.user_id) if session else 'local-operator'
        try:
            return reviews.decide(short_id, value.action, value.reviewed_identity, actor, value.disclosure_required)
        except KeyError as error:
            raise HTTPException(404, detail=str(error)) from error
        except (ValueError, OSError) as error:
            raise HTTPException(409, detail=str(error)) from error

    @app.get('/docs/channel-safety-checklist', response_class=HTMLResponse, include_in_schema=False)
    def channel_safety_checklist():
        import html
        from pathlib import Path
        from tubeforge.api.design_system import design_head
        content = Path('docs/channel-safety-checklist.md').read_text(encoding='utf-8')
        return '<!doctype html><html lang="en"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Before-upload checklist</title>' + design_head() + '<main style="box-sizing:border-box;width:100%;max-width:880px;margin:0 auto;padding:24px 16px"><h1>Before-upload checklist</h1><pre data-document data-document-name="channel-safety-checklist" style="white-space:pre-wrap;overflow-wrap:anywhere">' + html.escape(content) + '</pre><a href="/batch/review">Return to Day review</a></main></html>'

    @app.get('/batch/review', response_class=HTMLResponse, include_in_schema=False)
    def day_review_page(request: Request):
        from tubeforge.api.batch_review_ui import render_review_html
        session = runtime.auth.session(request.cookies.get('tubeforge_session'))
        return render_review_html(runtime.auth.username_for(session.user_id) if session else None)

    from tubeforge.db.batch_automation import BatchAutomationRepository
    automation = BatchAutomationRepository(runtime.database.session_factory)

    @app.get('/api/batch-plans/automation/{plan_id}', tags=['batch'])
    def automation_state(plan_id: str):
        result = automation.get(plan_id)
        last = result.get('last_run')
        if last and last.get('result'):
            for item in last['result'].get('items', []):
                if item.get('job_id'):
                    job = runtime.jobs.get(item['job_id'])
                    item['status'] = 'needs operator decision' if job.failure_message and 'exhaust' in job.failure_message.lower() else job.state.value
        return result

    @app.put('/api/batch-plans/automation/{plan_id}', tags=['batch'])
    def configure_automation(plan_id: str, value: BatchAutomationRequest):
        import re
        if not re.fullmatch(r'[a-z0-9-]{1,80}', plan_id):
            raise HTTPException(422, detail='invalid plan id')
        try:
            return automation.configure(plan_id, **value.model_dump())
        except (ValueError, KeyError) as error:
            raise HTTPException(422, detail=str(error)) from error

    @app.put('/api/batch-plans/hold', tags=['batch'])
    def set_batch_hold(value: BatchHoldRequest):
        return {'hold': automation.hold(value.hold)}

    @app.get('/api/batch-plans/{short_id}/export', response_class=HTMLResponse, tags=['batch'])
    def open_export(short_id: str):
        import html
        from urllib.parse import quote
        try:
            reviews.export_file(short_id, 'package.json')
        except KeyError as error:
            raise HTTPException(404, detail=str(error)) from error
        except (ValueError, OSError) as error:
            raise HTTPException(409, detail=str(error)) from error
        from tubeforge.api.design_system import design_head
        base = '/api/batch-plans/' + quote(short_id, safe='') + '/export/'
        return '<!doctype html><html lang="en"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Local staged export</title>' + design_head() + '<main class="mx-auto grid max-w-[720px] gap-4 px-5 py-8"><h1>Local staged export: ' + html.escape(short_id) + '</h1><p>Reviewed local files. No publication has occurred.</p><ul>' + ''.join('<li><a href="' + base + name + '">' + name + '</a></li>' for name in ['final.mp4', 'thumbnail.jpg', 'package.json']) + '</ul><a href="/batch/review">Return to review</a></main></html>'

    @app.get('/api/batch-plans/{short_id}/export/{name}', tags=['batch'])
    def download_export(short_id: str, name: str):
        from fastapi.responses import FileResponse
        try:
            path = reviews.export_file(short_id, name)
        except KeyError as error:
            raise HTTPException(404, detail=str(error)) from error
        except (ValueError, OSError) as error:
            raise HTTPException(409, detail=str(error)) from error
        return FileResponse(path, filename=name)
