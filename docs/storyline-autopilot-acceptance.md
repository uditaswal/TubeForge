# 30 November 2026: dev/spine reconciliation

## Done

- Work continues only on `codex/test-resource-review` in `/home/uditaswal/docker/tubeforge/Youtube_Video_Producer`. Snapshot branch `feat/storyline-series-snapshot` was not used or changed.
- Committed the previous series layer as `2498d55`; resolved the merge of dev's spine code as `9448793`, then merged the requested `94bec84` as `4492fdc`. The branch no longer builds on the stale base alone.
- Renamed migrations to `20261130_0043_story_profiles` (down `20261129_0042`) and `20261130_0044_delivery_visibility` (down `20261130_0043`); one Alembic head.
- `StoryProfile.profile` is `Literal["standard", "kahani"]`. Profiles validate against `registry.for_batch_profile`, copy the selection onto every episode, and force Hindi for Kahani. No series builder hard-codes `video_style='story'`.
- Series profiles link existing account groups via `account_group_id` / `social_accounts.group_id`; exact account identities remain immutable episode snapshots. No new account identity model.
- Removed `api/audio_library_ui.py`. Batch links to the existing Studio media controls; metadata selection delegates to `music_library.catalog` (including its existing tier/ranking rules). No audio/timing/mixing/mastering/render implementation was added.
- Preserved exact artifact/post approval. Instagram adapter and worker activation are unchanged and remain parked. Kahani's existing read-only script-review protection is retained.
- Dev's branch-name guard now has one explicit exception for the operator-requested `codex/test-resource-review`; all commit hooks stay enabled.

## Commands and results

- `scripts/with_disk_tmp.sh .venv-benchmark/bin/python -m pytest -q tests/test_story_profiles.py tests/test_render_spine.py -k 'profile or registry'` — **13 passed, 15 deselected**, 7.25 s (includes Hindi Kahani routing and existing account-group binding).
- `scripts/with_disk_tmp.sh .venv-benchmark/bin/python -m pytest -q tests/test_batch_fixes.py -k delegates_to_existing_library` — **1 passed, 10 deselected**, 1.52 s.
- `PYTHONPATH=src .venv-benchmark/bin/python -m alembic heads` — **20261130_0044**, single head.
- Temporary SQLite script: upgrade to 0042, seed sentinel, upgrade 0044, downgrade 0042, re-upgrade 0044 — **PASS**; sentinel preserved, expected columns/tables present, integrity `ok`, no foreign-key violations. Durable equivalent: `tests/test_story_profile_migrations.py`.
- `scripts/with_disk_tmp.sh .venv-benchmark/bin/python -m pytest -q tests/test_story_profile_migrations.py` — **1 passed**, 2.02 s.
- Python compile checks passed for reconciled API, models, request builder and import tests. Pre-commit secret/large-file/conflict/branch/message checks passed on merge completion.

## Left

- Remaining merged-base regression is recorded below. The expanded signed-in profile/group/Kahani/backlog browser workflow passed; screenshots were inspected at three widths.
- Old theme-selection tests now exercise shared-library semantics; validate any remaining series request options against registry capabilities. Kahani revisions now queue through its existing generation contract and preserve its frozen source policy; manual package editing remains disabled. Fixture-backed browser verification passed; real-provider acceptance remains pending.
- Finish the series-wide automatic preparation/reviewed dispatch orchestration; a preference is not authorization for unseen posts. Retain exact approvals.
- Real Hindi Kahani/profile end-to-end artifact acceptance is outstanding. No live uploads, paid calls, deployment, merge to main or remote push occurred.

## Preserved local files

The initial merge was blocked by pre-existing untracked `reels/rani-lakshmibai/`. Its original contents were preserved intact at `data/tmp/pre-dev-merge-rani-lakshmibai/` before taking dev's tracked version. No user reel files were deleted. Keep this backup until compared/reviewed.

---

# Storyline autopilot acceptance audit

Current objective remains active. This is an evidence checklist, not a replacement for the full requested scope. Overall status: **IMPLEMENTED** in part.

