# Caption host recovery pickup

Status: **IMPLEMENTED** on feat/peakcut-clip-revisions after 90bbab6. Identify the pickup commit by its message: “Persist caption attempt outcomes before replying; pass 84 recovery and contract checks”. No release merge, push, shared deployment or live model call was performed.

Claude owns consolidation in the existing feat/clip-integration checkout at /home/uditaswal/docker/tubeforge/tubeforge-integration (last observed clean at 1c91518). Continue the full assignment in [the master task](claude-peakcut-finish-all-task.md); this document adds the focused host patch to that work. Do not recreate the old feature worktrees.

## Patch surface

- domain/clip_captions.py: optional immutable call_id; omission preserves previous serialization and identity. New typed InspectClipCaptionRequest.
- providers/content/clip_caption_receipts.py: private SQLite host receipt store beside the budget ledger. Commit unresolved before launch; commit validated, checksum-protected success before replying. No application migration.
- host_claude_runner.py and host_runner_protocol.py: read-only InspectClipCaptionV1; advertised caption_receipts capability; durable dispatch under existing clip/shared accounting.
- providers/content/clip_caption_runner.py: transform(request) remains the public entry point. Inspect first, reuse success free even at exhausted allowance, refuse failed/unresolved attempts. Original passthrough remains local.
- providers/content/clip_runner.py: expose read-only budget_status separately from require_budget; existing inspect_budget behavior remains unchanged for selection.
- Focused tests and documentation. No edits to Claude's worker, editor, renderer or migration files.

All affected existing code files are unchanged between e37478a and observed integration head 1c91518. Integrate the focused commit once, preserving the integration checkout's more recent HANDOFF and plan details during any documentation conflicts. Keep everything on the existing integration branch for operator review.

## Consumer behavior

The existing caption_request builder and transform(request) call in pipeline/clip_revision_runs.py remain compatible. The worker's saved caption_receipt still avoids the socket; a missing checkpoint after a successful host call now recovers the same stored result. Default request-identity keys are stable without changing Claude's builder.

Optional call_id supports an explicitly admitted new attempt. If used, save it immutably before dispatch and preserve it across restarts; never generate a fresh identifier on retry. A failed/unresolved attempt stops for inspection. A new identifier does not reset ledger counts or supply permission for another paid call. It is not a new automatic repair path.

Successful replay has usage={} and model_calls=0, with original_usage in provenance. Inspect returns not_found, not_started, unresolved, failed or succeeded. An unresolved launch never expires into retry eligibility. Only a proven pre-launch quota refusal can return to not_started. Changed input/model/prompt resources and corrupted saved outcomes fail closed.

## Validation and remaining acceptance

Final run: **84 passed in 28.46 seconds**:

```bash
PYTHONPATH=src scripts/with_disk_tmp.sh /home/uditaswal/docker/tubeforge/Youtube_Video_Producer/.venv-benchmark/bin/python -m pytest tests/test_clip_caption_receipts.py tests/test_clip_caption_contract.py tests/test_clip_budget_preflight.py tests/test_clip_runner.py tests/test_clips_boundary.py -q
```

These tests use fake model calls, actual socket pairs, SQLite concurrency and a child process exiting after launch. They cover lost replies, persistence failure, crash recovery, source/runtime binding, result integrity, failed-output evidence and no additional accounting on cached replay at quota. The first run exposed one hidden diagnostic; it was fixed before the final green run.

Claude should prove its integrated worker checkpoint/restart behavior with this patch, rerun the relevant combined tests, and retain actual caption/render evidence required by the master task. Preserve phrase intervals; do not invent translated-word timing. Fluent language review and real signed-in workflows remain outstanding. The original data, selection, thumbnail, rights and approval gates stay authoritative.

At later authorized deployment, install matching host/worker code and restart the host runner; require caption_receipts=clip-caption-receipts-v1 before paid transformation. Inspect any legacy in-flight caption attempt first: absence from the new store cannot rule out a launch by older code. This implementation has made no live caption calls and does not authorize deployment or paid acceptance.

## Combined host/worker recovery check (26 November)

Two additional cross-branch checks passed in 43.25 seconds against integration 1c91518 plus primary host patch 97dcc15. A temporary source overlay symlinked Claude's package and replaced only the six host/domain/transport modules listed above; neither checkout was merged or modified. Evidence and exact module/test hashes: artifacts/review/caption-combined-check/evidence.json; output: tests.log in that folder.

The first check interrupts after a successful actual socket/host exchange but before the worker saves caption_receipt. With no budget remaining, the resumed worker fetches the existing host success, saves the checkpoint and finishes its fixture revision with one total fake CLI invocation, no new ledger rows and unchanged original-final bytes. The second seeds an unresolved host attempt and proves the consumer fails validation without preparation, rendering or a CLI invocation.

The regression file is tests/test_clip_caption_host_worker_recovery.py. It runs normally once the caption consumer is integrated; on the primary-only branch it skips explicitly because pipeline/clip_caption_plan.py is supplied by Claude. The first experiment used PipelineInterrupted, which the clip gateway correctly treated as an ordinary provider exception. The final checks simulate process death with BaseException so normal error conversion cannot hide the interruption. All invocations, rendered media and quality results in this fixture are fake. These checks prove recovery wiring, not actual media quality, translation quality or production restart/deployment.

After integrating both patches, run this test file with the normal project pytest command. Claude still owns the broader combined suite and real-workflow acceptance in the master assignment.
