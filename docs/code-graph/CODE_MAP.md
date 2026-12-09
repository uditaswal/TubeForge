# TubeForge code map (read this before opening source files)

Built **2026-12-09** from `feat/carousel-generator` commit `54846621` plus the carousel generator (`STAMP.json`: 469 files, 9,418 symbols, 25,507 links, structural only, no model calls). When a name here disagrees with the source, the source wins.
Rebuild after you add or move modules: `scripts/code_graph.sh build` (1–2 minutes, zero tokens), then update the date in `AGENTS.md`.

## How to use it without burning tokens

1. Find the area below, then open **only** the named file and read the needed line range (`rg -n "def name" file`).
2. For one symbol: `scripts/code_graph.sh explain "PipelineOrchestrator"` lists what it is and what it touches, with file and line.
3. For "how does A reach B": `scripts/code_graph.sh path "build_batch_request" "KahaniLocalProducer"`.
4. `query "plain words"` is keyword traversal and noisy; use it only to find candidate names, then `explain`.
5. Never sweep `data/`, `artifacts/`, `models/`, `.venv*/`, `AUTONOMOUS_PROGRESS.md_*` (see `AGENTS.md`, "Context hygiene").

The graph covers `src/tubeforge/` only: no tests (`tests/test_<module>.py` mirrors module names), no docs, no migrations, no
`reels/` TypeScript. UI pages are HTML strings inside `api/*_ui.py`, so their markup is not in the graph.

## Areas of `src/tubeforge/`

| Area | Files / lines | What it does | Start here |
|---|---|---|---|
| `pipeline/` | 71 / 12.3k | The job engine and everything a job does after the script: voice, timing, render hand-off, QA, publishing prep, delivery queue | `orchestrator.py` (state machine, one `_run_stage`), `registry.py` (which pipeline a request belongs to), `reference_short.py` (Story Shorts), `kahani_short.py` + `kahani_local.py` (Hindi Kahani), `delivery_queue.py` / `delivery_executor.py` (uploads) |
| `media/` | 9 / 1.2k | **Shared narrated-video stages** used by Story, Kahani, Docu: the one speech path (text prep, chunking, Speaker), Kokoro engine, word timing, mix, mastering, finish | `speech_text.py`, `speech.py`, `voice.py`, `word_timing.py`, `mix.py`, `mastering.py`, `finish.py`, `delivery.py` (reel preset: drone bed, closing boom), `watermark.py` (per-video watermark: fonts, drawing, safe-zone placement, ffmpeg overlay) |
| `carousel/` | small | Offline specs, slide layout, captions and manual posting bundles | `spec.py` (validation), `export.py` (bundle), `chromium.py` (PNG capture) |
| `rendering/` | 43 / 7.5k | Pictures: `shorts/` (Story look, HyperFrames), `kahani/` (React/SVG reel), `hyperframes_proto/` (CLI wrapper), retired 16:9 `preview.py` + `animated_*.py` | `shorts/story.py`, `kahani/hyperframes_renderer.py` (`build_project`), `loudness.py` |
| `providers/` | 43 / 6.3k | Adapters: `content/` (Codex, Claude host runner, prompts, craft checks), `voice/` (Kokoro, Piper, Google), `media/` (Pixabay, Wikimedia, local graphics), `publishing/` (YouTube, Instagram) | `content/factory.py` (`ScriptOwnerRouter`), `content/prompts.py`, `content/output.py`, `voice/factory.py` |
| `api/` | 34 / 6.7k | FastAPI app and every dashboard page/API | `app.py` (`create_app`, Studio), `batch*.py` (Batch plans, Day review), `runtime_settings.py` (Settings + `/api/pipelines`), `publishing_schedule.py`, `*_ui.py` (pages) |
| `db/` | 13 / 3.6k | SQLAlchemy models and repositories | `models.py` (tables), `repositories.py` (jobs, claims, leases), `batch_plans.py`, `script_routing.py` |
| `domain/` | 11 / 1.7k | Pydantic contracts and enums | `contracts.py` (`ContentRequest`, `ContentPackage`), `states.py` (`JobState`), `providers.py` (provider protocols) |
| `core/` | 9 / 2.0k | Config, runtime settings, logging, errors | `config.py`, `runtime_settings.py` (Settings definitions), `errors.py` |
| `clips/` | 87 / 38.4k | **Self-contained** clip engine (PeakCut). Imports nothing from the rest of TubeForge (`tests/test_clips_boundary.py`) | `engine.py`, `workflows/`, `media/`; reached only via `pipeline/clip_runs.py` |
| `live_clips/` | 11 / 2.5k | Live-stream recorder, chat signals, assembly | `recorder.py`, `sources.py`, `store.py` |
| `long_form/` | 12 / 1.1k | Long-form **script** preparation (grounding, admission, receipts). No rendering | `service.py`, `host.py`, `admission.py` |
| `docu/` | 9 / 1.0k | Docu renderer for long films (images, Ken Burns, captions). Command line only: `scripts/docu_make.py` | `run.py`, `timeline.py`, `render.py` |
| `scheduling/` | 5 / 0.4k | Batch scheduler tick and request building | `batch.py`, `batch_requests.py` (`build_batch_request`) |
| `workers/`, `publishing_worker/` | 4 + 3 | Worker loops: render worker and the publisher | `workers/service.py`, `publishing_worker/main.py` |
| `security/` | 8 / 0.6k | Auth, sessions, OAuth, encrypted account credentials | `auth.py`, `account_credentials.py` |
| `reference/`, `clipping/`, `music_library/` | small | Reference-video intake, source clipping, music catalog (tags, rights tiers) | `reference/service.py`, `music_library/` |
| top level | — | `host_claude_runner.py`, `host_codex_runner.py` (host sockets for the writers), `batch_plans.py` (batch YAML schema), `claude_budget.py` (spend cap), `tts_server.py`, `cli.py`, `main.py` | — |

