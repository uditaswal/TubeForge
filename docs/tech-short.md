# Tech Short from a long video (Chirp 3 HD voice, Codex accent art, Generations import)

Status: **IMPLEMENTED; first Short VERIFIED technically (7 Dec 2026), not yet listened to or approved by a person.** Example: `scripts/tech_short/jwt_storage.json`
(idea from the "Stop Storing JWTs in localStorage" video by Time To Program; their transcript was supplied by the operator; nothing is quoted, the
script is a new 83 s summary and the video is credited on screen and in the notes).

## Voice: Google Cloud Text-to-Speech, Chirp 3 HD (read this before touching voices)
- It is the **Cloud Text-to-Speech v1** API (`POST https://texttospeech.googleapis.com/v1/text:synthesize`), **not** Gemini TTS and **not** Vertex
  AI / `aiplatform.googleapis.com`. The 403 recorded in `docs/evidence/kahani/t12-live-auth-check.md` was the Gemini/Vertex path; Chirp does not use it.
- Key: `GOOGLE_TTS_API_KEY` in `.env` (header `x-goog-api-key` only). The Text-to-Speech API must be enabled for its project. Verified 7 Dec: voice listing
  (free) returns 46 `hi-IN` and 30 `en-US` Chirp 3 HD voices, and synthesis returns audio.
- Code: `providers/voice/google_tts.py` `GoogleTtsClient.synthesize_chirp(text, voice, language_code, speaking_rate)`; cached by hash under
  `data/cache/google_tts/`, ledger in `ledger.jsonl`, monthly cap `google_tts.monthly_char_cap` (default 20,000). Other docs: `tts-connectors.md`.
- Voice names look like `en-US-Chirp3-HD-Charon`, `hi-IN-Chirp3-HD-Enceladus` (30 star names per language). English tech narration here: **Charon**
  (Google's description is "informative"). Nobody has compared voices by ear; try Aoede, Orus, Puck or Kore with a new spec if Charon is not liked.
- Cost: billed per character; the 10-line English script is 1,200 characters. A re-run is free (cache).
- Free check: `python scripts/tts_check.py --google` (Hindi list). For English: `GoogleTtsClient(...).list_voices("en-US")`.

## Pipeline (all local except the voice and the pictures)
`scripts/tech_short/` (run from a checkout with `.env`, using `PYTHONPATH=src .venv-benchmark/bin/python`):
1. `build_short.py SPEC.json OUT --stage audio` : Chirp line per script line, joined with gaps; writes `voice.wav` and `timeline.json` (scene windows
   and word timing; **word timing is proportional to characters inside each line's measured speech window, not aligned**, so captions can drift by tenths of a second).
2. `gen_art.py OUT/art` : three Codex pictures (hard cap 3 calls, catalogued in the image library so a prompt is never drawn twice). Not whole-video art:
   hook, vault (cookie) and closing scene; the other scenes are code-style cards.
3. `build_short.py ... --stage frames` : Chromium (one browser, unique profile `chrome-techshort-profile`, removed afterwards) renders `scenes_jwt.html`
   frame by frame at 1080x1920, 30 fps, piped to ffmpeg. `stills.py` makes a one-still-per-scene contact sheet for checking before the long render.
4. `build_short.py ... --stage mux --music FILE` : quiet bed (Pixabay "relaxing, calm" PoorArtistt track, tier 1 in `docs/music-library.md`), sidechain-ducked
   under speech, mastered with loudnorm to about -14 LUFS / TP -2.
5. `thumb.py OUT` : `thumbnail.png` (1080x1920) and `thumbnail_16x9.png`, using the Codex hook picture.
6. QA: `.agents/skills/om-video-quality/qa_check.py OUT`, then look at frames.
7. Generations: `scripts/import_videos.py MANIFEST.json` (see `importing-videos.md`). The entry is read-only (`reference_only`); it can be watched, not approved or published.

## Making another one
Copy `jwt_storage.json` (10 lines, 190-230 words gives 70-90 s), write a scenes HTML (declarative: `data-in`, `data-flip`, `data-grow`, `data-type` timings per scene), add art prompts, run steps 1-7.
Not wired into the worker or `pipeline/registry.py` yet: it is a manual producer. Moving it into the registry (reusing `src/tubeforge/media/`) is the next step if the style is liked.
