"""Opt-in real-browser check of the Batch plans studio panels against an isolated local application."""
import os
import socket
import threading
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.environ.get('TUBEFORGE_BATCH_STUDIO_BROWSER') != '1', reason='opt-in Chromium workflow')

PLAN = ('## One\n```yaml\nid: one\ntitle: Short one\nconcept: Explain one\n```\n'
        '## Two\n```yaml\nid: two\ntitle: Short two\nconcept: Explain two\n```\n'
        '## Three\n```yaml\nid: three\ntitle: Short three\nconcept: Explain three\n```\n'
        '## Four\n```yaml\nid: four\ntitle: Short four\nconcept: Explain four\n```\n')


def test_batch_studio_panels_responsive(tmp_path):
    import uvicorn
    from playwright.sync_api import sync_playwright
    from tubeforge.api.app import create_app
    from tubeforge.api.batch_queue import register_batch_queue_routes
    from tubeforge.api.batch_schedule import register_batch_schedule_routes
    from tubeforge.api.style_presets import register_style_preset_routes
    from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings
    from tubeforge.db.models import Base
    from tubeforge.db.session import create_database
    from tubeforge.domain.states import JobState
    settings = Settings(app=AppConfig(name='Batch studio browser', environment='test'),
                        database=DatabaseConfig(url=f"sqlite:///{tmp_path / 'studio.db'}"), auth=AuthConfig(enabled=True),
                        pipeline={'video_generation': {'default_preset': 'shorts', 'presets': {'shorts': {'aspect_ratio': '9:16', 'duration_seconds': 60}}},
                                  'voice': {'artifact_root': tmp_path / 'artifacts'}})
    db = create_database(settings.database)
    Base.metadata.create_all(db.engine)
    app = create_app(settings)
    runtime = app.state.runtime
    register_batch_queue_routes(app, runtime)
    register_batch_schedule_routes(app, runtime)
    register_style_preset_routes(app, runtime)
    runtime.auth.create_admin('reviewer', 'temporary-browser-password')
    listener = socket.socket()
    listener.bind(('127.0.0.1', 0))
    listener.listen()
    server = uvicorn.Server(uvicorn.Config(app, log_level='error'))
    thread = threading.Thread(target=server.run, kwargs={'sockets': [listener]}, daemon=True)
    thread.start()
    end = time.monotonic() + 20
    while not server.started and time.monotonic() < end:
        time.sleep(.05)
    assert server.started
    base = f'http://127.0.0.1:{listener.getsockname()[1]}'
    evidence = Path(os.environ.get('TUBEFORGE_BATCH_STUDIO_EVIDENCE', str(tmp_path / 'screenshots')))
    evidence.mkdir(parents=True, exist_ok=True)
    try:
        with sync_playwright() as playwright:
            context = playwright.chromium.launch_persistent_context(
                str(Path(os.environ.get('TMPDIR', str(tmp_path))) / f'batch-studio-chrome-{os.getpid()}'),
                executable_path='/usr/bin/chromium', headless=True, timezone_id='UTC', args=['--no-sandbox', '--disable-dev-shm-usage'])
            try:
                assert context.request.post(base + '/login', data={'username': 'reviewer', 'password': 'temporary-browser-password'}).ok
                csrf = next(c['value'] for c in context.cookies() if c['name'] == 'tubeforge_csrf')
                post = lambda path, body: context.request.post(base + path, data=body, headers={'x-csrf-token': csrf, 'content-type': 'application/json'})
                imported = post('/api/batch-plans/import', {'markdown': PLAN, 'commit': True, 'plan_id': 'epic'})
                assert imported.ok, imported.text()
                produced = post('/api/batch-plans/produce', {'ids': ['one', 'two', 'three']})
                assert produced.ok, produced.text()
                jobs = {i['id']: i['job_id'] for i in produced.json()['items']}
                runtime.jobs.update_state(jobs['one'], JobState.SCRIPT_APPROVAL_REQUIRED)
                runtime.jobs.update_state(jobs['three'], JobState.FAILED_VALIDATION, failure_message='Script check failed twice.')
                page = context.pages[0]
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.set_viewport_size({'width': 1440, 'height': 1000})
                page.goto(base + '/batch', wait_until='networkidle')
                page.locator('#queuePlans [data-plan="epic"]').wait_for()
                message = page.locator('#queueMessage').inner_text()
                assert 'strictly first in, first out' in message and 'Script approval in Generations' in message, message
                assert page.locator('#queueTotals li').nth(3).inner_text().split()[0] == '1'  # one short needs the operator
                assert 'unknown' in page.locator('#queueEta').inner_text().lower()
                # Style preset: unavailable presets are disabled with a reason; choosing nothing is the default.
                page.locator('#importStylePreset option[value="tech-explainer"]').wait_for(state='attached')
                epic = page.locator('#importStylePreset option[value="mahabharat-epic"]')
                # Illustrated Cuts is selectable on Batch import now that its pipeline is installed.
                assert not epic.evaluate('o => o.disabled'), epic.evaluate('o => o.outerHTML')
                assert page.locator('#importStyle .style-unavail').is_hidden()
                assert page.locator('#importStylePreset').input_value() == ''
                page.locator('#importStylePreset').select_option('tech-explainer')
                assert 'Audio:' in page.locator('#importStyle .style-note').inner_text()
                page.locator('#importStylePreset').select_option('')
                # Add videos: the plan button fills the Plan ID, and the import says it adds to that plan.
                page.locator('[data-add-plan="epic"]').click()
                assert page.locator('#batchPlan').input_value() == 'epic'
                assert 'already has 4 shorts' in page.locator('#addBanner').inner_text()
                page.locator('#batchText').fill('## Five\n```yaml\ntitle: Short five\nconcept: Explain five\n```\n')
                page.get_by_role('button', name='Validate and preview').click()
                page.locator('#importPreview [role=table]').wait_for()
                assert 'New' in page.locator('#importPreview').inner_text()
                assert 'Fixed automatically' in page.locator('#importNotesSummary').inner_text()
                # The shell uses smooth scrolling, which stalls Playwright's scroll-into-view: open the details directly.
                page.evaluate("document.querySelector('#importNotes').open = true; document.querySelector('#importNotes').scrollIntoView({behavior: 'instant', block: 'center'})")
                assert page.evaluate("getComputedStyle(document.querySelector('#importNotes')).position") == 'static'
                assert 'id set to' in page.locator('#importNotesList').inner_text()
                page.screenshot(path=str(evidence / 'import-notes-1440.png'), full_page=False)
                page.wait_for_function("!document.querySelector('#commit').disabled")
                page.locator('#commit').click()
                page.get_by_text('Import saved.', exact=False).wait_for()
                page.wait_for_function("document.querySelector('#queuePlans [data-plan=\"epic\"] h3').textContent.includes('5 shorts')")
                # Topic pack: counts are stated before anything is imported; nothing spends.
                page.locator('#genCount').fill('2')
                estimate = page.locator('#genEstimate').inner_text()
                assert 'up to 4 writer calls and 14 images' in estimate and 'spend nothing' in estimate, estimate
                page.locator('#genPlan').fill('epic')
                page.get_by_role('button', name='Preview episodes').click()
                page.locator('#genTable [role=table]').wait_for()
                assert page.locator('#genTable [role=row]').count() == 3 and not page.locator('#genCommit').is_disabled()
                assert 'Nothing is saved yet' in page.locator('#genResult').inner_text()
                assert len([r for r in context.request.get(base + '/api/batch-plans?plan_id=epic').json()]) == 5
                page.locator('#genCommit').click()
                page.get_by_text('Nothing was produced and nothing was spent', exact=False).wait_for()
                assert len(context.request.get(base + '/api/batch-plans?plan_id=epic').json()) == 7
                # Release schedule: preview, then apply to the unproduced shorts only.
                page.locator('[data-sched-plan="epic"]').click()
                page.locator('#schedStart').fill('2026-12-20')
                page.get_by_role('button', name='Preview schedule').click()
                page.locator('#schedTable [role=table]').wait_for()
                assert page.locator('#schedTable [role=row]').count() == 5  # header plus four unproduced of seven shorts
                assert not page.locator('#schedApply').is_disabled()
                page.screenshot(path=str(evidence / 'schedule-preview-1440.png'), full_page=False)
                page.locator('#schedApply').click()
                page.get_by_text('Nothing was uploaded or scheduled on a platform', exact=False).wait_for()
                saved = {r['short']['id']: r['short'].get('publish_at') for r in context.request.get(base + '/api/batch-plans?plan_id=epic').json()}
                assert saved['one'] is None and sum(1 for v in saved.values() if v) == 4
                # Responsive checks (the page must never scroll sideways).
                for name, width, height in [('desktop', 1440, 1000), ('tablet', 768, 1024), ('phone', 390, 844)]:
                    page.set_viewport_size({'width': width, 'height': height})
                    page.wait_for_timeout(200)
                    page.screenshot(path=str(evidence / f'batch-{name}.png'), full_page=True)
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'), page.evaluate(
                        "Array.from(document.querySelectorAll('main *')).filter(e=>e.getBoundingClientRect().right>innerWidth+1&&!e.closest('.q-wrap')).slice(0,8).map(e=>e.tagName+'#'+e.id+'.'+e.className+' '+Math.round(e.getBoundingClientRect().width))")
                # Studio New generation form and series profile carry the same selector.
                page.set_viewport_size({'width': 390, 'height': 844})
                page.goto(base + '/#studio', wait_until='networkidle')
                page.locator('#createStylePreset').wait_for(state='visible')
                assert page.locator('#createStylePreset').input_value() == ''
                gen_epic = page.locator('#createStylePreset option[value="mahabharat-epic"]')
                gen_epic.wait_for(state='attached')
                assert gen_epic.evaluate('o => o.disabled') and 'not available yet' in gen_epic.inner_text()   # batch-only for now
                assert 'Batch plans' in page.locator('#createStylePreset').evaluate("s => s.parentElement.parentElement.querySelector('.style-unavail').innerText")
                page.evaluate("document.querySelector('#createStylePreset').scrollIntoView({behavior: 'instant', block: 'center'})")
                page.screenshot(path=str(evidence / 'generation-phone.png'), full_page=False)
                page.set_viewport_size({'width': 1440, 'height': 1000})
                page.goto(base + '/batch', wait_until='networkidle')
                page.locator('#profileStylePreset').wait_for(state='visible')
                page.evaluate("document.querySelector('#profileStylePreset').scrollIntoView({behavior: 'instant', block: 'center'})")
                page.screenshot(path=str(evidence / 'profile-desktop.png'), full_page=False)
                assert not errors, errors
            finally:
                context.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        listener.close()
        db.dispose()
    assert not thread.is_alive()
