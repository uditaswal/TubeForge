"""Opt-in signed-in dashboard appearance and populated publishing controls."""
import os
from pathlib import Path
import socket
import threading
import time

import pytest

pytestmark = pytest.mark.skipif(os.environ.get('TUBEFORGE_APPEARANCE_BROWSER') != '1', reason='opt-in Chromium workflow')


def test_appearance_and_populated_publishing(tmp_path):
    import uvicorn
    from playwright.sync_api import sync_playwright
    from tubeforge.api.app import create_app
    from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings
    from tubeforge.db.models import Base
    # These feature models are registered outside db.models; include them before create_all.
    from tubeforge.db import clip_presets, live_clips  # noqa: F401
    from tubeforge.db.session import create_database

    settings = Settings(app=AppConfig(name='Appearance test', environment='test'),
        database=DatabaseConfig(url=f"sqlite:///{tmp_path / 'appearance.db'}"), auth=AuthConfig(enabled=True),
        pipeline={'voice': {'artifact_root': tmp_path / 'artifacts'}})
    db = create_database(settings.database)
    Base.metadata.create_all(db.engine)
    app = create_app(settings)
    app.state.runtime.auth.create_admin('appearance-reviewer', 'temporary-appearance-password')
    listener = socket.socket()
    listener.bind(('127.0.0.1', 0)); listener.listen()
    server = uvicorn.Server(uvicorn.Config(app, log_level='error'))
    thread = threading.Thread(target=server.run, kwargs={'sockets': [listener]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not server.started and thread.is_alive() and time.monotonic() < deadline:
        time.sleep(.05)
    assert server.started
    base = f'http://127.0.0.1:{listener.getsockname()[1]}'
    evidence = Path(os.environ.get('TUBEFORGE_APPEARANCE_EVIDENCE', str(tmp_path / 'screenshots')))
    evidence.mkdir(parents=True, exist_ok=True)
    thumbnail = {'url': '/fixture-thumb.jpg', 'portrait': False, 'custom': False,
                 'text': 'A useful title', 'frame_times': [0.0, 1.0], 'frame_time': 0.0, 'logos': []}
    received = []
    try:
        with sync_playwright() as playwright:
            context = playwright.chromium.launch_persistent_context(str(tmp_path / 'appearance-overhaul-chrome-profile'),
                executable_path='/usr/bin/chromium', headless=True, args=['--no-sandbox', '--disable-dev-shm-usage'])
            try:
                assert context.request.post(base + '/login', data={'username': 'appearance-reviewer', 'password': 'temporary-appearance-password'}).ok
                assert context.request.get(base + '/api/clip-presets').status == 200
                page = context.pages[0]
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.route('**/api/publishing/ready-videos', lambda route: route.fulfill(json=[{
                    'job_id': 'fixture-video', 'title': 'A useful title', 'state': 'final_ready', 'destination_intents': []}]))
                page.route('**/api/publishing/jobs/fixture-video/suggestion', lambda route: route.fulfill(json={
                    'title': 'A useful title', 'description': 'A useful description', 'tags': ['one'],
                    'title_options': ['Another title'], 'thumbnail': thumbnail}))
                def update_thumbnail(route):
                    received.append(route.request.post_data_json)
                    route.fulfill(json=thumbnail)
                page.route('**/api/publishing/jobs/fixture-video/thumbnail', update_thumbnail)
                for width, height in [(1440, 900), (1920, 1080), (1440, 850)]:
                    page.set_viewport_size({'width': width, 'height': height})
                    page.goto(base + '/#studio', wait_until='domcontentloaded')
                    page.locator('#createPanel').wait_for(state='visible')
                    assert page.locator('#createPanel').evaluate('e => e.getBoundingClientRect().width') > (width - 320) * .85
                    assert page.locator('#studioSidebar').evaluate('e => e.scrollHeight <= e.clientHeight'), (width, height, page.locator('#studioSidebar').evaluate('e => [e.scrollHeight, e.clientHeight]'))
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                    page.screenshot(path=str(evidence / f'studio-{width}x{height}.png'), full_page=True)
                for name, width, height in [('desktop', 1440, 1000), ('tablet', 768, 1024), ('mobile', 390, 844)]:
                    page.set_viewport_size({'width': width, 'height': height})
                    page.goto(base + '/#publishing', wait_until='domcontentloaded')
                    page.locator('#pkgTitle').wait_for()
                    page.wait_for_function("document.querySelector('#pkgTitle').value === 'A useful title'")
                    assert page.locator('#pkgUpdate').is_enabled()
                    assert page.locator('#pkgUpload').is_enabled()
                    textarea = page.locator('#pkgDesc').evaluate("e => ({height: e.getBoundingClientRect().height, font: getComputedStyle(e).fontFamily, weight: getComputedStyle(e).fontWeight})")
                    assert textarea['height'] >= 96, textarea
                    assert 'monospace' not in textarea['font'].lower(), textarea
                    assert not page.evaluate('document.documentElement.scrollWidth > innerWidth')
                    page.screenshot(path=str(evidence / f'publishing-{name}.png'), full_page=True)
                page.locator('#pkgText').fill('New words')
                page.locator('#pkgUpdate').click()
                page.wait_for_function("document.querySelector('#pkgUpdate').textContent === 'Update thumbnail' && !document.querySelector('#pkgUpdate').disabled")
                assert received and received[-1]['text'] == 'New words'
                page.locator('[data-nav-open]').click()
                page.locator('[data-theme-select]').select_option('navy')
                page.reload(wait_until='domcontentloaded')
                assert page.evaluate('document.documentElement.dataset.theme') == 'navy'
                page.evaluate("localStorage.setItem('tubeforge-theme', 'black')")
                page.reload(wait_until='domcontentloaded')
                assert page.evaluate("document.documentElement.dataset.theme") == 'black'
                for route, heading, slug in [('/#studio', 'Studio', 'studio'), ('/settings', 'Settings', 'settings'),
                                             ('/batch', 'Batch plans', 'batch'), ('/clips', 'Clips', 'clips'),
                                             ('/references', 'Reference videos', 'references'), ('/long-form', 'Long-form scripts', 'long-form')]:
                    widths = [('desktop', 1440, 1000), ('tablet', 768, 1024), ('mobile', 390, 844)] if slug in ('studio', 'settings', 'clips') else [('desktop', 1440, 1000)]
                    for name, width, height in widths:
                        page.set_viewport_size({'width': width, 'height': height})
                        page.goto(base + route, wait_until='domcontentloaded')
                        page.get_by_role('heading', name=heading, exact=True).first.wait_for()
                        if slug == 'studio':
                            assert page.evaluate("Boolean(document.querySelector('.studio-page-head').compareDocumentPosition(document.querySelector('#linkIntake')) & Node.DOCUMENT_POSITION_FOLLOWING)")
                            assert page.locator('#createForm > details.studio-options').count() == 4
                            if name == 'desktop':
                                posted = []
                                def submit_video(route):
                                    posted.append(route.request.post_data_json)
                                    route.fulfill(status=201, json={})
                                page.route('**/api/videos', submit_video)
                                page.locator('#createForm [name=title]').fill('A test topic')
                                page.locator('#createForm [name=notes]').fill('First point')
                                page.get_by_text('Video and review settings', exact=True).click()
                                page.locator('#createForm [name=duration_seconds]').fill('1')
                                page.get_by_text('Video and review settings', exact=True).click()
                                assert not page.locator('#createForm').evaluate('e => e.checkValidity()')
                                assert page.locator('#createForm [name=duration_seconds]').locator('xpath=ancestor::details[1]').get_attribute('open') is not None
                                page.locator('#createForm [name=duration_seconds]').fill('90')
                                page.get_by_text('On-screen branding', exact=True).click()
                                page.locator('#createForm [name=show_mascot]').check()
                                page.get_by_text('Script and thumbnail guidance', exact=True).click()
                                page.locator('#operatorScript').fill('These are the exact words for this test.')
                                page.locator('#exactScript').check()
                                page.evaluate("location.hash = '#media'")
                                page.locator('#voiceSelect').wait_for(state='visible')
                                assert page.locator('#voiceSelect').get_attribute('form') == 'createForm'
                                page.evaluate("location.hash = '#studio'")
                                page.get_by_role('heading', name='New generation').wait_for()
                                assert page.locator('#createForm .studio-options #voiceSelect').count() == 1
                                assert page.locator('#createForm .studio-options #musicSelect').count() == 1
                                page.wait_for_function('!window.scriptRoutingCanSubmit || window.scriptRoutingCanSubmit()')
                                page.locator('#createForm button[type=submit]').click()
                                page.get_by_text('Generation created. It will appear in the list shortly.').wait_for()
                                assert posted and posted[0]['title'] == 'A test topic' and posted[0]['notes'] == ['First point']
                                assert posted[0]['duration_seconds'] == 90 and posted[0]['show_mascot'] is True
                                assert posted[0]['operator_script'] == 'These are the exact words for this test.' and posted[0]['exact_script'] is True
                                page.unroute('**/api/videos', submit_video)
                        if slug == 'clips':
                            guidance = page.locator('#clipGuidance').evaluate("e => ({height:e.getBoundingClientRect().height, font:getComputedStyle(e).fontFamily})")
                            assert guidance['height'] >= 80 and 'monospace' not in guidance['font'].lower(), guidance
                        assert not page.evaluate('document.documentElement.scrollWidth > innerWidth'), (slug, name)
                        page.screenshot(path=str(evidence / f'{slug}-{name}.png'), full_page=True)
                assert not errors
            finally:
                context.close()
    finally:
        server.should_exit = True
        thread.join(15)
        listener.close()
        app.state.runtime.database.dispose()
        db.dispose()
    assert not thread.is_alive()
