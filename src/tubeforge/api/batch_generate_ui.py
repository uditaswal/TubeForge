"""Batch plans studio panels: queue overview, add videos / topic pack, release schedule, import preview table.

Everything here is metadata or a preview. No control in these panels spends a writer call or an image:
producing stays the existing "Produce selected shorts" action with its approvals.
"""
QUEUE_HTML = '''<section class="panel" id="queuePanel" aria-labelledby="queueTitle">
<h2 id="queueTitle">Queue</h2>
<p id="queueMessage" class="q-note" data-tone="info" role="status" aria-live="polite">Loading the queue…</p>
<ul id="queueTotals" class="q-totals" aria-label="Shorts by state across the selected plans"></ul>
<p id="queueEta" class="sub" role="status"></p>
<div id="queuePlans" class="q-plans" aria-live="off"></div>
</section>'''

ADD_HTML = '''<section class="panel" id="generatePanel" aria-labelledby="generateTitle">
<h2 id="generateTitle">Generate from the Mahabharat topic pack</h2>
<p class="sub">Builds plan text for distinct Mahabharat episodes, shows what would be added, and imports only when you confirm. Producing the videos is a separate step.</p>
<form id="genForm" class="series-form">
<div class="field-grid">
<div><label for="genPlan">Add to plan</label><input id="genPlan" list="planList" value="default" pattern="[a-z0-9\\-]{1,80}" required></div>
<div><label for="genCount">How many videos</label><input id="genCount" type="number" min="1" max="40" value="5" required></div>
<div><label for="genLength">Length (seconds)</label><input id="genLength" type="number" min="30" max="120" value="60" required></div>
</div>
<div id="genStyle"></div>
<details id="genTitles" class="q-pick"><summary id="genTitlesSummary">Choose specific episodes (optional)</summary><div id="genTitleList" class="q-checks"></div></details>
<p id="genEstimate" class="q-note" data-tone="info" role="status" aria-live="polite"></p>
<div class="actions"><button id="genPreview" type="submit">Preview episodes</button><button id="genCommit" type="button" class="secondary" disabled>Add to plan</button></div>
<p id="genResult" class="sub" role="status" aria-live="polite"></p>
<div id="genNotes" class="import-notes autofix" hidden></div>
<div id="genTable" class="q-wrap"></div>
</form>
</section>'''

SCHEDULE_HTML = '''<section class="panel" id="schedulePanel" aria-labelledby="scheduleTitle">
<h2 id="scheduleTitle">Release schedule</h2>
<p class="sub">Gives each short in the plan that is not produced yet a publish date and time, in queue order. This saves publish metadata only. It uploads nothing and creates no platform post; uploads still need their own approvals.</p>
<form id="schedForm" class="series-form">
<div class="field-grid">
<div><label for="schedPlan">Plan</label><input id="schedPlan" list="planList" value="default" pattern="[a-z0-9\\-]{1,80}" required></div>
<div><label for="schedPerDay">Uploads per day</label><input id="schedPerDay" type="number" min="1" max="12" value="3" required></div>
<div><label for="schedSlots">Slot times (24-hour, comma separated)</label><input id="schedSlots" value="09:00,13:00,19:00" required aria-describedby="schedSlotsHint"></div>
<div><label for="schedStart">First day</label><input id="schedStart" type="date" required></div>
<div><label for="schedZone">Time zone</label><input id="schedZone" value="Asia/Kolkata" required></div>
</div>
<p id="schedSlotsHint" class="sub">Enter one time per upload per day, for example 09:00,13:00,19:00 for three a day.</p>
<div class="actions"><button id="schedPreview" type="submit">Preview schedule</button><button id="schedApply" type="button" class="secondary" disabled>Apply schedule</button></div>
<p id="schedResult" class="sub" role="status" aria-live="polite"></p>
<ul id="schedWarnings" class="q-warnings" aria-label="Cadence warnings"></ul>
<div id="schedTable" class="q-wrap"></div>
</form>
</section>'''

PLAN_LIST_HTML = '<datalist id="planList"></datalist>'

