# Kahani video engine: illustrated Hindi story Shorts in TubeForge

Branch `feat/kahani-video-engine` · worktree `/home/uditaswal/docker/tubeforge/tubeforge-kahani` · base `dev` @ `77e2a94`
Written 29 Nov 2026 from the Rani Lakshmibai reel built on 28 Nov (Remotion + SVG, outside the pipeline).
Supersedes the engine and pilot parts of `docs/faceless-shorts-integration-plan.md` (branch `feat/faceless-shorts-pilot`, `976cef9`). Its conflict table still applies.

## Goal

The goal is batch-created, illustrated Hindi/Hinglish story Shorts (history, kahani, mythology), 30–60 s at 1080×1920, made inside TubeForge.
Each Short costs **one script call**. Everything visual and audible is rendered locally from reusable templates, so no tokens are spent per frame.
**Focus: video creation.** The following are **parked** and must not be started from this plan:
- scheduling;
- Instagram upload;
- bulk upload and auto-publishing.

Everything ends at Day review, as today.

## How to use this plan (Codex and Claude)

- Each task is self-contained. It has an owner hint, dependencies, the files to read, the steps, acceptance commands and what is out of scope.
- To run work, say "read `docs/kahani-video-plan.md` and complete tasks T2, T3 and T5". Tasks whose dependencies are met can run in any order.
- **Owner hints:**
  - **[Codex]**: mechanical, fully testable work. Codex can finish these without asking.
  - **[Claude]**: needs visual judgement, meaning frames must be looked at.
  - **[Either]**: either agent can do it.
- **Rules for every task** (from `AGENTS.md`):
  - Work only on this branch or worktree. Commit after each task, with a message naming the task, e.g. `T3: ...`. Never push. Never use `--no-verify`. No AI attribution trailers.
  - No Claude or Codex **script** call without the operator's go-ahead, and no paid API. T12 is the only paid API in this plan, and it is gated.
  - Use `.venv-benchmark/bin/python` with `PYTHONPATH=src`. Run heavy renders in the background. Use `scripts/with_disk_tmp.sh` (because `/tmp` is a small RAM disk).
  - Status labels must be exactly **NOT STARTED / IMPLEMENTED / VERIFIED / BLOCKED**. Update the status table below in the same commit.
  - Same root problem after two repair attempts: stop. Write the evidence and two options under the task, mark it BLOCKED, and move on to another task.
  - Video work is VERIFIED only after frames are looked at (contact sheet) and `.agents/skills/om-video-quality/qa_check.py` passes.
- **Fresh worktree setup** (once):
  - `ln -s ../Youtube_Video_Producer/models models` (`tubeforge-dev` has no venv; the primary checkout does)
  - `ln -s ../Youtube_Video_Producer/.venv-benchmark .venv-benchmark`
  - Copy the YuNet model if the clips tests are needed (see `docs/HANDOFF.md`).
  - `doc-internal/` is git-ignored. Read `../tubeforge-dev/doc-internal/CONTENT_SKILLS_CONTRACT.md` from there.

## Status

| Task | Owner | Depends on | Status |
|------|-------|-----------|--------|
| T1 Register the Rani reel as a reference generation | Codex | none | IMPLEMENTED by another agent (`66af02e`, committed); its signed-in 1440/768/390 px check was not run here, so not VERIFIED |
| T2 Audio clarity report (measure the fog) | Codex | none | VERIFIED (29 Nov; see Done notes) |
| T3 Fix the foggy audio | Codex, then operator listens | T2 | IMPLEMENTED: the operator confirmed the earlier A/B after sample is clear; the new Shorts-master integration still needs its real-audio acceptance report |
| T4 HyperFrames port spike (one scene) | Claude | none | VERIFIED: decision GO (29 Nov) |
| T5 Kahani scene schema + character sheet | Codex | none (T4 may add fields) | VERIFIED |
| T6 Devanagari caption track | Codex | T5 | IMPLEMENTED |
| T7 Multilingual alignment for Hindi | Codex | T2 | IMPLEMENTED: ran on a real voice with no fallbacks; the 80 ms accuracy criterion is NOT MEASURED |
| T8 Scene template library (8 templates) + rigs | Claude | T4, T5 | **VERIFIED** for the 8 templates: template-driven order, `journey`, native sky and sun per time of day in sky-lit templates (interiors get a grade), queen and `Person` rigs recoloured from the `CharacterSheet`, redrawn horse head. Full variety plan rendered (50 s, real Kokoro voice, forced alignment, `qa_check.py` no FAIL; `t8-variety-full-sheet.jpg`, `t8-variety-full-qa.txt`). **Remaining:** interiors (court, vigil, confrontation) are graded, not re-lit; a `Person` look for a new rig kind beyond the six built-in ones |
| T9 `kahani` script profile in `yt-script` | Codex | T5 | VERIFIED: fixture and protocol checks passed, installed runner files and all 37 skill files match, and live no-generation preflight passed. No model call. |
| T10 Pipeline wiring + fake end-to-end run | Codex | T3, T5, T6, T7, T9 (T8 can be stubbed) | IMPLEMENTED: worker, exact script review, staged render bundle and a signed-in fake Day-review path are connected. Batch admission is connected and exercised in the signed-in fake workflow. Local small multilingual and base.en Whisper snapshots were copied into this worktree and their model hashes match the existing installation. The real Kahani scene bundle compiled using local React 18.3.1 and esbuild 0.25.0. The separate `tubeforge-kahani:check` image now contains those packages and reel sources; its local-model preflight passed, and the signed-in fake worker-to-review and local producer tests passed inside the built image (2 tests). It was rebuilt with the voice-provenance fix and the same wheel hash as the prepared host package; an isolated import smoke check passed. It is not deployed to the running stack. The latest image passed 13 focused worker-review, local-producer and Google voice tests. Full regression remains incomplete: 1,301 tests passed before a missing test-container configuration stopped the run; a corrected continuation was interrupted because database filesystem commits made it impractically slow. Real worker QA and signed-in browser checks remain outstanding. |
| T11 First real kahani Short (one live call) | Claude | T8, T10 + operator go-ahead | **VERIFIED** (29 Nov). One live call ($0.17), `qa_check.py` no FAIL, T3 thresholds met, contact sheet viewed, disclosure gate eligible; the operator watched it with sound and accepted it as is; and **it sits in the live Day review**, unapproved: imported on the operator's explicit go with `scripts/kahani_import_review.py` (backup taken first), verified from outside (`final_ready`, unclaimed, QA 0, no decision, files visible in the web container; `t11-live-import.json`). Approve and Stage remain the operator's clicks. Evidence and caveats: `docs/evidence/kahani/t11-review.md` |
| T12 Google Cloud TTS (API key) as an optional voice | Codex | T10 + operator approval (paid API) | **IMPLEMENTED; the live auth check is BLOCKED on one operator action.** Built and tested (11 provider/route tests, browser-checked at 390/768/1440 px, `t12-settings-ui.jpg`): header-only key, the operator's request shape, hash cache, billed-character ledger, monthly cap, Kokoro fallback with a visible note, licence entry, Settings entries, the "Voice: Google (preview)" section, `--voice-provider`. **Real check made on the operator's go (one request): HTTP 403, not billed**: the key's Google Cloud project has not enabled the Agent Platform API (`aiplatform.googleapis.com`) that serves the Gemini TTS model. Unblock: enable it (and billing) for that project, make sure the key's API restrictions allow it, then say "retry". Evidence and steps: `docs/evidence/kahani/t12-live-auth-check.md`. The listening step waits on a successful sample. Voice provenance is now recorded by the producer, including separate Google and Kokoro entries when fallback occurs; 11 fake provider tests passed. |

