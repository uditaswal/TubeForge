"""Read-only Images page and API over the image library (src/tubeforge/assets/image_catalog.py).

Files are only ever served by sha256: the id is validated as 64 hex characters and the path comes from the
catalogue row, so no client-supplied path reaches the filesystem. The global dashboard middleware requires a session.
"""
import mimetypes

from fastapi import HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse

from tubeforge.api.studio_shell import STUDIO_STATIC_MENU_SCRIPT, wrap_studio_page
from tubeforge.assets.image_catalog import CATEGORIES, MEDIA_TYPES, SOURCES, ImageCatalog, category_for
from tubeforge.domain.states import JobState

_SHA_CHARS = set("0123456789abcdef")

_STYLE = '''<style>
.img-tools{display:flex;flex-wrap:wrap;gap:.75rem;align-items:end;margin:1rem 0}
.img-tools label{display:grid;gap:.25rem;font-size:13px;color:var(--tf-muted)}
.img-tools input,.img-tools select{min-width:0;box-sizing:border-box;padding:.5rem .65rem;border:1px solid var(--tf-line-strong);border-radius:var(--tf-radius-md);background:var(--tf-input);color:var(--tf-text);font:inherit}
.img-tools input[type=search]{width:min(100%,22rem)}
.img-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:.75rem;margin:0;padding:0;list-style:none}
.img-card{position:relative;display:flex;flex-direction:column;align-items:stretch;width:100%;height:auto;min-height:0;padding:0;border:1px solid var(--tf-line);border-radius:var(--tf-radius-lg);background:var(--tf-surface);color:var(--tf-text);overflow:hidden;cursor:pointer;text-align:left;font:inherit}
.img-card:hover{border-color:var(--tf-line-strong)}
.img-card video,.img-card img{display:block;flex:none;width:100%;height:auto;aspect-ratio:3/4;object-fit:cover;background:var(--tf-input)}
.img-card .cap{display:block;padding:.4rem .6rem;font-size:12px;color:var(--tf-muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.img-badge{position:absolute;top:.4rem;left:.4rem;padding:.1rem .45rem;border-radius:var(--tf-radius-sm);font-size:12px;font-weight:600;background:var(--tf-info-soft);color:var(--tf-info)}
.img-badge.stock{background:var(--tf-ok-soft);color:var(--tf-ok)}.img-badge.upload{background:var(--tf-warn-soft);color:var(--tf-warn)}
.img-type-badge{position:absolute;top:.4rem;right:.4rem;padding:.1rem .45rem;border-radius:var(--tf-radius-sm);font-size:12px;font-weight:600;background:var(--tf-surface);color:var(--tf-text);border:1px solid var(--tf-line-strong)}
.img-wrap{position:relative}
.img-pick{position:absolute;bottom:2.1rem;right:.45rem;z-index:2;width:1.15rem;height:1.15rem;accent-color:var(--tf-accent);cursor:pointer}
.img-selected-tray{margin:0 0 1rem;padding:.75rem .9rem;border:1px solid var(--tf-line-strong);border-radius:var(--tf-radius-lg);background:var(--tf-raised)}
.img-selected-tray .row{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:.5rem;margin-bottom:.5rem}
.img-selected-list{margin:0;padding-left:1.1rem;font-size:13px;color:var(--tf-text);display:grid;gap:.25rem}
.img-detail video{width:100%;max-height:70vh;border-radius:var(--tf-radius-md);background:var(--tf-input)}
dialog.img-dialog{width:min(96vw,56rem);max-height:92vh;overflow:auto;padding:1rem;border:1px solid var(--tf-line-strong);border-radius:var(--tf-radius-lg);background:var(--tf-surface);color:var(--tf-text)}
.img-detail{display:grid;gap:1rem;grid-template-columns:minmax(0,1fr)}
@media(min-width:720px){.img-detail{grid-template-columns:minmax(0,1fr) minmax(0,1fr)}}
.img-detail img{width:100%;height:auto;border-radius:var(--tf-radius-md);background:var(--tf-input)}
.img-detail dl{margin:0;display:grid;grid-template-columns:7rem minmax(0,1fr);gap:.35rem .75rem;font-size:13px}
.img-detail dt{color:var(--tf-muted)}.img-detail dd{margin:0;overflow-wrap:anywhere}
dialog.img-dialog>.row{display:flex;flex-wrap:nowrap;align-items:center;justify-content:space-between;gap:1rem;margin-bottom:.75rem}
.img-detail dl{display:grid;grid-template-columns:7.5rem minmax(0,1fr);gap:.35rem .9rem;align-content:start;margin:0}.img-detail dt,.img-detail dd{padding:0;margin:0}
.img-detail img{max-height:70vh;object-fit:contain}
.img-detail .prompt{white-space:pre-wrap}
</style>
'''

