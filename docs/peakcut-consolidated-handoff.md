# PeakCut migration — consolidated handoff

- **Branch / worktree:** `feat/peakcut-migration` at `/home/uditaswal/.codex/worktrees/peakcut-migration/Youtube_Video_Producer`. Not merged, not pushed; `dev`, `main`, the primary checkout, Codex's branches and the shared stack are untouched.
- **Base:** `dev` @ `3415497`. **Head:** see `git log -1`; consolidation merge `8001812` includes Claude 298e5bf and primary recovery/review history through 696eea7.
- **Diff against `dev`:** use `git diff --stat dev...HEAD`; historical counts below describe the earlier integration snapshot.
- **Status words:** only NOT STARTED, IMPLEMENTED, VERIFIED, BLOCKED. VERIFIED means tests plus an inspected real artifact or measured run on the stated material.

## Final qualification checkpoint — 27 November 2026

**IMPLEMENTED**, held on feat/peakcut-migration for review. All migration histories are combined in this checkout. Outcome identity fixes, default-off early previews, local saved-moment caption preparation/restoration and fractional exact cuts are included. No dev/main merge, push, publication or shared deployment occurred. Call/spend allowances are unchanged.

The affected combined run completed in 2889.84 s: **806 passed, 3 failed, 9 skipped** across 818 cases. All three failures were outdated fixtures: one request stub omitted the real request's optional clip_revision_id; two timing cases used an older engine-factory signature. The corrected publication file passes all 8 cases (2.88 s); both timing paths pass (5.96 s). Application source remained identical to 53bb985 throughout those fixture corrections. The 48-minute suite was not repeated for test-stub-only changes. These confirmations overlap the combined run; do not add their 10 passes to its 806. Evidence: artifacts/review/final-regression/{tests.log,results.xml,qualified-results.json,publication-fixture-confirmation.log,timing-fixture-confirmation.log}.

The nine skips are explicit: six tests for external frontend sources absent from this repo/image, one Node-on-PATH syntax check (actual authenticated browser execution is retained separately), and two opt-in Chromium smoke tests not enabled. They are not reported as passing. Dedicated 390/768/1440 outcomes/preview screenshots and playback evidence were inspected separately. All 9 migration-lineage cases pass (859.11 s), including the retired linearized 0041 database without stamping or resetting it. The combined run also passes the real recorder crash/recovery, pinned-buffer/heavy-lease deferral and repaired exact-capture/reconnect cases.

**VERIFIED on the controlled cached-speech recording:** real captioned saved-moment worker completion and frame/technical inspection. On the operator's continuation, a shared SQLite write probe acquired immediately; no persistent lock or other blocking production job was established. The existing job upload-bbca9946029143d29f279d7a3dad1738 resumed with its 40 cached real Whisper words and reached final_ready in 65.67 s while holding the shared heavy-work lease. No heartbeat error, writer call or network call occurred. No service restart, force-release or locking bypass was used.

All nine clip QA checks pass: 10.105 s, 1080×1920, 30 fps, −13.89 LUFS, −3.50 dBTP, start/end drift 0/0.105 s, full decode. SHA-256: 5aff1265906bbae08ab7376de721d85db125bb0f133a4beb50d43e036d92476f. Contact sheet plus opening/middle/closing frames were inspected: changing spoken captions are visible/readable, source proportions retained, no caption clipping or source overlap. The earlier headline-only artifact stays rejected. Evidence: artifacts/review/live-caption-repair/{operator-continuation.log,status.json,lock-observations.jsonl,real/evidence.json,real/qa-cli.txt,real/visual-review.md}. The earlier timeout was real, but treating it as a continuing external blocker without establishing the current cause was too strong; that blocker is cleared. Whole-video listening, fresh-source preview A/B, real gameplay/language/provider acceptance and publication metrics remain separate roadmap dependencies; none is claimed complete here. No dev/main merge, deployment, publication or paid call occurred.

## Progressive preview checkpoint — 27 November 2026

**IMPLEMENTED**, default off. Completed windows/ranking are durably source/request-bound; unresolved launches refuse replay. Later windows still compete for final selection. One private checksummed 360×640 captioned preview is separately displayed and cannot pass final approval gates. Polling preserves playback. Allowances are unchanged.

