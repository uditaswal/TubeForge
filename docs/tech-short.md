# Tech Short from a long video (registry pipeline `tech`)

Status: **IMPLEMENTED; first Short VERIFIED technically (7 Dec 2026), not yet listened to or approved by a person.** One command turns a reviewed spec into a
60-90 s 9:16 Short, a cover, a 16:9 thumbnail and a read-only Generations entry. It is **not** a dashboard job yet (no writer prompt or Batch profile); the
registry lists it as `cli only`. Example: `config/tech-shorts/jwt-localstorage/` (idea from "Stop Storing JWTs in localStorage" by Time To Program; the
operator supplied the transcript; the Short is an original 83 s summary and credits the video on screen and in the description).

## Make one
```bash
cd <checkout with .env>                       # needs the codex CLI signed in for art
set -a; . ./.env; set +a; export TMPDIR=$HOME/tmp
PYTHONPATH=src .venv-benchmark/bin/python scripts/tech_short/make_short.py config/tech-shorts/<slug>/spec.json build/<slug> \
    --music-root data/music [--import-into /path/to/dev/checkout]
```
- `--stills` draws one still per scene and a contact sheet (`build/<slug>/sheet.png`) and stops: look at it before the long render (about 4-5 min of frames).
- `--stages audio art frames mux thumbs bundle` runs only some stages. Finished stages are skipped, so a re-run after a failure repeats nothing paid.
- A complete bundle whose measured checks PASS is tracked automatically in the current checkout’s Generations. `--import-into DEV_CHECKOUT` selects a different checkout.
- Outputs in `build/<slug>/`: `final.mp4`, `thumbnail.png` (1080x1920), `thumbnail_16x9.png`, `qa.json`, `audio-report.json`, `timeline.json`, `bundle/`, `manifest.json`, `description.txt`.
- One heavy job at a time; Chromium uses a unique profile folder (`chrome-techshort-*`) that is removed afterwards. Check `pgrep -af chrome-techshort` after a failure.

## Spec (`config/tech-shorts/<slug>/spec.json`)
`slug`, `title`, `source` (url, title, channel, evidence), `voice` (a Chirp 3 HD name; Gemini names are refused), `language` (`en-US`), `lines` (4-20 lines;
190-230 words gives 70-90 s at about 2.6 words/s), `scenes` and `thumb` (HTML pages next to the spec), `music` (file name + licence text), `art`
(at most 3 prompts, name -> scene), `description`. The scenes page is declarative: elements carry `data-in`, `data-flip`, `data-grow`, `data-type` times
inside their scene, and `window.setT(seconds)` plus `window.TL` (scenes, words) drive it; `<img class="art" data-scene=N src="art/NAME.png">` lays a Codex picture behind scene N.
Copy `jwt-localstorage` and change the content. Write the script only from material the operator supplied or checked sources (AGENTS.md: facts are never invented).

## Stages and what they reuse
| Stage | Code | Notes |
|---|---|---|
| voice | `providers/voice/google_tts.py` `synthesize_chirp` | see below; cached under `data/cache/google_tts/`, capped by `google_tts.monthly_char_cap` |
| timeline | `pipeline/tech_short.build_timeline` | scene windows follow the measured speech; **word timing is proportional to characters, not aligned** (captions can drift by tenths of a second) |
| art | `tech_short.draw_art` -> `docu/images.CodexImageProvider` via `CatalogedProvider` | at most 3 Codex calls (`MAX_IMAGES`), catalogued: the same prompt is never drawn twice |
| frames | `rendering/tech/frames.py` | Chromium, 1080x1920, 30 fps, silent H.264 |
| mix + master | `media/mix.narration_mix`, `media/mastering` (via `master_or_glue`) | polished voice, carved and ducked bed, two-pass master to the Shorts gate |
| mux + gate | `media/finish.mux`, `encoded_loudness`, `within_shorts_gate` | -15..-13 LUFS, true peak <= -1.5 |
| checks | `tech_short.check_final` -> `qa.json` | size, length 30-120 s, audio, loudness gate, speaking rate, full decode. Measured only; **not creative acceptance**: also look at the contact sheet and listen |
| thumbnails | `rendering/tech/frames.render_thumbnails` | uses the Codex hook picture; the page switches layout on `#land` |
| bundle + import | `tech_short.write_bundle/write_manifest/import_to_generations` -> `scripts/import_videos.py` | read-only `reference_only` job: it can be watched, not approved or published (see `importing-videos.md`) |

`qa_check.py` (`.agents/skills/om-video-quality/`) reads dashboard job packages (`content_package.json`), so it does not apply to this producer; `check_final` mirrors its numeric gates.

## Voice: Google Cloud Text-to-Speech, Chirp 3 HD (read this before touching voices)
- It is the **Cloud Text-to-Speech v1** API (`texttospeech.googleapis.com/v1/text:synthesize`), **not** Gemini TTS and **not** Vertex AI / `aiplatform.googleapis.com`.
  The 403 in `docs/evidence/kahani/t12-live-auth-check.md` was the Gemini/Vertex path; Chirp does not use it.
- Key: `GOOGLE_TTS_API_KEY` in `.env` (header `x-goog-api-key` only); the Text-to-Speech API must be enabled for its project. Verified 7 Dec 2026: 46 `hi-IN` and 30 `en-US`
  Chirp 3 HD voices listed (free) and audio synthesized.
- Voice names look like `en-US-Chirp3-HD-Charon`. English tech narration here: **Charon** (Google calls it "informative"); nobody has compared voices by ear. Try Aoede, Orus, Puck or Kore by changing `voice`.
- Billed per character (the 10-line script is 1,200 characters, a few cents); a re-run is free (cache). Free voice list: `GoogleTtsClient(...).list_voices("en-US")` or `python scripts/tts_check.py --google`.
- Related: `tts-connectors.md`, `google-voice.md` (history).

## Music
A quiet calm bed, not a story track: the Pixabay "relaxing, calm" PoorArtistt file is tier 1 in `docs/music-library.md` (Pixabay Content License). It goes through the same carve/duck/place as every
Short. The spec carries the file name and licence text; they are copied into the bundle's `script.json` and the Generations notes. Nobody has listened to the final mix.

## Not done / next
- Make it a dashboard job: a writer prompt profile + Batch `profile` (see how `illustrated` is wired: `pipeline/illustrated_local.py`, `batch_plans.py`), then flip `selectable` in the registry.
- Real word alignment (`media/word_timing`) to replace the estimate; operator listening review of voice and music; compare two or three voices.
- Publishing is untouched: imported entries are read-only and the publisher refuses reference jobs.

## Header label and idea source (operator decision, 7 Dec 2026)
- The top-left tag is `{{BRAND}} · {{TOPIC}}`, filled from the spec: `brand` (default **ProtoTech**, max 24 characters) and `topic` (default "Tech", max 32; e.g. "Web Security", "System Design", "Tech News"). Both are editable per Short in `spec.json`; pages use the `{{BRAND}}` / `{{TOPIC}}` placeholders (`frames.stage_page` escapes them).
- The on-screen "Idea source: …" footer is removed: the video never names the source. The attribution line remains only in the spec `description` (YouTube text) and bundle metadata; remove it from the description too if the operator does not want it there.
- Done: Settings field `tech_short.brand` (default for every Short); `topic` is inferred from the Short's title and lines when the spec omits it (Web Security, System Design, AI & ML, DevOps, Dev Tools, Tech News, else Tech).
- Idea-source credit is also stripped from the description and bundle notes (`strip_credit`).
