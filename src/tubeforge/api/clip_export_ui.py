"""Selection and "Download selected" for finished clips on the Clips page.

The page calls ``window.clipExportDecorate(card, job, clip)`` for every clip card it draws (one line in ``clips_ui.py``).
Selections live here, keyed by job, clip name and checksum, so the page's background refresh never loses them; a clip whose
file changed (new checksum) or whose job disappeared is unselected after the refresh and the operator is told.
"""

CLIP_EXPORT_SCRIPT = r"""<script>
(() => {
  const jobs=document.querySelector('#clipJobs'), panel=jobs&&jobs.closest('section.panel'); if(!jobs||!panel)return;
  const selected=new Map(), rendered=new Set();
  const bar=document.createElement('div');bar.id='exportBar';bar.style.cssText='display:flex;flex-wrap:wrap;align-items:center;gap:8px 12px;margin:10px 0 6px';bar.setAttribute('role','group');bar.setAttribute('aria-label','Download selected clips');
  bar.innerHTML='<button id="exportGo" type="button" disabled>Download selected</button><button id="exportClear" type="button" class="secondary" disabled>Clear selection</button><span id="exportCount" class="sub" aria-live="polite" style="white-space:nowrap">No clips selected.</span>';
  const note=document.createElement('div');note.id='exportState';note.className='state';note.setAttribute('role','status');note.setAttribute('aria-live','polite');
  panel.querySelector('h2').after(bar,note);
  const $=id=>bar.querySelector('#'+id); let busy=false;
  const csrf=()=>decodeURIComponent((document.cookie.match(/(?:^|; )tubeforge_csrf=([^;]+)/)||[])[1]||'');
  const say=(text,bad)=>{note.textContent=text;note.className='state'+(bad?' bad':'')};
  const mb=n=>n>=1e8?Math.round(n/1e6)+' MB':(n/1e6).toFixed(1)+' MB';
  function refreshBar(){const n=selected.size;$('exportCount').textContent=n?n+(n===1?' clip selected.':' clips selected.'):'No clips selected.';$('exportGo').disabled=busy||!n;$('exportClear').disabled=busy||!n;
    $('exportGo').textContent=busy?'Preparing…':(n?'Download selected ('+n+')':'Download selected')}
  window.clipExportDecorate=(card,job,clip)=>{
    if(!clip.checksum_sha256||!clip.name)return;
    const revision=clip.selected_revision&&clip.selected_revision.checksum_sha256?clip.selected_revision:null;
    const options=revision?[{kind:'revision',artifact:revision.artifact,checksum:revision.checksum_sha256,text:'Selected revision'},{kind:'original',artifact:clip.name,checksum:clip.checksum_sha256,text:'Original clip'}]:[{kind:'original',artifact:clip.name,checksum:clip.checksum_sha256,text:'Original clip'}];
    const keyOf=o=>job.id+':'+o.artifact+':'+o.checksum;options.forEach(o=>rendered.add(keyOf(o)));
    const label=document.createElement('label');label.className='checkbox';const box=document.createElement('input');box.type='checkbox';box.dataset.exportKey=keyOf(options[0]);
    const pick=document.createElement('select');pick.setAttribute('aria-label','Which version of clip '+clip.index+' to download');pick.hidden=options.length<2;
    options.forEach((o,i)=>{const option=document.createElement('option');option.value=String(i);option.textContent=o.text;pick.append(option)});
    const current=()=>options[Number(pick.value)];
    const title='Clip '+clip.index+' · '+(clip.hook_title||'Untitled');
    const sync=()=>{box.checked=selected.has(keyOf(current()));box.dataset.exportKey=keyOf(current());box.setAttribute('aria-label','Select '+current().text.toLowerCase()+' of clip '+clip.index+' ('+(clip.hook_title||'untitled')+') of job '+job.short_id+' for download')};
    box.onchange=()=>{for(const o of options)selected.delete(keyOf(o));if(box.checked){const o=current();selected.set(keyOf(o),{job_id:job.id,artifact:o.artifact,checksum_sha256:o.checksum,label:title+' ('+o.text.toLowerCase()+')'})}say('');refreshBar()};
    pick.onchange=()=>{const was=box.checked;for(const o of options)selected.delete(keyOf(o));sync();if(was){box.checked=true;box.onchange()}};
    sync();label.append(box,document.createTextNode(revision?' Select version ':' Select'),pick);
    const actions=card.querySelector('.actions');if(actions)actions.prepend(label);else card.append(label)};
  // After each background refresh, drop selections whose clip is no longer on the page unchanged, and say so.
  new MutationObserver(()=>{
    const gone=[...selected.keys()].filter(k=>!rendered.has(k));
    if(gone.length){gone.forEach(k=>selected.delete(k));say(gone.length+(gone.length===1?' selected clip changed or was removed, so it was unselected.':' selected clips changed or were removed, so they were unselected.'),true)}
    rendered.clear();refreshBar()}).observe(jobs,{childList:true});
  $('exportClear').onclick=()=>{selected.clear();jobs.querySelectorAll('input[data-export-key]').forEach(b=>{b.checked=false});say('');refreshBar()};
  $('exportGo').onclick=async()=>{
    if(busy||!selected.size)return;busy=true;refreshBar();const items=[...selected.values()].map(({job_id,artifact,checksum_sha256})=>({job_id,artifact,checksum_sha256}));
    say('Preparing a ZIP of '+items.length+(items.length===1?' clip…':' clips…'));
    try{
      const r=await fetch('/api/clip-exports',{method:'POST',headers:{'content-type':'application/json','x-csrf-token':csrf()},body:JSON.stringify({items})});
      if(r.status===401){location.assign('/login');return}
      let data={};try{data=await r.json()}catch(_){}
      if(!r.ok)throw Error(typeof data.detail==='string'?data.detail:Array.isArray(data.detail)?'Check the selection and try again.':'The ZIP could not be prepared ('+r.status+').');
      const a=document.createElement('a');a.href=data.download_url;a.download=data.filename;a.hidden=true;document.body.append(a);a.click();a.remove();
      say('ZIP prepared: '+data.count+(data.count===1?' clip, ':' clips, ')+mb(data.bytes)+(data.duplicates_ignored?' ('+data.duplicates_ignored+' repeated selection ignored)':'')+'. Your browser is downloading '+data.filename+'; if nothing arrives, select the clips and try again.');
    }catch(error){say('Could not prepare the ZIP: '+error.message,true)}
    finally{busy=false;refreshBar()}};
})();
</script>"""
