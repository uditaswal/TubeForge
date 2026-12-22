# Caption language backend contract

Status: **IMPLEMENTED** backend with durable host recovery. Claude has added editor/worker integration in its separate checkout; the combined language-quality workflow remains unverified. No live writer call or shared deployment was performed. Caption transformation does not write production narration or alter the canonical content skills. The binding content contract was read from the source checkout's doc-internal/CONTENT_SKILLS_CONTRACT.md; it is absent from this worktree.

## Behavior

| Mode | Source support | Calls | Display timing |
|---|---|---|---|
| original | Valid language tag; text copied exactly | 0 | Original phrase intervals |
| romanized | Hindi or Arabic | At most one Claude CLI launch per explicit request | Phrase intervals, not invented word timestamps |
| english | Hindi or Arabic; already-English text passes through | One launch for translation; 0 for English passthrough | Phrase intervals |

Original text, phrase IDs, source-video SHA-256 and application-owned microsecond timing remain in the returned receipt. Only display text is supplied by the model. Hindi/Arabic mode tests use controlled fixture replies; they do not prove fluent translation or romanization quality.

## Wire and validation

- Typed operation: TransformClipCaptionsV1 in domain/clip_captions.py, decoded by the existing bounded host socket protocol.
- Request: video_sha256, source_language, mode, optional immutable call_id and ordered phrases (id, text, start_us, end_us). No arbitrary prompt, model, command or path field.
- At most 120 phrases and 12,000 source characters; each phrase has at most 500 characters. IDs are unique and ordered; positive non-overlapping intervals fit a bounded 180-second output timeline. Encoded wire bytes also pass the existing 65,536-byte limit before transport.
- Model reply: exactly one nonempty display text per original ID in order, at most 1,000 characters per line. Missing/repeated/reordered IDs, extra timestamps and non-Latin romanization are rejected. Text fidelity and pronunciation still require fluent review.
- The application binds a clip-captions-v1 receipt with request identity, video checksum, original/display text, display language/script, unchanged line timing and review_required. Original/English passthrough is free; a model-produced adaptation requires review.
- ClipCaptionTransport compares the whole receipt against the current request. A different video, source text, timing, mode or request identity is rejected; the receipt cannot be borrowed from another input.

## Allowance and deployment

InspectClipBudgetV1 advertises caption_contract, caption_modes and caption_receipts without spending a call. A worker whose host lacks that capability fails explicitly before sending a transformation request. Original mode needs neither socket nor capability check.

The runner uses the fixed configured clip model, no tools and one application call with no automatic paid repair. Its launch is labelled clip-captions and included alongside clips in the existing clips.claude_calls_per_day allowance. Both labels also consume the existing shared call/spend budget. Invalid model output still consumes its launch; quota refusal before launch does not. Read-only remaining-call inspection and window-release messages count both labels. The daily limit remains unchanged.

The worker and host need matching package code and a runner restart at later deployment. No hashed production skill resource was changed. Restart/capability verification and any live model call remain separate acceptance gates; none was authorized or performed for this stage.

## Combined integration acceptance still required

Claude added immutable caption edit fields, saved-word phrase planning, worker receipt checkpoints and editor/renderer wiring in f899002 on feat/clip-integration. Primary has inspected the call site read-only; it still calls transform(request), which this patch preserves. Combine the host recovery patch with that implementation and verify the full workflow.

The integration must bind caption mode/language to immutable edit admission and render identity, derive phrases from saved words on the output timeline, cache validated receipts durably before rendering, and render adapted text as phrase captions. Preserve the original word map and escape display text through the existing subtitle path. Resume must reuse an accepted receipt rather than repeat a paid request. Any changed render goes through explicit final selection, regenerated thumbnail and fresh rights/review. This receipt itself grants no approval or publishing eligibility.

Remaining acceptance: actual burned-in Hindi/Arabic/English samples, font/RTL/line-fit inspection, fluent names/meaning/pronunciation review, signed-in controls at all three widths, real leased-worker restart/retry behavior, deployment capability proof and the existing exact-artifact publishing gates. No end-to-end caption-language claim is made from backend tests.


## Validation evidence

Final focused run: 69 checks passed across caption contract/transport, clip runner, allowance inspection and package boundaries. It covers accepted Hindi/Arabic fixture modes, malformed replies, one-charge/no-repair behavior, combined selection/caption limits, shared spend/call exhaustion, stale video/timing/source receipts, original passthrough at exhaustion, older capability detection and escaped wire-size rejection before socket access. An earlier broader 78-check run also covered shared ledger and runtime Settings. Counts overlap. These are fake-model/socket tests; no translation fluency, real render or production deployment is claimed.

