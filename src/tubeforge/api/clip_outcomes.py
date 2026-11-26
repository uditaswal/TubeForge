"""Read-only page and API: what each published clip was (source, revision, thumbnail, review) and how it did."""
from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse

from tubeforge.api.studio_shell import STUDIO_STATIC_MENU_SCRIPT, wrap_studio_page
from tubeforge.pipeline.clip_outcomes import report

_MAIN = '''<main>
<div class="studio-page-head"><div><h1>Clip outcomes</h1><p class="sub">For each published clip: the source moment, the exact render that was posted, its thumbnail and review, and the metrics that have actually been observed. Nothing is estimated; a missing observation says so.</p></div><a href="/clips">Back to Clips</a></div>
<section class="panel" aria-labelledby="outTitle"><h2 id="outTitle">Published clips</h2><p id="outState" class="sub" role="status" aria-live="polite">Loading…</p><div id="outList"></div></section></main>'''
_SCRIPT = r'''
<script>
const $=s=>document.querySelector(s);function el(t,x,c){const e=document.createElement(t);if(x!==undefined)e.textContent=x;if(c)e.className=c;return e}
function card(r){const box=el('article','','job');const m=r.metrics;
  box.append(el('h3',(r.source_video.title||r.source_video.id||'Source')+' · '+(r.clip_name||'clip')+' · '+r.platform));
  box.append(el('p',(r.account_name||r.account_id)+' · '+r.delivery_state+(r.remote_url?' · ':''),'sub'));if(r.remote_url){const a=el('a','open post');a.href=r.remote_url;a.rel='noopener';box.lastChild.append(a)}
  const rows=[['Published render',r.published_render.kind==='revision'?'Revision '+r.published_render.revision_id.slice(0,8):r.published_render.kind==='original'?'The original clip':'Not matched to a known render'],
    ['Video SHA-256',r.published_video_sha256.slice(0,16)+'…'],['Thumbnail SHA-256',r.thumbnail_sha256?r.thumbnail_sha256.slice(0,16)+'…':'not recorded'],['Review',r.review_identity?r.review_identity.slice(0,16)+'…':'not recorded'],
    ['Selection',r.superseded===true?'Superseded: a different final was selected later':r.superseded===false?'Still the selected final':'Current selection could not be verified'],
    ['Metrics',m.state==='observed'?(m.views===null?'views unavailable':m.views+' views')+(m.impressions!==null&&m.impressions!==undefined?' · '+m.impressions+' impressions':'')+' · observed '+m.observed_at.slice(0,10)+' · '+m.origin:'Unavailable: '+m.reason]];
  const dl=el('dl');for(const [k,v] of rows){dl.append(el('dt',k),el('dd',v))}box.append(dl);return box}
async function load(){try{const r=await fetch('/api/clip-outcomes');if(!r.ok)throw Error((await r.json().catch(()=>({}))).detail||r.status);const data=await r.json();const list=$('#outList');
  const sig=JSON.stringify(data.rows);if(list.dataset.sig!==sig){list.dataset.sig=sig;list.replaceChildren(...data.rows.map(card))}
  $('#outState').textContent=data.rows.length?'':'No clip has been published yet. Metrics appear only after a real publication and an observation.'}catch(e){$('#outState').textContent='Could not load outcomes: '+e.message}}
load();setInterval(load,20000);
''' + STUDIO_STATIC_MENU_SCRIPT + '''
</script>'''


def register_clip_outcome_routes(app, runtime):
    def need_login(request: Request):
        if runtime.auth.session(request.cookies.get("tubeforge_session")) is None:
            raise HTTPException(status_code=403, detail="Sign in to see outcomes")

    @app.get("/api/clip-outcomes", tags=["clips"])
    def outcomes(request: Request):
        need_login(request)
        return {"rows": report(runtime.database.session_factory)}

    @app.get("/clip-outcomes", response_class=HTMLResponse, include_in_schema=False)
    def page(request: Request):
        session = runtime.auth.session(request.cookies.get("tubeforge_session"))
        head = '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Clip outcomes — TubeForge</title>'
        return head + wrap_studio_page("clips", runtime.auth.username_for(session.user_id) if session else None, "Workspace / Clips / Outcomes", _MAIN) + _SCRIPT + "</html>"