STUDIO_STYLE = '''<style>
.q-note{margin:0 0 10px;padding:8px 12px;border:1px solid var(--tf-line);border-radius:var(--tf-radius-md);background:var(--tf-input);font-size:13px;line-height:1.5;color:var(--tf-text);max-width:var(--tf-form)}
.q-note[data-tone=warn]{border-color:var(--tf-warn-soft);background:var(--tf-warn-soft);color:var(--tf-warn)}
.q-note[data-tone=bad]{border-color:var(--tf-bad-soft);background:var(--tf-bad-soft);color:var(--tf-bad)}
.q-note[data-tone=info]{border-color:var(--tf-info-soft);background:var(--tf-info-soft);color:var(--tf-info)}
.q-totals{list-style:none;margin:0 0 8px;padding:0;display:grid;grid-template-columns:repeat(auto-fit,minmax(104px,1fr));gap:8px}
.q-totals li{border:1px solid var(--tf-line);border-radius:var(--tf-radius-md);padding:8px 10px;background:var(--tf-surface);display:grid;gap:2px}
.q-totals strong{font-size:20px;font-weight:600;line-height:1.1;font-family:var(--tf-font-mono)}
.q-totals span{font-size:12px;color:var(--tf-muted)}
.q-totals li[data-tone=warn]{border-color:var(--tf-warn)}.q-totals li[data-tone=bad]{border-color:var(--tf-bad)}
.q-plans{display:grid;grid-template-columns:minmax(0,1fr);gap:18px;margin-top:12px}
.q-plan{min-width:0}
.q-plan h3{display:flex;flex-wrap:wrap;align-items:baseline;gap:8px 12px;margin:0 0 4px;font-size:16px;font-weight:600}
.q-plan h3 .count{font-size:12px;font-weight:400;color:var(--tf-muted)}
.q-plan .q-counts{margin:0 0 8px;font-size:12px;color:var(--tf-muted)}
.q-wrap{overflow-x:auto;max-width:100%;contain:inline-size;margin-top:10px}
.q-table{display:block;min-width:560px;font-size:13px}
.q-table .q-row{display:grid;grid-template-columns:var(--cols);gap:0 12px;padding:7px 10px;border-bottom:1px solid var(--tf-line);align-items:start}
.q-table .q-row.q-head{font-weight:500;color:var(--tf-muted);font-size:12px;padding:6px 10px}
.q-table .q-cap{padding:0 0 6px;font-size:13px;color:var(--tf-muted)}
.q-table .num{font-family:var(--tf-font-mono);white-space:nowrap}
.q-table .sub-line{display:block;font-size:12px;color:var(--tf-muted)}
.q-table .q-cell{min-width:0;overflow-wrap:anywhere}
.q-badge{display:inline-flex;align-items:center;border-radius:var(--tf-radius-sm);padding:2px 8px;font-size:12px;font-weight:600;background:var(--tf-raised);color:var(--tf-muted)}
.q-badge[data-tone=ok]{background:var(--tf-ok-soft);color:var(--tf-ok)}.q-badge[data-tone=warn]{background:var(--tf-warn-soft);color:var(--tf-warn)}
.q-badge[data-tone=bad]{background:var(--tf-bad-soft);color:var(--tf-bad)}.q-badge[data-tone=info]{background:var(--tf-info-soft);color:var(--tf-info)}
.q-warnings{margin:8px 0 0;padding-left:18px;font-size:13px;color:var(--tf-warn)}
.q-warnings:empty{display:none}
.q-pick summary{cursor:pointer;font-size:13px;color:var(--tf-muted)}
.q-checks{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:4px 16px;margin-top:8px}
.q-checks label{display:flex;gap:8px;align-items:center;font-size:13px;margin:0}
.q-checks label[data-exists=true]{color:var(--tf-muted)}
.import-notes.autofix{border-color:var(--tf-info-soft);background:var(--tf-info-soft);color:var(--tf-info)}
.add-banner{margin:0 0 10px}
#importStyle{margin-top:12px}
.panel>form,.panel>div{min-width:0}
</style>'''

