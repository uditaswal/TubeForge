"""Dashboard Settings page and API for the operator-editable runtime settings (see core/runtime_settings.py).

Authentication and CSRF come from the application middleware, like every other /api route.
"""
from typing import Any

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from tubeforge.api.studio_shell import STUDIO_STATIC_MENU_SCRIPT, wrap_studio_page
from tubeforge.core import runtime_settings as store_module
from tubeforge.providers.voice import google_tts as gtts

_MAIN_HTML = '''<main>
<div class="studio-page-head"><div><h1>Settings</h1><p class="sub">Values you can change without a restart. A change applies to the next job. Everything else stays in <code>config/*.yaml</code>.</p></div></div>
<p id="settingsStatus" class="sub" role="status" aria-live="polite">Loading settings…</p>
<section class="panel" id="releaseSettings"><h2>Publishing: how a video becomes public</h2><p class="sub">Videos always upload as unlisted first. With automatic release, reviewing each one inside its 24 hours is your responsibility. The choice applies to uploads made after you save it.</p><p id="releaseState" role="status" aria-live="polite">Loading…</p><div class="setting-row"><label>Release rule <select id="releaseMode"><option value="password">Only with my password</option><option value="auto_after_24h">Unlisted, then public after 24 hours</option></select></label><label id="releasePasswordLabel" hidden>Your password <input id="releasePassword" type="password" autocomplete="current-password"></label><button id="releaseSave" type="button" disabled>Save</button></div></section>
<section class="panel" id="vidiqSettings"><h2>vidIQ</h2><p class="sub">Research, writing and scoring only. The balance and briefs are saved local records; this page makes no vidIQ calls.</p><p id="vidiqState" role="status" aria-live="polite">Loading…</p><button type="button" id="vidiqToggle" disabled>Loading…</button><div id="vidiqBriefs"></div></section>
<div id="settingsGroups"></div>
<section class="panel" id="pipelinesPanel"><h2>Video pipelines (read-only)</h2><p class="sub">Every kind of video TubeForge makes, how a job picks it, and which stages it shares. A new look is added as a renderer that reuses the shared stages; it never copies them.</p><p id="pipelineStatus" class="sub" role="status" aria-live="polite">Loading…</p><div id="pipelineList"></div></section>
<section class="panel"><h2>Recent changes</h2><ul id="settingsAudit" class="audit"></ul></section>
<section class="panel"><h2>Everything else (read-only)</h2><p class="sub">Every other value from <code>config/production.yaml</code>, and the environment variables that change how runs behave. They are listed so nothing is hidden. Changing one means editing the file (or the process environment) and restarting; some are locked on purpose.</p><div id="referenceGroups"><p class="sub">Loading…</p></div></section>
<section class="panel"><h2>Not editable here</h2><p class="sub">The two-attempt limit per source packet is part of the safety contract and is not a setting: a rejected script is retried automatically using the remaining attempt, and a revised brief or new sources starts a fresh packet.</p></section>
<section class="panel" id="googleVoice"><style>#googleVoice .setting-row{flex-wrap:wrap;gap:.6rem}#googleVoice label{display:flex;flex-direction:column;gap:.25rem;min-width:0;flex:1 1 11rem}#googleVoice input[type=text],#googleVoice input[type=number]{width:100%;max-width:100%;box-sizing:border-box}#googleVoice audio{width:100%;margin-top:.5rem}</style><h2>Voice: Google (preview)</h2>
<p class="sub">Optional and paid. Kahani Shorts use the free Kokoro voice unless you turn on "Use the Google voice" above. Choose a voice, then play one short sample.</p>
<p id="googleStatus" class="sub" role="status" aria-live="polite">Loading…</p>
<div class="setting"><div class="setting-row"><label>Language <input id="gLang" type="text" maxlength="12" aria-label="Language code" placeholder="hi-IN"></label><label>Model <input id="gModel" type="text" maxlength="80" aria-label="Model name"></label><label>Voice <input id="gVoice" type="text" maxlength="80" list="gVoices" aria-label="Voice name" placeholder="pick one or type a name"></label></div>
<div class="setting-row"><label>Speaking style <input id="gPrompt" type="text" maxlength="300" aria-label="Speaking style"></label><label>Speed <input id="gRate" type="number" min="0.5" max="2" step="0.05" aria-label="Speaking rate"></label></div>
<p class="sub">Audition these first (a starting list, not a ranking): __GOOGLE_AUDITION__. Gender is shown only where Google's documentation gives it; nothing says how a voice sounds in Hindi, so play a sample. A single generation or batch short can pick its own voice (Studio: Voice source, Google voice; batch plans: <code>voice_source:</code>, <code>google_voice:</code>). While Speaking style is left at the default "warm, welcoming tone", Kahani stories use this storyteller direction instead: <em>__GOOGLE_STORYTELLER__</em> Write your own to override it.</p><datalist id="gVoices">__GOOGLE_VOICE_LIST__</datalist><div class="setting-row"><button type="button" id="gSave">Save voice</button><button type="button" id="gPlay" class="secondary">Play sample</button><button type="button" id="gCheck" class="secondary">Check key (free)</button><span id="gUsage" class="default"></span></div>
<div id="gState" class="state" role="status" aria-live="polite"></div><audio id="gAudio" controls hidden></audio></div></section>
</main>'''