## Progress notes (29 Nov 2026, Claude; evidence in `docs/evidence/kahani/`)

Another agent was working in this worktree at the same time (T1, `reference_only` migration 0042, `reference/checksums.py`, and a T5 schema tightening in `6c1a472`). Their work is uncommitted or theirs; every commit here lists explicit paths. The host has 3.7 GiB RAM: renders ran one at a time.

- **T2 VERIFIED.** `scripts/audio_clarity_report.py` (`rendering/kahani/clarity.py`, numpy only): LUFS/TP, presence over mud, speech over background, reverb tail, clipping/THD, Whisper CER. It estimates stem lag and fits the voice gain inside the mix, so it is independent of the master's level (found necessary: the mastered mix lagged its stem by 10 ms). Baseline on the reel: CER 0.676, presence/mud -17.9 dB, speech/background 5.6 dB. **Control:** Whisper small on the voice stem alone scores CER 0.658, so the fog was in the voice chain (reverb baked into the voice, double `tanh`, linear resampling), not music masking.
- **T3 IMPLEMENTED; operator confirmed the A/B after sample sounds clear.** `rendering/kahani/mastering.py` plus a `KAHANI_CLEAR` A/B switch in the reel's `make_audio.py`. Same script, voice lines and music: CER 0.691 to 0.196 (0.159 with fp32 Kokoro), presence/mud +4.6 dB, speech over background 6.6 to 15.5 dB (16.3 fp32), voice-stem reverb tail -6 to -83 dB, -14.05 LUFS / -1.99 dBTP. Only the absolute CER <= 0.10 alternative is not met. Details and the table: `audio-ab.md`. **Listen:** `artifacts/review/kahani-audio-ab/index.html` (before, after, after-fp32; git-ignored). fp32 Kokoro measured better on one sample and is recommended. Defects found on the way and fixed: `alimiter` lookahead delay (now trimmed), `loudnorm` output at 192 kHz (now pinned), SFX louder than the bed (now ducked).
- **T4 VERIFIED, GO.** `t4-hyperframes-spike.md`, `t4-side-by-side.jpg`: scene 4 from the reel's own TSX in HyperFrames equals Remotion at 0.5/2/4/6 s; 5.8 s of render per video second (draft). The rig stays TSX, bundled with esbuild; a hand-written `rig.js` is not needed.
- **T5 VERIFIED** (`rendering/kahani/schema.py`, 12+ tests). Added beyond the plan: `Beat.text` for place labels, no digits, NFC matching, `source_ids` per scene (the Day review disclosure gate needs them), plan-level `sources`, series and part.
- **T6 IMPLEMENTED.** `rendering/kahani/captions.py`: chunks match the reel's original TS algorithm on all 41 chunks; fonts and OFL licence bundled (`rendering/kahani/fonts/`; the worker image already has `fonts-noto-core`). `t6-caption-conjuncts.png`: conjuncts, nukta and gold words render correctly. Not yet used by the HyperFrames render, which still draws the reel's own TSX captions.
- **T7 IMPLEMENTED.** `rendering/kahani/alignment.py`: Whisper forced alignment of the known text per synthesised line, letter-weight fallback with logged reasons, three Settings entries. On the real 50 s Short all 130 words aligned with no fallback. `t7-onset-check.json` (automatic stand-in for a hand-checked set, 30 words that follow a pause): **median 24 ms, 90th percentile 130 ms, max 179 ms**. The "median under 80 ms on 20 hand-checked words" criterion is therefore met on an automatic proxy, not hand-checked; the tail (about 150 ms on a few words) deserves a listen.
- **T8 IMPLEMENTED (slice).** The reel's seven templates (`hero_entry court vigil confrontation muster battle legacy`) now read their beat times from the plan with the old words as fallback, and the whole reel composition (scenes, transitions, grain, captions, fades) runs in HyperFrames through the `remotion` shim (`rendering/kahani/hyperframes_renderer.py`). `t8-contact-sheet.jpg`, `t8-qa-check.txt` (all PASS; WARN: legacy ending, no `reference/timeline.json`, 33 stretches where the bed is within 12 dB of quiet speech), `t8-timeline.json`. **Not done:** the `journey` template, generic rigs parameterised by `CharacterSheet` (the cast is still Rani and the British officers), four times of day per environment, the better horse head, and the on-screen labels in scenes 1 and 7 (still constants in the TSX, not the plan's `place_label`). Render time 14 min for 50 s end to end on this host; `hyperframes check` on a whole composition needs over 300 s (now uses the configurable budget).
- **T8 follow-up (29 Nov, later).** The reel composition is now driven by the plan: scene numbers come from context (`useScene().no`), each scene's component and transition come from its template name, `journey` is a new scene (`SceneJourney.tsx`: a rider approaching along a road under dawn, day, dusk or night), a plan time of day different from a template's native light adds a grade (`TodGrade` in `Reel.tsx`; a regrade, not a re-lit scene), the queen rig takes garment, trim and skin colours from the plan's `CharacterSheet` (`cast.tsx`; the Rani fixture uses the reel's own colours so her look is unchanged), and the horse head was redrawn (ears with inner tint, tapered face, brow ridges, forelock). `scripts/kahani_still.py` previews single frames in seconds (`t8-variety-stills.jpg`: hero entry at day, journey at dawn, vigil, confrontation regraded to dusk, rearing horse close-up, muster at night, legacy at dawn). Two bugs found with it: the entry's font handler rewound the page to t=0 (fixed), and the dusk grade washed scenes out (now multiply). The variety plan was previewed, not rendered to a full video.
- **T8 final (29 Nov).** Native sky and sun per time of day (`tod.tsx`, `art/Env.tsx`): muster at night shows stars, legacy at dawn a pink sky, hero entry at day a blue one; the `Person` rig takes coat, trim, skin and hair from the matching sheet (officers dressed green in `kahani_variety.json`). The full variety plan was rendered twice; the second, on the committed code, is the evidence (1016 s on this host).
- **T9 IMPLEMENTED, no live call.** Profile `m6-content-kahani-v1` (`yt-script/kahani-v1.md`, opt-in resource set), writer checks, exact-script split/enforce, prompt builder (`providers/content/kahani.py`), fixtures in `tests/fixtures/scripts/kahani_*.json`. A current host wheel is prepared at `data/releases/kahani/tubeforge-0.1.0-py3-none-any.whl`; its packaged skill files match the workspace. The installed Codex runner matches the workspace, including all 37 skill files; a zero-generation Kahani preflight returned generation available and matching protocol evidence. No model call was made.
- **T10 IMPLEMENTED (in progress).** The producer, worker state, exact script-review gate, lease-fenced staging and fake Day-review path exist. Batch production is connected and tested with fakes; deployment and real workflow validation remain outstanding; see the phase evidence below.
- **T1** was committed by the other agent. **T11** and **T12** are BLOCKED on operator approvals (see the status table).

