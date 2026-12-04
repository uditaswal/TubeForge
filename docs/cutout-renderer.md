# Cut-out renderer (pilot, 3 Dec 2026)

A Kahani picture stage that needs no per-story art direction: the **plan** already says who is in each scene (character, position, pose), where and when
(place, time of day), which props and which beats fire on which word. The renderer maps that to a reusable **cast and background library** and animates it.
Voice, word timing, mix, captions timing, thumbnail and QA files still come from `pipeline/kahani_short.produce` (the one production spine); this is a
`Renderer` handed to it.

## Parts
- `rendering/cutout/library_build.py`: sheets (flat #00FF00 background, 3x2 poses) to keyed, despilled, 2x upscaled cut-outs + `manifest.json`; strips the carried
  mountain for the flying pose. `scripts/build_cast_library.py --raw data/art/raw --out data/art/cast-library`.
- `rendering/cutout/library.py`: lookups with fallbacks (pose to nearest pose, generic `soldier` to `vanara`, place/time to nearest background).
- `rendering/cutout/stage.py`: scene setup and frame composition. Rules the plan's own vocabulary implies: a `journey` scene with Hanuman is a flight; `battle` +
  `raise_sword` is the lift of the mountain, after which `journey`/`legacy` scenes carry it; all-`lie` casts are stacked; left/right positions face the middle.
- `rendering/cutout/renderer.py`: `CutoutRenderer(library)(render_plan, silent_video)`, 720x1280 at 24 fps scaled by FFmpeg, phrase captions from the aligned chunks,
  `cutout-report.json` (what each scene used). A character the library lacks raises `CutoutError` instead of being dropped.
- `scripts/kahani_render_cutout.py --package <content_package.json> --library <dir> --out <dir> [--reel-delivery]`.
- Reel audio is now the **default** for Kahani (per video: Studio *Audio style*, `audio_delivery:` in a batch plan; Settings `kahani.reel_delivery` is the default) and includes **beat cues** (`media/delivery.py` `beat_cues`): licensed cues from `assets/sfx` on the plan's beats (flash/raise_sword to impact, petals
  to sparkle, dissolve and journey scenes to whoosh), at most one per 1.2 s, quiet and eased under the voice, none in the closing; recorded in `audio-provenance.json`.

## Picture checks (`rendering/cutout/qa.py`): errors stop the video, warnings are listed
Before drawing (from the plan, the chosen art and the narration), so a wrong plan never costs a render:
- **named-not-shown** (error): the narration names a library character the scene does not show ("तब जाम्बवान ने कहा" needs Jambavan on screen; whole words only).
- **eyes-closed** (error): a standing, kneeling, pointing or flying figure with closed eyes (only lying figures may close them).
- **prop-without-carrier** / **hand-posed-for-missing-prop** (error): a pose that includes the mountain used outside a lift or carry, or a pose derived by cutting the mountain out of a carrying
  pose (the hands are still posed to hold it). The library flags such a pose `needs_native`; the fix is a native pose sheet. This is the "empty-handed flight" problem.
- **lying-while-waking** (error): a waking line ("जागे", "उठ बैठे") with figures shown lying down. **hurt-not-shown**, **flight-not-shown**, **expression-missing**
  (fierce or grief asked for, only calm art exists; gentle/proud/determined are covered by the calm art), **same-as-previous** (warnings).
- **named-without-art** (error): the narration names a person from the library's `names` (manifest) who has no art, so they could never be shown (a father the narration names but nobody draws).
- **child-not-shown** (error): the narration says बच्चा/बच्चे/शिशु/नवजात/बालक but no figure on screen has `roles: child` art (a baby, or a mother holding her baby via `same_as`).
- **long-static-scene** (warning above 26 words, error above 34, about 12 s) on one picture with at most two figures and no beat: split the scene or add a beat.
- **caption-overlap** (error): any figure reaching into the caption band (y 1037-1110 of 1280). **empty-scene** (error).
After drawing (from frames sampled at 2 per second): **black-bars** and **black-frame** (errors), **frozen-stretch** (warning, still for 8 s or more).
Every finding is written to `cutout-report.json` (`qa`). `--allow-qa-errors` records errors and renders anyway; never use it for a real Short. These checks do not replace looking at the frames:
they cannot judge anatomy, style or whether a gesture reads well, only the rules above.

## Library (local, not in git): `data/art/cast-library/`
Hanuman (stand, point, kneel, crouch_lift, raise_mountain, fly_mountain, native empty-handed fly, raise_sword, and fierce/grief art for stand, point, kneel), Rama and Lakshmana (stand, lie, kneel), Jambavan (stand, point, kneel, lie), vanara (stand, lie);
8 backgrounds (fort-night, field-night, field-dawn, hill-night, hill-dawn, hill-day, road-night, road-dawn). Eyes are open in every pose except `lie`.
A new character is one pose sheet (one Codex image call, about 0.5 % of the 5-hour window); prompts in `docs/cutout-sheet-prompts.md`.

