# Live clipping handoff (PeakCut Phase 9 and 10)

- **Worktree:** `/home/uditaswal/docker/tubeforge/tubeforge-live-clipping`
- **Branch:** `feat/peakcut-live-clipping`, kept for operator review. Not merged, not pushed, no stack restart, no paid call, no account change, nothing published.
- **Base:** `6eb4b32` (the upload branch tip, so every upload commit is an ancestor and is integrated once). **Last code commit:** `163a469`; the commit that adds this document's final results follows it.
- **Live-only change set:** `git diff 6eb4b32..feat/peakcut-live-clipping` is 31 files, +3,739 / -2, listed below. Migration `20261124_0038` follows `20261123_0037`; `0039` stays free for the revisions work.
- **Status:** Milestones 1, 2 and 3 are **IMPLEMENTED** and checked with real FFmpeg and a signed-in browser, except for the items under "Not verified".

## What it does

A separate **recorder** process (own container) keeps a bounded rolling buffer of a live stream. The operator saves "the last N seconds" manually, or turns on automatic triggers for a creator. A saved moment becomes a stored source in the existing upload store and a normal clip job. **No AI selection call is made for it, and nothing is approved or published.**

## Interface contracts

**Processes.** `python -m tubeforge.live_clips.recorder` (compose service `recorder`, `restart_stack.sh` now includes it). Threads: recording supervision, capture assembly, creator monitor, trigger analysis. The recorder only stream-copies; the **web** process never touches media.

**Leases and fencing.** Each recording is owned through `(lease_owner, lease_fence)`; claiming bumps the fence, and every write by the recorder (segments, state, buffer deletes) carries it and does nothing if it no longer matches (`LiveStore.fenced`). Lease length is the Setting `live_clips.lease_seconds` (default 15). ffmpeg is started with `PR_SET_PDEATHSIG`, so a killed recorder never leaves a second writer. The heavy-work lease (`HeavyWorkLeaseRepository`) is taken **only** to join and re-encode a capture and to transcribe a batch; recording never takes it, so it continues while a render runs.

**Buffer.** `<TUBEFORGE_LIVE_ROOT, default data/live>/recordings/<id>/seg-NNNNNN.ts`, segments of `live_clips.segment_seconds`. Pruned by seconds (`buffer_minutes`) and bytes (`max_buffer_gb`); a segment overlapping a capture that is waiting, queued or being assembled is **pinned** and never pruned. A stopped recording's buffer is kept for `retention_minutes`.

**API** (all need a Studio sign-in; rows are bound to the signing-in user; another user gets 404):

| Route | Behaviour |
|---|---|
| `GET /api/live/status` | Recorder online/offline, recordings, captures, creators, limits. |
| `POST /api/live/recordings` `{source, title?}` | Start. A repeated start of the same source returns the same recording; over the limit is 409; low disk is 507. |
| `POST /api/live/recordings/{id}/stop` | Stop (saved moments are kept). |
| `POST /api/live/recordings/{id}/captures` `{seconds, request_id}` | "Save last N seconds". The same `request_id`, or a second request for the same moment, returns the first capture (`deduplicated`). |
| `GET` / `DELETE /api/live/captures/{id}` | Status; cancel a waiting or queued capture. |
| `GET/POST /api/live/creators`, `PUT/DELETE /api/live/creators/{id}` | Creator profiles: channel, name, optional account (an existing account group, label only), monitoring on/off, preferences incl. automatic triggers. Monitoring and every trigger are off until turned on. |

**Capture to clip job** (`live_clips/assembly.py`). The interval is joined from the covering segments and cut exactly (re-encoded), moved atomically to `<clip-upload-root>/sources/<capture id>.mp4`, recorded as a finished upload (`clip_upload_sessions`) and given `<id>.moment.json` (reason, trigger, source interval). The job id is `upload-<capture id>`, so repeating any step makes one job. `ClipRunner.analyze` sees the sidecar (`clipping.stored_upload.stored_moment`) and renders exactly that moment through the engine's own checkpoint, with no AI call.

**Providers** (`live_clips/sources.py`): `DirectUrlProvider` (public https), `YtDlpLiveProvider` for Twitch and Kick (offline = `SourceOffline`, other failures = `SourceError`, links never repeated in messages), `FixtureProvider` (controlled sources, only when `TUBEFORGE_LIVE_FIXTURES` is set). Links that expire are refreshed before they lapse.

