# Claude: consolidate and finish the remaining PeakCut migration

Historical assignment, superseded by the operator’s later request for primary to consolidate and finish the repairs. Canonical branch/worktree: feat/peakcut-migration in /home/uditaswal/.codex/worktrees/peakcut-migration/Youtube_Video_Producer. The absorbed integration checkout is retired; do not recreate it. Current execution: docs/HANDOFF.md and docs/peakcut-adoption-plan.md.

Assigned 26 November 2026. The operator requests one complete assignment for all remaining work outside the primary agent's narrow caption-call recovery stream. This supersedes the earlier separate Claude assignments and ownership reservations. Implement features and finish the integrated workflow; do not stop at a plan, schemas or fixture-only success.

## One canonical branch and worktree

Continue **feat/clip-integration** in **/home/uditaswal/docker/tubeforge/tubeforge-integration**. Its observed head is **1c91518c6f99794f2cc0c2d7fbdd6d2e7fe82cc4**, and its working tree was clean when this assignment was written. Recheck both before editing. Do not recreate the old worktrees or split further tasks into more branches.

Consolidation already exists. Verify and preserve it rather than repeating merges. The following feature tips appear in its history:

| Work | Recorded tip |
|---|---|
| Publishing picker/title fixes | a3a6b04 |
| Durable uploads | 6eb4b32 |
| MP4 ZIP export | 8faa308 |
| Live capture/automatic moments | d49f085 |
| Creator presets/posting copy | 82f1eaa |
| Gameplay/facecam feature | a4e2ab4 |
| Primary foundations already incorporated | e37478a |
| Upload fencing/retention fixes | 5e8f71d |
| Uploaded-source revision restoration | 08e5173 |
| Caption editor/phrase-render integration | f899002 |
| Live completion/fixes | 4be0d45, c402f30, 6d7191f |

Read the individual handoffs and docs/clip-integration-handoff.md. Inventory any other Claude work since this migration began, including uncommitted changes and evidence outside the recorded paths. Incorporate only migration work. Preserve unrelated edits/staging, recoverable history and evidence; do not delete more worktrees/branches as housekeeping. The primary checkout and dev/main remain untouched.

The operator authorizes combining feature work **inside this integration branch**. That does not authorize merging to dev/main, pushing, publishing, spending on model calls or restarting the shared stack. Deliver one reviewable branch and one final handoff.

## Ownership: stop duplicate implementation

**Claude owns all remaining integration, product features, UI, worker/render wiring, migration compatibility and qualification below.** The primary agent owns only host-side caption-call durability/recovery, including the unresolved-call gap between a paid launch and the worker's receipt checkpoint.

Leave these primary-owned files alone until the primary hands back its patch: domain/clip_captions.py; host_claude_runner.py; providers/content/host_runner_protocol.py, clip_caption_runner.py, clip_caption_prompt.py, clip_runner.py; the new host receipt-store module when supplied; tests for that host protocol/receipt work. Keep using ClipCaptionTransport.transform(request) and its validated HostRunnerSuccess.package. Preserve the immutable revision ID so the eventual call identifier can be frozen with admission. Do not build a competing host cache or infer that worker checkpointing alone prevents a duplicate paid call after a crash. Integrate the exact released primary patch once, then qualify the combined path.

You own caption phrase planning/rendering and the editor integration already added in f899002. The primary will not duplicate those. Its three-section timing experiment is already present and reports 12–20 ms alignment; keep production time maps unless new evidence demonstrates a real fault. You may fix review/selection/publishing integration bugs, but preserve all existing checksum, rights, ownership, lease, cancellation and approval gates.

## Complete this backlog in order

### 1. Finish consolidation and repair migration compatibility

Confirm the feature inventory, merged ancestry, preserved artifacts and actual migration graph. Refresh the integration branch's stale HANDOFF/current ownership notes.

The current handoff says 0039.down_revision was changed from 0036 to 0038 to linearize the graph. This is not sufficient evidence of upgrade safety: a DB legitimately stamped 0039 under its original lineage may lack upload/live tables. Prove or repair upgrade compatibility instead of treating a fresh empty-DB upgrade as enough. Preserve historical revision meaning; use explicit merge/bridge revisions and a documented repair path as needed. Do not blindly stamp a DB or rewrite/delete its version history to make tests pass. Check that any proposed new revision identifier is free.

