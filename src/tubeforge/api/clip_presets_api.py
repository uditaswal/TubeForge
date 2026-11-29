"""HTTP routes, the preset manager page and the Make-clips picker for creator presets.

Registered with ``register_clip_preset_routes``; the Clips page imports ``PICKER_SCRIPT`` and ``PICKER_HTML`` and
``clips_ui.ClipJobRequest`` carries two optional fields. Everything else lives here.
"""
from __future__ import annotations

import json
from typing import Any, Callable

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from tubeforge.api.studio_shell import STUDIO_STATIC_MENU_SCRIPT, wrap_studio_page
from tubeforge.db.models import DestinationDeliveryRecord, PublishingAssetRecord, PublishJobRecord
from tubeforge.pipeline.clip_presets import COPY_VARIABLES, DEFAULT_FIELDS, PresetError, PresetService, max_clip_seconds


class PresetBody(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    name: str = Field(max_length=200)
    defaults: dict[str, Any] = Field(default_factory=dict)
    copy_: dict[str, Any] = Field(default_factory=dict, alias="copy")


class PresetUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    expected_version: int
    name: str | None = Field(default=None, max_length=200)
    defaults: dict[str, Any] | None = None
    copy_: dict[str, Any] | None = Field(default=None, alias="copy")


class VersionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int


class CopyPreviewBody(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    copy_: dict[str, Any] = Field(alias="copy")


class PostCopyBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int
    title: str | None = None
    description: str | None = None
    tags: list[str] | None = None
    fields: list[str] = Field(default_factory=list, description="Fields to put back to the preset/generated value (clear the override).")


SAMPLE_VARIABLES = {"clip_title": "The moment the argument lands", "clip_description": "A short, standalone moment from the full video.", "clip_duration": "42"}


def owner_of(runtime: Any, request: Request) -> str:
    session = runtime.auth.session(request.cookies.get("tubeforge_session"))
    if session is None:
        raise HTTPException(status_code=403, detail="Sign in to use presets")
    return str(session.user_id)


def _guard(call: Callable[[], Any]) -> Any:
    try:
        return call()
    except PresetError as error:
        raise HTTPException(status_code=error.status, detail=str(error)) from error


def drafts_for_job(session_factory: Any, job_id: str, effective: dict[str, Any]) -> list[dict[str, Any]]:
    """Prepared drafts of this clip and whether their frozen metadata still equals the copy now suggested."""
    result = []
    with session_factory() as session:
        for asset in session.scalars(select(PublishingAssetRecord).where(PublishingAssetRecord.source_job_id == job_id)):
            for post in session.scalars(select(PublishJobRecord).where(PublishJobRecord.asset_id == asset.id).order_by(PublishJobRecord.created_at)):
                for delivery in session.scalars(select(DestinationDeliveryRecord).where(DestinationDeliveryRecord.publish_job_id == post.id)):
                    meta = json.loads(delivery.metadata_json)
                    if delivery.platform == "youtube":
                        same = meta.get("title") == effective["title"] and meta.get("caption") == effective["description"] and list(meta.get("tags") or []) == effective["tags"]
                    else:
                        same = None
                    result.append({"post_id": post.id, "delivery_id": delivery.id, "platform": delivery.platform, "state": post.state, "matches_current_copy": same})
    return result


def register_clip_preset_routes(app: Any, runtime: Any, service: PresetService, effective_copy: Callable[[str], dict[str, Any]]) -> None:
    @app.get("/api/clip-presets", tags=["clips"])
    def list_presets(request: Request, include_archived: bool = False):
        return {"presets": service.list(owner_of(runtime, request), include_archived=include_archived),
                "variables": list(COPY_VARIABLES), "fields": list(DEFAULT_FIELDS), "max_clip_seconds": max_clip_seconds()}

    @app.post("/api/clip-presets", status_code=201, tags=["clips"])
    def create_preset(body: PresetBody, request: Request):
        owner = owner_of(runtime, request)
        preset = _guard(lambda: service.create(owner, body.name, body.defaults, body.copy_))
        runtime.events.append("clip-presets", "clip_preset_created", preset_id=preset["id"], actor=owner)
        return preset

    @app.get("/api/clip-presets/{preset_id}", tags=["clips"])
    def get_preset(preset_id: str, request: Request):
        return _guard(lambda: service.get(owner_of(runtime, request), preset_id))

    @app.patch("/api/clip-presets/{preset_id}", tags=["clips"])
    def edit_preset(preset_id: str, body: PresetUpdate, request: Request):
        owner = owner_of(runtime, request)
        changes = {key: getattr(body, attr) for key, attr in (("name", "name"), ("defaults", "defaults"), ("copy", "copy_")) if attr in body.model_fields_set}
        preset = _guard(lambda: service.update(owner, preset_id, body.expected_version, changes))
        runtime.events.append("clip-presets", "clip_preset_updated", preset_id=preset_id, version=preset["version"], actor=owner)
        return preset

    @app.post("/api/clip-presets/{preset_id}/duplicate", status_code=201, tags=["clips"])
    def duplicate_preset(preset_id: str, request: Request):
        owner = owner_of(runtime, request)
        preset = _guard(lambda: service.duplicate(owner, preset_id))
        runtime.events.append("clip-presets", "clip_preset_created", preset_id=preset["id"], copied_from=preset_id, actor=owner)
        return preset

    @app.post("/api/clip-presets/{preset_id}/archive", tags=["clips"])
    def archive_preset(preset_id: str, body: VersionBody, request: Request):
        owner = owner_of(runtime, request)
        preset = _guard(lambda: service.archive(owner, preset_id, body.expected_version))
        runtime.events.append("clip-presets", "clip_preset_archived", preset_id=preset_id, actor=owner)
        return preset

    @app.post("/api/clip-presets/copy-preview", tags=["clips"])
    def preview_copy(body: CopyPreviewBody, request: Request):
        owner_of(runtime, request)
        return _guard(lambda: service.preview_copy(body.copy_, SAMPLE_VARIABLES))

    @app.get("/api/clip-jobs/{job_id}/preset", tags=["clips"])
    def job_preset(job_id: str, request: Request):
        owner = owner_of(runtime, request)
        snapshot = service.snapshot(job_id)
        if snapshot is None:
            raise HTTPException(status_code=404, detail="This job was not started with the preset form")
        return snapshot

    @app.get("/api/clip-jobs/{job_id}/post-copy", tags=["clips"])
    def get_post_copy(job_id: str, request: Request):
        owner_of(runtime, request)
        effective = effective_copy(job_id)
        return {**effective, "drafts": drafts_for_job(runtime.database.session_factory, job_id, effective)}

    @app.put("/api/clip-jobs/{job_id}/post-copy", tags=["clips"])
    def put_post_copy(job_id: str, body: PostCopyBody, request: Request):
        owner = owner_of(runtime, request)
        current = service.override(job_id)
        merged = dict((current or {}).get("copy") or {})
        for field in body.fields:
            merged.pop(field, None)
        for field in ("title", "description", "tags"):
            if field in body.model_fields_set and getattr(body, field) is not None:
                merged[field] = getattr(body, field)
        _guard(lambda: service.save_override(owner, job_id, body.expected_version, merged))
        runtime.events.append(job_id, "clip_post_copy_edited", actor=owner, fields=sorted(merged))
        effective = effective_copy(job_id)
        return {**effective, "drafts": drafts_for_job(runtime.database.session_factory, job_id, effective)}

    @app.get("/clip-presets", response_class=HTMLResponse, include_in_schema=False)
    def presets_page(request: Request):
        session = runtime.auth.session(request.cookies.get("tubeforge_session"))
        return render_presets_html(runtime.auth.username_for(session.user_id) if session else None)


# ---- Make clips form: picker ---------------------------------------------------------------------------------------

PICKER_HTML = '''<div class="row" id="presetPicker"><label>Preset<select id="presetSelect" aria-describedby="presetNote"><option value="">No preset</option></select></label>
<a class="small" href="/clip-presets">Manage presets</a></div><p class="sub" id="presetNote" role="status" aria-live="polite"></p>'''

PICKER_SCRIPT = r'''
const presetPicker=(()=>{const select=document.querySelector('#presetSelect'),note=document.querySelector('#presetNote');
  const fields={clip_count:['#clipCount',Number],max_duration_seconds:['#clipLength',Number],captions_enabled:['#clipCaptions',null],guidance:['#clipGuidance',null]};
  let presets=[],current=null,touched=new Set();
  const input=name=>document.querySelector(fields[name][0]);
  const read=name=>name==='captions_enabled'?input(name).checked:name==='guidance'?(input(name).value.trim()||null):Number(input(name).value);
  function summary(){if(!current)return'Choices below are sent exactly as shown.';const parts=Object.keys(fields).map(name=>{const where=touched.has(name)?'this run':(name in current.defaults?'preset':'default');return name.replace(/_/g,' ')+': '+where});
    return 'Preset “'+current.name+'” v'+current.version+(touched.size?' — changed for this run: '+[...touched].map(n=>n.replace(/_/g,' ')).join(', ')+'.':' — no changes for this run.')}
  function paint(){note.textContent=summary();for(const name of Object.keys(fields)){const node=input(name);node.dataset.source=touched.has(name)?'run':(current&&name in current.defaults?'preset':'default');node.title=node.dataset.source==='run'?'Changed for this run':node.dataset.source==='preset'?'From the preset':''}}
  function apply(){touched=new Set();if(current){for(const [name,value] of Object.entries(current.defaults)){const node=input(name);if(!node)continue;if(name==='captions_enabled')node.checked=value;else node.value=value===null?'':value}}paint()}
  for(const name of Object.keys(fields))input(name).addEventListener('input',()=>{if(current){touched.add(name);paint()}});
  select.addEventListener('change',()=>{current=presets.find(item=>item.id===select.value)||null;apply()});
  async function load(){try{const data=await call('GET','/api/clip-presets');presets=data.presets;const keep=select.value;select.replaceChildren(el('option','No preset'));select.firstChild.value='';for(const item of presets){const option=el('option',item.name+' (v'+item.version+')');option.value=item.id;select.append(option)}
      const same=presets.find(item=>item.id===keep);select.value=same?same.id:'';
      if(current&&same&&same.version!==current.version){note.textContent='Preset “'+same.name+'” changed to v'+same.version+' after you picked it. Re-select it to use the new choices; sending now will be refused.'}else if(!same&&current){current=null;touched=new Set();note.textContent='The selected preset is no longer available.';paint()}else if(same&&!current){current=same}
      if(same&&!current)current=same}catch(error){note.textContent='Presets could not be loaded: '+error.message}}
  return {load,attach(body){if(!current)return body;body.preset_id=current.id;body.preset_version=current.version;for(const name of Object.keys(fields))if(!touched.has(name))delete body[name];return body},reset(){touched=new Set();paint()}}})();
presetPicker.load();setInterval(()=>presetPicker.load(),15000);
'''


# ---- Preset manager page -------------------------------------------------------------------------------------------

_PAGE_STYLE = '<style>.preset{min-width:0;overflow-wrap:anywhere}.preset .row{flex-wrap:wrap;gap:.5rem}.preset-form label{display:block;margin:.75rem 0}.preset-form input,.preset-form select,.preset-form textarea{display:block;width:100%;min-width:0;max-width:100%;box-sizing:border-box}.preview{white-space:pre-wrap}</style>\n'

_MAIN = '''<main>
<div class="studio-page-head"><div><h1>Clip presets</h1><p class="sub">Save the choices you use often. A preset fills the Make clips form, editor choices and posting copy; a job keeps the values it started with even if you edit or archive the preset later.</p></div><a href="/clips">Back to Clips</a></div>
<section class="panel" aria-labelledby="listTitle"><div class="row"><h2 id="listTitle">Your presets</h2><label class="checkbox"><input id="showArchived" type="checkbox"> Show archived</label></div>
<p id="listState" class="sub" role="status" aria-live="polite">Loading…</p><div id="presetList"></div></section>
<section class="panel" aria-labelledby="formTitle"><h2 id="formTitle">New preset</h2>
<form id="presetForm" class="clip-form preset-form" novalidate>
<label>Name<input id="pName" maxlength="60" required autocomplete="off"></label>
<fieldset><legend>Starting choices (leave blank to not set)</legend>
<div class="row"><label>Clips<input id="pCount" type="number" min="1" max="12" placeholder="not set"></label>
<label>Longest clip (seconds)<input id="pLength" type="number" min="10" max="900" placeholder="not set"></label>
<label>Captions<select id="pCaptions"><option value="">Not set</option><option value="on">On</option><option value="off">Off</option></select></label></div>
<p class="sub" id="pLimit"></p>
<label>What should the AI look for?<textarea id="pGuidance" rows="2" maxlength="1000" placeholder="not set"></textarea></label></fieldset>
<fieldset><legend>New clip edits</legend><p class="sub">These choices fill the editor. Review them before rendering. Language adaptation only runs when you request an edit. Gameplay camera crops need manual review.</p>
<label>Caption style<select id="pTemplate"><option value="">Not set</option><option value="default">Default</option><option value="hormozi">Hormozi</option><option value="mrbeast">Mrbeast</option><option value="minimal">Minimal</option><option value="tiktok">Tiktok</option><option value="neon">Neon</option><option value="podcast">Podcast</option></select></label>
<label>Caption language<select id="pLanguage"><option value="">Not set</option><option value="original">Original words</option><option value="romanized">Romanized (Latin letters)</option><option value="english">English translation</option></select></label>
<label>Spoken language<select id="pSourceLanguage"><option value="">Choose spoken language</option><option value="hi">Hindi</option><option value="ar">Arabic</option><option value="en">English</option></select></label>
<label>Framing<select id="pFraming"><option value="">Not set</option><option value="auto">Automatic</option><option value="center">Center crop</option><option value="gameplay">Gameplay</option></select></label></fieldset>
<fieldset><legend>Posting copy (used when the finished clip is posted; never burned into the video)</legend>
<p class="sub">Variables you can use: <code>{clip_title}</code> <code>{clip_description}</code> <code>{clip_duration}</code>. Anything else in braces is refused.</p>
<label>Title template<input id="pTitle" maxlength="300" placeholder="not set — the generated title is used"></label>
<label>Description template<textarea id="pDesc" rows="3" maxlength="5000" placeholder="not set — the generated description is used"></textarea></label>
<label>Tags, comma separated<input id="pTags" placeholder="not set"></label>
<div class="row"><button type="button" class="secondary" id="pPreview">Preview with a sample clip</button></div><pre class="preview" id="pPreviewOut" aria-live="polite"></pre></fieldset>
<div class="row"><button type="submit" id="pSave">Save preset</button><button type="button" class="secondary" id="pCancel" hidden>Cancel edit</button><span id="pState" class="state" role="status" aria-live="polite"></span></div>
</form></section>
</main>'''

_SCRIPT = r'''
<script>
const csrf=()=>decodeURIComponent((document.cookie.match(/(?:^|; )tubeforge_csrf=([^;]+)/)||[])[1]||'');
function el(tag,text,cls){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e}
async function call(method,path,body){const r=await fetch(path,{method,headers:{'content-type':'application/json','x-csrf-token':csrf()},body:body===undefined?undefined:JSON.stringify(body)});const text=await r.text();let data={};try{data=text?JSON.parse(text):{}}catch(_){data={detail:text}}if(!r.ok){const d=data.detail;const error=new Error(typeof d==='string'?d:(d&&d.message)||'Request failed ('+r.status+')');error.status=r.status;throw error}return data}
const $=s=>document.querySelector(s);let editing=null,dirty=false,limit=900;
const form=$('#presetForm'),state=$('#pState');
const editorFields={caption_template:'#pTemplate',caption_language:'#pLanguage',caption_source_language:'#pSourceLanguage',framing:'#pFraming'};
function languageState(){const adapted=['romanized','english'].includes($('#pLanguage').value);$('#pSourceLanguage').disabled=!adapted;if(!adapted)$('#pSourceLanguage').value=''}
$('#pLanguage').onchange=languageState;
function describe(p){const d=p.defaults,bits=[];if('clip_count' in d)bits.push(d.clip_count+' clips');if('max_duration_seconds' in d)bits.push('up to '+d.max_duration_seconds+' s');if('captions_enabled' in d)bits.push('captions '+(d.captions_enabled?'on':'off'));if(d.guidance)bits.push('guidance set');for(const key of ['caption_template','caption_language','framing'])if(d[key])bits.push(key.replace(/_/g,' ')+': '+d[key]);if(p.copy.title||p.copy.description||(p.copy.tags||[]).length)bits.push('posting copy set');return bits.join(' · ')||'No choices saved'}
function say(text,cls){state.className='state'+(cls?' '+cls:'');state.textContent=text}
function fill(p){editing=p;$('#formTitle').textContent=p?'Edit “'+p.name+'” (v'+p.version+')':'New preset';$('#pName').value=p?p.name:'';const d=p?p.defaults:{},c=p?p.copy:{};
  $('#pCount').value='clip_count' in d?d.clip_count:'';$('#pLength').value='max_duration_seconds' in d?d.max_duration_seconds:'';$('#pCaptions').value='captions_enabled' in d?(d.captions_enabled?'on':'off'):'';$('#pGuidance').value=d.guidance||'';
  for(const [key,id] of Object.entries(editorFields))$(id).value=d[key]||'';languageState();
  $('#pTitle').value=c.title||'';$('#pDesc').value=c.description||'';$('#pTags').value=(c.tags||[]).join(', ');$('#pPreviewOut').textContent='';$('#pCancel').hidden=!p;dirty=false;say('')}
function gather(){const d={},c={};if($('#pCount').value!=='')d.clip_count=Number($('#pCount').value);if($('#pLength').value!=='')d.max_duration_seconds=Number($('#pLength').value);if($('#pCaptions').value)d.captions_enabled=$('#pCaptions').value==='on';if($('#pGuidance').value.trim())d.guidance=$('#pGuidance').value.trim();
  for(const [key,id] of Object.entries(editorFields))if($(id).value)d[key]=$(id).value;
  if($('#pTitle').value)c.title=$('#pTitle').value;if($('#pDesc').value)c.description=$('#pDesc').value;const tags=$('#pTags').value.split(',').map(t=>t.trim()).filter(Boolean);if(tags.length)c.tags=tags;return{defaults:d,copy:c}}
form.addEventListener('input',()=>{dirty=true});
$('#pCancel').onclick=()=>fill(null);
$('#pPreview').onclick=async()=>{const out=$('#pPreviewOut');out.textContent='Rendering…';try{const r=await call('POST','/api/clip-presets/copy-preview',{copy:gather().copy});out.textContent='Title: '+(r.title??'(generated)')+'\nDescription: '+(r.description??'(generated)')+'\nTags: '+((r.tags||[]).join(', ')||'(generated)')}catch(error){out.textContent=error.message}};
form.onsubmit=async event=>{event.preventDefault();const button=$('#pSave');button.disabled=true;say('Saving…');const body={name:$('#pName').value,...gather()};
  try{const saved=editing?await call('PATCH','/api/clip-presets/'+editing.id,{expected_version:editing.version,...body}):await call('POST','/api/clip-presets',body);fill(null);say('Saved “'+saved.name+'” as version '+saved.version+'.','good');await load(true)}
  catch(error){say(error.message,'bad');if(error.status===409&&editing){const stale=el('button','Reload the latest version','secondary');stale.type='button';stale.onclick=async()=>{const fresh=await call('GET','/api/clip-presets/'+editing.id);fill(fresh);say('Loaded version '+fresh.version+'. Your earlier edit was not saved.')};state.after(stale);setTimeout(()=>stale.remove(),30000)}}
  finally{button.disabled=false}};
async function act(path,body,message){try{say('Working…');await call('POST',path,body);say(message,'good');await load(true)}catch(error){say(error.message,'bad')}}
function card(p){const box=el('div','','job preset');box.append(el('h3',p.name+' · v'+p.version));if(p.archived)box.append(el('span','Archived','badge'));box.append(el('p',describe(p),'sub'));const row=el('div','','row');
  const edit=el('button','Edit','small secondary');edit.type='button';edit.disabled=p.archived;edit.onclick=()=>{if(dirty&&!confirm('Discard what you have typed?'))return;fill(p);form.scrollIntoView({block:'start'});$('#pName').focus()};
  const dup=el('button','Duplicate','small secondary');dup.type='button';dup.onclick=()=>act('/api/clip-presets/'+p.id+'/duplicate',undefined,'Duplicated “'+p.name+'”.');
  const arc=el('button','Archive','small secondary');arc.type='button';arc.disabled=p.archived;arc.onclick=()=>{if(confirm('Archive “'+p.name+'”? Jobs already started keep their choices.'))act('/api/clip-presets/'+p.id+'/archive',{expected_version:p.version},'Archived “'+p.name+'”.')};
  row.append(edit,dup,arc);box.append(row);return box}
async function load(force){try{const data=await call('GET','/api/clip-presets?include_archived='+($('#showArchived').checked?'true':'false'));limit=data.max_clip_seconds;$('#pLimit').textContent='Settings currently cap a clip at '+limit+' seconds.';$('#pLength').max=Math.min(900,limit);
    const signature=JSON.stringify(data.presets);const list=$('#presetList');if(force||list.dataset.signature!==signature){list.dataset.signature=signature;list.replaceChildren(...data.presets.map(card))}
    $('#listState').textContent=data.presets.length?'':'No presets yet. Save your usual choices below.'}catch(error){$('#listState').textContent='Could not load presets: '+error.message}}
$('#showArchived').onchange=()=>load(true);
load(true);setInterval(()=>load(false),10000);
''' + STUDIO_STATIC_MENU_SCRIPT + '''
</script>'''


def render_presets_html(username: str | None = None) -> str:
    head = ('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Clip presets — TubeForge</title>' + _PAGE_STYLE)
    return head + wrap_studio_page("clips", username, "Workspace / Clips / Presets", _MAIN) + _SCRIPT + "</html>"
