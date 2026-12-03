"""Studio -> Watermark: the form fieldset, its script and the read-only API behind it (options, live previews, channel name).

Chosen per video while it is created; nothing is drawn unless the switch is on. The text defaults to the connected YouTube channel's name.
The choice travels in the request (``channel_watermark`` + ``watermark_style``), so a job carries exactly what was chosen.
"""
from __future__ import annotations

from fastapi import HTTPException
from fastapi.responses import Response

from tubeforge.media import watermark as wm

STUDIO_HTML = """<fieldset class="wm-fields" id="wmFields"><style>
#wmFields{border:1px solid var(--tf-line,#2a3a52);border-radius:var(--tf-radius-md,10px);padding:.7rem .9rem;margin:.6rem 0}
#wmFields .wm-layout{display:flex;flex-wrap:wrap;gap:1rem;align-items:flex-start;margin-top:.6rem}
#wmFields .wm-controls{flex:1 1 19rem;min-width:0;display:flex;flex-direction:column;gap:.7rem}
#wmFields .wm-controls label{display:flex;flex-direction:column;gap:.25rem}
#wmFields .wm-controls label.checkbox{flex-direction:row;align-items:center;gap:.5rem}
#wmFields input[type=text]{width:100%;max-width:100%;box-sizing:border-box}
#wmFields select{width:100%;max-width:100%}
#wmFields input[type=range]{width:100%}
#wmFields .wm-row{display:flex;justify-content:space-between;gap:.6rem}
#wmFields .wm-row output{color:var(--tf-muted,#9aa8bd);white-space:nowrap}
#wmFields fieldset{border:1px solid var(--tf-line,#2a3a52);border-radius:var(--tf-radius-sm,8px);padding:.4rem .6rem;margin:0}
#wmFields .wm-swatches{display:flex;flex-wrap:wrap;gap:.4rem;margin-top:.3rem}
#wmFields .wm-sw{position:relative;width:2.1rem;height:2.1rem;border-radius:50%;border:2px solid var(--tf-line-strong,#3a4d68);cursor:pointer;display:block}
#wmFields .wm-sw input{position:absolute;inset:0;opacity:0;margin:0;cursor:pointer}
#wmFields .wm-sw span{position:absolute;inset:3px;border-radius:50%}
#wmFields .wm-sw:has(input:checked){border-color:var(--tf-accent,#53e0ef);box-shadow:0 0 0 2px var(--tf-accent-soft,#1d4a55)}
#wmFields .wm-sw:has(input:focus-visible){outline:2px solid var(--tf-accent,#53e0ef);outline-offset:2px}
#wmFields .wm-grid{display:grid;grid-template-columns:repeat(3,2.8rem);gap:.3rem;margin:.3rem 0}
#wmFields .wm-cell{position:relative;display:block;width:2.8rem;height:2.8rem;border:1px solid var(--tf-line-strong,#3a4d68);border-radius:var(--tf-radius-sm,8px);cursor:pointer}
#wmFields .wm-cell input{position:absolute;inset:0;opacity:0;margin:0;cursor:pointer}
#wmFields .wm-cell span{position:absolute;width:.6rem;height:.6rem;border-radius:50%;background:var(--tf-faint,#6b7b92)}
#wmFields .wm-cell:has(input:checked){border-color:var(--tf-accent,#53e0ef);background:var(--tf-accent-soft,#1d4a55)}
#wmFields .wm-cell:has(input:checked) span{background:var(--tf-accent,#53e0ef)}
#wmFields .wm-cell:has(input:focus-visible){outline:2px solid var(--tf-accent,#53e0ef);outline-offset:2px}
#wmFields .v-top{top:.3rem}#wmFields .v-middle{top:calc(50% - .3rem)}#wmFields .v-bottom{bottom:.3rem}
#wmFields .h-left{left:.3rem}#wmFields .h-center{left:calc(50% - .3rem)}#wmFields .h-right{right:.3rem}
#wmFields figure{margin:0;flex:0 0 auto;display:flex;flex-direction:column;gap:.5rem}
#wmFields figure img{display:block;max-width:100%;height:auto;border:1px solid var(--tf-line,#2a3a52);border-radius:var(--tf-radius-md,10px)}
#wmFields #wmFrame{width:min(270px,70vw)}#wmFields #wmSample{width:min(270px,70vw)}
</style><legend>Watermark (optional, off by default)</legend>
<label class="checkbox"><input type="checkbox" id="wmOn" name="wm_on"> Add a watermark to this video</label>
<div id="wmBody" hidden><div class="wm-layout"><div class="wm-controls">
<label>Text <input type="text" id="wmText" name="channel_watermark" maxlength="40" autocomplete="off" placeholder="Your channel name" aria-describedby="wmChannel"></label>
<p class="sub"><button type="button" class="secondary" id="wmUseChannel">Use channel name</button> <span id="wmChannel">Looking for the connected channel…</span></p>
<label>Font <select id="wmFont" name="wm_font"></select></label>
<fieldset><legend>Colour</legend><div class="wm-swatches" id="wmColors" role="radiogroup" aria-label="Colour"></div></fieldset>
<label><span class="wm-row"><span>Boldness</span><output id="wmWeightOut"></output></span><input type="range" id="wmWeight" min="0" max="4" step="1" aria-label="Boldness"></label>
<label><span class="wm-row"><span>Size</span><output id="wmSizeOut"></output></span><input type="range" id="wmSize" step="0.1" aria-label="Size"></label>
<label><span class="wm-row"><span>Strength (how solid)</span><output id="wmOpacityOut"></output></span><input type="range" id="wmOpacity" step="5" aria-label="Strength"></label>
<label class="checkbox"><input type="checkbox" id="wmItalic" name="wm_italic"> Italic</label>
<fieldset><legend>Where</legend><div class="wm-grid" id="wmGrid" role="radiogroup" aria-label="Position"></div>
<label class="checkbox"><input type="radio" name="wm_position" value="moving"> Moving corners (a different corner each scene)</label></fieldset>
</div><figure><img id="wmFrame" width="270" height="480" alt="Preview of a vertical video. Red areas are covered by the phone apps' own interface; the green box is the safe area; the watermark shows where it will sit."><img id="wmSample" width="270" height="63" alt="The watermark text on a dark and a light background"><figcaption class="sub" id="wmCaption"></figcaption></figure></div>
<p class="sub">Only for this video. It sits inside the green box, away from the red areas the phone apps cover; "moving corners" uses a different corner each scene so cropping one corner of a re-upload does not remove it. Italic is a slanted version of the chosen font; Bebas Neue and Anton have one weight. Hindi text uses Noto Sans Devanagari.</p></div></fieldset>"""

