# Build a social carousel offline

Use the project Python environment with Playwright and the system Chromium at
`/usr/bin/chromium`. From the repository root, build a fixture into a new or
empty output directory.

```bash
scripts/with_disk_tmp.sh python scripts/carousel/make_carousel.py \
  config/carousels/laravel-go-rust/spec.json data/carousels/laravel-go-rust
```

The [observability fixture](../config/carousels/observability-payment/spec.json)
works the same way. Copy a fixture to draft a deck and set the exact public
URLs when available. A blank URL is accepted while a video link is pending.
The exported caption marks the missing link. Rebuild once the URL is known.

Use 5–10 slides with a cover first and a CTA last. Give each slide a headline.
Use `body` for stat and code slides, `items` for 1–4 bullet strings, or `rows`
for 1–3 comparison pairs such as `["Rust", "1,774 req/s"]`. Add an optional
`source` for attribution. Use a newline in the cover headline to set the coral
second line. The CTA automatically uses both video titles.

Headlines allow 85 characters, body copy 160, sources 95, and the combined
slide copy 350, including both titles on the CTA. Bullet items allow 80
characters each. Comparison labels and values allow 24 and 30 respectively.
Code allows up to four lines of 29 columns each. The browser checks the actual
layout at both sizes and stops on overflow.

The bundle contains ordered 4:5 and 1:1 PNGs, a square four-card X edit, the
five captions in `captions.json`, per-card text in `alt.txt`, and
`README.txt` for posting by hand. The X edit uses the cover, first two fact
slides and CTA. Put the two facts that work best together immediately after
the cover. The zip contains the complete bundle.

Caption budgets and link placement come from the
[carousel research and review](carousel-research.md). YouTube and Facebook
use the reported composer budgets as local limits. X counts each explicit
video URL as 23 weighted units. Threads uses the long video URL first and
the Short as a fallback, with the topic added through the native composer.
