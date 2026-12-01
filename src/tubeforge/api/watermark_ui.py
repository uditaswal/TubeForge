"""Settings -> Watermark: the panel, its API and a live placement preview.

Off by default. The text defaults to the connected YouTube channel's name; the operator chooses the wording, the place and the strength.
The saved choice is a small JSON file next to the runtime settings (``media/watermark.py``); videos read it when they are produced.
"""
from __future__ import annotations

from fastapi import HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from tubeforge.media import watermark as wm

PANEL_HTML = '''<section class="panel" id="watermarkPanel"><style>
#watermarkPanel .wm-layout{display:flex;flex-wrap:wrap;gap:1.25rem;align-items:flex-start}
#watermarkPanel .wm-form{flex:1 1 20rem;min-width:0;display:flex;flex-direction:column;gap:.9rem}
#watermarkPanel fieldset{border:1px solid var(--tf-line);border-radius:var(--tf-radius-md);padding:.6rem .8rem;margin:0}
#watermarkPanel legend{padding:0 .3rem}
#watermarkPanel input[type=text]{width:100%;max-width:100%;box-sizing:border-box}
#watermarkPanel .wm-grid{display:grid;grid-template-columns:repeat(3,3.2rem);gap:.35rem;margin:.4rem 0}
#watermarkPanel .wm-cell{position:relative;display:block;width:3.2rem;height:3.2rem;border:1px solid var(--tf-line-strong);border-radius:var(--tf-radius-sm);background:var(--tf-surface);cursor:pointer}
#watermarkPanel .wm-cell input{position:absolute;inset:0;opacity:0;margin:0;cursor:pointer}
#watermarkPanel .wm-cell span{position:absolute;width:.7rem;height:.7rem;border-radius:50%;background:var(--tf-faint)}
#watermarkPanel .wm-cell:has(input:checked){border-color:var(--tf-accent);background:var(--tf-accent-soft)}
#watermarkPanel .wm-cell:has(input:checked) span{background:var(--tf-accent)}
#watermarkPanel .wm-cell:has(input:focus-visible){outline:2px solid var(--tf-accent);outline-offset:2px}
#watermarkPanel .wm-cell .v-top{top:.35rem}#watermarkPanel .wm-cell .v-middle{top:calc(50% - .35rem)}#watermarkPanel .wm-cell .v-bottom{bottom:.35rem}
#watermarkPanel .wm-cell .h-left{left:.35rem}#watermarkPanel .wm-cell .h-center{left:calc(50% - .35rem)}#watermarkPanel .wm-cell .h-right{right:.35rem}
#watermarkPanel .wm-options{display:flex;flex-wrap:wrap;gap:.4rem 1.2rem}
#watermarkPanel .wm-preview{margin:0;flex:0 0 auto}
#watermarkPanel .wm-preview img{display:block;width:min(270px,70vw);height:auto;border:1px solid var(--tf-line);border-radius:var(--tf-radius-md)}
</style><h2>Watermark (off by default)</h2>
<p class="sub">A small, soft mark drawn into the picture of every new Story, Kahani and Docu video. It sits inside the green box in the preview, away from the red areas where the phone apps put their own bar, title and buttons, so they do not cover it. "Moving corners" uses a different corner in each scene, so cropping one corner of a re-upload does not remove it. This is a safe-area assumption, not a platform rule: check one real video on a phone. The older Classic look keeps its own small name in the top margin.</p>
<p id="wmStatus" class="sub" role="status" aria-live="polite">Loading…</p>
<div class="wm-layout"><div class="wm-form">
<label class="checkbox"><input type="checkbox" id="wmEnabled"> Show a watermark on new videos</label>
<label>Text on the video <input id="wmText" type="text" maxlength="40" autocomplete="off" aria-describedby="wmChannel"></label>
<p class="sub"><button type="button" class="secondary" id="wmUseChannel">Use channel name</button> <span id="wmChannel">Looking for the connected channel…</span></p>
<fieldset><legend>Where</legend>
<div class="wm-grid" id="wmGrid" role="radiogroup" aria-label="Position"></div>
<label class="checkbox"><input type="radio" name="wmPosition" value="moving"> Moving corners (a different corner each scene)</label></fieldset>
<fieldset><legend>Strength</legend><div class="wm-options"><label class="checkbox"><input type="radio" name="wmSize" value="subtle"> Subtle (default)</label><label class="checkbox"><input type="radio" name="wmSize" value="normal"> Normal</label></div></fieldset>
<div class="setting-row"><button type="button" id="wmSave">Save</button><span id="wmState" class="state" role="status" aria-live="polite"></span></div>
<p class="sub">Applies to the next video produced. A video's own "channel name on the video" box (Studio) replaces this text for that video. Jobs already rendering keep what they started with.</p>
</div><figure class="wm-preview"><img id="wmPreview" width="270" height="480" alt="Preview of a vertical video. Red areas are covered by the phone apps' interface; the green box is the safe area; the watermark shows where it will sit."><figcaption class="sub" id="wmCaption"></figcaption></figure></div>
<details><summary>Recent changes</summary><ul id="wmHistory" class="audit"></ul></details></section>
'''

