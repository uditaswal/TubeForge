"""Costs & Timing telemetry page and JSON API (/telemetry, /api/telemetry/*).

Displays automatic per-video and per-stage wall-clock timing, audio tokens/characters,
image generation counts, and GCP VM compute duration/credit estimates recorded directly
by production scripts into ``production_runs`` and ``production_steps``.
"""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Query, Request
from fastapi.responses import HTMLResponse

from tubeforge.api.studio_shell import STUDIO_STATIC_MENU_SCRIPT, wrap_studio_page
from tubeforge.db.telemetry import TelemetryRepository

_STYLE = """<style>
.tel-wrap{display:grid;gap:20px;max-width:1360px;margin:0 auto;padding:24px 20px 64px}
.tel-head{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:flex-end;gap:12px}
.tel-head h1{margin:0;font-size:24px;font-weight:700;color:var(--tf-text)}
.tel-sub{margin:4px 0 0;font-size:14px;color:var(--tf-muted)}
.tel-kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px}
.tel-kpi{background:var(--tf-surface);border:1px solid var(--tf-line);border-radius:10px;padding:14px 16px}
.tel-kpi-lbl{font-size:12px;text-transform:uppercase;letter-spacing:.06em;color:var(--tf-muted)}
.tel-kpi-val{font-size:24px;font-weight:700;color:var(--tf-text);margin-top:4px;font-variant-numeric:tabular-nums}
.tel-kpi-meta{font-size:12px;color:var(--tf-faint);margin-top:4px}
.tel-panel{background:var(--tf-surface);border:1px solid var(--tf-line);border-radius:10px;padding:16px 18px}
.tel-panel h2{margin:0 0 10px;font-size:16px;font-weight:600;color:var(--tf-text)}
.tel-filters{display:flex;flex-wrap:wrap;gap:10px;align-items:center}
.tel-filters select,.tel-filters input,.tel-filters button{height:36px;border-radius:6px;border:1px solid var(--tf-line-strong);background:var(--tf-input);color:var(--tf-text);padding:0 10px;font-size:13px}
.tel-filters button{background:var(--tf-raised);cursor:pointer;font-weight:600}
.tel-filters button:hover{border-color:var(--tf-accent)}
.tel-grid-2{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:16px}
.tel-table-wrap{overflow-x:auto}
.tel-table{width:100%;border-collapse:collapse;font-size:13px;font-variant-numeric:tabular-nums}
.tel-table th,.tel-table td{padding:9px 10px;text-align:left;border-bottom:1px solid var(--tf-line);vertical-align:top}
.tel-table th{color:var(--tf-muted);font-weight:600;font-size:12px;text-transform:uppercase;letter-spacing:.04em}
.tel-badge{display:inline-block;padding:2px 8px;border-radius:999px;font-size:11px;font-weight:600;border:1px solid var(--tf-line-strong)}
.tel-ok{color:var(--tf-ok);background:var(--tf-ok-soft);border-color:transparent}
.tel-warn{color:var(--tf-warn);background:var(--tf-warn-soft);border-color:transparent}
.tel-bad{color:var(--tf-bad);background:var(--tf-bad-soft);border-color:transparent}
.tel-bar{height:8px;border-radius:999px;background:var(--tf-raised);overflow:hidden;min-width:90px;margin-top:4px}
.tel-bar i{display:block;height:100%;background:var(--tf-accent);border-radius:999px}
.tel-run{border:1px solid var(--tf-line);border-radius:8px;margin-bottom:10px;background:var(--tf-bg)}
.tel-run summary{cursor:pointer;padding:12px 14px;display:flex;flex-wrap:wrap;justify-content:space-between;gap:10px;list-style:none}
.tel-run summary::-webkit-details-marker{display:none}
.tel-run-title{font-weight:600;color:var(--tf-text)}
.tel-run-meta{font-size:12px;color:var(--tf-muted);display:flex;flex-wrap:wrap;gap:10px;align-items:center}
.tel-run-body{padding:0 14px 14px;border-top:1px solid var(--tf-line)}
.tel-mono{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px}
</style>"""

