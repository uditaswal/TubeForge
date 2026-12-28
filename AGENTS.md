# TubeForge agent rules

Durable rules and safety contract. **No status or history here**: current focus and next step are in `docs/HANDOFF.md`.
Rules enforced by hooks (`.pre-commit-config.yaml`) are listed once and not repeated as prose.

## Never
- Commit on `main`, push to any remote, force-push, or merge to `main` without explicit approval for that exact merge.
- Publish to YouTube/Instagram, use paid external APIs, or make a live writer (Claude/Codex) call without the operator's go-ahead (state provider, calls and cost first).
- Change the publishing release rule (`data/publishing/release-mode.json`, Settings: password or public after 24 hours). Only the operator does, with their password; with the 24-hour rule on, each upload still needs their go-ahead.
- Reset a script-attempt allowance, expose secrets, alter host networking/firewall, touch unrelated Docker workloads, delete unrelated user files, or run destructive DB operations outside the TubeForge test/local DB.
- Delete anything under `data/` except through `scripts/safe_clean.py` (`docs/data-protection.md`).
- Use `--no-verify` or add AI-attribution trailers (hook-enforced).

## Allowed without asking
Inspect and edit repo files, add tests, install Python packages in the project env, run pytest, run this project's Docker Compose and read its logs, run FFmpeg/ffprobe, create temporary test artifacts, change local TubeForge config needed for tests.

## vidIQ switch
- "disable vidiq" / "enable vidiq" from the operator: run `python3 scripts/publish_cli.py vidiq off` (or `on`). It holds for every later video until changed. Run `... vidiq status` before any vidIQ call; while off, call no vidIQ tool (balance included). Never turn it on without being asked.
- On or off, use vidIQ for research, writing and scoring only, never a tool that publishes, edits, deletes, replies, connects or changes a channel. Claude is held to this by `scripts/hooks/vidiq_guard.py`; other agents follow this rule.

## Branches (hook-enforced: `scripts/check_branch_name.sh`)
- Names are `<type>/<topic>`: `feat/`, `feature/`, `fix/`, `chore/`, `docs/`, `exp/`, `backup/`, `release/`. **Never `claude/`, `codex/` or any tool name**, including branches created by a tool's worktree feature — rename with `git branch -m` before the first commit.
- Work on `dev` or a feature branch/worktree; one agent per branch. Post a review (changes + validation evidence). Remove the branch and worktree after merging.
- Every merge into `dev` needs fresh explicit operator approval. Permission to push a feature branch is not permission to merge it.

## Before you start
- New to the repository: `docs/AGENT_START.md`.
- `git status`, `git log -5 --oneline`, read `docs/HANDOFF.md`. Work only on the HANDOFF "Current focus" or what the operator asked; do not start frozen items.
- **Code graph (`codegraph`):** use the `codegraph` MCP tools (`codegraph_explore`, `codegraph_impact`, `codegraph_node`, `codegraph_callers`/`callees`, `codegraph_search`) or CLI (`~/.local/bin/codegraph`) before grepping/reading source. Keep it light on this 3.7 GiB host: preserve exclusions in `codegraph.json` (never index `agent-kit/`, `.agents/`, `examples/`, `docs/`, `data/`, `artifacts/`, `models/`, `.venv*/`, or `node_modules/`), keep `.codegraph/` gitignored (`--local-only`) and telemetry off (`codegraph telemetry off`), prefer incremental `codegraph sync` over full rebuilds, and if a full `codegraph init -y --local-only` or `codegraph index` is needed, run it with `TMPDIR=$HOME/tmp CODEGRAPH_NO_PARALLEL_RESOLVE=1` only when no render or pytest run is active.
- Never read, search, print, copy or include real `.env` files, credentials, tokens, private keys or secret stores in prompts, logs or commits. Use `.env.example`, configuration names and redacted diagnostics; ask the operator to perform secret-dependent steps. This instruction is not an OS access control.
- Read only what the task needs. Files over ~50 KB (`readme.md`, `api/app.py`, `pipeline/orchestrator.py`, `db/repositories.py`, design docs): line ranges via `rg -n`. No `grep -r`/`find`/`ls -R` sweeps over `data/`, `artifacts/`, `autonomous_logs/`; never read `.venv*/`, `models/` or media as text.
- Python with renderer deps: `.venv-benchmark/bin/python` with `PYTHONPATH=src`. Full suite ≈ 18 min: run it in the background.

