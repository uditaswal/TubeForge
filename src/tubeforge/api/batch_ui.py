"""Batch intake surface; shares Studio tokens and operator authentication."""
from tubeforge.api.series_delivery_ui import SERIES_DELIVERY_HTML, SERIES_DELIVERY_SCRIPT
from tubeforge.api.story_profiles_ui import PROFILE_HTML, PROFILE_SCRIPT
from tubeforge.api.batch_editor_ui import EDITOR_HTML, EDITOR_SCRIPT
from tubeforge.api.script_tools_ui import SCRIPT_TOOLS_SCRIPT
from tubeforge.api.batch_generate_ui import ADD_HTML, PLAN_LIST_HTML, QUEUE_HTML, SCHEDULE_HTML, STUDIO_SCRIPT, STUDIO_STYLE
from tubeforge.api.style_preset_ui import STYLE_PICKER_SCRIPT
from tubeforge.api.studio_shell import STUDIO_STATIC_MENU_SCRIPT, wrap_studio_page

_MAIN_HTML = '''<main>
<div class="studio-page-head"><div><h1>Batch plans</h1><p class="sub">See what is queued, add videos, and set release times. Publish dates are metadata only.</p></div><a href="/batch/review" class="button-link">Day review queue</a></div>
<section class="panel">
<h2>Import a plan</h2>
<p class="sub">One markdown file, one short per heading. Re-importing skips identical IDs and reports conflicts.</p>
<form id="batchForm">
<div id="dropZone" class="planbox" aria-label="Markdown plan: paste it here or drop a file onto this box">
<textarea id="batchText" data-document data-document-name="batch-plan" required spellcheck="false" aria-label="Markdown plan" placeholder="Paste your plan here, or drop a .md file onto this box.&#10;&#10;## My short&#10;```yaml&#10;title: Why caching is hard&#10;concept: Explain cache invalidation with one real outage&#10;```&#10;&#10;Small mistakes (a missing id, a wrong length, an unknown field) are fixed for you and listed below."></textarea>
<div class="planbar"><button type="button" id="chooseFile" class="small secondary">Choose a file…</button><input id="batchFile" type="file" hidden accept=".md,.markdown,text/markdown,text/plain">
<label class="inline" for="batchPlan">Plan ID <input id="batchPlan" value="default" pattern="[a-z0-9\\-]{1,80}" required></label>
<label class="inline" for="scriptMode">Scripts <select id="scriptMode"><option value="">As set in each short</option><option value="assist">Assist: the writer fits and checks my script</option><option value="exact">Exact: use my script word for word</option></select></label>
<label class="inline" for="videoProfile">Video profile <select id="videoProfile"><option value="">As set in each short</option><option value="standard">Standard</option><option value="kahani">Kahani</option></select></label>
<label class="inline" for="kahaniVoice">Kahani voice <select id="kahaniVoice"><option value="">As set in each short (default hf_beta)</option><option value="hf_alpha">hf_alpha</option><option value="hf_beta">hf_beta</option><option value="hm_omega">hm_omega</option><option value="hm_psi">hm_psi</option></select></label></div>
</div>
<div id="importStyle"></div>
<ol id="importErrors" class="import-errors" role="alert" hidden></ol>
<p id="addBanner" class="q-note add-banner" data-tone="info" role="status" hidden></p>
<details id="importNotes" class="import-notes autofix" hidden><summary id="importNotesSummary"></summary><ul id="importNotesList"></ul></details>
<div id="importPreview" class="q-wrap"></div>
<p id="scriptFit" class="sub" role="status" aria-live="polite"></p>
<div class="actions"><button id="validate" type="submit">Validate and preview</button><button id="commit" type="button" class="secondary" aria-describedby="commitHint" disabled>Commit import</button></div>
<p id="commitHint" class="sub">Commit import unlocks after Validate and preview passes with no errors, and locks again if you edit the plan.</p>
</form>
</section>
<section class="panel">
<h2>Overnight production</h2>
<fieldset>
<label class="checkbox"><input id="autoEnabled" type="checkbox"> Produce automatically</label>
<div class="field-grid">
<div><label for="autoTime">Local start</label><input id="autoTime" type="time" value="22:00"></div>
<div><label for="autoZone">Time zone</label><input id="autoZone" value="Asia/Kolkata"></div>
<div><label for="autoOffset">Target day offset</label><input id="autoOffset" type="number" min="0" max="7" value="1"></div>
</div>
<label class="checkbox"><input id="autoCatchUp" type="checkbox"> Resume missed production days after downtime</label>
<p class="sub">When enabled, resume the oldest saved production date one scheduler cycle at a time. When off, skipped dates appear in the last submission report. This never catches up publication or approves videos.</p>
<div class="actions"><button id="saveAutomation" type="button">Save automatic production</button></div>
<p id="automationState" class="sub" role="status" aria-live="polite">Loading production settings…</p>
<label class="checkbox"><input id="batchHold" type="checkbox"> Hold all batch production</label>
<div class="actions"><button id="saveHold" type="button" class="secondary">Save hold</button></div>
<p id="holdState" class="sub" role="status" aria-live="polite"></p>
</fieldset>
</section>
<section class="panel">
<h2>Shorts</h2><p id="cadenceWarnings" class="sub" role="status" aria-live="polite"></p>
<div class="day-row"><div><label for="day">Day (publish metadata)</label><input id="day" type="date"></div><button id="produce" type="button">Produce selected shorts</button></div>
<details id="safetyBox" class="safety-box"><summary id="safetySummary">Checking cadence and repetition…</summary><ul id="safetyWarnings" class="safety-warnings" aria-label="Cadence and repetition warnings"></ul></details>
<p id="progress" class="sub" role="status"></p><p id="result" class="sub" role="status" aria-live="polite"></p>
<div id="rows" class="day-groups" aria-live="off"></div>
</section>
</main>'''