Test isolated databases representing baseline 0036, upload 0037, live 0038, original primary 0039, presets 0040 and the already-consolidated 0041 layout. Verify data and tables survive upgrades, the intended head is unambiguous, and supported downgrade/re-upgrade behavior is explicit. Do not run these repairs on shared dev/production data.

### 2. Finish uploaded-recording workflow and its integration fixes

Review the claimed fixes in 5e8f71d against docs/archive/clip-upload-integration-review.md. Prove conflicting concurrent chunks cannot replace acknowledged bytes, assembly verifies each part, expired finalizers are fenced, and retention protects every retained/queued consumer. Test crash/restart boundaries and missing/corrupt storage, including owner/CSRF checks through actual intake routes.

Run a real recording through upload interruption/resume → finalize once → restart web/worker → analyze/render → saved-word edit → select revision → fresh thumbnail/review. Use saved analysis or a clearly labelled fake selection transport for unapproved model calls. Prove uploaded revisions restore locally with zero network download and preserve original/sibling hashes. Fix failures in the integrated branch.

### 3. Complete presets, copy and selected-revision exports

Verify saved presets freeze their full effective inputs, including supported caption/layout choices now available in the integrated editor. One-run overrides, false/empty values, rename/archive and restart must not mutate queued jobs. Connect any missing supported defaults; do not expose ignored controls.

Exercise posting-copy templates/overrides on real saved clips through Publishing. Changing posting copy must make zero render/selection calls, preserve video/thumbnail bytes and retain immutable prepared draft metadata and all delivery gates.

Export two of three similarly titled clips, including a selected revision. The ZIP must contain exactly the requested hashes with safe distinct names, without a render. Make original-versus-current-revision choices clear; do not silently export the original when the creator chose a revision.

### 4. Finish gameplay and caption presentation

Complete the existing gameplay/facecam feature against real gaming footage where available: true camera, misleading HUD/scoreboard and no-camera cases; manual crop override; camera disappearance; readability of the action/captions; identity/restart/cancellation behavior. Controlled real-face composites are useful but must not be labelled real gaming acceptance. Preserve auto/center behavior and the local-only detector.

Finish f899002's caption presentation and controls, using the primary host backend. Translated phrases retain their original phrase interval. Do not manufacture internal timing by splitting translated text into chunks and allocating duration proportional to text length. Prefer wrapping/layout within the same interval, or derive smaller source phrases before translation; refuse unreadable text rather than inventing word timings. Preserve source words and escape display text through the subtitle path.

Prove original/English passthrough needs no model, exhausted/old runners fail truthfully for adaptations, and ready language revisions use explicit selection, regenerated thumbnails and new review. Prepare real Hindi/Arabic samples and fluent-review evidence when source material/call permission is available. Do not claim fixture replies prove meaning, pronunciation or names. Do not initiate a live call without stating provider, calls and cost and obtaining the operator's go-ahead.

### 5. Finish live capture, speech, chat and restart behavior

Complete docs/clip-live-completion-handoff.md's outstanding work. Keep durable trigger/post-roll state, capture/job idempotency, fencing, source-gap evidence and pinned segments across restarts and contention. Prove a final moment at stream end is not stranded.

Exercise actual installed local speech and a captioned saved live moment through the normal worker, with the model transport forbidden. Separate stream-capture availability from chat-reader credentials; report each dependency accurately. Verify advertised provider behavior against current official documentation. Real chat/provider checks requiring unavailable credentials remain BLOCKED with exact prerequisites; controlled logs are not a live connection. Never expose token values or alter accounts to obtain access.

Repair the two load-sensitive real-FFmpeg tests recorded in the integration handoff. Use reliable barriers, state/media observations and correct ownership/recovery; do not weaken assertions, add arbitrary long sleeps or delete tests to make them green. Coordinate heavy work through the existing shared lease; keep recordings on disk-backed storage while heavy encoding waits.

### 6. Make budgets and progress honest in the product

