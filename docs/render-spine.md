# One production spine for every narrated video

Built on `feat/render-spine` (from `dev` 4c10b1a), merged into `dev` on 30 Nov (412523b); stack rebuilt and restarted the same day.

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
| T1 | `pipeline/registry.py`: every pipeline (Story, Kahani, Docu, Long-form script, Clips, Live clips, retired 16:9) with how a job selects it and its shared stages. The orchestrator routes Kahani and long-form through it instead of string comparisons. `GET /api/pipelines`; read-only "Video pipelines" panel on `/settings`. | VERIFIED (tests, signed-in captures) |
| T2 | `media/mastering.py` (moved from `rendering/kahani/mastering.py`, which is now an alias of the same module). Story's clear mode, Kahani and Docu use it. `media/mix.py`: one narration-over-bed chain (`narration_mix`, `master_or_glue`) replacing the copies in `pipeline/kahani_short.py` and `scripts/docu_make.py`. | VERIFIED (Kahani and Docu renders, 30 Nov) |
| T3 | `media/word_timing.py` (moved from `rendering/kahani/alignment.py`, alias kept). Kahani and Docu use it. Story's English aligner (`pipeline/alignment.py`) is unchanged: merging it needs a real-audio A/B first. | VERIFIED for Kahani (Story merge NOT STARTED) |
| T4 | `media/voice.py`: one cached Kokoro engine per model file (by path plus model identity). The Story provider, Kahani and Docu share it, so one model is loaded once (about 300 MB on a 4 GB host). | VERIFIED (real Kokoro: Story provider, Kahani, Docu) |
| T5 | Retired 16:9 boxes (prompt v1–v7, `rendering/preview.py`, `rendering/animated_*.py`): new jobs were already refused at `TOPIC_CREATED`; the registry marks them retired and not selectable. Deletion needs two steps: **T5a** move `providers/fake.py` and `tests/test_pipeline_orchestrator.py` (67 tests, about 29 min) onto Story (`m6-content-v8`) packages, because the fake writer still returns 16:9 packages and most orchestrator tests run through this path; **T5b** delete the narration/caption/PreviewRenderer branches. Old jobs could then no longer be re-rendered. | CLOSED by operator decision (30 Nov): keep the retired code; it stays blocked for new jobs and marked retired |
| T6 | Reels: the Rani reel's `src/` already is the default Kahani template. Removed the copies around it: `reels/rani-lakshmibai/tools/make_audio.py` (standalone Kokoro + synth + mix, superseded by `pipeline/kahani_short.py`; in git history) and the hand-built HyperFrames project and mux in `scripts/dharma_reel_render.py` (now `hyperframes_renderer.build_project` and `media.finish.mux`). T6b closed as not applicable: the Dharma Darpan drawn reel is one film (its scenes are written for that script), so it is rendered with the shared builder rather than turned into an episode template; the reusable Kahani template is the Rani reel. | VERIFIED (Dharma bundle through the shared builder; Kahani render 30 Nov) |
| T7 | `AGENTS.md` rule "One production spine". | IMPLEMENTED |
| T8 | Long form: wire an approved long-form script (`long_form/`) into the Docu renderer as a dashboard job. Landscape rendering (LF3) is frozen until the operator reopens it; the registry shows Docu as "cli only" and long form as "script only". | CLOSED by operator decision (30 Nov): long form stays script-only; Docu stays a command-line tool |
| T9 | Series layer (Codex): a series/story profile picks its pipeline through the registry. Done on this branch: `PipelineSpec.batch_profile`, `registry.batch_profiles()` / `for_batch_profile()`, `build_batch_request` routes through it, a test keeps `BatchShort.profile` and the registry equal, and the `/settings` panel shows each pipeline's profile value. Codex's side: see "Series layer integration" below. | IMPLEMENTED here; series side assigned to Codex (operator decision, 30 Nov) |
| T11 | One speech path (1 Dec): `media/speech_text.py` + `media/speech.py` (`Speaker`, `speak_plain`) used by Kahani, Docu, Story (long groups) and the Studio voice preview; `speech.chunk_chars` setting; spoken-form rules extended (times, phones, error codes, thousands). Evidence and decisions: `docs/speech-pipeline.md`. | IMPLEMENTED (tests, Whisper measurements; not listened to) |
| T12 | Reference-reel delivery (1 Dec): measured a supplied Hindi reel (`docs/reference-audio-analysis.md`); reel delivery preset (`media/delivery.py`, Settings `kahani.reel_delivery`, off), Kahani writer style block, `om-audio-delivery` skill, `scripts/audio_profile.py`, QA `reel-pace` / `closing-beat`, master prompt `docs/master-prompts/kahani-reel-narrator.md`. | IMPLEMENTED (measured; not listened to) |
| T13 | Watermark (1 Dec): chosen per video in Studio (off by default; text defaults to the channel name; font, colour, boldness, size, strength, italic, nine places or moving corners; safe-zone placement; live preview). `domain/watermark_choices.py`, `media/watermark.py`, Story (same ffmpeg pass), Kahani, Docu, classic layout; `docs/watermark.md`. | IMPLEMENTED (tested, browser-checked, one real Story render; not seen on a phone) |
| T10 | Image rebuild: the deployed worker image (28 Nov) lacks React/esbuild and the reel sources that `dev`'s Dockerfile now installs, so Kahani production could not run on the live stack. Rebuilt with `scripts/restart_stack.sh` on 30 Nov: all six services up, dashboard 200, and the live worker passes `KahaniLocalProducer.preflight()` (multilingual Whisper, HyperFrames, React/esbuild). | VERIFIED |