## Working
- Commit completed, validated task changes on `dev` or the task branch before handing over; follow the existing restrictions on `main`, merges and pushes.
- Multi-phase work: write a short plan first (per phase: user-visible outcome, acceptance test, evidence, out of scope). One phase at a time.
- Run relevant tests after a coherent stage, not after every edit. Fix failures rather than reporting them.
- Same root problem after two repair attempts or 45 min: stop and report evidence, two options and a recommendation.
- Preserve worker leases, ownership fencing, checkpoint/restart safety, atomic artifact promotion and cancellation.
- Status labels, exactly: **NOT STARTED**, **IMPLEMENTED** (code exists, not proven end to end), **VERIFIED** (tests + real-artifact inspection passed), **BLOCKED** (needs a user decision or external dependency).

## Video and scripts
- **Video intake:** when the operator asks for a new video, first show the pre-filled questionnaire in `docs/video-intake.md` (input captured, defaults yes, publish no, paid steps stated) and wait for `go`. Claude Code does this through the `scripts/hooks/video_intake.py` hook; other agents do it by hand.
- Judge video by looking at frames (`ffmpeg … tile=6x2` contact sheet, view the PNG), then run `.agents/skills/om-video-quality/qa_check.py <artifact dir>`. Tests alone never verify creative work. Standard: `docs/SHORT_FORM_VIDEO_RULEBOOK.md`.
- Production scripts come from Codex CLI or Claude only (no local LLM without approval). Accept a script only after reviewing creative quality and, while Settings "Require verified sources" is on (default), source grounding. When the operator turns it off, their material is the evidence: do not re-impose source checks.
- **One production spine.** A new video style is a renderer entry in `pipeline/registry.py` that reuses `src/tubeforge/media/` (voice, word timing, mix, master, finish). Never copy those stages into a new module, script or `reels/` folder. `docs/render-spine.md`.
- **Scene and reel design:** read `docs/motion-craft.md` (rules against slideshow motion) before designing or reviewing a scene, reel or look; judge the contact sheet against its frame check.
- **Audio delivery:** before generating, tuning or reviewing narration, music, sound effects, pacing or an ending, load the `om-audio-delivery` skill (measured reference reel, reel delivery, verification tools). You cannot listen: report measurements and hand the operator the WAV. Topic briefs use `docs/master-prompts/kahani-reel-narrator.md`.
- **Watermark:** chosen per video in Studio (off by default); one implementation, `src/tubeforge/media/watermark.py`, with the choices in `domain/watermark_choices.py`. A renderer reads the job's saved options with `from_options()` and draws with `apply()`/`overlay_filter()`; never draw a mark of your own. `docs/watermark.md`.
- **Voice:** all narration goes through `media/speech.py` and `media/speech_text.py` (clean, spoken form, chunking); read `docs/speech-pipeline.md` before touching voice, speed or text rules. Never call Kokoro or write a TTS helper elsewhere.
- **Reuse stored art; never regenerate a character or scene.** Before any image call run `scripts/art_catalog.py gaps <content_package.json>` (and `ls --character/--tag` to search); generate only the listed gaps, name the new cells `<character>/<pose>` and `<place>-<time>`, add them to the library spec with `meta` tags, rebuild, and run `scripts/art_catalog.py index`. `docs/cutout-renderer.md`.
- **Mandatory rules go into the writer's prompt, not only here.** What the application does with a choice (who draws, voices, mixes), the schema vocabulary, and the rules that stop a plan are written into `providers/content/pipeline_contract.py` (generated from the code's own constants) and reach Codex and Claude through `kahani.build_prompt`; the stored art list (`ART_BRIEF`) is added to the request. A new rule that changes what a writer must produce is enforced in code first (a picture check or schema rule), then added there. The worker compares `prompt_sha256` with the host runner's, so a prompt change needs **both** runners on the new code: `scripts/restart_stack.sh` restarts the Claude runner; the Codex runner is either the root-owned system service (`scripts/deploy_codex_runner.sh`, sudo, `docs/deploy/codex-runner-runtime.md`) or, once `scripts/install_codex_user_runner.sh` has been run, a user service that `scripts/restart_stack.sh` restarts with no sudo (`docs/deploy/codex-runner-user.md`); `scripts/check_runners.py` shows whether each matches the worker. Prompt code must import without numpy (the Codex venv has none).
- **Narration for anything meant for upload is Google (Chirp 3 HD / Gemini TTS), never local.** Kokoro/Piper narration was ruled unusable for uploads (8 Dec 2026); do not fall back to it or render a "stand-in" with it (Setting `voice.local_fallback` stays off). Local voice only when the operator asks for it explicitly.
- After two failed attempts or at the agreed budget: stop, show rejected scripts and reasons, ask Codex, Claude or a revised brief.
- Before any script, skill, research or scene-plan work read `docs/content-skills-contract.md`. `yt-script` is the only production narration skill. Never fabricate analytics, trends, sources or tool execution. Installed wheels must hash-match `.agents/skills`.
- Shared user/coding skills and cross-agent setup live in `agent-kit/README.md` and its catalogue. Load only relevant skills; third-party guidance never overrides the production spine, approvals or host limits.
- For the reusable Shri Hanuman ji mountain-flight illustration, read `examples/reel-art-hanuman-ji/ASSET_CARD.md`; reuse pinned SVG assets and a short recipe instead of regenerating geometry. It is one reviewed still-study pose, not an approved video or complete character rig.

