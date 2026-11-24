"""The bounded editor uses the normal job, revision and review APIs."""
EDITOR_SCRIPT = r'''
function clipEditor(job,clip){
  const details=el('details',undefined,'clip-editor');details.append(el('summary','Edit clip'));
  const content=el('div');details.append(content);
  const note=el('p','Open to trim saved source words, change the hook or captions, and render a revision.','meta');content.append(note);
  let data=null,status=null,timer=null,busy=false,awaitingReview=false;
  const base='/api/clip-jobs/'+job.id+'/clips/'+clip.name;
  let form,rangesBox,hook,captions,template,framing,render,list,availability;
  const rows=[],nodes=new Map();
  const message=(text,bad=false)=>{note.textContent=text;note.className=bad?'state bad':'meta'};
  const field=(label,input,parent=form)=>{const box=el('label',label);input.setAttribute('aria-label',label);box.append(input);parent.append(box);return input};
  const initialEdit=()=>data.initial_edit||{ranges:data.anchor_ranges_us.map(([a,b])=>({start_us:a,end_us:b})),hook_title:clip.hook_title||'',captions:data.captions,caption_template:'default',framing:'auto'};
  const readEdit=()=>({ranges:rows.map(row=>({start_us:Math.round(Number(row.start.value)*1e6),end_us:Math.round(Number(row.end.value)*1e6)})),hook_title:hook.value,captions:captions.checked,caption_template:template.value,framing:framing.value});
  const validate=()=>{const edit=readEdit();const total=edit.ranges.reduce((n,r)=>n+r.end_us-r.start_us,0)/1e6;
    if(edit.ranges.some(r=>!Number.isFinite(r.start_us+r.end_us)||r.end_us-r.start_us<=50000||r.start_us<data.source_window_us[0]||r.end_us>data.source_window_us[1]))throw Error('Each range must be inside the source part and longer than 0.05 seconds.');
    if(total<data.minimum_seconds||total>data.maximum_seconds)throw Error('The edit must total '+data.minimum_seconds+'–'+data.maximum_seconds+' seconds.');return edit};
  function addRange(value){const row={};const box=el('fieldset',undefined,'editor-range');box.append(el('legend','Source range'));const grid=el('div',undefined,'editor-range-grid');box.append(grid);
    row.start=field('Start (source seconds)',el('input'),grid);row.end=field('End (source seconds)',el('input'),grid);
    for(const input of [row.start,row.end]){input.type='number';input.step='any';input.required=true;input.min=data.source_window_us[0]/1e6;input.max=data.source_window_us[1]/1e6}
    row.start.value=value.start_us/1e6;row.end.value=value.end_us/1e6;
    const wordState=el('p','','meta');wordState.setAttribute('role','status');
    const words=el('div',undefined,'editor-range-grid');
    const load=el('button','Choose saved words','secondary');load.type='button';
    load.onclick=async()=>{load.disabled=true;wordState.textContent='Loading saved words…';try{
      const a=Math.round(Number(row.start.value)*1e6),b=Math.round(Number(row.end.value)*1e6);const padding=b-a<=170000000?5000000:0;
      const start=Math.max(data.source_window_us[0],a-padding),end=Math.min(data.source_window_us[1],b+padding);
      const reply=await call('GET',base+'/words?start_us='+start+'&end_us='+end);words.replaceChildren();
      if(!reply.words.length){wordState.textContent='No saved words in this part. You can enter source times manually.';return}
      for(const [label,key,target] of [['Start on word','start_us',row.start],['End after word','end_us',row.end]]){
        const choose=el('select');choose.setAttribute('aria-label',label);const empty=el('option','Choose a word');empty.value='';choose.append(empty);
        reply.words.forEach((word,index)=>{const option=el('option',(word[key]/1e6).toFixed(3)+' · '+word.text);option.value=String(index);choose.append(option)});
        choose.onchange=()=>{if(choose.value!==''){target.value=reply.words[Number(choose.value)][key]/1e6;target.dispatchEvent(new Event('input',{bubbles:true}))}};field(label,choose,words)}
      wordState.textContent='Choose the exact opening or closing word. No new transcription is started.';
    }catch(error){wordState.textContent=error.message}finally{load.disabled=false}};
    const remove=el('button','Remove range','secondary');remove.type='button';remove.onclick=()=>{if(rows.length===1){wordState.textContent='Keep at least one source range.';return}rows.splice(rows.indexOf(row),1);box.remove()};
    const actions=el('div',undefined,'actions');actions.append(load,remove);box.append(actions,wordState,words);rows.push(row);rangesBox.append(box)
  }
  function syncButton(){if(render)render.disabled=busy||!status||!!status.pending_revision_id||status.retry_after_seconds>0||status.source_claimed}
  function showRevisions(next){
    status=next;syncButton();
    if(availability)availability.textContent=next.pending_revision_id?'A revision is pending. You can keep editing these inputs.':next.source_claimed?'The worker is preparing the selected final.':next.retry_after_seconds>0?'Wait '+next.retry_after_seconds+' seconds before another render.':'';
    if(!next.pending_revision_id&&next.revisions.some(r=>r.state==='ready')&&note.textContent.startsWith('Queued.'))message('A revision is ready. Preview it below, then choose whether to use it.');
    const keep=new Set(next.revisions.map(r=>r.id));for(const [id,node] of nodes)if(!keep.has(id)){node.box.remove();nodes.delete(id)}
    next.revisions.forEach((revision,index)=>{let node=nodes.get(revision.id);if(!node){
      const box=el('section',undefined,'editor-revision');box.dataset.revisionId=revision.id;const heading=el('h4','Revision '+(next.revisions.length-index));const state=el('p','','meta');state.setAttribute('role','status');
      const video=el('video');video.controls=true;video.preload='none';video.hidden=true;video.setAttribute('aria-label','Revision preview');
      const select=el('button','Use this revision','secondary');select.type='button';
      box.append(heading,state,video,select);node={box,state,video,select,url:null};nodes.set(revision.id,node);list.insertBefore(box,list.children[index]||null);
    }
    node.state.textContent=revision.failure_message||revision.job_state.replace(/_/g,' ');
    if(revision.video_url&&node.url!==revision.video_url){node.video.src=revision.video_url;node.video.hidden=false;node.url=revision.video_url}
    node.select.textContent=revision.selected?'Selected for review':'Use this revision';node.select.disabled=busy||revision.state!=='ready'||!revision.checksum_sha256||revision.selected||!!next.pending_revision_id||next.source_claimed;
    node.select.onclick=async()=>{busy=true;syncButton();node.select.disabled=true;message('Selecting this exact revision…');try{
      const result=await call('POST',base+'/revisions/'+revision.id+'/select',{expected_base_checksum:status.base_checksum,base_revision_id:status.base_revision_id,expected_selection_id:status.selection_id,expected_revision_checksum:revision.checksum_sha256});
      data.base_checksum=revision.checksum_sha256;data.base_revision_id=revision.id;awaitingReview=true;
      const parent=details.closest('.job'),old=parent.querySelector('.clip-review');
      if(old){const values=[...old.querySelectorAll('select,textarea')].map(input=>input.value),open=old.open;const fresh=clipReview({...job,selection_id:result.selection_id});[...fresh.querySelectorAll('select,textarea')].forEach((input,i)=>{input.value=values[i]||''});old.replaceWith(fresh);fresh.open=open}
      message('Selected. The worker will prepare its metadata; review the new video and thumbnail below.');
    }catch(error){message(error.message,true)}finally{busy=false;await refresh()}}
    });
    if(!next.revisions.length&&!list.querySelector('.editor-empty'))list.append(el('p','No revisions yet. Your original stays unchanged.','editor-empty meta'));
    if(next.revisions.length)list.querySelector('.editor-empty')?.remove();
    if(next.source_failure_message)message(next.source_failure_message,true);
    if(awaitingReview&&next.source_job_state==='publication_approval_required'&&!next.source_claimed){awaitingReview=false;const review=details.closest('.job').querySelector('.clip-review');if(review?.open)review.refreshThumbnail?.()}
  }
  async function refresh(){if(!details.isConnected)return;try{showRevisions(await call('GET',base+'/revisions'))}catch(error){message('Could not refresh revisions: '+error.message,true);if(render)render.disabled=true}finally{clearTimeout(timer);if(details.open)timer=setTimeout(refresh,5000)}}
  async function open(){content.replaceChildren(note);rows.length=0;nodes.clear();message('Loading the saved clip…');try{
    data=await call('POST',base+'/editor',{});form=el('form');rangesBox=el('div');form.append(rangesBox);
    const initial=initialEdit();initial.ranges.forEach(addRange);
    const add=el('button','Add source range','secondary');add.type='button';add.onclick=()=>addRange({start_us:data.anchor_ranges_us[0][0],end_us:Math.min(data.anchor_ranges_us[0][0]+3000000,data.source_window_us[1])});form.append(add);
    hook=field('On-screen hook',el('textarea'));hook.maxLength=120;hook.value=initial.hook_title;
    captions=el('input');captions.type='checkbox';captions.checked=initial.captions;field('Burn in captions',captions);
    template=field('Caption style',el('select'));for(const name of ['default','hormozi','mrbeast','minimal','tiktok','neon','podcast']){const option=el('option',name[0].toUpperCase()+name.slice(1));option.value=name;template.append(option)}template.value=initial.caption_template;
    framing=field('Framing',el('select'));for(const [value,label] of [['auto','Automatic'],['center','Center crop']]){const option=el('option',label);option.value=value;framing.append(option)}framing.value=initial.framing;
    render=el('button','Render revision');render.type='submit';availability=el('p','','meta');availability.setAttribute('role','status');form.append(availability);form.append(el('p','Total '+data.minimum_seconds+'–'+data.maximum_seconds+' seconds. Rendering starts only when you press this button.','meta'),render);
    form.onsubmit=async event=>{event.preventDefault();if(!form.reportValidity())return;busy=true;syncButton();try{const edit=validate();message('Queuing the revision…');const result=await call('POST',base+'/revisions',{expected_base_checksum:data.base_checksum,base_revision_id:data.base_revision_id,edit});message(result.repeated?'This exact edit already has a revision; check its status below.':'Queued. The worker will render this revision.')}catch(error){message(error.message,true)}finally{busy=false;await refresh()}};
    form.oninput=()=>message('Changes are not rendered. Render a revision to preview them.');
    list=el('div',undefined,'editor-revisions');content.append(form,el('h3','Revisions'),list);showRevisions(data.status);message('Adjust the source ranges or choose saved words. Original clips stay unchanged.');refresh();
  }catch(error){data=null;message(error.message,true);const retry=el('button','Retry opening editor','secondary');retry.type='button';retry.onclick=()=>{retry.remove();open()};content.append(retry)}}
  details.addEventListener('toggle',()=>{if(details.open){if(data)refresh();else open()}else clearTimeout(timer)});
  return details;
}
'''
