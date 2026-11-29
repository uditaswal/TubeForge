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
| D1 | Plan schema, prompt, storyboard, image providers | IMPLEMENTED (unit tests written, not yet run) |
| D2 | Timeline, Ken Burns filters, ASS captions, ffmpeg render, run orchestrator, `scripts/docu_make.py` | IMPLEMENTED (same) |
| D3 | One Codex call for the WWI plan; operator reads it | NOT STARTED (needs go-ahead; about one call) |
| D4 | Image test: can Codex CLI generate one image? | NOT STARTED (one call, report cost first) |
| D5 | Dry run with placeholders + fake voice, then real Kokoro render in the background | NOT STARTED |
| D6 | Cross-dissolves between shots (now short dips), background music bed, map overlays | NOT STARTED |
| D7 | Wire as a worker job kind / Batch plans select, QA profile for landscape long-form | NOT STARTED (Codex owns the long-form lane: coordinate) |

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