Evidence: artifacts/review/progressive/. Focused group: 80 passed; later overlapping finalizer/wiring group: 45 passed, 1 skipped (Node missing from PATH; actual browser executes JS). Real saved-media preview passed all nine QA checks (9.6 s, 30 fps, −13.70 LUFS, −3.33 dBTP), source waveform start matched within one frame, checksum unchanged on resume. Zero model/transcription/network calls. Contact sheet and opening/middle/closing frames inspected; captions readable, source proportions retained. Controlled grid/speech media is not real gameplay. Signed-in 390/768/1440 screenshots inspected: no overflow or browser/server errors, playback preserved. No fresh-source speed A/B or whole-video listening claimed. The final checkpoint above supersedes this stage's pending live, migration and regression work. Historical tables below are superseded by these checkpoints.

## Current consolidation and repair checkpoint

The operator authorized one migration branch/worktree and primary to finish the remaining fixes. Both histories are combined in 8001812. The absorbed feat/clip-integration branch and checkout are removed; unrelated worktrees remain untouched. All 95 Claude review evidence files were copied with checksum verification to artifacts/review/claude-integration. Every ignored local-state path from the retired checkout was separately archived and verified under the private artifacts/review/retired-integration-state directory (manifest.json). Historical paths below resolve through these retained copies or git history.

Host recovery commits 97dcc15 and 342c1c2 are now included. The outcome report now binds observations to publication, channel and source job; recorded selection identity disambiguates identical bytes, and ambiguous or unavailable identities stay unknown. Same-byte reselection is tracked by selection ID. The rights gate carries its approved selection into immutable destination metadata. Old selected-revision drafts lacking this field must be prepared/reviewed again; no rerender or paid selection is implied.

Signed-in actual-app screenshots were inspected at 390/768/1440 px: unknown render/selection and unavailable wrong-channel metrics render honestly, no horizontal overflow or browser errors, navy layout retained. Evidence: artifacts/review/consolidated-repairs/browser-confirmation/. The UI detector returned no findings (ui-detector.json). Fixtures were used; no real publication or analytics is claimed.

The obsolete old-head review and old Claude combined run were explicitly cancelled after preserving partial logs, to retire their checkout and avoid duplicate IO-heavy verification. They are not final green runs. Consolidated repair suite: 98 passed in 870.86 s (artifacts/review/consolidated-repairs/tests.log), covering outcomes, host/worker caption recovery, caption contracts/receipts, YouTube review, revision selection and module boundaries. Two later-added exact-binding assertions passed separately in 21.26 s (binding-tests.log): actual rights disclosure retains selection/revision IDs, and the authenticated API returns the bound publication identity. Those two cases overlap the 98-test suite. Finish the remaining implementation and final qualification. The historical requirement table below remains a record of Claude's reported state at 298e5bf; this checkpoint supersedes its split ownership and missing-host-patch statements.

## Incorporated work (all tips are ancestors of HEAD)

| Work | Tip | | Work | Tip |
|---|---|---|---|---|
| Publishing picker/title fixes | a3a6b04 | | Creator presets/posting copy | 82f1eaa |
| Durable uploads | 6eb4b32 | | Gameplay/facecam | a4e2ab4 |
| MP4 ZIP export | 8faa308 | | Primary foundations | e37478a |
| Live capture | d49f085 | | Upload fixes / stored-upload revisions | 5e8f71d / 08e5173 |
| Caption editor/phrase render | f899002 | | Live completion/fixes | 4be0d45, c402f30, 6d7191f |

Evidence from the deleted worktrees is under `artifacts/review/` (git-ignored). Scratch evidence outside the repo is under `~/tmp` (`gp-*`, `up-e2e`, `live-speech`, `presets-shots-*`); nothing was deleted this session.

## Migration compatibility matrix (VERIFIED — `tests/test_migration_lineages.py`, 16 migration tests passed together with `test_migrations.py`)

| Database stamped at | Upgrade to head `20261125_0041` | Data kept | Revisions it receives |
|---|---|---|---|
| 0036 baseline | yes | account group row | 0037, 0038, 0039, 0040, 0041 |
| 0037 uploads | yes | upload session row | 0038, 0039, 0040, 0041 |
| 0038 live | yes | live recorder row | 0039, 0040, 0041 |
| 0039 (original lineage, 0036→0039) | yes — gains the upload/live tables it lacks | edit-head row | 0037, 0038, 0040, 0041 |
| 0040 presets | yes | preset row | 0037, 0038, 0041 |
| 0041 | no-op | — | — |