| Requirement | Current evidence | Remaining acceptance |
|---|---|---|
| Named profile and paired accounts | Versioned profiles, account binding and identity-change fence; repository/API tests | Real configured account acceptance; Instagram adapter work stays parked |
| Select/upload/listen to background audio; preview voices | Signed-in browser exercised upload, streaming and fixture voice preview at three widths | Real configured narrator and catalogue playback acceptance |
| Supply/select scripts and AI guidelines | Pending episode script/editor, exact/assist modes, existing revision tools | Real writer output and creative review |
| Ask AI to edit a script | Authenticated durable revision queue; same provider/stage/source packet; fixture worker returns to script review; browser queues it | Real writer-backed revision and review |
| Existing Studio features | Shared Studio request validation and registry-selected production profile; added audience, visual source/style, credits, mascot, watermark, thumbnail guidance, sources/tags/length/ending controls | Expanded controls inspected in the merged-base browser; inspect remaining Studio capabilities before calling parity complete |
| Existing pipeline extension | Existing batch/topic/job/worker/asset/publisher paths reused; no second renderer or uploader | Real job from profile through reviewed final |
| Ordered episode scheduling | Numbered profile calendar, duplicate checks, queue ordering and public predecessor fence; SQL/API checks | Real multi-episode sequence; late/partial delivery recovery and resource-buffer audit |
| Auto/manual upload controls | Exact-draft deadline arm/cancel and metadata edit invalidation tested in SQLite and browser | Whole-series automation still requires exact approvals/arming; inspect the remaining orchestration gap without weakening approval rules |
| Description selection and deadline fallback | Saved description/tag snapshots, draft edits and deferred ordinary submit; 31 publisher regressions pass | New profile calendar/date UI and full deadline-to-delivery smoke |
| Editable dashboard configuration | Profile settings and runtime revision cap; override propagation tests | Final settings/UI regression and documentation consistency |
| Platform publication | Fake-backed publisher group: 31 passed | Instagram adapter still unsupported by worker; neither live account/upload verified |
| Validation/handoff | Full temporary migration chain and round trip; isolated signed-in browser; scoped regressions | Remaining regression groups, real artifact QA, reviewable commit and branch/worktree handoff |

## Next actions

1. Finish the orchestration/Studio parity audit against current code, including series-wide auto/manual behavior; keep Instagram protocol activation parked.
2. Implement missing local behavior through existing services; keep new execution limits visible in dashboard settings.
3. Run remaining relevant batch/settings/scene regression once that coherent coding stage settles.
4. Retain the inspected three-width browser evidence; repeat only when a changed workflow needs new coverage.
5. Prepare a concrete real-provider/artifact acceptance run under existing operator authorization rules; keep live publication separate.

Already accepted tests should not be repeated unless source changes or unresolved coverage justify it. Never treat fixture media, private upload receipts or a copied AI prompt as proof of real public delivery or creative acceptance.

## Kahani script revision integration (30 Nov)

**IMPLEMENTED:** the existing revision action validates Kahani's distinct saved plan/package, preserves the captured source policy and effective request, and queues the same registry-selected Kahani worker. Original artifacts are retained; new script and final approvals are required. No voice/timing/mix/master/render code changed. Standard episode voices are no longer accidentally restricted by a duplicate merged field; Hindi voices are validated against the existing Kahani schema. Instagram stays parked.

Commands/results:
- `scripts/with_disk_tmp.sh .venv-benchmark/bin/python -m pytest -q tests/test_ai_script_revision.py -k kahani_revision` — 1 passed, 4 deselected (3.73 s), prior to adding source-policy preservation; expanded worker test below validates that correction.
- `scripts/with_disk_tmp.sh timeout 120s .venv-benchmark/bin/python -m pytest -q tests/test_kahani_worker_review.py -k True` — 1 passed, 1 deselected (21.54 s), outside sandbox; fixture writer/producer, signed-in API, fresh exact-script approval and Day review, no real media or external calls.
- `scripts/with_disk_tmp.sh .venv-benchmark/bin/python -m pytest -q tests/test_story_profiles.py -k voice_choices` — 1 passed, 9 deselected (1.19 s).
- Python/JavaScript syntax and whitespace checks passed.