_MAIN = """<main class="tel-wrap" id="telemetryMain">
  <div class="tel-head">
    <div>
      <h1>Production Costs &amp; Timing</h1>
      <p class="tel-sub">Automatically captured per stage by <code>make.py</code>, <code>make_short.py</code>, and <code>import_videos.py</code> — durations, audio tokens/chars, images, and GCP VM usage.</p>
    </div>
    <div class="tel-filters" role="region" aria-label="Telemetry filters">
      <label for="telPipeline" class="sr-only">Pipeline</label>
      <select id="telPipeline" aria-label="Filter by pipeline">
        <option value="">All pipelines</option>
        <option value="longform-tech">Long-form tech</option>
        <option value="tech-short">Tech Shorts</option>
        <option value="series">Series</option>
      </select>
      <label for="telHost" class="sr-only">Host</label>
      <select id="telHost" aria-label="Filter by execution host">
        <option value="">All hosts</option>
        <option value="local">Local server</option>
        <option value="gcp-vm">GCP VM</option>
      </select>
      <label for="telSlug" class="sr-only">Search slug</label>
      <input id="telSlug" type="search" placeholder="Filter by slug…" aria-label="Filter by slug">
      <button type="button" id="telRefresh">Refresh</button>
    </div>
  </div>

  <div id="telStatus" class="tel-sub" role="status">Loading telemetry…</div>

  <section class="tel-kpis" id="telKpis" aria-label="Summary totals"></section>

  <div class="tel-grid-2">
    <section class="tel-panel">
      <h2>Time &amp; Spend by Stage</h2>
      <div class="tel-table-wrap"><table class="tel-table"><thead><tr><th>Stage</th><th>Runs</th><th>Total Time</th><th>Est. Cost</th></tr></thead><tbody id="telStageRows"></tbody></table></div>
    </section>
    <section class="tel-panel">
      <h2>Usage by Provider &amp; Model</h2>
      <div class="tel-table-wrap"><table class="tel-table"><thead><tr><th>Provider / Model</th><th>Calls</th><th>Usage</th><th>Est. Cost</th></tr></thead><tbody id="telProviderRows"></tbody></table></div>
    </section>
  </div>

  <section class="tel-panel">
    <h2>Recent Production Runs</h2>
    <div id="telRuns"></div>
  </section>
</main>"""