`downgrade 20261125_0040` removes only `live_triggers`; `downgrade 20261122_0036` unwinds every clip table and keeps older data; re-upgrade works. One head, no ambiguity. Not run on shared dev/production data. A database actually built from the retired linearized 0041 graph also upgrades without stamping or rebuilding and retains seeded rows; current downgrade/re-upgrade works. This additional case is proven in test_migration_lineages.py; all nine lineage checks passed in 859.11 s (artifacts/review/migration-compatibility/tests.log). No shared database was migrated.

## Requirement status

| # | Requirement | Status | Evidence / prerequisite |
|---|---|---|---|
| 1 | Inventory and ancestry | VERIFIED | all 13 listed tips are in history; working tree was clean at start |
| 1 | HANDOFF refreshed (<60 lines) | IMPLEMENTED | `docs/HANDOFF.md` |
| 1 | Migration compatibility | VERIFIED | matrix above |
| 2 | Upload P1 fixes (concurrent parts, per-part verification, fenced finalization, retention, Setting) | VERIFIED | `tests/test_clip_upload_fencing.py` (8), `test_clip_uploads*.py` |
| 2 | Real recording: interrupted upload → resume → finalize once → restart → render → saved-word edit → select → fresh thumbnail | VERIFIED on a **controlled recording** (generated gameplay + real speech); moment selection was a **labelled saved analysis**; AI transport raised on any access; non-loopback network raised | `artifacts/review/upload-workflow/evidence.json`: finish twice → one job, restart status `complete`, original clips and sibling unchanged, thumbnail changed (`e721…`→`7e71…`), revision QA PASS (−14.54 LUFS, −4.75 dBTP, 15.8 s), contact sheet inspected. Not listened to by ear. A real creator upload and the real selection call are not exercised |
| 3 | Presets freeze effective inputs (clip count, length, captions, guidance) incl. overrides/false/archive/restart | VERIFIED (tests) | `tests/test_clip_presets.py` |
| 3 | Presets carrying caption template/language/framing defaults | NOT STARTED | those are per-revision edit choices in this build; job creation has no such inputs, so no control was exposed. Prerequisite: decide whether presets should seed the editor's defaults |
| 3 | Posting-copy templates/overrides on real saved clips through Publishing | IMPLEMENTED | verified on a tiny generated clip in a browser earlier; not on a real saved primary clip |
| 3 | Export of a selected revision beside an original, no render, exact hashes, distinct safe names, explicit choice | VERIFIED (API tests) + browser (select visible) | `tests/test_clip_exports.py` (9) |
| 4 | Gameplay/facecam on real gaming footage | BLOCKED | needs a real gameplay recording with a webcam, a HUD/scoreboard and a no-camera sample. Controlled composites only (VERIFIED as such, `docs/clip-gameplay-handoff.md`) |
| 4 | Caption presentation: phrase interval kept, no invented timing, unreadable text refused | IMPLEMENTED, tests VERIFIED | `tests/test_caption_language_integration.py` (10). The English-passthrough render evidence predates the interval-only change; not re-rendered |
| 4 | Adaptations with the primary host backend; Hindi/Arabic samples; fluent review | BLOCKED | needs real Hindi/Arabic source, the primary's released host receipt patch, and the operator's go-ahead for model calls (provider: Claude CLI via the host runner; at most one call per language revision; cost per call per the runner ledger, not estimated here) |
| 4 | Original/English need no model; exhausted/old runner fail truthfully; selection/thumbnail/review gates | VERIFIED (fake runner) | worker tests |
| 5 | Durable triggers, post-roll across restart, idempotent capture, end-of-stream flush | VERIFIED | `tests/test_live_durable_triggers.py` (7) |
| 5 | Local speech on real speech | VERIFIED on real interview audio | `artifacts/review/live-completion/speech-evidence.json` |
| 5 | Captioned saved live moment through the normal worker, model forbidden | NOT STARTED | prerequisite: none external; remaining work |
| 5 | Twitch chat reader | IMPLEMENTED (fixtures); real connection BLOCKED | needs `TUBEFORGE_TWITCH_CHAT_TOKEN` (chat:read user token) and `TUBEFORGE_TWITCH_CHAT_LOGIN` on the recorder; Twitch's documented login needs a token. Stream capture (yt-dlp) and chat credentials are reported separately; stream capture was not re-verified against provider documentation |
| 5 | Two load-sensitive real-FFmpeg tests | NOT STARTED (not repaired) | both pass alone; fail under heavy concurrent load. Analysis in `docs/archive/clip-live-completion-handoff.md`: the second shows a clip starting ~0.2 s earlier than its recorded interval. Needs a deterministic design (pre-segmented media with real-time ownership checks) rather than looser assertions |
| 6 | Honest allowance/estimate presentation | IMPLEMENTED, tests VERIFIED (fake ledger) | `pipeline/clip_budget.py`, `/api/clip-budget`, job estimate line, Clips strip; runner-absent state seen in the browser. The 12-vs-20 decision stays pending (operator); cap unchanged, no reset |
| 7 | Progressive candidates and early previews (Phase 8) | NOT STARTED | needs changes inside the multi-window analysis (`clips/ai.py`, `analysis_windows.py`, engine checkpoints) that I judged unsafe to start without the Phase 0C decision; prerequisite: operator decision on the allowance and a design review of per-window checkpoint ownership |
| 8 | Revision-to-outcome report (Phase 11) | IMPLEMENTED; tests VERIFIED on fixtures | `pipeline/clip_outcomes.py`, `/api/clip-outcomes`, `/clip-outcomes`; live acceptance BLOCKED: needs a real, separately authorized publication and provider metrics |
| 9 | Combined regression after final fixes | see "Final test results" | |
| 9 | Signed-in combined Clips workflow at 390/768/1440 px | VERIFIED | `artifacts/review/combined-ui/` (screenshots + `report.json`): 0 px sideways overflow on `/clips`, `/clip-presets`, `/clip-outcomes`; unsaved editor input and the open editor survived a 6.5 s silent poll; keyboard Tab moves on; only console error is the expected 409 (no stored source frame) |
| 9 | Phase 5 timing acceptance (playable A/B openings, listening) | NOT STARTED | production time maps unchanged; the experiment's evidence was not re-inspected |
| 9 | Real-video listening and rights | NOT DONE | no complete clip was listened to by ear; no rights were approved |