_PAGE_HEAD = ('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Batch plans — TubeForge</title>'
              + '\n')


def render_batch_html(username: str | None = None) -> str:
    return (
        _PAGE_HEAD
        + wrap_studio_page('batch', username, 'Workspace / Batch plans', _MAIN_HTML.replace('<section class="panel">', QUEUE_HTML + PROFILE_HTML + '<section class="panel">', 1).replace('<section class="panel">\n<h2>Overnight production</h2>', ADD_HTML + SCHEDULE_HTML + PLAN_LIST_HTML + '<section class="panel">\n<h2>Overnight production</h2>', 1).replace('</main>', '<section class="panel"><h2>Music and voices</h2><a href="/#media">Open existing music library and voice previews</a></section>' + SERIES_DELIVERY_HTML + EDITOR_HTML + '</main>'))
        + STYLE_PICKER_SCRIPT
        + STUDIO_STYLE
        + EDITOR_SCRIPT
        + PROFILE_SCRIPT
        + SERIES_DELIVERY_SCRIPT
        + STUDIO_SCRIPT
        + '''
<script>
const form=document.querySelector('#batchForm'),input=document.querySelector('#batchText'),file=document.querySelector('#batchFile'),commit=document.querySelector('#commit'),result=document.querySelector('#result'),rows=document.querySelector('#rows');
let validated=null,busy=false;
const fingerprint=()=>JSON.stringify([input.value,document.querySelector('#batchPlan').value,document.querySelector('#scriptMode').value,document.querySelector('#videoProfile').value,document.querySelector('#kahaniVoice').value,stylePicker.value,document.querySelector('#storyProfile').value,document.querySelector('#storyStartDate').value]);
const planURL=()=>'/api/batch-plans?plan_id='+encodeURIComponent(document.querySelector('#batchPlan').value||'default')+(document.querySelector('#day').value?'&day='+encodeURIComponent(document.querySelector('#day').value):'');
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const stateBadgeClass=status=>/fail|cancel/i.test(status)?'failed':/ready|finished|approved|published/i.test(status)?'ready':'pending';
const qaText=qa=>qa?`QA: ${qa.exit_code===0?'Passed checks':qa.exit_code===null?'Unavailable':'Failed checks'}`:'QA pending';
const qaBadgeClass=qa=>!qa?'pending':qa.exit_code===0?'ready':qa.exit_code===null?'pending':'failed';
const STAGE_ORDER=['imported','scripting','rendering','needs_review','approved','ready'],STAGE_LABEL={imported:'Imported',scripting:'Scripting',rendering:'Rendering',needs_review:'Needs review',approved:'Approved',ready:'Ready',attention:'Needs attention'};
function stagesHTML(stage){stage=stage||'imported';if(stage==='attention')return `<li class="attention" aria-current="step">${STAGE_LABEL.attention}</li>`;const at=STAGE_ORDER.indexOf(stage);return STAGE_ORDER.map((name,i)=>`<li class="${i<at?'done':i===at?'current':''}"${i===at?' aria-current="step"':''}>${STAGE_LABEL[name]}</li>`).join('');}
const thumbHTML=x=>x.thumbnail_url?`<img src="${esc(x.thumbnail_url)}" alt="Thumbnail for ${esc(x.short.title)}" loading="lazy">`:'No thumbnail';
function card(x){const s=x.short,state=x.action||x.status;return `<article class="short-card" data-short="${esc(s.id)}"><div class="thumb">${thumbHTML(x)}</div><div class="body"><label class="pick"><input type="checkbox" class="batch-select" value="${esc(s.id)}"> <span>${esc(s.title)}</span></label><div class="meta">${esc(s.id)} · ${esc(s.channel||'Unassigned')} · ${s.length_s}s${s.profile==='kahani'?' · Kahani':''}</div><ol class="stages" aria-label="Progress">${stagesHTML(x.stage)}</ol><div><span class="badge batch-state ${stateBadgeClass(state)}">${esc(state)}</span> <span class="badge batch-qa ${qaBadgeClass(x.qa)}">${qaText(x.qa)}</span></div>${x.failure_message?`<div class="meta">${esc(x.failure_message)}</div>`:''}${!x.job_id&&x.status==='ready'?`<button type="button" class="secondary" data-edit-episode="${esc(s.id)}">Edit episode</button>`:''}${x.job_id?`<a href="/#generations" onclick="sessionStorage.setItem('tubeforge:focus-job','${esc(x.job_id)}')">Open generation and Activity</a>`:''}</div></article>`}
function display(items){const groups={};for(const x of items){const day=(x.short.publish_at||'').slice(0,10)||'Unassigned';(groups[day]=groups[day]||[]).push(x)}const days=Object.keys(groups).sort((a,b)=>a==='Unassigned'?1:b==='Unassigned'?-1:a.localeCompare(b));rows.innerHTML=days.map(day=>`<section class="day-group" data-day="${esc(day)}"><h3>${esc(day)} <span class="count">${groups[day].length} short${groups[day].length===1?'':'s'}</span><label><input type="checkbox" class="day-select" data-day="${esc(day)}" aria-label="Select every short on ${esc(day)}"> Select day</label></h3><div class="card-grid">${groups[day].map(card).join('')}</div></section>`).join('')||'<p class="sub">No imported shorts yet. Drop a markdown plan above.</p>';}
rows.onchange=e=>{const t=e.target;if(t&&t.className==='day-select'){for(const box of rows.querySelectorAll('.batch-select')){if(!box.disabled&&box.closest('[data-day]').dataset.day===t.dataset.day)box.checked=t.checked}}};
const errorsEl=document.querySelector('#importErrors');
function showErrors(list){errorsEl.hidden=!list.length;errorsEl.innerHTML=list.map(e=>`<li>${e.line?`<button type="button" data-line="${esc(e.line)}">Line ${esc(e.line)}</button>`:'Plan'}: ${esc(e.message||e.msg)}</li>`).join('');}
errorsEl.onclick=e=>{const line=Number(e.target&&e.target.dataset&&e.target.dataset.line);if(!line)return;const lines=input.value.split('\\n');const start=lines.slice(0,line-1).join('\\n').length+(line>1?1:0);input.focus();input.setSelectionRange(start,start+(lines[line-1]||'').length);};
async function readPlanFile(f){input.value=f?await f.text():'';input.oninput()}
const drop=document.querySelector('#dropZone');
document.querySelector('#chooseFile').onclick=()=>file.click();
drop.ondragover=e=>{e.preventDefault();drop.className='planbox over'};drop.ondragleave=()=>{drop.className='planbox'};
drop.ondrop=async e=>{e.preventDefault();drop.className='planbox';const f=e.dataTransfer&&e.dataTransfer.files[0];if(f)await readPlanFile(f)};
function showNotes(parse,plain){const lines=(parse||[]).map(n=>(n.line?'Line '+n.line+': ':'')+n.message).concat((plain||[]).map(n=>typeof n==='string'?n:(n.message||String(n))));const box=document.querySelector('#importNotes');box.hidden=!lines.length;document.querySelector('#importNotesSummary').textContent=lines.length?'Fixed automatically: '+lines.length+' small thing'+(lines.length===1?'':'s')+'. Nothing blocks the import.':'';document.querySelector('#importNotesList').innerHTML=lines.map(n=>`<li>${esc(n)}</li>`).join('')}
const studio=()=>typeof window!=='undefined'&&window.TFBatchStudio;
const stylePicker=typeof window!=='undefined'&&window.TFStylePicker?window.TFStylePicker.mount(document.querySelector('#importStyle'),{id:'importStylePreset',label:'Style preset',onchange:()=>{validated=null;commit.disabled=true}}):{value:''};
function showPreview(items,saved){const box=document.querySelector('#importPreview');box.innerHTML=studio()?studio().previewTable(items,saved):''}
function updateAddMode(data){const banner=document.querySelector('#addBanner'),id=document.querySelector('#batchPlan').value||'default';const plan=data&&data.plans.find(p=>p.plan_id===id);banner.hidden=!plan;if(plan)banner.textContent='Plan "'+id+'" already has '+plan.total+' short'+(plan.total===1?'':'s')+'. This import adds to it: shorts with an id already in the plan are skipped, and shorts that are already produced never change.'}
if(typeof window!=='undefined'&&window.addEventListener)window.addEventListener('tubeforge:queue',e=>updateAddMode(e.detail));
input.oninput=()=>{validated=null;commit.disabled=true;showErrors([]);showNotes([]);showPreview([])};file.onchange=()=>readPlanFile(file.files[0]);
for(const id of ['scriptMode','videoProfile','kahaniVoice'])document.querySelector('#'+id).addEventListener('change',()=>{validated=null;commit.disabled=true;});
async function submit(save){if(busy)return;if(save&&validated!==fingerprint())return;const submitted=fingerprint();busy=true;commit.disabled=true;document.querySelector('#validate').disabled=true;result.textContent=save?'Saving import…':'Validating…';try{const csrf=decodeURIComponent((document.cookie.match(/(?:^|; )tubeforge_csrf=([^;]+)/)||[])[1]||'');const response=await fetch('/api/batch-plans/import',{method:'POST',headers:{'content-type':'application/json','x-csrf-token':csrf},body:JSON.stringify({markdown:input.value,commit:save,profile_id:document.querySelector('#storyProfile').value||null,start_date:document.querySelector('#storyStartDate').value||null,plan_id:document.querySelector('#batchPlan').value||'default',script_mode:document.querySelector('#scriptMode').value||null,profile:document.querySelector('#videoProfile').value||null,kahani_voice:document.querySelector('#kahaniVoice').value||null,...(stylePicker.value?{style_preset:stylePicker.value}:{})})});const data=await response.json();if(!response.ok){validated=null;if(Array.isArray(data.detail)){showErrors(data.detail);throw Error(`${data.detail.length} problem${data.detail.length===1?'':'s'} found in the plan. Nothing was saved.`)}throw Error(data.detail)}showErrors([]);showNotes(data.parse_notes||[],data.notes||[]);display(data.items);showPreview(data.items,save);document.querySelector('#scriptFit').textContent=Object.entries(data.script_fit||{}).map(([id,f])=>id+': '+f.words+' words, '+f.estimated_seconds+' s of speech ('+f.suggestion+')'+(f.exact?' · exact mode'+(f.exact_notes&&f.exact_notes.length?': '+f.exact_notes.join(' '):': used as written'):'')).join(' · ');document.querySelector('#cadenceWarnings').textContent=(data.cadence?.warnings||[]).map(w=>`${w.ids.join(', ')}: ${w.code}`).join(' · ')||'No cadence warnings in the available publish metadata.';if(save){loadSafety();document.querySelector('#day').onchange();if(studio()&&studio().refreshQueue)studio().refreshQueue();}validated=fingerprint()===submitted?submitted:null;result.textContent=save?'Import saved. Conflicts were preserved.':validated?'Validation passed. Review the rows before committing.':'Inputs changed during validation. Validate again.';}catch(e){result.textContent=e.message;}finally{busy=false;document.querySelector('#validate').disabled=false;commit.disabled=validated!==fingerprint()||validated===null;}}
document.querySelector('#day').onchange=async()=>{try{const r=await fetch(planURL());if(!r.ok)throw Error('Could not load day');const items=await r.json();display(items.filter(x=>!document.querySelector('#day').value||(x.short.publish_at||'').slice(0,10)===document.querySelector('#day').value));}catch(e){result.textContent=e.message}};
document.querySelector('#produce').onclick=async e=>{const ids=[...document.querySelectorAll('.batch-select:checked')].map(x=>x.value);if(!ids.length){result.textContent='Select at least one short.';return}e.currentTarget.disabled=true;try{const csrf=decodeURIComponent((document.cookie.match(/(?:^|; )tubeforge_csrf=([^;]+)/)||[])[1]||'');const r=await fetch('/api/batch-plans/produce',{method:'POST',headers:{'content-type':'application/json','x-csrf-token':csrf},body:JSON.stringify({ids})});if(!r.ok)throw Error(await r.text());result.textContent='Jobs queued. Script and preview approvals remain required in Generations.';document.querySelector('#day').onchange();}catch(e){result.textContent=e.message}finally{document.querySelector('#produce').disabled=false}};
setInterval(async()=>{try{const response=await fetch(planURL());if(!response.ok)return;const items=await response.json();for(const row of rows.querySelectorAll('[data-short]')){const item=items.find(x=>x.short.id===row.dataset.short);if(item){const state=item.action||item.status,stateEl=row.querySelector('.batch-state'),qaEl=row.querySelector('.batch-qa');stateEl.textContent=state;stateEl.className='badge batch-state '+stateBadgeClass(state);row.querySelector('.stages').innerHTML=stagesHTML(item.stage);const thumb=row.querySelector('.thumb');if(item.thumbnail_url&&!thumb.querySelector('img'))thumb.innerHTML=thumbHTML(item);qaEl.textContent=qaText(item.qa);qaEl.className='badge batch-qa '+qaBadgeClass(item.qa);}}const p=items[0]?.progress;if(p)document.querySelector('#progress').textContent=`${p.finished} / ${p.total} finished · ${p.eta_seconds===null?'ETA unavailable while awaiting measured work or approvals':`About ${Math.ceil(p.eta_seconds/60)} minutes remaining`}`;}catch(_){/* Keep the visible rows and selection during background refresh. */}},10000);
const pretty=t=>String(t).split('_').join(' ');
async function loadSafety(){try{const r=await fetch('/api/batch-plans/safety-report');if(!r.ok)throw Error('Channel checks unavailable.');const rep=await r.json(),out=[];for(const pair of rep.similar_and_close||[])out.push(`<li>Similar and planned ${Math.round(pair.minutes_apart??pair.minutes??0)} min apart (minimum ${esc(pair.minimum_minutes)}): ${esc(pair.ids.join(' + '))} - ${esc((pair.reasons||[]).map(pretty).join(', '))}</li>`);for(const w of [...(rep.repetition?.warnings||[]),...(rep.cadence?.warnings||[])])out.push(`<li>${esc((w.ids||[]).join(', '))}: ${esc(w.code?pretty(w.code):(w.reasons||[]).map(x=>pretty(x.code)).join(', '))}</li>`);const warned=out.length>0;if(!out.length)out.push('<li class="info">No repetition or cadence warnings in the available plan and render evidence. Warnings never block production.</li>');const n=out.length-(warned?0:1);setting('safetySummary').textContent=warned?`${n} cadence/repetition warning${n===1?'':'s'} across all plans (advisory, never blocks production)`:'No repetition or cadence warnings';setting('safetyWarnings').innerHTML=out.join('');}catch(e){setting('safetyWarnings').innerHTML=`<li class="info">${esc(e.message)}</li>`;}}
let automationDirty=false;
const setting=id=>document.querySelector('#'+id);
for(const id of ['autoEnabled','autoTime','autoZone','autoOffset','autoCatchUp','batchHold'])setting(id).onchange=()=>automationDirty=true;
function submissionSummary(run){const result=run.result||{};return run.state+(result.target_day?' for '+result.target_day:'')+(result.items?' · '+result.items.length+' episode(s)':'')+(result.error?' · '+result.error:'')+(result.recovery_pending?' · More missed production dates remain; resuming oldest first.':'')+(result.skipped_production_days?' · Skipped production dates: '+result.skipped_production_days.from+' through '+result.skipped_production_days.through+'. Review these episodes and reschedule them explicitly.':'');}
async function loadAutomation(initial=false){try{const r=await fetch('/api/batch-plans/automation/'+encodeURIComponent(setting('batchPlan').value||'default'));if(!r.ok)throw Error(await r.text());const data=await r.json();if(!automationDirty){setting('autoEnabled').checked=data.enabled;setting('autoTime').value=data.start_time;setting('autoZone').value=data.timezone;setting('autoOffset').value=data.day_offset;setting('autoCatchUp').checked=data.catch_up_missed;setting('batchHold').checked=data.hold;}setting('automationState').textContent=(data.enabled?'Enabled':'Off')+' · Next: '+(data.next_run_at||'No run scheduled')+' · Last submission: '+(data.last_run?submissionSummary(data.last_run):'pending');setting('holdState').textContent=data.hold?'Hold on: batch creation and new stages are stopped.':'Hold off.';}catch(e){setting('automationState').textContent='Could not load settings: '+e.message;}}
async function saveSetting(url,body,button){button.disabled=true;setting('automationState').textContent='Saving…';try{const csrf=decodeURIComponent((document.cookie.match(/(?:^|; )tubeforge_csrf=([^;]+)/)||[])[1]||'');const r=await fetch(url,{method:'PUT',headers:{'content-type':'application/json','x-csrf-token':csrf},body:JSON.stringify(body)});if(!r.ok)throw Error(await r.text());automationDirty=false;await loadAutomation(true);}catch(e){setting('automationState').textContent='Could not save: '+e.message;}finally{button.disabled=false}}
setting('saveAutomation').onclick=()=>saveSetting('/api/batch-plans/automation/'+encodeURIComponent(setting('batchPlan').value||'default'),{enabled:setting('autoEnabled').checked,start_time:setting('autoTime').value,timezone:setting('autoZone').value,day_offset:Number(setting('autoOffset').value),catch_up_missed:setting('autoCatchUp').checked},setting('saveAutomation'));
setting('saveHold').onclick=()=>saveSetting('/api/batch-plans/hold',{hold:setting('batchHold').checked},setting('saveHold'));
setting('batchPlan').oninput=()=>{if(studio())updateAddMode(studio().lastQueue())};setting('batchPlan').onchange=()=>{validated=null;commit.disabled=true;automationDirty=false;loadAutomation(true);setting('day').onchange()};loadAutomation(true);setInterval(()=>loadAutomation(false),10000);loadSafety();setInterval(loadSafety,30000);
form.onsubmit=e=>{e.preventDefault();submit(false)};commit.onclick=()=>submit(true);fetch(planURL()).then(async r=>{if(!r.ok)throw Error('Could not load imported shorts');display(await r.json())}).catch(e=>result.textContent=e.message);
''' + STUDIO_STATIC_MENU_SCRIPT + '''
</script>''' + SCRIPT_TOOLS_SCRIPT + '''</html>'''
    )


BATCH_HTML = render_batch_html(None)
