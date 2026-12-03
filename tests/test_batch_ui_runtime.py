"""Lightweight JS/DOM integration; deliberately no Chromium or media playback.

Optional test interpreter: pip install quickjs (or use a temporary target).
"""
import json
import re
import pytest

quickjs = pytest.importorskip('quickjs')

DOM = r'''
class Element {
 constructor(tag='div'){this.tagName=tag;this.children=[];this.dataset={};this.value='';this.textContent='';this.disabled=false;this._html='';this.files=[];}
 setAttribute(name,value){this[name]=value;}
 addEventListener(name,callback){this['on'+name]=callback;}
 focus(){}
 append(...items){for(const it of items){if(it instanceof Element)it.parentNode=this;this.children.push(it);}}
 replaceChildren(...items){this.children=[];this.append(...items);}
 get nextSibling(){const p=this.parentNode;return p?(p.children[p.children.indexOf(this)+1]||null):null;}
 remove(){if(this.parentNode)this.parentNode.removeChild(this);}
 removeChild(c){this.children=this.children.filter(x=>x!==c);c.parentNode=null;return c;}
 insertBefore(n,ref){n.parentNode=this;this.children.splice(this.children.indexOf(ref),0,n);return n;}
 set innerHTML(value){this._html=value;}
 get innerHTML(){return this._html;}
 querySelectorAll(selector){let result=[];function walk(el,inside){inside=inside||el.id==='actions';for(const child of el.children){if(!(child instanceof Element))continue;if(selector==='#actions button'&&inside&&child.tagName==='button')result.push(child);walk(child,inside);}}walk(this,false);return result;}
 querySelector(selector){return this.querySelectorAll(selector)[0]||null;}
}
const elements={};
const document={cookie:COOKIE,querySelector:s=>elements[s]||(elements[s]=new Element()),querySelectorAll:s=>[],createElement:t=>new Element(t)};
const intervals=[];function setInterval(fn){intervals.push(fn);}
function fetch(url,options={}){const response=JSON.parse(_http(url,JSON.stringify(options)));return Promise.resolve({ok:response.status>=200&&response.status<300,status:response.status,json:async()=>JSON.parse(response.body),text:async()=>response.body});}
'''


def runtime(client, html, marker="const form=document.querySelector('#batchForm')"):
    context = quickjs.Context()
    errors = []
    def http(url, options):
        options = json.loads(options)
        response = client.request(options.get('method', 'GET'), url, headers=options.get('headers'), content=options.get('body'))
        return json.dumps({'status': response.status_code, 'body': response.text})
    context.add_callable('_http', http)
    context.add_callable('_error', lambda message: errors.append(message))
    cookie = 'tubeforge_csrf=' + client.cookies.get('tubeforge_csrf', '')
    context.eval(DOM.replace('COOKIE', json.dumps(cookie)))
    scripts = re.findall(r'<script>(.*?)</script>', html, re.S)
    # the batch-plans page carries several scripts (pick the one holding `marker`); the Day-review page has its own page script after the small theme
    # script in the head, so without the marker take the longest one
    script = next((item for item in scripts if marker in item), max(scripts, key=len))
    context.eval(script)
    def run(expression=None):
        if expression:
            context.eval(f'Promise.resolve({expression}).catch(e=>_error(String(e)))')
        while context.execute_pending_job():
            pass
        assert not errors, errors
    run()
    return context, run


def test_upload_validate_commit_with_real_authenticated_api(tmp_path):
    from fastapi.testclient import TestClient
    from tubeforge.api.app import create_app
    from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings
    from tubeforge.db.models import Base
    from tubeforge.db.session import create_database
    settings = Settings(app=AppConfig(name='test', environment='test'), database=DatabaseConfig(url=f"sqlite:///{tmp_path / 'js.db'}"), auth=AuthConfig(enabled=True))
    db = create_database(settings.database)
    Base.metadata.create_all(db.engine)
    with TestClient(create_app(settings)) as client:
        client.app.state.runtime.auth.create_admin('operator', 'correct-horse-battery-staple')
        client.post('/login', json={'username':'operator', 'password':'correct-horse-battery-staple'})
        context, run = runtime(client, client.get('/batch').text)
        plan = '## One\n```yaml\nid: one\ntitle: One\nconcept: Concept\nbeats: [{t: 0, point: Hook}]\n```\n'
        context.eval('file.files=[{text:async()=>'+json.dumps(plan)+'}]')
        run('file.onchange()')
        run('submit(false)')
        assert context.eval('commit.disabled') is False
        assert context.eval('rows.innerHTML.includes("One")')
        assert client.get('/api/batch-plans').json() == []
        context.eval('document.querySelector("#kahaniVoice").value="hf_alpha";document.querySelector("#kahaniVoice").onchange()')
        assert context.eval('commit.disabled') is True
        run('submit(false)')
        assert context.eval('commit.disabled') is False
        run('commit.onclick()')
        assert len(client.get('/api/batch-plans').json()) == 1
        assert context.eval('result.textContent.includes("Import saved")')
        context.eval('input.value="bad";input.oninput()')
        assert context.eval('commit.disabled') is True
    db.dispose()


