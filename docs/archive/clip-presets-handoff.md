# Clip creator presets — handoff

Branch `feat/clip-creator-presets`, worktree `/home/uditaswal/docker/tubeforge/tubeforge-presets`. **Not merged, not pushed.**

- **Base:** `c9c618e` (the child of `06844ac` that adds `docs/claude-creator-presets-task.md`; `06844ac` itself does not contain the task file). Everything in `06844ac` is therefore present.
- **Feature commit:** `41acb55`; the final commit is the one that adds this document (see `git log`).
- **Schema head:** `20261125_0040` (down_revision `20261124_0039`). Migrations 0037–0038 (uploads/live) are not imported. Upgrade and downgrade round trip are tested.

## Status

| Stage | Status | Evidence |
|---|---|---|
| 1 Persistent presets (create/list/edit/duplicate/archive, owner + version checks, validation) | **VERIFIED** (API + service tests, concurrent-edit race test) | `tests/test_clip_presets.py` |
| 2 Apply and freeze (picker, override indication, manager page, atomic snapshot) | **VERIFIED** for API/DB behavior and three-width signed-in browser checks; the real *Make clips* click was exercised in a browser with the Claude-runner button gate bypassed (no runner exists in the sandbox) | screenshots below |
| 3 Posting copy (templates, per-clip override, effective copy in the existing Publishing suggestion, stale report) | **IMPLEMENTED + tested**; the live Publishing panel was driven in a browser on a real tiny clip. Not exercised against a real saved primary-branch clip (none available on this host) | tests + `publishing-copy-controls-1440.png` |
| 4 Interface states (loading, empty, saved, pending, stale, failure; keyboard; silent polling) | **VERIFIED** in browser: poll kept unsaved input, Tab order, no sideways scroll at 390/768/1440, no console errors except the intended 409 | script output in "Evidence" |

Not exercised: a live Claude/Codex call (none made), real upload/publish (none), shared-stack restart (none), draft preparation against a real connected account (the stale report was tested with hand-inserted draft rows; account/rights gates were not touched).

## What the operator gets

* `/clip-presets` (linked from Clips): save usual choices — clips, longest clip, captions on/off/not set, AI guidance — plus posting-copy templates (title, description, tags). Edit, duplicate, archive, show archived. Stale edits are refused with a "Reload the latest version" button.
* **Make clips** has a *Preset* picker. Choosing one fills the fields; editing any field marks it "changed for this run" and only those fields are sent explicitly. The note under the picker names the preset/version and each overridden field. A preset that changed (or was archived) after you picked it is refused with a clear message, never silently applied.
* Publishing panel (existing "Upload-ready package"): for a clip, title/description/tags arrive as **generated → preset template → this clip's saved override** and a status line says which. *Save as this clip posting copy* / *Use preset or generated copy* persist or clear the override; saving never renders, selects or calls a model.

## Resolution rules

Per input: explicit value sent with the run (including `false`, `""`) > preset value > system default (3 clips, 60 s, captions on, no guidance). Implemented via the request model's `model_fields_set`. The Settings cap (`clips.max_clip_seconds`) is enforced when a preset is saved **and** when it is applied (refusal with the numbers, no silent clamp). Never stored in a preset: source URLs, rights approval, paid-call allowance, credentials (unknown keys are refused).

## Freezing

`create_job` runs `JobRepository.create(..., transaction=session)` and inserts the `clip_job_presets` row in the same transaction. The row holds the resolved inputs, per-field provenance (`run`/`preset`/`default`) and the preset's name/version/defaults/copy templates at that moment. The job itself already runs from its own frozen `request_json`; presets are read only at creation. Posting-copy templates are read from the **snapshot of the source job** (found through the child job's `clip_of`), never from the live preset.

## Files

New (owned here): `src/tubeforge/pipeline/clip_presets.py` (service, validation, renderer), `src/tubeforge/api/clip_presets_api.py` (routes, manager page, picker markup/script), `src/tubeforge/db/clip_presets.py` (3 tables), `migrations/versions/20261125_0040_clip_creator_presets.py`, `tests/test_clip_presets.py`, this document.

Shared files changed (kept small):

1. `src/tubeforge/api/clips_ui.py` — `ClipJobRequest` gains optional `preset_id` / `preset_version`; picker HTML/script import and insertion; the form payload goes through `presetPicker.attach(...)`; `POST /api/clip-jobs` now passes the signed-in owner (`create_clip_job(body, owner)`).
2. `src/tubeforge/api/app.py` — `make_preset_clip_job` (replaces the lambda given to `register_clips_routes`), `clip_copy`, registration of the preset routes, the clip branch of `publishing_suggestion` (returns effective copy + `copy_sources`, `copy_identity`, `override_version`), and a small clip-only button row in the Publishing package panel. `POST /api/source-clips` (non-UI) is unchanged and records no snapshot.

Not touched: `clips/`, `pipeline/clip_runs.py`, `pipeline/clip_edits.py`, clip review gates, worker code, `manual_publish.py`, `HANDOFF.md`, the primary plan.

