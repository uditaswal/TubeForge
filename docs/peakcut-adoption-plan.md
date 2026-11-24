# PeakCut adoption for TubeForge Clips

23 November 2026. The migration goal is active. The operator approved the bounded in-app editor on 23 November 2026 (“lets do it”). Shared publishing and QA prerequisites precede editor acceptance. Implementation work remains **IMPLEMENTED** in part and unverified. Branch `feat/peakcut-clip-revisions` is held for review.

## Parallel work ownership and integration queue

Updated 24 November 2026. Every branch is held for operator review before integration. An assigned worktree path is a reservation until the worktree actually exists.

| Owner and scope | Branch / base | Worktree | State and integration notes |
|---|---|---|---|
| Primary agent — rights review, QA, publishing gate and bounded editor | feat/peakcut-clip-revisions; current implementation tracked by this branch | /home/uditaswal/.codex/worktrees/peakcut-migration/Youtube_Video_Producer | IMPLEMENTED in part. Measured QA and AAC headroom are implemented; real worker acceptance is pending. Owns revision selection, disclosure and publishing approval. |
| Claude — Publishing picker and clip-title fixes | fix/ui-polish, a3a6b04 | /home/uditaswal/docker/tubeforge/tubeforge-ui | IMPLEMENTED; integration review pending. Two app.py fixes. |
| Claude — durable local uploads | feat/peakcut-uploads, 6eb4b32 | /home/uditaswal/docker/tubeforge/tubeforge-uploads | IMPLEMENTED per branch handoff; integration review pending. Owns upload source storage/resolution. Handoff is docs/clip-upload-handoff.md on that branch. |
| Claude — selected MP4 ZIP export | feat/clip-bulk-export, 8faa308 | /home/uditaswal/docker/tubeforge/tubeforge-export | IMPLEMENTED per branch handoff; integration review pending. Based on fix/ui-polish. Handoff is docs/clip-export-handoff.md on that branch. |
| Claude — live capture and automatic live moments | feat/peakcut-live-clipping, start from upload commit 6eb4b32 | /home/uditaswal/docker/tubeforge/tubeforge-live-clipping (reserved) | NOT STARTED; assigned by the operator on 24 November. Build manual recording/capture first, then creator monitoring and deterministic signals. New live modules and migration 0038 are reserved to this branch. |

The primary agent reserves migration 0039 for editor revisions if needed. Confirm identifiers against actual migration heads before adding them. The live branch depends on the upload branch. Review uploads before integrating live changes, and compare live-only changes against 6eb4b32 to avoid replaying upload commits. Bulk export inherits the UI fixes; integrate those once. Primary-agent review controls and export/upload panels all touch clips_ui.py, so combine their small insertion points manually and rerun polling, selection, open-form and mobile checks together.

Claude’s live work owns new live_clips modules, its API/UI, recorder process, recording leases, live tables, signal detection and dedicated tests. The primary agent owns clip review, QA, publishing, immutable revisions and selection. Shared registration, Settings definitions and adapter additions must stay small and be called out in the live handoff. Live captures enter the normal job/review workflow with no implicit approval. Paid model calls, account changes, live publication and shared-stack restarts require their existing separate authorization.

Deliver docs/clip-live-handoff.md on the live branch with its actual worktree path, base and final commits, file ownership, interface contracts, validation, artifacts and unresolved issues. The primary agent will update this queue from evidence after inspecting that branch.

## Decisions and prerequisites

Operator decision recorded on 23 November 2026: build the bounded in-app editor with trim, hook, caption/template and framing controls. Keep its prerequisite review, rights, thumbnail and QA gates. The operator requested an independent Claude work package in a separate worktree. The migration branch remains held for operator review before integration.

Clip publishing is **NOT STARTED** as an end-to-end workflow. The current YouTube gate requires exactly one active batch topic, a current Day-review approval and a matching disclosure record. Clip jobs do not meet that contract. Creating a child job or approving a clip on the Clips page does not establish publication eligibility. See [the gate](../src/tubeforge/pipeline/youtube_review.py).

The upload helpers in [upload_ingest.py](../src/tubeforge/clips/media/upload_ingest.py) are stubs. Durable upload storage and resolution need implementation.

