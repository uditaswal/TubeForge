# Research: Claude wrote the same app six ways (second run, measured 1 Jan 2027)
All figures are ours unless a URL is given. Raw data: https://github.com/uditaswal/logsmith-six-ways

## Method
18 sessions (3 per stack), model claude-opus-5-6, same SPEC.md and prompt, no view of other runs.
Hidden test: 200,000-line log (seed 99) plus edge cases and server checks. 18 of 18 passed.
Benchmarks: five repetitions, median; server: wrk, 4 threads, 64 connections, 10 s, three trials.
Machine: Google g2-standard-8, 8 vCPU, 31 GB, Ubuntu 24.04.5, kernel 7.0.
Versions: Node 26.15.1, Bun 1.5.0, Python 3.15, Rust 1.101.0, Blood 0.0.28, Rattle commit 3237c149.
Codex reviewed all 18 programs (REVIEW.md). Servers must answer others within 1 s behind a silent client; server benchmark pinned to one core.

## Medians (rust, node, bun, python, blood, rattle)
report 5M lines s: 0.69, 1.86, 1.52, 5.45, 0.40, 0.43
report 5M peak MB: 2.5, 76.2, 56.7, 15.3, 2.5, 1.9
status req/s: 10526, 11695, 23251, 10394, 35408, 11049
server MB after load: 5.1, 147, 57, 22, 2.7, 1.1
session USD: 0.58, 0.63, 0.69, 0.43, 2.24, 3.75
output tokens: 17814, 18384, 20512, 13629, 34417, 60327
session seconds: 169, 211, 227, 129, 417, 805
program lines: 337, 269, 241, 208, 477, 648; Rattle proof lines 340
clean build s: rust 4.6, blood 2.0, rattle 515 (includes checking core and std); rebuild: rust 4.2, blood 1.0, rattle 15.8
Total of 18 sessions: 24.92 USD.

## First run (31 Dec 2026, commit 7d226f1 of the repository)
Server req/s: Rust 35704, Rattle 36469, not pinned; their servers made a second client wait about 5 s.
Bun servers used node:http; one peaked at 2538 MB.

## Rattle setup
bootstrap.sh: 5:24:26 wall, peak 7652168 KB; app sessions ran on the same VM during its first part.
README: research preview, not for production. https://github.com/anthropics/rattle

## Bun 1.5 (vendor claims, not measured by us)
https://bun.com/blog/bun-v1.5 - released December 18, 2026; "Idle servers use 71% to 91% less CPU";
Bun.serve() and bun build default to production; idleTimeout "never fires early", default 10 closes after 10 to 14 seconds.

## Other
Bun sessions 1 and 3 say they skipped Bun.serve: about 8 s to drop a stalled request, own 400/501 replies (session notes).
Blood: https://github.com/anomalyco/blood

## Planted bugs (results_bugs.jsonl)
Same three bugs in run 1 of each stack. Rust, Node, Python, Blood: tests caught all three. Bun: two; one past the end has no visible effect in that program. Rattle: all three refused by the build.
Lookup one past the end: Rust, Python and Blood tests hung until a time limit stopped them.
Rerun: python3 harness/verify.py <folder>