## Measured (Sanjeevani plan, this machine)
Plan to final file 502-528 s (Kokoro voice, Whisper alignment, render, mix, mastering, thumbnail), 49.0 s long, 1080x1920, -14.2 LUFS / -1.9 dBTP, 10 sound cues from
5 distinct effects plus the boom, `qa_check.py` no FAIL. No Codex call per video once the library exists.

## Limits (honest)
Poses are held and breathe; there is no acting (drawing a bow, a chariot charge). Only the expressions generated exist (calm/determined, eyes open; lying figures closed).
Characters outside the library need a sheet first. Not wired into the worker as a job kind yet: it runs from the script. Operator acceptance of the pilot is pending.

## From the worker: no manual import (`kahani.cutout_art`, `pipeline/kahani_supplied_plan.py`)
- The worker (`pipeline/kahani_local.py`) draws a Kahani plan with this renderer whenever a cast library under `data/art/cast-library` or `data/art/*/cast-library` has art for every character
  of the plan (`rendering/cutout/choose.py`), at 720x1280. A plan with any character missing keeps the HyperFrames look; nothing is drawn half and half. Setting `kahani.cutout_art` (on by default) turns it off.
- A plan that was written and checked elsewhere is queued with `scripts/kahani_submit_plan.py <content_package.json> --short-id ...` (run in the `web` container for the live database).
  It refuses a plan that fails the writer craft checks, source binding or these picture checks (every problem listed, nothing written), otherwise creates the batch short and job and saves the four
  checkpoints the worker would write itself, with provenance `operator_supplied_plan`. The job then waits at **script approval**; the operator approves the exact script, the worker renders, QA runs and the
  Short lands in Day review. No writer call is made, nothing is approved, nothing is published. `--check-only` gives the verdict without touching the database.
- Library spec keys (`scripts/build_cast_library.py --spec`): `sheets`, `backgrounds`, `names`, `roles`, `same_as`, `halo` (characters whose glow has its green key fringe cleared at build time).

## Reuse first: the art catalogue (`rendering/cutout/catalog.py`, `scripts/art_catalog.py`)
A story repeats its characters and places, so stored art is never drawn again. Stored art lives as `data/art/<story>/cast-library/<character>/<pose>[-<expression>].png` (the file name is the action) and
`backgrounds/<place>-<time>.png`; `manifest.json` carries faces, expression, holds, `names` (the Hindi words that name a character), `roles`, `same_as` and `meta` (`story`, per-character `tags`).
- **One merged index.** All libraries are read as one (`Library([dirs])`, `choose.library_for`): a character stored once (Hanuman in the Ramayana library) is reused in any other story's plan. The first library wins a repeated name.
- `scripts/art_catalog.py index` writes `data/art/catalog.json` and the readable `data/art/CATALOG.md` (the worker refreshes them after a cut-out render); `ls --character ganga --pose kneel`, `ls --tag mahabharata --kind scene`.
- **Gaps are the only thing worth generating.** `scripts/art_catalog.py gaps <content_package.json>` (and `kahani_submit_plan.py`, and `cutout-report.json` -> `art_gaps`) lists, per scene, what the stored art cannot give
  exactly: a character with no art, a pose or expression that falls back, a place and time with only a neighbouring background. Draw only those, in one sheet, then add the sheet to the library spec
  (`docs/mahabharata-day1/cast-spec.json` is the example) and rebuild; nothing already stored is regenerated.

## What the writer is told (`providers/content/pipeline_contract.py`, `ART_BRIEF`)
Every Kahani writer (Codex or Claude, one prompt through `kahani.build_prompt`) gets, besides the narration craft in `kahani-v1.md` and the schema:
- the **pipeline contract**: who draws, voices, times, mixes and checks; the schema vocabulary; what each choice causes (length from words, pose, template camera, highlight words as gold captions and voice stress,
  beats as flash/impact/whoosh/sparkle/label); the plan refusals (named person not cast, child not shown, long static scene, waking while lying); accuracy and respect rules; and that a person approves everything.
  It is generated from the code's constants, so a new template or pose appears in it automatically (`tests/test_kahani_supplied_plan.py`).
- the **art brief** (`catalog.brief()`): the stored characters, poses, tags and scenes, added as a request note starting `ART_BRIEF:` and lifted into the trusted part of the prompt.
Deploying a change to either: the worker compares `prompt_sha256` with the host runner's, so restart the Claude runner (`scripts/restart_stack.sh`) and reinstall and restart the Codex runner (sudo, `docs/deploy/codex-runner-runtime.md`).