The documented direct-engine sample does not verify the Docker worker and signed-in Clips workflow. The QA script has a reference-Short duration contract and needs an explicit clip profile. The current renderer includes `loudnorm=I=-14:TP=-1.5:LRA=11`. Actual clip loudness still needs measurement, including regression against the earlier under-target sample. These prerequisites precede editor acceptance.

## Execution sequence

One phase at a time. Substeps 0A–0C form the shared foundation phase, with real acceptance after its QA and review components are integrated. Record tests, artifacts, inspection, blocker and next action before advancing. All phases below are **NOT STARTED** unless the audit explicitly identifies partial code.

| Phase and outcome | Required implementation and boundaries | Acceptance and evidence |
|---|---|---|
| **0A · Review a clip for delivery — IMPLEMENTED in part** | Define a clip review identity containing stable clip id, selected video hash, thumbnail hash, QA result and rights/disclosure evidence. Record operator ownership or permission, source attribution and platform disclosure decision. Reuse checksum-bound approval storage. Extend the publish gate with a verified clip-review path while retaining existing Day-review checks. Record an explicit selection of the reviewed video and thumbnail for the job’s publishing final. | Authenticated API/UI tests cover an eligible clip, missing rights, stale approval, altered video, altered thumbnail, failed QA and a generated Short. Register the selected final and prepare a private draft using the reviewed identities. Draft preparation passes only with the current approval. Retain artifacts, review record and draft evidence. Real upload needs its own explicit authorization. |
| **0B · Verify the existing clip workflow and QA — IMPLEMENTED in part** | Run a three-clip source through the signed-in page and Docker worker. Add a clip QA profile with duration from the configured clip bounds, 1080×1920 output, decode/sync checks and audio targets of −15 to −13 LUFS and true peak ≤ −1.5 dBTP. Reuse and verify existing normalization. Record source word timings, chosen ranges, hashes and stage timings. | Inspect all three real MP4s with sound, contact sheets, ffprobe and the clip QA profile. Measure the earlier under-target case where available. Retain QA reports and signed-in screenshots. A real selection call requires authorization and must use the existing ledger. |
| **0C · Establish the long-source call budget** | Measure admission and expected calls before a long source starts. Decide the daily clip allowance with the operator and expose the existing setting and remaining budget accurately. Consider window batching before proposing an increased allowance. | Replay the 175-minute workload with recorded or fake runner responses first. Prove exhaustion reports a clear outcome and does not silently imply complete ranking. Record the operator’s allowance decision and ledger evidence before a live repeat. This precedes progressive analysis in Phase 8. |
| **1 · Revise one clip** | After the editor decision, implement trim, hook, captions, template and framing controls. Stable clip identity derives from canonical source identity and ordered candidate ranges at source time. Names such as clip_001 remain presentation labels. Persist legacy identity on first adoption and retain it across edits. Keep render revisions immutable and store a named revision artifact. Editing must leave final.mp4 intact. Add an explicit selection step that registers the chosen revision as the publishing final, regenerates its thumbnail and obtains approval for the new video/thumbnail pair. | Start from the verified three-clip baseline. Edit clip two and also test clip one. Sibling hashes stay identical, selection-call delta is zero, restart/retry produces one revision, and stale selection/approval fails. Verify the chosen opening word’s source timestamp maps to output zero within one output frame (33.3 ms at 30 fps), corroborated by frame and audio inspection. Retain original/revision videos, word timing map, hashes, QA, thumbnail and signed-in approval evidence. |
| **2 · Upload a recording durably** | Build owner-bound chunk sessions, size checks, atomic finalization, persistent storage references, validated media probing, retention and cleanup. Implement the stubbed storage/materialization functions and worker path resolution. Keep restart recovery and repeat-finalization idempotent. | Interrupt and resume upload, repeat a chunk and finalization, restart web and worker, then render and revise the uploaded source. One job and durable source survive. Reject cross-owner access, missing parts and invalid media. Keep source/reference evidence and real clip QA. |
| **3 · Prepare copy and export** | Edit posting copy independently of burned-in text. Export selected finished revisions in a ZIP with safe unique names. Prepare drafts only through Phase 0A’s selected and approved clip path. Snapshot approved metadata so edits cannot silently change a reviewed draft. | Select two of three similarly titled clips. Verify exact hashes in the ZIP, zero renders for a post-title change and immutable reviewed draft copy. Test draft eligibility and stale-thumbnail rejection through the publish gate. |
| **4 · Save creator presets** | Persist clip, language and layout choices. Snapshot resolved values in each job and allow one-job overrides. | Run two jobs, override one and edit the preset. Stored job settings remain reproducible after restart. Retain request snapshots and signed-in screenshots. |
| **5 · Verify partial-download timing** | Experiment with waveform matching and confidence checks for shifted sections. Ambiguous music and silence retain the existing map with a recorded reason. | Known shifted and aligned fixtures, silence and repeated music show offset recovery within one frame and no false correction. Inspect real A/B openings. |
| **6 · Improve gameplay framing** | Extend existing reaction framing with gameplay composition, local webcam-border checks and a manual override. Use explicit game hints for selection. | Inspect a webcam, misleading scoreboard and no-webcam source. Retain playable clips and contact sheets showing readable gameplay and correct framing. |
| **7 · Choose caption language/script** | Preserve original words. Add supported romanization and optional English translation. Define a new bounded typed runner request and validated response. Update dispatch, spend labels/ledger and call allowance behavior, deploy matching host resources and restart the runner. Translated phrases use line timing. | Contract and ledger tests cover accepted/rejected translation, exhausted allowance and an older runner. Verify runner capability after restart. Fluent review checks names, meaning and timing on real samples. Model calls need explicit authorization. |
| **8 · Show early candidates** | After Phase 0C, checkpoint provisional candidates and render early previews while retaining final whole-source ranking and stable identities. Validate source-transcript coverage and selected-span timing. | Same-source A/B evidence includes first-playable time, total time, calls, final picks and caption accuracy. Restart adds no duplicate preview. A strong later moment remains eligible. |
| **9 · Save the last live moment** | Run capture in a dedicated recorder process/container on the project’s disk-backed data volume, with TMPDIR on that volume. Capture uses its own bounded recording lease and segment budget. Encoding/export uses the existing shared heavy-work lease, with source segments pinned while queued. Never buffer recordings in the host’s 1.9 GB /tmp. | A controlled stream crosses segment boundaries, fills the bounded buffer and reconnects after recorder restart. Save last 30 seconds produces one synchronized clip while another heavy render runs. Verify disk budget, pinned-segment retention and recovery. |
| **10 · Detect live moments** | Extend the verified recorder with opt-in watching, spoken triggers and distinct-chatter spikes. Persist capture deduplication and apply recording/call budgets. | Controlled triggers, noisy single chatter, genuine crowd spike and reconnect match the expected timeline. Retain decision logs and inspected clips. |
| **11 · Connect decisions to outcomes** | After Phase 0A and a separately authorized live delivery, join the exact selected revision and publication identity to observed metrics. Begin with a read-only report. | Real metric evidence traces to the approved video, thumbnail and source moment. Missing data is unavailable. Actual publication and metric availability are external prerequisites, with no fabricated substitutes. |