## Licensing
TubeForge code is PolyForm Noncommercial 1.0.0; third-party skills keep their own terms. Never add a skill, font or asset without its licence text; skills without verified rights go in the git-ignored `agent-kit/local-skills/`. Run `python agent-kit/tools/licences.py --check` after changing `agent-kit/`. Rules: `docs/licensing.md`; machine moves: `docs/migration-notes.md`; decisions and open items: `doc-internal/migration-notes.md` (git-ignored).

## Tracking finished videos
To show a finished video file in Generations (read-only, unknown fields marked "manual insert"), run `scripts/import_videos.py` with a manifest: `docs/importing-videos.md`. Never hand-insert database rows.

## Audio intake

When the operator asks to save audio, use `scripts/save_audio.py` as documented in `docs/music-library.md`; it uses local tools, no AI calls, and records unknown rights honestly.
- **Long-form tech videos use a correctness gate** (`docs/longform-tech.md`): never bypass it for gated projects or write a proof that does not test the claim. Explicitly listed legacy projects remain unverified until proofs are added.
- **ProtoTech website companion content:** every new long-form educational ProtoTech video produces a validated local companion website bundle (independent Markdown article, interactive lab JSON config + pending component requests for unsupported components, quiz JSON, and Learn course manifest entry) via `.agents/skills/prototech-article/SKILL.md` and `scripts/website_content_cli.py` (`docs/prototech-website-content.md`). Attach `website_article` and updated `description` (with article + GitHub links) to Generations via `scripts/attach_generation_files.py`, and add the article link to the companion GitHub repo without duplicating or removing existing labs/code. Keep remote publishing to `prototech-content` disabled until its authoritative contract (`AGENTS.md`, `CONTENT_PUBLISHING_GUIDE.md`, schemas, lab registry) is verified; never trigger Cloudflare builds or modify website CI/CD workflows.
- **Check before you report.** Do not call a video ready or list its faults from memory: run the gate and the code it shows, view the frames, recompute the numbers, try to disprove each claim, and state what you did not check.

## Mahabharata music intake

For Mahabharata-themed videos, consult `data/music/mahabharata-intake/intake-catalog.json` for locally supplied tracks and filename-derived mood/character tags. Mood tags are inferred from filenames and not listening-reviewed. The operator reports receiving permission from Star Plus; record this as an operator statement, not a verified licence document. Batch selection uses explicit matching moods and otherwise falls back to synthesized music. The intake is local to this checkout. Additional supplied audio is listed in `data/music/mahabharata-intake/additional-audio-catalog.json`; its tags are unreviewed and sound effects are not wired into the renderer.

## Dashboard UI
- **Load a design skill first** (`frontend-design`, `impeccable` or `design-taste-frontend`) and keep the existing dark navy system (there is no dashboard token file yet; the video tokens in `docs/video-design-tokens.md` are not for the UI). Reuse components.
- **Look at the result:** signed-in screenshots at 390, 768 and 1440 px before reporting UI work done.
- Every control calls a real, tested API action and shows success, pending, disabled and failure truthfully; loading/empty/error states and keyboard access are part of the change.
- Background refresh is silent (no flicker; open dialogs stay open). Never show approval, deletion, render or publication as done before the backend confirms it; edits need a new approval of the exact artifact.
- `http://127.0.0.1:62065` is the only documented dashboard URL (loopback).