## What the Rani reel taught us

The reel source is committed at `reels/rani-lakshmibai/`. The finished media are in `../tubeforge-dev/artifacts/review/rani-lakshmibai-20261128/`: `final.mp4`, `cover.jpg`, `storyboard.jpg`, `qc.jpg`, `SCENES.md`, `script.json`, `timeline.json`, `stems/voice.wav`, `stems/mix.wav` and `SHA256SUMS`.

1. **The look works.** It is a flat, layered SVG style with parallax, rim light, light shafts, particles, film grain and camera moves. One character rig (`src/art/Rani.tsx`) kept her identical across 7 scenes. It is stylised 2.5D, not realistic 3D.
2. **Bespoke art per reel does not scale.** Most of the tokens went into hand-writing 7 scenes. For a batch, the art must be a fixed library of parameterised scene templates and rigs. The model then outputs only a small JSON scene plan.
3. **Hindi works end to end offline.** Kokoro `hf_beta` read Devanagari at speed 1.08, about 2.9 words/s, so about 44 s of speech fits a 55 s reel. Noto Sans Devanagari captions (3–4 words, key words gold) rendered correctly. Hindi pronunciation has **not** been checked by ear.
4. **Never use CSS `letter-spacing` on Devanagari.** It splits conjuncts and matras ("झाँ सी"). This was a real defect, fixed in the reel.
5. **Word timing was estimated, not aligned.** Each line was synthesised separately and words were spread by letter weight. TubeForge's aligner uses `faster-whisper-base.en`, which is English-only (`config/production.yaml`). Hindi needs a multilingual model (T7).
6. **The audio was foggy.** Likely causes in `reels/rani-lakshmibai/tools/make_audio.py`, in order of suspicion:
   - `reverb()` returns `x*(1-wet) + wet_signal*wet*4`. With wet=0.14 that is about 0.56 reverb against 0.86 dry, a heavy room on the voice. **Most likely culprit.**
   - The voice is resampled 24 kHz→44.1 kHz with `np.interp` (linear), which dulls the highs.
   - `np.tanh` soft clipping is applied twice: once on the voice (×1.6 drive) and once on the whole mix.
   - Saw-wave string pads and the tanpura sit in the 150–500 Hz "mud" band under the voice. Ducking is only −55 % linear (about −7 dB), with no EQ carve.
   - Possibly the int8 Kokoro model itself, versus fp32 (unverified).
