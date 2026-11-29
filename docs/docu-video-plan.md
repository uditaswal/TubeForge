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
| D5 | Draft render | DONE with 17 of 31 images (Codex usage limit, resets 11:21 AM IST); 14 images substituted, so the second half repeats two pictures. **Draft, not publishable.** |
| D6 | Cross-dissolves (now short dips), music bed, map overlays | NOT STARTED |
| D7 | Worker job kind / Batch plans select, landscape QA profile | NOT STARTED (Codex owns the long-form lane: coordinate) |

**Next:** after the Codex limit resets re-run `images` (only the 14 missing are made), then `render` without `--draft`.
Whisper alignment fell back to the letter estimate on 15 lines (a word-count mismatch, likely years and numbers), so captions
are slightly off there. The render took 44 min on this host (Whisper small plus 85 shots): one render at a time.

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
