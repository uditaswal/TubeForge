"""Opt-in real-browser series controls against an isolated local application."""
import io
import os
from pathlib import Path
import socket
import threading
import time
import wave
from datetime import UTC, datetime, timedelta
import json
import pytest

pytestmark = pytest.mark.skipif(os.environ.get('TUBEFORGE_SERIES_BROWSER') != '1', reason='opt-in Chromium workflow')


def test_series_controls_audio_and_pending_editor_responsive(tmp_path, monkeypatch):
    import uvicorn
    from playwright.sync_api import sync_playwright
    from tubeforge.api.app import create_app
    from tubeforge.core.config import Settings, AppConfig, AuthConfig, DatabaseConfig
    from tubeforge.db.models import Base
    from tubeforge.db.session import create_database
    settings = Settings(app=AppConfig(name='Series browser', environment='test'),
        database=DatabaseConfig(url=f"sqlite:///{tmp_path / 'series.db'}"), auth=AuthConfig(enabled=True),
        pipeline={'voice':{'artifact_root':tmp_path / 'artifacts'}})
    for name in ('model.onnx','voices.bin'):
        (tmp_path/name).write_bytes(b'preview fixture')
    settings.pipeline.kokoro.model_path=tmp_path/'model.onnx'
    settings.pipeline.kokoro.voices_path=tmp_path/'voices.bin'
    db = create_database(settings.database)
    Base.metadata.create_all(db.engine)
    app = create_app(settings)
    # Advertise a configured local narrator while the runtime keeps fixture synthesis.
    settings.pipeline.voice_provider = 'piper'
    app.state.runtime.auth.create_admin('reviewer', 'temporary-browser-password')
    from tubeforge.db.models import AccountGroupRecord, SocialAccountRecord
    now=datetime.now(UTC)
    with app.state.runtime.database.session_factory.begin() as session:
        session.add(AccountGroupRecord(id='browser-group',name='Mahabharat accounts',category='stories',default_description='',created_at=now,updated_at=now))
        session.add(SocialAccountRecord(id='browser-yt',group_id='browser-group',platform='youtube',display_name='Browser channel',external_account_id='UC-browser',
            auth_type='oauth',credential_ciphertext='fixture',scopes_json='[]',status='connected',capabilities_json='[]',is_default=False,
            disabled=False,last_validated_at=now,created_at=now,updated_at=now))
        session.add(SocialAccountRecord(id='browser-ig',group_id='browser-group',platform='instagram',display_name='Parked Instagram',external_account_id='IG-browser',
            auth_type='oauth',credential_ciphertext='fixture',status='connected',disabled=False,last_validated_at=now,created_at=now,updated_at=now))
    listener = socket.socket()
    listener.bind(('127.0.0.1', 0)); listener.listen()
    server = uvicorn.Server(uvicorn.Config(app, log_level='error'))
    thread = threading.Thread(target=server.run, kwargs={'sockets':[listener]}, daemon=True)
    thread.start()
    end = time.monotonic()+15
    while not server.started and time.monotonic()<end:
        time.sleep(.05)
    assert server.started
    base = f'http://127.0.0.1:{listener.getsockname()[1]}'
    evidence = Path(os.environ.get('TUBEFORGE_SERIES_BROWSER_EVIDENCE', str(tmp_path / 'screenshots')))
    evidence.mkdir(parents=True, exist_ok=True)
    payload = io.BytesIO()
    with wave.open(payload,'wb') as audio:
        audio.setnchannels(1); audio.setsampwidth(2); audio.setframerate(16000); audio.writeframes(b'\0\0'*16000)
    def synthesize_preview(request):
        path = Path(request.output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload.getvalue())
    monkeypatch.setattr(app.state.runtime.orchestrator.voice, 'synthesize', synthesize_preview)
    from tubeforge.providers.voice.kokoro import KokoroVoiceProvider
    monkeypatch.setattr(KokoroVoiceProvider,'synthesize',lambda self,request:synthesize_preview(request))
    plan = '## Episode\n```yaml\nid: browser-episode\ntitle: Episode one\nconcept: Explain the family\n```\n'
    try:
        with sync_playwright() as playwright:
            context = playwright.chromium.launch_persistent_context(str(tmp_path / 'series-review-chrome-profile'),
                executable_path='/usr/bin/chromium', headless=True, timezone_id='UTC', args=['--no-sandbox','--disable-dev-shm-usage'])
            try:
                assert context.request.post(base+'/login', data={'username':'reviewer','password':'temporary-browser-password'}).ok
                page = context.pages[0]
                errors=[]
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(base+'/batch', wait_until='networkidle')
                form = page.locator('#storyProfileForm')
                form.locator('[name="profile_id"]').fill('browser-series')
                form.locator('[name="name"]').fill('Mahabharat Series')
                form.locator('[name="profile"]').select_option('kahani')
                form.locator('[name="account_group_id"]').select_option('browser-group')
                form.locator('[name="group_platforms"]').select_option('youtube')
                form.locator('[name="dispatch_mode"]').select_option('deadline')
                form.locator('[name="prepare_draft_after_review"]').check()
                form.locator('[name="language"]').fill('hi')
                form.locator('[name="description"]').fill('Series default description')
                form.get_by_role('button',name='Save profile defaults').click()
                page.get_by_text('Profile saved. Existing episodes retain their settings.',exact=False).wait_for()
                saved_profiles = context.request.get(base+'/api/story-profiles').json()
                assert saved_profiles[0]['settings']['destination_account_ids']==['browser-yt']
                assert saved_profiles[0]['settings']['prepare_draft_after_review'] is True
                page.locator('#storyStartDate').fill('2026-12-01')
                page.locator('#batchText').fill(plan)
                page.get_by_role('button',name='Validate and preview').click()
                page.locator('#commit').wait_for(state='visible')
                page.wait_for_function("!document.querySelector('#commit').disabled")
                page.locator('#commit').click()
                page.get_by_text('Import saved. Conflicts were preserved.',exact=False).wait_for()
                page.get_by_role('button',name='Edit episode',exact=True).click()
                editor=page.locator('#episodeEditor')
                editor.wait_for(state='visible')
                assert editor.locator('[name="prepare_draft_after_review"]').is_checked()
                assert editor.locator('[name="destination_account_ids"]').is_visible()
                assert editor.locator('[name="destination_account_ids"] option[value="browser-yt"]').count()==1
                assert editor.locator('[name="destination_account_ids"] option[value="browser-ig"]').count()==0
                editor.locator('[name="destination_account_ids"]').select_option(['browser-yt'])
                editor.locator('[name="ai_guidance"]').fill('Explain relationships clearly')
                editor.locator('[name="description"]').fill('Selected episode description')
                editor.get_by_role('button',name='Save episode',exact=True).click()
                editor.get_by_text('Episode saved.',exact=True).wait_for()
                editor.get_by_role('button',name='Close',exact=True).click()
                assert page.get_by_role('link',name='Open existing music library and voice previews').is_visible()
                for name,width,height in [('desktop',1440,1000),('tablet',768,1024),('phone',390,844)]:
                    page.set_viewport_size({'width':width,'height':height})
                    page.screenshot(path=str(evidence/f'{name}.png'), full_page=True)
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'), page.evaluate("Array.from(document.querySelectorAll('main *')).filter(e=>e.getBoundingClientRect().right>innerWidth+1).map(e=>({tag:e.tagName,id:e.id,width:e.getBoundingClientRect().width,right:e.getBoundingClientRect().right})).slice(0,12)")
                page.get_by_role('link',name='Open existing music library and voice previews').click()
                page.locator('#studio-media #musicSelect').wait_for(state='visible')
                page.locator('#studio-media #voiceSelect').wait_for(state='visible')
                page.locator('#musicName').fill('Browser calm bed')
                page.locator('#musicFile').set_input_files({'name':'calm.wav','mimeType':'audio/wav','buffer':payload.getvalue()})
                with page.expect_response(lambda response: response.request.method=='POST' and '/api/music?' in response.url) as uploaded:
                    page.get_by_role('button',name='Upload track',exact=True).click()
                assert uploaded.value.status==201,uploaded.value.text()
                page.wait_for_function("document.querySelector('#musicSelect').value==='Browser calm bed'")
                with page.expect_response(lambda response: '/api/music/Browser%20calm%20bed/preview' in response.url) as played:
                    page.locator('#musicPreviewButton').click()
                assert played.value.ok
                page.wait_for_function("document.querySelector('#musicPreviewAudio').readyState>=2")
                page.locator('#voiceSelect').select_option('piper')
                with page.expect_response(lambda response: '/api/voices/piper/preview' in response.url) as voice_sample:
                    page.get_by_role('button',name='Preview voice',exact=True).click()
                assert voice_sample.value.ok
                page.locator('#voicePreviewProfile').select_option('kahani')
                page.locator('#voiceSelect').select_option('hf_beta')
                with page.expect_response(lambda response: '/api/voices/hf_beta/preview' in response.url) as hindi_sample:
                    page.get_by_role('button',name='Preview voice',exact=True).click()
                assert hindi_sample.value.ok
                for name,width,height in [('desktop',1440,1000),('tablet',768,1024),('phone',390,844)]:
                    page.set_viewport_size({'width':width,'height':height})
                    page.screenshot(path=str(evidence/f'media-{name}.png'),full_page=True)
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
                page.evaluate("location.hash='studio'")
                page.locator('#createForm #voiceSelect').wait_for(state='visible')
                page.wait_for_function("document.querySelector('#voiceSelect').value==='piper'")
                assert page.evaluate("new FormData(document.querySelector('#createForm')).get('voice_id')")=='piper'
                assert page.evaluate("new FormData(document.querySelector('#createForm')).get('music_track')")=='Browser calm bed'
                # Seed exact draft/review fixtures; browser actions still call real authenticated APIs.
                from tubeforge.db.models import PublishingAssetRecord, SocialAccountRecord
                from tubeforge.pipeline.manual_publish import ManualPublishService
                from tubeforge.domain.states import JobState
                from test_publication_suggest import package
                runtime = app.state.runtime
                monkeypatch.setattr('tubeforge.pipeline.manual_publish.reviewed_youtube_disclosure', lambda *args: {
                    'contains_synthetic_media':False,'reviewed_identity':'review','evidence_identity':'evidence','record_sha256':'record'})
                now=datetime.now(UTC)
                with runtime.database.session_factory.begin() as session:
                    session.add(PublishingAssetRecord(id='browser-asset',sha256='a'*64,staged_path='unused.mp4',source_job_id='browser-review',
                        size_bytes=42,duration_seconds=30,width=1080,height=1920,state='ready',created_at=now))
                drafts=ManualPublishService(runtime.database.session_factory)
                post=drafts.create_draft('browser-asset',{'browser-yt':{'title':'Episode title','caption':'Original description','visibility':'private'}})
                page.set_viewport_size({'width':1440,'height':1000})
                page.goto(base+'/#publishing',wait_until='networkidle')
                # Drafts were inserted by the fixture after this document loaded.
                # Reload so this check starts with the same saved data as a new visit.
                page.reload(wait_until='networkidle')
                page.get_by_text('Review exact video, destinations and activity',exact=True).click()
                edit=page.locator('fieldset').filter(has=page.get_by_text('Edit youtube post details',exact=True))
                edit.locator('textarea').fill('Chosen publishing description')
                edit.get_by_role('button',name='Save post details',exact=True).click()
                page.wait_for_function("document.querySelector('#publishDraftHistory').textContent.includes('Chosen publishing description')")
                page.get_by_text('Review exact video, destinations and activity',exact=True).click()
                schedule=page.locator('.schedule-box')
                schedule.locator('input[type="date"]').fill((now+timedelta(days=1)).date().isoformat())
                page.wait_for_function("document.querySelector('.schedule-box select').options.length>0")
                schedule.get_by_text('I reviewed this exact video, destination and post details for this slot.',exact=False).click()
                schedule.locator('input[type="datetime-local"]').fill((now+timedelta(minutes=5)).strftime('%Y-%m-%dT%H:%M'))
                assert schedule.locator('input[type=checkbox]').nth(1).is_checked()
                with page.expect_response(lambda response: response.request.method=='PUT' and response.url.endswith('/deadline')) as armed:
                    schedule.get_by_role('button',name='Automatically submit this reviewed draft at deadline',exact=True).click()
                assert armed.value.ok, armed.value.text()
                page.wait_for_function("document.querySelector('#publishDraftHistory').textContent.includes('Deadline: armed')")
                page.get_by_text('Review exact video, destinations and activity',exact=True).click()
                page.locator('.schedule-box').get_by_text('Deadline: armed',exact=False).wait_for()
                page.get_by_role('button',name='Return to manual dispatch',exact=True).click()
                page.wait_for_function("document.querySelector('#publishDraftHistory').textContent.includes('Deadline: cancelled')")
                page.get_by_text('Review exact video, destinations and activity',exact=True).click()
                page.locator('.schedule-box').get_by_text('Deadline: cancelled',exact=False).wait_for()
                from tubeforge.db.models import PublishJobRecord
                with runtime.database.session_factory.begin() as session:
                    row=session.get(PublishJobRecord,post.id)
                    data=json.loads(row.metadata_json)
                    data['dispatch_preferences']={'profile_id':'browser-series','profile_revision':1,'mode':'deadline',
                        'execute_at':(now+timedelta(minutes=5)).isoformat(),'scheduled_for':(now+timedelta(hours=1)).isoformat()}
                    row.metadata_json=json.dumps(data)
                page.goto(base+'/batch',wait_until='networkidle')
                page.locator('#storyProfile').select_option('browser-series')
                page.get_by_role('button',name='Load prepared series drafts',exact=True).click()
                page.locator('#seriesDraftRows [data-series-draft]').check()
                page.locator('#seriesDraftReview').check()
                with page.expect_response(lambda response: response.request.method=='POST' and response.url.endswith('/deadlines')) as batch_armed:
                    page.get_by_role('button',name='Arm selected reviewed drafts',exact=True).click()
                assert batch_armed.value.ok,batch_armed.value.text()
                page.get_by_text('exact reviewed deadlines armed.',exact=False).wait_for()
                for name,width,height in [('desktop',1440,1000),('tablet',768,1024),('phone',390,844)]:
                    page.set_viewport_size({'width':width,'height':height})
                    page.screenshot(path=str(evidence/f'backlog-{name}.png'),full_page=True)
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
                from tubeforge.pipeline import registry
                from tubeforge.pipeline.kahani_short import build_content_package
                from tubeforge.rendering.kahani.schema import KahaniPlan
                content=package()
                request=content.request.model_copy(update={'prompt_version':registry.KAHANI_PROMPT,'language':'hi','voice_id':'hf_beta'})
                runtime.jobs.create('browser-review',request)
                runtime.jobs.update_state('browser-review',JobState.SCRIPT_APPROVAL_REQUIRED)
                plan=KahaniPlan.model_validate_json(Path('tests/fixtures/scripts/kahani_good.json').read_text())
                runtime.orchestrator._replace_json('browser-review',JobState.CONTENT_GENERATING,'content_package',build_content_package(plan,[s.model_dump(mode='json') for s in request.sources]))
                runtime.orchestrator._replace_json('browser-review',JobState.CONTENT_GENERATING,'kahani_source_policy',{'schema_version':1,'verified_sources_required':True})
                page.goto(base+'/#generations',wait_until='networkidle')
                page.get_by_role('button',name='View / edit script',exact=True).click()
                page.locator('#codexInstruction').fill('Make the explanation clearer')
                page.get_by_role('button',name='Ask AI to revise script',exact=True).click()
                page.get_by_text('AI revision queued as',exact=False).wait_for()
                assert runtime.jobs.get('browser-review').state == JobState.CANCELLED
                assert not errors, errors
            finally:
                context.close()
    finally:
        server.should_exit=True
        thread.join(timeout=10)
        listener.close()
        db.dispose()
    assert not thread.is_alive()
