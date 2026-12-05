"""Shared style-preset selector for Batch import, the New generation form and the series profile form.

Reads GET /api/style-presets (see docs/style-presets.md) and GET /api/batch-queue/presets (which pipelines can be chosen
today). Choosing nothing keeps today's behaviour: the selector's value is then the empty string and callers send nothing.
"""
STYLE_PICKER_SCRIPT = r'''<style>
.style-picker{display:grid;gap:6px;min-width:0;max-width:100%}
.style-picker select{width:100%;max-width:100%;min-width:0;text-overflow:ellipsis;min-height:44px;line-height:1.35;padding-block:9px}
.style-picker label{display:grid;gap:4px;margin:0}
.style-picker .style-note{margin:0;font-size:12px;line-height:1.5;color:var(--tf-muted);max-width:var(--tf-form)}
.style-picker .style-note strong{color:var(--tf-text);font-weight:500}
.style-picker .style-note .audio{display:block}
.style-picker .style-unavail{margin:0;padding-left:16px;font-size:12px;color:var(--tf-muted)}
.style-picker .style-error{margin:0;font-size:12px;color:var(--tf-warn)}
</style><script>
window.TFStylePicker=window.TFStylePicker||(()=>{
  let cache=null;
  const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const load=()=>cache||(cache=Promise.all([
    fetch('/api/style-presets').then(r=>r.ok?r.json():Promise.reject(Error('HTTP '+r.status))),
    fetch('/api/batch-queue/presets').then(r=>r.ok?r.json():{}).catch(()=>({}))
  ]).then(([data,avail])=>({data,avail})).catch(error=>{cache=null;throw error}));
  function mount(host,opts={}){
    const id=opts.id||'stylePreset',empty=opts.emptyLabel||'No preset: keep the current behaviour';
    host.classList.add('style-picker');
    host.innerHTML=`<label for="${esc(id)}">${esc(opts.label||'Style preset')}<select id="${esc(id)}" name="style_preset"><option value="">${esc(empty)}</option></select></label><p class="style-note" role="status" aria-live="polite"></p><ul class="style-unavail" hidden></ul>`;
    const select=host.querySelector('select'),note=host.querySelector('.style-note'),unavail=host.querySelector('.style-unavail');
    let presets=[];
    const reasonFor=(p,avail)=>{
      if(opts.disableAll)return opts.disableAll;
      if(opts.batchOnly&&p.pipeline==='illustrated')return 'Illustrated Cuts videos are made from Batch plans for now. Choose it on Batch plans.';
      if(p.selectable===false||p.available===false)return p.unavailable_reason||p.reason||'This video pipeline is not selectable yet.';
      const a=avail[p.id];return a&&a.selectable===false?(a.reason||'This video pipeline is not selectable yet.'):null;
    };
    const describe=()=>{
      const p=presets.find(x=>x.id===select.value);
      if(!p){note.textContent=select.value?'':'No preset chosen: new videos use today’s defaults.';return}
      const audio=p.audio||{};
      note.innerHTML=`<strong>${esc(p.label)}</strong> ${esc(p.description||'')}<span class="audio">Audio: ${esc(audio.label||p.audio_preset||'standard')}${audio.description?' – '+esc(audio.description):''}</span>`;
    };
    const api={
      element:select,
      get value(){return select.value},
      set value(v){if(v&&![...select.options].some(o=>o.value===v&&!o.disabled)){select.append(new Option(v+' (saved selection)',v))}select.value=v||'';describe()},
      ready:null,
    };
    select.addEventListener('change',()=>{describe();if(opts.onchange)opts.onchange(api)});
    api.ready=load().then(({data,avail})=>{
      presets=data.presets||[];const off=[];
      for(const p of presets){
        if(p.id==='standard'&&!opts.includeStandard)continue;
        const reason=reasonFor(p,avail),option=new Option(p.label+(reason?' (not available yet)':''),p.id);
        option.disabled=!!reason;select.append(option);if(reason)off.push(`<li><strong>${esc(p.label)}</strong> is not available yet: ${esc(reason)}</li>`);
      }
      const want=select.value;
      for(const o of [...select.options])if(o.text.endsWith('(saved selection)')&&[...select.options].some(x=>x!==o&&x.value===o.value))o.remove();
      select.value=want;
      unavail.hidden=!off.length;unavail.innerHTML=off.join('');describe();
    }).catch(error=>{note.innerHTML='';const bad=document.createElement('span');bad.className='style-error';bad.textContent='Style presets could not be loaded ('+error.message+'). New videos keep today’s defaults.';note.append(bad)});
    return api;
  }
  return {mount};
})();
</script>'''