_MAIN = '''<main>
<div class="studio-page-head"><div><h1>Media library</h1><p class="sub">Browse saved media and final videos, and keep character designs consistent across future work.</p></div></div>
<section class="panel" aria-labelledby="imgTitle"><h2 id="imgTitle">All media</h2>
<form class="img-tools" id="imgTools" role="search" onsubmit="return false">
<label>Search<input id="imgQ" type="search" placeholder="prompt, tags, topic, creator, filename" autocomplete="off"></label>
<label>Type<select id="imgType"><option value="">Images &amp; videos</option><option value="image">Images only</option><option value="video">Videos only</option></select></label>
<label>Category<select id="imgCategory"><option value="">All categories</option><option value="mahabharat">Mahabharat</option><option value="tech">Tech</option><option value="other">Other</option></select></label>
<label>Source<select id="imgSource"><option value="">All sources</option><option value="ai">AI</option><option value="stock">Stock</option><option value="upload">Upload</option><option value="generation">Generations finals</option></select></label>
</form>
<div id="imgSelectedTray" class="img-selected-tray" hidden>
<div class="row"><strong id="imgSelectedCount">0 selected</strong><div style="display:flex;gap:.5rem"><button type="button" class="secondary" id="imgCopySelected">Copy list (JSON)</button><button type="button" class="secondary" id="imgClearSelected">Clear</button></div></div>
<ol id="imgSelectedList" class="img-selected-list"></ol>
<p id="imgCopyNotice" class="sub" role="status" aria-live="polite"></p>
</div>
<p id="imgState" class="sub" role="status" aria-live="polite">Loading…</p>
<ul id="imgGrid" class="img-grid"></ul>
<div class="row"><button type="button" class="secondary" id="imgMore" hidden>Show more</button></div>
</section>
<section class="panel" aria-labelledby="designTitle"><h2 id="designTitle">Character designs</h2>
<p class="sub">Save names and fixed traits for future image prompts. Reference images must already be in this library.</p>
<label for="designList">Edit a saved design</label> <select id="designList"><option value="">New design</option></select>
<form id="designForm" class="img-tools">
<label>Name<input id="designName" required maxlength="120"></label>
<label>Category<select id="designCategory"><option value="mahabharat">Mahabharat</option><option value="tech">Tech</option><option value="other">Other</option></select></label>
<label>Description<textarea id="designDescription" maxlength="4000"></textarea></label>
<label>Fixed traits (one per line)<textarea id="designTraits"></textarea></label>
<label>Reference image SHA-256s (one per line)<textarea id="designRefs"></textarea></label>
<button type="button" class="secondary" id="designUseSelected">Add selected images as references</button>
<button type="submit" id="designSave">Save design</button></form><p id="designState" role="status" aria-live="polite"></p></section>
<dialog id="imgDialog" class="img-dialog" aria-labelledby="imgDialogTitle"><div class="row"><h2 id="imgDialogTitle">Asset</h2><button type="button" class="secondary" id="imgClose">Close</button></div><div id="imgDetail" class="img-detail"></div></dialog>
</main>'''