_PAGE_HEAD = ('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Settings — TubeForge</title>'
              + '\n')

_SCRIPT = r'''
<script>
const groupsEl=document.querySelector('#settingsGroups'),statusEl=document.querySelector('#settingsStatus'),auditEl=document.querySelector('#settingsAudit');
const csrf=()=>decodeURIComponent((document.cookie.match(/(?:^|; )tubeforge_csrf=([^;]+)/)||[])[1]||'');
function el(tag,text,cls){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e}
const shown=v=>typeof v==='boolean'?(v?'on':'off'):String(v);
async function call(method,path,body){const r=await fetch(path,{method,headers:{'content-type':'application/json','x-csrf-token':csrf()},body:body===undefined?undefined:JSON.stringify(body)});const data=await r.json().catch(()=>({}));if(!r.ok)throw Error(typeof data.detail==='string'?data.detail:'Request failed ('+r.status+')');return data}
function renderAudit(list){auditEl.replaceChildren();if(!list.length){auditEl.append(el('li','No changes yet.'));return}for(const a of list)auditEl.append(el('li',`${a.at.replace('T',' ').replace('+00:00',' UTC')} · ${a.by} · ${a.key}: ${shown(a.old)} → ${shown(a.new)}`))}
function row(s){
  const box=el('div',undefined,'setting');box.dataset.key=s.key;
  const head=el('div',undefined,'setting-head');head.append(el('strong',s.label));
  const badge=el('span',s.overridden?'Changed from default':'Default','badge '+(s.overridden?'pending':'ready'));head.append(badge);
  const state=el('div','','state');state.setAttribute('role','status');state.setAttribute('aria-live','polite');
  let input;const row=el('div',undefined,'setting-row');
  if(s.kind==='bool'){const label=el('label',undefined,'checkbox');input=el('input');input.type='checkbox';input.checked=!!s.value;label.append(input,document.createTextNode(' On'));row.append(label)}
  else if(s.kind==='text'){input=el('input');input.type='text';input.value=s.value;input.maxLength=s.maximum;input.setAttribute('aria-label',s.label);row.append(input)}
  else{input=el('input');input.type='number';input.value=s.value;input.min=s.minimum;input.max=s.maximum;input.step=1;input.setAttribute('aria-label',s.label);row.append(input)}
  const save=el('button','Save');save.type='button';const reset=el('button','Reset to default','secondary');reset.type='button';reset.disabled=!s.overridden;
  row.append(save,reset,el('span',`Default ${shown(s.default)}`+(s.kind==='int'?` · allowed ${s.minimum} to ${s.maximum}`:s.kind==='text'?` · up to ${s.maximum} characters`:''),'default'));
  const busy=on=>{save.disabled=on;reset.disabled=on||!s.overridden;input.disabled=on};
  const finish=(next,message)=>{Object.assign(s,next);badge.textContent=s.overridden?'Changed from default':'Default';badge.className='badge '+(s.overridden?'pending':'ready');if(s.kind==='bool')input.checked=!!s.value;else input.value=s.value;state.className='state good';state.textContent=message;reset.disabled=!s.overridden;loadAudit()};
  save.onclick=async()=>{busy(true);state.className='state';state.textContent='Saving…';try{const value=s.kind==='bool'?input.checked:s.kind==='text'?input.value:Number(input.value);if(s.kind==='int'&&!Number.isInteger(value))throw Error('Enter a whole number');finish(await call('PUT','/api/runtime-settings/'+encodeURIComponent(s.key),{value}),'Saved. Applies to the next job.')}catch(e){state.className='state bad';state.textContent=e.message}finally{busy(false)}};
  reset.onclick=async()=>{busy(true);state.className='state';state.textContent='Resetting…';try{finish(await call('DELETE','/api/runtime-settings/'+encodeURIComponent(s.key)),'Back to the default.')}catch(e){state.className='state bad';state.textContent=e.message}finally{busy(false)}};
  box.append(head,el('p',s.help,'help'),row,state);return box}
async function loadAudit(){try{renderAudit((await call('GET','/api/runtime-settings')).audit)}catch(_){}}
async function load(){try{const data=await call('GET','/api/runtime-settings');groupsEl.replaceChildren();const groups={};for(const s of data.settings)(groups[s.group]=groups[s.group]||[]).push(s);for(const [name,list] of Object.entries(groups)){const panel=el('section',undefined,'panel');panel.append(el('h2',name));for(const s of list)panel.append(row(s));groupsEl.append(panel)}renderAudit(data.audit);statusEl.textContent='Changes are saved to data/config/runtime-settings.json and shared by the web server and the worker.'}catch(e){statusEl.textContent='Could not load settings: '+e.message+'. Reload the page to retry.'}}
async function loadReference(){const holder=document.querySelector('#referenceGroups');try{const data=await call('GET','/api/runtime-settings/reference');holder.replaceChildren();
  for(const group of data.groups){const box=document.createElement('details');box.className='ref';const sum=document.createElement('summary');sum.textContent=group.name+' ('+group.rows.length+')';box.append(sum);
    const table=document.createElement('table');table.className='ref-table';for(const row of group.rows){const tr=document.createElement('tr');if(row.editable_here)tr.className='here';else if(row.locked)tr.className='locked';
      const k=document.createElement('td');k.textContent=row.key;const v=document.createElement('td');v.textContent=String(row.value);const h=document.createElement('td');h.textContent=row.how;if(row.setting_key){const go=document.createElement('button');go.type='button';go.className='secondary';go.textContent='Change it';go.onclick=()=>{const t=document.querySelector('.setting[data-key="'+row.setting_key+'"]');if(t){t.scrollIntoView({block:'center'});const i=t.querySelector('input');if(i)i.focus()}};h.append(' ',go)}tr.append(k,v,h);table.append(tr)}box.append(table);holder.append(box)}
  const env=document.createElement('details');env.className='ref';const s2=document.createElement('summary');s2.textContent='Environment variables ('+data.environment.length+')';env.append(s2);
  const t2=document.createElement('table');t2.className='ref-table';for(const row of data.environment){const tr=document.createElement('tr');const a=document.createElement('td');a.textContent=row.names;const b=document.createElement('td');b.textContent=row.process;const c=document.createElement('td');c.textContent=row.effect+(row.restart?' (needs a restart)':'');tr.append(a,b,c);t2.append(tr)}env.append(t2);holder.append(env)}catch(error){holder.textContent='Could not load the reference: '+error.message}}

async function loadGoogleVoice(){
  const st=document.querySelector('#googleStatus'),state=document.querySelector('#gState'),audio=document.querySelector('#gAudio'),play=document.querySelector('#gPlay'),save=document.querySelector('#gSave'),check=document.querySelector('#gCheck');
  const f={lang:document.querySelector('#gLang'),model:document.querySelector('#gModel'),voice:document.querySelector('#gVoice'),prompt:document.querySelector('#gPrompt'),rate:document.querySelector('#gRate')};
  let info;
  const show=(i)=>{info=i;f.lang.value=i.config.language_code;f.model.value=i.config.model_name;f.voice.value=i.config.voice_name;f.prompt.value=i.config.prompt;f.rate.value=i.config.speaking_rate;
    st.textContent=(i.key==='set'?'Key set. ':'Key not set: add GOOGLE_TTS_API_KEY to .env and restart. ')+(i.enabled?'Kahani Shorts use this voice.':'Kahani Shorts use Kokoro (the Google voice is off).');
    document.querySelector('#gUsage').textContent=`${i.usage.month_characters.toLocaleString()} of ${i.usage.monthly_cap.toLocaleString()} characters used this month`;play.disabled=i.key!=='set';check.disabled=i.key!=='set'};
  const body=()=>({language_code:f.lang.value.trim(),model_name:f.model.value.trim(),voice_name:f.voice.value.trim(),prompt:f.prompt.value.trim(),speaking_rate:Number(f.rate.value)});
  try{show(await call('GET','/api/google-tts'))}catch(e){st.textContent='Could not load the Google voice settings: '+e.message;return}
  save.onclick=async()=>{save.disabled=true;state.className='state';state.textContent='Saving…';try{show(await call('PUT','/api/google-tts/config',body()));state.className='state ok';state.textContent='Voice saved. It applies to the next Short.'}catch(e){state.className='state bad';state.textContent=e.message}finally{save.disabled=false}};
  check.onclick=async()=>{check.disabled=true;state.className='state';state.textContent='Asking Google whether the key works (no characters are billed)…';
    try{const r=await call('POST','/api/google-tts/check',{language_code:f.lang.value.trim()||'hi-IN'});state.className='state ok';state.textContent=`The key works. Google lists ${r.voices} voices for ${r.language}${r.sample.length?' (for example '+r.sample.join(', ')+')':''}. Nothing was billed.`}
    catch(e){state.className='state bad';state.textContent=e.message}finally{check.disabled=!info||info.key!=='set'}};
  play.onclick=async()=>{play.disabled=true;state.className='state';state.textContent='Asking Google for one short sample…';
    try{const saved=await call('PUT','/api/google-tts/config',body());show(saved);
      const r=await fetch('/api/google-tts/preview',{method:'POST',headers:{'content-type':'application/json','x-csrf-token':csrf()},body:'{}'});
      if(!r.ok){const d=await r.json().catch(()=>({}));throw Error(typeof d.detail==='string'?d.detail:'The sample failed.')}
      const blob=await r.blob();audio.src=URL.createObjectURL(blob);audio.hidden=false;audio.play().catch(()=>{});
      state.className='state ok';state.textContent=r.headers.get('x-google-cached')==='1'?'Played from the saved sample (nothing was sent to Google).':`Sample ready. ${r.headers.get('x-google-characters')} characters were sent to Google.`;
      show(await call('GET','/api/google-tts'))}catch(e){state.className='state bad';state.textContent=e.message}finally{play.disabled=info&&info.key!=='set'}};
}
async function loadPipelines(){const holder=document.querySelector('#pipelineList'),status=document.querySelector('#pipelineStatus');
  try{const data=await call('GET','/api/pipelines');holder.replaceChildren();
    const tone={production:'ready',implemented:'pending','script only':'pending','cli only':'pending',retired:'failed'};
    for(const p of data.pipelines){const box=el('details',undefined,'ref');box.dataset.pipeline=p.key;const sum=el('summary');sum.append(document.createTextNode(p.label+' · '+p.aspect+' '),el('span',p.status,'badge '+(tone[p.status]||'pending')));box.append(sum);
      const table=el('table',undefined,'ref-table');const add=(k,v)=>{const tr=el('tr');tr.append(el('td',k),el('td',v));table.append(tr)};
      add('Kind',p.kind+' · languages '+p.languages.join(', '));add('How a job picks it',p.selected_by);add('New jobs',p.selectable?'can choose it':'cannot choose it');add('Batch or series profile',p.batch_profile?'profile: '+p.batch_profile:'not available in Batch plans');
      add('Entry',p.entry);add('Renderer',p.renderer);add('Shared stages',p.shared_stages.join(', ')||'none');add('Own stages',p.own_stages.join(', ')||'none');
      box.append(table);if(p.notes)box.append(el('p',p.notes,'help'));holder.append(box)}
    const shared=Object.entries(data.shared_stages).map(([stage,keys])=>stage+': '+keys.length).join(' · ');
    status.textContent=data.pipelines.length+' pipelines. Shared stages used by: '+shared+'.'}
  catch(e){status.textContent='Could not load the pipeline list: '+e.message}}
async function loadReleaseMode(){
  const state=document.querySelector('#releaseState'),mode=document.querySelector('#releaseMode'),save=document.querySelector('#releaseSave'),password=document.querySelector('#releasePassword'),label=document.querySelector('#releasePasswordLabel');
  let current;
  const show=data=>{current=data.mode;mode.value=data.mode;password.value='';label.hidden=true;save.disabled=true;
    state.textContent=data.mode==='auto_after_24h'?'Automatic release is ON since '+new Date(data.since).toLocaleString()+'. New uploads go public after 24 hours.':'Password needed for every public release.'};
  mode.onchange=()=>{label.hidden=!(mode.value==='auto_after_24h'&&current!=='auto_after_24h');save.disabled=mode.value===current};
  save.onclick=async()=>{save.disabled=true;state.textContent='Saving…';try{show(await call('POST','/api/settings/release-mode',{mode:mode.value,password:password.value}))}catch(e){state.textContent='Not changed: '+e.message;save.disabled=false}};
  try{show(await call('GET','/api/settings/release-mode'))}catch(e){state.textContent='Could not load the release rule: '+e.message}
}
loadReleaseMode();
async function loadVidiq(){
  const state=document.querySelector('#vidiqState'),toggle=document.querySelector('#vidiqToggle'),briefs=document.querySelector('#vidiqBriefs');
  toggle.disabled=true;
  try{
    const data=await call('GET','/api/settings/vidiq');
    state.textContent=(data.enabled?'On.':'Off. No vidIQ calls until enabled.')+(data.balance?' Last recorded balance: '+data.balance.credits+' credits ('+data.balance.date+').':' No balance recorded.');
    toggle.textContent=data.enabled?'Disable vidIQ':'Enable vidIQ';toggle.disabled=false;
    toggle.onclick=async()=>{toggle.disabled=true;state.textContent='Saving…';try{await call('POST','/api/publishing/control/vidiq',{enabled:!data.enabled});await loadVidiq()}catch(e){state.textContent='Not changed: '+e.message;toggle.disabled=false}};
    briefs.replaceChildren(...data.briefs.map(b=>{const details=el('details'),pre=el('pre',b.text);pre.dataset.document='';pre.dataset.documentName=b.name+'-brief';details.append(el('summary','Brief: '+b.name),pre);return details}));
    if(!data.briefs.length)briefs.append(el('p','No saved brief yet.','sub'));
  }catch(e){state.textContent='Could not load vidIQ settings: '+e.message;toggle.textContent='Unavailable';}
}
loadVidiq();
loadGoogleVoice();
loadReference();
loadPipelines();
load();
''' + STUDIO_STATIC_MENU_SCRIPT + '''
</script>'''