## Revision bounds and scheduling contract

Propose 3–180 seconds as editable defaults, with both values exposed in Settings and validated at submission and worker execution against the resolved source availability. Retained multi-range cuts must remain explicit. Reject NaN, infinite, reversed, unavailable and over-limit ranges before rendering.

Propose one queued/running revision per stable clip and one render start per clip per 60 seconds. Expose the cooldown in Settings. Enforce admission atomically in the database, coalesce repeat submissions by canonical edit identity, and report the pending job or retry-after time. Persist the expected base revision and reject stale writes. Worker retries reuse their admitted revision and normal leases. Record audit events for submit, failure, cancellation, selection and approval.

## Code review against df0dfa6

The internal revision renderer isolates files and checkpoints using a hash and can reuse saved analysis. Its tests establish fake-media resume and original-file preservation. This is partial **IMPLEMENTED** work, with no signed-in or publishing acceptance.

The review found these unresolved requirements in that commit.

- It accepts a caller-supplied clip identity. It does not derive or persist stable source/range identity.
- It checks only that identity and base checksum are nonempty. Exact base validation, source bounds, duration limits, throttle and concurrent admission are absent.
- Isolated work folders protect original outputs, but there is no durable named revision artifact, selected-final transaction, thumbnail regeneration or video/thumbnail approval.
- It uses supplied analysis without selection calls, but source retention/restoration and source-map bounds need real-artifact validation.
- The adapter exposes a rendering operation. Durable submission, operator controls, audit trail and publish-gate eligibility are absent.
- No clip QA profile or full Docker/signed-in acceptance was added. The original tests do not prove any of those requirements.

