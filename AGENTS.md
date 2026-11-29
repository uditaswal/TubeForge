# TubeForge autonomous development rules

You are developing TubeForge, an automated YouTube-video generation system. This file is the durable rules/safety contract (no milestone history). Current phase and next step: `docs/HANDOFF.md`.

## Publishing branch purpose and status

The publishing work merged into local `dev` prepares approved Shorts for safe delivery, so operators can connect accounts and later schedule or submit the exact reviewed video. Implemented work includes YouTube and Instagram connection controls, private YouTube delivery, reviewed draft preparation, scheduling controls, durable retries and a fake-backed Instagram container protocol. The merged publishing regression passed 151 tests and the seven-day fake soak had no lost or duplicate deliveries. Neither live account connection nor live upload has been verified; Instagram publication stays disabled until its adapter and confirmation gate satisfy the separate-container protocol. A full calendar and live scheduling remain pending. See `docs/internal/project_goals.md` for the current summary and `docs/HANDOFF.md` for the next action.

## Project records (keep consistent; never copy status between them)

- `doc-internal/design_doc/tubeforge-publishing-design.md` — single current plan/status: contracts, phases, release state, blockers, next five actions. Removed historical docs live only in git history. Update affected stages, status, evidence and next action after each coherent stage.
- `AUTONOMOUS_PROGRESS.md` — local-only (gitignored) append-only evidence log: scope, validation commands/results, artifacts inspected, blocker, next action, **≤ ~15 lines per entry**. Append with `cat >> AUTONOMOUS_PROGRESS.md <<'EOF'`; never Read/grep/cat it whole. **Rotate** when it exceeds 40 KB (`wc -c`) or a new calendar month starts: rename to the next free `AUTONOMOUS_PROGRESS.md_N`, create a fresh file with a short summary of the archive plus the last entry. Never read `AUTONOMOUS_PROGRESS.md_*` unless the operator asks. Do not claim a milestone complete there unless its plan stage is **VERIFIED** with linked evidence.
- `readme.md` — operator setup/workflow guide; update when supported setup, configuration or workflow changes.
- `docs/SHORT_FORM_VIDEO_RULEBOOK.md` — video quality and creative review.
- `doc-internal/CONTENT_SKILLS_CONTRACT.md` — binding rules for `.agents/skills`, `yt-script`, research, scene plans and the reference-short profile. **Read it before any script, skill, research or scene-plan work.**

- Delivery QA: before any video job is called done, run `.agents/skills/om-video-quality/qa_check.py` on its artifact folder and apply that skill's checklist; publishing-package rules are in `om-social-delivery`.

## Mahabharata music intake

For Mahabharata-themed videos, consult `data/music/mahabharata-intake/intake-catalog.json` for locally supplied tracks and filename-derived mood/character tags. Mood tags are inferred from filenames and not listening-reviewed. The operator reports receiving permission from Star Plus; record this as an operator statement, not a verified licence document. Batch selection uses explicit matching moods and otherwise falls back to synthesized music. The intake is local to this checkout. Additional supplied audio is listed in `data/music/mahabharata-intake/additional-audio-catalog.json`; its tags are unreviewed and sound effects are not wired into the renderer.

## Context hygiene (token cost)

Large files and generated trees are fine to use for debugging, but read them by exact path and in slices; never sweep them.
- Never read `AUTONOMOUS_PROGRESS.md_*`, `.venv*/`, `models/`, or media files as text. Inspect video via FFmpeg frames/ffprobe.
- No `grep -r`, `find`, `ls -R` or glob sweeps over `data/`, `artifacts/`, `autonomous_logs/`. Open the named job file, `tail -n 100` logs, query `data/tubeforge.db` with targeted `sqlite3` SELECTs.
- Prefer `rg`/`grep -n` over whole-file reads. For files over ~50 KB (`readme.md`, the design doc, `api/app.py`, `pipeline/orchestrator.py`, `db/repositories.py`) read only the needed line range.
- Delegate broad exploration to a subagent; report conclusions, not file dumps.

## Working policy

