# Six-way benchmark video (31 Dec 2026)

Operator approved: "I made Claude write the same app in Blood, Rattle, Rust, Python, Bun and Node". The current
Blood vs Rattle video stays as it is (Generations `0255ca8a…`, Short `3eb72763…`). System Design series paused.
Status: **IMPLEMENTED in part** (spec, log generator, oracle). Nothing uploaded.

## Tasks

| Task | Owner | Depends on | Done when |
|---|---|---|---|
| T1 Toolchains on `tubeforge-gpu`, Rattle bootstrap, timed | Claude | - | versions recorded; `build/rattle` exists; a probe program with a proof, a file read and a TCP listener compiles |
| T2 Spec, seeded log generator, independent oracle | Claude | - | done |
| T3 18 sessions (6 stacks × 3 runs), tokens and time recorded | Claude (fresh `claude -p`) | T1, T2 | each run has output matching the oracle, or a written reason why not |
| T4 Review for equal optimisation | Claude, Codex as second reader | T3 | same algorithm and I/O strategy in all six; differences listed |
| T5 Benchmarks on the VM | Claude | T4 | raw results in the repo; medians |
| T6 Planted bugs | Claude | T4 | per stack: caught at build, test, run, or silently wrong |
| T7 Public repo `uditaswal/logsmith-six-ways` | Claude | T5, T6 | code, raw data, prompts, rerun script; commits as the operator, no AI trailers |
| T8 White theme + 2D scenes | Codex (theme, charts), agy (diagrams) | T2 | stills inspected |
| T9 Generated pictures | Codex image generation | script | viewed |
| T10 Script, proofs, quiz, article, carousel | Claude | T5, T6 | content gate passes |
| T11 Chirp voice, render, thumbnail, Short | Claude | T8-T10 | QA PASS, frames viewed, "AI" said as two letters |
| T12 Generations, handoff, VM stopped and restored | Claude | T11 | checked |

## Fairness rules
- The app and its limits: `spec/SPEC.md` in the benchmark repo (same text for all six).
- Every run: a new session with no memory, no user settings, skills or MCP servers; same model, same prompt,
  same budget cap; only the language name and its own documentation differ. Three runs per stack.
- Every run is measured and reported. The benchmarked build is the run with the median runtime among the
  passing runs, so no stack gets its luckiest attempt.
- One machine, one benchmark at a time, five repetitions, median. The report runs on one thread.
- Verified Rattle (contracts and proofs on), not `--unproved`; if a session cannot prove part of it, record that.

## Measurements
Setup time and disk; app build time (clean, and after a one-line edit); binary size; report runtime and peak
memory on 1 M and 5 M lines; server requests per second and latency; lines of code; tokens in/out, turns,
failed builds, cost and wall time per session.

## If something does not work
Fix first (read its docs and library source, try another approach). If it still cannot, change the app for all
six to what they all support, never for one alone. Say on screen what was changed and why.

## Video (10-30 minutes, only as long as it earns)
Teaser → rules and machine → Rust, Node, Bun 1.5, Python → Blood → Rattle and its setup wait → planted bugs →
scoreboard → where I would use which, Blood vs Rattle outlook (opinion) → repo and prompt. White theme with
colour per stack, hand-drawn style, 2D animation, no face. Bun 1.5 runtime changes cited from bun.com/1.5,
with a pointer to the blog for more. The blog carries what the video leaves out.

## Claims to avoid
The Rattle setup time is its toolchain building once, not the app. Its README says research preview, not for
production. Six stacks, not six languages (Bun and Node both run JavaScript). One machine, one app, one model.

## Budget
`tubeforge-gpu` on normal pricing, 24 h cap, under about $15 in total (restore Spot and the 4 h cap after).
Claude sessions are capped per run; Chirp narration about $1; Codex images from the operator's plan.

## Second run, equal server rules (1 Jan 2027)
The first run left server design free, so a silent client could stall some servers. All 18 programs were
written again: a silent or half-sent request may delay nobody by more than 1 s, and the server is pinned to
one core. 18/18 pass the hidden test. Medians (report s, requests/s, writing USD): Rust 0.69 / 10,526 / 0.58;
Node 1.86 / 11,695 / 0.63; Bun 1.52 / 23,251 / 0.69; Python 5.45 / 10,394 / 0.43; Blood 0.40 / 35,408 / 2.24;
Rattle 0.43 / 11,049 / 3.75. Planted bugs: Bun's one-past-the-end change has no visible effect. Codex reviewed
fairness: no language cheating; server designs still differ. Code and data: uditaswal/logsmith-six-ways.
The narration, video, Short and article were rebuilt from these numbers; the first-run videos are kept.