Left: verify the Kahani revision button in the merged-base browser workflow; finish series-wide preparation/reviewed-dispatch orchestration and real artifact acceptance.

Final revision selection after error-mapping changes: `scripts/with_disk_tmp.sh .venv-benchmark/bin/python -m pytest -q tests/test_ai_script_revision.py` — **5 passed**, 3.04 s.

## Reviewed series backlog dispatch (30 Nov)

**IMPLEMENTED:** Batch plans now loads a selected profile's prepared automatic-dispatch drafts, shows exact video/account/text/times, and arms explicitly selected reviewed drafts together. Uses the existing deadline service/publisher; no new uploader or pipeline. Exact review identities are checked in one transaction before any grant is written. Saved profile timing is used; public YouTube confirmation is explicit; Instagram remains parked and is rejected by this action. Individual manual controls remain available in Publishing. The runtime batch limit is visible/editable in Settings and has override propagation coverage.

Commands/results:
- `scripts/with_disk_tmp.sh .venv-benchmark/bin/python -m pytest -q tests/test_publication_deadline.py` — **9 passed**, 2.17 s; includes single dispatch, stale grant/cancellation, metadata invalidation, SQL release fence and atomic series selection/settings override.
- `scripts/with_disk_tmp.sh timeout 120s .venv-benchmark/bin/python -m pytest -q tests/test_publishing_schedule_api.py` — **1 passed**, 13.27 s outside sandbox; auth/CSRF/stale exact review, bulk arm and existing manual pending controls, fake backend only.
- JavaScript syntax, Python compile and whitespace checks passed. Browser acceptance for the new panel passed below.

Left: automatic future-episode preparation and reviewed-draft handoff still need an end-to-end audit; real Kahani artifact acceptance remains outstanding. Bulk authorization does not approve unseen future videos.


## Merged-base browser acceptance (30 Nov)

**VERIFIED** for the isolated fixture-backed dashboard workflow only. Command:

```sh
TUBEFORGE_SERIES_BROWSER=1 TUBEFORGE_SERIES_BROWSER_EVIDENCE=data/tmp/series-spine-browser-review scripts/with_disk_tmp.sh timeout 180s .venv-benchmark/bin/python -m pytest -q tests/test_story_profiles_browser.py
```

Result: **1 passed in 136.00 s**, outside the sandbox. The test creates an existing account group/YouTube connection, selects Hindi Kahani, imports and edits an episode, edits a draft description, arms/cancels a single deadline, arms an exact reviewed series selection, and queues a Kahani script revision through the signed-in APIs. No writer, uploader or paid provider is called.

Inspected `desktop.png`, `tablet.png`, `phone.png` and `backlog-*.png` through the profile and delivery contact sheets in `data/tmp/series-spine-browser-review/`: readable labels and controls, wrapped approval text, no sideways overflow at 1440/768/390 px. The fixture video is intentionally non-playable; its blank player is **not** playback or creative-quality acceptance. Browser/server cleanup passed; no task-owned browser profile remained.

Capability limits retained for review: the existing Kahani request builder clears `music_track`; selected library beds are not proven integrated into Kahani. Profiles may snapshot Instagram connections, but Instagram dispatch remains parked; a required Instagram destination can therefore hold the series predecessor fence. Resolve that as an explicit destination decision, never a silent omission. No audio or renderer code was added to work around either gap.


## Bounded merged regression (30 Nov)

```sh
scripts/with_disk_tmp.sh timeout 180s .venv-benchmark/bin/python -m pytest -q tests/test_story_profiles.py tests/test_story_profile_migrations.py tests/test_batch_fixes.py tests/test_batch_plans.py tests/test_batch_automation.py tests/test_kahani_batch_request.py tests/test_batch_ui_runtime.py
```