_SCRIPT = r"""<script>
(() => {
  const statusEl = document.querySelector('#telStatus');
  const kpisEl = document.querySelector('#telKpis');
  const stageRows = document.querySelector('#telStageRows');
  const provRows = document.querySelector('#telProviderRows');
  const runsEl = document.querySelector('#telRuns');
  const pipeEl = document.querySelector('#telPipeline');
  const hostEl = document.querySelector('#telHost');
  const slugEl = document.querySelector('#telSlug');
  const refreshBtn = document.querySelector('#telRefresh');

  const fmtDur = s => {
    s = Number(s || 0);
    if (s < 60) return s.toFixed(1) + 's';
    const m = Math.floor(s / 60), rem = Math.round(s % 60);
    if (m < 60) return `${m}m ${rem}s`;
    return `${Math.floor(m / 60)}h ${m % 60}m`;
  };
  const fmtUsd = v => '$' + Number(v || 0).toFixed(4);
  const fmtNum = n => Number(n || 0).toLocaleString();
  const el = (tag, cls, text) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  };

  function renderKpis(sum) {
    kpisEl.replaceChildren();
    const cards = [
      ['Total Est. Spend', fmtUsd(sum.total_cost_usd), `${sum.total_runs} runs (${sum.completed_runs} completed)`],
      ['Total Pipeline Time', fmtDur(sum.total_duration_s), `Audio generated: ${fmtDur(sum.total_audio_seconds)}`],
      ['TTS Tokens & Chars', `${fmtNum(sum.total_input_tokens + sum.total_output_tokens)} tok`, `In: ${fmtNum(sum.total_input_tokens)} · Out: ${fmtNum(sum.total_output_tokens)} · Chirp chars: ${fmtNum(sum.total_characters)}`],
      ['Images Generated', fmtNum(sum.total_images), 'Tracked custom illustrations'],
      ['GCP VM Compute', fmtDur(sum.total_vm_seconds), sum.total_vm_seconds > 0 ? 'Billed VM runtime tracked per step' : 'All tracked runs on local server'],
    ];
    for (const [lbl, val, meta] of cards) {
      const box = el('div', 'tel-kpi');
      box.append(el('div', 'tel-kpi-lbl', lbl), el('div', 'tel-kpi-val', val), el('div', 'tel-kpi-meta', meta));
      kpisEl.append(box);
    }
  }

  function renderTables(sum) {
    stageRows.replaceChildren();
    const maxD = Math.max(1, ...(sum.by_stage || []).map(x => x.duration_s || 0));
    if (!(sum.by_stage || []).length) {
      const tr = el('tr'); const td = el('td', 'tel-sub', 'No stage metrics recorded yet.'); td.colSpan = 4; tr.append(td); stageRows.append(tr);
    } else {
      for (const s of sum.by_stage) {
        const tr = el('tr');
        const stTd = el('td');
        stTd.append(el('strong', 'tel-mono', s.stage));
        const bar = el('div', 'tel-bar'); const fill = el('i'); fill.style.width = Math.max(2, (100 * s.duration_s / maxD)) + '%'; bar.append(fill);
        stTd.append(bar);
        tr.append(stTd, el('td', null, String(s.count)), el('td', null, fmtDur(s.duration_s)), el('td', null, fmtUsd(s.cost_usd)));
        stageRows.append(tr);
      }
    }
    provRows.replaceChildren();
    if (!(sum.by_provider || []).length) {
      const tr = el('tr'); const td = el('td', 'tel-sub', 'No provider metrics recorded yet.'); td.colSpan = 4; tr.append(td); provRows.append(tr);
    } else {
      for (const p of sum.by_provider) {
        const tr = el('tr');
        const bits = [];
        if (p.input_tokens || p.output_tokens) bits.push(`${fmtNum(p.input_tokens)} in / ${fmtNum(p.output_tokens)} out tok`);
        if (p.characters) bits.push(`${fmtNum(p.characters)} chars`);
        if (p.images) bits.push(`${fmtNum(p.images)} imgs`);
        if (p.vm_seconds) bits.push(`${fmtDur(p.vm_seconds)} VM`);
        tr.append(
          el('td', 'tel-mono', p.model ? `${p.provider} (${p.model})` : p.provider),
          el('td', null, String(p.calls)),
          el('td', null, bits.join(' · ') || 'local compute'),
          el('td', null, fmtUsd(p.cost_usd))
        );
        provRows.append(tr);
      }
    }
  }

  function renderRuns(runs) {
    runsEl.replaceChildren();
    if (!runs.length) {
      runsEl.append(el('p', 'tel-sub', 'No tracked runs match this filter yet. Run make.py or make_short.py to record telemetry automatically.'));
      return;
    }
    for (const r of runs) {
      const det = el('details', 'tel-run');
      if (runs.indexOf(r) < 3) det.open = true;
      const sum = el('summary');
      const left = el('div');
      left.append(el('div', 'tel-run-title', r.title || r.slug));
      const sub = el('div', 'tel-run-meta');
      sub.append(el('span', 'tel-mono', r.slug), el('span', 'tel-badge', r.pipeline), el('span', 'tel-badge', r.host + (r.vm_machine_type ? ' · ' + r.vm_machine_type : '')));
      if (r.job_id) sub.append(el('span', 'tel-mono', 'job ' + r.job_id.slice(0, 8)));
      left.append(sub);
      const right = el('div', 'tel-run-meta');
      const stCls = r.status === 'completed' ? 'tel-badge tel-ok' : r.status === 'failed' ? 'tel-badge tel-bad' : 'tel-badge tel-warn';
      right.append(el('span', stCls, r.status), el('strong', null, fmtDur(r.total_duration_s)), el('strong', null, fmtUsd(r.total_cost_usd)));
      sum.append(left, right);

      const body = el('div', 'tel-run-body');
      const wrap = el('div', 'tel-table-wrap');
      const tbl = el('table', 'tel-table');
      tbl.innerHTML = '<thead><tr><th>Stage</th><th>Status</th><th>Provider / Model</th><th>Duration</th><th>Tokens / Chars / Imgs / VM</th><th>Est. Cost</th><th>Basis</th></tr></thead>';
      const tb = el('tbody');
      for (const s of (r.steps || [])) {
        const tr = el('tr');
        const usage = [];
        if (s.input_tokens || s.output_tokens) usage.push(`${fmtNum(s.input_tokens)} in / ${fmtNum(s.output_tokens)} out tok`);
        if (s.characters) usage.push(`${fmtNum(s.characters)} chars`);
        if (s.audio_seconds) usage.push(`${s.audio_seconds}s audio`);
        if (s.images_count) usage.push(`${s.images_count} img`);
        if (s.vm_seconds) usage.push(`${fmtDur(s.vm_seconds)} VM`);
        if (s.cache_hits) usage.push(`${s.cache_hits} cached`);
        const sCls = s.status === 'completed' ? 'tel-badge tel-ok' : s.status === 'failed' ? 'tel-badge tel-bad' : 'tel-badge tel-warn';
        const stCell = el('td'); stCell.append(el('span', sCls, s.status));
        tr.append(
          el('td', 'tel-mono', s.stage),
          stCell,
          el('td', 'tel-mono', s.model ? `${s.provider} · ${s.model}` : s.provider),
          el('td', null, fmtDur(s.duration_s)),
          el('td', null, usage.join(' · ') || '—'),
          el('td', null, fmtUsd(s.estimated_cost_usd)),
          el('td', 'tel-sub', s.cost_basis || '—')
        );
        tb.append(tr);
      }
      tbl.append(tb);
      wrap.append(tbl);
      body.append(wrap);
      det.append(sum, body);
      runsEl.append(det);
    }
  }

  async function load() {
    refreshBtn.disabled = true;
    statusEl.textContent = 'Refreshing telemetry…';
    try {
      const q = new URLSearchParams();
      if (pipeEl.value) q.set('pipeline', pipeEl.value);
      if (hostEl.value) q.set('host', hostEl.value);
      if (slugEl.value.trim()) q.set('slug', slugEl.value.trim());
      const [sr, rr] = await Promise.all([
        fetch('/api/telemetry/summary'),
        fetch('/api/telemetry/runs?' + q.toString()),
      ]);
      if (!sr.ok || !rr.ok) throw new Error(`HTTP ${sr.status}/${rr.status}`);
      const [sum, runsData] = await Promise.all([sr.json(), rr.json()]);
      renderKpis(sum);
      renderTables(sum);
      renderRuns(runsData.runs || []);
      statusEl.textContent = `Showing ${(runsData.runs || []).length} run(s) · Updated ${new Date().toLocaleTimeString()}`;
    } catch (err) {
      statusEl.textContent = 'Could not load telemetry (' + err.message + ').';
    } finally {
      refreshBtn.disabled = false;
    }
  }

  refreshBtn.addEventListener('click', load);
  pipeEl.addEventListener('change', load);
  hostEl.addEventListener('change', load);
  slugEl.addEventListener('keydown', e => { if (e.key === 'Enter') load(); });
  load();
})();
</script>"""


