# Claude assignment: reliable automatic live clipping

Assigned 25 November 2026. **NOT STARTED** until Claude confirms the worktree. Build the remaining feature. Hold commits for operator review: no merge, push, publication, paid calls or shared-stack restart.

## Workspace and ownership

- Branch: `feat/live-clipping-completion`.
- Reserved worktree: `/home/uditaswal/docker/tubeforge/tubeforge-live-completion`.
- Exact base: `d49f08530725afb291045589ac05feb06f5740aa`, the held live branch including its upload dependency. Create a separate worktree from this commit.
- Read AGENTS.md, docs/HANDOFF.md and docs/clip-live-handoff.md first. This assignment authorizes the live feature despite the primary HANDOFF focus.
- Own live_clips/, dedicated live API/UI, live DB models and tests. Keep shared registration/settings changes small and list them. Do not edit the primary plan/HANDOFF; deliver docs/clip-live-completion-handoff.md.
- Primary owns editor, revisions, source-job selection, review/QA/publishing gates and worker lifecycle. Do not modify those. Preserve the isolated clips/ boundary and existing gateway.

## Outcome and stages

A creator enables automatic moments for a Twitch stream. Crowd activity or an enabled local speech trigger saves one moment across restart. That moment can become a captioned clip without another AI selection call.

1. **Durable automatic moments.** Replace in-memory pending triggers with persisted source-time intervals, reasons and explicit states. Preserve post-roll across restart, merge overlapping triggers and make capture/job creation idempotent across crashes. Fence transitions; record gaps rather than pretending footage is continuous. Persist detector progress to prevent reconnect replay. Handle SQLite contention with bounded retry and honest delayed status, not swallowed failures or looser tests.
2. **Real Twitch chat reader.** Research current official platform documentation and implement a read-only adapter feeding the distinct-chatter detector. Handle duplicate IDs, reconnect, source-time mapping, bounded backlog and clean stop. One noisy user must not qualify as a crowd. If platform access requires credentials, complete the adapter and protocol-fixture coverage and record the real connection as BLOCKED. Never fabricate live proof or save tokens in artifacts. Kick remains explicitly unavailable.
3. **Actual local speech and captioned moments.** Exercise the real supported local transcriber, reusing installed models where available. Preserve word timing across segments and reconnects. Recording continues while transcription/encoding waits for the shared heavy-work lease. Missing dependencies, coverage gaps and failures must be visible. Render one captioned saved moment through the existing adapter/worker with an AI transport that raises if accessed. No new writer calls or approval bypass.
4. **Complete the live interface.** Expose opt-in chat/speech controls, actual availability, lag, held-back counts and reconnect/failure state. Every control calls its real API. Silent refresh preserves forms. Load the required design skill, reuse navy components and inspect signed-in screenshots at 390, 768 and 1440 px.

Each stage needs a short implementation plan, its user outcome, acceptance, evidence and exclusions before coding. Finish one stage at a time.

## Acceptance

- Kill after a stored trigger but before post-roll completes: restart produces exactly one capture/job with its reasons. Repeat crashes around artifact promotion and job creation.
- Test stale owners/fences, overlapping triggers, reconnect replay, disk pressure, pinned segments and transient DB locking. Recovery is bounded or reports failure.
- Chat protocol fixtures cover duplicates, one noisy user, a genuine distinct-user spike, reconnect and bounded backlog. Record any real connection separately; do not enable arbitrary creator monitoring on the shared stack.
- Use actual spoken-word audio for local speech acceptance, not tone stand-ins. Label synthetic fixture speech. Inspect the captioned output/contact sheet, listen, measure timing and run the clip QA profile. Retain source interval, word map, hashes and QA evidence.
- Under the shared heavy-work lease, recording continues and queued heavy work eventually finishes once. Coordinate through the existing lease; do not disrupt primary editor acceptance.
- After final fixes, run the complete affected live/upload/settings/boundary suite once. Fix relevant failures and report exact results. Earlier partial reruns do not prove a final green suite.

## Integration and limits

Reserve migration `20261125_0041`, descending from this branch's actual 0038 head; confirm the identifier is free. Primary 0039 and presets 0040 are on another lineage. Do not rewrite existing history or fabricate ancestry. Document actual heads and the eventual Alembic merge requirement.

Use isolated DB/recorder processes and disk-backed media storage, never host /tmp. Preserve leases, pinning, retention and disk budgets. Stalling limits belong in Settings with point-of-use override tests. No shared stack restart, external paid service or production account change.

Handoff: actual branch/worktree, base/final commits, changed/shared files, migration heads, exact checks, artifacts/screenshots, real-versus-fixture evidence and unresolved dependencies. Use IMPLEMENTED and VERIFIED honestly. Out of scope: primary integration, editor changes, publication, translation, analytics and broad refactoring.
