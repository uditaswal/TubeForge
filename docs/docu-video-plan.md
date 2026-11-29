# Illustrated documentary pipeline (10-minute, landscape, any topic)

Branch `feat/docu-video-pipeline` (worktree `../tubeforge-docu`, from `feat/kahani-video-engine` at `ac3eb50`). Not pushed.
Status labels as in `AGENTS.md`. Owner: Claude. Nothing here publishes or approves anything.

## Goal
Topic in, a 1920x1080 narrated film of about 10 minutes out: a script plan from Codex CLI, still images in one style,
Kokoro narration, word-timed captions, slow pans and zooms, a mastered mix. History ("how one bullet led to the First
World War") is the first topic; nothing in the code knows about history, only the `style` and `topic` fields do.

## Design choices
- **Package `src/tubeforge/docu/`**, light imports, every model/voice/image call injected (tests use fakes).
- **ffmpeg, not Chromium**, for stills: one `zoompan` clip per shot, resumable, then concat, then one final pass with ASS
  captions. The host has 3.7 GiB RAM; a 10-minute HyperFrames capture would not fit. HyperFrames stays the choice for
  animated overlays (maps, charts) later.
- **Images**: `FolderProvider` (operator drops files from Gemini/ChatGPT, named `<id>.png`), `CodexImageProvider`
  (one `codex exec` per image, hard `max_images`; whether this Codex build can generate images is **NOT MEASURED**),
  `PlaceholderProvider` (labelled cards for dry runs; a marker file stops them reaching a real render).
- **Script**: the plan JSON (`schema.py`) is the contract. `script_prompt.py` builds the writer prompt and JSON Schema for
  `codex exec --output-schema`; `parse_plan` returns reasons, never silently fixes.
- **Length is checked before spending**: 2.5 words/s estimate until the voice is measured; a shot may not stay on screen
  over 12 s.

## Tasks
| # | Task | Status |
|---|------|--------|
| D1 | Plan schema, prompt, storyboard, image providers | VERIFIED (25 fake-backed unit tests; a real plan parsed) |
| D2 | Timeline, Ken Burns filters, ASS captions, ffmpeg render, orchestrator, QA probe, `scripts/docu_make.py` | VERIFIED for a draft: 668 s 1920x1080 25 fps h264/aac, -14.3 LUFS, TP -1.95; probe contract passes; contact sheet viewed |
| D3 | One Codex call for the WWI plan | VERIFIED: 1,451 words, 60 scenes, 31 images, 5 sources; read, accurate, one story thread; the operator has not reviewed the wording |
| D4 | Can Codex CLI generate images? | VERIFIED: yes, but its sandbox cannot save the file; the provider takes Codex's own copy from `~/.codex/generated_images/<session id>/`. Style held across 17 images, no text in any |
| D5 | Full render | VERIFIED as a first cut: all 31 Codex images, 668 s, 1920x1080, QA probe clean, contact sheet viewed (varied pictures, no text). The operator has not watched it; captions are off on 15 lines; shot transitions are dips to black |
| D8 | `--provider codex-sheet`: four pictures per Codex call (2x2 contact sheet, cropped apart) | VERIFIED on one real sheet: clean gutters, one style, no text; panel is 836x470 before the 2.3x Lanczos+unsharp upscale, a little softer than a native image; not yet run on a whole film. A film of 31 images takes 8 calls instead of 31. |
| D6 | Cross-dissolves (now short dips), music bed, map overlays | NOT STARTED |
| D7 | Worker job kind / Batch plans select, landscape QA profile | NOT STARTED (Codex owns the long-form lane: coordinate) |

**Next:** the operator watches `artifacts/review/docu-ww1/final.mp4` and sends timestamped notes. Fixes worth doing first:
cross-dissolves instead of dips, caption timing on number-heavy lines (word-count mismatch with Whisper), a quiet music bed.
Codex's image tool is rate-limited (17 images used the allowance, the other 14 waited for the reset); budget about 30 images per film.

## Commands
```
scripts/docu_make.py prompt --topic "..." --out data/docu/<run>      # no call
scripts/docu_make.py plan   --out data/docu/<run>                    # ONE Codex call
scripts/docu_make.py check  --plan data/docu/<run>/plan.json
scripts/docu_make.py images --plan ... --out ... --provider folder|codex|placeholder
scripts/docu_make.py render --plan ... --out ... --provider folder   # heavy: run in the background
```

## Open risks
- Repetitive-content policy: distinct story, real sources, a stable style; the description states AI voice and images.
- Cross-dip fades every few seconds may look choppy: D6.
- Facts: every scene cites sources; the operator still reads the plan before any render.
