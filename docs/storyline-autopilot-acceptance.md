# Storyline autopilot acceptance audit

Current objective remains active. This is an evidence checklist, not a replacement for the full requested scope. Overall status: **IMPLEMENTED** in part.

| Requirement | Current evidence | Remaining acceptance |
|---|---|---|
| Named profile and paired accounts | Versioned profiles, account binding and identity-change fence; repository/API tests | Real account connections and full Instagram adapter integration |
| Select/upload/listen to background audio; preview voices | Signed-in browser exercised upload, streaming and fixture voice preview at three widths | Real configured narrator and catalogue playback acceptance |
| Supply/select scripts and AI guidelines | Pending episode script/editor, exact/assist modes, existing revision tools | Real writer output and creative review |
| Ask AI to edit a script | Authenticated durable revision queue; same provider/stage/source packet; fixture worker returns to script review; browser queues it | Real writer-backed revision and review |
| Existing Studio features | Shared Studio request validation and Story rendering; added audience, visual source/style, credits, mascot, watermark, thumbnail guidance, sources/tags/length/ending controls | New parity controls need browser revalidation; inspect remaining Studio capabilities before calling parity complete |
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
4. Revalidate the expanded signed-in workflow at three widths and inspect captured screenshots.
5. Prepare a concrete real-provider/artifact acceptance run under existing operator authorization rules; keep live publication separate.

Already accepted tests should not be repeated unless source changes or unresolved coverage justify it. Never treat fixture media, private upload receipts or a copied AI prompt as proof of real public delivery or creative acceptance.
