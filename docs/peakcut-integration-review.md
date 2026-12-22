# Integration review at 298e5bf

Historical review snapshot. Both confirmed outcome defects are now repaired on the consolidated feat/peakcut-migration branch; see docs/peakcut-consolidated-handoff.md for the 98-check repair run, two additional overlapping assertions and inspected UI evidence. The obsolete baseline review below was intentionally cancelled during consolidation, and its source checkout was retired after preserving local state.

26 November 2026. Review target: feat/clip-integration, /home/uditaswal/docker/tubeforge/tubeforge-integration. The checkout was clean. This review changes no integration code, shared data, running services or branch history. Nothing is merged or published.

Scope: independently inspect the consolidated handoff, changed identity joins and retained evidence; run focused offline regression and defect reproductions. Acceptance is a review with concrete evidence and next actions. This is not final UI/video acceptance or a complete 164-file audit. Primary's recovery implementation remains on feat/peakcut-clip-revisions; Claude owns the remaining product work.

## Confirmed defects

1. **P1 — metrics can attach to the wrong publication/channel.** pipeline/clip_outcomes.py:36–45 selects AnalyticsSnapshotRecord only by remote_video_id, ignoring publication_identity and channel_id; report passes only delivery.remote_id at line 100. A fixture observation for a different publication/channel is reported as observed. Resolve the canonical publication and channel/account identity before joining; unbound or mismatched observations must be unavailable. Test collisions across accounts/platforms and unavailable identity.
2. **P1 — identical media bytes produce a guessed revision identity.** pipeline/clip_outcomes.py:48–59 returns the first matching revision by checksum. Two separately admitted revisions may legitimately have identical bytes but different selection/review identities. A reproduction with two matching revisions and no recorded selection chooses the first rather than reporting uncertainty. Use the immutable publication selection/review identity; a hash alone cannot choose between matching revisions. Test identical-byte revisions, original/revision collisions and same-byte reselection/supersession.

Both reproductions failed as expected against 298e5bf: **2 failed in 75.08 seconds**, demonstrating the existing defects. No actual model or network call was made. Reproducers: artifacts/review/integration-review-298e5bf/test_outcome_identity_review.py; output: repro.log in that folder. These are review checks against Claude's isolated world fixture, not production data. Move them into the integrated suite when fixing the defects.

## What changed and what is still missing

- New commits restore 0039's original parent and make 0041 depend on both lineages. New migration tests cover original 0039 upgrades with retained data. This addresses the earlier ancestry design concern; independent validation is still running below. The handoff excludes already-linearized 0041 databases as throwaway/rebuild-only; demonstrate supported compatibility or justify the explicit exclusion before using this against retained data.
- Caption display now retains each phrase interval and refuses unreadable text instead of allocating time by translated text length. The handoff explicitly says the real render evidence predates this fix.
- Upload workflow evidence exists for a controlled generated-gameplay/real-speech recording with saved analysis, local restoration, revision selection, changed thumbnail and unchanged original/sibling bytes. It is not real creator-upload/selection-call acceptance and was not listened to.
- Combined UI report and screenshots exist at 390/768/1440. The report records no sideways overflow, open editor/input surviving polling, and a truthful absent-runner state. Primary has read the structured report; it has not independently inspected these screenshots in this stage.
- Host recovery commits **97dcc15 and 342c1c2 are not ancestors** of integration HEAD. Master assignment commit 90bbab6 is also absent. Incorporate the focused host patches using docs/archive/clip-caption-recovery-handoff.md; no paid call or deployment is needed to run their fake-call tests.
- Claude's own handoff labels progressive candidates/early previews, captioned live moments through the normal worker and repairs of the two load-sensitive FFmpeg tests NOT STARTED. The earlier master assignment already allows implementing Phase 8 with the existing cap, recorded/fake responses and the feature off. The pending 12-versus-20 decision does not require deferring that implementation.
- Real gameplay, Hindi/Arabic/fluent review, Twitch credentials, full listening and Phase 5 playable/listening acceptance remain unproven or externally blocked. Keep these separate from unfinished implementation.
- The consolidated handoff's Final test results section contains only “See the section appended below by the final run”; there is no appended final result at this head.

## Independent focused regression in progress

Launched once against integration source without modifying that checkout: migration lineages, migrations, caption integration, budget, outcomes, exports and clip boundary tests. Uses isolated temporary databases and the project's disk-backed scratch wrapper. Output: artifacts/review/integration-review-298e5bf/tests.log. Tool session: 12169. At this checkpoint it is still running, with passing progress dots; do not claim a final result or start a duplicate run. Poll this same handle, or inspect authoritative process/log state if the handle is unavailable.

## Next actions

Fix the two identity defects, incorporate the host recovery patches, and finish the three implementation gaps above. Then run final combined regression after all fixes and finish real artifact/UI acceptance with precise external prerequisites. Keep everything in the existing integration checkout and hold dev/main merges, pushes, deployment, publication and new paid calls for the applicable operator authorization. This migration is **IMPLEMENTED in part**, not complete or ready for a release merge.
