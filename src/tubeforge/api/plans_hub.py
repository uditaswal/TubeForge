"""Read-only All Plans catalogue page and API (/plans, /api/plans).

Aggregates every active content series plan, tracked episode spec (config/series/),
feature roadmap (docs/*-plan.md, excluding docs/archive/), and saved batch plan in one
place. Read-only: never starts jobs, spends credits, or accepts client file paths.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from pathlib import Path
from typing import Any

from fastapi import HTTPException, Query, Request
from fastapi.responses import HTMLResponse

from tubeforge.api.studio_shell import STUDIO_STATIC_MENU_SCRIPT, wrap_studio_page

_LOG = logging.getLogger(__name__)
REPO_ROOT = Path(__file__).resolve().parents[3]

_CONTENT_PLAN_NAMES = {
    "dsa-ai-era-series-plan.md",
    "system-design-ai-era-series-plan.md",
    "mahabharata-shorts-series-plan.md",
    "system-design-video-plan.md",
    "longform-tech.md",
    "longform-hindi-ramayan.md",
    "longform-hindi-mahabharat.md",
    "series-production.md",
    "VIDEO_CREATION_GUIDE.md",
}

_CATEGORY_LABELS = {
    "series": "Content & series",
    "episode": "Episode spec",
    "roadmap": "Feature roadmap",
    "batch": "Batch plan",
}


def _plan_id(kind: str, rel_path: str) -> str:
    digest = hashlib.sha256(f"{kind}:{rel_path}".encode("utf-8")).hexdigest()[:12]
    slug = re.sub(r"[^a-z0-9]+", "-", rel_path.casefold()).strip("-")[:40]
    return f"{kind}-{slug}-{digest}"


def _parse_markdown_meta(path: Path, root: Path, category: str) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    title = path.stem.replace("-", " ").replace("_", " ").capitalize()
    summary = ""
    headings: list[str] = []
    for raw in lines:
        s = raw.strip()
        if s.startswith("# ") and title == path.stem.replace("-", " ").replace("_", " ").capitalize():
            title = s[2:].strip()
        elif s.startswith("## "):
            headings.append(s[3:].strip())
        elif not summary and s and not s.startswith(("#", ">", "|", "-", "```", "!")):
            summary = re.sub(r"[`*_]", "", s)[:220]
    if not summary:
        for raw in lines:
            s = raw.strip().lstrip("> ").strip()
            if s and not s.startswith("#"):
                summary = re.sub(r"[`*_]", "", s)[:220]
                break
    rel = path.relative_to(root).as_posix()
    return {
        "id": _plan_id(category, rel),
        "category": category,
        "category_label": _CATEGORY_LABELS[category],
        "title": title,
        "summary": summary or "Markdown plan document.",
        "path": rel,
        "headings": headings[:24],
        "meta": f"{len(headings)} sections · {len(lines)} lines",
        "_abs_path": path,
        "_kind": "markdown",
    }


def _parse_episode_spec(path: Path, root: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or "episode" not in data or "title" not in data:
        return None
    series = str(data.get("series") or path.parent.name)
    ep_num = int(data["episode"])
    lines_count = len(data.get("lines") or [])
    stills = data.get("stills") or []
    overlays_count = len(data.get("overlays") or [])
    clips_count = sum(1 for s in stills if isinstance(s, dict) and s.get("video_clip"))
    rel = path.relative_to(root).as_posix()
    bits = [f"{series.capitalize()} Ep {ep_num:02d}", f"{lines_count} lines", f"{len(stills)} stills"]
    if overlays_count:
        bits.append(f"{overlays_count} overlays")
    if clips_count:
        bits.append(f"{clips_count} video clips")
    return {
        "id": _plan_id("episode", rel),
        "category": "episode",
        "category_label": _CATEGORY_LABELS["episode"],
        "title": f"{series.capitalize()} Ep {ep_num:02d}: {data['title']}",
        "summary": str(data.get("source") or "Tracked series episode specification.")[:220],
        "path": rel,
        "headings": [f"Line {i + 1}: {line[:70]}" for i, line in enumerate(data.get("lines") or [])],
        "meta": " · ".join(bits),
        "_abs_path": path,
        "_kind": "episode",
    }


def discover_plans(root: Path | None = None, runtime: Any = None, *, warnings: list[str] | None = None) -> list[dict[str, Any]]:
    """Collect all active plans from docs/, config/series/, and optional DB batch plans."""
    base = Path(root or REPO_ROOT)
    items: list[dict[str, Any]] = []
    docs_dir = base / "docs"
    if docs_dir.is_dir():
        for md in sorted(docs_dir.glob("*.md")):
            if md.name in _CONTENT_PLAN_NAMES:
                items.append(_parse_markdown_meta(md, base, "series"))
            elif md.name.endswith("-plan.md") or md.name == "batch-plans.md":
                items.append(_parse_markdown_meta(md, base, "roadmap"))

    series_root = base / "config" / "series"
    if series_root.is_dir():
        for spec_path in sorted(series_root.glob("*/*.json")):
            parsed = _parse_episode_spec(spec_path, base)
            if parsed:
                items.append(parsed)

    # Include saved DB batch plans via BatchPlanRepository.list() and surface any retrieval error.
    if runtime is not None and getattr(runtime, "database", None) is not None:
        try:
            from tubeforge.db.batch_plans import BatchPlanRepository
            rows = BatchPlanRepository(runtime.database.session_factory).list()
            for row in rows:
                short = row.get("short") or {}
                sid = str(short.get("id") or row.get("id") or "")
                plan_group = str(row.get("plan_id") or "default")
                if not sid:
                    continue
                items.append({
                    "id": _plan_id("batch", f"{plan_group}/{sid}"),
                    "category": "batch",
                    "category_label": _CATEGORY_LABELS["batch"],
                    "title": str(short.get("title") or f"Batch short {sid}"),
                    "summary": str(short.get("concept") or f"Saved batch short ({sid}) in plan {plan_group}.")[:220],
                    "path": f"db:batch_plans/{plan_group}/{sid}",
                    "headings": [f"Status: {row.get('status', 'unknown')}", f"Plan: {plan_group}"],
                    "meta": f"Plan {plan_group} · {row.get('status', 'ready')}",
                    "_kind": "batch",
                    "_content": json.dumps(row, ensure_ascii=False, indent=2),
                })
        except Exception:
            _LOG.warning("Saved batch plans could not be loaded for /plans", exc_info=True)
            if warnings is not None:
                warnings.append("Saved batch plans could not be loaded right now; showing repository plans only.")

    order = {"series": 0, "episode": 1, "roadmap": 2, "batch": 3}
    items.sort(key=lambda row: (order.get(row["category"], 9), row["title"].casefold()))
    return items


def _public_item(item: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in item.items() if not k.startswith("_")}


def _plan_detail(item: dict[str, Any]) -> dict[str, Any]:
    pub = _public_item(item)
    kind = item.get("_kind")
    if kind == "markdown":
        pub["content"] = item["_abs_path"].read_text(encoding="utf-8", errors="replace")
    elif kind == "episode":
        data = json.loads(item["_abs_path"].read_text(encoding="utf-8"))
        pub["content"] = json.dumps(data, ensure_ascii=False, indent=2)
    else:
        pub["content"] = item.get("_content", "")
    return pub


_STYLE = """<style>
.plans-stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:.75rem;margin-bottom:1.25rem}
.plans-stat{padding:.75rem .9rem;border:1px solid var(--tf-line);border-radius:var(--tf-radius-lg);background:var(--tf-surface)}
.plans-stat .num{display:block;font-size:20px;font-weight:600;color:var(--tf-text);line-height:1.2}
.plans-stat .lbl{display:block;font-size:12px;color:var(--tf-muted);margin-top:.15rem}
.plans-tools{display:flex;flex-wrap:wrap;gap:.75rem;align-items:end;margin:0 0 1rem}
.plans-tools label{display:grid;gap:.25rem;font-size:13px;color:var(--tf-muted)}
.plans-tools input,.plans-tools select{min-width:0;box-sizing:border-box;padding:.5rem .65rem;border:1px solid var(--tf-line-strong);border-radius:var(--tf-radius-md);background:var(--tf-input);color:var(--tf-text);font:inherit}
.plans-tools input[type=search]{width:min(100%,22rem)}
.plans-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:.85rem;margin:0;padding:0;list-style:none}
.plan-card{display:flex;flex-direction:column;gap:.45rem;width:100%;height:100%;padding:.9rem 1rem;border:1px solid var(--tf-line);border-radius:var(--tf-radius-lg);background:var(--tf-surface);color:var(--tf-text);text-align:left;cursor:pointer;font:inherit}
.plan-card:hover,.plan-card:focus-visible{border-color:var(--tf-line-strong);background:var(--tf-raised)}
.plan-badge{display:inline-block;align-self:flex-start;padding:.12rem .5rem;border-radius:var(--tf-radius-sm);font-size:12px;font-weight:500;background:var(--tf-info-soft);color:var(--tf-info)}
.plan-badge[data-cat="episode"]{background:var(--tf-ok-soft);color:var(--tf-ok)}
.plan-badge[data-cat="roadmap"]{background:var(--tf-warn-soft);color:var(--tf-warn)}
.plan-title{font-size:16px;font-weight:600;color:var(--tf-text);margin:0;line-height:1.35}
.plan-summary{font-size:13px;color:var(--tf-muted);margin:0;line-height:1.45;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.plan-meta{font-size:12px;color:var(--tf-muted);margin-top:auto;padding-top:.35rem;border-top:1px solid var(--tf-line);overflow-wrap:anywhere}
dialog.plan-dialog{width:min(96vw,60rem);max-height:90vh;overflow:auto;padding:1.1rem;border:1px solid var(--tf-line-strong);border-radius:var(--tf-radius-lg);background:var(--tf-surface);color:var(--tf-text)}
dialog.plan-dialog>.row{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:.75rem;margin-bottom:.75rem}
.plan-outline{display:flex;flex-wrap:wrap;gap:.4rem;margin:.5rem 0 1rem;padding:0;list-style:none}
.plan-outline li{padding:.2rem .55rem;border:1px solid var(--tf-line);border-radius:var(--tf-radius-sm);background:var(--tf-raised);font-size:12px;color:var(--tf-muted)}
.plan-body{margin:0;padding:.9rem;border:1px solid var(--tf-line);border-radius:var(--tf-radius-md);background:var(--tf-input);color:var(--tf-text);font-family:var(--tf-font-mono);font-size:13px;line-height:1.5;white-space:pre-wrap;overflow-wrap:anywhere}
.plans-warn{margin:0 0 1rem;padding:.65rem .85rem;border:1px solid var(--tf-warn);border-radius:var(--tf-radius-md);background:var(--tf-warn-soft);color:var(--tf-warn);font-size:13px;font-weight:500}
</style>
"""

_MAIN = """<main>
<div class="studio-page-head"><div><h1>All plans</h1><p class="sub">Read-only overview of every content series plan, episode spec, feature roadmap, and saved batch plan in one place. Nothing on this page starts a generation or spends credits.</p></div></div>
<section class="plans-stats" id="plansStats" aria-label="Plan counts"></section>
<section class="panel" aria-labelledby="plansTitle"><h2 id="plansTitle">Planned work</h2>
<form class="plans-tools" id="plansTools" role="search" onsubmit="return false">
<label>Search<input id="plansQ" type="search" placeholder="DSA, Mahabharata, publishing, ep11…" autocomplete="off"></label>
<label>Category<select id="plansCat"><option value="">All categories</option><option value="series">Content &amp; series</option><option value="episode">Episode specs</option><option value="roadmap">Feature roadmaps</option><option value="batch">Batch plans</option></select></label>
<button type="button" class="secondary" id="plansRefresh">Refresh</button>
</form>
<p id="plansWarn" class="plans-warn" role="alert" hidden></p>
<p id="plansState" class="sub" role="status" aria-live="polite">Loading plans…</p>
<ul id="plansGrid" class="plans-grid"></ul>
</section>
<dialog id="planDialog" class="plan-dialog" aria-labelledby="planDialogTitle">
<div class="row"><h2 id="planDialogTitle">Plan</h2><button type="button" class="secondary" id="planDialogClose">Close</button></div>
<p id="planDialogMeta" class="sub"></p>
<ul id="planDialogOutline" class="plan-outline"></ul>
<p id="planDialogStatus" class="sub" role="status" aria-live="polite"></p>
<pre id="planDialogBody" class="plan-body" data-document data-document-name="plan"></pre>
</dialog>
</main>"""

_SCRIPT = r"""<script>
(()=>{
const $=s=>document.querySelector(s);
let opener=null, reqId=0;
function el(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;}
async function getJson(url){
  const r=await fetch(url,{credentials:'same-origin'});
  if(r.status===401){location.assign('/login');throw new Error('Sign in required.');}
  if(!r.ok){let d='';try{d=(await r.json()).detail;}catch(_){}throw new Error(d||('Request failed ('+r.status+')'));}
  return r.json();
}
function renderStats(counts){
  const box=$('#plansStats');box.replaceChildren();
  const defs=[['Total plans',counts.total||0],['Content & series',counts.series||0],['Episode specs',counts.episode||0],['Feature roadmaps',counts.roadmap||0]];
  if(counts.batch)defs.push(['Batch plans',counts.batch]);
  for(const [label,num] of defs){
    const card=el('div',undefined,'plans-stat');
    card.append(el('span',String(num),'num'),el('span',label,'lbl'));
    box.append(card);
  }
}
async function openPlan(item,trigger){
  opener=trigger||document.activeElement;
  const dlg=$('#planDialog');
  $('#planDialogTitle').textContent=item.title;
  $('#planDialogMeta').textContent=item.category_label+' · '+item.path+' · '+item.meta;
  const out=$('#planDialogOutline');out.replaceChildren();
  for(const h of (item.headings||[]).slice(0,12))out.append(el('li',h));
  $('#planDialogStatus').textContent='Loading plan details…';
  $('#planDialogBody').textContent='';
  if(typeof dlg.showModal==='function'){if(!dlg.open)dlg.showModal();}else{dlg.setAttribute('open','');}
  try{
    const detail=await getJson('/api/plans/'+encodeURIComponent(item.id));
    $('#planDialogStatus').textContent='';
    $('#planDialogBody').textContent=detail.content||'';
  }catch(err){
    $('#planDialogStatus').textContent='Could not load plan content: '+err.message;
  }
}
function closeDialog(){
  const dlg=$('#planDialog');
  if(dlg.open&&typeof dlg.close==='function')dlg.close();else dlg.removeAttribute('open');
  if(opener&&typeof opener.focus==='function')opener.focus();
}
$('#planDialogClose').addEventListener('click',closeDialog);
$('#planDialog').addEventListener('cancel',e=>{e.preventDefault();closeDialog();});
async function loadPlans(){
  const id=++reqId;
  const q=$('#plansQ').value.trim(), cat=$('#plansCat').value;
  const params=new URLSearchParams();
  if(q)params.set('q',q);
  if(cat)params.set('category',cat);
  $('#plansState').textContent='Loading plans…';
  $('#plansRefresh').disabled=true;
  try{
    const data=await getJson('/api/plans'+(params.toString()?'?'+params.toString():''));
    if(id!==reqId)return;
    renderStats(data.counts||{});
    const warnEl=$('#plansWarn');
    if(Array.isArray(data.warnings)&&data.warnings.length){warnEl.textContent=data.warnings.join(' ');warnEl.hidden=false;}else{warnEl.textContent='';warnEl.hidden=true;}
    const grid=$('#plansGrid');grid.replaceChildren();
    if(!data.items.length){
      $('#plansState').textContent=q||cat?'No plans match your filter.':'No plans found.';
      return;
    }
    $('#plansState').textContent='Showing '+data.items.length+' of '+(data.counts?.total||data.items.length)+' plans.';
    for(const item of data.items){
      const li=el('li');
      const btn=el('button',undefined,'plan-card');btn.type='button';
      const badge=el('span',item.category_label,'plan-badge');badge.dataset.cat=item.category;
      btn.append(badge,el('h3',item.title,'plan-title'),el('p',item.summary,'plan-summary'),el('div',item.meta+' · '+item.path,'plan-meta'));
      btn.addEventListener('click',()=>openPlan(item,btn));
      li.append(btn);grid.append(li);
    }
  }catch(err){
    if(id!==reqId)return;
    $('#plansState').textContent='Could not load plans: '+err.message;
  }finally{
    if(id===reqId)$('#plansRefresh').disabled=false;
  }
}
let timer=null;
$('#plansQ').addEventListener('input',()=>{clearTimeout(timer);timer=setTimeout(loadPlans,180);});
$('#plansCat').addEventListener('change',loadPlans);
$('#plansRefresh').addEventListener('click',loadPlans);
loadPlans();
})();
</script>"""


def render_plans_html(username: str | None = None) -> str:
    content = wrap_studio_page("plans", username, "Workspace / All plans", _MAIN)
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<title>All plans · TubeForge</title>'
        + _STYLE
        + "</head><body>"
        + content
        + _SCRIPT
        + "<script>"
        + STUDIO_STATIC_MENU_SCRIPT
        + "</script></body></html>"
    )


def register_plans_routes(app, runtime: Any = None, *, root: Path | None = None) -> None:
    """Mount the read-only /plans UI and /api/plans endpoints."""

    @app.get("/plans", response_class=HTMLResponse, include_in_schema=False)
    def plans_page(request: Request) -> HTMLResponse:
        username = getattr(request.state, "username", None)
        return HTMLResponse(render_plans_html(username))

    @app.get("/api/plans", tags=["plans"])
    def list_plans(
        q: str = Query(default="", max_length=200),
        category: str = Query(default="", max_length=40),
    ) -> dict[str, Any]:
        warnings: list[str] = []
        all_items = discover_plans(root=root, runtime=runtime, warnings=warnings)
        counts = {
            "total": len(all_items),
            "series": sum(1 for i in all_items if i["category"] == "series"),
            "episode": sum(1 for i in all_items if i["category"] == "episode"),
            "roadmap": sum(1 for i in all_items if i["category"] == "roadmap"),
            "batch": sum(1 for i in all_items if i["category"] == "batch"),
        }
        filtered = all_items
        if category:
            filtered = [i for i in filtered if i["category"] == category]
        needle = q.strip().casefold()
        if needle:
            filtered = [
                i for i in filtered
                if needle in i["title"].casefold()
                or needle in i["summary"].casefold()
                or needle in i["path"].casefold()
                or any(needle in h.casefold() for h in i["headings"])
            ]
        return {"counts": counts, "items": [_public_item(i) for i in filtered], "warnings": warnings}

    @app.get("/api/plans/{plan_id}", tags=["plans"])
    def get_plan(plan_id: str) -> dict[str, Any]:
        for item in discover_plans(root=root, runtime=runtime):
            if item["id"] == plan_id:
                return _plan_detail(item)
        raise HTTPException(status_code=404, detail="Plan not found.")
