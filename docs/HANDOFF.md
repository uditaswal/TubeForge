# HANDOFF — read this first (Codex and Claude)

**Hard limit: 60 lines.** Current focus, open items, next command. Detail goes in the linked doc, history in git
(previous long versions: `git show 01dad7f:docs/HANDOFF.md`, or `dev` before the 23 Nov merge). Rules: `AGENTS.md`. Docs index: `docs/README.md`.

## Goal
Operator drops a link or brief → AI Short / clip / long script → local render (Kokoro TTS, Python/FFmpeg) → review → approved upload
to several social accounts. The AI (Codex or Claude) only returns a strict JSON script + scene plan; pixels, audio and encoding are local.

## Current focus (one at a time)
**YouTube Live recorder repair — IMPLEMENTED.** Provider, split audio/video clocks and nonblocking resolution are deployed on dev; 63 tests pass, retained real-footage replay reached final_ready with nine QA passes, and deployment health/cache/hash checks pass. Fresh live acceptance awaits a reachable active broadcast; the 28 Nov check timed out and current live status is unknown. docs/youtube-live-recorder.md.
**PeakCut dev release — VERIFIED.** All migration code is on dev; migration code a1b3b1f, schema 0041 and all six recreated services are verified. Claude is active. Remaining source-quality/performance/live-platform acceptance is in docs/peakcut-adoption-plan.md. Operator chose to retain the old checkout and its local files; it is fully merged and inactive. No further paid calls.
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
1. **Private YouTube upload — IMPLEMENTED; live NOT STARTED.** Batch finals require current Day review and licence evidence; clip finals use checksum-bound clip rights/video/thumbnail review. No PeakCut clip has operator rights and exact-artifact approval. Earlier authorization for one private batch post does not approve these clips. The 4 Nov shorts still lack audio-licence evidence. docs/publishing-backend-review.md; docs/clips.md.
2. **Job `642dc2b2…` (LeetCode) is at `preview_ready`:** its preview was re-rendered after the earlier approval, so the operator must approve the new preview in Generations. A stale approval now backs off (`approval_stale` event, 60 s) instead of looping.
3. **Instagram setup — operator task.** `TUBEFORGE_INSTAGRAM_APP_ID` must be the numeric Instagram app ID from Meta (not `tubeforge`); rotate the app secret that was pasted in chat; register the redirect URI; add testers while the Meta app is in Development mode. Publishing stays frozen.
4. **Secrets hardening — planned, not started** (operator said later): `chmod 600 .env`; root-only secrets + Docker file secrets; agent runs as a separate OS user.
5. **Clips — IMPLEMENTED on dev.** Saved-clip revisions, selection, thumbnails, frozen presets, uploads, export and live-capture code are consolidated. Broader timeline editing and the performance loop remain deferred. Current qualification limits: docs/clips.md and docs/peakcut-adoption-plan.md.
6. **Reference Shorts reconciliation — IMPLEMENTED.** Review the final, then verify the signed-in production flow without publishing. `docs/reference-shorts-plan.md`.
7. **Long-form LF2 D — BLOCKED** on the operator installing the reviewed host wheel (sudo). `docs/long-form-lf2-d-codex-preflight.md`.
8. **Script audit P5 — IMPLEMENTED,** before/after NOT MEASURED; needs a go-ahead for one Claude call (state cost first). `docs/original-script-audit.md`.
9. **Stack — VERIFIED:** migration image a1b3b1f with current dev source mounts, schema 0041, all six services running, Piper healthy, dashboard login 200 and Claude active. Installed wheel skills match all 36 tracked canonical files. Recorder sees retained speech models; final Docker Hindi glyph frame inspected. Evidence: artifacts/review/peakcut-dev-release/final-deployment.json.

