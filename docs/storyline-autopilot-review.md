# Storyline profiles and autopilot: architecture review

Reviewed 29 November 2026 on `codex/test-resource-review`, base `078ad7e`, in `/home/uditaswal/docker/tubeforge/Youtube_Video_Producer`.

This is a source-code review and implementation proposal, not a deployed feature. Proposed implementation: **NOT STARTED**. No tests, renders, account connections or publishing calls were run. Runtime readiness and other branches have not been revalidated. This document specifies the series extension; the publishing design remains the overall status/contract owner.

## Product outcome

Create a profile named **Mahabharat Series**, connect one exact YouTube channel and one exact Instagram account, import the [90-episode slate](mahabharata-shorts-series-plan.md), select Hindi narration and the 2D Story renderer, choose three release slots per day, and enable preparation. The system keeps episodes in story order, prepares a bounded backlog, generates platform-specific metadata and delivers approved episodes at their slots.

90 source videos delivered to both accounts means **180 destination posts over 30 days**, assuming capacity, readiness and approval. It does not mean 180 different videos. A late or failed episode extends the calendar rather than silently skipping story content. More storylines can use the same profile later; the first version should have one active sequential storyline per profile.

“Autopilot” needs two separately visible permissions:

- **Automatic preparation:** plan, generate, validate and queue for review within limits. This does not authorize publication or bypass script/artifact decisions.
- **Automatic delivery of approved videos:** dispatch the exact approved asset and metadata at approved slots without another daily click.

Unattended public delivery of newly generated, unseen episodes is a different product mode. Current repository rules require exact-artifact approval and exact-post permission. A profile toggle cannot silently satisfy them. A future standing authorization would need an explicit operator policy change and a versioned, revocable grant covering accounts, scope, content/metadata constraints and expiry. This review does not grant that permission or change those rules. Batch approval can reduce clicks while recording a separate exact identity for every reviewed episode.

## What exists and what must change

| Area | Source evidence in this checkout | Required change |
|---|---|---|
| Connected accounts | `src/tubeforge/db/models.py`: `SocialAccountRecord` stores exact platform identity, encrypted credentials and readiness; `VideoDestinationIntentRecord` snapshots job destinations. | Add a named content profile linking existing account IDs; do not copy credentials into profiles. Keep channel voice identity separate from OAuth identity. |
| Batch intake | `src/tubeforge/batch_plans.py`: `BatchShort` has title, concept, sources, tags, channel and publish time, but no typed profile, episode sequence or prerequisite. | Add validated series/episode identities and revisions. Reject missing/duplicate ordering fields instead of silently ignoring them. Import the editorial slate through an explicit conversion, not an assumption that its table is executable batch input. |
| Import/job identity | `src/tubeforge/db/batch_plans.py`: topic key is `batch-` + short ID; job ID hashes only the short ID; cross-plan collision is a conflict. | Namespace stable IDs by series and episode, preserving legacy imports and existing jobs. Explicit revisions must not create accidental second posts. |
| Request construction | `src/tubeforge/scheduling/batch_requests.py::build_batch_request` uses manual review and Story style, and puts the brief into request context. `BatchPlanRepository.produce` does not pass destination IDs. | Resolve profile defaults once; freeze effective generation options and account destinations with the job. Bind episode context and approved source packet. Never infer platform routing from the `channel` voice string. |
| Production scheduler | `scheduling/batch.py::run_batch_schedule` selects a plan's episodes by `publish_at` day, has run leases and duplicate protection. `db/batch_automation.py` offers a daily trigger/day offset and a global hold. | Add a rolling production window, per-profile pause, capacity checks and durable missed-slot handling. Run completion means submission, not video completion. |
| Queue ordering | `db/repositories.py::claim_next` uses job creation order and a batch FIFO fence across batch work; batch listing uses creation time/ID. | Explicit episode dependencies and fair selection between profiles. Preserve one heavy generation at a time on this host. Queue order alone cannot enforce publication order. |
| Delivery scheduler | `pipeline/publication_schedule.py::default_slots` returns 13:00/19:00 IST; `api/publishing_schedule.py` schedules reviewed drafts with cadence/public confirmation. | Configurable three-slot profile calendar, slot reservations, per-account conflict checks and a real series calendar UI. Reuse cadence checks; migrate cadence lookup from mutable account display names to stable account IDs. Never automatically assert override/confirmation flags. |
| Metadata and review | `pipeline/manual_publish.py` validates platform metadata; `publication_batch_export.py` stages checksum-bound packages; account description defaults already exist. | Versioned templates plus episode overrides, separate YouTube tags and Instagram hashtags, deterministic rendering and immutable reviewed snapshots. Existing tags in a brief are not proof of delivery metadata propagation. |
| Publisher | Existing queue/executor track each destination, leases, retry and reconciliation; `docs/publishing-backend-review.md` records fake-backed validation. | Bridge approved series episodes into that existing path, not another uploader. Instagram adapter/public gate and real platform acceptance remain prerequisites. `publishing_worker/main.py` registers only YouTube; `providers/publishing/account_instagram.py` needs the separate container lifecycle required by `delivery_executor.py`. |