7. **Render cost:** about 15 min wall time for 55 s (1650 frames) at concurrency 3, on a host at load average 10–28. A still took 2–4 s on a quiet host and minutes on a loaded one. Browser launches timed out at 60 s under load: always add retries.
8. **Engine choice: HyperFrames, not Remotion.** HyperFrames is already in the worker. Each scene is an HTML project (`rendering/hyperframes_proto/compose.py`, GSAP timeline, `data-start`/`data-duration`). It is wired to Kokoro, `rendering/shorts/audio.py::master`, QA, checkpoints and Day review. Remotion would add a second Node/Chrome stack, duplicate audio/QA and bring a commercial licence to check. The SVG rigs are plain SVG, so they should port as inline SVG driven by GSAP. T4 proves or disproves this.

## Token budget for many Shorts a day

- **Per Short:**
  - one script call through the runner (exact-script mode was measured at 1 call, about $0.30);
  - zero tokens for visuals, voice, music, captions and encoding.
- **Daily ceiling:** the cap is 40 calls / $8 / 24 h, so about 13–26 Shorts a day depending on passes per script.
- **Real limit:** the YouTube repetitive-content policy limits cadence before the budget does. Each part needs its own script and a cited source.
- **Development work belongs in this plan, once:** T4 + T8 is where art tokens are spent. No later task may require per-video art code.
- **Codex runs the mechanical tasks.** Claude is reserved for T4, T8 and T11.

---

## T1 [Codex] Register the Rani reel as a reference generation

**Goal:** the reel appears in the dashboard (Generations / job list) and the DB as a **read-only reference**. It is viewable with its script and storyboard, and it can never be approved, staged or published.

**Read first:**
- `src/tubeforge/db/models.py` (job model, `GenerationCacheRecord`);
- the latest migration in `src/tubeforge/db/migrations/`;
- `api/app.py` routes `/api/jobs`, `/api/jobs/{id}/artifacts/{name}`, `/api/jobs/{id}/script`;
- `pipeline/channel_safety.py` (disclosure gate).

**Do:**
1. Add a CLI command `tubeforge import-reference --folder <dir> --title <t>` (next to `create-admin`):
   - verify `SHA256SUMS`;
   - copy the files into `data/artifacts/<new job id>/`;
   - create a job row with an explicit kind/flag `reference_only=True`. This needs a migration if no suitable column exists; reconcile migration heads deliberately.
   - The script is `script.json` and the timeline is `timeline.json`.
2. Show a "Reference" badge in the job list and job page. The video, cover, storyboard and script must be viewable.
3. Approve, Stage, Retry, Regenerate and publish actions must be absent for reference jobs. The API must refuse them with 409 and a plain-language reason, even if called directly.
4. Import `../tubeforge-dev/artifacts/review/rani-lakshmibai-20261128/` into the local test DB only. Importing into the live DB is the operator's call; write the exact command in the task notes.

**Acceptance:**
- focused API tests: import, list, view, refused actions, checksum mismatch rejected;
- migration round-trip on a temporary DB;
- signed-in check at 1440/768/390 px that the badge shows and no action buttons appear (temporary admin, deleted afterwards).

**Current evidence:** The Rani bundle was imported into a disposable local test database with ten artifacts; the supplier manifest verifies final, cover, mix and voice only. Focused import/API/worker/migration regression passed 13 tests; rollback and signed-in HTTP/dashboard checks passed 2 tests. The signed-in 1440/768/390 px browser checks remain outstanding. No live database import has been made. After migrating the operator-selected database, the operator can run `PYTHONPATH=src .venv-benchmark/bin/python -m tubeforge.cli import-reference --folder ../tubeforge-dev/artifacts/review/rani-lakshmibai-20261128 --title "Rani Lakshmibai"` from this worktree; it uses the database and artifact root in the selected TubeForge configuration.

**Out of scope:** publishing, editing.

## T2 [Codex] Audio clarity report

**Goal:** measure "foggy" as numbers before changing anything. Add `scripts/audio_clarity_report.py <mix.wav> [--voice voice.wav] [--script script.json] --json out.json`.

**Measure:**
- integrated LUFS and true peak (reuse `rendering/loudness.py`);
- voice-band energy ratio, with and without the voice stem:
  - 2–5 kHz "presence" energy over 150–500 Hz "mud" energy;
  - speech-to-background ratio in dB (voice stem against mix minus voice);
- reverb tail: energy decay in the 300 ms after each phrase end (from voice stem silences);
- clipping / saturation indicator: crest factor and THD estimate on a 1 kHz probe, or the count of samples above −0.5 dBFS before loudnorm if the pre-norm file is available;
- intelligibility: multilingual faster-whisper (`small` or `medium`, CPU, int8) transcription of the mix, character error rate (CER) against `script.json` lines (Devanagari, NFC-normalised, punctuation stripped). This is the headline number.

**Baseline:** run it on `stems/mix.wav` and `stems/voice.wav` of the Rani reel. Commit the JSON as `docs/evidence/kahani/audio-baseline.json` and put a 5-line summary under this task.

**Acceptance:** unit tests on synthetic signals (pure tone, tone plus reverb, clipped tone) show each metric moving in the right direction. The baseline JSON is committed.

**Out of scope:** any fix.

## T3 [Codex, operator listens] Fix the foggy audio