## Which pipeline is which (one list: `pipeline/registry.py`, also `/settings` → "Video pipelines")

| Key | Selected by | Renderer | Status |
|---|---|---|---|
| `story` | prompt `m6-content-v8`, batch `profile: standard` | `rendering/shorts` | production |
| `kahani` | prompt `m6-content-kahani-v1`, batch `profile: kahani` | `rendering/kahani` | implemented (live preflight passes) |
| `docu` | command line | `docu/` | cli only |
| `long-form` | prompt `m6-content-long-v1` | none (script only) | frozen for rendering |
| `clips`, `live-clips` | `production_mode source_clip`; live recorder | `clips/` | implemented |
| `legacy-boxes` | prompts v1–v7 | `rendering/preview.py` | retired, kept (operator decision) |

**Duplication rule (voice too):** all narration goes through `media/speech.py`. A new look is a new renderer entry that reuses `media/`. Never copy voice, word timing, mixing, mastering,
mux or thumbnail code into a new module, script or `reels/` folder (`AGENTS.md`, "One production spine").

## Where do I find…

| Question | Look at |
|---|---|
| A job's life cycle, stage order, resume/cancel | `pipeline/orchestrator.py::_run_stage`, `domain/states.py`, `core/state_machine.py` |
| How a worker claims a job (leases, FIFO fence) | `db/repositories.py::claim_next`, `workers/service.py` |
| How a Batch plan becomes jobs | `batch_plans.py` → `db/batch_plans.py::produce` → `scheduling/batch_requests.py::build_batch_request` |
| Script writers, retries, the two-attempt allowance | `providers/content/` (`factory.py`, `host_runner.py`, `output.py`, `craft.py`), `db/script_routing.py` |
| Exact-script mode | `providers/content/exact_script.py`, `pipeline/exact_fit.py` |
| Audio delivery: reel preset, reference profile, how to verify | `.agents/skills/om-audio-delivery/SKILL.md`, `media/delivery.py`, `scripts/audio_profile.py`, `docs/reference-audio-analysis.md` |
| Watermark: Studio fields, fonts, colours, preview | `domain/watermark_choices.py`, `media/watermark.py`, `api/watermark_ui.py`, `docs/watermark.md` |
| Voice: text rules, chunking, speed, which engine | `media/speech_text.py` (clean, spoken form, chunks), `media/speech.py` (`Speaker`), `media/voice.py` (engine), `docs/speech-pipeline.md` |
| Loudness / mastering / music bed | `media/mastering.py`, `media/mix.py`, `rendering/shorts/audio.py` (Story master + SFX) |
| Word timing (Hindi / English) | `media/word_timing.py` (Hindi), `pipeline/alignment.py` (English Story) |
| Day review, approval identity | `api/batch_review_ui.py`, `db/batch_review.py`, `pipeline/publication.py` |
| Upload, scheduling, retries, reconciliation | `pipeline/delivery_queue.py`, `delivery_executor.py`, `publication_schedule.py`, `providers/publishing/` |
| An editable setting | `core/runtime_settings.py` (`Definition`), read with `runtime_settings.shared().value(key, default)`; page `api/runtime_settings.py` |
| Spend cap / Claude call budget | `claude_budget.py`, `host_claude_runner.py` |
| Dashboard styling | `assets/ui/tailwind.input.css` → `tubeforge.css` (`scripts/build_design_css.sh`), `api/design_system.py` |

## Hubs: edit with care (highest connection counts)

`ProviderValidationError` (189), `UnitIndex` (165, clips), `PipelineOrchestrator` (152), `create_app()` (140), `ContentRequest` (90),
`get_config()` (88, clips), `RetryableProviderError` (79), `Budget` (76, clips), `Base` (65, db). A change to `ContentRequest`,
`ContentPackage`, `JobState` or the error classes touches almost everything: grep callers and run the focused tests first.

## Biggest clusters (what the graph found)

Clips workflows (assembly, series, trailer, recap, topic: about 15 clusters, 38k lines, isolated by design) · orchestrator (147 symbols,
one class) · `db/repositories.py` (135) · writer prompts and host runner (153) · YouTube source/proxy utilities in `clips/` · live clips ·
delivery queue (small, tight: cohesion 0.17, the most self-contained non-clip unit) · Story `rendering/shorts/` (prepare, spoken, plates).
Low cohesion (about 0.03) on the largest clusters means they are catch-all groupings, not clean modules.

## Limits of this map

Structural (AST) only: dynamic imports, string-built SQL, HTML-in-Python and `getattr` dispatch are invisible; "INFERRED" links are
usage guesses. Names in `src/tubeforge/` that are not in the graph are newer than the stamp.
