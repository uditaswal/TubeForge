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
| Named profile and paired accounts | Versioned profiles, account binding and identity-change fence; repository/API tests | Real account connections and full Instagram adapter integration |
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

1. Finish the orchestration/Studio parity audit against current code, including series-wide auto/manual behavior and Instagram protocol support.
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
