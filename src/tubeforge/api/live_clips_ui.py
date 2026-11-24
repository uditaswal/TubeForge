"""The "Live clipping" panel for the Clips page: start and stop a recording, save the last N seconds, watch captures.

It refreshes silently every few seconds and updates cards in place, so a chosen length, typed text and focus survive.
"""

LIVE_CLIPS_SCRIPT = r"""<script>
(() => {
  const jobsPanel=document.querySelector('[aria-labelledby="jobsTitle"]'); if(!jobsPanel)return;
  const panel=document.createElement('section');panel.className='panel';panel.id='livePanel';panel.setAttribute('aria-labelledby','liveTitle');
  panel.innerHTML='<h2 id="liveTitle">Live clipping</h2><p class="sub">Record a live stream into a rolling buffer on this machine, then save the last moments as clips. Saving a moment makes a normal clip job: it does not approve or publish anything.</p>'
   +'<div id="liveStatus" class="state" role="status" aria-live="polite"></div>'
   +'<form id="liveForm" class="clip-form"><label>Live stream link<input id="liveSource" type="url" required maxlength="2000" placeholder="https://… (HLS .m3u8 or direct stream)" autocomplete="off"></label>'
   +'<label>Name (optional)<input id="liveName" maxlength="200" placeholder="e.g. Friday stream"></label>'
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
    r.title.textContent=rec.title;r.badge.textContent=st[0]+(rec.stop_requested&&rec.state!=='stopped'?' (stopping)':'');r.badge.className='badge '+st[1];r.badge.style.marginLeft='10px';
    const gaps=(rec.gaps||[]).length;r.info.textContent=Math.round(rec.buffered_seconds)+' s buffered ('+mmss(rec.media_seconds)+' recorded'+(rec.reconnects?', '+rec.reconnects+' reconnect'+(rec.reconnects===1?'':'s'):'')+(gaps?', '+gaps+' gap'+(gaps===1?'':'s'):'')+')';
    r.err.textContent=rec.error||'';r.err.hidden=!rec.error;
    const active=['requested','recording','reconnecting'].includes(rec.state);r.stop.hidden=!active||rec.stop_requested;r.save.disabled=rec.segments===0;r.save.title=rec.segments===0?'Nothing has been recorded yet':''}
  function renderCaptures(list){
    const ul=$('liveCaptures');$('liveCapturesTitle').hidden=!list.length;ul.replaceChildren(...list.map(c=>{
      const li=el('li',(c.reason&&c.reason!=='manual'?c.reason+' · ':'')+Math.round(c.seconds)+' s · '+CAPTURE[c.state]+(c.error?': '+c.error:'')+(c.has_gap?' (the stream had a gap inside this moment)':''),c.state==='failed'?'bad':(c.state==='job_created'?'ok':''));return li}))}
  async function refresh(){
    try{const d=await api('GET','/api/live/status');
      say($('liveStatus'),d.recorder_online?'Recorder is running.':'The recorder is not running, so nothing is being recorded. Recordings you start now begin when it is.',!d.recorder_online);
      const seen=new Set();for(const rec of d.recordings){seen.add(rec.id);let box=cards.get(rec.id);if(!box){box=card(rec,d.limits);cards.set(rec.id,box);$('liveRecordings').append(box)}update(box,rec)}
      for(const [id,box] of cards)if(!seen.has(id)){box.remove();cards.delete(id)}renderCaptures(d.captures)}
    catch(_){}}
  $('liveForm').onsubmit=async event=>{event.preventDefault();const b=$('liveStart');b.disabled=true;say($('liveNote'),'Starting…');
    try{const rec=await api('POST','/api/live/recordings',{source:$('liveSource').value.trim(),title:$('liveName').value.trim()||undefined});
      say($('liveNote'),(rec.deduplicated?'This stream is already being recorded.':'Recording requested.')+(rec.recorder_online===false?' The recorder is not running; it will start when it is.':''),rec.recorder_online===false);
      if(!rec.deduplicated){$('liveSource').value='';$('liveName').value=''}refresh()}
    catch(e){say($('liveNote'),'Could not start: '+e.message,true)}finally{b.disabled=false}};
  refresh();setInterval(refresh,3000);
})();
</script>"""
