# Clip upload handoff (PeakCut Phase 2)

Branch `feat/peakcut-uploads`, started from `66f3c0b`, not merged or pushed. Status: **IMPLEMENTED** and checked through a signed-in browser run up to a stored, playable, restart-surviving source and a created clip job. **NOT VERIFIED:** a rendered clip from an upload (see "Not done").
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

## Commits

| Commit | What |
|---|---|
| `df74b2e` | This contract and the list of shared files. |
| `00314a9` | Sessions, parts, finalization, cancellation, cleanup; stored-source resolver; API; Clips-page panel; six settings; migration `20261123_0037`; shared edits above. |
| `ab4a98b` | Plain wording for a dropped connection and short videos; API tests. |

## Validation

Focused tests only (no full suite, no heavy suites), all passing:
- `tests/test_clip_uploads.py` (9): marker URLs; type, size and owner checks; idempotent and validated parts; missing parts refused then resume from a fresh service object; a failed job creation keeps the source and finishing again creates one job; invalid and too-long media rejected and cleaned; cancel (and refusal once a job uses it); reclaim keeps a source a job uses and removes an unreferenced one; the engine resolver finds the stored file and rejects traversal and look-alike names.
- `tests/test_clip_uploads_api.py` (3): sign-in required, another user gets 404 on every route, resume after an interruption, three finishes give one job (`upload-<id>`), the job request carries the options and marker URL, a non-video is rejected with no job, cancel, the panel is on `/clips`, the six settings are listed.
- `tests/test_runtime_settings.py` and `tests/test_clips_boundary.py` (18 together): the settings store accepts the six new definitions, and `clips/` still imports nothing from the rest of TubeForge after the `upload_ingest.py` change.

**Browser run** (throwaway app and database, real 5.25 MB recording with audio, fake nothing on the upload path; script and log in `artifacts/review/clip-upload-20261123/`, git-ignored): the upload was cut after parts 0 and 1 of 6; the panel said to choose the same file again; after a page reload the same file resumed and only parts 2 to 5 were re-sent; three more finish calls returned the same job; after stopping and restarting the server the session was still `complete` and there was still exactly one job. In a fresh process the stored file is H.264/AAC 1280x720, 25 s, byte-identical to the original (sha256 matches); the inspect stage returned its metadata through `YtDlpSourceProvider.inspect`; the engine resolver returned the file for `upload://<id>.mp4`; `EngineClipRunner.request` produced `source_type="upload"` for the upload and left a YouTube link unchanged. Screenshots `1-interrupted.png`, `2-resuming.png`, `3-finished.png`, `4-clips-page.png`, `5-settings.png` were opened and checked (the panel uses the Clips page's own form styles; Settings shows the "Clip uploads" group).

## Not done / remaining integration

- **A rendered clip from an upload is not verified.** It needs Whisper on the host plus Claude clip-selection calls, which are paid; both were outside this task, and the worker was not run. Next, with the operator's go-ahead for the calls: upload a short recording on `/clips`, let the worker run, inspect the clip and run the project video QA. The engine's upload branch (`source_type="upload"`) was exercised here only through path resolution and request building, not a full analyze/render.
- Found while testing: the Clips page "Engine" strip showed "Claude runner is not reachable" in the throwaway app, as expected there; a real run needs the runner.
- Not run: the shared stack was not restarted and no migration was applied to the real database. Applying `20261123_0037` happens on the next `scripts/restart_stack.sh`; the web and worker containers must share the `data/clip-uploads` folder (they do through `./data`).
- Merge order: this branch adds migration `20261123_0037` (after `20261122_0036`); if the revisions branch adds a migration, one of them needs `down_revision` adjusted. The shared-file edits are listed above and are small insertions.
- Later revisions reuse the same stored source through the job's `source_url`; nothing here changes revision rendering, review, rights/disclosure, thumbnails or publishing, and a clip made from an upload still needs the clip review work (Phase 0A) before it can be published.
