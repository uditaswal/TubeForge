# Studio-connected storyline implementation

Status: **VERIFIED** for local feature integration and signed-in fixture workflows. The real selected-music run reached final_ready and passed technical QA; the operator accepted its full audio mix. Full-motion creative approval and live rollout remain separate. Scope follows `storyline-autopilot-review.md`, extended by the operator's requested Studio controls.

## Acceptance phases

1. Studio parity in batch requests: selectable music/voice, script and AI direction, descriptions and destination snapshots reuse Studio validation and existing generation. Evidence: focused contract/propagation tests. Out of scope: new render engine.
2. Dashboard editing and library: edit pending episodes, select/upload/preview music, preview narrator voices, open existing generation revision tools. Evidence: signed-in browser workflow and focused API tests. Out of scope: live model calls.
3. Profiles, ordered episodes and calendar: exact account bindings, versioned defaults, three daily slots and bounded preparation through existing scheduler. Evidence: migration, concurrent/restart and ordering tests plus signed-in UI.
4. Publishing policies: manual/automatic dispatch, editable descriptions and deadline behavior, including operator-requested fallback to scheduled publication when metadata editing is missed. Explicit configuration must record authorization and immutable effective metadata; retain platform readiness checks. Evidence: fake-clock deadline/partial failure/reconciliation cases and UI. Live publication remains separately authorized.
5. Final integration: broader relevant regression once coding settles; inspect real artifacts and signed-in dashboard. Record runtime/Instagram gaps truthfully.

## Current requirement evidence (30 Nov)

- **VERIFIED** with scoped tests and signed-in fixture workflows: registry-backed Hindi profiles, existing account groups, ordered episode snapshots, profile/episode editing, descriptions/tags, missed-day production recovery, exact-artifact review, opt-in draft preparation, exact-post deadline authorization and cancellation. Commands/results are in `storyline-autopilot-acceptance.md`.
- **VERIFIED** with local fixtures: shared Media tools music upload/streaming, narrator playback, responsive controls and selection retention; Hindi preview language/cache/failure behavior. These checks do not prove real synthesis or the resulting final mix.
- **IMPLEMENTED**: explicit Kahani music/default/silence selection through existing shared media calls, checksum binding and provenance; canonical four Hindi voice previews. Operator approved this narrow media adapter scope on 30 Nov.
- **VERIFIED** for real local technical integration: production voice/music/render path. The isolated reused-script run reached final_ready after using supported installed-Chromium configuration. Encoded technical QA passed; the operator accepted the complete mix. Full-motion creative video review remains unclaimed.
- Live account connection, upload, remote push, Instagram publication and paid calls remain outside this acceptance.

The following checkpoints retain stage history; use this section and `storyline-autopilot-acceptance.md` for current status.

## Current checkpoint

Batch fields and Studio request propagation are IMPLEMENTED: explicit music, voice, writer, captions, editing guidance, description and destination IDs. Existing batch creation snapshots descriptions/destinations through the ordinary topic reservation path. The Batch page now embeds a library with music upload/playback and narrator preview using existing APIs; signed-in browser acceptance is pending.

Focused validation: `tests/test_batch_fixes.py tests/test_batch_plans.py`: 26 passed. This does not prove the full objective or dashboard acceptance.

Current next action: add transactional pending-episode editing and profile persistence/UI, then connect scheduling/deadline dispatch and run integration acceptance.

### Pending episode editing checkpoint

**IMPLEMENTED:** Batch episode dialog and compare-and-update API; queued episodes direct operators to Studio revisions. Reservation refuses a brief changed during request preparation. Focused scheduler/edit checks: 8 passed; Python compile, JavaScript syntax and whitespace checks passed. Signed-in browser acceptance remains pending. Next: profile schema/UI and account bindings, then ordered scheduling and deadline dispatch.

### Series profile checkpoint

**IMPLEMENTED:** append-only profile revision model/migration, account bindings and authenticated API; Batch profile setup/selection; import-time default resolution with episode overrides; production refuses remote identity changes. Three repository/validation tests passed. Standalone migration upgraded/downgraded/re-upgraded on temporary SQLite. Python and JavaScript syntax checks passed. Full migration-chain and signed-in browser checks remain pending. Calendar fields are persistence contracts only and not yet wired to scheduler behavior; no automatic dispatch is enabled. Next: profile-import integration and account fencing, ordered calendar and deadline publishing.

### Profile calendar and destination integration

**IMPLEMENTED:** profile timezone/slots/start-date controls materialize ordered episode timestamps into the existing batch scheduler. Duplicate series episode identities, conflicting explicit timestamps and DST ambiguity/gaps are refused. Scheduler and multi-selection submission sort series episodes; public release ordering is still pending. Thirteen focused profile/scheduler checks passed, followed by two destination/description/identity and episode-uniqueness checks. Submission sort was added after those runs and awaits final integration checks. Python/JavaScript syntax passed. Next: durable ordered publisher/deadline policy, metadata templates and signed-in browser workflow. No publication enabled.

