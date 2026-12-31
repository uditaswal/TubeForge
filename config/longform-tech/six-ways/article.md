We asked Claude to write the same small log tool six ways: Rust, Node, Bun 1.5, Python, Blood and Rattle. Each program came from a fresh session with the same specification and prompt, and we did it three times per stack. This article has the numbers from the video and the details that did not fit.

Code, raw data and prompts: [github.com/uditaswal/logsmith-six-ways](https://github.com/uditaswal/logsmith-six-ways). Claude wrote the application code.

## Prerequisites

- Comfort reading short code snippets.
- A basic idea of compiling, testing and HTTP servers.

## The app

`logsmith report <file>` reads a web server log of `METHOD PATH STATUS BYTES` lines and prints totals, a count per status code and the ten busiest paths. `logsmith serve <file> <port>` answers that report over HTTP. One part had to be written by hand: a binary search over fifteen status codes. The rules were standard library only, one thread, no third-party packages, no hand-written vector code and no custom hash functions.

## How we measured

The machine was a Google g2-standard-8 (8 vCPU, 31 GB, Ubuntu 24.04.5). Every program first had to pass a test it had never seen: a 200,000-line log with awkward cases, and checks of the server routes. All 18 passed. Then we timed the report on one and five million lines (five runs, median) and loaded the server with 64 connections for ten seconds, three times, with `wrk`.

Versions: Node 26.15.1, Bun 1.5.0, Python 3.15, Rust 1.101.0, Blood 0.0.28, Rattle commit 3237c149.

## Results

| Median of three | Rust | Node | Bun | Python | Blood | Rattle |
|---|---|---|---|---|---|---|
| Report, 5M lines (s) | 0.64 | 2.51 | 1.50 | 5.64 | 0.38 | 0.47 |
| Peak memory (MB) | 2.7 | 138.7 | 61.7 | 12.9 | 2.8 | 121.7 |
| Requests per second | 35,704 | 11,792 | 19,082 | 10,344 | 34,396 | 36,469 |
| Server memory after load (MB) | 2.4 | 167 | 1,941 | 21 | 3 | 25 |
| Program lines | 330 | 245 | 235 | 189 | 386 | 382 |
| Writing cost (USD) | 0.55 | 0.61 | 0.75 | 0.43 | 2.17 | 5.98 |
| Output tokens | 17,160 | 18,466 | 21,804 | 13,522 | 28,159 | 99,281 |

The three compiled servers are too close to rank: the same server varied by about a quarter between bursts.

## Notes on each stack

**Rust.** Streamed the file, so memory stayed under 3 MB. Its server handles one connection at a time, so a silent client made the next one wait about five seconds. The Rattle programs did the same.

**Node.** No surprises: about 12,000 requests a second and about 170 MB.

**Bun 1.5.** Faster than Node on both the report and the server. All three programs used `node:http`, and under our load one reached 2.5 GB before dropping to about 54 MB after a minute of rest. A control using `Bun.serve` stayed under 140 MB and served about 28,000 requests a second. Bun 1.5 was released on 18 December 2026. The Bun team reports 71% to 91% less CPU for idle servers, says `Bun.serve()` and `bun build` now default to production, and says `idleTimeout` never fires early; see the [release post](https://bun.com/blog/bun-v1.5). We did not measure those claims.

**Python.** Cheapest to write and shortest, slowest on the report, small memory.

**Blood.** The fastest report and a build of about two seconds. Claude had to read the language guide first, which shows in the cost. Our first three sessions could not build because we had not installed Clang; we discarded them and ran three new ones. [Project](https://github.com/anomalyco/blood).

**Rattle.** Building the compiler took 5 hours 24 minutes and 7.7 GB of memory at peak; the first application build took about nine minutes because it checks `core` and `std`; a rebuild after an edit took about 16 seconds. The programs came with about 700 lines of proofs. What was proved differed between the three: one proved the whole report, two did not prove the cut to ten paths, and the network code was only tested in all of them. It is a research preview, not for production. [Project](https://github.com/anthropics/rattle).

## Planted bugs

We planted three bugs in the first program of each stack: the lookup misses the last entry, it runs one past the end, and the top ten lists nine. In five stacks the programs' own tests caught all three, sometimes only because a time limit ended a hung test. In Rattle the build refused all three.

## Which would we pick

This is opinion. Rust for a service you keep for years; Python for a script you will change tomorrow; Bun or Node where the team already works in JavaScript, after measuring the exact server you ship; Rattle for a small core where one bug is very expensive. Blood is worth watching.

## Limits

One small task, one machine, three programs per stack, one model. Costs are list-price figures reported by the coding tool. A larger program could rank these differently.

## Try it

Give your coding agent `spec/SPEC.md` from the repository, ask for logsmith in your language under the same rules, then run `python3 harness/verify.py <folder>`.