STUDIO_SCRIPT = r"""<script>(()=>{
const root=document.querySelector('#wmFields');if(!root)return;
const q=s=>root.querySelector(s),form=root.closest('form'),KEY='tubeforge.watermark.look';
const state={position:'top-left',font:'inter',color:'white',weight:700,size_pct:3.0,italic:false,opacity_pct:45};
let opts=null,channel='',timer=0;
const el=(t,c)=>{const e=document.createElement(t);if(c)e.className=c;return e};
const positions={'top-left':'Top left','top-center':'Top centre','top-right':'Top right','middle-left':'Middle left','middle':'Middle','middle-right':'Middle right','bottom-left':'Bottom left','bottom-center':'Bottom centre','bottom-right':'Bottom right'};
try{Object.assign(state,JSON.parse(localStorage.getItem(KEY)||'{}'))}catch(_){}
const remember=()=>{try{localStorage.setItem(KEY,JSON.stringify(state))}catch(_){}};
const on=()=>q('#wmOn').checked;
const text=()=>q('#wmText').value.trim();
const query=()=>new URLSearchParams({text:text()||channel||'Your channel',position:state.position,font:state.font,color:state.color,weight:state.weight,size_pct:state.size_pct,italic:state.italic,opacity_pct:state.opacity_pct});
function refresh(){clearTimeout(timer);timer=setTimeout(()=>{const p=query();p.set('v',Date.now());q('#wmFrame').src='/api/watermark/preview.png?'+p;q('#wmSample').src='/api/watermark/sample.png?'+p;
  q('#wmCaption').textContent=(state.position==='moving'?'Moving corners (all four shown)':positions[state.position])+' · '+(opts?opts.fonts.find(f=>f.id===state.font).label:'')},150)}
function readState(){const f=q('#wmFont').value;state.font=f;state.color=(q('#wmColors input:checked')||{}).value||state.color;
  state.weight=opts.weights[Number(q('#wmWeight').value)].value;state.size_pct=Number(q('#wmSize').value);state.opacity_pct=Number(q('#wmOpacity').value);state.italic=q('#wmItalic').checked;
  state.position=(q('input[name=wm_position]:checked')||{}).value||state.position}
function writeState(){q('#wmFont').value=state.font;const c=q('#wmColors input[value="'+state.color+'"]');if(c)c.checked=true;
  q('#wmWeight').value=Math.max(0,opts.weights.findIndex(w=>w.value===state.weight));q('#wmSize').value=state.size_pct;q('#wmOpacity').value=state.opacity_pct;q('#wmItalic').checked=state.italic;
  const p=q('input[name=wm_position][value="'+state.position+'"]');if(p)p.checked=true}
function outputs(){const one=opts.fonts.find(f=>f.id===state.font).one_weight;q('#wmWeight').disabled=one;
  q('#wmWeightOut').textContent=one?'This font has one weight':opts.weights[Number(q('#wmWeight').value)].label;
  q('#wmSizeOut').textContent=Number(q('#wmSize').value).toFixed(1)+'% of the width';q('#wmOpacityOut').textContent=q('#wmOpacity').value+'%'}
function change(){readState();outputs();remember();refresh()}
function show(){q('#wmBody').hidden=!on();q('#wmText').required=on()}
async function init(){
  try{const r=await fetch('/api/watermark/options');if(!r.ok)throw Error(r.status);opts=await r.json()}catch(e){q('#wmChannel').textContent='Watermark options could not be loaded: '+e.message;q('#wmOn').disabled=true;return}
  channel=opts.channel_name||'';q('#wmChannel').textContent=channel?'Connected YouTube channel: '+channel:'No YouTube channel is connected yet; type the wording yourself.';q('#wmUseChannel').disabled=!channel;
  for(const f of opts.fonts){const o=el('option');o.value=f.id;o.textContent=f.label;q('#wmFont').append(o)}
  for(const c of opts.colors){const l=el('label','wm-sw');l.title=c.label;const i=el('input');i.type='radio';i.name='wm_color';i.value=c.id;i.setAttribute('aria-label',c.label);const s=el('span');s.style.background=c.hex;l.append(i,s);q('#wmColors').append(l)}
  for(const p of opts.positions.filter(x=>x!=='moving')){const [v,h]=p==='middle'?['middle','center']:p.split('-');const l=el('label','wm-cell');l.title=positions[p];const i=el('input');i.type='radio';i.name='wm_position';i.value=p;i.setAttribute('aria-label',positions[p]);l.append(i,el('span','v-'+v+' h-'+h));q('#wmGrid').append(l)}
  const size=q('#wmSize'),op=q('#wmOpacity');size.min=opts.size_pct.min;size.max=opts.size_pct.max;op.min=opts.opacity_pct.min;op.max=opts.opacity_pct.max;
  if(!opts.fonts.some(f=>f.id===state.font))state.font=opts.defaults.font;if(!opts.colors.some(c=>c.id===state.color))state.color=opts.defaults.color;
  writeState();outputs();show();
  q('#wmOn').onchange=()=>{show();if(on()&&!text()&&channel)q('#wmText').value=channel;refresh()};   // the default text is the channel name
  q('#wmUseChannel').onclick=()=>{q('#wmText').value=channel;refresh()};q('#wmText').oninput=refresh;
  for(const n of root.querySelectorAll('#wmFont,#wmColors input,#wmWeight,#wmSize,#wmOpacity,#wmItalic,input[name=wm_position]'))n.addEventListener('input',change);
  refresh()}
window.watermarkStyle=()=>on()&&text()?{position:state.position,font:state.font,color:state.color,weight:state.weight,size_pct:state.size_pct,italic:state.italic,opacity_pct:state.opacity_pct}:null;
window.restoreWatermark=()=>{if(!opts)return;q('#wmOn').checked=false;writeState();outputs();show();refresh()};   // the remembered look comes back; the switch always starts off
init();
})();</script>"""