def test_automatic_production_settings_and_hold_use_signed_in_api(tmp_path):
    from fastapi.testclient import TestClient
    from tubeforge.api.app import create_app
    from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings
    from tubeforge.db.models import Base
    from tubeforge.db.session import create_database
    settings = Settings(app=AppConfig(name='test', environment='test'), database=DatabaseConfig(url=f"sqlite:///{tmp_path / 'auto-js.db'}"), auth=AuthConfig(enabled=True))
    db = create_database(settings.database)
    Base.metadata.create_all(db.engine)
    with TestClient(create_app(settings)) as client:
        assert client.put('/api/batch-plans/hold', json={'hold':True}).status_code == 401
        client.app.state.runtime.auth.create_admin('operator', 'correct-horse-battery-staple')
        client.post('/login', json={'username':'operator', 'password':'correct-horse-battery-staple'})
        assert client.put('/api/batch-plans/hold', json={'hold':True}).status_code == 403
        context, run = runtime(client, client.get('/batch').text)
        assert context.eval('setting("autoEnabled").checked') is False
        context.eval('setting("autoEnabled").checked=true;setting("autoTime").value="22:00";setting("autoZone").value="Asia/Kolkata";setting("autoOffset").value="1";setting("autoCatchUp").checked=true')
        run('setting("saveAutomation").onclick()')
        saved = client.get('/api/batch-plans/automation/default').json()
        assert saved['enabled'] and saved['next_run_at'] and saved['catch_up_missed']
        assert context.eval('setting("automationState").textContent.includes("Enabled")')
        context.eval('setting("batchHold").checked=true')
        run('setting("saveHold").onclick()')
        assert client.get('/api/batch-plans/automation/default').json()['hold']
        assert context.eval('setting("holdState").textContent.includes("Hold on")')
    db.dispose()


def test_script_mode_choice_is_sent_and_exact_fit_notes_are_shown(tmp_path):
    """The import's script-mode select reaches the API, and an exact script's adaptation notes show before saving."""
    from fastapi.testclient import TestClient
    from tubeforge.api.app import create_app
    from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings
    from tubeforge.db.models import Base
    from tubeforge.db.session import create_database
    settings = Settings(app=AppConfig(name='test', environment='test'), database=DatabaseConfig(url=f"sqlite:///{tmp_path / 'mode.db'}"), auth=AuthConfig(enabled=True))
    Base.metadata.create_all(create_database(settings.database).engine)
    script = ' '.join(['Servers answer every single request the moment it arrives, and they never get tired of it.'] * 5)
    plan = '## One\n```yaml\nid: one\ntitle: One\nconcept: Concept\nlength_s: 60\nbeats: [{t: 0, point: Hook}]\nscript: |\n  ' + script + '\n```\n'
    with TestClient(create_app(settings)) as client:
        client.app.state.runtime.auth.create_admin('operator', 'correct-horse-battery-staple')
        client.post('/login', json={'username': 'operator', 'password': 'correct-horse-battery-staple'})
        context, run = runtime(client, client.get('/batch').text)
        context.eval('document.querySelector("#scriptMode").value="exact";document.querySelector("#scriptMode").value')
        context.eval('input.value=' + json.dumps(plan))
        run('submit(false)')
        text = context.eval('document.querySelector("#scriptFit").textContent')
        assert 'exact mode' in text and 'Re-cut into' in text
        run('commit.onclick()')
        assert client.get('/api/batch-plans').json()[0]['short']['script_mode'] == 'exact'