The uncommitted job-routing prototype was withdrawn during this review because it still used positional names and would promote the revised result through the ordinary final path without the required explicit selection. The committed internal renderer remains for review. Editor scope is approved. The prerequisite gates still precede editor acceptance.

Next action is Phase 0A design and acceptance. Claude’s independent work package is durable local uploads on feat/peakcut-uploads. The primary branch owns clip review, publishing, QA integration and revisions. Keep the package boundary test in every changed engine validation set. Reconcile this branch with current dev before implementation, including current thumbnail and disclosure behavior.

## Review correction validation

The retained clip package boundary passed 5 tests after the prototype routing was withdrawn. The earlier background regression finished with 34 passing tests, but it exercised the withdrawn prototype and supplies no acceptance evidence for future routing. Documentation links, the 48-line lean handoff and whitespace were checked. The operator subsequently approved the bounded editor after the effort comparison.

## Shared publishing prerequisite checkpoint — 23 November

The branch now includes current dev via reconciliation commit b1e0bff. The handoff conflict was resolved against dev’s lean layout with one adoption item.

The legacy clip publication package now uses one builder at preparation and approval recheck. Its source/candidate provenance and existing package shape are preserved. Focused tests verify matching identities and invalidation after video, thumbnail or candidate changes. The source-clip pipeline test records the exact approval and reaches publication_ready with fake media. Validation passed 1 targeted pipeline test and 9 identity, thumbnail and lifecycle checks. This is internal regression evidence. It does not establish account-backed clip draft eligibility or real-artifact acceptance.

Next Phase 0A work must bind the selected video and the JPEG actually shown by the Publishing UI, rights/attribution/disclosure evidence and versioned clip QA. Reuse immutable approvals, restrict approval writes to the authenticated evidence-validating endpoint, and revalidate at draft creation and submission. The manual draft path currently trusts a thumbnail sidecar and should use the existing byte-checking staging helper. Distinguish the Publishing JPEG from the legacy pipeline PNG. The asset registry deduplicates by video hash across jobs, so carry the selected job/review explicitly to prevent identical bytes from selecting another job’s rights record.

### Shared thumbnail staging checkpoint

The account-backed draft path now shares the byte-verifying thumbnail staging method with Day-review crossposting. It validates the source hash, confines the source to the artifact root, rejects symlinks and checks any existing staged copy before reuse. This closes the sidecar-only trust gap identified in the review. It does not provide clip rights/disclosure approval.

Validation passed 7 asset, crosspost and manual-draft regressions plus 2 signed-in thumbnail tests. The signed-in negative case changes the JPEG after review and verifies that draft creation fails without staging those bytes. Next action remains the clip-specific exact-pair review and disclosure gate, including explicit source-job binding when identical video bytes appear in multiple jobs.

### Clip review resolver checkpoint

The account-backed disclosure resolver dispatches source-clip jobs to a dedicated checksum-bound review gate. Its evidence contract binds job id, current final, Publishing JPEG, versioned source-clip-v1 quality report, ownership/licence evidence, attribution and an explicit platform disclosure answer. A clip_review approval must match the evidence record and have an actor. The generic approval endpoint rejects this gate. Draft creation and submission require the thumbnail selected for delivery to match the reviewed JPEG.

The canonical asset registry now rejects an identical video registered to a different job, including a concurrent registration collision. This prevents deduplication from selecting another job’s rights review. It is a deliberate restriction until explicit selected-job identities are carried independently of the canonical asset row.

This is partial IMPLEMENTED backend work. The authenticated review action, durable evidence writer, review UI, source/range stable identity, real clip QA integration and full draft/submit acceptance are pending. Existing placeholder quality reports cannot establish eligibility under this gate.

### Signed-in rights review checkpoint

