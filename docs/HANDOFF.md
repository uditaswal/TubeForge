# HANDOFF — read this first (Codex and Claude)

**Hard limit: 60 lines.** Current focus, open items, next command. Detail goes in the linked doc, history in git
(previous long versions: `git show 01dad7f:docs/HANDOFF.md`, or `dev` before the 23 Nov merge). Rules: `AGENTS.md`. Docs index: `docs/README.md`.

## Goal
Operator drops a link or brief → AI Short / clip / long script → local render (Kokoro TTS, Python/FFmpeg) → review → approved upload
to several social accounts. The AI (Codex or Claude) only returns a strict JSON script + scene plan; pixels, audio and encoding are local.

## Current focus (one at a time)
**PeakCut remaining qualification:** consolidated migration merged to dev at 7cf8d44; application services rebuilt/recreated and schema 0041 verified. Finish preset/model follow-up deployment and bounded real-source timing/language checks. Operator selected Claude; Codex service diagnosis is set aside.
Everything not listed under "Open" is frozen.

## Architecture in one screen
- Dashboard (`api/app.py`, port 62065, loopback; operator uses an SSH tunnel) → durable job → worker (`workers/`, Docker) → `pipeline/orchestrator.py`.
- Script owner per job (`codex` default | `claude`): Codex host runner `/run/tubeforge-codex/codex.sock` (sudo to redeploy); Claude user runner = systemd user unit `tubeforge-claude-runner` (`data/run/claude/claude.sock`; linger is on, so it survives SSH loss). `scripts/restart_stack.sh` restarts it through systemd.
- Studio "Start from a link" (`api/link_intake_ui.py`): Clip it / Reference Short / Long video, via the existing intake APIs.
- Accounts: one account (person/brand, `account_groups`) owns one connection per platform (`social_accounts.group_id`); pickers show the account with select-all.
- Reference Shorts (9:16, 30–120 s): `pipeline/reference_short.py` → `rendering/shorts/`. Preview 720×1280, final 1080×1920; QA −15..−13 LUFS, TP ≤ −1.5.
- Batch plans (`api/batch*.py`): import → strictly FIFO queue → Day review (`/batch/review`). Spend cap 40 calls / $8 / 24 h.
- Settings `/settings` (`docs/settings.md`); exact-script mode (`pipeline/exact_fit.py`); clips (`docs/clips.md`).

## Open (status label — next action)
1. **Private YouTube upload — IMPLEMENTED, live NOT DONE.** Uploads only accept a short approved in Day review, and none is eligible (the 4 Nov shorts lack an audio-licence record). Next: Day review → story-cache → Regenerate (its accepted script should be reused, no Claude call) → approve the script in Generations → approve the render in Day review → create the draft and submit as private. Operator authorized that one private post. `docs/publishing-backend-review.md`, contracts in `docs/publishing-api-contracts.md`.
2. **Job `642dc2b2…` (LeetCode) is at `preview_ready`:** its preview was re-rendered after the earlier approval, so the operator must approve the new preview in Generations. A stale approval now backs off (`approval_stale` event, 60 s) instead of looping.
3. **Instagram setup — operator task.** `TUBEFORGE_INSTAGRAM_APP_ID` must be the numeric Instagram app ID from Meta (not `tubeforge`); rotate the app secret that was pasted in chat; register the redirect URI; add testers while the Meta app is in Development mode. Publishing stays frozen.
4. **Secrets hardening — planned, not started** (operator said later): `chmod 600 .env`; root-only secrets + Docker file secrets; agent runs as a separate OS user.
5. **Clips — merged to `dev`.** Clip jobs now get thumbnails (with operator notes saved) and Generations shows source and clip titles. Deferred: performance loop and broader timeline editor (`docs/clips.md`, "Later") — remind the operator.
6. **Reference Shorts reconciliation — IMPLEMENTED.** Review the final, then verify the signed-in production flow without publishing. `docs/reference-shorts-plan.md`.
7. **Long-form LF2 D — BLOCKED** on the operator installing the reviewed host wheel (sudo). `docs/long-form-lf2-d-codex-preflight.md`.
8. **Script audit P5 — IMPLEMENTED,** before/after NOT MEASURED; needs a go-ahead for one Claude call (state cost first). `docs/original-script-audit.md`.
9. **Stack — VERIFIED:** dev 7cf8d44 rebuilt atop its dependency-compatible runtime; migration 0041, dashboard login and all six services running after full recreation. Claude restarted and clip/caption contracts match. A read-only readiness check reports 12 clip / 40 shared calls and $8 available; operator validation cap remains four calls / $6.

10. **PeakCut adoption — IMPLEMENTED; controlled worker and preset workflow VERIFIED.** Preset/API/model/source checks and signed-in 390/768/1440 UI pass; upload contract repair passed 33 checks and recorder cache discovery two. Real Hindi worker reached final_ready with two selected moments (441.52 s), not the required three; Hindi ASR remains unapproved. Arabic original/romanized/English revisions rendered. Four approved Claude calls returned successfully; no more paid calls. Real-frame inspection found adapted phrase overlap; repaired phrase/RTL layout and versioned captioned revision identities passed 28 checks plus two identity cases. Reinspect saved-receipt renders and finish dev health/evidence cleanup. Details: docs/peakcut-adoption-plan.md.

## Frozen (do not work on until the operator reopens)
Instagram publishing (16 Nov) · Docker runner qualification · landscape/LF3 · provider auto-fallback · thumbnail `safe_region`.

## Next command
Merge the tested final RTL repair to dev and recreate affected services after the current recorder deployment finishes; inspect real gameplay/Arabic artifacts and delivery QA. Keep all four validation receipts and unchanged shared limits. Preserve evidence when retiring the migration worktree. No main merge, push, publication or additional paid calls.

## Gotchas
- Batch queue is strictly FIFO: a script at `script_approval_required` blocks every later job. Deleting the job unblocks; rejecting does not.
- Two-attempt allowance per exact source packet: change brief/sources, never reset counts. Identical accepted requests reuse the cached script.
- Sources: small HTTPS html/plain pages on allowlisted hosts; < 2 usable sources triggers a research call; prompt cap 90,000 chars.
- Claude runner imports code at start: restart it after prompt/layout changes; restart `web` + `worker` after schema changes.
- Full suite ≈ 18 min (run in background); `tests/test_pipeline_orchestrator.py` alone ≈ 29 min. Known host-only failure: `test_voice_preview_is_synthesized_once…` (no `piper`). Fresh worktrees need `models/` symlinked.
- Dashboard test login: temporary admin via `docker compose exec web tubeforge create-admin`; delete it and its sessions (`admin_users`, `auth_sessions`) afterwards.
