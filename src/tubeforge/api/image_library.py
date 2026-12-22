"""Read-only Images page and API over the image library (src/tubeforge/assets/image_catalog.py).

Files are only ever served by sha256: the id is validated as 64 hex characters and the path comes from the
catalogue row, so no client-supplied path reaches the filesystem. The global dashboard middleware requires a session.
"""
import mimetypes

from fastapi import HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse

from tubeforge.api.studio_shell import STUDIO_STATIC_MENU_SCRIPT, wrap_studio_page
from tubeforge.assets.image_catalog import MEDIA_TYPES, SOURCES, ImageCatalog

_SHA_CHARS = set("0123456789abcdef")

_STYLE = '''<style>
.img-tools{display:flex;flex-wrap:wrap;gap:.75rem;align-items:end;margin:1rem 0}
.img-tools label{display:grid;gap:.25rem;font-size:13px;color:var(--tf-muted)}
.img-tools input,.img-tools select{min-width:0;box-sizing:border-box;padding:.5rem .65rem;border:1px solid var(--tf-line-strong);border-radius:var(--tf-radius-md);background:var(--tf-input);color:var(--tf-text);font:inherit}
.img-tools input[type=search]{width:min(100%,22rem)}
.img-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:.75rem;margin:0;padding:0;list-style:none}
.img-card{position:relative;display:flex;flex-direction:column;align-items:stretch;width:100%;height:auto;min-height:0;padding:0;border:1px solid var(--tf-line);border-radius:var(--tf-radius-lg);background:var(--tf-surface);color:var(--tf-text);overflow:hidden;cursor:pointer;text-align:left;font:inherit}
.img-card:hover{border-color:var(--tf-line-strong)}
.img-card img{display:block;flex:none;width:100%;height:auto;aspect-ratio:3/4;object-fit:cover;background:var(--tf-input)}
.img-card .cap{display:block;padding:.4rem .6rem;font-size:12px;color:var(--tf-muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.img-badge{position:absolute;top:.4rem;left:.4rem;padding:.1rem .45rem;border-radius:var(--tf-radius-sm);font-size:11px;font-weight:600;background:var(--tf-info-soft);color:var(--tf-info)}
.img-badge.stock{background:var(--tf-ok-soft);color:var(--tf-ok)}.img-badge.upload{background:var(--tf-warn-soft);color:var(--tf-warn)}
.img-type-badge{position:absolute;top:.4rem;right:.4rem;padding:.1rem .45rem;border-radius:var(--tf-radius-sm);font-size:11px;font-weight:600;background:var(--tf-surface);color:var(--tf-text);border:1px solid var(--tf-line-strong)}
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
<div class="studio-page-head"><div><h1>Images &amp; videos</h1><p class="sub">Every AI-generated image, Veo video clip, or stock asset is saved once here with tags and canonical names so future runs reuse them instead of regenerating. Read-only: nothing on this page spends money.</p></div></div>
<section class="panel" aria-labelledby="imgTitle"><h2 id="imgTitle">Media library</h2>
<form class="img-tools" id="imgTools" role="search" onsubmit="return false">
<label>Search<input id="imgQ" type="search" placeholder="prompt, tags, topic, creator, filename" autocomplete="off"></label>
<label>Type<select id="imgType"><option value="">Images &amp; videos</option><option value="image">Images only</option><option value="video">Videos only</option></select></label>
<label>Source<select id="imgSource"><option value="">All sources</option><option value="ai">AI</option><option value="stock">Stock</option><option value="upload">Upload</option></select></label>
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
<dialog id="imgDialog" class="img-dialog" aria-labelledby="imgDialogTitle"><div class="row"><h2 id="imgDialogTitle">Asset</h2><button type="button" class="secondary" id="imgClose">Close</button></div><div id="imgDetail" class="img-detail"></div></dialog>
</main>'''

