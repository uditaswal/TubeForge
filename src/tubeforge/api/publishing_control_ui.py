"""Publishing review controls and API."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
from typing import Any, Literal

import httpx
from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field

from tubeforge import vidiq_switch
from tubeforge.pipeline.publishing_control import build_control


class PrepareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    account_id: str = Field(min_length=1, max_length=64)
    video: str = Field(default="", max_length=500)
    job_id: str = Field(default="", max_length=64)
    title: str = Field(default="", max_length=100)
    description: str = Field(min_length=1, max_length=5000)
    tags: str = Field(default="", max_length=600)
    thumbnail: str = Field(default="", max_length=500)
    srt: str = Field(default="", max_length=500)
    language: str = Field(default="en", max_length=10)
    long_video: bool = False
    made_for_kids: bool | None = None
    contains_synthetic_media: bool | None = None
    dry_run: bool = False


class ActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dry_run: bool = False
    publish_at: datetime | None = None
    value: bool = True


class ApproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    platform: Literal["youtube", "instagram"]
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    password: str = Field(min_length=1, max_length=200)


class ReleaseModeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["password", "auto_after_24h"]
    password: str = Field(default="", max_length=200)


class DefaultsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    made_for_kids: bool
    contains_synthetic_media: bool


class SwitchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


def _vidiq(root: Path) -> dict[str, Any]:
    """Switch, last recorded balance and saved briefs: all read from files, no vidIQ call."""
    ledger = root / "docs" / "vidiq" / "credit-ledger.md"
    balance = None
    if ledger.is_file():
        for line in ledger.read_text(encoding="utf-8").splitlines():
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            if len(cells) >= 4 and re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", cells[0]) and cells[3].isdigit():
                balance = {"date": cells[0], "credits": int(cells[3])}
    briefs = [{"name": path.parent.name, "text": path.read_text(encoding="utf-8")[:40_000]}
              for path in sorted((root / "docs" / "vidiq" / "briefs").glob("*/brief.md"))]
    return {**vidiq_switch.status(), "balance": balance, "briefs": briefs}


def register_publishing_control_routes(app, runtime, settings) -> None:
    root = vidiq_switch.ROOT

    built = []

    def control():
        if not built:  # one service, so one HTTP client
            built.append(build_control(settings, runtime.database))
        return built[0]

    def user(request: Request) -> str:
        login = runtime.auth.session(request.cookies.get("tubeforge_session"))
        name = runtime.auth.username_for(login.user_id) if login else None
        if name is None:
            raise HTTPException(401, detail="Studio sign-in is required")
        return name

    def call(function):
        try:
            return function()
        except KeyError as error:
            raise HTTPException(404, detail="Unknown publishing post.") from error
        except (ValueError, OSError, RuntimeError) as error:
            raise HTTPException(409, detail=str(error)) from error
        except httpx.HTTPError as error:
            raise HTTPException(502, detail="The platform could not be reached; check the status before retrying.") from error

    def inside_data(value: str) -> Path | None:
        if not value.strip():
            return None
        data = control().data_root.resolve()
        path = Path(value.strip())
        path = path if path.is_absolute() else data.parent / path
        if not path.resolve().is_relative_to(data):
            raise ValueError("files must be inside the data folder")
        return path

    @app.get("/release", include_in_schema=False)
    def page() -> RedirectResponse:
        return RedirectResponse("/#publishing", status_code=307)

    @app.get("/api/settings/vidiq")
    def vidiq_status(request: Request):
        user(request)
        return call(lambda: _vidiq(root))

    @app.get("/api/settings/release-mode")
    def release_mode(request: Request):
        user(request)
        return call(lambda: control().release_mode())

    @app.post("/api/settings/release-mode")
    def set_release_mode(value: ReleaseModeRequest, request: Request):
        name = user(request)
        # Turning on automatic release removes the per-video password, so the password is asked here instead.
        if value.mode == "auto_after_24h" and not (value.password and runtime.auth.check_password(name, value.password)):
            raise HTTPException(403, detail="Wrong password; nothing was changed.")
        return call(lambda: control().set_release_mode(value.mode, actor=f"dashboard:{name}"))

    @app.get("/api/publishing/control/{post_id}/video")
    def video(post_id: str, request: Request):
        user(request)
        from tubeforge.db.models import PublishJobRecord
        with runtime.database.session_factory() as session:
            post = session.get(PublishJobRecord, post_id)
            if post is None:
                raise HTTPException(404, detail="Unknown publishing post.")
            asset_id = post.asset_id
        path = call(lambda: control().assets.preview_path(asset_id))
        return FileResponse(path, media_type="video/mp4")

    @app.get("/api/publishing/control")
    def overview(request: Request):
        user(request)
        service = control()
        return call(lambda: {"posts": service.status(), "accounts": service.accounts(), "defaults": service.defaults(), "release_mode": service.release_mode(), "vidiq": _vidiq(root)})

    @app.post("/api/publishing/control/prepare")
    def prepare(value: PrepareRequest, request: Request):
        user(request)

        def run():
            tags = [part.strip() for part in value.tags.split(",") if part.strip()]
            return control().prepare(account_id=value.account_id, video=inside_data(value.video), job_id=value.job_id.strip() or None,
                title=value.title or None, caption=value.description.strip(), tags=tags,
                hashtags=[tag if tag.startswith("#") else f"#{tag}" for tag in tags],
                thumbnail=inside_data(value.thumbnail), captions=inside_data(value.srt), language=value.language,
                video_format="video" if value.long_video else "short", made_for_kids=value.made_for_kids,
                contains_synthetic_media=value.contains_synthetic_media, dry_run=value.dry_run)

        return call(run)

    @app.post("/api/publishing/control/defaults")
    def defaults(value: DefaultsRequest, request: Request):
        user(request)
        return call(lambda: control().set_defaults(**value.model_dump()))

    @app.post("/api/publishing/control/vidiq")
    def switch(value: SwitchRequest, request: Request):
        name = user(request)
        return call(lambda: vidiq_switch.set_enabled(value.enabled, actor=f"dashboard:{name}"))

    @app.get("/api/publishing/control/{post_id}/approval")
    def approval(post_id: str, request: Request):
        user(request)
        return call(lambda: control().approval_request(post_id))

    @app.post("/api/publishing/control/{post_id}/approve")
    def approve(post_id: str, value: ApproveRequest, request: Request):
        name = user(request)
        # Signing in is not enough: the password is typed again for every release.
        if not runtime.auth.check_password(name, value.password):
            raise HTTPException(403, detail="Wrong password; nothing was approved.")
        return call(lambda: control().approve(post_id, value.platform, digest=value.digest, operator=name))

    @app.post("/api/publishing/control/{post_id}/{action}")
    def act(post_id: str, action: Literal["upload-unlisted", "set-schedule", "cancel", "extras", "quizzes"], value: ActionRequest, request: Request):
        name = user(request)

        def run():
            service = control()
            if action == "upload-unlisted":
                return service.upload_unlisted(post_id, actor=name, dry_run=value.dry_run)
            if action == "set-schedule":
                return service.set_schedule(post_id, value.publish_at, dry_run=value.dry_run)
            if action == "cancel":
                return service.cancel(post_id, actor=name, dry_run=value.dry_run)
            if action == "extras":
                return service.apply_extras(post_id, retry_failed=True, dry_run=value.dry_run)
            return service.quizzes_entered(post_id, value.value)

        return call(run)


_MARKUP = """
<style>
.rel{max-width:none;margin:0 auto;padding:20px 16px;display:grid;gap:16px;color:var(--tf-text);min-width:0}
.rel h1{font-size:1.5rem;font-weight:700;margin:0}.rel h2{font-size:1.05rem;font-weight:700;margin:0 0 8px}
.rel section,.rel article{background:var(--tf-surface);border:1px solid var(--tf-line);border-radius:12px;padding:16px;min-width:0}
.rel .muted{color:var(--tf-muted);font-size:.875rem}.rel .row{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:8px}
.rel label{display:grid;gap:4px;font-size:.875rem;min-width:0}.rel form{display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr))}
.rel input:not([type=checkbox]),.rel select,.rel textarea{background:var(--tf-bg);color:var(--tf-text);border:1px solid var(--tf-line-strong);border-radius:8px;padding:8px;font:inherit;width:100%;min-width:0;box-sizing:border-box}
.rel button{background:var(--tf-raised);color:var(--tf-text);border:1px solid var(--tf-line-strong);border-radius:8px;padding:8px 12px;font:inherit;font-weight:600;cursor:pointer}
.rel button.primary{background:var(--tf-accent);color:var(--tf-accent-ink);border-color:var(--tf-accent)}.rel button:disabled{opacity:.5;cursor:default}
.rel pre{white-space:pre-wrap;word-break:break-word;background:var(--tf-bg);border-radius:8px;padding:12px;font-size:.8rem;margin:8px 0 0}
.rel code{word-break:break-all;font-size:.8rem}.rel .wide{grid-column:1/-1}.rel #posts{display:grid;gap:12px}
</style>
<div class="rel" id="releaseControls">
<header><h2>Review and release</h2><p class="muted" id="releaseRule">Unlisted uploads use your standing approval. Going public or scheduling needs your password for that exact video.</p></header>
<p id="releaseNotice" role="status" aria-live="polite" class="muted">Loading…</p>
<section aria-labelledby="dh"><h2 id="dh">YouTube declarations</h2><p class="muted">Used for every new draft unless you override them below.</p>
<div class="row"><label>Made for kids<select id="kids"><option value="">Not set</option><option value="no">No</option><option value="yes">Yes</option></select></label>
<label>AI disclosure<select id="ai"><option value="">Not set</option><option value="no">No</option><option value="yes">Yes</option></select></label><button type="button" id="saveDefaults">Save</button></div></section>
<section aria-labelledby="nh"><h2 id="nh">New draft</h2><form id="prepare">
<label>Account<select name="account_id" required></select></label>
<label>Video file in data/<input name="video" placeholder="data/…/final.mp4"></label>
<label>Or generation job id<input name="job_id"></label>
<label>Title (YouTube)<input name="title" maxlength="100"></label>
<label class="wide">Description or caption<textarea name="description" rows="4" required maxlength="5000"></textarea></label>
<label>Tags, comma separated<input name="tags"></label>
<label>Thumbnail in data/ (JPEG or PNG, under 2 MB)<input name="thumbnail"></label>
<label>SRT file in data/<input name="srt"></label>
<label>Caption language<input name="language" value="en"></label>
<label>Made for kids (this video)<select name="made_for_kids"><option value="">Use saved value</option><option value="no">No</option><option value="yes">Yes</option></select></label>
<label>AI disclosure (this video)<select name="contains_synthetic_media"><option value="">Use saved value</option><option value="no">No</option><option value="yes">Yes</option></select></label>
<label class="row"><input type="checkbox" name="long_video"> Long video, not a Short</label>
<div class="row wide"><button type="submit" name="dry" value="1">Dry run</button><button type="submit" class="primary">Save draft</button></div></form>
<pre id="prepareResult" hidden></pre></section>
<section aria-labelledby="ph"><h2 id="ph">Videos</h2><div id="posts"></div></section>
</div>
"""

_SCRIPT = r"""
(()=>{
const root=document.querySelector('#releaseControls');
const $=s=>root.querySelector(s), notice=$('#releaseNotice');
const csrf=()=>decodeURIComponent((document.cookie.match(/(?:^|; )tubeforge_csrf=([^;]+)/)||[])[1]||'');
async function api(path,body){
  const r=await fetch('/api/publishing/control'+path,body===undefined?{}:{method:'POST',headers:{'content-type':'application/json','x-csrf-token':csrf()},body:JSON.stringify(body)});
  const d=await r.json().catch(()=>({}));
  if(!r.ok)throw Error(typeof d.detail==='string'?d.detail:'Request failed ('+r.status+').');
  return d;
}
const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n};
const yn=v=>v===''?null:v==='yes';
let lastPosts='', initialized=false, autoRelease=false;
function button(label,fn,cls){
  const b=el('button',label,cls);b.type='button';
  b.onclick=async()=>{b.disabled=true;notice.textContent=label+'…';try{const d=await fn();if(d===null){notice.textContent='';return}notice.textContent=d&&d.dry_run?'Dry run: '+JSON.stringify(d):d&&d.state==='queued'?label+': queued; awaiting confirmation.':label+': request accepted.';lastPosts='';await load(false)}catch(e){notice.textContent=label+' failed: '+e.message}finally{b.disabled=false}};
  return b;
}
function card(post){
  const item=post.destinations[0]||{}, meta=item.metadata||{}, a=el('article');
  a.append(el('h2',meta.title||(meta.caption||'').slice(0,80)||post.id));
  a.append(el('p',[item.platform,(item.state||'').replaceAll('_',' '),item.visibility,post.release&&post.release.publish_at?'proposed '+new Date(post.release.publish_at).toLocaleString():null,post.approval?(post.approval.applied_at?'released':'approved, not confirmed'):null].filter(Boolean).join(' · '),'muted'));
  const player=el('video');player.controls=true;player.preload='none';player.playsInline=true;player.src='/api/publishing/control/'+encodeURIComponent(post.id)+'/video';player.setAttribute('aria-label','Review video for '+(meta.title||post.id));player.style.cssText='display:block;width:100%;max-width:640px;background:#000';a.append(player);
  if(meta.caption||meta.description){const text=el('p',meta.caption||meta.description,'muted');text.dataset.document='';text.dataset.documentName='description';a.append(text)}
  const hash=el('p','File SHA-256 ','muted');hash.append(el('code',post.file_sha256||''));a.append(hash);
  if(item.url){const link=el('a',item.url);link.href=item.url;link.target='_blank';link.rel='noopener';a.append(link)}
  if(item.error)a.append(el('p',item.error,'muted'));
  const auto=post.auto_release;
  if(auto)a.append(el('p',auto.released_at?'Made public automatically on '+new Date(auto.released_at).toLocaleString():auto.stopped?'Automatic release '+auto.stopped:auto.due_at?'Goes public automatically at '+new Date(auto.due_at).toLocaleString()+'. Review it before then.'+(auto.error?' Last try failed: '+auto.error:''):'Goes public 24 hours after YouTube confirms the upload.','muted'));
  const extras=Object.values(post.extras||{})[0];
  if(extras)a.append(el('p',Object.entries(extras).map(([k,v])=>k+': '+v).join(' · '),'muted'));
  const row=el('div',undefined,'row'), act=(name,body)=>api('/'+encodeURIComponent(post.id)+'/'+name,body||{});
  const youtube=item.platform==='youtube', draft=item.state==='draft';
  if(youtube&&draft){row.append(button('Dry run upload',()=>act('upload-unlisted',{dry_run:true})),autoRelease?button('Upload, public in 24 h',()=>window.confirm('This video will be made public 24 hours after upload unless you keep it unlisted. Upload?')?act('upload-unlisted'):Promise.resolve(null),'primary'):button('Upload unlisted',()=>act('upload-unlisted'),'primary'))}
  if((youtube&&item.state==='published'&&item.visibility==='unlisted')||(!youtube&&draft)){
    const when=el('input');when.type='datetime-local';when.setAttribute('aria-label','Release time');
    const label=el('label','Release time (empty: at once)');label.append(when);
    row.append(label,button('Set time',()=>act('set-schedule',{publish_at:when.value?new Date(when.value).toISOString():null})));
    const password=el('input');password.type='password';password.autocomplete='current-password';
    const pl=el('label','Your password');pl.append(password);
    row.append(pl,button('Review and approve',async()=>{
      if(!password.value)throw Error('type your password first');
      const q=await api('/'+encodeURIComponent(post.id)+'/approval');
      const what=(q.publish_at?'Schedule for '+new Date(q.publish_at).toLocaleString():(youtube?'Make public now':'Post to Instagram now'))+'\n'+(q.metadata.title||q.metadata.caption)+'\nFile '+q.file_sha256.slice(0,16)+'…';
      if(!window.confirm(what))return null;
      const result=await api('/'+encodeURIComponent(post.id)+'/approve',{platform:q.platform,digest:q.digest,password:password.value});password.value='';return result;
    },'primary'));
  }
  if(youtube&&extras&&Object.values(extras).some(v=>v.startsWith('failed')))row.append(button('Retry thumbnail and captions',()=>act('extras')));
  if(draft||['pending','retry_wait','paused'].includes(item.state)||(youtube&&post.release))row.append(button(draft?'Delete draft':'Cancel',()=>window.confirm('Cancel this?')?act('cancel'):Promise.resolve(null)));
  if(auto&&!auto.released_at&&!auto.stopped&&!draft)row.append(button('Keep unlisted',()=>act('cancel')));
  if(youtube){const tick=el('label',undefined,'row'),box=el('input');box.type='checkbox';box.checked=post.quizzes_entered;box.onchange=async()=>{box.disabled=true;try{await act('quizzes',{value:box.checked});notice.textContent='Quiz tick saved.'}catch(e){box.checked=!box.checked;notice.textContent='Not saved: '+e.message}finally{box.disabled=false}};tick.append(box,document.createTextNode('Quizzes entered in Studio'));row.append(tick)}
  a.append(row);return a;
}
async function load(first){
  const d=await api('');
  if(!initialized){
    const select=$('#prepare [name=account_id]');
    select.replaceChildren(...d.accounts.filter(a=>a.status==='connected').map(a=>{const o=el('option',a.platform+': '+a.name);o.value=a.id;return o}));
    if(!select.options.length){const o=el('option','No connected account');o.value='';select.append(o)}
    for(const [id,key] of [['#kids','made_for_kids'],['#ai','contains_synthetic_media']])$(id).value=d.defaults[key]===null?'':d.defaults[key]?'yes':'no';
    initialized=true;notice.textContent='';
  }
  autoRelease=d.release_mode.mode==='auto_after_24h';
  $('#releaseRule').textContent=autoRelease?'Automatic release is on: new uploads go up unlisted and become public 24 hours later unless you keep them unlisted. Change this in Settings.':'Unlisted uploads use your standing approval. Going public or scheduling needs your password for that exact video.';
  // Redraw only when something changed, and never under a typing operator.
  const next=JSON.stringify([d.posts,autoRelease]), posts=$('#posts');
  if(next!==lastPosts&&!(document.activeElement&&posts.contains(document.activeElement))&&!Array.from(posts.querySelectorAll('video')).some(video=>!video.paused)){
    lastPosts=next;posts.replaceChildren(...d.posts.map(card));
    if(!d.posts.length)posts.append(el('p','No drafts yet. Save one above.','muted'));
  }
}
$('#saveDefaults').onclick=async event=>{const k=yn($('#kids').value),a=yn($('#ai').value);if(k===null||a===null){notice.textContent='Choose yes or no for both.';return}const b=event.currentTarget;b.disabled=true;notice.textContent='Saving declarations…';try{await api('/defaults',{made_for_kids:k,contains_synthetic_media:a});notice.textContent='Declarations saved.'}catch(e){notice.textContent='Not saved: '+e.message}finally{b.disabled=false}};
$('#prepare').onsubmit=async event=>{event.preventDefault();const form=event.target,out=$('#prepareResult'),data=Object.fromEntries(new FormData(form));
  data.long_video=form.long_video.checked;data.made_for_kids=yn(data.made_for_kids);data.contains_synthetic_media=yn(data.contains_synthetic_media);data.dry_run=Boolean(event.submitter&&event.submitter.value);
  for(const b of form.querySelectorAll('button'))b.disabled=true;notice.textContent=data.dry_run?'Checking…':'Saving draft…';
  try{const result=await api('/prepare',data);out.hidden=false;out.textContent=JSON.stringify(result,null,2);notice.textContent=data.dry_run?'Dry run: nothing was written.':'Draft saved.';await load(false)}catch(e){notice.textContent='Failed: '+e.message}finally{for(const b of form.querySelectorAll('button'))b.disabled=false}};
load(true).catch(e=>notice.textContent='Could not load: '+e.message);
setInterval(()=>{if(!document.hidden)load(false).catch(()=>{})},10000);
})();
"""
