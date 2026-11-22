# Clip upload handoff (PeakCut Phase 2)

Branch `feat/peakcut-uploads`, started from `66f3c0b`. Status: **IMPLEMENTED** where marked below; end-to-end clip rendering from an upload is **NOT VERIFIED** (see "Not done").
The primary agent owns revision rendering, clip review, rights/disclosure, final selection, thumbnails and publishing eligibility. Nothing here changes those.

## Contract

**Session API** (`api/clip_uploads.py`, all routes need a Studio sign-in; every row is bound to the signing-in user's id, and another user gets 404):

| Route | Behaviour |
|---|---|
| `POST /api/clip-uploads` `{filename, size_bytes, chunk_bytes?}` | Opens a session. Rejects an unsupported extension, a size over `clip_uploads.max_gb`, or too little free disk. Returns `id`, `chunk_bytes`, `total_chunks`, `expires_at`. |
| `PUT /api/clip-uploads/{id}/parts/{n}` raw body, optional `X-Chunk-Sha256` | Stores part `n` atomically (temp file, fsync, rename). Exact size is enforced (full chunks, shorter last). Same bytes again returns `duplicate`; different bytes for a stored part is 409. |
| `GET /api/clip-uploads/{id}` | State, received part numbers, bytes and progress: this is how an interrupted upload resumes. |
| `POST /api/clip-uploads/{id}/finish` `{clip_count, max_duration_seconds, captions_enabled, guidance}` | Verifies every part, assembles into staging, hashes, probes with ffprobe (needs a video stream and a duration within `clip_uploads.max_minutes`), moves atomically into the durable store and creates **one** clip job. Repeating it returns the same job. |
| `DELETE /api/clip-uploads/{id}` | Cancels an open upload and deletes its parts. A finished upload that a job uses is refused (409). |

**Storage.** Root `TUBEFORGE_CLIP_UPLOAD_ROOT` (default `<data>/clip-uploads`, not the swept temp folder): `incoming/<id>/` for parts, `sources/<id>.<ext>` for finished sources. Rows live in `clip_upload_sessions` and `clip_upload_parts` (migration `20261123_0037`, after `20261122_0036`).

**Job link.** The job's `source_url` is the marker `https://uploads.tubeforge.invalid/<id>` (the frozen `ContentRequest` contract needs an http(s) URL). `tubeforge/clipping/stored_upload.py` converts it to and from the engine's `upload://<id>.<ext>`; `clips/media/upload_ingest.py` resolves that to the stored file after any restart, so later revisions reuse it. The job id is `upload-<session id>`, which is what makes repeated finalization create exactly one job.

**Cleanup** (`ClipUploadService.reclaim`, run when a session is opened): expired open sessions lose their parts; stray incoming folders older than the session window go; a finished source whose job no longer exists is deleted after `clip_uploads.keep_days`. A source that a job references is never removed.

**Settings** (Settings page, group "Clip uploads"): `clip_uploads.max_gb`, `.max_minutes`, `.chunk_mb`, `.session_hours`, `.keep_days`, `.min_free_gb`. Read at the point of use, no restart.

## Shared files edited (please reserve; each is a small insertion)

| File | Edit |
|---|---|
| `api/app.py` | One import and one call, `register_clip_upload_routes(...)`, next to `register_clips_routes`. |
| `api/clips_ui.py` | Add the upload panel and its script to the Clips page. |
| `clipping/source.py` | `YtDlpSourceProvider.inspect` answers a marker URL with an ffprobe-based metadata dict instead of calling yt-dlp. |
| `pipeline/clip_runs.py` | `ClipRunner.request` turns the marker URL into `upload://...` with `source_type="upload"`. |
| `core/runtime_settings.py`, `api/runtime_settings.py`, `docs/settings.md` | The six definitions, one environment row, and the doc rows. |

No change to `db/models.py`, the orchestrator, `ContentRequest`, thumbnails, approval or publishing code.

## Not done / remaining integration

- **A rendered clip from an upload is not verified.** It needs Whisper on the host plus Claude clip-selection calls, which are paid; both were outside this task. Once the operator allows one call: upload a short recording from `/clips`, let the worker run, then check the clip.
- The engine's own upload branch (`source_type="upload"`) has only been exercised through its path resolution here, not a full analyze/render.
- Merge order: this branch adds migration `20261123_0037`; if the revisions branch adds a migration, one of them needs `down_revision` adjusted.
