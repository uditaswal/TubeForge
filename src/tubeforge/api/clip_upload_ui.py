"""The "Clip a local recording" panel for the Clips page (uses the page's own classes and helpers)."""

CLIP_UPLOAD_SCRIPT = r"""<script>
(() => {
  const jobsPanel=document.querySelector('[aria-labelledby="jobsTitle"]'); if(!jobsPanel)return;
  const KEY='tubeforge.clipUpload', ACCEPT='.mp4,.mov,.mkv,.webm,.m4v,video/*';
  const panel=document.createElement('section');panel.className='panel';panel.id='uploadPanel';panel.setAttribute('aria-labelledby','uploadTitle');
  panel.innerHTML='<h2 id="uploadTitle">Clip a local recording</h2><p class="sub">Upload a video from this computer. It is sent in parts, so a dropped connection can be resumed by choosing the same file again.</p>'
   +'<form id="uploadForm" class="clip-form"><label>Recording<input id="uploadFile" type="file" accept="'+ACCEPT+'" required></label>'
   +'<div class="row"><label>Clips<input id="uploadCount" type="number" min="1" max="12" value="3" required></label>'
   +'<label>Longest clip (seconds)<input id="uploadLength" type="number" min="10" max="900" value="60" required></label>'
   +'<label class="checkbox"><input id="uploadCaptions" type="checkbox" checked> Captions</label></div>'
   +'<label>What should the AI look for? (optional)<textarea id="uploadGuidance" rows="2" maxlength="1000"></textarea></label>'
   +'<div class="row"><button id="uploadStart" type="submit">Upload and make clips</button><button id="uploadCancel" type="button" class="secondary" hidden>Cancel upload</button></div>'
   +'<progress id="uploadBar" max="100" value="0" hidden style="width:100%"></progress><div id="uploadState" class="state" role="status" aria-live="polite"></div></form>';
  jobsPanel.before(panel);
  const $=id=>panel.querySelector('#'+id), say=(t,bad)=>{$('uploadState').textContent=t;$('uploadState').className='state'+(bad?' bad':'')};
  const csrf=()=>decodeURIComponent((document.cookie.match(/(?:^|; )tubeforge_csrf=([^;]+)/)||[])[1]||'');
  let controller=null, session=null, running=false;
  const mb=n=>(n/1e6).toFixed(n>1e8?0:1)+' MB';
  const remember=v=>{try{v?localStorage.setItem(KEY,JSON.stringify(v)):localStorage.removeItem(KEY)}catch(_){}};
  const recall=()=>{try{return JSON.parse(localStorage.getItem(KEY)||'null')}catch(_){return null}};
  async function api(method,path,body,raw,extra){const r=await fetch(path,{method,signal:controller?controller.signal:undefined,headers:{...(raw?{}:{'content-type':'application/json'}),'x-csrf-token':csrf(),...(extra||{})},body:raw?body:(body===undefined?undefined:JSON.stringify(body))});
    if(r.status===401){location.assign('/login');throw Error('Sign in again.')}
    let data={};try{data=await r.json()}catch(_){}
    if(!r.ok){const e=Error(typeof data.detail==='string'?data.detail:'Request failed ('+r.status+').');e.status=r.status;throw e}return data}
  async function sha(buffer){const d=await crypto.subtle.digest('SHA-256',buffer);return [...new Uint8Array(d)].map(b=>b.toString(16).padStart(2,'0')).join('')}
  function busy(on){running=on;$('uploadStart').disabled=on;$('uploadFile').disabled=on;$('uploadCancel').hidden=!on;$('uploadBar').hidden=!on&&$('uploadBar').value===0}
  async function sendPart(file,index){
    const start=index*session.chunk_bytes, buffer=await file.slice(start,Math.min(start+session.chunk_bytes,file.size)).arrayBuffer(), hash=await sha(buffer);
    for(let attempt=1;;attempt++){try{return await api('PUT','/api/clip-uploads/'+session.id+'/parts/'+index,buffer,true,{'content-type':'application/octet-stream','x-chunk-sha256':hash})}
      catch(error){if(error.name==='AbortError'||attempt>=3||(error.status&&error.status<500&&error.status!==408))throw error;await new Promise(r=>setTimeout(r,800*attempt))}}}
  async function sendAll(file){
    let state=await api('GET','/api/clip-uploads/'+session.id), have=new Set(state.received_parts), done=state.received_bytes;
    $('uploadBar').hidden=false;
    for(let i=0;i<session.total_chunks;i++){
      if(have.has(i)){continue}
      await sendPart(file,i);have.add(i);done=Math.min(file.size,done+Math.min(session.chunk_bytes,file.size-i*session.chunk_bytes));
      $('uploadBar').value=Math.round(100*done/file.size);say('Uploading '+file.name+': '+Math.round(100*done/file.size)+'% ('+mb(done)+' of '+mb(file.size)+')')}
    return have.size}
  async function run(file){
    busy(true);controller=new AbortController();
    try{
      const saved=recall();let resumed=false;
      if(saved&&saved.name===file.name&&saved.size===file.size&&saved.modified===file.lastModified){
        try{const s=await api('GET','/api/clip-uploads/'+saved.id);if(s.state==='open'){session=s;resumed=true}}catch(_){}}
      if(!resumed){session=await api('POST','/api/clip-uploads',{filename:file.name,size_bytes:file.size});remember({id:session.id,name:file.name,size:file.size,modified:file.lastModified})}
      say((resumed?'Resuming ':'Starting ')+file.name+'…');
      await sendAll(file);
      say('Checking the video and queuing the clips…');
      let result;
      for(let attempt=0;;attempt++){try{result=await api('POST','/api/clip-uploads/'+session.id+'/finish',{clip_count:Number($('uploadCount').value),max_duration_seconds:Number($('uploadLength').value),captions_enabled:$('uploadCaptions').checked,guidance:$('uploadGuidance').value.trim()||null});break}
        catch(error){if(error.status===409&&/part/.test(error.message)&&attempt<2){await sendAll(file);continue}throw error}}
      remember(null);$('uploadBar').value=100;
      const d=result.duration_seconds,len=d<120?Math.round(d)+' s':Math.round(d/60)+' min';say('Uploaded. A clip job is queued for this '+len+' video; follow it under Clip jobs.');
      if(window.loadJobs)window.loadJobs();
    }catch(error){
      if(error.name==='AbortError'){say('Upload cancelled.')}
      else if(error.status===422){remember(null);say(error.message,true)}
      else{const text=(error instanceof TypeError||/failed to fetch|networkerror|load failed/i.test(error.message||''))?'The connection dropped.':(error.message||'The upload stopped.');say(text+' Choose the same file again to resume from where it stopped.',true)}
    }finally{controller=null;busy(false);if($('uploadBar').value===0)$('uploadBar').hidden=true}}
  $('uploadForm').onsubmit=event=>{event.preventDefault();const file=$('uploadFile').files[0];if(file&&!running)run(file)};
  $('uploadFile').onchange=()=>{const file=$('uploadFile').files[0],saved=recall();$('uploadBar').value=0;$('uploadBar').hidden=true;
    if(file&&saved&&saved.name===file.name&&saved.size===file.size&&saved.modified===file.lastModified)say('An earlier upload of this file was interrupted; Upload will resume it.');else say('')};
  $('uploadCancel').onclick=async()=>{const id=session&&session.id;if(controller)controller.abort();remember(null);if(id){try{controller=null;await api('DELETE','/api/clip-uploads/'+id)}catch(_){}}$('uploadBar').value=0;$('uploadBar').hidden=true;say('Upload cancelled; nothing was kept.')};
})();
</script>"""
