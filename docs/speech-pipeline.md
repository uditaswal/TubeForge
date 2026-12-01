# One speech path for every video

Status (1 Dec 2026): **IMPLEMENTED, unit-tested, measured with Whisper; not listened to by the operator.** Branch `feat/speech-pipeline`.

## What the application did before (reviewed 1 Dec)

| Pipeline | Text preparation | Chunking | Voice call | Speed |
|---|---|---|---|---|
| Story | `rendering/shorts/spoken.py`: acronyms by letter names, numbers to 999, years, versions, percent, lexicon; advisory Whisper pronunciation check | **none**: two scenes per call (`speech_group_size: 2`), no cap | `KokoroVoiceProvider` + Piper fallback, per group | **1.15** (`voice_speed`), `af_bella` |
| Kahani | none | one sentence per call (below Kokoro's ~20-token weak zone) | its own `kokoro_onnx.Kokoro` | 1.08, Hindi |
| Docu | none | one sentence per call | its own `Kokoro` in `scripts/docu_make.py` | 1.0 |
| Studio voice preview | none | none | provider | — |

So the answer to "I believe the application is doing this already" is: partly. Story had good English rules; Kahani and Docu had none; nobody
chunked to Kokoro's range; three places loaded their own engine (fixed on 30 Nov by `media/voice.py`).

## The path now

```
text ─▶ media/speech_text.prepare  (clean; English spoken form via rendering/shorts/spoken.py; Hindi words untouched)
     ─▶ speech_text.chunks          (sentence ends, at most speech.chunk_chars = 400, no fragment under 60 characters)
     ─▶ media/speech.Speaker.say    (media/voice.py: one cached Kokoro engine; trim; band-limited resample; refuse silence/NaN)
     ─▶ the pipeline places the clips (Kahani: spans for word timing; Docu: scene gaps; Story: its own groups, cues, Piper fallback)
```

`speech.speak_plain` is Story's entry (its text is already in spoken form; a group over the limit is split and joined, a short one is one
call exactly as before). The Studio voice preview speaks `speech_text.prepare(sample)`. A new pipeline calls `Speaker`; it never calls Kokoro,
loads a model or copies a text rule (`AGENTS.md`, "Voice").

Rules (English): strip SSML, markdown, emoji; `--` and `…` become `—` and `...`; times (`10:30 AM` → "ten thirty eh em", `10:00` →
"ten o'clock"), phone numbers digit by digit with a beat between groups, `error 503` → "five zero three" (digits only after
error/code/status/http/errno/exit), thousands, numbers to a trillion, years, dollars, versions, percent; acronyms by *letter names*.
`RULES_REVISION` is 3, so cached Story narration is re-synthesised once.

## Evidence (`scripts/speech_check.py`, Whisper small, 11 sentences, letter error rate; lower is better)

| Run (prepared, chunked) | CER | Note |
|---|---|---|
| `af_bella` 1.0 | 0.0157 | |
| `af_bella` **1.15 (production now)** | 0.0226 | +44 % errors against 1.0 |
| `af_bella` 0.95 | 0.0154 | equal to 1.0 (first 8-sentence run) |
| `af_heart` 1.0 / **1.15** | 0.0167 / **0.0177** | only +6 % at 1.15: the most speed-robust voice tested |
| `af_alloy` 1.0 | 0.0164 | |
| `am_adam` 1.0 | 0.0172 | |
| `af_nova` 1.0 | 0.0196 | |
| `am_michael` 1.0 | 0.0225 | worst |

- **Speed is the real lever**, and it is Story's `voice_speed: 1.15`. At the same speed, `af_heart` makes about 22 % fewer errors than
  `af_bella` (0.0177 vs 0.0226). **Not applied:** changing the production voice or speed is the operator's call (pace helps retention; the
  current voice was approved by ear). Samples to listen to: `~/tmp/speech-check-2/*.wav` (local, git-ignored).
- **Preparation and chunking did not change the score** on this script (0.0154 for raw sentences, prepared sentences and prepared chunks):
  Whisper recovers plain digits and acronyms anyway, so this proxy cannot show their value. Their case rests on the earlier measurements in
  `spoken.py` (bare "A P I" is swallowed) and on Kokoro's documented limits (best at ~100-200 tokens, weak under 10-20, rushes over ~400).
- Voice differences at 1.0 are within noise except `am_michael`; one homophone ("queue" heard as "cue") decided most of the spread.
- The proxy measures intelligibility, not pleasantness. Google's edge over Kokoro is mostly prosody and naturalness, which Whisper cannot
  score. A fair comparison needs a listening A/B; the Google voice is implemented but its live check is blocked (HTTP 403: the API/billing
  is not enabled), see `docs/evidence/kahani/t12-live-auth-check.md`.

## Real run after the change

Accepted T11 Kahani plan, local Kokoro (Hindi) and Whisper word timing, stub picture, through `Speaker`: 53.7 s (was 54.5 s), −14.28 LUFS,
−1.93 dBTP; `qa_check.py` speaking rate, loudness, clipping, silence and level jumps all PASS. Two lines fell back to estimated word timing
(a Whisper word-count mismatch), as before; the fallback lines are now chunks of about 20 words instead of single sentences, so an
estimated line spans a little more time.

## From the suggested recipe

| Suggestion | Decision |
|---|---|
| Voice `af_alloy`/`af_nova`/`am_adam` | tested: no better than `af_bella`/`af_heart` at 1.0; `af_nova` and `am_michael` slightly worse. Voice stays configuration. |
| Speed 0.95-1.0 | Docu already runs at 1.0. Kahani Hindi stays 1.08. Story 1.15 left for the operator (see above). |
| Chunks under 400-500 characters on sentence lines | **adopted**, 400 default, editable `speech.chunk_chars` (200-600) on `/settings`. |
| Strip SSML, Markdown, emoji | adopted (English; Hindi keeps its words). ALL CAPS: handled by the acronym rules, not lower-cased. |
| Numbers, times, phone numbers, error codes as words | adopted. |
| Spell acronyms with spaces ("A P I") | **not adopted**: measured to be swallowed ("PI"); letter *names* are used instead ("eh pee eye"). |
| Comma before dynamic values, em-dash between clauses | `—` and `...` are kept as the pause punctuation; commas are not inserted automatically (that fits announcements, not narration). |
| Inline IPA in `[...]` | not adopted; the respelling lexicon (`DEFAULT_LEXICON`, `pronunciation_lexicon`) is the measured mechanism. |
| Install `captjt/skill-tts`, `dnvriend/kokoro-tts-tool` | **reviewed, not installed.** `skill-tts` downloads a Go binary on first run and calls paid cloud voices (ElevenLabs/OpenAI/Gemini): a second audio pipeline and a paid API, both against the rules. `kokoro-tts-tool` is a Kokoro CLI with its own engine and splitter: also a second path. Its research notes supplied the chunk range above. |

## Limits

- Docu: when burned captions are on, the spoken-form rewrite is **off** (captions would show "eh pee eye"); the report says
  `speech_prep`. Mapping spoken words back to display words, as Story does with `display_spans`, is not built.
- Story's group still joins two scenes in one call when they fit in 400 characters; per-scene calls would change every cached identity.
- No listening verdict yet. Judge by ear before changing production voice or speed.
