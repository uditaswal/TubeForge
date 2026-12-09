# ProTech thumbnail style (operator references, 9 Dec 2026)

The operator attached these two thumbnails as the look they want for **every future** ProtoTech long-form and Short thumbnail.

| Observability Finally Clicks | Laravel Killed PHP? Rust or Go? |
|---|---|
| ![Observability thumbnail](images/thumbnails/reference-observability.webp) | ![Laravel thumbnail](images/thumbnails/reference-laravel.webp) |

## What they have in common (the rules)
1. **Two-line headline, 4 words at most per line**, ultra-heavy sans (Inter/Anton class), white line + **coral-red keyword line** or one red word inside a white line ("KILLED"). Takes the top third; never wider than the frame.
2. **One question or promise**, not a topic label: "FINALLY CLICKS", "KILLED PHP?", "RUST OR GO?".
3. **Near-black navy background**, a faint glow behind the hero, neon edges (red, cyan, orange) and nothing else colourful.
4. **Real logos as the hero** (Laravel cube, Rust gear, Go gopher, Grafana, OpenTelemetry/Dynatrace-style marks), large, with a glow in their own colour. Trademarks belong to their owners (Simple Icons / official marks already in `assets/longform-tech/logos`).
5. **Split or panel composition:** either a versus layout (logo | VS | logo, tinted panels with slanted edges) or a rounded dashboard card with four tiles (Metrics, HTTP, Traces, Logs).
6. **A rounded, tilted red stamp for the number that sells it** ("29 MIN"); use it for length or a measured result, never an invented one.
7. **Brand tag** "PROTOTECH" in cyan monospace, letter-spaced, bottom-left.
8. Readable at 168 px wide: if the headline is not legible when shrunk, shorten it.

## How to build the next one
- 1280x720 for long-form, 1080x1920 cover for Shorts (the tech Short keeps its own layout); render from HTML with Chromium like `scripts/longform_tech/thumbnail.py`, so text is always spelled right (AI art never draws the words).
- The hero art may come from Codex, but the headline, stamp and logos are drawn by the page. Prompts say "no text".
- Facts on a thumbnail follow the same rule as the video: only numbers from `research.md` or measured values.
- Record the template in `docs/style-ledger.md`; vary the layout between videos (versus, dashboard card, logo-to-logos) so thumbnails do not become one stamped template.