### Series delivery and metadata checkpoint

**IMPLEMENTED:** existing delivery queue checks earlier episodes before new upload/container publication; read-only reconciliation remains eligible. Persist observed visibility separately from requested metadata; private YouTube delivery is not public release. Cross-post preparation uses saved episode tags/descriptions and destination description snapshots. Four focused series tests passed. Mixed queue/crosspost tests stalled after seven dots and were interrupted (130); no regression acceptance claimed. New visibility migration, SQL-backed ordering integration and scheduled-public observation still require validation. Next: public-visibility reconciliation and durable deadline dispatch policy/UI.

### Scheduled visibility and deferred dispatch checkpoint

**IMPLEMENTED:** private scheduled YouTube receipts continue verification until public visibility is observed; early/mismatched public posts fail verification. Audited historical private scheduled receipts are rechecked without re-upload. Two visibility matching tests passed. Deferred exact-draft submission uses existing post metadata and ordinary submit, with arm/cancel API and publisher tick; saved-grant comparison fences cancellation/config changes. Deadline must precede release slot. Deadline/API/concurrency/UI tests remain pending. No live publisher was restarted. Next: dashboard deadline controls and fake-clock integration tests, then broader final acceptance.

### Deadline dashboard and language checkpoint

**IMPLEMENTED:** publishing draft schedule controls expose automatic dispatch deadline, saved status/error and return-to-manual action. Deadline authorization binds the current reviewed draft metadata; no new model is called at the deadline. Three real SQLite/ordinary-submit tests passed: due-time single submission, stale-grant cancellation refusal, expired-slot attention without repeat dispatch. Hindi language selection now passes through the same Studio request used by batch generation; one focused propagation test passed. Python/JavaScript syntax and whitespace checks passed. Signed-in UI acceptance remains pending. Current UI retains private YouTube scheduling behavior; public/Instagram policy controls, profile-wide deadline defaults and metadata editing remain unfinished. Next: finish public/manual/profile policy controls and SQL ordering tests before broader regression/browser acceptance.

### Saved publishing metadata editing

**IMPLEMENTED:** authenticated atomic edit API and destination editor on publishing draft cards. Editable title/caption/tags/hashtags use existing validators; disclosure, routing and visibility remain locked. Edits invalidate deadline and review identity; queued deliveries cannot be mutated. Two focused SQLite tests passed for stale-review/deadline invalidation and atomic validation/locked disclosure. Public YouTube scheduling confirmation is now surfaced; existing audited-account checks still apply. JS/Python syntax passed. Signed-in browser and public/Instagram scheduling integration remain pending. Next: profile dispatch defaults and integrated acceptance.

### Profile dispatch defaults and SQL release evidence

**IMPLEMENTED:** profile/episode dispatch preferences snapshot into ordinary Studio or Day-review publishing drafts; scheduling consumes episode slot/deadline, with explicit episode overrides preserved. Day review accepts a single supported destination or both. One dispatch inheritance/override test and one real SQL predecessor/private-vs-public test passed. Visibility migration upgraded/downgraded/re-upgraded on temporary SQLite. Syntax checks passed. Operator/settings docs describe the review-branch controls. Single-destination integration, AI revision UX, signed-in responsive flow, full migration chain and final regression remain pending.

### Single-destination and authenticated profile acceptance

Single-YouTube draft integration passed with selected descriptions/tags and dispatch defaults. Targeted legacy import API test passed outside sandbox (10.46 s); sandbox AnyIO/TestClient startup timed out before route execution. New authenticated profile → calendar import → pending edit API test passed outside sandbox (10.04 s), covering CSRF, stale revisions, Hindi and deadline inheritance. This proves API behavior, not signed-in browser layout or real media delivery. Existing script reviewer prepares a copyable revision prompt and saves returned narration; direct in-dashboard AI revision execution remains unfinished and is required for the full objective. Next: existing-runner revision action, then browser/full migration/final regression.

### Durable AI revision action

**IMPLEMENTED:** authenticated “Ask AI to revise script” action queues the existing CONTENT_GENERATING worker with captured narration, instruction, same writer and source packet. Original artifacts remain available; parent is superseded/cancelled atomically and batch generation linkage moves to the child. Exact checksum/state checks reject duplicate or stale requests; a failed/exhausted parent cannot use the action. Editable Settings revision-round limit is read transactionally, separately from existing writer attempts. Three fixture-backed queue/stale/setting-override tests passed; syntax/whitespace passed. Live writer result, API/browser and final regression remain unverified. Next: integrated UI/API revision acceptance and full migration/final relevant regression.

### Responsive browser evidence

