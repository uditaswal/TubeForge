"""Reviewer-run browser checks for document actions and the shared dashboard shell."""
import os
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get('TUBEFORGE_APPEARANCE_BROWSER') != '1', reason='opt-in Chromium workflow'
)

UI = Path(__file__).resolve().parents[1] / 'src/tubeforge/assets/ui'


def test_document_actions_handle_dynamic_text_and_failures(tmp_path):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        context = playwright.chromium.launch_persistent_context(
            str(tmp_path / 'a5-chrome-profile'), executable_path='/usr/bin/chromium',
            headless=True, accept_downloads=True, args=['--no-sandbox', '--disable-dev-shm-usage'],
        )
        try:
            page = context.pages[0]
            page.set_content('<body><textarea data-document data-document-name="test">old</textarea></body>')
            page.add_script_tag(path=str(UI / 'tubeforge-ui.js'))
            page.evaluate("Object.defineProperty(navigator, 'clipboard', {configurable:true, value:{writeText: async text => {window.copied=text}}})")
            page.locator('textarea').fill('# Current\ntext')
            page.get_by_role('button', name='Copy', exact=True).click()
            assert page.evaluate('window.copied') == '# Current\ntext'
            assert page.get_by_role('status').inner_text() == 'Copied.'
            with page.expect_download() as event:
                page.get_by_role('button', name='Download', exact=True).click()
            download = event.value
            assert download.suggested_filename == 'test.md'
            assert Path(download.path()).read_text() == '# Current\ntext'
            assert page.get_by_role('status').inner_text() == 'Download started.'
            page.evaluate("navigator.clipboard.writeText = async () => {throw Error('denied')}; document.body.insertAdjacentHTML('beforeend', '<pre data-document>brief</pre>')")
            actions = page.locator('.tf-document-actions').last
            actions.get_by_role('button', name='Copy').click()
            assert 'Could not copy' in actions.get_by_role('status').inner_text()
            page.evaluate("() => { URL.createObjectURL = () => {throw Error('denied')}; }")
            actions.get_by_role('button', name='Download').click()
            assert 'Could not start' in actions.get_by_role('status').inner_text()
        finally:
            context.close()
