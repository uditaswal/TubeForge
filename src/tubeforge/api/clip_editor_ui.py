"""The bounded editor uses the normal job, revision and review APIs."""
EDITOR_SCRIPT = r'''
function clipEditor(job,clip){
  const details=el('details',undefined,'clip-editor');details.append(el('summary','Edit clip'));
  const content=el('div');details.append(content);
  const note=el('p','Open to trim saved source words, change the hook or captions, and render a revision.','meta');content.append(note);
  let data=null,status=null,timer=null,busy=false,awaitingReview=false;
  const base='/api/clip-jobs/'+job.id+'/clips/'+clip.name;
  let form,rangesBox,hook,captions,template,framing,render,list,availability,capLang,capSource;
  const rows=[],nodes=new Map();
  const message=(text,bad=false)=>{note.textContent=text;note.className=bad?'state bad':'meta'};
  const field=(label,input,parent=form)=>{const box=el('label',label);input.setAttribute('aria-label',label);box.append(input);parent.append(box);return input};
  const initialEdit=()=>data.initial_edit||{ranges:data.anchor_ranges_us.map(([a,b])=>({start_us:a,end_us:b})),hook_title:clip.hook_title||'',captions:data.captions,caption_template:'default',framing:'auto'};
  const gp={accepted:null,on:true,rect:{x:.72,y:.04,w:.26,h:.3},hide:true,proposal:null,frame:false,dirty:false};
  const readEdit=()=>({ranges:rows.map(row=>({start_us:Math.round(Number(row.start.value)*1e6),end_us:Math.round(Number(row.end.value)*1e6)})),hook_title:hook.value,captions:captions.checked,caption_template:template.value,framing:framing.value,...(framing.value==='gameplay'?{framing_spec:gpSpec()}:{}),...(capLang.value!=='original'?{caption_language:capLang.value,caption_source_language:capSource.value}:{})});
  const gpSpec=()=>{if(!gp.accepted)throw Error('Accept the gameplay crop first (or choose a different framing).');return gp.accepted};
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

  function gameplayPanel(initial){
    const box=el('fieldset',undefined,'gameplay-panel');box.append(el('legend','Gameplay layout'));box.hidden=framing.value!=='gameplay';
    const state=el('p','','meta');state.setAttribute('role','status');state.setAttribute('aria-live','polite');
    const stage=el('div');stage.style.cssText='position:relative;max-width:560px;background:var(--tf-input);border:1px solid var(--tf-line);border-radius:8px;overflow:hidden;touch-action:none';
    const img=el('img');img.alt='Source frame to place the camera crop on';img.style.cssText='display:block;width:100%;height:auto;min-height:120px';img.hidden=true;
    const rectEl=el('div');rectEl.tabIndex=0;rectEl.setAttribute('role','group');rectEl.setAttribute('aria-label','Camera crop. Arrow keys move it, Alt plus arrows resize it.');rectEl.style.cssText='position:absolute;border:2px solid #4fd1c5;box-shadow:0 0 0 9999px rgba(0,0,0,.45);cursor:move;outline-offset:2px';
    const proposalEl=el('div');proposalEl.style.cssText='position:absolute;border:2px dashed #f6c453;pointer-events:none';proposalEl.hidden=true;
    stage.append(img,proposalEl,rectEl);
    const cameraOn=el('input');cameraOn.type='checkbox';cameraOn.checked=true;
    const hide=el('input');hide.type='checkbox';hide.checked=true;
    const nums={};const grid=el('div',undefined,'editor-range-grid');
    for(const [key,label] of [['x','Camera left (%)'],['y','Camera top (%)'],['w','Camera width (%)'],['h','Camera height (%)']]){const input=el('input');input.type='number';input.step='0.5';input.min='0';input.max='100';nums[key]=field(label,input,grid)}
    const detect=el('button','Look for a camera','secondary');detect.type='button';
    const useProposal=el('button','Use the proposed crop','secondary');useProposal.type='button';useProposal.hidden=true;
    const reset=el('button','Reset crop','secondary');reset.type='button';
    const accept=el('button','Accept this layout');accept.type='button';
    const accepted=el('p','','meta');accepted.setAttribute('role','status');
    const clamp=()=>{const r=gp.rect;r.w=Math.min(1,Math.max(.04,r.w));r.h=Math.min(1,Math.max(.04,r.h));r.x=Math.min(1-r.w,Math.max(0,r.x));r.y=Math.min(1-r.h,Math.max(0,r.y))};
    const paint=()=>{clamp();for(const [element,r] of [[rectEl,gp.rect],[proposalEl,gp.proposal]]){if(!r)continue;element.style.left=r.x*100+'%';element.style.top=r.y*100+'%';element.style.width=r.w*100+'%';element.style.height=r.h*100+'%'}
      rectEl.hidden=!gp.on||!gp.frame;for(const key of Object.keys(nums)){nums[key].value=(gp.rect[key]*100).toFixed(1);nums[key].disabled=!gp.on}
      detect.disabled=!gp.frame;useProposal.hidden=!gp.proposal;proposalEl.hidden=!gp.proposal||!gp.frame;hide.disabled=!gp.on;
      const same=gp.accepted&&JSON.stringify(gp.accepted)===JSON.stringify(current());accepted.textContent=!gp.accepted?'Not accepted yet. Rendering with this framing needs an accepted layout.':same?'Accepted. The next render uses exactly this layout.':'You changed the layout after accepting it. Press Accept to use the new one; a render now would use the older accepted layout.';
      accepted.className=!gp.accepted||!same?'state bad':'meta'};
    const current=()=>gp.on?{camera:{x:+gp.rect.x.toFixed(4),y:+gp.rect.y.toFixed(4),w:+gp.rect.w.toFixed(4),h:+gp.rect.h.toFixed(4)},hide_camera_in_gameplay:gp.hide}:{hide_camera_in_gameplay:gp.hide};
    for(const key of Object.keys(nums))nums[key].oninput=()=>{const v=Number(nums[key].value);if(Number.isFinite(v)){gp.rect[key]=v/100;gp.dirty=true;paint()}};
    cameraOn.onchange=()=>{gp.on=cameraOn.checked;gp.dirty=true;paint()};hide.onchange=()=>{gp.hide=hide.checked;paint()};
    field('Show a camera panel above the gameplay',cameraOn,box);field('Blur the camera area inside the gameplay view',hide,box);
    rectEl.onkeydown=event=>{const step=event.shiftKey?.0025:.01,key=event.key,d={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[key];if(!d)return;event.preventDefault();
      if(event.altKey){gp.rect.w+=d[0]*step;gp.rect.h+=d[1]*step}else{gp.rect.x+=d[0]*step;gp.rect.y+=d[1]*step}gp.dirty=true;paint()};
    let drag=null;rectEl.onpointerdown=event=>{drag={x:event.clientX,y:event.clientY,r:{...gp.rect}};rectEl.setPointerCapture(event.pointerId);rectEl.focus()};
    rectEl.onpointermove=event=>{if(!drag)return;const b=stage.getBoundingClientRect();gp.rect.x=drag.r.x+(event.clientX-drag.x)/b.width;gp.rect.y=drag.r.y+(event.clientY-drag.y)/b.height;gp.dirty=true;paint()};
    rectEl.onpointerup=()=>{drag=null};
    reset.onclick=()=>{gp.rect={x:.72,y:.04,w:.26,h:.3};gp.dirty=false;paint();state.textContent='Crop reset. Nothing is saved until you accept it.'};
    useProposal.onclick=()=>{if(gp.dirty&&!confirm('Replace the crop you adjusted with the proposal?'))return;gp.rect={...gp.proposal};gp.on=true;cameraOn.checked=true;gp.dirty=false;paint();state.textContent='Proposed crop loaded. Check it, then accept.'};
    accept.onclick=()=>{if(gp.on&&(gp.rect.w<.04||gp.rect.h<.04)){state.textContent='The camera crop is too small.';return}gp.accepted=current();paint();state.textContent=gp.on?'Layout accepted with your camera crop.':'Layout accepted without a camera panel.'};
    async function loadFrame(){state.textContent='Loading a source frame…';try{const ranges=rows.map(row=>[Number(row.start.value),Number(row.end.value)]).filter(r=>Number.isFinite(r[0]+r[1])&&r[1]>r[0]);const middle=ranges.length?(ranges[0][0]+ranges[0][1])/2:data.source_window_us[0]/1e6;
      const response=await fetch(base+'/source-frame?t_us='+Math.round(middle*1e6),{headers:{'x-csrf-token':csrf()}});if(!response.ok){const body=await response.json().catch(()=>({}));throw Error(body.detail||'No source frame is available.')}
      const blob=await response.blob();img.src=URL.createObjectURL(blob);img.hidden=false;gp.frame=true;state.textContent='Place the camera crop on the camera, or press Look for a camera. Original clips stay unchanged.';paint()}
    catch(error){gp.frame=false;img.hidden=true;state.textContent=error.message+' You can still accept the layout without a camera panel.';cameraOn.checked=false;gp.on=false;paint()}}
    detect.onclick=async()=>{detect.disabled=true;state.textContent='Looking for a camera in the source. This runs on this machine and can take a minute…';gp.proposal=null;try{
      const ranges=rows.map(row=>[Math.round(Number(row.start.value)*1e6),Math.round(Number(row.end.value)*1e6)]);const result=await call('POST',base+'/camera-detection',{ranges_us:ranges});
      const why=(result.reasons||[]).join(' ');
      if(result.camera&&(result.outcome==='camera'||result.outcome==='possible')){gp.proposal=result.camera;state.textContent=(result.outcome==='camera'?'Camera found':'A camera may be here')+' (confidence '+Math.round(result.confidence*100)+'%). The dashed box is the proposal; it is not applied. '+why}
      else if(result.outcome==='unavailable')state.textContent='Camera detection is unavailable: '+why;
      else state.textContent='No webcam found. '+why+' Draw one yourself, or accept the layout without a camera panel.'}
    catch(error){state.textContent='Camera detection failed: '+error.message+' You can still place the crop yourself.'}finally{paint()}};
    const actions=el('div',undefined,'actions');actions.append(detect,useProposal,reset,accept);
    box.append(state,stage,grid,actions,accepted);framing.parentElement.after(box);
    framing.addEventListener('change',()=>{box.hidden=framing.value!=='gameplay';if(!box.hidden&&!gp.frame&&!box.dataset.tried){box.dataset.tried='1';loadFrame()}});
    if(initial.framing==='gameplay'&&initial.framing_spec){gp.accepted=initial.framing_spec;gp.on=!!initial.framing_spec.camera;cameraOn.checked=gp.on;gp.hide=initial.framing_spec.hide_camera_in_gameplay!==false;hide.checked=gp.hide;if(initial.framing_spec.camera)gp.rect={...initial.framing_spec.camera};box.dataset.tried='1';loadFrame()}
    paint();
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
    capLang=field('Caption language',el('select'));for(const [value,label] of [['original','Original words'],['romanized','Romanized (Latin letters)'],['english','English translation']]){const option=el('option',label);option.value=value;capLang.append(option)}capLang.value=initial.caption_language||'original';
    capSource=field('Spoken language',el('select'));for(const [value,label] of [['hi','Hindi'],['ar','Arabic'],['en','English']]){const option=el('option',label);option.value=value;capSource.append(option)}capSource.value=initial.caption_source_language||'hi';
    const capNote=el('p','','meta');capNote.setAttribute('role','status');capNote.setAttribute('aria-live','polite');capLang.parentElement.after(capNote);
    const syncCaption=()=>{capSource.parentElement.hidden=capLang.value==='original';const asks=capLang.value==='romanized'||(capLang.value==='english'&&capSource.value!=='en');capNote.hidden=capLang.value==='original';capNote.textContent=asks?'This uses one AI call from the clip allowance and shows the result line by line. It needs your review (names, meaning, pronunciation) and cannot be previewed before rendering. Hindi and Arabic only.':capLang.value==='english'?'English speech is shown as written, line by line. No AI call.':''};capLang.onchange=syncCaption;capSource.onchange=syncCaption;syncCaption();
    template=field('Caption style',el('select'));for(const name of ['default','hormozi','mrbeast','minimal','tiktok','neon','podcast']){const option=el('option',name[0].toUpperCase()+name.slice(1));option.value=name;template.append(option)}template.value=initial.caption_template;
    framing=field('Framing',el('select'));for(const [value,label] of [['auto','Automatic'],['center','Center crop'],['gameplay','Gameplay with camera view']]){const option=el('option',label);option.value=value;framing.append(option)}framing.value=initial.framing;
    gameplayPanel(initial);
    render=el('button','Render revision');render.type='submit';availability=el('p','','meta');availability.setAttribute('role','status');form.append(availability);form.append(el('p','Total '+data.minimum_seconds+'–'+data.maximum_seconds+' seconds. Rendering starts only when you press this button.','meta'),render);
    form.onsubmit=async event=>{event.preventDefault();if(!form.reportValidity())return;busy=true;syncButton();try{const edit=validate();message('Queuing the revision…');const result=await call('POST',base+'/revisions',{expected_base_checksum:data.base_checksum,base_revision_id:data.base_revision_id,edit});message(result.repeated?'This exact edit already has a revision; check its status below.':'Queued. The worker will render this revision.')}catch(error){message(error.message,true)}finally{busy=false;await refresh()}};
    form.oninput=()=>message('Changes are not rendered. Render a revision to preview them.');
    list=el('div',undefined,'editor-revisions');content.append(form,el('h3','Revisions'),list);showRevisions(data.status);message('Adjust the source ranges or choose saved words. Original clips stay unchanged.');refresh();
  }catch(error){data=null;message(error.message,true);const retry=el('button','Retry opening editor','secondary');retry.type='button';retry.onclick=()=>{retry.remove();open()};content.append(retry)}}
  details.addEventListener('toggle',()=>{if(details.open){if(data)refresh();else open()}else clearTimeout(timer)});
  return details;
}
'''