_SCRIPT = r'''
<script>
const $=s=>document.querySelector(s);function el(t,x,c){const e=document.createElement(t);if(x!==undefined)e.textContent=x;if(c)e.className=c;return e}
const PAGE=60;let offset=0,timer=null,token=0,opener=null;const selected=new Map();
const LABEL={ai:'AI',stock:'Stock',upload:'Upload',generation:'Generation'};let designs=[];
async function get(path){const r=await fetch(path,{credentials:'same-origin'});if(!r.ok){let d='';try{d=(await r.json()).detail}catch(_){}throw new Error(d||('Request failed ('+r.status+')'))}return r.json()}
function renderSelected(){const tray=$('#imgSelectedTray'),list=$('#imgSelectedList');tray.hidden=selected.size===0;$('#imgSelectedCount').textContent=selected.size+' selected';list.replaceChildren();for(const item of selected.values()){const li=el('li',(item.media_type==='video'?'[Video] ':'[Image] ')+(item.original_name||item.sha256.slice(0,12))+(item.tags&&item.tags.length?' — '+item.tags.join(', '):'')+' ('+item.sha256.slice(0,12)+')');list.append(li)}}
function card(i){const li=el('li','','img-wrap'),b=el('button','','img-card');b.type='button';const kind=i.media_type==='video'?'video':'image';b.setAttribute('aria-label',(LABEL[i.source]||i.source)+' '+kind+' '+(i.original_name||i.sha256.slice(0,8)));
  const img=document.createElement(i.source==='generation'?'video':'img');if(i.source==='generation'){img.preload='metadata';img.src=i.file_url}else{img.loading='lazy';img.alt='';img.src='/api/library/images/'+i.sha256+'/thumb'}b.append(img,el('span',LABEL[i.source]||i.source,'img-badge '+i.source));
  if(i.media_type==='video'){b.append(el('span','Video'+(i.duration_seconds?' · '+Math.round(i.duration_seconds)+'s':''),'img-type-badge'))}
  b.append(el('span',(i.original_name||i.prompt||i.search_query||i.sha256.slice(0,12)),'cap'));
  b.onclick=()=>{opener=b;show(i)};
  const cb=document.createElement('input');cb.type='checkbox';cb.className='img-pick';cb.checked=selected.has(i.sha256);cb.setAttribute('aria-label','Select '+(i.original_name||i.sha256.slice(0,8)));
  cb.onchange=()=>{if(cb.checked)selected.set(i.sha256,i);else selected.delete(i.sha256);renderSelected()};
  li.append(b,cb);return li}
function row(dl,k,v){if(v===null||v===undefined||v===''||(Array.isArray(v)&&!v.length))return;dl.append(el('dt',k),el('dd',Array.isArray(v)?v.join(', '):String(v)))}
function show(i){const d=$('#imgDetail');d.replaceChildren();let media;if(i.media_type==='video'){media=document.createElement('video');media.controls=true;media.muted=true;media.loop=true;media.playsInline=true;media.src=i.file_url||('/api/library/images/'+i.sha256+'/file')}else{media=document.createElement('img');media.alt='Full size '+(i.original_name||'image');media.src=i.file_url||('/api/library/images/'+i.sha256+'/file')}
  const dl=el('dl');row(dl,'Type',i.media_type==='video'?'Video':'Image');row(dl,'Duration',i.duration_seconds?i.duration_seconds+' s':'');row(dl,'Source',LABEL[i.source]||i.source);row(dl,'Provider',i.provider);row(dl,'Model',i.model);
  if(i.prompt){dl.append(el('dt','Prompt'),el('dd',i.prompt,'prompt'))}else if(i.source==='ai'){dl.append(el('dt','Prompt'),el('dd','Not recorded (imported without a prompt)'))}
  row(dl,'Search query',i.search_query);
  if(i.source_url){dl.append(el('dt','Source URL'));const dd=el('dd');if(/^https?:\/\//i.test(i.source_url)){const a=el('a',i.source_url);a.href=i.source_url;a.rel='noopener noreferrer';a.target='_blank';dd.append(a)}else dd.textContent=i.source_url;dl.append(dd)}
  row(dl,'Licence',i.licence);row(dl,'Creator',i.creator);row(dl,'Attribution',i.attribution);row(dl,'Topic',i.topic);row(dl,'Category',i.category);row(dl,'Character',i.character);row(dl,'Tags',i.tags);
  row(dl,'Size',i.width?i.width+' × '+i.height:'');row(dl,'Added',i.created_at);row(dl,'Used by',i.used_by);row(dl,'Original name',i.original_name);row(dl,'SHA-256',i.sha256);
  d.append(media,dl);$('#imgDialogTitle').textContent=(LABEL[i.source]||i.source)+' '+(i.media_type==='video'?'video':'image');$('#imgDialog').showModal();$('#imgClose').focus()}
$('#imgClose').onclick=()=>$('#imgDialog').close();
$('#imgDialog').addEventListener('close',()=>{if(opener)opener.focus()});
$('#imgDialog').addEventListener('click',e=>{if(e.target===$('#imgDialog'))$('#imgDialog').close()});
$('#imgClearSelected').onclick=()=>{selected.clear();document.querySelectorAll('.img-pick').forEach(c=>c.checked=false);$('#imgCopyNotice').textContent='';renderSelected()};
$('#imgCopySelected').onclick=async()=>{const payload=[...selected.values()].map(x=>({sha256:x.sha256,media_type:x.media_type,name:x.original_name,topic:x.topic,tags:x.tags,file_url:x.file_url||('/api/library/images/'+x.sha256+'/file')}));try{await navigator.clipboard.writeText(JSON.stringify(payload,null,2));$('#imgCopyNotice').textContent='Copied '+payload.length+' item(s) as JSON.'}catch(_){$('#imgCopyNotice').textContent=JSON.stringify(payload)}};
async function load(reset){const mine=++token;if(reset){offset=0;$('#imgGrid').replaceChildren();$('#imgState').textContent='Loading…'}
  const q=new URLSearchParams({limit:PAGE,offset});if($('#imgQ').value.trim())q.set('q',$('#imgQ').value.trim());if($('#imgSource').value)q.set('source',$('#imgSource').value);if($('#imgType').value)q.set('media_type',$('#imgType').value);if($('#imgCategory').value)q.set('category',$('#imgCategory').value);
  try{const data=await get('/api/library/images?'+q);if(mine!==token)return;$('#imgGrid').append(...data.images.map(card));offset+=data.images.length;
    $('#imgMore').hidden=data.images.length<PAGE;
    $('#imgState').textContent=offset?('Showing '+offset+' of '+data.total_matching+' matching asset'+(data.total_matching===1?'':'s')+'.'):(data.total?'No assets match this filter.':'The library is empty. Import assets with scripts/asset_catalog.py (see docs/asset-library.md).')}
  catch(error){if(mine===token)$('#imgState').textContent='Could not load library: '+error.message}}
$('#imgMore').onclick=()=>load(false);
$('#imgSource').onchange=()=>load(true);
$('#imgType').onchange=()=>load(true);
$('#imgCategory').onchange=()=>load(true);
$('#imgQ').addEventListener('input',()=>{clearTimeout(timer);timer=setTimeout(()=>load(true),250)});
async function loadDesigns(){try{designs=await get('/api/library/characters');const select=$('#designList'),value=select.value;select.replaceChildren(new Option('New design',''));for(const d of designs)select.add(new Option(d.name,d.name));select.value=value;$('#designState').textContent=designs.length?'':'No character designs saved yet.'}catch(e){$('#designState').textContent='Could not load designs: '+e.message}}
$('#designList').onchange=()=>{const d=designs.find(x=>x.name===$('#designList').value);$('#designName').value=d?.name||'';$('#designName').readOnly=!!d;$('#designCategory').value=d?.category||'mahabharat';$('#designDescription').value=d?.description||'';$('#designTraits').value=(d?.fixed_traits||[]).join('\n');$('#designRefs').value=(d?.reference_sha256s||[]).join('\n')};
$('#designUseSelected').onclick=()=>{const refs=new Set($('#designRefs').value.split('\n').map(x=>x.trim()).filter(Boolean));for(const item of selected.values())if(item.media_type==='image')refs.add(item.sha256);$('#designRefs').value=[...refs].join('\n');$('#designState').textContent='Selected images added to the form. Save to apply.'};
$('#designForm').onsubmit=async e=>{e.preventDefault();const b=$('#designSave');b.disabled=true;$('#designState').textContent='Saving…';const lines=s=>s.split('\n').map(x=>x.trim()).filter(Boolean);try{const r=await fetch('/api/library/characters',{method:'PUT',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:$('#designName').value,category:$('#designCategory').value,description:$('#designDescription').value,fixed_traits:lines($('#designTraits').value),reference_sha256s:lines($('#designRefs').value)})});if(!r.ok){const data=await r.json();throw Error(data.detail||'Save failed')}const d=await r.json();await loadDesigns();$('#designList').value=d.name;$('#designList').onchange();$('#designState').textContent='Design saved.'}catch(error){$('#designState').textContent='Could not save design: '+error.message}finally{b.disabled=false}};
loadDesigns();load(true);
''' + STUDIO_STATIC_MENU_SCRIPT + '''
</script>'''