STUDIO_SCRIPT = r'''<script>
(()=>{
const $=s=>document.querySelector(s);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const csrf=()=>decodeURIComponent((document.cookie.match(/(?:^|; )tubeforge_csrf=([^;]+)/)||[])[1]||'');
const MON=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
function when(iso){const m=String(iso||'').match(/^(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d)/);return m?`${+m[3]} ${MON[+m[2]-1]}, ${m[4]}:${m[5]}${/Z$/.test(iso)?' UTC':''}`:'No date';}
function problem(data){const d=data&&data.detail;if(Array.isArray(d))return d.map(e=>(e.line?`Line ${e.line}: `:'')+(e.message||e.msg||'')).join(' ');return typeof d==='string'?d:'The request was refused.';}
async function api(method,url,body){const r=await fetch(url,{method,headers:{'content-type':'application/json','x-csrf-token':csrf()},body:body===undefined?undefined:JSON.stringify(body)});let data=null;try{data=await r.json()}catch(_){}return{ok:r.ok,status:r.status,data}}
const plural=(n,one,many)=>n+' '+(n===1?one:many||one+'s');

function grid(cols,caption,heads,rows){return `<div class="q-table" role="table" style="--cols:${cols}" aria-label="${esc(caption)}"><div class="q-row q-head" role="row">${heads.map(h=>`<div class="q-cell" role="columnheader">${esc(h)}</div>`).join('')}</div>${rows.map(r=>`<div class="q-row" role="row">${r.map((c,i)=>`<div class="q-cell${/^<num>/.test(c)?' num':''}" role="cell">${c.replace(/^<num>/,'')}</div>`).join('')}</div>`).join('')}</div>`}
/* ---------- shared import preview helpers (also used by the import form) ---------- */
const ACTION={created:['New','info','Will be added'],skipped:['Unchanged','neutral','Already saved with the same content'],updated:['Changed','warn','Will replace the saved version'],conflict:['Not changed','bad','Already produced, or it belongs to another plan']};
const DONE={created:['Added','ok','Saved to the plan'],updated:['Updated','ok','Replaced the saved version']};
function previewTable(items,committed){
  if(!items||!items.length)return'';
  return `<p class="sub" style="margin:0 0 4px">${committed?'Saved':'Preview'}: ${plural(items.length,'short')}.${committed?'':' Nothing is saved until you commit.'}</p>`+grid('2fr 1.6fr 70px 110px','Import preview',['Short','What happens','Length','Release'],items.map(x=>{const a=(committed&&DONE[x.action])||ACTION[x.action]||[x.action,'neutral',''],s=x.short||{};return [`${esc(s.title||x.id)}<span class="sub-line">${esc(x.id)}</span>`,`<span class="q-badge" data-tone="${a[1]}">${a[0]}</span><span class="sub-line">${esc(a[2])}</span>`,`<num>${esc(s.length_s??'')} s`,`<num>${s.publish_at?esc(when(s.publish_at)):'Not set'}`]}));
}
function fixedLines(data){
  const out=[];
  for(const n of data.parse_notes||[])out.push((n.line?`Line ${n.line}: `:'')+n.message);
  for(const n of data.notes||[])out.push(typeof n==='string'?n:(n.message||String(n)));
  return out;
}
window.TFBatchStudio={previewTable,fixedLines,when,problem,api,esc,plural};

/* ---------- queue overview ---------- */
const BUCKET_LABEL={not_started:'Not produced',queued:'Waiting',running:'Running',needs_you:'Needs you',finished:'Finished',failed:'Failed'};
let queueSig='',queueData=null;
function lastSeen(){const el=document.activeElement;return el&&el.dataset&&(el.dataset.addPlan||el.dataset.schedPlan)?{k:el.dataset.addPlan?'addPlan':'schedPlan',v:el.dataset.addPlan||el.dataset.schedPlan}:null}
function renderQueue(data){
  const sig=JSON.stringify(data,(k,v)=>k==='generated_at'?undefined:v);
  if(sig===queueSig)return;queueSig=sig;queueData=data;
  const focus=lastSeen();
  const q=data.queue,t=data.totals;
  const msg=$('#queueMessage');
  const tone=q.hold?'warn':q.head&&q.head.bucket==='needs_you'?'warn':'info';
  msg.dataset.tone=tone;
  msg.textContent=q.message||(data.plans.length?'Nothing is blocking the queue.':'No plans imported yet. Import a plan below to see it here.');
  $('#queueTotals').innerHTML=Object.keys(BUCKET_LABEL).map(k=>`<li${(k==='needs_you'&&t[k])?' data-tone="warn"':(k==='failed'&&t[k])?' data-tone="bad"':''}><strong>${t[k]}</strong><span>${BUCKET_LABEL[k]}</span></li>`).join('');
  const eta=data.eta;
  $('#queueEta').textContent=eta.seconds===null?'Time remaining: unknown. '+eta.reason:`Time remaining: about ${Math.max(1,Math.ceil(eta.seconds/60))} minutes. ${eta.reason}`;
  $('#queuePlans').innerHTML=data.plans.map(p=>{
    const c=p.counts,parts=Object.keys(BUCKET_LABEL).filter(k=>c[k]).map(k=>`${c[k]} ${BUCKET_LABEL[k].toLowerCase()}`);
    const rows=p.shorts.map(s=>{
      let note='';
      if(s.blocked_by)note=`Waits behind ${esc(s.blocked_by)}`;
      else if(s.approval)note=esc(s.approval);
      if(s.failure)note+=(note?'<br>':'')+esc(s.failure);
      return [`${esc(s.title)}<span class="sub-line">${esc(s.id)}</span>`,`<span class="q-badge" data-tone="${esc(s.tone)}">${esc(s.label)}</span>`,note||'<span class="sub-line">None</span>',`<num>${s.queue_position??'None'}`,`<num>${s.publish_at?esc(when(s.publish_at)):'Not set'}`]});
    return `<section class="q-plan" data-plan="${esc(p.plan_id)}"><h3>${esc(p.plan_id)} <span class="count">${plural(p.total,'short')}</span></h3><p class="q-counts">${esc(parts.join(', '))}</p><div class="actions" style="margin:0 0 6px"><button type="button" class="small secondary" data-add-plan="${esc(p.plan_id)}">Add videos…</button><button type="button" class="small secondary" data-sched-plan="${esc(p.plan_id)}">Set release schedule…</button></div><div class="q-wrap">${grid('2fr 1.2fr 2fr 80px 110px','Shorts in plan '+p.plan_id,['Short','State','Waiting for','Queue place','Release'],rows)}</div></section>`}).join('');
  const list=$('#planList');list.innerHTML=data.plans.map(p=>`<option value="${esc(p.plan_id)}"></option>`).join('');
  if(focus){const el=document.querySelector(`[data-${focus.k==='addPlan'?'add-plan':'sched-plan'}="${CSS.escape(focus.v)}"]`);if(el)el.focus({preventScroll:true})}
  window.dispatchEvent(new CustomEvent('tubeforge:queue',{detail:data}));
}
async function loadQueue(){try{const r=await fetch('/api/batch-queue');if(!r.ok)throw Error('HTTP '+r.status);renderQueue(await r.json())}catch(e){if(!queueData){$('#queueMessage').dataset.tone='bad';$('#queueMessage').textContent='The queue could not be loaded ('+e.message+'). It will retry.'}}}
window.TFBatchStudio.refreshQueue=()=>{queueSig='';return loadQueue()};window.TFBatchStudio.lastQueue=()=>queueData;
$('#queuePlans').addEventListener('click',e=>{
  const add=e.target.closest('[data-add-plan]'),sch=e.target.closest('[data-sched-plan]');
  if(add){const plan=$('#batchPlan');plan.value=add.dataset.addPlan;plan.dispatchEvent(new Event('input'));plan.dispatchEvent(new Event('change'));$('#batchText').value='';$('#batchText').oninput&&$('#batchText').oninput();$('#batchText').focus();$('#batchText').closest('section').scrollIntoView({block:'start'})}
  if(sch){$('#schedPlan').value=sch.dataset.schedPlan;$('#schedPlan').dispatchEvent(new Event('input'));$('#schedulePanel').scrollIntoView({block:'start'});$('#schedPerDay').focus()}
});
loadQueue();setInterval(loadQueue,10000);

/* ---------- topic pack generator (preview first, import on confirm) ---------- */
const picker=window.TFStylePicker.mount($('#genStyle'),{id:'genStylePreset',label:'Style preset',onchange:()=>invalidateGen()});
let genTitles=[],genPreviewed=null,genBusy=false;
function selectedTitles(){return [...document.querySelectorAll('#genTitleList input:checked')].map(i=>i.value)}
function genCount(){const n=Number($('#genCount').value);return Number.isInteger(n)&&n>=1?n:0}
function estimate(){const n=selectedTitles().length||genCount();if(!n){$('#genEstimate').textContent='Enter how many videos.';return}
  $('#genEstimate').textContent=`Producing ${plural(n,'video')} later will use up to ${n*2} writer calls and ${n*7} images (about 2 script calls and 7 images each). Previewing and adding to the plan spend nothing. Spending starts only when you choose Produce selected shorts, and every script and preview still needs your approval.`}
function invalidateGen(){genPreviewed=null;$('#genCommit').disabled=true}
async function loadTitles(){
  const plan=$('#genPlan').value||'default';
  try{const r=await fetch('/api/batch-queue/topic-pack?plan_id='+encodeURIComponent(plan));if(!r.ok)throw Error('HTTP '+r.status);const d=await r.json();genTitles=d.available;
    $('#genTitleList').innerHTML=d.available.map(t=>`<label data-exists="${t.exists}"><input type="checkbox" value="${esc(t.title)}"> ${esc(t.title)}${t.exists?' (already in this plan)':''}</label>`).join('');
    $('#genCount').max=String(d.available.length)}
  catch(e){$('#genTitleList').textContent='Episode list unavailable: '+e.message}
}
$('#genTitleList').addEventListener('change',()=>{const n=selectedTitles().length;if(n)$('#genCount').value=n;$('#genTitlesSummary').textContent=n?`${plural(n,'episode')} chosen`:'Choose specific episodes (optional)';estimate();invalidateGen()});
for(const id of ['genCount','genLength'])$('#'+id).addEventListener('input',()=>{estimate();invalidateGen()});
$('#genPlan').addEventListener('input',()=>{invalidateGen();});$('#genPlan').addEventListener('change',loadTitles);
async function genImport(commit){
  const titles=selectedTitles(),body={count:titles.length||genCount(),titles,plan_id:$('#genPlan').value||'default',length_s:Number($('#genLength').value)};
  if(picker.value)body.style_preset=picker.value;
  const built=await api('POST','/api/batch-queue/topic-pack/plan',body);
  if(!built.ok)throw Error(problem(built.data));
  const imp={markdown:built.data.markdown,commit,plan_id:body.plan_id};if(picker.value)imp.style_preset=picker.value;
  const r=await api('POST','/api/batch-plans/import',imp);
  if(!r.ok)throw Error(problem(r.data));
  return{built:built.data,imp:r.data};
}
function showGenNotes(lines){const box=$('#genNotes');box.hidden=!lines.length;box.innerHTML=lines.length?`<strong>Fixed automatically</strong><ul>`+lines.map(l=>`<li>${esc(l)}</li>`).join('')+'</ul>':''}
$('#genForm').onsubmit=async e=>{e.preventDefault();if(genBusy)return;genBusy=true;$('#genPreview').disabled=true;invalidateGen();$('#genResult').textContent='Building the preview…';
  try{const {built,imp}=await genImport(false);$('#genTable').innerHTML=previewTable(imp.items);showGenNotes(fixedLines(imp));
    const fresh=imp.items.filter(x=>x.action==='created').length;genPreviewed={fresh,sig:JSON.stringify([$('#genPlan').value,selectedTitles(),genCount(),$('#genLength').value,picker.value])};
    $('#genCommit').disabled=!fresh;$('#genCommit').textContent=fresh?`Add ${plural(fresh,'video')} to plan`:'Add to plan';
    $('#genResult').textContent=fresh?`Preview ready: ${plural(fresh,'video')} would be added to plan ${built.plan_id}. Nothing is saved yet.`:'Every episode here is already in this plan, so there is nothing to add. Choose different episodes.';
  }catch(err){$('#genTable').innerHTML='';$('#genResult').textContent='Preview failed: '+err.message}finally{genBusy=false;$('#genPreview').disabled=false}};
$('#genCommit').onclick=async()=>{if(genBusy||!genPreviewed)return;const sig=JSON.stringify([$('#genPlan').value,selectedTitles(),genCount(),$('#genLength').value,picker.value]);if(sig!==genPreviewed.sig){invalidateGen();$('#genResult').textContent='Inputs changed since the preview. Preview again.';return}
  genBusy=true;$('#genCommit').disabled=true;$('#genResult').textContent='Adding to the plan…';
  try{const {imp}=await genImport(true);const done=imp.items.filter(x=>x.action==='created').length;$('#genTable').innerHTML=previewTable(imp.items,true);showGenNotes(fixedLines(imp));
    $('#genResult').textContent=`Added ${plural(done,'video')} to plan ${$('#genPlan').value}. Nothing was produced and nothing was spent. Select them under Shorts and choose Produce selected shorts when you are ready.`;genPreviewed=null;
    window.TFBatchStudio.refreshQueue();const day=$('#day');if(day&&day.onchange)day.onchange();loadTitles();
  }catch(err){$('#genResult').textContent='Not added: '+err.message}finally{genBusy=false}};
loadTitles();estimate();

/* ---------- release schedule ---------- */
const SLOT_DEFAULTS={1:'09:00',2:'10:00,19:00',3:'09:00,13:00,19:00',4:'08:00,12:00,16:00,20:00',5:'08:00,10:30,13:00,16:00,19:00',6:'07:00,09:30,12:00,14:30,17:00,20:00'};
let slotsTouched=false,schedPreview=null,schedBusy=false;
(()=>{const d=new Date(Date.now()+86400000);$('#schedStart').value=d.toISOString().slice(0,10)})();
const schedRule=()=>({plan_id:$('#schedPlan').value||'default',per_day:Number($('#schedPerDay').value),slots:$('#schedSlots').value.split(',').map(s=>s.trim()).filter(Boolean),start_date:$('#schedStart').value,timezone:$('#schedZone').value.trim()});
function schedInvalidate(){schedPreview=null;$('#schedApply').disabled=true}
$('#schedPerDay').addEventListener('input',()=>{const n=Number($('#schedPerDay').value);if(!slotsTouched&&SLOT_DEFAULTS[n])$('#schedSlots').value=SLOT_DEFAULTS[n];schedInvalidate()});
$('#schedSlots').addEventListener('input',()=>{slotsTouched=true;schedInvalidate()});
for(const id of ['schedPlan','schedStart','schedZone'])$('#'+id).addEventListener('input',schedInvalidate);
function cadenceSentence(w,titles){
  const names=(w.ids||[]).map(i=>titles[i]||i).join(' and ');
  if(w.code==='daily_limit')return `${w.count} uploads are planned on ${w.day}${w.channel?' for '+w.channel:''}, above the limit of ${w.limit} a day.`;
  if(w.code==='minimum_spacing')return `${names} are only ${Math.round(w.minutes)} minutes apart; the minimum is ${w.minimum_minutes}.`;
  if(w.code==='slot_in_the_past')return `${plural(w.ids.length,'slot')} already in the past: ${names}.`;
  if(w.code==='publish_time_missing')return `${names} has no publish time.`;
  return `${w.code.split('_').join(' ')}: ${names}`;
}
function renderSched(data){
  const titles=Object.fromEntries(data.changes.map(c=>[c.id,c.title]));
  $('#schedTable').innerHTML=grid('2fr 110px 130px','Schedule preview',['Short','Now','New release'],data.changes.map(c=>[`${esc(c.title)}<span class="sub-line">${esc(c.id)}</span>`,`<num>${c.current?esc(when(c.current)):'Not set'}`,`<num>${esc(when(c.publish_at))}`]));
  const w=data.cadence.warnings;$('#schedWarnings').innerHTML=w.map(x=>`<li>${esc(cadenceSentence(x,titles))}</li>`).join('');
  return w.length;
}
$('#schedForm').onsubmit=async e=>{e.preventDefault();if(schedBusy)return;schedBusy=true;$('#schedPreview').disabled=true;schedInvalidate();$('#schedResult').textContent='Checking the schedule…';
  try{const rule=schedRule(),r=await api('POST','/api/batch-schedule/preview',rule);if(!r.ok)throw Error(problem(r.data));
    const warned=renderSched(r.data);schedPreview={rule,expected:Object.fromEntries(r.data.changes.map(c=>[c.id,c.current||null]))};
    $('#schedApply').disabled=false;
    $('#schedResult').textContent=`Preview: ${plural(r.data.changes.length,'short')} would get a release time. `+(warned?`${plural(warned,'cadence warning')} below; warnings are advice and do not stop you.`:'No cadence warnings.')+' Nothing is saved yet.';
  }catch(err){$('#schedTable').innerHTML='';$('#schedWarnings').innerHTML='';$('#schedResult').textContent='Could not preview: '+err.message}finally{schedBusy=false;$('#schedPreview').disabled=false}};
$('#schedApply').onclick=async()=>{if(schedBusy||!schedPreview)return;schedBusy=true;$('#schedApply').disabled=true;$('#schedResult').textContent='Saving the schedule…';
  try{const r=await api('POST','/api/batch-schedule/apply',{...schedPreview.rule,expected:schedPreview.expected});if(!r.ok)throw Error(problem(r.data));
    renderSched(r.data);schedPreview=null;$('#schedResult').textContent=`Saved release times for ${plural(r.data.applied,'short')}. Nothing was uploaded or scheduled on a platform.`;
    window.TFBatchStudio.refreshQueue();const day=$('#day');if(day&&day.onchange)day.onchange();
  }catch(err){schedPreview=null;$('#schedResult').textContent='Not saved: '+err.message}finally{schedBusy=false}};
})();
</script>'''