Finish Phase 0C's user-facing estimate/remaining-allowance presentation using the implemented early forecast and authoritative read-only runner inspection. Distinguish estimates, actual window calls, cached work, retries and optional language calls. Do not treat a local setting as remaining allowance or promise a reset time that the ledger does not support.

The 12-versus-20 daily clip-call decision is still pending. Keep the current cap and shared limits until the operator decides; do not reset usage. Implement and test the configurable paths with fake ledgers so that decision does not stop coding.

### 7. Implement progressive candidates and early playable previews (Phase 8)

This is a new feature, not a QA-only assignment. Checkpoint completed analysis windows and provisional candidates, then produce an early playable preview while later windows remain eligible for whole-source ranking. Preserve source/range stable identity independent of numbering. Record analysis coverage and label provisional results clearly. Partial or quota-denied analysis must not appear complete or publishable.

Resume must reuse completed window results and existing previews, without duplicate paid selection, previews or job admission. A later strong moment must still compete in the final rank. Use the ordinary worker/lease/cancellation and atomic artifact paths; never overwrite a reviewed final. Keep this opt-in/off until Phase 0C decision/deployment gates are resolved; implement/test it now with recorded/fake responses.

Provide deterministic same-source A/B evidence: time to first playable preview, total elapsed work, model-call count, final picks, source/timing accuracy and restart behavior. Inspect real cached media for preview correctness. No new live call is implied by this task.

### 8. Implement revision-to-outcome reporting (Phase 11)

Build the read-only report and join the exact selected revision, final video hash, thumbnail/review identity, platform/account and publication ID to observed metrics. Reuse existing observation/analytics integrations or supported operator imports. Missing metrics are unavailable; label fixtures/import origins. Keep original video/source identity distinct from the published clip.

Test joins for multiple revisions, stale selections, deleted/unavailable observations and separate accounts. No invented analytics, performance guarantees or automatic optimization. Real publication and provider metric availability remain external prerequisites: do not publish to create test data, change credentials/accounts or reopen frozen publishing work. Finish the report with available evidence and explicitly list blocked live acceptance.

### 9. Qualify the single integrated product and deliver review material

After coherent feature stages, run the affected suites and fix relevant failures. Run the final combined regression once after the final fixes, in the background if long-running. The earlier 255-pass/2-fail run plus isolated reruns is not a final green combined suite. Separate proven pre-existing environment failures from regressions, with actual baseline evidence.

Inspect the signed-in combined Clips workflow at 390, 768 and 1440 px: upload, presets, editor/gameplay/language, export and live panels together. Check keyboard access, truthful disabled/pending/failure/success states, silent refresh, open dialogs/unsaved inputs and playback surviving polling. Avoid broad redesign. Load the required design skill and reuse the navy system.

Close Phase 5 timing acceptance with playable A/B opening inspection and listening using the existing diagnostic and retained source; keep aligned production maps unchanged unless a real faulty mapping is demonstrated. Do not repeat completed experiments without a new concern.

For real videos: inspect contact sheets, opening/middle/closing frames, listen to complete test clips and run the clip QA profile. Preserve exact hashes and evidence paths. Do not approve rights for the supplied public source on the operator's behalf. A fixture approval never proves a production source is eligible for publishing.

Deliver docs/peakcut-consolidated-handoff.md with actual branch/worktree/base/head, all incorporated feature commits, remaining diff against dev, migration compatibility matrix, exact final test results, inspected artifact/screenshot paths and a requirement-by-requirement status matrix. Use only NOT STARTED, IMPLEMENTED, VERIFIED and BLOCKED; give each blocker its prerequisite. Separate code completion from real acceptance/deployment. Give the operator one branch and one review package. Do not push, merge to dev/main, restart the shared stack or delete evidence.

## Working rules

Read AGENTS.md and the linked plan/handoffs. Work one coherent stage at a time, but continue independent tasks when one needs external credentials, source material or approval. Ask only for genuinely missing external inputs, bundled clearly; do not repeatedly request the next task. Keep every run-stalling configurable limit in Settings with a point-of-use test, preserve locked safety contracts and all clip package boundaries. Keep generated/local artifacts ignored and detail in the handoff; HANDOFF stays under 60 lines. Do not touch unrelated frozen work.