**IMPLEMENTED**, acceptance incomplete: exited **124** at 180 s with **44 passing indicators**, no reported failure, and no final pytest summary. Log: `data/tmp/series-merged-regression.log`. Host observation near timeout: I/O pressure `some avg10=37.85`, memory pressure `some avg10=0.01`, MemAvailable about 1.7 GiB. The full selection is not accepted and was not restarted. Remaining batch automation/Kahani/UI regression needs a later bounded run; earlier individual passes and browser evidence remain scoped as recorded above. No full suite was run.

Changed request/library tests were verified separately without restarting that group: `scripts/with_disk_tmp.sh timeout 45s .venv-benchmark/bin/python -m pytest -q tests/test_batch_fixes.py` — **11 passed**, 3.92 s (two existing Starlette 422 deprecation warnings). Log: `data/tmp/series-library-regression.log`.

## Kahani reviewed publishing handoff (30 Nov)

**VERIFIED** for the fixture-backed handoff. Fixed two gaps exposed by expanding acceptance: standard `ContentPackage` coercion rejected canonical Kahani packages, and Kahani did not save the durable disclosure checkpoint required by the publisher. Draft preparation now reads canonical Kahani metadata, retaining retelling notes/disclosure/sources; the worker writes the existing checksum-bound disclosure before final readiness using the frozen source policy and existing ownership fences. Exact Day review and exact-post permission remain required. No media implementation changed.

- `scripts/with_disk_tmp.sh timeout 45s .venv-benchmark/bin/python -m pytest -q tests/test_kahani_publishing_handoff.py` — **2 passed**, 1.58 s; canonical metadata, existing draft service, saved dispatch preferences, stale review and checksum refusal.
- `scripts/with_disk_tmp.sh timeout 120s .venv-benchmark/bin/python -m pytest -q tests/test_kahani_worker_review.py -k True` — **1 passed, 1 deselected**, 20.59 s outside sandbox; existing fake writer/producer, real signed-in APIs and content-addressed staging, fresh script approval → exact Day review → defaults → prepared draft. Media probing/QA use fixtures; no upload or live writer call. Log: `data/tmp/series-kahani-handoff.log`.

Next phase: repair Media tools' missing preview controls and upload handler through existing UI/endpoints, then finish the remaining regression/audit. Production artifact acceptance remains outstanding.


## Shared Media tools acceptance (30 Nov)

**VERIFIED** for the signed-in local-fixture workflow. Fixed the Batch link landing on a page with upload controls but no selectors/previews, and removed a dangling upload-handler reference to a nonexistent checkbox. Media tools now reuses the existing Studio voice/music selectors and handlers; explicit form association retains selections when returning to Studio. There is no duplicate library, voice synthesis or media pipeline implementation.

Command: `TUBEFORGE_SERIES_BROWSER=1 TUBEFORGE_SERIES_BROWSER_EVIDENCE=data/tmp/series-media-browser-review scripts/with_disk_tmp.sh timeout 240s .venv-benchmark/bin/python -m pytest -q tests/test_story_profiles_browser.py` — **1 passed**, 35.33 s, outside sandbox. Covers actual fixture WAV upload through ffprobe/catalogue, music streaming/player readiness, fixture voice endpoint/playback, retained `FormData` selections, and the existing exact-draft/revision controls. Initial run passed media actions then failed because a draft was seeded after its dashboard document loaded; fixture reload fixed that setup issue. No production gate was relaxed.

Inspected `media-desktop.png`, `media-tablet.png`, `media-phone.png` through `media-contact.jpg` in `data/tmp/series-media-browser-review/`: controls/text readable, audio player fits at 390px, upload success visible, no sideways overflow at 1440/768/390px. Voice synthesis is stubbed and the WAV is a test fixture; real Hindi narrator/music integration remains unproven.

## Remaining orchestration audit (30 Nov)

- Automatic generation is already wired through the existing scheduler and Batch automation controls. Exact approval currently still requires a separate explicit prepare-post action; add an opt-in, restart-safe approved-final-to-draft handoff through the existing service. Do not arm unseen drafts or infer exact-post permission.
- Multi-day scheduler downtime currently submits its oldest persisted target then advances beyond now, potentially skipping intervening production days. Expose missed days/recovery or implement bounded refill without a publication burst.
- Explicit YouTube-only destination selection is needed for a group also containing parked Instagram; never silently omit a required destination.
- Keep the existing Kahani music capability limit visible; user forbids adding media/render implementations in this change.

