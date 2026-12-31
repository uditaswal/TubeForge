# Research: Claude wrote the same app six ways (measured 31 Dec 2026 - 1 Jan 2027)
All figures are ours unless a URL is given. Raw data: https://github.com/uditaswal/logsmith-six-ways

## Method
18 sessions (3 per stack), model claude-opus-5-6, same SPEC.md and prompt, no view of other runs.
Hidden test: 200,000-line log (seed 99) plus edge cases and server checks. 18 of 18 passed.
Benchmarks: five repetitions, median; server: wrk, 4 threads, 64 connections, 10 s, three trials.
Machine: Google g2-standard-8, 8 vCPU, 31 GB, Ubuntu 24.04.5, kernel 7.0.
Versions: Node 26.15.1, Bun 1.5.0, Python 3.15, Rust 1.101.0, Blood 0.0.28, Rattle commit 3237c149.
Codex reviewed all 18 programs for equal optimisation (REVIEW.md, REVIEW-rattle.md).

## Medians (rust, node, bun, python, blood, rattle)
report 5M lines s: 0.64, 2.51, 1.50, 5.64, 0.38, 0.47
report 5M peak MB: 2.7, 138.7, 61.7, 12.9, 2.8, 121.7
status req/s: 35704, 11792, 19082, 10344, 34396, 36469
server MB after load: 2.4, 167, 1941, 21, 3, 25
session USD: 0.55, 0.61, 0.75, 0.43, 2.17, 5.98
output tokens: 17160, 18466, 21804, 13522, 28159, 99281
session seconds: 164, 245, 283, 125, 411, 1208
program lines: 330, 245, 235, 189, 386, 382; Rattle proof lines 691
clean build s: rust 4.9, blood 2.2, rattle 527 (includes checking core and std); rebuild: rust 4.7, blood 0.96, rattle 15.7
Total of 18 sessions: 30.08 USD.

## Bun memory
node:http server under load peaked at 2538 MB, 53-54 MB after 60 s rest. Node peak 178 MB.
Control with Bun.serve: at most 137 MB, 27-29k req/s.

## Rattle setup
bootstrap.sh: 5:24:26 wall, peak 7652168 KB; app sessions ran on the same VM during its first part.
README: research preview, not for production. https://github.com/anthropics/rattle

## Bun 1.5 (vendor claims, not measured by us)
https://bun.com/blog/bun-v1.5 - released December 18, 2026; "Idle servers use 71% to 91% less CPU";
Bun.serve() and bun build default to production; idleTimeout "never fires early", default 10 closes after 10 to 14 seconds.

## Other
Idle client: the Rust and Rattle servers made the next client wait 5.1-5.4 s; others 0.
Blood's first three runs were discarded: Clang was missing on our machine.
Blood: https://github.com/anomalyco/blood

## Planted bugs (results_bugs.jsonl)
Same three bugs in run 1 of each stack. Rust, Node, Bun, Python, Blood: caught by tests (9 of 9 per bug column). Rattle: all three refused by the build.
Lookup one past the end: Rust, Python and Blood tests hung until a time limit stopped them.
Rerun: python3 harness/verify.py <folder>