## Proposed persistent model

Extend existing SQLAlchemy/Alembic structures, not a parallel job database or a new daemon:

1. **Content profile:** name, language, audience, generation/voice/style preset references, metadata preset revision, timezone, recurrence, active series, preparation/delivery pause states and authorization policy reference.
2. **Profile destinations:** profile ID, existing social account ID, required/optional role and platform metadata overrides. First UI supports one YouTube + one Instagram account. A reconnect to a different remote identity must invalidate routing readiness, not silently redirect posts.
3. **Story series and episodes:** stable IDs, series revision, ordered episode number, arc, brief/source references, prior/next episode, continuity notes, generation job/revision reference and explicitly audited skip/replacement decisions. Unique `(series_id, episode_number)` for the logical episode; revisions are separate immutable records.
4. **Occurrences:** profile + local slot + materialized UTC time, episode/revision reservation, configuration snapshot and state. Unique `(profile_id, scheduled_utc)`; one active reservation per logical episode/release edition. Keep generation status and delivery status separate.
5. **Delivery linkage:** map occurrence and episode revision to existing approved draft, asset identity and destination delivery IDs. Preserve existing uniqueness/fencing. A successful destination is never uploaded again because its partner failed.

Configuration edits apply to future unreserved work by default. Changing an already approved destination, asset, title, caption, tags, disclosure or slot must go through the applicable new review/authorization; do not mutate the approved snapshot. Reordering published episodes is disallowed; editing future order requires a preview of affected reservations.

## Scheduling and recovery contract

- Materialize slots in the profile timezone with UTC identities. Three daily times are operator-selected; no claim that any time guarantees reach. Validate overlaps with all profiles using those accounts, daylight-saving transitions and account cadence limits.
- Separate preparation time from publication time. Suggested starting buffer: six ready episodes (two days) with one active heavy generation. These are proposed configurable defaults, not measured capacity. Stop filling when buffer/cost/disk/call limits are reached; show the limiting condition.
- Reuse scheduler tick, transactional claims, leases and checkpoints. Atomically claim the next eligible episode and bind its occurrence. A restart or two scheduler processes must not create two jobs or two deliveries.
- Preparation can run ahead while an earlier episode waits for review; it cannot count unapproved renders as publish-ready. A deliberately bounded queue prevents the existing global FIFO fence from letting one blocked series monopolize work.
- Default to strict story order across required destinations: episode N+1 cannot become public before N is confirmed public on both. If only YouTube succeeds, retry Instagram only; show partial delivery and hold later public releases. An operator can explicitly waive a destination or choose independent per-platform progress, with that policy visible and audited.
- A remote scheduled upload is not a confirmed public post. Strict order requires checking predecessor state before committing later remote public schedules. Avoid scheduling the entire month remotely when prior episodes can still fail; bounded dispatch near each slot is safer. Reconcile visibility and remote outcomes before advancing the cursor.
- Missed slot: retain the episode and move to the next eligible slot with an audit record; shift later pending reservations transactionally. No catch-up burst, no automatic skipping, no reset of exhausted script attempts. Account authentication/quota failures pause that destination and alert; uncertain publish outcomes reconcile before retrying.
- Pause preparation stops new claims; pause delivery stops unsubmitted dispatch. Already submitted remote schedules need explicit remote cancellation/reschedule support and reconciliation; the UI must not promise that a local pause recalls a remote post. Preserve in-flight ownership/checkpoints.
- Completion requires the requested remote state for every required destination. `job created`, `render ready`, `approved`, `scheduled remotely`, `published` and `needs attention` must remain distinct.

## Description, tag and continuity handling

Use typed templates with an allowlist of variables, not arbitrary expressions. Example profile defaults:

```yaml
name: Mahabharat Series
language: hi
timezone: Asia/Kolkata
posts_per_day: 3
metadata:
  youtube_title: "{episode_title} | महाभारत कथा {episode_number}"
  youtube_description: |
    महाभारत कथा — भाग {episode_number}: {episode_title}
    {episode_summary}
    {source_note}
    {music_credit}
  youtube_tags: [Mahabharat, Mahabharata, Hindi story]
  instagram_caption: |
    भाग {episode_number} — {episode_title}
    {episode_summary}
    {source_note}
    {music_credit}
  instagram_hashtags: ["#Mahabharat", "#Mahabharata", "#HindiStories"]
```