**Monitoring states** (creator): off, offline, recording, reconnecting, delayed (monitoring behind, recorder not running, live but the recording limit is reached, or the recording lost its recorder), failed (with the reason, after `reconnect_attempts` in a row). A recording ends after `offline_stop_minutes` offline, saying so.

**Automatic triggers** (`live_clips/analysis.py`): loudness (sustained jump over the recent level), spoken phrases (transcribed in batches under the heavy lease and a per-hour budget), distinct-chatter spikes. Overlapping triggers are judged together and become one capture with all reasons; `auto_min_gap_seconds` and `auto_max_per_hour` hold the rest back (counted, not hidden). The recording view reports each trigger as on, delayed, or unavailable with the reason, plus lag and saved/merged/held-back counts.

**Settings** (group "Live clipping", 22 definitions, all read at the point of use): `buffer_minutes`, `max_buffer_gb`, `segment_seconds`, `max_capture_seconds` (never above `clips.max_clip_seconds`), `max_recordings`, `retention_minutes`, `min_free_gb`, `reconnect_attempts`, `lease_seconds`, `poll_seconds`, `offline_stop_minutes`, `auto_min_gap_seconds`, `auto_max_per_hour`, `moment_before_seconds`, `moment_after_seconds`, `loudness_hold_ms`, `analysis_backlog_seconds`, `analysis_budget_seconds`, `phrase_window_seconds`, `phrase_max_minutes_per_hour`, `chat_baseline_seconds`, `captions`. Environment (read once): `TUBEFORGE_LIVE_ROOT`, `TUBEFORGE_LIVE_TICK_SECONDS`.

## Files touched

**New (live only):** `src/tubeforge/live_clips/` (`store`, `recorder`, `assembly`, `sources`, `media`, `creators`, `analysis`, `limits`, `jobs`), `api/live_clips.py`, `api/live_clips_ui.py`, `db/live_clips.py`, migration `20261124_0038`, six test files plus `tests/live_media.py`.

**Shared files, small and identified** (please reserve; each is a registration, a setting or an adapter addition):

| File | Edit |
|---|---|
| `api/app.py` | Two lines: import and `register_live_routes(...)` after `register_clip_upload_routes`. |
| `api/clips_ui.py` | One import and `+ LIVE_CLIPS_SCRIPT` in `render_clips_html` (the panel is its own module). |
| `core/runtime_settings.py`, `api/runtime_settings.py`, `docs/settings.md` | The 22 definitions, two environment rows, doc rows. |
| `pipeline/clip_runs.py` | **Adapter addition:** `EngineClipRunner.analyze` uses a stored moment when its sidecar exists (`_saved_moment_analysis`, about 20 lines). |
| `clipping/stored_upload.py` | `stored_moment()` (reads the sidecar). |
| `pipeline/clip_uploads.py` | One line: reclaiming an upload also removes its moment sidecar. |
| `compose.yaml`, `scripts/restart_stack.sh` | The `recorder` service and its inclusion in the restart. |

No change to the orchestrator, `ContentRequest`, approvals, thumbnails, publishing, QA or normalization.

## Test results

