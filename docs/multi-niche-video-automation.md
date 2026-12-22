# Multi-niche video automation on Debian

**Status: NOT STARTED.** This is an operating and implementation plan. Start with two brands, one TubeForge dashboard, one publisher worker, and the normal internet connection. Use the Samsung laptop for review, account setup, and native scheduling. Use Debian for production and, after a separately authorized pilot, private YouTube uploads.

## One-time setup

1. In TubeForge, use one existing account group per public brand and one series profile per recurring format. Select the exact YouTube connection for each series and verify its channel ID and handle. Two different series may share a brand when the audience and destination are the same.
2. Keep credentials in TubeForge's existing account store, scoped to the destination connection. Keep account recovery and two-step verification with the owner. On the Samsung laptop, use a standard Firefox creator profile for session organization and the official platform switchers. Browser sessions are for operator work. The Debian publisher uses official OAuth and never needs browser cookies.
3. Keep rendered media in TubeForge's existing artifact storage. For manual scheduling, use brand-named export folders and carry the reviewed video, thumbnail, caption, and rights record together. Keep one local register of brands, channel IDs, account ownership, and recovery contacts.
4. Use the existing loopback dashboard via your SSH tunnel. If you already use Tailscale, use the tailnet for private laptop-to-Debian access and leave internet egress on the normal connection. Tailscale exit nodes route general internet traffic for the device, so switching one in a publishing job also changes routing for other services. Browser profiles separate local sessions and are not fingerprint or account-linkage controls. [Tailscale exit-node documentation](https://tailscale.com/docs/features/exit-nodes) · [Firefox profiles](https://support.mozilla.org/en-US/kb/profile-management)

## Daily schedule

Batch-produce several videos at once. After review, slot each video into its brand's calendar. For example, Brand A can go live at 18:00 IST and Brand B at 19:15 IST. Those are audience-facing times. Prepare and upload ahead of the slots, one delivery at a time. As a starting editorial cadence, cap the calendar at one post per brand per day. Use fixed times and platform instructions for operational retries.

**Use today:** Prepare exact-approved drafts in TubeForge with the existing opt-in and schedule the reviewed exports in YouTube Studio or Meta Business Suite on the Samsung. For Meta, pair the correct Page and professional Instagram account before choosing placements. The laptop can be off after native scheduling. A native scheduled post remains scheduled until the platform confirms it went live. [YouTube Studio scheduling](https://support.google.com/youtube/answer/1270709) · [Meta Business Suite Planner](https://business-auth.facebook.com/business/learn/lessons/introduction-meta-business-suite)

## Phased rollout

| Phase | Operator outcome | Acceptance and evidence | Out of scope |
| --- | --- | --- | --- |
| 1. Verify routing locally | Two brands each prepare one reviewed draft in the correct destination. | Fake-backed tests cover two groups, a changed final, swapped or disconnected account, and crash/restart. Each approval produces exactly one unsubmitted draft. Capture the exact destination and draft IDs from the UI and fixture logs. | Live OAuth, upload, networking changes. |
| 2. Prove private YouTube upload | A named, exact-approved video uploads privately to the agreed test channel after separate authorization. | Confirm the connected channel identity, private status, processing result, remote ID, thumbnail and intended metadata in Studio. Keep a redacted attempt record. Use Studio for public scheduling. | Public API scheduling, Instagram API publishing. |
| 3. Qualify scheduled YouTube delivery | After separate approval, the existing publisher can handle one authorized delivery at a time across brands. | Test two due slots, overlapping workers, missed slot, revoked access, edits after approval, crash after remote acceptance and recovery. Then qualify one explicitly authorized scheduled live post and verify the time, channel, and remote status. | Browser publishing bots, additional platforms, broader auto-approval. |

## Reuse the TubeForge publishing path

TubeForge already has account groups and destination snapshots, series profiles, opt-in preparation after exact Day review, per-destination delivery records, and durable scheduling. The reviewed-draft handoff is fixture-verified. It creates an unsubmitted draft. Confirm the existing private-upload adapter and scheduling gate before making any implementation changes. Reuse the delivery queue and executor for serialization across brands, including process overlap and restarts. Avoid introducing a second cron queue or duplicating credentials and artifacts under a new directory tree. [Reviewed draft preparation](storyline-autopilot-acceptance.md#opt-in-approved-final-draft-handoff-30-nov) · [Publishing backend review](publishing-backend-review.md)

- Before sending, bind approval to the exact final and thumbnail, reviewed metadata and disclosures, verified destination, visibility, and intended schedule. A material edit or destination change needs fresh approval. Validate the selected channel against the authorized connection. Keep pause and cancel available before dispatch.
- Store platform IDs and provider state as soon as available. Resume an existing upload session when supported. Retry transient failures only while there is a safe resume or known pre-upload failure, with bounded backoff and provider retry hints. If the platform may have accepted the upload but the result is unknown, reconcile before another attempt. Surface an attention state when a reliable match cannot be established.
- Pause the affected delivery on revoked OAuth, a verification prompt, quota exhaustion, or a policy notice. Use the platform's reconnect, review or appeal flow. Show private, scheduled and published as distinct confirmed outcomes. For downtime or a missed slot, leave the item for rescheduling according to the existing late fence. A past YouTube `publishAt` can publish immediately. [YouTube video status](https://developers.google.com/youtube/data/reference/rest/v3/videos)
- Send `privacyStatus: private` explicitly for private uploads. Google's current API revision history says the former blanket private-only rule for unverified projects changed in November 2026 and omitted visibility can default to public. TubeForge's own private-only adapter and recorded public-scheduling gate are separate controls. Confirm the actual adapter, project and operator approval before changing either. [YouTube API revision history](https://developers.google.com/youtube/data/revision_history?hl=en) · [Upload method](https://developers.google.com/youtube/data/reference/rest/v3/videos/insert)
- Keep Instagram API publishing parked under the current handoff. Use Meta's native scheduler for Instagram and Facebook as needed. Use separate creative work for different audiences, keep media-rights records, and apply the platform's disclosure settings where required. Check monetization per channel or Page through its native dashboard. [YouTube monetization policies](https://support.google.com/youtube/answer/1311392) · [Meta eligibility](https://en-gb.facebook.com/business/learn/lessons/understand-monetization-eligibility-status)

For a future local implementation phase, run the focused tests for reviewed draft preparation, series destinations, delivery claims and scheduling through the project's disk-backed temporary wrapper:

```bash
scripts/with_disk_tmp.sh .venv-benchmark/bin/python -m pytest -q \
  tests/test_reviewed_draft_preparation.py tests/test_story_profiles.py \
  tests/test_delivery_queue.py tests/test_delivery_executor.py \
  tests/test_publication_schedule.py tests/test_scheduled_public_visibility.py
```

The plan requires no additional paid tool. Production scheduling and live delivery need the respective platform account access and explicit operator authorization.
