# Claude assignment: creator presets and posting copy

Assigned 24 November 2026. Status **NOT STARTED** until Claude creates the worktree. Implement a feature users can operate; a schema-only delivery is incomplete. Hold every commit for operator review; do not merge, push, publish or restart the shared stack.

## Workspace and ownership

- Branch: `feat/clip-creator-presets`.
- Reserved worktree: `/home/uditaswal/docker/tubeforge/tubeforge-presets` (not created by the primary agent).
- Base: `06844ac` on `feat/peakcut-clip-revisions`. This includes the reviewed migration foundations, without the primary agent's uncommitted source/restoration work.
- Create your worktree from that exact commit; do not work directly in the primary checkout or reuse the live/upload/export branches.
- Read AGENTS.md, docs/HANDOFF.md, docs/clips.md and docs/peakcut-adoption-plan.md first. This assignment authorizes the preset/copy work even though HANDOFF's main focus is the editor.
- Reserve migration `0040`, descending from `20261124_0039`. Confirm it is still free before adding it. Upload/live migration 0037–0038 remains on held branches; do not import it or rewrite migration history.

The primary agent owns source restoration, trim/caption/framing execution, clip revision admission and worker lifecycle, revision selection, thumbnails and rights/publishing eligibility. Do not edit clips/, pipeline/clip_runs.py, pipeline/clip_edits.py, clip review gates or worker code. Put your implementation in dedicated preset/copy modules. Keep shared registration, request-field, model and Clips-form changes small and enumerate them in the handoff. Do not edit the primary plan/HANDOFF ownership queue; deliver your own handoff.

## User outcome

A creator saves their usual clipping choices, selects a preset when starting a recording, overrides one choice for that run, and later edits posting title/description/tags without rendering the video again. Editing or archiving the preset must never change an existing job.

First inspect the existing Publishing copy controls and data model. Reuse them; do not create a second competing metadata editor or approval system.

## Deliver in coherent stages

1. **Persistent creator presets.** Authenticated create/list/edit/duplicate/archive operations with stable IDs, owner checks, version checks and validation. Start with supported Clips inputs: clip count, maximum duration, captions on/off and guidance. Resolve omission versus explicit override correctly, including false/empty values. Reuse existing engine/editor contracts for caption-template/framing defaults if those can be fully wired; do not expose a control whose value does not reach execution. Never save source URLs, rights approval, paid-call allowance, secret values or account credentials as reusable defaults.
2. **Apply and freeze.** Add a preset picker to the existing Make clips form, a clear indication of per-run overrides, and a dedicated preset manager using the existing dark navy components. Persist the preset ID/version and full resolved input snapshot atomically with job creation. A queued job uses its snapshot after restart even if its preset is renamed, edited or archived. Global Settings limits remain authoritative; show validation errors rather than silently ignoring them. Document the small interface through which the primary editor can consume saved caption/framing defaults later.
3. **Posting copy.** Reuse the current Publishing title/description/tag editing path. Add reusable copy defaults/templates to presets and per-job overrides where missing. Limit template variables to explicit source/clip fields with a safe renderer and a preview. Posting copy is separate from burned-in hook/captions: changing a post title must make zero render/selection calls and keep video/thumbnail bytes identical. Preserve the existing exact video/thumbnail/rights review. A prepared draft must snapshot its metadata; later edits must trigger the existing stale-package/review behavior rather than silently changing a reviewed draft. Do not weaken the Day-review or clip-review gates.
4. **Finish the real interface.** Truthful loading, empty, saved, pending, stale-version and failure states; keyboard access; silent polling that preserves open forms and unsaved inputs. Inspect signed-in screenshots at 390, 768 and 1440 px. No decorative controls or success before the API commits.

## Acceptance evidence

- Auth/CSRF and cross-owner rejection; concurrent stale-version update; archive behavior; default/override resolution including false values.
- Two jobs from one preset, one explicit override, then change/archive the preset and reopen the database. Both job snapshots remain unchanged.
- Simulate job-creation failure and prove no partial preset snapshot/job is left behind.
- A source-clip job and a generated-video job retain their existing delivery gates. Missing/stale video, thumbnail or rights evidence still refuses draft preparation.
- Update post copy on a real saved clip: retain before/after video and thumbnail hashes, render/selection call counters, and reviewed draft metadata identity. Zero paid/model calls. Local fixtures and the primary branch's saved media may be read without modifying them.
- Focused API/service regressions, migration upgrade/downgrade and three signed-in viewport screenshots. Run the affected suite after the final fix; clearly label anything not exercised. Do not spend time repeatedly running unrelated broad suites.

## Delivery

Create `docs/clip-presets-handoff.md` on your branch with the actual worktree path, base/final commits, owned/shared files, schema head, API contracts, integration insertion points, exact tests/results, screenshot/evidence paths and unresolved issues. Distinguish IMPLEMENTED from VERIFIED. Commit with hooks. No merge or push.

No live Claude/Codex calls, paid APIs or publication are authorized for this assignment. Use recorded/fake responses and existing artifacts. Ask the operator only for a decision that genuinely blocks the feature; continue independent implementation meanwhile.