## State of `dev` and the series layer (30 Nov, 02:50)

`dev` and `origin/dev` are still at `4c10b1a` (this branch's base): nothing to merge. The newer work is Codex's **uncommitted**
series layer in `Youtube_Video_Producer` on `codex/test-resource-review` (base `078ad7e`, 174 commits behind `dev`): story profiles
(`db/story_profiles.py`, `api/story_profiles*.py`), ordered release (`pipeline/series_release.py`), deadline dispatch
(`pipeline/publication_deadline.py`), AI script revision, shared Studio options (`domain/studio_options.py`), migrations
`20261129_0035_story_profiles` and `20261129_0036_delivery_visibility` (down revision `20261108_0034`). It sits above the job
orchestrator: profile → episodes → `build_batch_request` → job → orchestrator → renderer → Day review → publisher.

### Series layer integration (contract for Codex)

Codex's uncommitted work was snapshotted on 30 Nov as branch `feat/storyline-series-snapshot` (d948e8e, 47 files; `reels/` left out
because `dev` tracks a newer copy; secret and large-file checks passed). Codex's checkout was not touched. Codex owns the integration.

1. Commit the series work on its branch, then merge `dev` into it (or rebase onto `dev`); do not continue on the stale base.
2. Migrations: `dev` already uses `20261122_0036_account_groups` … `20261129_0042_reference_only`. Renumber to `20261130_0043_story_profiles`
   (down revision `20261129_0042`) and `20261130_0044_delivery_visibility`; run the temporary-DB upgrade/downgrade round trip.
3. Pipeline choice: add `profile: Literal["standard", "kahani"]` to `StoryProfile` (default `"standard"`), copy it onto every episode's
   `BatchShort.profile`, and let `build_batch_request` route it (already registry-backed). Validate with `registry.for_batch_profile`.
   The Mahabharat series is `kahani` (language `hi`); never hard-code `video_style='story'` for it.
4. Accounts: link `dev`'s account groups (`social_accounts.group_id`) instead of a parallel account model.
5. Music: reuse `dev`'s `music_library/` (tags, rights tiers, suggest-by-story) rather than a second audio library UI.
6. Do not add audio, timing, mastering or render code: use `tubeforge.media` and the registry (`AGENTS.md`, "One production spine").
7. Keep the approval and exact-post rules; Instagram stays parked unless the operator reopens it.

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
  (`clear_narration`) missed the gate on the same input (−15.57 LUFS, also on unchanged `dev`). Fixed in `media.mastering.master_two_pass`:
  a first master outside the contract now gets up to three measured gain passes into a true-peak limiter aiming at −2.0 dBTP
  (`corrections` in the report). Result −14.90 LUFS / −2.25 dBTP, after AAC −14.92 / −2.26. Masters that already pass are unchanged.
- Focused tests after the T6 edits: 137 passed.

## Tech Shorts (7 Dec 2026)
The `tech` registry entry reuses the spine (`media.mix`, `media.mastering`, `media.finish`) and draws its own picture in `rendering/tech/`. Guide: `docs/tech-short.md`.