def render_telemetry_html(username: str | None = None) -> str:
    content = wrap_studio_page("telemetry", username, "Costs & Timing", _MAIN)
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<title>Costs &amp; Timing · TubeForge</title>'
        + _STYLE
        + "</head><body>"
        + content
        + _SCRIPT
        + "<script>"
        + STUDIO_STATIC_MENU_SCRIPT
        + "</script></body></html>"
    )


def register_telemetry_routes(app, runtime: Any) -> None:
    """Mount /telemetry page and read-only /api/telemetry/* endpoints."""
    repo = TelemetryRepository(runtime.database.session_factory)

    @app.get("/telemetry", response_class=HTMLResponse, include_in_schema=False)
    def telemetry_page(request: Request) -> HTMLResponse:
        username = getattr(request.state, "username", None)
        return HTMLResponse(render_telemetry_html(username))

    @app.get("/api/telemetry/summary", tags=["telemetry"])
    def telemetry_summary() -> dict[str, Any]:
        return repo.summary()

    @app.get("/api/telemetry/runs", tags=["telemetry"])
    def telemetry_runs(
        pipeline: str = Query(default="", max_length=40),
        host: str = Query(default="", max_length=40),
        slug: str = Query(default="", max_length=120),
        limit: int = Query(default=100, ge=1, le=500),
    ) -> dict[str, Any]:
        return {"runs": repo.list_runs(pipeline=pipeline, host=host, slug=slug, limit=limit)}

    @app.get("/api/telemetry/runs/{run_id}", tags=["telemetry"])
    def telemetry_run_detail(run_id: str) -> dict[str, Any]:
        item = repo.get_run(run_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Telemetry run not found.")
        return item
