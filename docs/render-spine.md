# One production spine for every narrated video

Branch `feat/render-spine` (from `dev` 4c10b1a), worktree `../tubeforge-spine`. Started 29 Nov 2026.

## Why

Story Shorts, Kahani Shorts, Docu (long form), the Dharma Darpan reels and the standalone `reels/` builders each grew their
own copy of the same stages: load Kokoro, speak sentence by sentence, time the words with Whisper, polish the voice, duck a
music bed, master to −14 LUFS, mux, check the encoded loudness, grab a thumbnail. Each new look started by copying the last
working one. The fix is one spine; only the picture (the renderer) and the prompt profile differ.

```
script (writer) → voice (media.voice / providers.voice) → word timing (media.word_timing | pipeline.alignment)
 → mix (media.mix) → master (media.mastering) → [renderer from pipeline/registry.py] → finish (media.finish) → qa_check → review → publish
```

Clips and Live clips cut existing footage and keep their own media code inside `src/tubeforge/clips/` on purpose (boundary rule).

## Tasks

| Task | What | Status |
|---|---|---|
| T1 | `pipeline/registry.py`: every pipeline (Story, Kahani, Docu, Long-form script, Clips, Live clips, retired 16:9) with how a job selects it and its shared stages. The orchestrator routes Kahani and long-form through it instead of string comparisons. `GET /api/pipelines`; read-only "Video pipelines" panel on `/settings`. | IMPLEMENTED |
| T2 | `media/mastering.py` (moved from `rendering/kahani/mastering.py`, which is now an alias of the same module). Story's clear mode, Kahani and Docu use it. `media/mix.py`: one narration-over-bed chain (`narration_mix`, `master_or_glue`) replacing the copies in `pipeline/kahani_short.py` and `scripts/docu_make.py`. | IMPLEMENTED |
| T3 | `media/word_timing.py` (moved from `rendering/kahani/alignment.py`, alias kept). Kahani and Docu use it. Story's English aligner (`pipeline/alignment.py`) is unchanged: merging it needs a real-audio A/B first. | IMPLEMENTED (Story merge NOT STARTED) |
| T4 | `media/voice.py`: one cached Kokoro engine per model file (by path plus model identity). The Story provider, Kahani and Docu share it, so one model is loaded once (about 300 MB on a 4 GB host). | IMPLEMENTED |
| T5 | Retired 16:9 boxes (prompt v1–v7, `rendering/preview.py`, `rendering/animated_*.py`): new jobs were already refused at `TOPIC_CREATED`; the registry marks them retired and not selectable. Deletion needs two steps: **T5a** move `providers/fake.py` and `tests/test_pipeline_orchestrator.py` (67 tests, about 29 min) onto Story (`m6-content-v8`) packages, because the fake writer still returns 16:9 packages and most orchestrator tests run through this path; **T5b** delete the narration/caption/PreviewRenderer branches. Old jobs could then no longer be re-rendered. | BLOCKED (T5a is its own project; T5b needs operator approval) |
| T6 | Reels: the Rani reel's `src/` already is the default Kahani template. Removed the copies around it: `reels/rani-lakshmibai/tools/make_audio.py` (standalone Kokoro + synth + mix, superseded by `pipeline/kahani_short.py`; in git history) and the hand-built HyperFrames project and mux in `scripts/dharma_reel_render.py` (now `hyperframes_renderer.build_project` and `media.finish.mux`). Still open: **T6b** make the Dharma Darpan drawn reel a template selectable from a `KahaniPlan` (TSX and schema work, judged by watching a render). | IMPLEMENTED (T6b NOT STARTED) |
| T7 | `AGENTS.md` rule "One production spine". | IMPLEMENTED |
| T8 | Long form: wire an approved long-form script (`long_form/`) into the Docu renderer as a dashboard job. Landscape rendering (LF3) is frozen until the operator reopens it; the registry shows Docu as "cli only" and long form as "script only". | BLOCKED (frozen) |
| T9 | Storyline profiles (Codex, `docs/storyline-autopilot-review.md` on `codex/test-resource-review`): a profile picks a registry key (`kahani` for the Mahabharat series) instead of adding a pipeline. Codex's branch is 174 commits behind `dev` and its migrations `20261129_0035/0036` must be renumbered after `dev`'s `20261129_0042`. | NOT STARTED (Codex's branch) |

## Acceptance

- Focused tests: `tests/test_render_spine.py` (registry routing, alias identity, voice cache, mix chain, Shorts gate, `/api/pipelines`),
  plus the existing Kahani, Docu, Shorts audio, Kokoro and Settings tests.
- Real artifact (needed before VERIFIED): one Kahani Short and one Docu render made after this change, inspected by frames and
  `qa_check.py`, with loudness inside −15..−13 LUFS and true peak ≤ −1.5 dBTP.
- Signed-in `/settings` screenshots at 390, 768 and 1440 px showing the pipelines panel.

## Evidence (29 Nov)

- Focused tests: 132 passed (`test_render_spine`, Kokoro, voice blend, runtime settings, Kahani mastering/alignment/captions/pipeline/local,
  Docu, Shorts audio). Second batch: 74 passed, 12 failed; the same 12 fail on unchanged `dev` 4c10b1a (11 in
  `test_long_form_service.py`, 1 `NameError` inside `test_pipeline_orchestrator.py::test_notes_only_reference_short_researches_sources_before_writing`).
- Real audio after the change: the accepted T11 Kahani plan with local Kokoro, real Whisper word timing and the stub picture
  (`scripts/kahani_render_plan.py --voice-provider kokoro --stub-render`): 54.5 s, 148 words, −14.3 LUFS, −2.0 dBTP; `qa_check.py`
  results match the accepted T11 run (−14.3 LUFS, −1.9 dBTP, same 33-stretch music-under-speech warning). The HyperFrames picture
  and a Docu render after the change are still to do.
- `/settings` pipelines panel, signed in, 390/768/1440 px: no sideways scroll, no console errors.

## Evidence (30 Nov)

- Docu after the change: `docu_make.py render` of the Dharma Darpan Format A plan (folder images, Kokoro `hm_omega`, no captions):
  70.76 s 1080x1920, mastered −14.74 LUFS / −1.99 dBTP (original −14.69 / −1.99); contact sheet shows all 10 shots in order.
  This run found and fixed a missing `mastering` import in `docu_make.py`; `test_docu_make_render_wires_every_shared_audio_hook` now covers it.
- Kahani after the change, full production path (`KahaniLocalProducer` in the worker image with this branch's `src`): T11 plan, 54.5 s
  1080x1920, −14.3 LUFS / −2.0 dBTP, 993 s; contact sheet matches the accepted T11 sheet scene for scene; `qa_check.py` same results
  as T11. The deployed image (built 28 Nov) lacks React/esbuild and the reel sources that `dev`'s Dockerfile now installs:
  **Kahani production needs an image rebuild** (`scripts/restart_stack.sh`).
- Story audio: the default master chain passes (−14.37 LUFS / −2.05 dBTP on a 34 s Kokoro narration). The optional clear mode
  (`clear_narration`) misses the gate on the same input (−15.57 LUFS) on unchanged `dev` too: a pre-existing limit, not this change.
- Focused tests after the T6 edits: 137 passed.