def channel_name(runtime) -> str | None:
    """The connected YouTube channel's name: the default account if there is one, else the first enabled."""
    try:
        accounts = [a for a in runtime.accounts.list() if a.platform == "youtube" and not getattr(a, "disabled", False)]
    except Exception:  # the page must load even if accounts cannot be read
        return None
    accounts.sort(key=lambda a: (not getattr(a, "is_default", False), a.display_name))
    name = " ".join((accounts[0].display_name if accounts else "").split())
    return name[: wm.MAX_TEXT] or None


def _mark(text, position, font, color, weight, size_pct, italic, opacity_pct) -> wm.Watermark:
    try:
        return wm.Watermark(wm.clean_text(text) or "Your channel", position, font, color, weight, size_pct, italic, opacity_pct)
    except wm.WatermarkError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


def register_watermark_routes(app, runtime) -> None:
    @app.get("/api/watermark/options", tags=["studio"])
    def watermark_options():
        return {**wm.catalog(), "channel_name": channel_name(runtime)}

    @app.get("/api/watermark/preview.png", tags=["studio"])
    def watermark_preview(text: str = "", position: str = wm.DEFAULT_POSITION, font: str = wm.DEFAULT_FONT, color: str = wm.DEFAULT_COLOR,
                          weight: int = wm.DEFAULT_WEIGHT, size_pct: float = wm.SIZE_PCT[2], italic: bool = False, opacity_pct: int = wm.OPACITY_PCT[2]):
        mark = _mark(text, position, font, color, weight, size_pct, italic, opacity_pct)
        return Response(content=wm.preview_png(mark), media_type="image/png", headers={"Cache-Control": "no-store"})

    @app.get("/api/watermark/sample.png", tags=["studio"])
    def watermark_sample(text: str = "", position: str = wm.DEFAULT_POSITION, font: str = wm.DEFAULT_FONT, color: str = wm.DEFAULT_COLOR,
                         weight: int = wm.DEFAULT_WEIGHT, size_pct: float = wm.SIZE_PCT[2], italic: bool = False, opacity_pct: int = wm.OPACITY_PCT[2]):
        mark = _mark(text, position, font, color, weight, size_pct, italic, opacity_pct)
        return Response(content=wm.sample_png(mark, 540, 126), media_type="image/png", headers={"Cache-Control": "no-store"})