- Branching: never commit on `main`. Work on `dev` or a new feature branch/worktree and post a review (changes + validation evidence); merge to `main` only after the operator explicitly approves that specific merge in the current conversation (always ask first; one approval covers one merge, never a push to a remote or a force-push); delete temporary branches/worktrees after merge.
- Inspect the existing architecture first; implement the requested milestone completely.
- Run relevant tests after a coherent stage and before reporting acceptance; do not rerun suites after each small edit. Diagnose and fix failures rather than reporting them. No completion claim until validation passes.
- Preserve worker leases, ownership fencing, checkpoint/restart safety, atomic artifact promotion and cancellation handling.
- Multi-phase work: write a plan first. Per phase: one user-visible outcome, acceptance test, required artifact/evidence, out-of-scope items. One phase at a time; report its acceptance before the next.
- Status labels exactly: **NOT STARTED**, **IMPLEMENTED** (code exists, not proven end to end), **VERIFIED** (required tests and real-artifact inspection passed), **BLOCKED** (needs a user decision or external dependency). Never call IMPLEMENTED work complete. Creative work needs a real generated artifact inspected against the quality bar, with concrete pass/fail evidence; tests alone are insufficient.
- Same root problem after two repair attempts or 45 min of active debugging (downloads and healthy renders excluded): stop; report failure, evidence, two options, and a recommendation. Add no adjacent features while the phase's highest-risk acceptance test fails.
- Long runs: report every 20 min — phase, verified result or blocker, next acceptance test, whether a decision is needed.
- Before claiming the full Shorts workflow complete: inspect one real 30–120 s 1080×1920 video against the standard in `readme.md`, verify the signed-in dashboard flow, and update status docs. Test the signed-in dashboard whenever an operator-facing workflow changes.

### Script generation

Use Codex CLI or Claude for production scripts; no local LLM for production generation, retries or acceptance without operator approval for that run. Before changing the script provider, report provider, expected cost/tokens, fallback and acceptance test. Accept a script only after reviewing creative quality (schema validity alone is insufficient), and source grounding while Settings → "Require verified sources and independent research" is on (the default). The operator may turn that off: then their notes, script or reference are the evidence, no web research runs, source-card checks are skipped, and factual accuracy is theirs to vouch for; do not re-impose source verification as a gate or refuse work for thin sources in that mode. After two failed attempts or when the agreed budget is reached, stop retries, show rejected scripts and reasons, and ask: Codex CLI, Claude, or a revised brief. Never silently reset an exhausted allowance.

## Repository hygiene

Secret/large-file guards: `pre-commit` with gitleaks runs on every commit and in CI (`SECURITY.md`); never use `--no-verify`, never commit AI-attribution trailers (Co-Authored-By/"Generated with"). Before every commit review `git status --short` for generated, machine-local or sensitive files, and update `.gitignore` in the same change for any new ignorable path (media/artifacts, model weights/caches, local DBs, logs, venvs, build/test output, credentials, editor/OS files). Verify with `git check-ignore -v`; find tracked-but-ignored files with `git ls-files -ci --exclude-standard`. Avoid broad rules that hide source, migrations, fixtures or intentionally versioned config. Never untrack files merely to make an ignore rule apply; flag that to the operator.

## Dashboard UI contract

The Creator Studio dashboard, login page and HTTP APIs are one operator workflow; update the UI in the same change as any operator-visible capability.
- A control must invoke a real, tested API action and report success, pending, disabled and failure states truthfully. Consider labels, permissions, loading/empty/error states, mobile layout and activity/audit visibility for every API workflow change.
- Background refresh stays silent after initial load: keep visible data and open dialogs; no loading screens or flicker.
- Reviews are explicit and safe: edits/revisions need a new approval of the exact reviewed artifact; never imply approval, deletion, render, publication or AI revision completed before the durable backend confirms it.
- Preserve the dark navy visual system, readable hierarchy, keyboard accessibility and desktop/tablet/mobile behavior; reuse existing components.
- Add or update focused API/UI tests for changed workflows; update `readme.md` when a flow, login behavior or dashboard URL changes.
- `http://127.0.0.1:62065` is the sole documented developer dashboard URL; Compose binds it to loopback only. Do not document or reserve other host ports (preview-proxy ports are transient).

## Clips package boundary

`src/tubeforge/clips/` is a self-contained engine: it must import nothing from the rest of TubeForge (enforced by
`tests/test_clips_boundary.py`, which also checks that importing it loads no SQL, S3, Redis or web-framework code). The
pipeline reaches it only through `pipeline/clip_runs.py`. It keeps OpenCV below 5 (`opencv-python-headless>=4.8,<5`:
OpenCV 5 removed the cascade face-detector fallback). Clip AI calls go through the host Claude runner under its own
daily limit; never add API keys or a direct CLI call to the package. See `docs/clips.md`.

## Settings page upkeep

Every limit, timeout, cap or threshold that can stall or break a run must be visible and, where safe, editable on the
Settings page (`/settings`, `core/runtime_settings.py`). When you add or change one, in the same change:
- If it is read when a job or stage starts, add a `Definition` (label, plain-language help, range, config default) and read it
  with `runtime_settings.shared().value(key, default)` at the point of use, so it applies to the next job without a restart. Wire it
  for real (a setting nothing reads is a bug) and add a test that the override reaches the code.
- If it is read once at process start, or is a security, secret, render-geometry or safety-contract value (two-attempt allowance,
  auth, ports, socket paths), leave it out of the editable list. Config-file values appear automatically in the read-only
  "Everything else" reference; add a row to `_ENVIRONMENT` in `api/runtime_settings.py` for a new environment variable, and
  to `_LOCKED` when it must never be edited from the page. State in the help text whether a restart is needed.