## API contracts (all require sign-in; mutating calls require the CSRF header)

* `GET /api/clip-presets?include_archived=` → `{presets, variables, fields, max_clip_seconds}`; `POST /api/clip-presets` `{name, defaults, copy}` → 201 preset.
* `GET|PATCH /api/clip-presets/{id}` — PATCH needs `expected_version`; 409 on mismatch/archived, 404 for another owner. `POST .../duplicate`, `POST .../archive {expected_version}`, `POST /api/clip-presets/copy-preview {copy}`.
* `defaults` keys: `clip_count` 1–12, `max_duration_seconds` 10–900 (≤ Settings cap), `captions_enabled`, `guidance` ≤ 1000. `copy` keys: `title` ≤100 (template), `description` ≤5000, `tags` ≤30. Template variables: `{clip_title}`, `{clip_description}`, `{clip_duration}` only; anything else in braces → 422.
* `POST /api/clip-jobs` — adds `preset_id`, `preset_version`; response includes `preset` (the snapshot). 409 for stale/archived preset, 422 for out-of-range values.
* `GET /api/clip-jobs/{job_id}/preset` → snapshot. `GET|PUT /api/clip-jobs/{job_id}/post-copy` (`expected_version`; `title`/`description`/`tags` to set, `fields: [...]` to clear) → effective copy, `sources`, `override_version`, `copy_identity`, and `drafts[]` with `matches_current_copy` (YouTube drafts compared on title/caption/tags; prepared drafts are **never rewritten**, a new draft must be prepared to use new wording).

## Integration points for the primary editor (caption/framing defaults)

Caption template and framing were **deliberately not exposed**: their execution lives in primary-owned files, and a control whose value does not reach rendering would be decorative. To add them later: (1) add the key to `SYSTEM_DEFAULTS` / `validate_defaults` in `pipeline/clip_presets.py` and to `ClipJobRequest`; (2) carry the resolved value into the `ContentRequest` in `make_preset_clip_job.build` (`api/app.py`); (3) read it at render time from `request_json` (frozen) — `clip_job_presets.snapshot_json["inputs"]` is the audit record; (4) add the control in `clip_presets_api.py` (`_MAIN`, `gather`, `fill`) and the picker's `fields` map. Per-revision edits (primary `clip_revisions`) are untouched and independent of presets.

## Tests and evidence

* `tests/test_clip_presets.py` — 27 tests: auth/CSRF, cross-owner 404 on get/edit/archive/duplicate/apply, concurrent stale-version race (one 200, one 409), archive behavior, validation refusals (including secrets/URL keys), Settings cap at save and apply, false/0/empty overrides, two jobs from one preset (one overridden) unchanged after rename/edit/archive and a fresh DB connection, stale-version apply refused with no job created, simulated snapshot failure leaves neither job nor snapshot, template allowlist, posting-copy chain without media change (video/thumbnail SHA-256 equal, zero `ffmpeg` calls, only a `clip_post_copy_edited` event, no model client involved), suggestion endpoint using effective copy and the same thumbnail, draft snapshot unchanged while flagged stale, other-owner override refused, pages render, migration 0040 round trip.
* Regression (unchanged behavior): `tests/test_clips_api.py`, `tests/test_clips_boundary.py`, `tests/test_clip_rights_gate.py`, `tests/test_settings_reference_and_clip_limits.py` → 34 passed, 1 opt-in Chromium skip. Final run after the last code edit: `test_clip_presets.py` (27) + `test_clips_api.py` → 38 passed. `scripts/check_design.py` passes. Existing delivery gates (rights, stale/missing video/thumbnail evidence) were not modified and their tests are the evidence; no new draft-preparation test was added.
* Screenshots (git-ignored, local): `artifacts/review/clip-presets/` — `manager-list-{390,768,1440}.png`, `manager-edit-preview-{390,768,1440}.png`, `manager-stale-version-1440.png`, `clips-picker-override-{390,768,1440}.png`, `clips-queued-390.png`, `publishing-copy-controls-1440.png`. Browser run: 0 px sideways overflow at all three widths; 0 console errors except the intended 409; background polling kept unsaved typing; the queued job's snapshot recorded `max_duration_seconds` as `run` and the other three inputs as `preset`.
* Throwaway servers used ports 62877/62878 with temp databases; nothing touched the shared stack, `data/`, or the real runtime-settings file.

## Unresolved / for the operator

* Instagram copy is not templated separately: the description template feeds the shared caption field as before.
* The picker/manager use a 15 s / 10 s silent poll; the Make-clips button is still gated by the Claude runner status (existing behavior).
* Limits that are constants, not Settings: 50 active presets per owner and the field ranges above (validation ranges, not run-stalling limits).
* A job created through `/api/source-clips` (no preset form) has no snapshot row; `GET .../preset` returns 404 for it.
* Preset audit events are recorded under the pseudo job id `clip-presets`.