The Clips page now offers the explicit rights/disclosure review on stable final jobs. The operator previews current evidence, then approves that exact identity. The server derives the actor from the session, rechecks the video/JPEG/QA/rights inputs under a job lock, writes a content-addressed evidence record and commits its active selection and immutable approval in one transaction. A changed selection adds an audit event. Repeat approvals reuse the same evidence. The open form survives background polling.

Chromium exercised the workflow at 1440, 820 and 390 px, including declaration preservation across a polling interval, loaded thumbnail, approval response, no horizontal overflow and no JavaScript exceptions. The three screenshots in artifacts/review/clip-rights-browser were inspected. This uses generated fixture media and a fixture QA report. It is workflow evidence, with real source-video QA and delivery acceptance still pending. The visual review found and corrected broken fixture thumbnail loading and inline label collisions.

The service/session-actor tests passed 2 checks, and the existing immutable approval repository passed 4 checks. The source-clip evidence gate passed 7 checks after refactoring its shared inputs. A combined larger run ended with exit 143 before a summary and is excluded from acceptance. Clips API compatibility checks were restarted as a durable background job after the separate foreground run also ended with exit 143.

Next is integration of real clip QA and full draft/submit acceptance through this review, then stable source/range identity and immutable editor revisions. The legacy direct publishing path still needs the clip review contract enforced before any delivery acceptance.

### Review-screen validation completed

The background Clips API run finished with 11 passed (api.exit is 0, api-tests.log under artifacts/review/clip-rights-browser). The updated Chromium run passed at 390, 768 and 1440 px and all screenshots were inspected. Atomic rollback injection passed 1 targeted test. Existing approval repository compatibility passed 4 tests. The 2 new service/session-actor checks and 7 evidence-gate checks passed separately. This closes the pending review-screen checkpoint with fixture evidence. Real clip QA and complete draft/delivery acceptance remain pending.

### Both publishing paths use the clip review contract

The legacy publisher now checks the current clip rights record, selected video and Publishing JPEG before any provider interaction. Its publication package uses that JPEG when selected and fingerprints the rights record, so a disclosure change invalidates publication approval. When package inputs change while waiting for approval, the worker saves the new package before waiting. The legacy upload request now carries the explicit synthetic-media answer; requests that omit it retain their prior serialized form.

Unmocked account draft/submit tests exposed an ordering bug in thumbnail validation: destination metadata was read after its first use. That is fixed. Fixture tests now exercise successful queueing and rejection after a thumbnail changes, using the actual clip disclosure resolver.

Validation passed 24 package/disclosure/adapter/lifecycle tests, 2 fake legacy-delivery cases for both disclosure answers, 2 actual account draft/submit gate cases and the earlier legacy rejection check. These are offline fixture tests. The foundation is IMPLEMENTED with real clip QA, worker-path media inspection and end-to-end acceptance pending. Next action is the versioned clip QA profile and worker integration.

### Measured QA and AAC headroom checkpoint — 24 November

The worker and QA command share source-clip-v1 checks for encoded media, replacing weak cached reports and binding the result to the file and current QA inputs. Minimum duration, timeout and stream-timing tolerance are editable through Settings. Worker cancellation/lease guards are polled throughout the expensive stages. The command supports --profile=clip and automatic clip-manifest detection.

Validation includes 28 quality/effects/boundary checks, 16 quality/Settings checks, 11 quality/source-workflow checks at their respective checkpoints and the signed-in Settings browser test at 390/768/1440. These groups overlap. All three Settings screenshots were inspected, and a saved timeout override reached the QA inputs. The locally built wheel was installed into an isolated artifact folder. All 36 skill resources and QA/normalization modules hash-match source; its installed QA command passed on a four-second calibration artifact.

Read-only measurements of existing job eeb8cb2cbbf4439893b19ca41b3d9450 found clip_001 at −13.09 LUFS / −1.47 dBTP (true-peak failure) and clip_002 at −14.44 LUFS / −2.77 dBTP (technical pass). A new audio-normalized copy of clip_001 measured −14.73 LUFS / −2.46 dBTP and passed the profile. All 637 decoded video-frame hashes match the original. Evidence is under artifacts/review/clip-qa, including existing-clip-reports.json, repaired-existing-clip-001.json and contact sheets. Original job artifacts were read only. The contact sheet also shows source membership overlays and crowded caption areas. Creative acceptance remains pending.