## Active episode identity and end-of-stage regression (30 Nov)

**VERIFIED** for local repository/fence behavior: regeneration archives no longer occupy series numbers or replace current predecessors; pending edits reject another active episode's `(series_id, episode_number)` inside the compare/update transaction. Duplicate active predecessors fail closed. Three focused regressions passed (1.77 s); a test fixture was corrected to use the stored legacy-compatible snapshot rather than a model dump containing omitted null fields.

End-of-stage command: `scripts/with_disk_tmp.sh timeout 120s .venv-benchmark/bin/python -m pytest -q tests/test_story_profiles.py tests/test_story_profile_migrations.py tests/test_batch_fixes.py tests/test_batch_plans.py tests/test_batch_automation.py tests/test_kahani_batch_request.py tests/test_series_release.py tests/test_kahani_publishing_handoff.py` — **60 passed**, 7.66 s, two existing Starlette 422 deprecation warnings. Initial run: 59 passed and one stale assertion expected routing fields in writer notes; updated it to verify creative-only notes while existing assertions prove Kahani request/registry routing. No production behavior was relaxed to pass a test. Log: `data/tmp/series-local-handoff-regression.log`.

Next: explicit/restart-safe approved-final draft preparation, missed-day production recovery, explicit parked-platform destinations, then real-provider acceptance under the existing authorization contract. The full objective remains active.

## Missed-production recovery (30 Nov)

**VERIFIED** for scheduler/repository and signed-in API/DOM behavior. Batch plans → Overnight production now offers **Resume missed production days after downtime** (off for existing plans). Enabling it preserves the persisted due date when the time/zone/offset are unchanged; each scheduler cycle resumes one saved target date. Leaving it off records skipped production date ranges in the durable last-run report and displays a plain-language warning. Recovery never approves or publishes posts. The run records its UTC scheduled instant independently of the run key, avoiding host-timezone interpretation of SQLite's naive datetime values.

- `scripts/with_disk_tmp.sh timeout 45s .venv-benchmark/bin/python -m pytest -q tests/test_batch_automation.py -k 'missed_production or skip_policy'` — **2 passed, 11 deselected**, 1.86 s after correcting the persisted UTC anchor (initial tests exposed repeat-day behavior).
- `scripts/with_disk_tmp.sh timeout 45s .venv-benchmark/bin/python -m pytest -q tests/test_batch_automation.py` — **13 passed**, 3.77 s; includes hold, lease/restart recovery, idempotency, no implicit approvals and episode identity guards.
- `scripts/with_disk_tmp.sh timeout 90s .venv-benchmark/bin/python -m pytest -q tests/test_batch_ui_runtime.py -k automatic_production_settings_and_hold` — **1 passed, 2 deselected**, 12.74 s outside sandbox; real authenticated API/CSRF with JS/DOM control propagation. Log: `data/tmp/series-recovery-ui.log`.

Remaining local work: opt-in idempotent approved-final → publishing-draft handoff and explicit destination selection for account groups containing parked Instagram. Real Hindi voice/music and full series artifact acceptance remain unverified. Do not treat recovery or a profile preference as exact-post permission.

## Explicit group destinations (30 Nov)

**VERIFIED** for profile persistence and the signed-in form: optional `group_platforms` filters connections from the existing account group; new form defaults visibly to YouTube only, legacy saved profiles retain all saved platforms until explicitly changed. No Instagram activation or silent destination removal. A new revision snapshots only the selected connection identities; old revisions/episodes remain unchanged.