PANEL_JS = r'''
async function loadWatermark(){
  const q=s=>document.querySelector(s),status=q('#wmStatus'),state=q('#wmState'),preview=q('#wmPreview');
  const labels={'top-left':'Top left','top-center':'Top centre','top-right':'Top right','middle-left':'Middle left','middle':'Middle','middle-right':'Middle right','bottom-left':'Bottom left','bottom-center':'Bottom centre','bottom-right':'Bottom right'};
  const grid=q('#wmGrid');grid.replaceChildren();
  for(const p of Object.keys(labels)){const [v,h]=p==='middle'?['middle','center']:p.split('-');const cell=el('label',undefined,'wm-cell');cell.title=labels[p];
    const input=el('input');input.type='radio';input.name='wmPosition';input.value=p;input.setAttribute('aria-label',labels[p]);
    const dot=el('span',undefined,'v-'+v+' h-'+h);cell.append(input,dot);grid.append(cell)}
  let info,channel='',timer;
  const position=()=>(document.querySelector('input[name=wmPosition]:checked')||{}).value||'top-left';
  const size=()=>(document.querySelector('input[name=wmSize]:checked')||{}).value||'subtle';
  const shownText=()=>q('#wmText').value.trim()||channel||'Your channel';
  const refresh=()=>{clearTimeout(timer);timer=setTimeout(()=>{preview.src='/api/watermark/preview.png?'+new URLSearchParams({text:shownText(),position:position(),size:size(),v:Date.now()});
    q('#wmCaption').textContent=position()==='moving'?'Moving corners: all four places are shown; each scene uses one.':'Preview: '+(labels[position()]||position())+', '+size()+'.'},120)};
  const fill=c=>{q('#wmEnabled').checked=c.enabled;q('#wmText').value=c.text||'';
    const p=document.querySelector('input[name=wmPosition][value="'+c.position+'"]');if(p)p.checked=true;
    const s=document.querySelector('input[name=wmSize][value="'+c.size+'"]');if(s)s.checked=true;
    status.textContent=c.enabled?'On: '+c.text+' ('+(c.position==='moving'?'moving corners':labels[c.position]||c.position)+').':'Off. No watermark is drawn unless you turn it on.';
    const h=q('#wmHistory');h.replaceChildren();if(!(info.history||[]).length)h.append(el('li','No changes yet.'));
    for(const e of info.history||[])h.append(el('li',`${e.at.replace('T',' ').replace('+00:00',' UTC')} · ${e.by} · ${e.enabled?'on':'off'} · “${e.text}” · ${e.position} · ${e.size}`));
    refresh()};
  try{info=await call('GET','/api/watermark')}catch(e){status.textContent='Could not load the watermark settings: '+e.message;return}
  channel=info.channel_name||'';
  q('#wmChannel').textContent=channel?'Connected YouTube channel: '+channel:'No YouTube channel is connected yet; type the wording yourself.';
  q('#wmUseChannel').disabled=!channel;
  fill(info.config);
  q('#wmUseChannel').onclick=()=>{q('#wmText').value=channel;state.textContent='';refresh()};
  q('#wmEnabled').onchange=e=>{if(e.target.checked&&!q('#wmText').value.trim()&&channel)q('#wmText').value=channel;refresh()};   // the second default: the channel name
  for(const n of document.querySelectorAll('#watermarkPanel input[name=wmPosition],#watermarkPanel input[name=wmSize]'))n.onchange=refresh;
  q('#wmText').oninput=refresh;
  q('#wmSave').onclick=async()=>{const b=q('#wmSave');b.disabled=true;state.className='state';state.textContent='Saving…';
    try{info=Object.assign(info,await call('PUT','/api/watermark',{enabled:q('#wmEnabled').checked,text:q('#wmText').value.trim(),position:position(),size:size()}));
      fill(info.config);state.className='state good';state.textContent='Saved. Applies to the next video.'}
    catch(e){state.className='state bad';state.textContent=e.message}finally{b.disabled=false}};
}
'''


class WatermarkBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool
    text: str = Field(default="", max_length=120)
    position: str = Field(default=wm.DEFAULT_POSITION, max_length=20)
    size: str = Field(default="subtle", max_length=10)


def _public(config: wm.WatermarkConfig) -> dict:
    return {"enabled": config.enabled, "text": config.text, "position": config.position, "size": config.size,
            "updated_by": config.updated_by, "updated_at": config.updated_at}


def channel_name(runtime) -> str | None:
    """The connected YouTube channel's name: the default account if there is one, else the first enabled."""
    try:
        accounts = [a for a in runtime.accounts.list() if a.platform == "youtube" and not getattr(a, "disabled", False)]
    except Exception:  # the page must load even if accounts cannot be read
        return None
    accounts.sort(key=lambda a: (not getattr(a, "is_default", False), a.display_name))
    name = " ".join((accounts[0].display_name if accounts else "").split())
    return name[: wm.MAX_TEXT] or None


def register_watermark_routes(app, runtime, actor) -> None:
    @app.get("/api/watermark", tags=["settings"])
    def get_watermark():
        config = wm.ConfigStore().load()
        return {"config": _public(config), "history": list(config.history), "channel_name": channel_name(runtime),
                "positions": [*wm.POSITIONS, wm.MOVING], "sizes": list(wm.SIZES)}

    @app.put("/api/watermark", tags=["settings"])
    def put_watermark(body: WatermarkBody, request: Request):
        try:
            saved = wm.ConfigStore().save(wm.WatermarkConfig(body.enabled, body.text, body.position, body.size), actor(request))
        except wm.WatermarkError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        return {"config": _public(saved), "history": list(saved.history)}

    @app.get("/api/watermark/preview.png", tags=["settings"])
    def preview(text: str = "", position: str = wm.DEFAULT_POSITION, size: str = "subtle"):
        try:
            mark = wm.Watermark(wm.clean_text(text) or "Your channel", position, size)
        except wm.WatermarkError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        return Response(content=wm.preview_png(mark), media_type="image/png", headers={"Cache-Control": "no-store"})
