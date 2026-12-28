# vidIQ-assisted creation and controlled publishing: plan

Status (26 Dec 2026): **T0, T3, T4, T5 IMPLEMENTED** (mocked YouTube and Instagram, signed-in screenshots on a
temporary server; nothing sent to either platform; use: `docs/vidiq-publishing.md`). T1 checked
(`docs/vidiq-publishing-t1.md`). T2: one brief saved, **awaiting approval** (`docs/vidiq/briefs/load-balancer-short/`).
T6 NOT STARTED. Branch `feat/vidiq-publishing`, from `dev` (`cd0de420`; there is no
`publishing` branch, the publishing code is already on `dev`). Nothing is committed or pushed. Instagram publishing is
reopened for this task only. Run tasks by number ("do T0"); stop after each and report.

## What exists and what is missing (read from code, 26 Dec)
| Area | Exists | Missing |
|---|---|---|
| YouTube upload | resumable upload, channel check, quota ledger, lost-response handling (`account_youtube.py`, `delivery_executor.py`) | `unlisted` (refused in the adapter and in `manual_publish.submit`), SRT, PNG thumbnail and 2 MB check, later `videos.update`, `force-ssl` scope |
| YouTube thumbnail | JPEG, best effort (failure is silent) | a visible result |
| Instagram | adapter, OAuth, connect screen, fake-transport tests | the worker registers YouTube only; adapter publishes inside `upload`, needs a separate approved publish step |
| Approval | hash + destination metadata identity at submit | approval as its own record, bound to the schedule too; a CLI an agent cannot use |
| CLI | none for publishing | `scripts/publish_cli.py` |
| vidIQ | Claude's connector only; balance 21/150, renews 1 Jan 05:04 IST | switch, ledger, notes, files the UI shows |

## Who does what
| Owner | Role | Why |
|---|---|---|
| **Claude** (lead session) | contracts, safety code (switch, approval, duplicate guard), all vidIQ calls, review of every Codex diff, screenshots, live steps with you | only Claude has the vidIQ connector; one reviewer |
| **Codex A** | YouTube adapter and its tests | self-contained |
| **Codex B** | Instagram adapter and its tests | different files from A, can run beside A |
| **Codex C** | service layer and CLI, later UI | after A and B |

Codex rules: `codex exec --sandbox workspace-write` (no network) in its own worktree, which has no `.env`; a brief
naming its files, acceptance test and "no commit, no push, no vidIQ, no real host, never `publish_cli.py approve`";
at most 2 at once, none while tests run (3.7 GB host); Claude runs the tests and reads the diff before it is kept.
The running stack mounts `tubeforge-dev/src` live, so half-finished code must not sit there when containers restart.

## vidIQ switch (your request)
- Say "disable vidiq": Claude runs `publish_cli.py vidiq off`. It stays off for every later video, session and agent
  until you say "enable vidiq" (`vidiq on`). `vidiq status` shows it; the UI has the same toggle.
- One state file in the stack's `data/vidiq/switch.json`, with who and when. Unreadable file means **off**.
- Enforced, not only remembered: a Claude Code `PreToolUse` hook blocks every vidIQ tool while off (balance too).
  Even while on, the hook allows only research, scoring, balance and the image upload that scoring needs, so no
  vidIQ publish, edit, delete, reply, connect or paid video/voice tool can run.
- While off: briefs may be drafted from `docs/vidiq/knowledge.md` after your yes, labelled "from saved notes, not
  current data"; thumbnail and title scoring show "skipped: vidIQ off". Publishing keeps working.
- Codex reads the same rule in `AGENTS.md` (Codex here has no vidIQ configured).
- The hook loads in sessions opened in a checkout that has it (this branch until merged). Elsewhere the rule is
  followed by instruction only. The state is written to every checkout; the newest change wins.

## Approval: what protects it
`approve` needs a terminal and your dashboard password typed there, or the signed-in dashboard button. It refuses a
pipe or a script, and the hook blocks agents from the command. The record stores file SHA-256, metadata, platform and
time; any change voids it. **Limit:** an agent running as your Linux user could still edit the database directly.
Rules and the hook forbid it; only a separate OS user (HANDOFF item 4) would prevent it.

## Tasks
| # | Task | Owner | Needs | Accept when |
|---|---|---|---|---|
| T1 | Setup check, no code: channel, token refresh, consent status, quota, thumbnail eligibility; Instagram account type, Page, permissions, redirect, tester; remind to rotate the app secret | Claude; you read the Google and Meta consoles | your answers | each line VERIFIED / FAILED / NOT CHECKED with evidence |
| T0 | vidIQ switch + hook | Claude | - | tests: off blocks, survives a new session, broken file = off, publish tools blocked when on |
| T2 | Ledger, knowledge, playbook files and one real brief (`brief.md`, numbers sourced) | Claude | T0, your topic | brief within budget, then your approval |
| T3.1 | Shared contract: states, approval record, upload record (SHA-256 + remote ID written before and after), migration 0046 | Claude | T1 | migration up and down on a temp DB; duplicate insert refused |
| T3.2 | YouTube: unlisted, thumbnail JPEG/PNG under 2 MB with visible result, SRT, read-back (stop if not `unlisted`), switch to `private`+`publishAt`, `force-ssl` | Codex A | T3.1 | mocked tests: lost response, retry, changed file, not-unlisted stops, no secret in logs |
| T4.1 | Instagram: container, then publish only with a valid approval; register in the worker | Codex B | T3.1 | mocked tests: no call at all without approval, one publish only |
| T5.1 | One service layer + `publish_cli.py` (status, prepare, upload-unlisted, set-schedule, approve, cancel, vidiq), all with `--dry-run`; `quiz.md` and the Studio checkbox | Codex C; Claude writes approve | T3.2, T4.1 | dry run sends nothing; agent cannot approve |
| T5.2 | UI: states, approve, vidIQ balance and toggle, brief and scores, quiz checkbox, made-for-kids and AI values | Codex C, screenshots by Claude | T5.1 | signed-in screenshots 390 / 768 / 1440 px inspected |
| T6 | Live: one video you name, each step after your "go" (unlisted upload, read-back, schedule switch, Reel, share test) | Claude prepares; **you approve** | T3, T4, T5 | URL reported; share result, or Facebook/Threads API cost for your decision |

Order: T1, T0, T2, T3, T4 (beside T3.2), T5, T6. Tests fail on any real host (mock transport for every upload API).
Run only the relevant tests.

## vidIQ budget
21 credits, keep 5: 16 to spend. The T2 research is 3 calls of 5 (keywords, outliers, comments) = 15.
Scoring 2 thumbnails and 1 title is another 15, so scoring waits for the 1 Jan renewal, or T2 uses fewer calls.
The thumbnail scorer needs a YouTube video ID, so it runs after the unlisted upload.

## Decisions for you
| # | Question | Recommendation |
|---|---|---|
| D1 | Today a YouTube upload needs an approved Day-review final. Does your standing approval for unlisted uploads replace that? | Yes, for unlisted only; public or scheduled still needs `approve` |
| D2 | May I commit on the feature branch (never push)? Codex worktrees need earlier tasks' code | Yes; without it I copy patches by hand |
| D3 | Made-for-kids and AI-disclosure defaults | not made for kids; AI disclosure yes for synthetic voice/pictures (confirm in T1) |
| D4 | Topic for the T2 brief | you name it |