# Values that must never be changed from a web page, with the reason shown next to them.
_LOCKED = (
    ("invocation_limit", "The two-attempt allowance per request is part of the safety contract."),
    ("reservation_seconds", "Tied to the two-attempt allowance; changing it could double-spend a request."),
    ("auth.", "Login security: change it in the file and restart."),
    ("app.port", "The address the dashboard listens on; change it in the file and restart."),
    ("database.", "Database connection; change it in the file and restart."),
    ("socket_path", "Where the host runner listens; a wrong value cuts the worker off from it."),
    ("socket_timeout_seconds", "Must stay below the runner's own time limit; change it in the file and restart."),
    ("width", "Render geometry: quality checks assume it."), ("height", "Render geometry: quality checks assume it."),
    ("sample_rate", "Audio format the quality checks assume."), ("crf", "Encoder quality used by the quality checks."),
    ("fps", "Frame rate the quality checks assume."), ("caption_", "Caption layout tuned for the render size."),
)
# Where a file value has an equivalent on this page.
_ON_PAGE = {
    "pipeline.claude.max_prompt_chars": "prompt.max_chars_claude", "worker.max_attempts": "worker.max_attempts",
    "worker.retry_base_seconds": "worker.retry_base_seconds", "worker.retry_max_seconds": "worker.retry_max_seconds",
    "pipeline.source_clips.max_clip_seconds": "clips.max_clip_seconds", "pipeline.source_clips.engaging_only": "clips.engaging_only",
    "pipeline.source_clips.timeout_seconds": "clips.inspect_timeout_seconds",
    "pipeline.source_clips.max_source_duration_seconds": "clips.max_source_minutes",
    "pipeline.source_clips.max_download_bytes": "clips.max_download_gb",
}
_SECRET_WORDS = ("key", "token", "secret", "password", "encryption", "cookie")
# Environment variables that change how runs behave. Values are never shown: they live in the process that reads them.
_ENVIRONMENT = (
    ("HYPERFRAMES_BROWSER_PATH", "worker", "Existing Chrome/Chromium executable for local capture. Set this when the container user cannot use HyperFrames managed browser cache. Restart the worker after a change.", True),
    ("TUBEFORGE_CONFIG", "web, worker", "Which config file to load.", True),
    ("TUBEFORGE_WORKER_MODES", "worker", "all, clips or shorts: which kind of job this worker takes (scripts/stackctl.sh sets it).", True),
    ("TUBEFORGE_RUNTIME_SETTINGS", "web, worker, runner", "Where this page's values are stored.", True),
    ("TUBEFORGE_LIVE_ROOT", "web, recorder", "Where live recordings and capture staging are kept (default data/live). Web and recorder must see the same folder; restart after a change.", True),
    ("TUBEFORGE_LIVE_TICK_SECONDS", "recorder", "How often the recorder checks its recordings (default 2).", True),
    ("TUBEFORGE_CLIP_UPLOAD_ROOT", "web, worker", "Where uploaded recordings are stored (default data/clip-uploads). Web and worker must see the same folder; restart after a change.", True),
    ("TUBEFORGE_CLIP_EXPORT_ROOT", "web", "Where clip ZIPs are built before download (default: clip-exports inside TMPDIR, the data-disk scratch folder). Restart after a change.", True),
    ("TUBEFORGE_TWITCH_CHAT_TOKEN", "recorder", "A Twitch user access token with the chat:read scope, so the recorder can read a channel's chat for crowd-spike moments. Never shown or stored by TubeForge; unset means chat is not read.", True),
    ("TUBEFORGE_TWITCH_CHAT_LOGIN", "recorder", "The lowercase Twitch login the chat token belongs to.", True),
    ("TUBEFORGE_CLAUDE_MAX_CALLS_PER_DAY", "Claude runner", "Shared daily call limit across scripts and clips (default 40).", True),
    ("TUBEFORGE_CLAUDE_MAX_USD_PER_DAY", "Claude runner", "Shared daily spend limit (default $8).", True),
    ("TUBEFORGE_CLAUDE_MAX_USD_PER_CALL", "Claude runner", "Spend limit for a single call (default $1.50).", True),
    ("TUBEFORGE_CLAUDE_CLIP_CALLS_PER_DAY", "Claude runner", "Default for the clip allowance; the value on this page overrides it.", True),
    ("TUBEFORGE_CLAUDE_CLIP_MODEL", "Claude runner", "Which Claude model answers clip requests.", True),
    ("TUBEFORGE_CLAUDE_MAX_PROMPT_CHARS", "Claude runner", "The runner's own prompt ceiling; the script prompt setting above is clamped to it.", True),
    ("TUBEFORGE_CLAUDE_BIN / TUBEFORGE_CLAUDE_SOCKET / TUBEFORGE_CLAUDE_LEDGER", "Claude runner", "Where the Claude program, its socket and its spend ledger are.", True),
    ("YOUTUBE_DOWNLOAD_PROVIDER / YOUTUBE_PROXY_URL / YOUTUBE_PROXY_TIMEOUT_SECONDS", "worker", "How videos are downloaded; a proxy is optional.", True),
    ("YOUTUBE_DIRECT_SECTIONS / YOUTUBE_SECTION_PADDING_SECONDS", "worker", "Download only the needed sections of a video (needs a JavaScript runtime for yt-dlp).", True),
    ("WHISPER_MODEL / WHISPER_COMPUTE_TYPE / TRANSCRIPTION_LANGUAGE", "worker", "Which speech model transcribes, how precisely, and the language.", True),
    ("TEMP_DIR / TUBEFORGE_CLIPS_LOCK_DIR", "worker", "Scratch folders. Keep them on the data disk: /tmp here is a 1.9 GB memory disk.", True),
    ("TUBEFORGE_LOG_LEVEL / TUBEFORGE_LOG_MAX_MB / TUBEFORGE_LOG_RETENTION_DAYS", "all", "How much is logged and for how long.", True),
    ("GOOGLE_TTS_API_KEY", "web, worker", "Key for the optional Google voice. Never shown or stored by TubeForge; the page only says set or not set. API key only, no OAuth.", True),
    ("TUBEFORGE_GOOGLE_TTS_ROOT / TUBEFORGE_GOOGLE_TTS_CONFIG", "web, worker", "Where Google voice audio is cached and counted (default data/cache/google_tts) and where the chosen voice is saved (default data/config/google-tts.json).", True),
    ("TUBEFORGE_PIXABAY_API_KEY, YOUTUBE_DATA_API_KEY, PEXELS_API_KEY, TUBEFORGE_ACCOUNT_ENCRYPTION_KEY", "various", "Secrets: never shown or editable here.", True),
)