**VERIFIED** for the isolated profile/import/editor/audio-control workflow: final signed-in Chromium test passed in 19.93 s at 1440/768/390 px with no page errors or horizontal overflow. It created a profile, imported an episode, edited guidance/description, uploaded/streamed WAV and previewed a fixture narrator. Desktop/tablet/phone screenshots in `data/tmp/series-browser-review/` were inspected. This does not verify real voice synthesis, writer output or publication. Fixed two actual UI issues: pending edit button absent immediately after import, and audio form intrinsic width causing phone overflow. Compiled CSS rebuilt. Broader regression timed out after 300 s with 61 pass indicators and no reported failures; full selection is not accepted. Next: remaining relevant regression, full migration chain and publishing/revision browser flows.

### Publisher regression continuation

The unfinished publisher group is running outside sandbox, with 19/31 passing at the last observation, including signed-in scheduling/publishing APIs and crosspost isolation; final group result is not yet known. Log: `data/tmp/series-publisher-regression.log`. The browser test now includes draft description editing, deadline arm/cancel and queued AI revision but awaits execution. Profile music/narrator inputs were replaced with library dropdowns; syntax checks passed, browser revalidation pending. Next: resume the existing test session, run extended browser sequentially, then full migration-chain acceptance.

### Publisher/browser/migration acceptance

**VERIFIED** for local fake-backed publisher regression (31 passed in 329.66 s), extended signed-in browser controls (49.95 s), temporary full Alembic chain/schema parity/downgrade/re-upgrade/integrity/FK checks, and one fixture-backed existing-generation revision stage test (9.87 s). Browser covered profile/import/edit/audio, saved-description editing, deadline arm/cancel and AI revision queuing; voice/writer media remain fixtures. Deadline fixture uses explicit UTC to match its entered local times. Logs: `data/tmp/series-publisher-regression.log`, `data/tmp/series-browser-review.log`. These scoped acceptances do not establish full-objective completion. Remaining: batch/settings/scene boundary regression, Studio parity and scheduling audit, real writer/voice/render and live-account acceptance. Next: requirement-by-requirement audit and remaining local feature gaps.

### Studio parity/calendar audit fixes

**IMPLEMENTED:** shared creative defaults propagate into existing Studio requests and profile/episode editors; source/tag/duration/ending controls added. Writer context excludes publishing/routing fields and duplicate supplied narration. Publishing date changes resolve the exact saved profile revision's calendar. Three focused propagation/inheritance/API checks passed, plus syntax checks. Expanded controls need browser revalidation. Full requirement evidence and remaining gaps now live in `docs/storyline-autopilot-acceptance.md`; the original scope is retained.

### Remaining workflow audit — 30 Nov

1. Current phase: approved Hindi Kahani episodes reach ordinary publishing drafts. Acceptance: canonical package metadata test and existing signed-in fake worker → exact Day review → post-defaults → prepare-post, including checksum/disclosure fences. Evidence in `docs/storyline-autopilot-acceptance.md`. Out of scope: live writers/uploads, audio/render changes.
2. Next phase: the existing Media tools destination exposes the promised music list/playback, upload and voice previews, using existing endpoints and shared controls. Acceptance: signed-in browser follows the Batch link, uploads/streams a fixture and previews a fixture voice; Studio selections still submit correctly. No parallel library or synthesis implementation.
3. Then audit series production/manual/deadline handoff and finish remaining relevant regression after changes settle. Real-provider artifact acceptance remains separate and requires the existing named-call approval where applicable.

### Missed-day recovery phase — 30 Nov

Outcome: a dashboard-configurable choice to resume persisted missed production dates one scheduler cycle at a time, or retain skip behavior with an explicit skipped-date report. Saving only this choice must preserve the persisted due date. Acceptance: fake-clock multi-day restart, save/restart/hold/idempotency tests plus signed-in API/UI control propagation. Evidence: acceptance report. Out of scope: catch-up publishing, approval bypass, new generation/publishing services, paid calls.

### Explicit account-group destinations — 30 Nov

Outcome: choose the group's YouTube connection for new series while retaining legacy profiles' full saved destination set until an operator changes it. Acceptance: versioned filtered account snapshot, unchanged existing episodes, group identity fencing, and the signed-in profile form. Evidence: acceptance report. Out of scope: enabling Instagram, silently dropping a saved destination, new account models or live calls.

### Approved-final draft handoff phase — 30 Nov

Outcome: an opt-in series/episode preference queues ordinary local draft preparation only after exact Day-review approval. Existing publisher worker processes durable intents; restart/repeated ticks reuse one draft and retain operator text edits. Stale approvals/account identities or parked Instagram move to attention without a retry loop. Exact post review/arming remains mandatory. Acceptance: deterministic worker/SQLite tests (idempotency, stale/failure/frozen accounts, restart/settings override) and signed-in control/approval flow. Out of scope: automatic approval, live uploading, media code, a separate pipeline or renderer.