- `scripts/with_disk_tmp.sh timeout 45s .venv-benchmark/bin/python -m pytest -q tests/test_story_profiles.py -k group_platform_choice` — **1 passed, 10 deselected**, 1.37 s.
- `TUBEFORGE_SERIES_BROWSER=1 TUBEFORGE_SERIES_BROWSER_EVIDENCE=data/tmp/series-destinations-browser-review scripts/with_disk_tmp.sh timeout 180s .venv-benchmark/bin/python -m pytest -q tests/test_story_profiles_browser.py` — **1 passed**, 38.11 s outside sandbox. Creates a group with both fake connections, selects YouTube only, verifies saved YouTube-only IDs, then exercises existing editor/media/deadline/revision workflow. Captured at 1440/768/390 px with no overflow; inspected phone destination control. Log: `data/tmp/series-destinations-browser-review.log`.

## Opt-in approved-final draft handoff (30 Nov)

**VERIFIED** for local fixture-backed orchestration. Versioned profile/episode `prepare_draft_after_review` defaults off. Exact Day-review approval persists a durable intent with frozen destinations; rejection/regeneration removes it. The existing publisher worker processes a bounded set of pending intents through `DayReviewCrosspost`/`ManualPublishService`. Existing unique delivery identities fence duplicate creation; restarts reuse matching posts and retain edited text. Frozen account identities are checked again in the draft transaction. Missing identities, changed approvals and parked Instagram stop in attention without an automatic retry loop. No draft is armed or submitted by preparation. Day review reports pending/prepared/attention; Publishing keeps the existing manual/deadline controls.

Pending episode editing now permits an explicit subset of that episode's saved connections; it cannot introduce a new account identity. Unavailable saved choices are labelled, so the operator can remove them explicitly instead of silently losing a destination.

- `scripts/with_disk_tmp.sh timeout 45s .venv-benchmark/bin/python -m pytest -q tests/test_reviewed_draft_preparation.py tests/test_story_profiles.py` — **14 passed**, 3.25 s; includes runtime limit override propagation, bounded work, stale intent fencing, attention/no retry and explicit group snapshots.
- `scripts/with_disk_tmp.sh timeout 120s .venv-benchmark/bin/python -m pytest -q tests/test_kahani_worker_review.py -k True` — **1 passed, 1 deselected**, 20.63 s outside sandbox. Signed-in fake worker/revision/script approval/Day review → automatic local draft creation → crash before acknowledgement → metadata edit → restart reuse with edit retained; exactly one unsubmitted draft. No live providers or uploads. Log: `data/tmp/series-auto-prepare-worker.log`.
- End-stage regression: `scripts/with_disk_tmp.sh timeout 120s .venv-benchmark/bin/python -m pytest -q tests/test_reviewed_draft_preparation.py tests/test_story_profiles.py tests/test_story_profile_migrations.py tests/test_batch_fixes.py tests/test_batch_plans.py tests/test_batch_automation.py tests/test_kahani_batch_request.py tests/test_series_release.py tests/test_kahani_publishing_handoff.py tests/test_publication_deadline.py` — **76 passed**, 11.50 s, two existing 422 deprecation warnings. Log: `data/tmp/series-preparation-regression.log`.
- `TUBEFORGE_SERIES_BROWSER=1 TUBEFORGE_SERIES_BROWSER_EVIDENCE=data/tmp/series-auto-prepare-browser-review scripts/with_disk_tmp.sh timeout 180s .venv-benchmark/bin/python -m pytest -q tests/test_story_profiles_browser.py` — **1 passed**, 30.01 s outside sandbox. Profile opt-in persists, imported editor checkbox and saved-destination selector work, existing media and exact-post controls pass. Three-width screenshots have no overflow; inspected the phone opt-in and its explicit no-upload help. Initial test checked a native option before waiting for the async dialog; fixed the test wait/selector assertion. Evidence folder as above.

## Operator-approved remaining media scope (30 Nov)

The operator explicitly approved the narrow existing-adapter/Hindi-preview changes and one local acceptance render proposed in `docs/storyline-media-boundary.md`. This reopens only that integration scope; no paid calls, live uploads, new audio/render algorithms, or permission bypass. Next: implement that approved wiring through existing shared media, then run the one real local Hindi Short acceptance. The full goal remains active and real music/Hindi playback remains unaccepted until proved.
