Anthropic released Rattle. Anomaly, the team behind OpenCode, released Blood. Both are aimed at a world where software agents write much of the code, and they answer that world in opposite ways. Rattle asks you to prove code is correct before it builds. Blood tries to make the write, check and test loop fast.

This article explains both ideas from first principles, says who measured each number, and lists what you should not rely on yet. Figures are as of 31 December 2026.

## Prerequisites

- Comfort reading short code snippets.
- A basic idea of what compiling and testing do.

## Why a new language for agents?

A coding agent works in a loop: write, check, test, repeat. Two things limit that loop. The first is waiting: if checking takes long, the agent gets fewer attempts. The second is trust: a passing test shows the code worked for the inputs you tried, not for every input.

Blood goes after the first problem. Rattle goes after the second.

## Rattle: prove it

Rattle looks like Rust and adds contracts. `requires` states what must be true before a call. `ensures` states what the function promises afterwards. One line from the project's README, quoted and not run by us:

```text
requires { index < length self.now }
```

Every caller has to prove that the index is in range. Because of that, the accessor in the example has no bounds check at run time.

The compiler turns functions into proof obligations, and a proof checker called AnTT verifies them. The step from source code to the compiler's middle form is trusted rather than proven.

### What it costs

- The authors call it a research preview that is not maintained and not accepting contributions.
- They say both AnTT and Rattle have known holes and should not be used in production.
- It supports x86-64 Linux only.
- The README puts building the compiler at four to six hours on 12 cores with 32 GiB of memory.

## Blood: run it fast

Blood checks ownership at compile time, with no garbage collector and no lifetime parameters. When a value moves, the old owner can no longer use it, and the compiler refuses the code before it runs.

Blood also has `requires` and `ensures`, with a different meaning: they are checked while the program runs, and Blood's security policy says they are not proofs.

Its testing support shrinks failing inputs. The README example divides a row count by 25 to get a page count, which drops the leftover rows. With a fixed seed, the test first fails at 535 rows and shrinks to 1 row.

Functions can also list the services they need, such as a clock or a mailer, so tests can supply fakes without a mocking framework.

### What it costs

- The README calls it early pre-alpha, with no backward compatibility before 1.0.
- It says the ownership checker has known gaps.
- Outside pull requests are not accepted.

## The numbers, and who measured them

There is no head-to-head benchmark of Blood and Rattle. The timings below come from one developer's test of Blood against Rust on one machine.

| Task | Blood | Rust |
| --- | --- | --- |
| Check after a one-line edit | 58 ms | 76 ms |
| Debug build | 268 ms | 116 ms |
| Parser over 147 MB | 76.2 ms careful, 145.3 ms naive | 53.5 ms |
| One small Claude Code task, cost | $1.02 | $0.44 |

The same test found that `.to_u32()` silently truncated 5,000,000,000 to 705,032,704.

On the Rattle side, Anthropic says its verified zlib decompresses about 1.5 times as fast as libdeflate, and calls that result preliminary.

## Why developers are upset with Rattle

The repository filled with protest pull requests. The largest one, titled "No Thanks", had 855 reactions when we checked. Another proposes a licence called MIT + NO CLAUDE. These are open pull requests, not merged changes.

## What people are building in Blood

Within weeks of release there were a headless browser (Blood Browser), a mobile framework, a local model server, a web browser, an HTML-to-video engine and a remote desktop. Most are young and say so.

Blood Browser's authors report that a 933-page crawl used 29 MB against 1,011 MB for Chromium. Its README also says it has not had a security audit.

We ran it on one tiny local page on our own server. Peak memory was about 23 MB for Blood Browser and about 385 MB for headless Chromium, over two warm runs. One small page cannot tell you how a heavy web application behaves.

## Which should you pick?

- To try something on a laptop tonight: Blood.
- To explore proofs, with a large Linux machine: Rattle.
- To ship to real users now: neither. Use a mature language your team knows.

::quiz{id="blood-vs-rattle-quiz"}

## Sources

- [Rattle repository](https://github.com/anthropics/rattle)
- ["No Thanks" pull request](https://github.com/anthropics/rattle/pull/1702)
- [Blood repository](https://github.com/anomalyco/blood)
- [Blood Browser](https://github.com/context-dot-dev/blood-browser)
- [One developer's Blood vs Rust test](https://dev.to/rumendimov/blood-vs-rust-i-tested-opencodes-new-ai-first-language-in-claude-code-tokens-speed-traps-1am9)