_SCRIPT = r'''
<script>
const $=s=>document.querySelector(s);function el(t,x,c){const e=document.createElement(t);if(x!==undefined)e.textContent=x;if(c)e.className=c;return e}
const PAGE=60;let offset=0,timer=null,token=0,opener=null;const selected=new Map();
const LABEL={ai:'AI',stock:'Stock',upload:'Upload'};
async function get(path){const r=await fetch(path,{credentials:'same-origin'});if(!r.ok){let d='';try{d=(await r.json()).detail}catch(_){}throw new Error(d||('Request failed ('+r.status+')'))}return r.json()}
function renderSelected(){const tray=$('#imgSelectedTray'),list=$('#imgSelectedList');tray.hidden=selected.size===0;$('#imgSelectedCount').textContent=selected.size+' selected';list.replaceChildren();for(const item of selected.values()){const li=el('li',(item.media_type==='video'?'[Video] ':'[Image] ')+(item.original_name||item.sha256.slice(0,12))+(item.tags&&item.tags.length?' — '+item.tags.join(', '):'')+' ('+item.sha256.slice(0,12)+')');list.append(li)}}
function card(i){const li=el('li','','img-wrap'),b=el('button','','img-card');b.type='button';const kind=i.media_type==='video'?'video':'image';b.setAttribute('aria-label',(LABEL[i.source]||i.source)+' '+kind+' '+(i.original_name||i.sha256.slice(0,8)));
  const img=document.createElement('img');img.loading='lazy';img.alt='';img.src='/api/library/images/'+i.sha256+'/thumb';b.append(img,el('span',LABEL[i.source]||i.source,'img-badge '+i.source));
  if(i.media_type==='video'){b.append(el('span','Video'+(i.duration_seconds?' · '+Math.round(i.duration_seconds)+'s':''),'img-type-badge'))}
  b.append(el('span',(i.original_name||i.prompt||i.search_query||i.sha256.slice(0,12)),'cap'));
  b.onclick=()=>{opener=b;show(i)};
  const cb=document.createElement('input');cb.type='checkbox';cb.className='img-pick';cb.checked=selected.has(i.sha256);cb.setAttribute('aria-label','Select '+(i.original_name||i.sha256.slice(0,8)));
  cb.onchange=()=>{if(cb.checked)selected.set(i.sha256,i);else selected.delete(i.sha256);renderSelected()};
  li.append(b,cb);return li}
function row(dl,k,v){if(v===null||v===undefined||v===''||(Array.isArray(v)&&!v.length))return;dl.append(el('dt',k),el('dd',Array.isArray(v)?v.join(', '):String(v)))}
function show(i){const d=$('#imgDetail');d.replaceChildren();let media;if(i.media_type==='video'){media=document.createElement('video');media.controls=true;media.muted=true;media.loop=true;media.playsInline=true;media.src='/api/library/images/'+i.sha256+'/file'}else{media=document.createElement('img');media.alt='Full size '+(i.original_name||'image');media.src='/api/library/images/'+i.sha256+'/file'}
  const dl=el('dl');row(dl,'Type',i.media_type==='video'?'Video':'Image');row(dl,'Duration',i.duration_seconds?i.duration_seconds+' s':'');row(dl,'Source',LABEL[i.source]||i.source);row(dl,'Provider',i.provider);row(dl,'Model',i.model);
  if(i.prompt){dl.append(el('dt','Prompt'),el('dd',i.prompt,'prompt'))}else if(i.source==='ai'){dl.append(el('dt','Prompt'),el('dd','Not recorded (imported without a prompt)'))}
  row(dl,'Search query',i.search_query);
  if(i.source_url){dl.append(el('dt','Source URL'));const dd=el('dd');if(/^https?:\/\//i.test(i.source_url)){const a=el('a',i.source_url);a.href=i.source_url;a.rel='noopener noreferrer';a.target='_blank';dd.append(a)}else dd.textContent=i.source_url;dl.append(dd)}
  row(dl,'Licence',i.licence);row(dl,'Creator',i.creator);row(dl,'Attribution',i.attribution);row(dl,'Topic',i.topic);row(dl,'Tags',i.tags);
  row(dl,'Size',i.width?i.width+' × '+i.height:'');row(dl,'Added',i.created_at);row(dl,'Used by',i.used_by);row(dl,'Original name',i.original_name);row(dl,'SHA-256',i.sha256);
  d.append(media,dl);$('#imgDialogTitle').textContent=(LABEL[i.source]||i.source)+' '+(i.media_type==='video'?'video':'image');$('#imgDialog').showModal();$('#imgClose').focus()}
$('#imgClose').onclick=()=>$('#imgDialog').close();
$('#imgDialog').addEventListener('close',()=>{if(opener)opener.focus()});
$('#imgDialog').addEventListener('click',e=>{if(e.target===$('#imgDialog'))$('#imgDialog').close()});
$('#imgClearSelected').onclick=()=>{selected.clear();document.querySelectorAll('.img-pick').forEach(c=>c.checked=false);$('#imgCopyNotice').textContent='';renderSelected()};
$('#imgCopySelected').onclick=async()=>{const payload=[...selected.values()].map(x=>({sha256:x.sha256,media_type:x.media_type,name:x.original_name,topic:x.topic,tags:x.tags,file_url:'/api/library/images/'+x.sha256+'/file'}));try{await navigator.clipboard.writeText(JSON.stringify(payload,null,2));$('#imgCopyNotice').textContent='Copied '+payload.length+' item(s) as JSON.'}catch(_){$('#imgCopyNotice').textContent=JSON.stringify(payload)}};
async function load(reset){const mine=++token;if(reset){offset=0;$('#imgGrid').replaceChildren();$('#imgState').textContent='Loading…'}
  const q=new URLSearchParams({limit:PAGE,offset});if($('#imgQ').value.trim())q.set('q',$('#imgQ').value.trim());if($('#imgSource').value)q.set('source',$('#imgSource').value);if($('#imgType').value)q.set('media_type',$('#imgType').value);
  try{const data=await get('/api/library/images?'+q);if(mine!==token)return;$('#imgGrid').append(...data.images.map(card));offset+=data.images.length;
    $('#imgMore').hidden=data.images.length<PAGE;
    $('#imgState').textContent=offset?('Showing '+offset+' of '+data.total_matching+' matching asset'+(data.total_matching===1?'':'s')+' ('+data.total+' in the library).'):(data.total?'No assets match this filter.':'The library is empty. Import assets with scripts/asset_catalog.py (see docs/asset-library.md).')}
  catch(error){if(mine===token)$('#imgState').textContent='Could not load library: '+error.message}}
$('#imgMore').onclick=()=>load(false);
$('#imgSource').onchange=()=>load(true);
$('#imgType').onchange=()=>load(true);
$('#imgQ').addEventListener('input',()=>{clearTimeout(timer);timer=setTimeout(()=>load(true),250)});
load(true);
''' + STUDIO_STATIC_MENU_SCRIPT + '''
</script>'''


def render_images_html(username: str | None = None) -> str:
    head = '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Images — TubeForge</title>' + _STYLE
    return head + wrap_studio_page("images", username, "Workspace / Images", _MAIN) + _SCRIPT + "</html>"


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

    @app.get("/api/library/images", tags=["library"])
    def list_images(q: str | None = Query(default=None, max_length=200), source: str | None = None,
                    media_type: str | None = Query(default=None, max_length=20),
                    tag: str | None = Query(default=None, max_length=100),
                    limit: int = Query(default=60, ge=1, le=200), offset: int = Query(default=0, ge=0)):
        if source and source not in SOURCES:
            raise HTTPException(status_code=422, detail=f"source must be one of {', '.join(SOURCES)}")
        if media_type and media_type not in MEDIA_TYPES:
            raise HTTPException(status_code=422, detail=f"media_type must be one of {', '.join(MEDIA_TYPES)}")
        library = catalog()
        records = library.find(q, tag, source or None, None, limit, offset, media_type=media_type or None)
        return {"images": [_public(r) for r in records], "total": library.count(),
                "total_matching": library.count(q, tag, source or None, media_type=media_type or None)}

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