10. **PeakCut adoption — IMPLEMENTED; dev release VERIFIED.** Seven real-media fixtures pass technical QA and inspected frames; phrase/RTL regressions pass. Remaining: Hindi recognition/three-clip acceptance, fresh multi-window A/B and live recorder acceptance. YouTube jQd02qY0i1I: bounded 40 s local capture/export VERIFIED (9 QA passes); YouTube adapter IMPLEMENTED; retained-footage rerun VERIFIED on 28 Nov (final_ready, 9 QA passes, zero paid calls). Fresh native live qualification BLOCKED: latest source check timed out after 60.21 s; current live status unknown. docs/youtube-live-recorder.md. Evidence: artifacts/review/live-source-jQd02qY0i1I/review.md. Four Claude calls used ($0.2675769); no more authorized. Old checkout retained by operator; no migration commits remain to merge. docs/peakcut-adoption-plan.md.
11. **Exact scripts: three writer-contradiction fixes (28 Nov) — merged to dev, image rebuilt, Claude runner restarted.** One scene per script block (prompt no longer asks for 16-19), closing words kept despite the ending rules, cta headline taken from the operator's closing words; a middle block with no checkable fact fails by design (documented in `docs/batch-plans.md`). **Obsidian-plugins Short** (`obs-003-best-plugins`, job `batch-f8d91a22…`): script accepted on the first try, waiting for the operator to click Approve script in Generations; then approve the preview, run `qa_check.py`, view frames. Spend on this topic about $2.75 (two failed runs on the earlier briefs). Multi-platform cross-posting was researched and dropped by the operator (28 Nov); findings in `docs/internal/social-crossposting-notes.md`.
12. **Kahani video engine (`feat/kahani-video-engine`, worktree `../tubeforge-kahani`) — IMPLEMENTED in part; plan and progress notes in `docs/kahani-video-plan.md`.** T2/T4/T5 VERIFIED; T3 clear-mix A/B met its measured thresholds and the operator confirmed the after sample sounds clear; the newer Shorts-master integration still needs its own real-audio validation; T6/T7/T10 IMPLEMENTED; T9 VERIFIED with the installed runner and a no-generation preflight; T8 slice rendered the Rani plan end to end (50 s, `qa_check.py` PASS). T1 is another agent's. T11 is VERIFIED: the operator accepted the sample and it is in Day review unapproved. T12 is IMPLEMENTED; its authorized live check returned 403 until the Google project enables the required API, and a retry needs operator approval. Evidence: `docs/evidence/kahani/`.
13. **One production spine — merged into `dev` 30 Nov (412523b), stack rebuilt and restarted.** `src/tubeforge/media/` (voice, word timing, mix, mastering with a measured correction pass, finish) and `pipeline/registry.py` (routes Kahani/long form and the Batch/series `profile`); read-only "Video pipelines" panel on `/settings`. Real Kahani and Docu renders inspected; the live worker passes the Kahani preflight. Operator decisions 30 Nov: keep the retired 16:9 code; long form stays script-only. Codex owns the series layer (snapshot branch `feat/storyline-series-snapshot`; merge `dev`, renumber migrations after 0042, `profile: kahani`): `docs/render-spine.md`.

14. **Shared coding skills — installation/publication VERIFIED on chore/shared-agent-skills.** Portable122-skill catalogue, shared Claude/Codex snapshot, Earshot/Openverse MCP and isolated GSAP/Three.js runtime; details/commands docs/shared-agent-skills-plan.md. Branch push authorized; every dev merge needs fresh operator approval. Three Shri Hanuman ji p5.brush still studies inspected; examples/p5-brush-hanuman-ji/README.md. Five illustration skills added and CPU SVG helpers verified; docs/code-art-skills-research.md. Reusable Shri Hanuman ji reel still and deterministic recipe verified; docs/reusable-reel-art-plan.md. Next: operator art review; no video/paid calls.

## Frozen (do not work on until the operator reopens)
Instagram publishing (16 Nov) · Docker runner qualification · landscape/LF3 · provider auto-fallback · thumbnail `safe_region`.

## Next command
Use /home/uditaswal/docker/tubeforge/tubeforge-dev for new work. YouTube adapter repair and deployment checks are complete; latest retained-footage rerun is complete; qualify a reachable active broadcast and live reconnect without paid calls (28 Nov source check timed out); docs/youtube-live-recorder.md. Improve Hindi transcription before another three-clip selection test; additional Claude calls require a new named call/cost approval. Keep the old migration checkout and its local files intact pending operator review. Main, remote push and publication remain unchanged.

## Gotchas
- Batch queue is strictly FIFO: a script at `script_approval_required` blocks every later job. Deleting the job unblocks; rejecting does not.
- Two-attempt allowance per exact source packet: change brief/sources, never reset counts. Identical accepted requests reuse the cached script.
- Sources: small HTTPS html/plain pages on allowlisted hosts; < 2 usable sources triggers a research call; prompt cap 90,000 chars.
- Claude runner imports code at start: restart it after prompt/layout changes; restart `web` + `worker` after schema changes.
- Full suite ≈ 18 min (run in background); `tests/test_pipeline_orchestrator.py` alone ≈ 29 min. Known host-only failure: `test_voice_preview_is_synthesized_once…` (no `piper`). Fresh worktrees need `models/` symlinked.
- Dashboard test login: temporary admin via `docker compose exec web tubeforge create-admin`; delete it and its sessions (`admin_users`, `auth_sessions`) afterwards.
