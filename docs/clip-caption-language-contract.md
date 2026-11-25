# Caption language backend contract

Status: **IMPLEMENTED** backend, not an exposed editor feature or verified language-quality workflow. No live writer call or shared deployment was performed. Caption transformation does not write production narration or alter the canonical content skills. The binding content contract was read from the source checkout's doc-internal/CONTENT_SKILLS_CONTRACT.md; it is absent from this worktree.

## Behavior

| Mode | Source support | Calls | Display timing |
|---|---|---|---|
| original | Valid language tag; text copied exactly | 0 | Original phrase intervals |
| romanized | Hindi or Arabic | At most one Claude CLI launch per explicit request | Phrase intervals, not invented word timestamps |
| english | Hindi or Arabic; already-English text passes through | One launch for translation; 0 for English passthrough | Phrase intervals |

Original text, phrase IDs, source-video SHA-256 and application-owned microsecond timing remain in the returned receipt. Only display text is supplied by the model. Hindi/Arabic mode tests use controlled fixture replies; they do not prove fluent translation or romanization quality.

## Wire and validation

- Typed operation: TransformClipCaptionsV1 in domain/clip_captions.py, decoded by the existing bounded host socket protocol.
- Request: video_sha256, source_language, mode and ordered phrases (id, text, start_us, end_us). No arbitrary prompt, model, command or path field.
- At most 120 phrases and 12,000 source characters; each phrase has at most 500 characters. IDs are unique and ordered; positive non-overlapping intervals fit a bounded 180-second output timeline. Encoded wire bytes also pass the existing 65,536-byte limit before transport.
- Model reply: exactly one nonempty display text per original ID in order, at most 1,000 characters per line. Missing/repeated/reordered IDs, extra timestamps and non-Latin romanization are rejected. Text fidelity and pronunciation still require fluent review.
- The application binds a clip-captions-v1 receipt with request identity, video checksum, original/display text, display language/script, unchanged line timing and review_required. Original/English passthrough is free; a model-produced adaptation requires review.
- ClipCaptionTransport compares the whole receipt against the current request. A different video, source text, timing, mode or request identity is rejected; the receipt cannot be borrowed from another input.

## Allowance and deployment

InspectClipBudgetV1 advertises caption_contract and caption_modes without spending a call. A worker whose host lacks that capability fails explicitly before sending a transformation request. Original mode needs neither socket nor capability check.

The runner uses the fixed configured clip model, no tools and one application call with no automatic paid repair. Its launch is labelled clip-captions and included alongside clips in the existing clips.claude_calls_per_day allowance. Both labels also consume the existing shared call/spend budget. Invalid model output still consumes its launch; quota refusal before launch does not. Read-only remaining-call inspection and window-release messages count both labels. The daily limit remains unchanged.

The worker and host need matching package code and a runner restart at later deployment. No hashed production skill resource was changed. Restart/capability verification and any live model call remain separate acceptance gates; none was authorized or performed for this stage.

## Integration still required

The public editor currently offers its existing caption toggle/template only. This stage does not add a language option that cannot execute. Claude owns the shared framing/editor files on the gameplay assignment; this work adds separate contract, prompt and transport modules.

After that handoff, bind caption mode/language to immutable edit admission and render identity, derive phrases from saved words on the output timeline, cache validated receipts durably before rendering, and render adapted text as phrase captions. Preserve the original word map and escape display text through the existing subtitle path. Resume must reuse an accepted receipt rather than repeat a paid request. Any changed render goes through explicit final selection, regenerated thumbnail and fresh rights/review. This receipt itself grants no approval or publishing eligibility.

Remaining acceptance: actual burned-in Hindi/Arabic/English samples, font/RTL/line-fit inspection, fluent names/meaning/pronunciation review, signed-in controls at all three widths, real leased-worker restart/retry behavior, deployment capability proof and the existing exact-artifact publishing gates. No end-to-end caption-language claim is made from backend tests.


## Validation evidence

Final focused run: 69 checks passed across caption contract/transport, clip runner, allowance inspection and package boundaries. It covers accepted Hindi/Arabic fixture modes, malformed replies, one-charge/no-repair behavior, combined selection/caption limits, shared spend/call exhaustion, stale video/timing/source receipts, original passthrough at exhaustion, older capability detection and escaped wire-size rejection before socket access. An earlier broader 78-check run also covered shared ledger and runtime Settings. Counts overlap. These are fake-model/socket tests; no translation fluency, real render or production deployment is claimed.
