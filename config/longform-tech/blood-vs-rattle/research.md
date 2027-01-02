# Research notes: Blood vs Rattle (checked 31 Dec 2026)

## Rattle (primary: https://github.com/anthropics/rattle)
- Repo created 2026-12-17. Apache-2.0. 34.6k stars (GitHub API 34564). 3.0k forks.
- README: "Research preview. Not maintained and not accepting contributions."
- README: "AnTT and Rattle both have known holes, and there may be more. Please do not use either for production use cases."
- README: "Rattle only supports x86-64 Linux". Bootstrapping takes "four to six hours on 12 cores with 32 GiB of memory". Running needs 16 GiB and about 10 GB disk.
- README example: "requires { index < length self.now }"; the accessor "has no bounds check, since each caller proves that the index is in bounds."
- Contracts are checked by AnTT. The frontend (source to MIR) is trusted, not proved. Ownership with a borrow checker.
- README claim (preliminary): verified zlib decompresses whole files "about 1.5x as fast as libdeflate".
- Examples: rattle/examples/zlib, rattle/examples/ray_tracer.
- https://github.com/anthropics/rattle/pull/1702 "No Thanks": 855 reactions, 143 comments (GitHub API).
- https://github.com/anthropics/rattle/pull/1685 "No Thanks": 650 reactions.
- https://github.com/anthropics/rattle/pull/1630 "Propose MITNC-1.0 as Rattle's root license for new work" (MIT + NO CLAUDE).
- PR list also shows "Remove all repository files".

- README goals (aims, not results): "10x faster debug builds than Rust" and "less than 100ms from an edit to a binary in incremental mode".

## Blood (primary: https://github.com/anomalyco/blood)
- Repo created 2026-12-12. MIT. 28.5k stars on the page.
- README: "Blood is early pre-alpha and will change a lot, with no backward compatibility before 1.0." "The ownership checker has known gaps." "We're not taking outside pull requests."
- "Blood checks ownership at compile time, with no garbage collector and no lifetime parameters."
- Security policy: requires and ensures are "checked while the program runs. They are not proofs."
- Commands: curl -fsSL https://blood-lang.org/install.sh | sh ; blood new hello ; blood test ; blood run
- Platforms: Linux x86-64 and arm64, macOS Apple Silicon; Windows experimental.
- README example: page_count(rows) = rows / 25; "With seed 0, blood test shrinks the input from 535 rows to 1 row."
- Services: functions list needs { ... }; tests use provide.

## Third party: one developer, one machine
https://dev.to/rumendimov/blood-vs-rust-i-tested-opencodes-new-ai-first-language-in-claude-code-tokens-speed-traps-1am9
- install.sh v0.0.25 took 6.34 s; Rattle setup 4h 43m.
- blood check 57.65 ms vs cargo check 76.31 ms; blood build 268 ms vs cargo build 116 ms.
- Parser 147.2 MB: Rust 53.5 ms, Blood view version 76.2 ms, naive 145.3 ms.
- Claude Code: Blood $1.02, Rust $0.44, both 6/6 tests.
- .to_u32() silently truncates 5,000,000,000 to 705,032,704.

- Unannotated -> str slices heap-allocate: 2,000 allocations vs 0 with view str.
- m.get(k) deep-clones; get_view borrows.
- Default Map is unseeded (HashDoS with untrusted keys); use std.SecureMap.

## Projects (authors' own claims)
- https://github.com/context-dot-dev/blood-browser 5.5k stars. Crawl of 933 pages: 29 MB vs Chromium 1,011 MB. "It hasn't had a security audit."
- https://github.com/erkamyaman/blood-native 658 stars.
- https://github.com/Heman10x-NGU/llama.blood 295 stars. "up to 3.92x" with 16 agents; 0.90x with 1 agent.
- https://github.com/G-man3207/Hemoglobin 194 stars.
- https://github.com/bikinmotion/bloodmotion 352 stars. 60 s film 16.1 s vs HyperFrames 110.7 s.
- https://github.com/Dafenxz0/blooddesk 484 stars.

## Our own measurement (31 Dec 2026)
Blood Browser 0.1.13 and Chromium 156, `screenshot` of one tiny local HTML page on this server, peak summed PSS of the process tree, warm runs 2 and 3:
Blood Browser 24 MB / 22 MB (0.30 s / 0.07 s). Chromium 382 MB / 390 MB (5.66 s / 2.72 s). First (cold) runs: 63 MB and 406 MB. One page, one machine.
