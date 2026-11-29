"""The "Live clipping" panel for the Clips page: start and stop a recording, save the last N seconds, watch captures.

It refreshes silently every few seconds and updates cards in place, so a chosen length, typed text and focus survive.
"""

LIVE_CLIPS_SCRIPT = r"""<script>
(() => {
  const jobsPanel=document.querySelector('[aria-labelledby="jobsTitle"]'); if(!jobsPanel)return;
  const panel=document.createElement('section');panel.className='panel';panel.id='livePanel';panel.setAttribute('aria-labelledby','liveTitle');
  panel.innerHTML='<h2 id="liveTitle">Live clipping</h2><p class="sub">Record a live stream into a rolling buffer on this machine, then save the last moments as clips. Saving a moment makes a normal clip job: it does not approve or publish anything.</p>'
   +'<div id="liveStatus" class="state" role="status" aria-live="polite"></div>'
   +'<h3>Creators</h3><p class="sub">Save a creator\'s public channel and what you want from it. Monitoring is off until you turn it on for that creator; then the recorder checks the channel and records when it goes live. Nothing is posted.</p>'
   +'<form id="creatorForm" class="clip-form"><label>Channel link<input id="creatorChannel" type="url" required maxlength="2000" placeholder="https://www.twitch.tv/name or https://kick.com/name"></label>'
   +'<label>Name<input id="creatorName" required maxlength="200" placeholder="e.g. Alice" style="width:100%"></label>'
   +'<label>For account (optional)<select id="creatorAccount"><option value="">No account</option></select></label>'
   +'<div class="row"><button id="creatorAdd" type="submit" class="secondary">Add creator</button></div><div id="creatorNote" class="state" role="status" aria-live="polite"></div></form>'
   +'<div id="creatorList"></div>'
   +'<h3>Record a link now</h3>'
   +'<form id="liveForm" class="clip-form"><label>Live stream link<input id="liveSource" type="url" required maxlength="2000" placeholder="https://… (HLS .m3u8 or direct stream)" autocomplete="off"></label>'
   +'<label>Name (optional)<input id="liveName" maxlength="200" placeholder="e.g. Friday stream" style="width:100%"></label>'
   +'<div class="row"><button id="liveStart" type="submit">Start recording</button></div><div id="liveNote" class="state" role="status" aria-live="polite"></div></form>'
   +'<div id="liveRecordings"></div><h3 id="liveCapturesTitle" hidden>Saved moments</h3><ul id="liveCaptures" class="engine" aria-live="polite"></ul>';
  jobsPanel.before(panel);
  const $=id=>panel.querySelector('#'+id), cards=new Map(), pending=new Map();
  const csrf=()=>decodeURIComponent((document.cookie.match(/(?:^|; )tubeforge_csrf=([^;]+)/)||[])[1]||'');
  const el=(tag,text,cls)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e};
  const say=(node,text,bad)=>{node.textContent=text;node.className='state'+(bad?' bad':'')};
  async function api(method,path,body){const r=await fetch(path,{method,headers:{'content-type':'application/json','x-csrf-token':csrf()},body:body===undefined?undefined:JSON.stringify(body)});
    if(r.status===401){location.assign('/login');throw Error('Sign in again.')}let data={};try{data=await r.json()}catch(_){}
    if(!r.ok){const e=Error(typeof data.detail==='string'?data.detail:'Request failed ('+r.status+').');e.status=r.status;throw e}return data}
  const STATE={requested:['Waiting for the recorder',''],recording:['Recording','ready'],reconnecting:['Reconnecting',''],stopped:['Stopped',''],failed:['Failed','bad']};
  const CAPTURE={waiting_segment:'Waiting for the end of the current piece',queued:'Queued for saving',assembling:'Saving…',stored:'Saved',job_created:'Sent to Clip jobs',failed:'Failed',cancelled:'Cancelled'};
  const mmss=s=>{s=Math.round(s||0);return Math.floor(s/60)+':'+String(s%60).padStart(2,'0')};
  const MONITOR={off:['Monitoring off',''],offline:['Offline',''],recording:['Recording','ready'],reconnecting:['Reconnecting',''],delayed:['Delayed','bad'],failed:['Failed','bad']};
  const ago=iso=>{if(!iso)return 'never';const s=Math.max(0,Math.round((Date.now()-Date.parse(iso))/1000));return s<90?s+' s ago':Math.round(s/60)+' min ago'};
  const creatorCards=new Map();
  function creatorCard(c){
    const box=el('article',undefined,'clip');box.dataset.creator=c.id;box.style.margin='12px 0';
    const head=el('div',undefined,'row');const title=el('strong');const badge=el('span');head.append(title,badge);
    const info=el('div',undefined,'meta');const err=el('div',undefined,'state bad');err.setAttribute('role','status');
    const mon=document.createElement('label');mon.className='checkbox';const monBox=document.createElement('input');monBox.type='checkbox';mon.append(monBox,document.createTextNode(' Record automatically when this creator goes live'));
    const secs=el('label');secs.append(document.createTextNode('Default length to save '));const sel=document.createElement('select');for(const n of [15,30,45,60]){const o=document.createElement('option');o.value=String(n);o.textContent=n+' s';sel.append(o)}secs.append(sel);
    const det=document.createElement('details');det.append(el('summary','Automatic moments (all off until you turn them on)'));
    const loud=document.createElement('label');loud.className='checkbox';const loudBox=document.createElement('input');loudBox.type='checkbox';loud.append(loudBox,document.createTextNode(' Save a moment when the stream gets suddenly loud'));
    const phr=document.createElement('label');phr.className='checkbox';const phrBox=document.createElement('input');phrBox.type='checkbox';phr.append(phrBox,document.createTextNode(' Save a moment when one of these phrases is spoken'));
    const phrText=document.createElement('textarea');phrText.rows=2;phrText.maxLength=1000;phrText.placeholder='one phrase per line, e.g. clip that';phrText.setAttribute('aria-label','Spoken phrases');
    const chat=document.createElement('label');chat.className='checkbox';const chatBox=document.createElement('input');chatBox.type='checkbox';chat.append(chatBox,document.createTextNode(' Save a moment when many different people chat at once'));
    det.append(loud,phr,phrText,chat);
    const row=el('div',undefined,'row');const save=el('button','Save','secondary');save.type='button';const rm=el('button','Remove creator','secondary');rm.type='button';row.append(save,rm);
    const note=el('div',undefined,'state');note.setAttribute('role','status');note.setAttribute('aria-live','polite');
    box.append(head,info,err,mon,secs,det,row,note);
    const dirty=()=>{box.dataset.dirty='1'};[monBox,sel,loudBox,phrBox,phrText,chatBox].forEach(x=>x.addEventListener('input',dirty));
    box._refs={title,badge,info,err,monBox,sel,loudBox,phrBox,phrText,chatBox,note,save,rm};
    save.onclick=async()=>{save.disabled=true;say(note,'Saving…');
      try{const phrases=phrText.value.split('\n').map(x=>x.trim()).filter(Boolean);
        await api('PUT','/api/live/creators/'+c.id,{monitoring_enabled:monBox.checked,prefs:{capture_seconds:Number(sel.value),auto:{loudness:{enabled:loudBox.checked},phrases:{enabled:phrBox.checked,list:phrases},chat:{enabled:chatBox.checked}}}});
        delete box.dataset.dirty;say(note,'Saved.');refresh()}catch(e){say(note,'Could not save: '+e.message,true)}finally{save.disabled=false}};
    rm.onclick=async()=>{if(!window.confirm('Remove this creator profile? Recordings and saved moments are kept.'))return;rm.disabled=true;
      try{await api('DELETE','/api/live/creators/'+c.id);refresh()}catch(e){say(note,'Could not remove: '+e.message,true);rm.disabled=false}};
    return box}
  function updateCreator(box,c){
    const r=box._refs,st=MONITOR[c.state]||[c.state,''];r.title.textContent=c.name+' · '+c.platform;r.badge.textContent=st[0];r.badge.className='badge '+st[1];r.badge.style.marginLeft='10px';r.badge.style.color=st[1]==='bad'?'#ffb8c2':'';
    r.info.textContent=c.channel+(c.account_name?' · for '+c.account_name:'')+(c.monitoring?' · checked '+ago(c.last_checked_at):'');
    r.err.textContent=c.error||'';r.err.hidden=!c.error;
    if(!box.dataset.dirty){const a=(c.prefs&&c.prefs.auto)||{};r.monBox.checked=c.monitoring;r.sel.value=String((c.prefs&&c.prefs.capture_seconds)||30);r.loudBox.checked=!!(a.loudness&&a.loudness.enabled);
      r.phrBox.checked=!!(a.phrases&&a.phrases.enabled);r.phrText.value=((a.phrases&&a.phrases.list)||[]).join('\n');r.chatBox.checked=!!(a.chat&&a.chat.enabled)}}
  function renderCreators(list){
    const seen=new Set();for(const c of list){seen.add(c.id);let box=creatorCards.get(c.id);if(!box){box=creatorCard(c);creatorCards.set(c.id,box);$('creatorList').append(box)}updateCreator(box,c)}
    for(const [id,box] of creatorCards)if(!seen.has(id)){box.remove();creatorCards.delete(id)}}
  function analysisLine(a){
    if(!a||!a.updated)return '';const parts=[];for(const k of ['loudness','phrases','chat']){if(a[k])parts.push(({loudness:'Loudness',phrases:'Phrases',chat:'Chat'})[k]+': '+a[k].state+(a[k].state==='on'?'':' ('+a[k].detail+')'))}
    if(a.chat&&a.chat.connection){const n=a.chat.connection;parts.push('Chat connection: '+n.state+', '+n.messages+' messages read'+(n.duplicates?', '+n.duplicates+' repeats ignored':'')+(n.dropped?', '+n.dropped+' dropped (backlog full)':'')+(n.reconnects?', '+n.reconnects+' reconnect'+(n.reconnects===1?'':'s'):''))}
    if(a.analysis&&a.analysis.state!=='on')parts.push('Analysis: '+a.analysis.state+' ('+a.analysis.detail+')');
    const c=a.counts||{};const stored=c.stored||{};
    return parts.join(' · ')+(parts.length?' · ':'')+'behind by '+Math.round(a.lag_seconds||0)+' s · saved '+(c.saved||0)+', merged '+(c.merged||0)+', held back '+(c.suppressed||0)+(c.waiting?', waiting '+c.waiting+' for transcription':'')+(stored.failed?', '+stored.failed+' could not be saved':'')}
  function card(rec,limits){
    const box=el('article',undefined,'clip');box.dataset.rec=rec.id;box.style.margin='12px 0';
    const head=el('div',undefined,'row');const title=el('strong');const badge=el('span');head.append(title,badge);
    const info=el('div',undefined,'meta');const err=el('div',undefined,'state bad');err.setAttribute('role','status');
    const controls=el('div',undefined,'row');
    const label=el('label');label.append(document.createTextNode('Save the last '));const sel=document.createElement('select');sel.setAttribute('aria-label','Seconds to save');
    for(const n of [10,15,30,45,60,90,120]){if(n<=limits.max_capture_seconds){const o=document.createElement('option');o.value=String(n);o.textContent=n+' seconds';if(n===Math.min(30,limits.max_capture_seconds))o.selected=true;sel.append(o)}}
    label.append(sel);
    const save=el('button','Save moment');save.type='button';const stop=el('button','Stop recording','secondary');stop.type='button';
    controls.append(label,save,stop);const note=el('div',undefined,'state');note.setAttribute('role','status');note.setAttribute('aria-live','polite');
    box.append(head,info,err,controls,note);
    save.onclick=async()=>{const seconds=Number(sel.value),key=rec.id+':'+seconds;if(!pending.has(key))pending.set(key,(crypto.randomUUID?crypto.randomUUID():String(Date.now())+Math.random()).replace(/-/g,'').slice(0,40));
      save.disabled=true;say(note,'Saving the last '+seconds+' seconds…');
      try{const c=await api('POST','/api/live/recordings/'+rec.id+'/captures',{seconds,request_id:pending.get(key)});pending.delete(key);
        say(note,c.deduplicated?'That moment was already saved; no second copy was made.':'Saving '+Math.round(c.seconds)+' seconds ('+CAPTURE[c.state].toLowerCase()+'). It appears under Saved moments, then in Clip jobs.');refresh()}
      catch(e){say(note,(e.status?'Could not save: ':'Could not reach the dashboard (retrying uses the same request): ')+e.message,true)}finally{save.disabled=false}};
    stop.onclick=async()=>{if(!window.confirm('Stop this recording? Moments already queued are still saved, and you can save more from the buffer for a while.'))return;stop.disabled=true;
      try{await api('POST','/api/live/recordings/'+rec.id+'/stop');say(note,'Stopping…');refresh()}catch(e){say(note,'Could not stop: '+e.message,true);stop.disabled=false}};
    box._refs={title,badge,info,err,save,stop,note,sel};return box}
  function update(box,rec){
    const r=box._refs;let st=STATE[rec.state]||[rec.state,''];
    // an active recording whose recorder has gone is not being recorded: say so instead of showing a stale "Recording"
    if(['recording','reconnecting'].includes(rec.state)&&rec.recorder_alive===false)st=['Not recording: waiting for the recorder','bad'];
    r.title.textContent=rec.title;r.badge.textContent=st[0]+(rec.stop_requested&&rec.state!=='stopped'?' (stopping)':'');r.badge.className='badge '+st[1];r.badge.style.marginLeft='10px';r.badge.style.color=st[1]==='bad'?'#ffb8c2':'';
    const gaps=(rec.gaps||[]).length;r.info.textContent=Math.round(rec.buffered_seconds)+' s buffered ('+mmss(rec.media_seconds)+' recorded'+(rec.reconnects?', '+rec.reconnects+' reconnect'+(rec.reconnects===1?'':'s'):'')+(gaps?', '+gaps+' gap'+(gaps===1?'':'s'):'')+')'+(analysisLine(rec.analysis)?' — '+analysisLine(rec.analysis):'');
    r.err.textContent=rec.error||'';r.err.hidden=!rec.error;
    const active=['requested','recording','reconnecting'].includes(rec.state);r.stop.hidden=!active||rec.stop_requested;r.save.disabled=rec.segments===0;r.save.title=rec.segments===0?'Nothing has been recorded yet':''}
  function renderCaptures(list){
    const ul=$('liveCaptures');$('liveCapturesTitle').hidden=!list.length;ul.replaceChildren(...list.map(c=>{
      const li=el('li',(c.reason&&c.reason!=='manual'?c.reason+' · ':'')+Math.round(c.seconds)+' s · '+CAPTURE[c.state]+(c.error?': '+c.error:'')+(c.has_gap?' (the stream had a gap inside this moment)':''),c.state==='failed'?'bad':(c.state==='job_created'?'ok':''));return li}))}
  async function refresh(){
    try{const d=await api('GET','/api/live/status');
      say($('liveStatus'),d.recorder_online?'Recorder is running.':'The recorder is not running, so nothing is being recorded. Recordings you start now begin when it is.',!d.recorder_online);
      const seen=new Set();for(const rec of d.recordings){seen.add(rec.id);let box=cards.get(rec.id);if(!box){box=card(rec,d.limits);cards.set(rec.id,box);$('liveRecordings').append(box)}update(box,rec)}
      for(const [id,box] of cards)if(!seen.has(id)){box.remove();cards.delete(id)}renderCaptures(d.captures);renderCreators(d.creators||[])}
    catch(_){}}
  fetch('/api/account-groups').then(r=>r.ok?r.json():[]).then(groups=>{for(const g of groups){const o=document.createElement('option');o.value=g.id;o.textContent=g.name;$('creatorAccount').append(o)}}).catch(()=>{});
  $('creatorForm').onsubmit=async event=>{event.preventDefault();const b=$('creatorAdd');b.disabled=true;say($('creatorNote'),'Adding…');
    try{await api('POST','/api/live/creators',{name:$('creatorName').value.trim(),channel:$('creatorChannel').value.trim(),account_group_id:$('creatorAccount').value||null});
      say($('creatorNote'),'Added. Monitoring is off; turn it on for this creator when you want it.');$('creatorName').value='';$('creatorChannel').value='';refresh()}
    catch(e){say($('creatorNote'),'Could not add: '+e.message,true)}finally{b.disabled=false}};
  $('liveForm').onsubmit=async event=>{event.preventDefault();const b=$('liveStart');b.disabled=true;say($('liveNote'),'Starting…');
    try{const rec=await api('POST','/api/live/recordings',{source:$('liveSource').value.trim(),title:$('liveName').value.trim()||undefined});
      say($('liveNote'),(rec.deduplicated?'This stream is already being recorded.':'Recording requested.')+(rec.recorder_online===false?' The recorder is not running; it will start when it is.':''),rec.recorder_online===false);
      if(!rec.deduplicated){$('liveSource').value='';$('liveName').value=''}refresh()}
    catch(e){say($('liveNote'),'Could not start: '+e.message,true)}finally{b.disabled=false}};
  refresh();setInterval(refresh,3000);
})();
</script>"""