def _leaves(value, path=""):
    if isinstance(value, dict):
        for key, item in value.items():
            yield from _leaves(item, f"{path}.{key}" if path else str(key))
    elif isinstance(value, (str, int, float, bool)) or value is None:
        yield path, value


def configuration_reference(settings, store) -> dict:
    """Every other file value, read-only, with how to change it; plus the environment variables that matter."""
    rows = []
    for path, value in _leaves(settings.model_dump(mode="json")):
        if ".presets." in path or path.startswith("pipeline.video_generation.presets"):
            continue
        lowered = path.lower()
        if any(word in lowered for word in _SECRET_WORDS):
            value = "set" if value else "not set"
        locked = next((reason for needle, reason in _LOCKED if needle in lowered), None)
        page_key = _ON_PAGE.get(path)
        if page_key:
            how = "Editable on this page without a restart: " + (store_module.BY_KEY[page_key].label if page_key in store_module.BY_KEY else page_key)
        elif locked:
            how = "Not editable from here. " + locked
        else:
            how = "Edit config/production.yaml and restart the worker (and the web server if it is a web value)."
        rows.append({"key": path, "value": value, "how": how, "editable_here": bool(page_key), "setting_key": page_key, "locked": bool(locked and not page_key)})
    groups: dict[str, list] = {}
    for row in rows:
        parts = row["key"].split(".")
        groups.setdefault(".".join(parts[:2]) if parts[0] == "pipeline" and len(parts) > 2 else parts[0], []).append(row)
    return {
        "groups": [{"name": name, "rows": items} for name, items in sorted(groups.items())],
        "environment": [{"names": names, "process": process, "effect": effect, "restart": restart} for names, process, effect, restart in _ENVIRONMENT],
    }


class GoogleCheckBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    language_code: str = Field(default="hi-IN", pattern=r"^[a-z]{2,3}-[A-Z]{2}$")


class GoogleVoiceBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    language_code: str
    model_name: str
    voice_name: str
    prompt: str
    speaking_rate: float


class SettingValue(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: Any


def _with_google_voices(html: str) -> str:
    """Fill the Google voice picker from the one voice list (``google_tts.GEMINI_VOICES``)."""
    first = ", ".join(gtts.AUDITION_FIRST)
    options = "".join(f'<option value="{name}">{name}{f" ({gender})" if gender else ""}</option>' for name, gender in gtts.GEMINI_VOICES)
    return html.replace("__GOOGLE_AUDITION__", first).replace("__GOOGLE_VOICE_LIST__", options).replace("__GOOGLE_STORYTELLER__", gtts.STORYTELLER_PROMPT)


def render_settings_html(username: str | None = None) -> str:
    return _PAGE_HEAD + wrap_studio_page("settings", username, "Workspace / Settings", _with_google_voices(_MAIN_HTML)) + _SCRIPT + "</html>"


def register_settings_routes(app, runtime):
    def actor(request: Request) -> str:
        session = runtime.auth.session(request.cookies.get("tubeforge_session"))
        return (runtime.auth.username_for(session.user_id) if session else None) or "operator"

    @app.get("/api/runtime-settings", tags=["settings"])
    def list_settings():
        store = store_module.shared()
        return {"settings": store.snapshot(app.state.settings), "audit": store.audit(20), "path": str(store.path)}

    @app.get("/api/pipelines", tags=["settings"])
    def video_pipelines():
        from tubeforge.pipeline import registry
        return registry.summary()

    @app.get("/api/runtime-settings/reference", tags=["settings"])
    def settings_reference():
        return configuration_reference(app.state.settings, store_module.shared())

    @app.put("/api/runtime-settings/{key}", tags=["settings"])
    def put_setting(key: str, body: SettingValue, request: Request):
        try:
            return store_module.shared().update(key, body.value, actor(request), app.state.settings)
        except store_module.SettingError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

    @app.delete("/api/runtime-settings/{key}", tags=["settings"])
    def reset_setting(key: str, request: Request):
        try:
            return store_module.shared().reset(key, actor(request), app.state.settings)
        except store_module.SettingError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

    def google_client():
        return gtts.GoogleTtsClient(gtts.default_root())

    def google_status():
        client = google_client()
        return {"key": "set" if client.key_is_set else "not set", "enabled": gtts.google_enabled(), "config": gtts.asdict(gtts.ConfigStore(gtts.default_config_path()).load()),
                "usage": client.usage(), "terms": gtts.TERMS_URL, "pricing": gtts.PRICING_URL, "sample": gtts.PREVIEW_TEXT}

    @app.get("/api/google-tts", tags=["settings"])
    def google_tts_status():
        return google_status()

    @app.put("/api/google-tts/config", tags=["settings"])
    def google_tts_config(body: GoogleVoiceBody, request: Request):
        try:
            gtts.ConfigStore(gtts.default_config_path()).save(gtts.VoiceConfig(**body.model_dump()), actor(request))
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        return google_status()

    @app.get("/api/google-tts/voices", tags=["settings"])
    def google_tts_voices():
        """The Gemini voices a video can choose from (no key needed)."""
        return gtts.voice_options()

    @app.post("/api/google-tts/check", tags=["settings"])
    def google_tts_check(body: GoogleCheckBody):
        """Does the key work? Lists the voices Google reports for a language: nothing is synthesized, billed or counted."""
        try:
            return google_client().check(body.language_code)
        except gtts.GoogleTtsKeyMissing as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        except gtts.GoogleTtsError as error:
            raise HTTPException(status_code=502, detail=str(error)) from error

    @app.post("/api/google-tts/preview", tags=["settings"])
    def google_tts_preview():
        """One short sample with the saved voice. Cached samples are free; a new one is billed and counted."""
        config = gtts.ConfigStore(gtts.default_config_path()).load()
        try:
            result = google_client().synthesize(gtts.PREVIEW_TEXT, config)
        except gtts.GoogleTtsKeyMissing as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        except gtts.GoogleTtsCapExceeded as error:
            raise HTTPException(status_code=429, detail=str(error)) from error
        except gtts.GoogleTtsError as error:
            raise HTTPException(status_code=502, detail=str(error)) from error
        return Response(content=result.wav, media_type="audio/wav", headers={"X-Google-Cached": "1" if result.cached else "0",
                        "X-Google-Characters": str(result.characters), "Cache-Control": "no-store"})

    @app.get("/settings", response_class=HTMLResponse, include_in_schema=False)
    def settings_page(request: Request):
        session = runtime.auth.session(request.cookies.get("tubeforge_session"))
        return render_settings_html(runtime.auth.username_for(session.user_id) if session else None)
