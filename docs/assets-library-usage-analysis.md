# Was the operator's asset pack used? (analysis, 9 Dec 2026)

Question: the operator imported a 20 GB "Creator Ka Ghar" pack during the session "Payment tracing across distributed services" to help with
video editing. Did the videos use it, and how should it be used?

## Verdict: no, not in either tech long-form
| Video | Sound effects | Music | Fonts / overlays / footage |
|---|---|---|---|
| Observability From Zero (job `8f02802e`, final rendered 8 Dec 09:47) | the 16 earshot-made `.wav` files in `data/longform-tech/sfx/` (`spec.json` `sfx_dir`) | City Lights by Snoozy Beats, CC BY 3.0, supplied by the operator from outside the pack | none; whiteboard art from Codex, logos from Simple Icons |
| Laravel Go/Rust (job `9436c12f`, built later on 8 Dec) | the same 16 synthetic files | the same City Lights track | Caveat and JetBrains Mono (OFL, `assets/longform-tech/fonts`); no overlays |

Evidence (checked 9 Dec):
- `grep -rl assets-library` over `src/`, `config/`, `scripts/` and the long-form docs finds nothing but `docs/assets-library.md` itself: no renderer, spec or script reads the pack.
- `data/assets-library/curated-sfx.json` (the output of task T1) does not exist, and the spec key `sfx_library: "curated"` (T2) is not implemented.
- Timing: Observability was already rendered when the pack was extracted (extraction and index 8 Dec, 10:32-12:24). Laravel came after the pack but kept the existing synthetic SFX because the catalogue and mixer hook did not exist yet.
- The operator's own supplied music was not taken from the pack's `new one/Music/` folder, and that folder must not be used (below).

## Why it was not used
1. **Nothing was wired.** The pack was scanned and indexed (10,493 files, 7.9 GB on disk; zip parts 003-007 never arrived, so "20 GB" is really about 8 GB) and a rights table was written, but tasks T1-T6 in `docs/assets-library.md` were all NOT STARTED at the time of this analysis (9 Dec). They have since been implemented as library code with tests (see that file); no finished video uses the pack yet.
2. **Most of it is unusable for monetised videos** (rights verdicts in `docs/assets-library.md`): commercial songs and YouTube rips, Pinterest-downloaded videos and another creator's Instagram assets are "do not use".
3. **It does not fit a tech explainer.** Anime whooshes, emoji packs, meme-style assets and light leaks suit Mahabharata stills, not black or blueprint dev videos; YouTube's repetitive-content policy argues for varying, not stamping, layers.

## What is actually usable (counts from `data/assets-library/library/index.json`)
| Group | Files | Size | Playing time | Use for tech videos |
|---|---:|---:|---:|---|
| Sound effects (`All sfx`, `NEW SFX ALL`, `new one/SoundFX`) | 6,526 (6,462 audio) | 3.46 GB | about 618 min | **Yes, modestly**: the biggest win |
| Overlays, paper tears, animated arrows and letters | 137 | 1.00 GB | about 19 min | One layer per Short or chapter; keep light leaks off tech |
| Fonts (`new one/Fonts`) | 2,079 (1,933 font files) | 0.83 GB | n/a | Only OFL/Apache families, each checked |
| Unreviewed images and misc | 1,108 | 0.40 GB | n/a | Avoid by default (unknown origin) |
| Do not use (music, Pinterest videos, other creators' assets) | 643 | 2.71 GB | about 1,162 min | **Never** |

## How to use it in future (ordered by payoff)
1. **T1 curated SFX catalogue first** (about 150 takes in the 15 cue families the kit already uses: tap, click, tick, key, whoosh, rise, thud, alert, error, sms, tear, shred, crack, fizz, soft). Measure with earshot `measure` (no models) and pick 5+ takes per family from the generic packs (Cinematic, Whoosh, Paper, Keyboard & Mouse, Button, Switch, Notifications, The Edit Sprint pack).
2. **T2 swap the long-form kit's 16 synthetic sounds for a seeded pick from that catalogue** (`sfx_library: "curated"`), vary the seed per video and write the picked takes to the style ledger. Keep the existing rules: at most one cue per scene, modest levels, caused by something visible.
3. **T6 rights gate before any more wiring:** the renderer refuses files under the "do not use" folders (with a test), so nothing risky can enter a render by accident.
4. **T5 fonts:** copy only the vetted OFL families with their licences into `assets/fonts/`, one family per series arc.
5. **T3/T4 overlays and paper-tear transitions** only for the Mahabharata/Kahani line (one series at a time), not tech videos.
6. Record every pack asset used in the video's credits file as "operator-supplied, licence unverified" and keep the pack's music out of every render.

Next step for this checkout: do T1 + T6 (no paid calls, no model downloads), then re-render nothing: apply the catalogue to the next new video, not to published ones.