**Goal:** clear, close, present narration over a music bed that never masks it. Work in the reel's `tools/make_audio.py` first (fast to iterate), then carry the winning chain into `rendering/shorts/audio.py::master` for the pipeline. Keep its QA contract: −15..−13 LUFS, true peak ≤ −1.5.

**Do (each step A/B-able, behind flags):**
1. Voice:
   - no reverb (or ≤ 5 % wet, with a correct wet gain and no `*4`);
   - band-limited resampling (`scipy.signal.resample_poly` or ffmpeg `aresample=resampler=soxr`);
   - no `tanh`;
   - high-pass at 80 Hz;
   - −3 dB bell at 250 Hz;
   - +2–3 dB presence shelf around 3 kHz;
   - gentle compression (ffmpeg `acompressor`, ratio 2–3) instead of saturation.
2. Music:
   - cut 150–500 Hz under narration;
   - carve 1–4 kHz by −4 dB while the voice is active (sidechain EQ, or a static notch plus deeper ducking);
   - duck −10..−12 dB under speech with 80 ms attack and 300 ms release;
   - bed target about −20 dB below voice;
   - swell only in pauses.
3. Master: a true-peak limiter (`alimiter`) and then two-pass `loudnorm` (measure, then apply), instead of `tanh` plus one-pass.
4. Kokoro A/B: voice-only lines with `kokoro-v1.0.int8.onnx` against fp32 `kokoro-v1.0.onnx`. Downloading the fp32 model is allowed (model, not a paid API). Keep the better one if the difference is measurable.

**Acceptance:**
- the T2 report on the new mix shows:
  - CER at least 30 % lower than baseline (or ≤ 0.10 absolute);
  - presence/mud ratio up ≥ 4 dB;
  - speech-to-background ≥ 15 dB;
  - reverb tail energy down ≥ 10 dB;
  - LUFS/TP inside QA;
- deliver `artifacts/review/kahani-audio-ab/{before,after}.wav` plus the reports, and give the operator the listen link (`python3 -m http.server` on a loopback port; never reserve a fixed port in docs).

**Operator listening (29 Nov):** The operator listened to the before/after samples and confirmed the after sample sounds clear. The Kahani producer uses `rendering/kahani/mastering.py`; `rendering/shorts/audio.py::master` now exposes that chain via the opt-in `clear_narration` flag. Focused mastering and cancellation tests passed (9 tests before the independent A/B switches); three focused tests cover the separate voice, music and master switches. The pre-master voice stem is retained for measurement. A dry 55-second Rani stem was reconstructed from all 14 cached 1.0-speed A/B lines without a model call (`scripts/kahani_reference_stem.py`); the real-artifact report and final regression through this Shorts entry point remain outstanding before marking T3 VERIFIED.

## T4 [Claude] HyperFrames port spike (one scene)

**Goal:** prove the Rani rig and one full scene render in HyperFrames with matching quality. Decide go/no-go before T8.

**Read first:**
- `rendering/hyperframes_proto/compose.py` (`build_hook_project`, `hook_composition_html`);
- `rendering/hyperframes_proto/cli.py`;
- `rendering/shorts/hyperframes_compose.py`;
- `reels/rani-lakshmibai/src/art/Rani.tsx`;
- `reels/rani-lakshmibai/src/scenes/Scene4.tsx`.

**Do:**
1. Write `assets/hyperframes/kahani/rig.js`, the rig as a pure function `drawRani(svgGroup, params, t)`. GSAP must drive `t` deterministically (seekable; no `Date.now`, no `requestAnimationFrame` state).
2. Build Scene 4 (the confrontation) as a HyperFrames project from Python, using the reel's timeline.json word times.
3. Render it, and also render the same frames from Remotion (`node tools/stills.mjs Reel ...` in the reel folder).
4. Put both on a side-by-side sheet and record render time per second of video.

**Acceptance:**
- side-by-side frames at 0.5, 2, 4 and 6 s look equivalent (rig, light, particles, camera);
- render speed recorded;
- no layout/contrast failures from the existing HyperFrames checks.

**Gate:** if HyperFrames cannot drive procedural SVG per frame acceptably, stop. Write the evidence and two options:
- (a) Remotion as a separate worker stage;
- (b) pre-rendered rig sprite sheets.

Then mark T4 BLOCKED for the operator.

## T5 [Codex] Kahani scene schema and character sheet

**Goal:** a strict, validated JSON contract the script call fills and the renderer reads. Add it in `rendering/shorts/schema.py`, or a new `rendering/kahani/schema.py` if cleaner (state which). It is pure Python plus tests.

- **`CharacterSheet`** (one per series, stored with the series, reused every part):
  - `id`, `display_name`;
  - `rig` (`queen` | `king` | `man` | `woman` | `child` | `official` | `soldier`);
  - palette (`garment`, `accent`, `skin`, `hair`);
  - headwear, jewellery tier;
  - `respectful: bool` (deities: calm face, no comic expressions).
- **`KahaniScene`:**
  - `template`, one of `hero_entry`, `court`, `vigil`, `confrontation`, `muster`, `battle`, `journey`, `legacy`;
  - `setting`: `time_of_day` (`dawn` | `day` | `dusk` | `night`), `place` (`fort` | `palace` | `chamber` | `courtyard` | `field` | `hill` | `road`);
  - `cast`, a list of `{character_id, position: left|centre|right|background, expression: calm|gentle|proud|determined|fierce|grief, pose: stand|ride|raise_sword|point|kneel|lie}`;
  - `props` (`scroll`, `flag`, `cannon`, `torch`, `diya`, `horse`, `union_jack`, …, enumerated);
  - `beats`, a list of `{at_word: <exact word from narration>, action: <enumerated: rear, raise_sword, flash, cannon_fire, unroll_scroll, dissolve, petals, place_label>}`;
  - `narration` (Devanagari, sentence-punctuated);
  - `highlight_words` (each must appear in `narration`);
  - `place_label` (optional).
