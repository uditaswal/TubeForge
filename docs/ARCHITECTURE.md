# TubeForge architecture

TubeForge runs the dashboard, durable queue and media processing on the host.
Writer runners return structured plans. A separate publisher worker handles
delivery after operator review and approval.

[Open the SVG diagram](images/architecture.svg) · [Set up the stack](SETUP.md)

```mermaid
flowchart TD
    Dashboard["Operator dashboard · FastAPI · 127.0.0.1:62065"]
    Queue["Durable job queue · SQLite"]
    Workers["Production workers"]
    Orchestrator["Pipeline orchestrator and registry"]
    Dashboard --> Queue --> Workers --> Orchestrator
    Scheduler["Series and batch scheduler"] --> Queue

    subgraph Narrated["Narrated video"]
        Writer["Codex or Claude host runner · strict JSON"]
        Render["Local render · Python, FFmpeg and Chromium scenes"]
        Writer -->|Validated script and scene plan| Render
        Speech["Kokoro local speech or Google Chirp 3 HD"] --> Render
    end

    subgraph Clips["Clips engine"]
        Source["Source video and transcript"]
        Selection["Claude selects candidate moments"]
        Cut["Local cut, face-aware reframe and captions"]
        Source --> Selection --> Cut
    end

    Orchestrator --> Writer
    Orchestrator --> Source
    Render --> QA["Quality gates"]
    Cut --> QA
    QA --> Package["Package · description, credits, tags, SRT, thumbnail, chapters"]
    QA --> Review["Operator review · Generations / Day review / Clips"]
    Package --> Review
    Review -->|Exact post approved| Delivery["Delivery queue → Publisher worker"]
    Delivery --> YouTube["Eligible private YouTube upload"]
```

This diagram shows the worker-managed Short and Clips paths. The long-form
script workflow has its own admission and review stages. Long-form rendering
uses separate recipes whose outputs can be imported into Generations.
Packaging and review can overlap. Generations can show a final and its QA
before a destination draft is prepared.
[Long-form scripts](operations/long-form-scripts.md) ·
[Long-form tech recipe](longform-tech.md) · [Import finished videos](importing-videos.md)

## Components