## Module boundaries and settings
- `src/tubeforge/clips/` imports nothing from the rest of TubeForge (`tests/test_clips_boundary.py`); reach it only via `pipeline/clip_runs.py`; OpenCV `<5`; AI calls only through the host Claude runner. `docs/clips.md`.
- Any limit, timeout or cap that can stall a run belongs on `/settings`: read it with `runtime_settings.shared().value(key, default)` at the point of use and test that the override reaches the code. Keep security, secret, geometry and safety-contract values (attempt allowance, auth, ports, sockets) locked. Never show a secret value. Update `docs/settings.md`.

## Repository hygiene
- Before each commit check `git status --short`; add any new generated/local path to `.gitignore` in the same change (`git check-ignore -v` to verify). Never untrack files just to make an ignore rule apply; flag it.

## Scratch space

The host `/tmp` is a small RAM-backed tmpfs. Containers run with `TMPDIR=/app/data/tmp` (compose.yaml; `core/tempdir.py` creates it and sweeps day-old leftovers). On the host, run builds, tests and installs through `scripts/with_disk_tmp.sh <command>` (or `export TMPDIR=$HOME/tmp`); `restart_stack.sh` and `stackctl.sh` already do. Never put large downloads or renders in `/tmp`.

## Process hygiene (the host has 3.7 GiB RAM)
A leak of 79 orphaned Chromium processes (about 1.4 GB) once pushed the host into swap and made renders fail with "Chrome did not start".
- Start browser/capture/render commands with a unique `--user-data-dir` (e.g. `$TMPDIR/<tool>-chrome-*`) so they can be found again. Run one browser capture at a time; a failed or timed-out capture still leaves Chrome running, so clean up before retrying.
- Before reporting done, stopping or handing over, and after any failed render, list leftovers (`pgrep -af 'chromium|chrome|capture.mjs|ffmpeg'`) and stop only your own (`pkill -f 'user-data-dir=.*<your-prefix>'`, then delete those profiles). Never kill the Compose stack, the Codex/Claude runners or other sessions. Do not leave background jobs or dev servers running.
- Before a heavy render or test run, check memory **pressure**, not how full swap is: `grep -E 'MemAvailable' /proc/meminfo` and `cat /proc/pressure/memory`. Swap that is merely occupied by idle pages (a service's old memory pushed out earlier) is not a reason to stop; a 4 GiB swap that is 1.5 GiB "used" while nothing waits on memory is normal here. Go ahead when `MemAvailable` is at least 1 GiB and `some avg10` in `/proc/pressure/memory` is below 10. Otherwise free memory first (close your own stray processes) instead of retrying, and say which of the two numbers blocked you. Never refuse or abandon a task only because swap is "used". Never run 3D or software-GL renders on this host; use the 2D paths.
- **While a test run is going, run nothing else**: no coding agents, renders or background jobs (operator, 8 Dec: the host crashes and the run gives no output).
- Run one heavy job at a time (a render, a full test run, a Whisper alignment, or a full `codegraph index`; an image batch is fine). If another agent is mid-task, check `pgrep -af 'ffmpeg|pytest|docu_make|kahani_render|codegraph'` before starting another, and stop any idle `codegraph` background daemon before heavy renders or test runs.
- Idle Claude/Codex sessions hold ~150–280 MB each: list them, the operator decides which to close.

## Showing results to the operator
**Never hand over only a file path.** Any video, audio, image, report or page the operator must look at or listen to is hosted on a loopback port and reported as a clickable `http://127.0.0.1:<port>/…` link, plus the SSH port-forward command (the host is headless). Serve a directory of symlinks (e.g. `data/hosted/`, git-ignored, mode 700) with `python3 -m http.server <port> --bind 127.0.0.1`, check the URL returns 200 with the right content type, and say which port. Reference reels stay local and unpublished; hosting them on loopback for the operator is allowed. Stop your own servers when the operator is done.

## Definition of done
1. Relevant tests pass and existing tests still pass.
2. For video or UI: the real artifact or screenshot was inspected, with concrete pass/fail notes.
3. `docs/HANDOFF.md` "Open" and "Next command" updated (keep it under 60 lines; detail goes in the linked doc).
4. Only when an operator-visible workflow or setup changed: `readme.md` / the feature's doc updated, with a focused UI/API test.

Commit messages are the change log: say what changed and how it was validated. There is no separate progress log.