- **Validation:**
  - every `at_word` and `highlight_word` exists in the scene's narration;
  - 6–8 scenes;
  - total narration fits 30–60 s at 2.9 words/s;
  - no `letter-spacing`-style fields;
  - unknown keys refused.
- **Fixtures:** `tests/fixtures/kahani/rani_lakshmibai.json`, a hand translation of the reel into this schema (use `reels/rani-lakshmibai/SCENES.md`). Add two broken fixtures.

**Acceptance:** `pytest -q tests/test_kahani_schema.py` passes. The Rani fixture validates and the broken ones fail with clear messages.

**Evidence (29 Nov 2026):** `PYTHONPATH=src .venv-benchmark/bin/python -m pytest -q tests/test_kahani_schema.py` — 14 passed. The fixture and both broken fixtures are exercised; Devanagari and calm expressions for respectful characters are enforced. Schema: `rendering/kahani/schema.py`. Next: integrate the contract in T10.

**Done (T5):** new package `src/tubeforge/rendering/kahani/` (`schema.py`; not added to `rendering/shorts/schema.py` because the language rules differ). `KahaniPlan` = title, voice (`hf_alpha|hf_beta|hm_omega|hm_psi`), optional series name and part, `CharacterSheet` list, 6-8 `KahaniScene`, `sources` (required, each must name the retelling). Extensions beyond the list above: a `place_label` beat carries its label in `Beat.text` (scene 6 needs two labels); narration may contain no digits (Kokoro misreads them) and must end with sentence punctuation; all Devanagari is NFC-normalised before matching (so decomposed nukta forms match); a `respectful` character cannot be `fierce`; cast positions unique per scene, at most 4 cast. The Rani fixture is 7 scenes, 128 words, about 44 s. Pydantic reports scene-level errors before plan-level ones, so a writer repair loop may see the second layer only after fixing the first. 12 tests pass.

## T6 [Codex] Devanagari caption track for HyperFrames

**Goal:** caption chunks of 3–4 words, highlighted words in gold `#FFC93C`, the active word scaled 1.07, Noto Sans Devanagari Bold, in the safe zone (block centred at y≈1380, width ≤ 940 px).

**Do:**
- Port the chunking rules from `reels/rani-lakshmibai/src/Captions.tsx`. Break on scene change, on a gap > 0.45 s, on 4 words, at punctuation after ≥ 2 words, or at ≥ 22 characters.
- Strip trailing `,।—-` from displayed words. **No letter-spacing anywhere.**
- Bundle the fonts under `rendering/shorts/fonts/` (OFL; licence file included) and add them to the worker image.

**Acceptance:**
- chunking unit tests reproduce the reel's chunks from its `timeline.json`;
- a rendered still of a conjunct-heavy line ("झाँसी की रानी लक्ष्मीबाई") is visually checked; Claude or the operator looks, or Codex attaches the PNG and marks it IMPLEMENTED.

## T7 [Codex] Multilingual alignment for Hindi narration

**Goal:** real word times for Devanagari narration.

