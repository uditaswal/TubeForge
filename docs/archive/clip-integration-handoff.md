# Clip integration branch — handoff

Branch `feat/clip-integration`, worktree `/home/uditaswal/docker/tubeforge/tubeforge-integration`. **Not merged into `dev`/`main`, not pushed.** It replaces five Claude feature branches and their worktrees (deleted after this merge; their evidence folders were copied into `artifacts/review/` here, git-ignored).

## What is merged

| Source (deleted) | Final commit | Notes |
|---|---|---|
| `feat/clip-gameplay-framing` (base `8c4e93c`, the starting point) | `a4e2ab4` | gameplay/facecam layouts; handoff `docs/clip-gameplay-handoff.md` |
| `feat/clip-creator-presets` | `82f1eaa` | one import conflict in `clips_ui.py` (kept both); `docs/clip-presets-handoff.md` |
| `feat/peakcut-uploads` | `6eb4b32` | conflicts in `app.py` (route registration) and `pipeline/clip_runs.py` (request now takes the upload source *and* the caption template); `docs/clip-upload-handoff.md` |
| `feat/peakcut-live-clipping` | `d49f085` | clean; `docs/clip-live-handoff.md` |
| `feat/clip-bulk-export` (+ `fix/ui-polish`, its base) | `8faa308` / `a3a6b04` | conflicts in `docs/settings.md`, both `runtime_settings.py` files, `clips_ui.py` (export decorate hook placed into the refactored `clipCard`), `app.py`; `docs/clip-export-handoff.md` |
| `feat/peakcut-clip-revisions` (Codex, read-only) | `e37478a` | merged **into** this branch so the caption contract, the plan and the upload review are present; Codex's branch itself is untouched. One `docs/clips.md` conflict (kept both). |

Codex's worktrees and branches were not touched. The main checkout (`feat/long-form-reference-plan`) was not touched.

## Migration chain (single head `20261125_0041`) — corrected 26 November

An earlier version of this document said `0039`'s parent had been changed to `0038`. **That was reverted**: a database stamped `0039` under its original lineage (0036 → 0039) would then have skipped the upload and live tables. Now `0039` keeps its original parent (`0036`) and `0041` is an explicit two-parent merge (`0038` and `0040`) that also creates `live_triggers`, so each database receives exactly the revisions it lacks. `tests/test_migration_lineages.py` upgrades isolated databases stamped at 0036, 0037, 0038, 0039 and 0040 to the head with retained data, and checks idempotence, the `downgrade 0040` / re-upgrade path and the full unwind to 0036. A database built from the *earlier* version of this branch (0039 after 0038) exists only as throwaway test databases; rebuild those rather than stamping them.

## Work added on top of the merge

1. **Upload review blockers fixed** (`pipeline/clip_uploads.py`; `docs/archive/clip-upload-integration-review.md`): part publication is database-first (only the winner of the unique insert may put bytes at the final path; a crash between row and file is repaired by the retry; status reports only parts that are on disk; assembly independently verifies each part's size and hash and forgets a damaged part so it can be re-sent); finalization is fenced (the claim time is the token, compare-and-set claim, and every hold check, release, reject, completion and cleanup requires the token, so an expired owner cannot touch its successor); the 600 s lease is the Setting `clip_uploads.finalize_lease_seconds`; reclaim keeps a source while any retained or queued job names it (revision/child jobs). Tests: `tests/test_clip_upload_fencing.py` (8).
2. **Revising an uploaded recording** (`clips/revision_source.py`, narrow): a stored upload is restored from the upload store, never downloaded; a reclaimed upload fails with "upload it again". Tests: `tests/test_clip_revision_upload_source.py` (3). **Not exercised:** the full restart → analyze → render → public-editor edit → select → fresh review path on a real uploaded recording.
3. **Caption language / script (Phase 7 integration)**: `ClipEdit.caption_language` (`original|romanized|english`) and `caption_source_language` (Hindi/Arabic, English passes through), omitted from serialization when original so earlier edits keep their identity; `pipeline/clip_caption_plan.py` cuts saved words into bounded phrases on the output timeline (a cut starts a new phrase) and turns an accepted receipt into line-timed display words (long lines split into chunks, times proportional to length, never invented per-word); the worker (`pipeline/clip_revision_runs.py`) builds the receipt once in the analysis stage, **checkpoints it durably** and reuses it on resume, never touches the runner for original/English-passthrough, and refuses visibly (no retry) when the runner is missing or the allowance is exhausted; the renderer shows adapted captions line by line (`create_optimized_clip(caption_words=…)`, animation off); the editor has a language select, a spoken-language select and a plain note that a model adaptation uses one call, needs review and cannot be previewed; the API refuses an adaptation when the runner is not enabled. Tests: `tests/test_caption_language_integration.py` (8, fake model). Real render of English-passthrough phrase captions through the leased worker: QA PASS, frames inspected (`artifacts/review/clip-gameplay/…` not copied for this run; local `~/tmp/gp-e2e-caption`). **Not done / not verified:** no real Hindi or Arabic speech was available, so no real adaptation, no model call (none authorized), no fluent review, no font/RTL inspection (adapted text is Latin; original-script display is unchanged word captions), no signed-in screenshots of the new select, no deployment/capability proof against a restarted host runner.
4. **Live clipping completion** — see `docs/clip-live-completion-handoff.md`.

## Shared-file edits beyond the original branches

`clips/revision_source.py`, `pipeline/clip_revision_runs.py` and `domain/clip_edits.py` (primary-owned) were edited narrowly as described above; `core/runtime_settings.py` gained `clip_uploads.finalize_lease_seconds` and `live_clips.db_retry_seconds` (with `docs/settings.md` rows and point-of-use tests); `api/runtime_settings.py` lists two Twitch environment variables (values never shown).

## Test results

Affected suite run after the merge and the changes (27 files: migrations, presets, gameplay, captions, uploads, revisions, editor, clips API/boundary, exports, live API/store/triggers/durable/twitch/monitor/recorder, runtime settings): **255 passed, 2 failed** in 45 min under heavy concurrent load. Both failures are the real-time, real-FFmpeg live tests (`test_automatic_moments_across_a_reconnect_with_real_ffmpeg`, `test_controlled_stream_capture_is_exact_deduplicated_and_disk_is_bounded`). They pass alone; the reconnect one also exposed a genuine defect in my first version of the durable-trigger work (analysis re-fed segments it was holding for transcription), which is fixed, and after the fix `test_live_triggers.py` + `test_live_durable_triggers.py` (18) and `test_live_recorder.py` (3) pass alone. The whole 27-file suite was **not** re-run once after that last fix (45 minutes); the live files above were. Treat the remaining load-induced flakiness of the two real-time tests as unresolved.

## Still pending (not done in this branch)

See the pending list in `docs/peakcut-adoption-plan.md` ("Integration branch status"): real Twitch capture (needs a chat:read token), real captioned live moment through the worker, signed-in screenshots of the live panel changes, upload→edit acceptance on a real recording, presets on a real saved clip, gameplay on real gaming footage, combined Clips-page browser checks at three widths, real caption-language review, partial-download timing, source-call budget decision, early candidates, outcome metrics.
