# Long-form animation styles (three 32 s samples, one narration)

Branch `exp/longform-animation-styles` (from `dev`). Status: **IMPLEMENTED as a style study; not integrated into the dashboard or the registry; nobody has watched the
samples in full or listened to them.** It replaces the judgement on the earlier Pillow sample (`exp/longform-animation-sample`), which this study did not reuse except for its audio and script.

Samples (`out/`, 1280x720, 30 fps, same audio in all three, -14.93 LUFS / TP -2.38, full decode clean):

| File | Style | Render time for 31.9 s (this host) | Size |
|---|---|---|---|
| `out/puppet-cartoon.mp4` | **A. Puppet cartoon**: original round-faced cast, lip sync from the narration loudness, blinks, gestures, hand-drawn line boil, painted flat rooms, Anton punchlines | 238 s (7.4x real time, about 4 fps) | 9.2 MB |
| `out/living-atlas.mp4` | **B. Living atlas**: schematic isthmus map, route, contours, zoom to the lake, engraved blueprint plate of the lock, drawn elevation profile, serif typography | 77 s (2.4x) | 4.5 MB |
| `out/flat-cutaway.mp4` | **C. Flat cutaway explainer**: flat vector cross-section, step chips, level-gap gauge, particles, overview staircase, big-type close | 72 s (2.3x) | 2.2 MB |

`out/compare.png` shows the three at the same six moments (rows: A, B, C).

## What the reference does (Historically, "The Gulf Wars", 27.6 min)
Sampled frames across the whole video: (1) a small recurring cast of expressive cartoon puppets with big brows and mouths, in painted rooms and deserts; (2) animated war maps with flags, unit
markers and borders that change as the story moves; (3) prop inserts (trophy shelves, playing cards, a TV showing a map); (4) typographic punchlines ("OPERATION RED DAWN"). The pattern that keeps a viewer is
**variety of scene type on story beats** (character -> map -> prop -> punchline) with a talking character as the anchor, not one art style held for an hour. It is a hand-drawn production, so we copy the structure, not the drawings (all art here is original).

## Which animation to use
- **Engine for all three: GSAP timelines on SVG, rendered frame by frame in headless Chromium** (`engine/render.py`). `window.setT(t)` seeks a paused timeline, so frames are deterministic, any chapter can be re-rendered alone, and a voice edit
  does not redraw other chapters. GSAP 3.15.1 is vendored (`vendor/gsap.min.js`, GreenSock "no charge" licence, not MIT: check its terms before redistributing outside this repo).
- **Three.js was not used on purpose:** `AGENTS.md` forbids 3D and software-GL renders on this 3.7 GiB host. Everything is 2D SVG/CSS/Canvas-class work.
- **Lip sync is free:** the per-frame loudness of the Chirp narration drives each puppet's mouth (`ENV(t)`), plus scheduled blinks and loudness-scaled arm gestures. Shared pieces live in `engine/common.js` (beats, envelope, the lock cutaway geometry, ship shape).
- **Recommendation for a 15-60 minute video:** a *scene kit*, not one style. Use **A (puppet)** as the anchor for narration and humour (reference-like, but the costliest), **B (atlas)** whenever geography changes,
  **C (flat cutaway)** whenever a mechanism needs explaining, plus typographic punchlines (cheap). Alternate roughly every 15-40 s. This is a judgement from the reference and from render cost; **audience retention is not measured and cannot be inferred from a 32 s sample.**

## Cost at length (measured on this host, 30 fps, 720p; peak memory not measured)
Real-time multiples above give, for 60 min of finished video: A about 7.4 h, B about 2.4 h, C about 2.3 h; a mix of 50% A + 30% B + 20% C is about 4.8 h. Levers not yet tried: 24 fps (about -20%), dropping the displacement filter on still shots
(the filter is what makes A slow), rendering only changed frames, rendering one chapter per process so memory stays flat and a crash resumes. A 15-minute pilot is therefore feasible overnight; an hour is not an interactive job. Per AGENTS.md run one heavy job at a time and check memory pressure first.

## Reuse
- **Audio:** `audio/master.wav` is the Chirp 3 HD `en-US-Chirp3-HD-Charon` narration from the earlier Codex sample (`narration.txt`, three paragraphs, 543 characters, synthesized once, about US$0.016); `voice-1..3.wav` are its per-paragraph clips.
  The render muxes `master.wav` through the spine (`media.finish`) and measures the encoded loudness; no new Google call is made. Music and effects are intentionally absent so the comparison is about picture.
  For a new script use the tech Short pipeline's voice stage (`docs/tech-short.md`, Cloud Text-to-Speech Chirp 3 HD, not Gemini).
- **Cues:** sentence windows in `engine/common.js` (`BEATS`, `CUTS`) come from `silencedetect` on the master; where two sentences have no measurable pause the split is proportional to characters. Not word-aligned.
- **Content honesty:** the map, elevations and chamber sizes are schematic. The only facts are those in the narration (26 m, lake, gates, flow through passages below the chamber, levels equalise before the next gate opens). Panama Canal Authority: https://pancanal.com/en/design-of-the-locks/.

## Reproduce
```bash
cd <this worktree>; export TMPDIR=$HOME/tmp
PYTHONPATH=src ../Youtube_Video_Producer/.venv-benchmark/bin/python examples/longform_styles/engine/render.py examples/longform_styles/styles/puppet build/puppet
#   --stills 2,5,8,11   writes build/puppet/sheet.png and stops (seconds to look at; use it before a full render)
```
Needs Chromium at `/usr/bin/chromium`, Playwright (project venv), FFmpeg and `models/` is not needed. Each run removes its own `chrome-longform-profile`; check `pgrep -af chrome-longform` after a failure.

## Known limits and next steps
- No captions, no music, no SFX. The puppets have one pose set (standing, pointing, waving); a real cast needs reusable poses, expressions and a room kit (the reference has dozens).
- Style A draws a talking character in every scene by hand-placing it; a scene-kit schema (beats -> template + cast + props) is the next step before any dashboard work, and would plug in as a `rendering/` entry in `pipeline/registry.py` that reuses `media.*` like the `tech` pipeline.
- Hindi and other scripts: fonts used here are Anton, Inter and DejaVu; Devanagari needs a font check before use.

## Repository note
The pre-commit hook caps files at 1 MB, so full-quality renders (`out/*.mp4`) and the narration WAVs are git-ignored local artifacts. Committed instead: 640x360 previews in `out/preview/` and `audio/master.opus`. Rebuild the WAV with `ffmpeg -i audio/master.opus audio/master.wav` (lossy copy; re-synthesize with Chirp 3 HD for the exact original).