**Do:**
- Add a config/Settings entry for a multilingual faster-whisper model (`small` or `medium`). It is read when the stage starts. Per `AGENTS.md`, Settings upkeep applies: definition, help text, a test that the override reaches the code, and `docs/settings.md`.
- Align against the known script text.
- Fall back to the letter-weight estimate (the reel's `word_times`) with a logged reason.

**Acceptance:**
- on the Rani `stems/voice.wav`, the median absolute word-start error is < 80 ms against a hand-checked set of 20 words. Record the set in the test fixture.
- The `.en` model path stays the default for English jobs.

## T8 [Claude] Scene template library and rigs

**Goal:** the 8 templates from T5 in HyperFrames, built on the T4 rig approach:
- Rigs: `Rani`-class queen rig (parameterised by `CharacterSheet`, not hard-coded), generic `Person` rig, front-view `Horse`. Improve the horse head first; the reel's reads as a box.
- Environments: fort, palace hall, chamber, courtyard, field and hill, each in 4 times of day.
- Effects: particles, rays, fog, grain, vignette, camera moves.
- Transitions: dissolve, dip, slash (the wipe must end past `W + skew`; the reel's black-corner bug), flash, fire, gold.

**Acceptance:**
- render the T5 Rani fixture end to end with these templates (fake voice allowed);
- contact sheet (a frame every 0.5 s) viewed in full;
- `qa_check.py` passes;
- one still per template per time of day in `docs/evidence/kahani/templates/`;
- render time per video second recorded.

## T9 [Codex] `kahani` script profile in `yt-script`

**Goal:** the writer returns narration plus a T5 scene plan in one call.

**Read first:**
- `../tubeforge-dev/doc-internal/CONTENT_SKILLS_CONTRACT.md` (binding);
- `.agents/skills/yt-script/`;
- `providers/content/` (output unwrap, exact-script mode).

**Do:**
- Add a profile, **not a new skill**, with:
  - a question hook in the first line;
  - 7 beats (question, setting, problem, turn, choice, answer, next/legacy);
  - Devanagari narration with numbers spelled out (Kokoro misreads digits);
  - 3–5 `highlight_words` per scene;
  - required `sources` naming the retelling or edition (history: a citable source);
  - the respect rules for deities;
  - no greeting.
- The output schema is T5's. Exact-script mode must also work: the operator's Devanagari script is kept and the writer only plans visuals.
- Installed wheels must hash-match `.agents/skills`. Note the host-wheel redeploy the operator must run.

**Acceptance:**
- fixtures (good, bad) in `tests/fixtures/scripts/` and validator tests;
- **no live call in this task.**

**Packaging evidence (29 Nov):** The current wheel at `data/releases/kahani/tubeforge-0.1.0-py3-none-any.whl` has SHA-256 `8c76a17e6292753335ccf339e2320e5a7ddab4c8a1ae9900b2c19449afa23941`; all 37 packaged skill files, the Kahani schema, host runner, voice provider and producer match the workspace. Rebuilt after the voice-provenance fix. The deployed runner modules and all 37 installed skill files match the workspace, and its no-generation Kahani preflight passed. No model call was made.

## T10 [Codex] Pipeline wiring and fake end-to-end

**Goal:** a job with `profile: kahani` renders from a fixture script to a Day-review item with no model call.

**Do:**
- Wire profile → T5 plan → T7 alignment → T8 templates (or a stub template that draws labelled boxes if T8 isn't done) → T6 captions → T3 master → QA → Day review.
- Kokoro voice is configurable per job (`hf_alpha` | `hf_beta`; add them to the selectable voices).
- Add a script-mode/profile select to Batch plans, reusing existing controls.
- Settings entries for anything that can stall a run (render budget, alignment model), per `AGENTS.md`.

**Intake phase — IMPLEMENTED:** Batch import preserves the chosen profile, including per-short overrides. Kahani rows can be selected for production and use the Kahani worker path. Signed-in API checks cover import, idempotency, invalid profiles and atomic refusal of a mixed selection (3 focused tests passed); signed-in browser checks remain outstanding. The worker, renderer wiring and Day-review acceptance remain out of scope for this intake phase and are still required for T10.

**Trusted-plan binding — IMPLEMENTED:** `providers/content/kahani_binding.py` validates source IDs and source-excerpt policy, restores exact operator narration, and binds the selected Hindi voice; five focused tests passed. The host runners, worker client and orchestrator now use this binding; deployment and real acceptance remain outstanding.

**Runner phase — IMPLEMENTED:** bounded Kahani preflight and one-call execution are implemented for both host runners. They bind output to the trusted request and use the existing durable two-attempt allowance; changing auxiliary flags cannot reset it. Fake-only protocol, preflight, binding and failure regressions passed (52 tests), plus two rejected-draft/no-retry tests. No model call was made. The worker-to-runner path is connected and covered by fakes; image readiness and host-wheel deployment remain outstanding.

**Owner routing phase — IMPLEMENTED:** the worker client validates preflight identities and durable cache receipts; the owner router records fallback decisions, refuses replay without the accepted writer cache, and will not fallback after a call may have started. Fake-only client/routing tests passed (8 tests), plus one combined real-client/fake-transport fallback recovery test. No model call was made. The orchestrator and fake Day-review path are connected; image readiness and real-workflow validation remain outstanding.

**Source policy phase — IMPLEMENTED:** Kahani uses the existing checkpointed research/source-packet flow when verification is enabled, and skips research when the operator disables it. When research is unavailable, strict mode rejects unverified local notes unless approved source excerpts exist. Host research preflight checks prompt and resource hashes; source-capture timestamps do not reset the generation cache. Six focused tests passed after a transient shared-worktree mismatch; one additional strict-policy test passed. No model call was made. The selected policy is now checkpointed before source work, retained across retries and Settings changes, and fails closed on a missing or altered checkpoint. Focused retry, research and tampering checks passed (6 tests across the focused run and corrected fixture rerun). A plan-generation checkpoint now passes this frozen policy to the writer, validates and stores the plan with provenance and usage, and recovers it without another writer call; a focused fake-provider retry and tampering test passed. The worker now generates this checkpoint and an exact review package, then waits for an identity-bound script approval; a fake-provider test passed. A dedicated lease-fenced render state now calls the staging helper after exact script approval; final readiness is also atomically fenced against cancellation. Fake interruption/recovery and cancellation tests passed. The local producer is now configured with an offline dependency preflight before writer calls and lease keepalive during production; the preflight rejects incomplete or empty local model files. The worker image changes and local multilingual model still require deployment and validation.

**Render cancellation phase — IMPLEMENTED:** Kahani production now passes cancellation through resampling, audio filters, mastering, muxing and loudness analysis, and checks it between stages. Two non-rendering cancellation tests passed; the combined suite was interrupted when it reached a video render because swap exceeded the project threshold. The renderer build, check and render now share a cancellation callback, and process-group cleanup replaces the broad warm-check kill; lightweight process-isolation tests passed. Voice synthesis and alignment now stop on cancellation even when alignment uses its fallback; renderer and loudness cancellation are recorded as cancelled jobs. Focused cancellation tests passed. Real browser cleanup and the deployed worker path still require validation.

**Bundle registration phase — IMPLEMENTED:** Artifact repository can register a single job’s checkpoints in one transaction, conditional on its live worker lease and no cancellation request. A focused test covers wrong/expired lease, rollback and cancellation. A Kahani staging helper now writes a unique attempt directory and registers the complete plan-bound bundle with this operation; fake tests cover recovery, tampering and lease-loss cleanup. Registration also binds the source checkpoint and requires both voice and music license evidence; focused fake tests reject source mismatch and missing license evidence. Worker batch QA now resolves the registered staged final and rejects changed bytes; a focused fake-QA test passed. The worker invokes this staging helper; real QA/Day-review end-to-end validation remains outstanding.

**Script-review preparation — IMPLEMENTED:** The producer builds a deterministic content package from the plan before rendering, and staging rejects a rendered package whose bytes differ from an existing reviewed package. Five focused fake/non-rendering checks passed. The script-review API and dialog now show the Kahani package read-only and require the reviewed checksum for approval; the focused API test passed. A fake worker test reached script review and verified that an unbound approval cannot advance it. The render stage is connected to an injected producer and covered by fake worker tests; worker deployment, real producer validation and signed-in browser inspection remain outstanding.

**Fake worker-to-review phase — IMPLEMENTED:** A signed-in API test admits a fake Kahani job through the signed-in Batch API, runs the worker to exact script approval and a staged final, runs the worker’s QA/checksum recording with a fake checker process, and sees the unapproved item and audio licenses in Day review. Day review honors the job’s saved unverified-source choice, retains the audio-license gate, and rejects altered policy or final bytes; the fake integration and channel-safety regression passed 10 tests. A Batch voice selector and validated 30–60 second request mapping carry the Hindi voice and exact script into the fake worker-to-review test; the full operator narration is preserved without the standard Shorts fitting step; signed-in API and lightweight UI checks passed; omitted voices preserve legacy plan identity on reimport. The public Batch production path is connected and tested with fakes; real QA, deployed image/model, browser inspection and the full regression are still required. A non-rendering state-machine and provider regression passed 24 tests; worker queue and signed-in Day-review regressions passed 29 tests. Batch cards, import and request tests passed 22 checks; the remaining UI harness check passed after adding its missing event-listener stub and updating a stale invalid-plan fixture.

**Acceptance:**
- a fake-backed end-to-end test produces an item in `/batch/review` with provenance and `audio_licenses`;
- Approve stays the operator's click and is enabled only with a complete trail;
- focused tests pass;
- the full suite runs once in the background with no new failures against `dev`.

## T11 [Claude] First real kahani Short

**Goal:** one real 45–60 s Short, a new topic chosen with the operator, through the whole pipeline.

**Before the call:** state provider, expected calls and cost, then wait for the operator's go-ahead.

**Acceptance:**
- frames reviewed;
- `qa_check.py` passes;
- the T2 report meets the T3 thresholds;
- the operator watches it with sound;
- it sits in Day review, not approved by us.

## T12 [Codex, last, operator approval required] Google Cloud TTS by API key

**Why last:** it is a paid external API (free credits still count) and `AGENTS.md` forbids paid APIs without approval. Video work comes first.

**Expectation to state honestly:** this saves only TTS time (Kokoro takes seconds to a minute per Short). The video render dominates wall time, so this does not speed up rendering.

**Do:**
1. **Auth check first, nothing else until it passes.** The operator wants an **API key only, no OAuth**. Verify that `POST https://texttospeech.googleapis.com/v1/text:synthesize` accepts the key in the `x-goog-api-key` header (never in a logged URL), for the Gemini TTS model below. One test request costs a few characters and needs the operator's go-ahead. If the model refuses API keys, stop and report (BLOCKED). Do not fall back to OAuth or service accounts.
2. **Provider:** add `providers/voice/google_tts.py`, selectable per job and in Settings beside Kokoro. Request shape (operator-supplied):
   ```json
   {"audioConfig": {"audioEncoding": "LINEAR16", "pitch": 0, "speakingRate": 1},
    "input": {"prompt": "Read aloud in a warm, welcoming tone.", "text": "..."},
    "voice": {"languageCode": "hi-IN", "modelName": "gemini-3.1-flash-tts-preview", "name": "Schedar"}}
   ```
   - `languageCode`, `modelName`, `name`, `prompt` and `speakingRate` are settings.
   - LINEAR16 → WAV → the same T3 master and T7 alignment.
3. **Secrets:**
   - the key comes from `GOOGLE_TTS_API_KEY` in `.env` (git-ignored);
   - Settings shows only "set / not set" (`_ENVIRONMENT` row in `api/runtime_settings.py`, `_LOCKED`);
   - the key is never logged, never in artifacts, never in diagnostics.
4. **Voice picker:**
   - at the bottom of Settings, add "Voice: Google (preview)". The operator picks model, voice and prompt, then clicks **Preview**, which sends one short sample.
   - Cache it by hash of (text, voice, model, prompt, rate) under `data/cache/google_tts/`, so a retry or re-render never re-bills.
5. **Cost guard:** count characters per day/month in a ledger. Add a monthly character cap setting (default low). Over the cap → fall back to Kokoro with a visible note, never a silent bill.
6. **Provenance:** `audio_licenses` records provider, model, voice and the Google TTS terms reference.

**Acceptance:**
- unit tests with a fake HTTP server (request shape, header auth, cache hit avoids a call, cap fallback, key never appears in logs or responses);
- one real preview only after the operator approves the spend;
- the operator listens.

## Parked (do not start from this plan)

- Scheduling.
- Instagram (parked 16 Nov).
- Bulk or unattended upload and auto-publish. Every post needs the operator's exact-post approval (`AGENTS.md`). Revisit only after T11 is VERIFIED.

## Risks

- **Repetitive content (YPP):** a daily series on one template can be judged repetitious. Each part needs a distinct script, a cited source and varied templates or settings.
- **History and faith accuracy:** attributed quotes must be flagged as traditional. "मैं अपनी झाँसी नहीं दूँगी" is a traditionally attributed line, not a documented verbatim quote.
- **Hindi voice quality:** the operator confirmed the T3 after sample is clear; T11 still needs the operator to listen to the finished Short.
- **Host load:** the box is shared (load 10–28 seen). Renders and browser launches need retries and generous timeouts. Never run two heavy renders at once.