| Component | Responsibility |
| --- | --- |
| Operator dashboard | FastAPI serves Studio, Generations, batch review and publishing controls. Compose exposes it on host loopback at port 62065. [API](../src/tubeforge/api/app.py) · [Compose](../compose.yaml) |
| SQLite job queue and scheduler | Jobs retain state, events and artifact records in SQLite. The scheduler and batch workflows persist work for the production worker. [Database configuration](../config/production.yaml) · [Job repository](../src/tubeforge/db/repositories.py) · [Batch plans](batch-plans.md) |
| Production workers and orchestrator | Workers claim jobs and renew leases. The orchestrator runs stages, resumes eligible checkpoints and routes requests to the registered pipeline. [Worker service](../src/tubeforge/workers/service.py) · [Orchestrator](../src/tubeforge/pipeline/orchestrator.py) · [Registry](../src/tubeforge/pipeline/registry.py) |
| Script writer runners | The selected Codex or Claude host process receives a typed request over a local socket and returns a strict JSON script and scene plan for validation. [Script routing](script-routing.md) · [Writer output validation](../src/tubeforge/providers/content/output.py) |
| Narration and render | Kokoro supplies local voice. Google Chirp 3 HD supplies cloud narration for upload-bound work. Python, FFmpeg and, on supported rendering paths, Chromium compose scenes, align captions, mix sound and encode video locally. [Media stages](render-spine.md) · [Chirp connector](google-voice.md) · [Chromium rendering](tech-short.md) |
| Clips engine | A source-clip job transcribes source windows and asks Claude to select candidate moments. The isolated engine cuts, reframes and captions them locally. [Clips workflow](clips.md) · [Worker adapter](../src/tubeforge/pipeline/clip_runs.py) |
| QA gates | Renderers check their applicable media, timing and audio requirements. Reference Shorts and Clips bind QA to the rendered video’s checksum. [Orchestrator checks](../src/tubeforge/pipeline/orchestrator.py) · [Clip QA](clips.md#measured-clip-qa-profile) |
| Upload package | Publishing preparation and workflow-specific packagers collect the description, credits, tags, SRT captions, thumbnail and chapter timestamps where available. [Generations files](generation-details.md) · [Tech packaging outputs](longform-tech.md#recipe-run-from-the-worktree) |
| Operator review | Generations shows produced artifacts. Day review holds batch decisions and draft preparation. The Clips screen lets operators select individual candidates for an exact clip and rights review. [API workflow](operations/api-workflow.md) · [Day review storage](../src/tubeforge/db/batch_review.py) · [Clip rights](clips.md#clip-rights-review-on-the-migration-branch) |
| Approved delivery | The separate publisher worker claims eligible destination jobs. The YouTube path supports private delivery and has fake-service coverage. Instagram account connection exists and delivery remains disabled. [Publisher worker](../src/tubeforge/publishing_worker/main.py) · [Platform integrations](operations/platform-integrations.md) |

## Cloud (optional)

Long-form renders can run on a GCP VM managed by Terraform, and Veo clips are Vertex AI calls. See [deploy/gcp/ARCHITECTURE.md](../deploy/gcp/ARCHITECTURE.md).

## Safety contracts

- **Worker leases.** Claims expire unless renewed. The production worker uses
  a shared heavy-work lease for eligible jobs, and the publisher worker claims
  deliveries separately.
  [Production worker](../src/tubeforge/workers/service.py) · [Delivery leases](../src/tubeforge/pipeline/delivery_queue.py)
- **Ownership fencing.** State and artifact writes check current ownership and
  lease validity. The orchestrator checks ownership before checkpoint promotion
  and checks cancellation at promotion boundaries.
  [Repository writes](../src/tubeforge/db/repositories.py) · [Promotion checks](../src/tubeforge/pipeline/orchestrator.py)
- **Atomic artifact promotion.** The orchestrator writes checkpoints and
  publishing thumbnails to temporary files before replacing their final paths.
  [Artifact writes](../src/tubeforge/pipeline/orchestrator.py)
- **Approval before publish.** Review binds the exact artifact and applicable
  disclosure and rights evidence. Delivery uses a separately approved post
  and destination. Edits that change the reviewed identity need fresh approval.
  [Workflow gates](operations/api-workflow.md) · [Clip review](clips.md#clip-rights-review-on-the-migration-branch)

## Fast Context Map (for AI Agents & New Contributors)

- **Create / validate / QA videos without the dashboard:** [Video Creation Guide](VIDEO_CREATION_GUIDE.md) (`scripts/video_cli.py` or `python -m tubeforge.cli video ...`).
- **Source layout (`src/tubeforge/`):** `api/` (FastAPI dashboard + UI), `pipeline/` (orchestrator, `registry.py`, exact-fit, batch/series), `media/` (shared voice, Whisper word timing, mix, two-pass mastering, finish), `rendering/` (`shorts/`, `kahani/`, `illustrated/`), `providers/` (`content/`, `voice/google_tts.py`, `media/`), `clips/` (isolated package-boundary engine), `workers/` & `publishing_worker/` & `scheduling/` (background daemons), `reference/` (`manual_import.py`).
- **Large files (>50 KB — search with line ranges rather than full reads):** `src/tubeforge/api/app.py`, `src/tubeforge/pipeline/orchestrator.py`, `src/tubeforge/db/repositories.py`.
- **Runtime `data/` layout (gitignored):** `data/tubeforge.db` (SQLite), `data/backups/` (DB backups; tidy loose `.db.bak-*` with `scripts/cleanup_backups.py`), `data/artifacts/<job_id>/` (dashboard bundles), `data/series/<name>/epNN/` (CLI series episodes), `data/series/<name>/characters/` (canonical character reference sheets), `data/music/` (licensed + intake audio), `data/logs/` (rotating JSON logs).
- **Historical docs:** Closed phase plans, preflights, and old handoffs live in `docs/archive/` so `docs/` stays focused on live guides.