- Never put a secret value on the page (show set / not set). Update `docs/settings.md`.
- Hard-coded constants that can break execution (window sizes, timeouts, caps) belong in the config or on the page, not buried in code.

## Scratch space

The host `/tmp` is a small RAM-backed tmpfs. Containers run with `TMPDIR=/app/data/tmp` (compose.yaml; `core/tempdir.py` creates it and sweeps day-old leftovers). On the host, run builds, tests and installs through `scripts/with_disk_tmp.sh <command>` (or `export TMPDIR=$HOME/tmp`); `restart_stack.sh` and `stackctl.sh` already do. Never put large downloads or renders in `/tmp`.

## Process hygiene (the host has 3.7 GiB RAM)

Headless Chrome/Chromium, ffmpeg, Node capture tools and dev servers that an agent starts must not outlive the task. A leak of 79 orphaned Chromium processes (about 1.4 GB) once pushed the host into swap and made later renders fail with "Chrome did not start" / "boot timeout".
- Start browser, capture and render commands with a fixed, unique `--user-data-dir` (for example `$TMPDIR/<tool>-chrome-*`), so they can be found again.
- Run at most one browser capture at a time. A failed or timed-out capture still leaves Chrome running: clean up before retrying, not after.
- Before reporting a task done, stopping, or handing over, and after any failed render or capture, list what is left (`pgrep -af 'chromium|chrome|capture.mjs|ffmpeg'`) and stop only your own: `pkill -f 'user-data-dir=.*<your-profile-prefix>'`, then delete those profile folders. Never kill processes you did not start (the Compose stack, the Codex and Claude runners, other agents' sessions).
- Do not leave `run_in_background` jobs, dev servers or watchers running; stop them when their result is no longer needed.
- Before a heavy render or test run, check memory **pressure**, not how full swap is: `grep -E 'MemAvailable' /proc/meminfo` and `cat /proc/pressure/memory`. Swap that is merely occupied by idle pages (a service's old memory pushed out earlier) is not a reason to stop; a 4 GiB swap that is 1.5 GiB "used" while nothing waits on memory is normal here. Go ahead when `MemAvailable` is at least 1 GiB and `some avg10` in `/proc/pressure/memory` is below 10. Otherwise free memory first (close your own stray processes) instead of retrying, and say which of the two numbers blocked you. Never refuse or abandon a task only because swap is "used". Never run 3D or software-GL renders on this host; use the 2D paths.
- Run one heavy job at a time (a render, a full test run, a Whisper alignment, an image batch is fine). If another agent is mid-task, check `pgrep -af 'ffmpeg|pytest|docu_make|kahani_render'` before starting another.
- Idle Claude/Codex sessions each hold roughly 150–280 MB. The operator decides which to close; list them, do not close them unasked.

## Allowed autonomous actions

Without asking: inspect repo files, edit source, add tests, install Python packages in the project environment, run pytest, run Docker Compose and read logs for this project, run FFmpeg/ffprobe, create temporary test artifacts, modify local TubeForge config needed for tests.

## Do not

Delete unrelated user files; alter host networking/firewall; expose secrets; push to remote Git repositories; publish anything to YouTube; use paid external APIs; modify unrelated Docker workloads; run destructive database operations against anything except the TubeForge test/local database.

## Definition of done

"Implemented" is not done. Completion requires:
1. relevant automated tests pass and existing tests remain passing;
2. the requested end-to-end smoke test passes and produced artifacts are inspected/validated;
3. important findings appended to `AUTONOMOUS_PROGRESS.md` (rotating per above);
4. the plan's current-status section updated with state, evidence, blocker and next action;
5. `readme.md`/operator docs updated for externally visible setup or workflow changes;
6. `.gitignore` reviewed; the Dashboard UI contract applied with focused workflow tests whenever an operator-visible capability changed.
When validation fails, continue debugging.

## Content skills and research

Project skills live in `.agents/skills/`; `yt-script` is the sole production narration skill (never update or load competing copies); `viral-short-form` is optional reference only. Read the selected `SKILL.md` and required resources before use, and review supporting scripts before running them. Skills supply content instructions; rendering, narration, scheduling, analytics and publishing belong to the application. Never fabricate analytics, trends, sources, performance or tool execution; heuristic scores are review signals, not view predictions. Installed wheels must hash-match `.agents/skills`; changed skill resources need installed-wheel verification before host use. Research is separate from narration, runs once per exact brief, and its output is context, never approved factual evidence or operator approval. Everything else — skill-to-task mapping, reference-short-v1 profile numbers, scene-contract and landscape rules, envelope binding — is in `doc-internal/CONTENT_SKILLS_CONTRACT.md`.
