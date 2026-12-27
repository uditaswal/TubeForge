# Upload integration review

Reviewed 25 November 2026, held branch feat/peakcut-uploads at 6eb4b32, feature diff against its actual base 66f3c0b. This is static code review, not a fresh test run. The checked-out upload worktree was clean. No code was imported, merged, deployed or executed from that branch.

The feature provides owner-bound sessions, durable storage and a working resume/finalization interface. Its handoff explicitly leaves upload-to-render acceptance unverified. Fix the following before integration; sequential happy-path checks do not cover these cases.

## P1: concurrent chunks can corrupt the acknowledged bytes

Location: src/tubeforge/pipeline/clip_uploads.py, put_part lines 192–215; _assemble lines 294–302 on the reviewed branch.

Two requests for the same absent part can both pass the database lookup. Each writes a private temporary file, but both use os.replace onto the same part path before inserting the unique database row. Request A can win the database insert while request B replaces the disk file with different same-sized bytes. B subsequently loses the unique insert and returns a conflict, leaving A's checksum in the row and B's bytes on disk. Assembly checks total size but does not compare each part with its stored checksum, so this mismatch is not caught there.

Required fix: coordinate publication of the part and its database identity so the losing request cannot overwrite the winning bytes; reconcile crashes between filesystem and DB steps. Assembly must independently verify recorded per-part size and hash. Regression: deterministic concurrent A/B requests with equal sizes and different bytes, a crash between promotion and commit, same-byte retry and tampered on-disk part. Successful finalization must contain exactly the acknowledged parts.

## P1: expired finalizers are not fenced

Location: finish lines 233–264, _release lines 272–275 and _reject lines 277–281.

The lease has a timestamp but no ownership token. After expiration, the claim update compares only state. Two expired-lease contenders can both update finalizing to finalizing. An earlier still-running finalizer can also complete, release or reject the upload after another request has taken ownership. They share assembled.tmp, destination and cleanup paths. Atomic destination replacement alone does not fence the DB transitions or prevent stale cleanup.

Required fix: lease ownership/fencing with compare-and-set claim and token checks before promotion, job creation, completion, release/rejection and cleanup. Preserve repeat-finalization idempotency and make expired-owner recovery explicit. Regression: two expired-lease claimants; suspended owner A, replacement owner B, then resumed A; crash around promotion/job creation. A stale owner must not modify B's data or state. The fixed 600-second finalization timeout is also a stalling limit: expose the appropriate timeout/lease policy through Settings under the repository rules and test its point-of-use override.

## P1: cleanup misses retained dependent jobs

Location: reclaim lines 369–375; primary pipeline/clip_edits.py copies the parent's ContentRequest into each revision job.

Cleanup retains a source only while the session's original row.job_id exists. Clip publishing children and revision jobs can retain the same source URL after the original job is removed. With an old enough upload row, reclaim can therefore remove a source still needed by another retained job.

Required fix: check all durable references to the upload, including dependent/revision jobs and queued work, under a deletion-safe concurrency contract. Regression: retain a child/revision referencing the marker, remove its original job, expire retention and reclaim; the source must survive. Reclaim should succeed only once no retained consumer needs it.

## Upload editing still needs explicit integration

The upload branch converts marker URLs to upload:// references for its engine request, but it predates the primary revision-source implementation. Primary clips/revision_source.py currently restores via YouTube materialize_clip_source; its saved-word lookup also needs the stored upload path checked. The upload resolver by itself does not prove that revising an uploaded recording works.

Integration acceptance: restart web/worker, analyze/render one stored recording, then trim it using saved words through the public editor. Fail the transport on any attempt at another selection call during the edit. Inspect the revision and QA, preserve original hashes, explicitly select it and require its fresh thumbnail/review. Verify missing/reclaimed source errors are truthful. This has not been executed in this review.

## Migration and integration boundaries

- Preserve upload 0037 and live 0038 ancestry. Primary 0039 is a parallel descendant of 0036; presets 0040 follows primary 0039. Use an explicit Alembic merge after branch review rather than rewriting released branch history, despite the older upload handoff's down_revision suggestion.
- Integrate only upload feature commits against 66f3c0b; the broad diff against b74cab4 includes unrelated ancestor changes. Keep app registration, source adapter, Settings and Clips UI additions separate from the primary editor ownership.
- Status remains IMPLEMENTED, not VERIFIED for the migrated full upload/edit/delivery workflow. No approval, publishing or module-boundary exception is authorized by this review.