def render_images_html(username: str | None = None) -> str:
    head = '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Media library — TubeForge</title>' + _STYLE
    return head + wrap_studio_page("images", username, "Workspace / Media library", _MAIN) + _SCRIPT + "</html>"


def _public(record) -> dict:
    data = record.as_dict()
    data.pop("path", None)  # storage layout is not exposed
    data.pop("prompt_hash", None)
    return data


def register_image_library_routes(app, runtime) -> None:
    def catalog() -> ImageCatalog:
        return ImageCatalog()

    def known(sha: str):
        if len(sha) != 64 or not set(sha) <= _SHA_CHARS:
            raise HTTPException(status_code=404, detail="image not found")
        record = catalog().get(sha)
        if record is None:
            raise HTTPException(status_code=404, detail="image not found")
        return record

    @app.get("/library/images", response_class=HTMLResponse, include_in_schema=False)
    def images_page(request: Request):
        session = runtime.auth.session(request.cookies.get("tubeforge_session"))
        return render_images_html(runtime.auth.username_for(session.user_id) if session else None)

    @app.get("/api/library/characters", tags=["library"])
    def list_characters():
        return catalog().designs()

    @app.put("/api/library/characters", tags=["library"])
    def save_character(body: dict):
        try:
            return catalog().save_design(body)
        except (ValueError, TypeError) as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

    @app.get("/api/library/images", tags=["library"])
    def list_images(q: str | None = Query(default=None, max_length=200), source: str | None = None,
                    media_type: str | None = Query(default=None, max_length=20),
                    tag: str | None = Query(default=None, max_length=100),
                    category: str | None = Query(default=None, max_length=20),
                    limit: int = Query(default=60, ge=1, le=200), offset: int = Query(default=0, ge=0)):
        if category and category not in CATEGORIES:
            raise HTTPException(status_code=422, detail="invalid category")
        if source and source not in (*SOURCES, "generation"):
            raise HTTPException(status_code=422, detail=f"source must be one of {', '.join(SOURCES)}")
        if media_type and media_type not in MEDIA_TYPES:
            raise HTTPException(status_code=422, detail=f"media_type must be one of {', '.join(MEDIA_TYPES)}")
        library = catalog()
        # Combine registered final artifacts with catalog media before slicing, so all filters and pagination agree.
        records = [] if source == "generation" else [_public(r) for r in library.find(q, tag, source or None, None, 1000000, 0, media_type=media_type or None, category=category or None)]
        finals = []
        if hasattr(runtime, "jobs") and hasattr(runtime, "artifacts") and not tag and source in (None, "", "generation") and media_type in (None, "", "video"):
            start = 0
            while True:
                jobs = runtime.jobs.list_recent(limit=200, offset=start)
                for job in jobs:
                    artifact = runtime.artifacts.get(job.id, JobState.FINAL_RENDERING, "final")
                    if artifact is None:
                        continue
                    from pathlib import Path
                    if not Path(artifact.path).is_file():
                        continue
                    topic = job.request.topic
                    cat = category_for(topic + " " + str(getattr(job.request, "prompt_version", "")))
                    if category and cat != category or q and q.casefold() not in topic.casefold():
                        continue
                    finals.append({"sha256": artifact.checksum_sha256, "media_type": "video", "source": "generation", "original_name": topic, "topic": topic, "category": cat, "created_at": artifact.created_at.isoformat() if getattr(artifact, "created_at", None) else job.created_at.isoformat(), "tags": [], "file_url": f"/api/jobs/{job.id}/artifacts/final"})
                if len(jobs) < 200:
                    break
                start += len(jobs)
        combined = sorted(records + finals, key=lambda x: x.get("created_at") or "", reverse=True)
        return {"images": combined[offset:offset + limit], "total": library.count() + len(finals), "total_matching": len(combined)}

    @app.get("/api/library/images/{sha}", tags=["library"])
    def image_detail(sha: str):
        return _public(known(sha))

    @app.get("/api/library/images/{sha}/thumb", tags=["library"])
    def image_thumb(sha: str):
        record = known(sha)
        library = catalog()
        path = library.thumbnail(record.sha256)
        if path is None:
            raise HTTPException(status_code=404, detail="thumbnail unavailable")
        return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})

    @app.get("/api/library/images/{sha}/file", tags=["library"])
    def image_file(sha: str):
        record = known(sha)
        path = catalog().abs_path(record)
        if not path.is_file():
            raise HTTPException(status_code=404, detail="image file missing")
        return FileResponse(path, media_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream", headers={"Cache-Control": "private, max-age=86400"})