## Final test results

See the final qualification checkpoint above for the completed combined run and focused fixture confirmations.

## Historical pending list at 298e5bf (superseded by current checkpoints)

1. Phase 8 (needs the allowance decision first); 2. captioned live moment through the worker; 3. repair of the two load-sensitive live tests; 4. real gameplay footage; 5. real Hindi/Arabic with the primary's host patch and authorization; 6. real Twitch connection (token); 7. Phase 5 closure and listening; 8. preset defaults for caption/layout choices.

## Live-test and lineage checkpoint — 27 November 2026

Both previously load-sensitive live checks now pass with explicit release of pre-encoded real FFmpeg segments. Production collection, fenced persistence, pruning, trigger analysis, capture admission and real assembly remain exercised; original exact-cut/sync/dedupe/disk assertions are unchanged. Reconnect/post-roll is flushed explicitly after two runs. Evidence: artifacts/review/live-deterministic/confirmation.log, 2 passed (101.60 s). Other tests retain actual real-time processes, heavy-lease deferral, pins and crash recovery.

The original and retired-linearized migration histories pass all nine isolated upgrade/data-retention/downgrade checks. A real saved-moment worker run exposed missing spoken captions despite captions=true and a passing technical QA report: only the title rendered. The adapter now prepares local timed words without selection, persists/restores them across analyze/render restarts, refuses requested captions with no recognized words, and preserves fractional exact source bounds. Five focused caption checks pass, including direct render resume without reanalysis. Actual local Whisper produced 40 timed words with pinned PyAV 16.1.0 (the stale benchmark PyAV 19 environment was not changed). Historical interruption, now resolved: earlier shared SQLite heartbeat timeouts stopped final promotion. The existing job later completed under its normal lease and passed real caption/frame/technical inspection; see the final checkpoint above. Final affected regression is recorded in the final checkpoint above. The earlier title-only artifact is retained as rejected evidence, never approved.