Coverage by file (the result of the last full run is under "Final run" at the end): `test_live_store.py` (fencing, limits, owners, buffer and pins, idempotent and deduplicated captures, a capture spanning a gap, retention); `test_live_recorder.py` (**real ffmpeg**: exact capture across segment boundaries verified from the clip's own frames and audio, deduplication, bounded disk, a render holding the heavy lease while recording continues and segments stay pinned, crash recovery with a new fence, the recorded gap and a queued capture saved once, a moment spanning the outage); `test_live_api.py`; `test_live_monitor.py` (profiles, truthful states, no duplicate starts, back-off, claim exclusivity, the yt-dlp provider with fake executables); `test_live_monitor_stream.py` (**real ffmpeg**: offline, live, drop, reconnect, end, live again, opt-out; link expiry; a source that cannot be opened); `test_live_triggers.py` (detectors on synthetic audio and chat, the gate and merging, honest status, and a **real ffmpeg** run across a reconnect).

## Inspected artifacts and acceptance evidence

All in `artifacts/review/clip-live-20261124/` (git-ignored, local). Real recorder and web **processes**, a signed-in browser, a real SIGKILL.

- **M1 recovery and soak** (`m1-recovery-soak.log`, screenshots `1-` to `4-`): UI start, a 15-second moment saved with a UI double click made **one capture and one job**; the clip is exactly 15.00 s with flashes 0.1 s from where the stream says they are and picture and sound within 0.04 s. Buffer and disk stayed flat (about 60 s, 0.75 MB) over 150 s. After `SIGKILL` of the recorder: **0 ffmpeg left**, `recorder_alive=False` and the panel said "Not recording: waiting for the recorder" (no stale "Recording"), the restarted recorder resumed with the **22.9 s gap recorded**, the run ended with 0 orphan processes.
- **M2** (`m2-monitoring.log`, `m2-*.png` at 1440, 768 and 390): creator added through the page, monitoring on, offline, live, a 14 s stream that dropped while still live (1 reconnect, still one recording), recorder killed (badge and message), recorder back, offline-stop ("The stream ended (offline for 1 min)"), platform errors reaching "Failed: network is unreachable", monitoring off. No console errors, no sideways scroll.
- **M3** (`m3-automatic-moments.log`, `m3-auto-*.png`): a controlled timeline (loud burst, a spoken-marker tone, 0.1 s clicks, a stream that ends and reconnects) plus a chat log with one noisy chatter and one real crowd. Result: **3 captures** (burst + phrase; burst + phrase after the reconnect; chat spike). The clicks and the single chatter made none; later repeats were held back by the minimum gap (`held back 2`). The first clip is exactly 10.00 s with the burst and marker at 6.0 s and 9.0 s against the expected 5.94 and 8.94.
- **Through the real clip adapter and engine** (`capture-rendered-clip-contact-sheet.png`): with an AI transport that raises on any access, `EngineClipRunner.analyze` returned the saved moment (no AI call) and `render` produced a **1080x1920 H.264/AAC, 10.00 s** vertical clip in 32 s. Its frames were viewed. (Captions were off, so no transcription ran.)

## Not verified, and unresolved dependencies

- **Real Twitch and Kick.** `YtDlpLiveProvider` was tested only against fake yt-dlp executables; it has not been run against a real live channel, and `-c copy` into MPEG-TS has only been exercised on a synthetic H.264/AAC stream, not a real HLS source.
- **Real speech recognition.** Phrase detection was verified with `ToneTranscriber`, a controlled stand-in (a 2 kHz tone "says" the phrase); it is only offered next to fixture sources. `FasterWhisperTranscriber` (the real path) is untested, needs a model, and reports itself unavailable if `faster-whisper` is missing.
- **Real chat.** Chat readers for Twitch and Kick are **not built**; the panel says so ("chat is not available for twitch in this build"). Only a controlled chat log works.
- **Captions.** `live_clips.captions` defaults off; a captioned live clip needs the local Whisper run and was not exercised here.
- **Stack.** The `recorder` compose service is validated (`docker compose config`) but was never built or started; the migration was only run on throwaway databases (upgrade, downgrade and re-upgrade verified).
- **Trigger events not yet turned into a capture** are held in memory for up to `after + 2 x phrase window` seconds and are lost if the recorder restarts in that window.
- **SQLite contention.** One reconnect test failed once under load with "database is locked" in the analysis thread. The recorder's main loop now survives a failed tick and the test waits are looser, but a busy host can still delay a pass.
- **Publishing.** A saved moment is an ordinary clip job: it still needs the primary agent's clip review, rights/disclosure and publish gate before it can be published. Rights for a creator's stream are the operator's to establish.
- **Integration.** Reserve the shared lines above; if the revisions work adds a migration, it takes `0039` after `0038`.
- **Cleanup.** My scratch folders under `~/tmp` (`live-accept-*`, `live-cfg-test`, `live-boot`, `live-smoke*`, `adapter-check`, `ex-accept*`) can be deleted; a safety check blocked me from deleting globs.

## Final run

The last full run of all live tests together with `test_clip_uploads.py`, `test_runtime_settings.py` and `test_clips_boundary.py` (61 tests, 13 min 38 s, real FFmpeg): **60 passed, 1 failed**. The failure was an intermittent one in `test_live_recorder.py`: a second "save" request for the same moment, a few seconds late on a busy host, was treated as a new moment because its interval had drifted. That was a real weakness, now fixed in `store.py` (the same request again within 3 s is the same capture) with a new store test. After the fix I re-ran only the two affected files: `test_live_store.py` (7 passed) and `test_live_recorder.py` (3 passed, 2 min 50 s). **I did not repeat the whole 61-test run after that last change.** The clips package boundary test passed in the full run.