## Host recovery stage plan (26 November 2026)

Outcome: the host commits an unresolved attempt before launching a caption call and persists its validated result before replying. Same-attempt replay returns the stored result with zero new usage, even at an exhausted allowance. A read-only inspector distinguishes not-found, proven-not-started, unresolved, failed and succeeded attempts; failed/unresolved attempts never relaunch automatically. An optional immutable call_id supports an explicitly admitted new attempt without resetting old evidence. Its default omission preserves existing request identities. Original captions remain local/free.

Acceptance: independent store objects/process restart, concurrent dispatch, lost reply, crash before result commit, failed output, budget refusal before launch, changed inputs/runtime, stored-result integrity and cached replay at quota. All model invocations are faked. No shared restart, actual paid call, release merge or change to Claude's worker/render files. Runtime state is kept beside the host ledger, not in the application migration graph. Unknown outcomes require inspection/operator action; no timer assumes a call is safe to replay.

## Host recovery implementation and evidence

**IMPLEMENTED.** The host stores attempts in caption-receipts/caption-calls.sqlite3 beside its configured budget ledger. The new directory is private (0700), the database is 0600, and no application migration is needed. SQLite commits the unresolved claim before invoking Claude and commits the checksum-protected result before sending the socket reply. A successful replay returns usage={} and model_calls=0, with original_usage retained in provenance. It does not append another ledger charge and works after allowance exhaustion.

InspectClipCaptionV1 takes the same typed request and returns not_found, not_started, unresolved, failed or succeeded. Inspection creates no missing store and launches nothing. Only a proven pre-launch quota refusal becomes not_started. Failed validation preserves returned output and usage privately for inspection. Process death, a missing reply or a failed result commit never authorizes a second launch; unresolved attempts have no expiry-based retry.

call_id is optional, frozen and restricted to 32 lowercase hexadecimal characters. Omitting it preserves previous request serialization/identity and uses that identity as the attempt key. If a different attempt is explicitly admitted, persist its new identifier before dispatch and reuse it on recovery. It consumes the existing allowance and does not reset earlier evidence. Reusing a key with different inputs, model or prompt resources fails. Neither this field nor a stored receipt grants operator approval for a live call or publication.

The matching host must advertise caption_receipts=clip-caption-receipts-v1 after its later restart; the client refuses a paid dispatch to an older host. Original/already-English captions remain local and free. Before rollout, inspect any legacy in-flight adaptation that predates host receipts: an absent new-store row cannot prove an older host never launched it. No live caption calls were made during this work.

Final focused validation: **84 passed in 28.46 seconds** across tests/test_clip_caption_receipts.py, test_clip_caption_contract.py, test_clip_budget_preflight.py, test_clip_runner.py and test_clips_boundary.py. This includes independent store/client instances, a child process exiting after launch, concurrent dispatch, a lost socket reply, failed result persistence, invalid output evidence, explicit new-attempt accounting, changed input/runtime refusal, stored-result tampering and replay at exhausted quota. Invocations are faked; no fluent-language, real-render, shared deployment or complete migration verification is claimed. An initial run had one diagnostic-message regression, corrected before this final run.

Integration pickup and remaining checks: [host recovery handoff](archive/clip-caption-recovery-handoff.md).

## Phrase renderer repair (27 November 2026)

Real Arabic revision inspection found that the 24-word layout could merge adjacent phrases into one event, showing future text early and overlapping later events. The application now carries `caption_line_id` with each display token and the renderer splits at those boundaries while retaining each phrase's interval. Captioned edit admissions and render workspaces include `caption-layout-v3`, so the same captioned edit creates a new immutable revision after the phrase/RTL repair; existing renders and approvals are untouched. The segment's line markers also change the engine render identity. Original edit serialization is unchanged.

Twenty-seven caption integration, actual ASS-event, width/glyph and package-boundary checks pass, including legacy-identity separation and same-version idempotence. Four explicitly approved live Claude calls completed for $0.2675769 total (two selection, two Arabic caption adaptations). The corrected phrase renders reuse those receipts with model transport forbidden. This proves neither Hindi ASR accuracy nor fluent creative/operator approval. Current real-frame evidence and limits are recorded in `docs/peakcut-adoption-plan.md`.

Real original-Arabic frames also exposed word-order reversal when per-word style runs divided the sentence. RTL groups now remain a single logical Unicode run, with per-word highlighting suppressed. Twenty-eight caption/layout/boundary checks pass, and two focused identity cases confirm both original and adapted captioned edits avoid old renderer identities while repeated current-version requests reuse their revision. Original edit JSON stays unchanged; caption-disabled requests retain their prior identity.