The operator approved up to four Claude selection calls with a $6 total cap ($1.50 per call) for the supplied source https://www.youtube.com/live/8PM0veeBXEM. Metadata inspection found is_live=true and no finished duration. No selection calls have been used. Await a finished recording or the operator’s choice to wait for that stream to finish before the three-clip Docker acceptance. Existing shared allowances stay in force. Next code task is stable source/range identity required by review and revisions.

### Acceptance source selected

The operator replaced the active stream with https://www.youtube.com/live/ZIPCptw_Otg. Direct metadata reports EARLY STREAM!, uploader IShowSpeed, duration 15,826 seconds and is_live=false (was_live). The four-call/$6 approval remains the acceptance-run budget, with zero selection calls used so far. Source metadata is saved under artifacts/review/clip-acceptance/source-metadata.json. Next is the isolated signed-in Docker worker run.

### Worker acceptance recovery — 24 November

The signed-in Clips form created job 23b02217b78941c493cfe8ee6b2babff for three captioned clips, at most 60 seconds each, from the first 30 minutes. Separate test containers/database retain the shared host heavy-work lease and shared Claude allowance; a persistent proxy refuses a fifth selection request. Queued screenshots at 390, 768 and 1440 px were inspected. Download completed and was reused after restart. No model calls have been used.

The run exposed an optional engagement lookup without an overall deadline, delaying transcription. Current phase outcome: a Settings-controlled deadline that terminates lookup work and falls back to measured audio/spread windows. Acceptance: real subprocess deadline/cleanup tests, settings propagation and package-boundary tests, then resume this saved worker job and inspect three real clips. Evidence goes under artifacts/review/clip-acceptance. Editor features and publishing remain out of scope for this recovery step. Full worker acceptance remains IMPLEMENTED in part.

The deadline implementation passed 19 focused checks, including a real process-tree timeout, cached-signal fallback, Settings-to-engine propagation and the package boundary. The signed-in Docker dashboard saved the new control at 390, 768 and 1440 px; screenshots under signal-settings were inspected with readable controls and no overflow or script errors. The broader in-process settings reference test stalled and was interrupted; it is excluded from passing evidence. The saved worker job is resuming with the default 90-second optional lookup deadline. Real three-clip output and creative acceptance remain pending.

The real lookup timed out at 90 seconds and successfully fell back to audio windows (1,035 seconds within the chosen first 30 minutes). Transcription then exposed an incomplete test-container model mount: the cached weights have a second level of relative links. The corrected mount includes the complete shared model cache, and an in-container check verified all four required model files. The signed-in Clips Retry action created job 392ca41d38b9406380d4800941e6bbdc; worker-v5 uses the corrected mount and the same persistent four-call guard/shared ledger. Zero selection calls used at restart. The failed job is preserved. Three-clip acceptance remains pending.

Worker-v5 transcribed the source and selected three segments in one Claude call ($0.1375689). Section acquisition rejected the long stream's HLS playlist at the fixed 4 MB response bound, then direct fallback downloaded 4.15 GB before its after-download byte check failed the 2 GB job cap. Current recovery outcome: a bounded playlist parser suitable for long VODs and in-flight byte accounting on the independent direct fallback. Acceptance: a realistic >4 MB timed-playlist regression, oversized-response rejection, stop-on-cap and no-retry regressions, then reuse the saved transcript/selection without resetting allowances. Keep the 2 GB job cap and remaining three-call approval; no publishing or editor expansion in this step.

The acquisition changes passed 45 checks, including native local HLS selection, a >4 MB signed-URL playlist, the retained fixed response boundary and direct/wrapped in-flight budget failures without retries or deletion of unrelated files. Resume then exposed a checkpoint naming collision: the intermediate model selection and completed media analysis both used `analysis`. The engine now keeps completed results in `clip_analysis`, accepts legacy completed records and preserves the intermediate selection for both resumed analysis and rendering. Engine/resume and boundary validation passed 22 checks before worker-v7 restarted. One model call remains the total used; no allowances were reset.