Illustrative configuration only; this is not an accepted current import schema. Resolve platform limits through the existing validators and verify current platform requirements during adapter implementation.

Effective precedence: workspace defaults → versioned profile preset → series → episode → destination → locked manual edits. Generate the episode summary from the accepted script once, then cache it by script hash and metadata version; do not ask a model on every scheduler tick. Keep hashtags deduplicated, distinguish keyword tags from caption text, include only relevant episode terms and required credit/disclosure text. Never promise virality or auto-add unrelated trending tags.

Show the exact rendered platform text and destination identity during review. A template update never silently rewrites queued approved posts. Include previous-video or playlist links only when a real destination URL is known; do not insert invented future links. Optional playlist management is a later separately authorized feature.

Carry a compact versioned story bible (names/pronunciations, character appearance, source edition), the current arc, last episode recap and next episode promise into generation. Do not send all 90 briefs every time. Bind music mood per episode/scene; war cues must not be selected merely because the series is Mahabharata. Confirm the preferred Dharma Darpan rendering path actually enters normal batch production before calling this seamless autopilot.

## Dashboard changes

Add **Series profiles** with a setup flow: profile → exact connected accounts → storyline import/order preview → style and metadata preview → slots and buffer → readiness → enable preparation. Reuse existing account connection and Day review actions.

The profile page should show next episode, ready/review backlog, upcoming slots, remaining slate, budget use, blocked reason and separate YouTube/Instagram delivery state. Provide explicit preparation/delivery pause, retry failed destination, reschedule, reviewed batch approval and audited skip controls. Show disconnected, expired, unsupported and unverified integrations truthfully. Avoid an enabled Instagram autopilot switch until its adapter is eligible. Include a calendar and account-level collision warnings. Test signed-in desktop/tablet/mobile, empty/error/loading states and silent background refresh.

## Delivery phases and acceptance

Every phase below is **NOT STARTED**. Existing tests cited in older project records are not new acceptance evidence.

| Phase | User-visible outcome | Acceptance and evidence | Out of scope |
|---|---|---|---|
| 1 Profiles and episode intake | Save one profile, link existing accounts, import 90 ordered episodes | Temporary-DB migration round trip; duplicate/gap/cross-series ID tests; future-only preset edits; signed-in profile/import screenshots | Live connection, generation, publishing |
| 2 Bounded preparation | Autonomously fill a small ordered backlog and resume after restart | Fake-clock concurrent ticks, claim fencing, per-profile pause, budget exhaustion, one-heavy-job cap, fairness and missed slots; inspect one real episode and a second distinct episode when generation is authorized | Public delivery |
| 3 Metadata and approval bridge | Review both captions and approve exact episodes for slots | Template/escaping/Unicode/limit tests; tags reach each adapter once; stale asset/config/account change invalidates approval; signed-in review → existing draft evidence | Instagram adapter work, unattended unseen-content approval |
| 4 Publisher integration | Approved episodes reach exact accounts in order | Separate Instagram container protocol and gate; lost-response reconciliation, partial-success retry, quota/auth pause, strict predecessor blocking, remote schedule cancellation behavior; authorized private YouTube smoke and separately authorized exact public posts | New unrelated platforms |
| 5 Autopilot qualification | Calendar runs a reviewed buffer without daily dispatch work | Fake seven-day 21-episode/42-destination soak with downtime and restarts; zero duplicate/lost logical deliveries; actual three/day capacity measurement; authorized live soak and artifact review | Guaranteed views, unlimited retries |

Keep per-phase tests focused; do not run the full test suite for this review. All newly introduced editable execution limits must use runtime Settings definitions and have tests proving overrides reach their consumers. Security/authorization constraints remain locked. Update the operator guide with the supported workflow only when implemented.

## Recommendation and next action

Build profiles and series ordering first, then the bounded generation-to-reviewed-delivery bridge. Reuse the current worker, scheduler and publisher. Treat Instagram and public delivery readiness as separate gates rather than making them block profile/batch development. The requested review reopens Instagram design discussion; it does not authorize credentials, uploads or deployment.

The first concrete implementation slice is Phase 1: profile + exact destination bindings + versioned 90-episode import + signed-in UI, with no live posting. Full hands-off delivery is not currently available merely by setting a cron schedule.
