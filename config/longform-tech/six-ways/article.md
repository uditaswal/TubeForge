We asked Claude to write the same small log tool six ways: Rust, Node, Bun 1.5, Python, Blood and Rattle. Each program came from a fresh session with the same specification and prompt, and we did it three times per stack. This article has the numbers from the video and the details that did not fit.

Code, raw data and prompts: [github.com/uditaswal/logsmith-six-ways](https://github.com/uditaswal/logsmith-six-ways). Claude wrote the application code.

## Prerequisites

- Comfort reading short code snippets.
- A basic idea of compiling, testing and HTTP servers.

## The app

`logsmith report <file>` reads a web server log of `METHOD PATH STATUS BYTES` lines and prints totals, a count per status code and the ten busiest paths. `logsmith serve <file> <port>` answers that report over HTTP. One part had to be written by hand: a binary search over fifteen status codes. The rules were standard library only, no third-party packages, no unsafe code, no hand-written vector code and no custom hash functions; read the file in pieces; pick the top ten without sorting every path; and a silent or half-sent request must not delay another client by more than a second.

## How we measured

The machine was a Google g2-standard-8 (8 vCPU, 31 GB, Ubuntu 24.04.5). Every program first had to pass a test it had never seen: a 200,000-line log with awkward cases, and checks of the server routes, including a client that stays silent. All 18 passed. Then we timed the report on one and five million lines (five runs, median) and loaded the server, pinned to one core, with 64 connections for ten seconds, three times, with `wrk`.

This is the second run of the benchmark. In the first, the Rust and Rattle servers made the next client wait about five seconds behind a silent one, and no server was pinned to a core. We added the rule and wrote all 18 programs again. The first run is in the repository's history.

Versions: Node 26.15.1, Bun 1.5.0, Python 3.15, Rust 1.101.0, Blood 0.0.28, Rattle commit 3237c149.

## Results

| Median of three | Rust | Node | Bun | Python | Blood | Rattle |
|---|---|---|---|---|---|---|
| Report, 5M lines (s) | 0.69 | 1.86 | 1.52 | 5.45 | 0.40 | 0.43 |
| Peak memory (MB) | 2.5 | 76.2 | 56.7 | 15.3 | 2.5 | 1.9 |
| Requests per second, one core | 10,526 | 11,695 | 23,251 | 10,394 | 35,408 | 11,049 |
| Server memory after load (MB) | 5 | 147 | 57 | 22 | 3 | 1 |
| Program lines | 337 | 269 | 241 | 208 | 477 | 648 |
| Writing cost (USD) | 0.58 | 0.63 | 0.69 | 0.43 | 2.24 | 3.75 |
| Output tokens | 17,814 | 18,384 | 20,512 | 13,629 | 34,417 | 60,327 |

The server figures compare designs as much as languages: Blood uses `poll`, Node, Bun and Python use event loops, and Rust and Rattle start a thread per connection.

## Notes on each stack

**Rust.** Streamed the file, so memory stayed under 3 MB. All three started a thread per connection. That met the silent-client rule, and on one core it served about 10,500 requests a second. In the first run, answering one connection at a time, they served about 36,000, but that figure was not pinned to one core, so the two changes cannot be separated.

**Node.** No surprises: about 11,700 requests a second and about 150 MB.

**Bun 1.5.** Faster than Node on the report, and about twice as fast on the server. None of the three used `Bun.serve` for the final server; sessions reported that it was slower than the 5-second rule to drop a stalled request and answered some bad requests itself. In the first run all three used `node:http` and one reached 2.5 GB under load; these did not. Bun 1.5 was released on 18 December 2026. The Bun team reports 71% to 91% less CPU for idle servers, says `Bun.serve()` and `bun build` now default to production, and says `idleTimeout` never fires early; see the [release post](https://bun.com/blog/bun-v1.5). We did not measure those claims.

**Python.** Cheapest to write and shortest, slowest on the report, small memory. Batch parsing with a regular expression in one program does more of its work inside library code than line-by-line parsing in another.

**Blood.** The fastest report, the fastest server and a build of about two seconds. Each session read the language guide first, which shows in the cost. [Project](https://github.com/anomalyco/blood).

**Rattle.** Building the compiler took 5 hours 24 minutes and 7.7 GB of memory at peak; the first application build took about nine minutes because it checks `core` and `std`; a rebuild after an edit took about 16 seconds. The programs came with about 340 lines of proofs. All three proved the binary search and the line parser. What they proved about counting and the top ten differed, and the network routing was only tested. It is a research preview, not for production. [Project](https://github.com/anthropics/rattle).

## Planted bugs

We planted three bugs in the first program of each stack: the lookup misses the last entry, it runs one past the end, and the top ten lists nine. In Rust, Node, Python and Blood the programs' own tests caught all three, sometimes only because a time limit ended a hung test. In Bun the tests caught two; the third change had no visible effect in that program, so no test could fail. In Rattle the build refused all three.

## Which would we pick

This is opinion. Rust for a service you keep for years, with an event loop or a thread pool in place of a thread per connection; Python for a script you will change tomorrow; Bun or Node where the team already works in JavaScript, after measuring the exact server you ship; Rattle for a small core where one bug is very expensive. Blood is worth watching.

## Limits

One small task, one machine, three programs per stack, one model. Costs are list-price figures reported by the coding tool. A larger program could rank these differently.

## Try it

Give your coding agent `spec/SPEC.md` from the repository, ask for logsmith in your language, following the specification, then run `python3 harness/verify.py <folder>`.
