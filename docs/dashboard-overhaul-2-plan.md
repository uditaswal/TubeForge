# Dashboard and video-quality overhaul (26 Dec 2026)

Branch `feat/vidiq-publishing`. Codex writes the code, Claude reviews, runs tests and looks at the pages.
Nothing is committed or pushed until the operator asks. No paid calls (voice, pictures, vidIQ).

## Track A: dashboard (one Codex coder, tasks in order)

| Task | What the operator sees | Accept when |
|---|---|---|
| A1 Videos | Every draft, upload and tracked production run has a Generations entry and a player; "Review video" on each card; the list reaches every video; stale "generating" counts gone | A file-based draft creates a Generations entry once; a backfill command covers existing ones; player streams the exact file |
| A2 Publishing + vidIQ | One "Publishing" page (old `/release` redirects); vidIQ switch, balance and briefs on Settings | One sidebar entry; approval still needs the password; vidIQ toggle works from Settings |
| A3 Costs & Timing | Date picker (Today, 7, 30 days, custom), videos made and cost per video beside totals, daily trend | Numbers match the database for the chosen range |
| A4 Media library | "Images" becomes "Media library": images and videos, type filter, category Mahabharat / Tech / Other; character design records that later image work must use | Filters work server-side; a saved character design reaches the writer brief and image prompts |
| A5 Layout and documents | Pages use the width at 100% zoom, sidebar fits, consistent headers and buttons; Copy and Download on every Markdown view | Screenshots at 390, 768, 1440 with no horizontal scroll |

## Track B: long-form teaching quality (second Codex coder)

Source: `~/.gemini/antigravity-cli/brain/9ef39842-a460-4cfd-8961-1044467f03a1/explanation-and-editing-overhaul-plan.md`.

| Task | Scope (section 5 of the source) | Accept when |
|---|---|---|
| B1 | Phase 1: fix `chat`, `array`, `curve`, `arch`; blackboard theme with stroke drawing; progress bar, right rail, dock | Unit tests; stills show no clipping or collisions |
| B2 | Phase 2: `sketch`, `evidence`, `scorecard`, `analogy`, `toy`, `trace`, `scale`, `formula`, `spectrum`, `chaos` | A free demo spec renders stills of every kind |
| B3 | Phase 3: pacing, text, concept-first and sentence-length checks for new projects; editorial docs | Tests reject a text-heavy draft; legacy projects unaffected |
| B4 (Claude) | Phase 4: rewrite one chapter of SD Ep 02 (DNS) and render a short silent local preview | Operator watches it before any paid voice or full render |

Choices made where the source asked: blackboard look plus the big-picture rail; pilot is a v2 of SD Ep 02
(comparable with the old one); 5 to 7 concepts per episode. Any of these can be changed.

## Review (Claude)

Read the diff, run focused tests, then the wider dashboard tests alone, restart the stack, take signed-in
screenshots, backfill Generations, update `HANDOFF.md`.

### A3 telemetry conventions

Costs & Timing filters telemetry by inclusive UTC dates: a run uses its recorded finish date, or its start date when unfinished. The chart counts completed telemetry runs with a recorded finish date; it is not a count of every item in Generations. Totals include all matching runs, while per-video averages use completed runs. The run list shows the newest 100 matches; summary figures cover all matches. A cost is recorded when a step has a cost basis or a nonzero estimate. Where any contributing cost is missing, the total or average is not recorded and any known subtotal is labelled separately. Custom ranges are limited to 3,661 days.
