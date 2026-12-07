# Narration connectors: Google Chirp 3 HD and ElevenLabs

**Chirp 3 HD on Cloud Text-to-Speech is the chosen Google voice (verified 7 Dec 2026, en-US and hi-IN); Gemini/Vertex is not used.** Both are paid, optional and off unless a script or the app calls them. Code: `src/tubeforge/providers/voice/google_tts.py` (Gemini for Kahani,
Chirp 3 HD via `synthesize_chirp`) and `src/tubeforge/providers/voice/elevenlabs_tts.py`. Chirp 3 HD has generated real audio (7 Dec 2026, `tech-short.md`); the automated tests use
stand-ins for both services.

## Environment variables (in `.env`, never printed)
| Variable | Used by | Notes |
|---|---|---|
| `GOOGLE_TTS_API_KEY` | Google | Sent only in the `x-goog-api-key` header. The Text-to-Speech API must be enabled for its project. |
| `ELEVENLABS_API_KEY` | ElevenLabs | Sent only in the `xi-api-key` header. |
| `ELEVENLABS_VOICE_ID` | ElevenLabs (optional) | Id of the default voice `Viraj`; skips the name lookup. |
| `ELEVENLABS_MODEL_ID` | ElevenLabs (optional) | Id of the default model `Eleven v4`; skips the name lookup. |
| `TUBEFORGE_GOOGLE_TTS_ROOT` / `TUBEFORGE_ELEVENLABS_TTS_ROOT` | both | Cache and ledger folders (defaults `data/cache/google_tts`, `data/cache/elevenlabs_tts`). |
| `TUBEFORGE_PRONUNCIATIONS` | Google (optional) | Lexicon file (default `config/pronunciations.json`). |

Voice and model are not guessed: ElevenLabs voices are found by name in `GET /v1/voices` (`Viraj`) and models in `GET /v1/models` (`Eleven v4`,
text-to-speech capable). Several matches or none are refused with the reason. Google's Chirp 3 HD default voice is `hi-IN-Chirp3-HD-Enceladus`.

## Settings (`/settings`)
- `elevenlabs_tts.monthly_char_cap` (default 10,000): ElevenLabs characters per month, checked before each call.
- `google_tts.monthly_char_cap` (default 20,000): shared by Gemini and Chirp 3 HD calls.
Both caches make a repeat free: a cache hit makes no call and is not counted. Caps are read at the point of use.

## Scripts
- Check the connection (free, GET only; prints which key is missing and never the key):
  `python scripts/tts_check.py` (add `--google` or `--elevenlabs` for one). It lists the Chirp voices (confirms `hi-IN-Chirp3-HD-Enceladus`),
  the ElevenLabs quota, and resolves `Viraj` and `Eleven v4`.
- Synthesize lines (billed unless cached):
  `python scripts/tts_lines.py --provider google --script script.json --out DIR [--voice ...] [--lines 1 2 3]`
  `python scripts/tts_lines.py --provider elevenlabs --script script.json --out DIR [--voice Viraj] [--model "Eleven v4"] [--lines 1 2]`
  `script.json` is `{"lines": ["...", ...]}`. Output: `DIR/lineN.wav` and `DIR/lineN.json`. It stops at the first refusal.

## Request shapes
- Chirp 3 HD: `POST https://texttospeech.googleapis.com/v1/text:synthesize` with
  `{"input": {"text"}, "voice": {"languageCode": "hi-IN", "name": ...}, "audioConfig": {"audioEncoding": "LINEAR16", "speakingRate": 1.0}}`.
  No Vertex or aiplatform path is used.
- ElevenLabs: `POST https://api.elevenlabs.io/v1/text-to-speech/{voice_id}?output_format=pcm_24000` with
  `{"text", "model_id", "language_code": "hi", "voice_settings": {"stability": 0.5, "similarity_boost": 0.75}}`. The raw PCM is wrapped in a
  24 kHz mono WAV here, so no ffmpeg step is needed. If the account refuses `pcm_24000`, the error shows the HTTP status.

## Pronunciation (Chirp 3 HD)
Do not write bracket notes such as `[whisper]` in the text: the Chirp 3 HD page says only `[pause ...]` tags work, in the `markup` field, and the
connector refuses brackets. Put word pronunciations in `config/pronunciations.json`:
`{"entries": {"लक्ष्मी": "laʃmiː", "राम": {"pronunciation": "ɾaːm", "encoding": "x-sampa"}}}` (IPA by default; `ipa` or `x-sampa`).
- Google documents custom pronunciations for Chirp 3 HD as `input.custom_pronunciations` with `phrase`, `phonetic_encoding`
  (`PHONETIC_ENCODING_IPA` or `PHONETIC_ENCODING_X_SAMPA`) and `pronunciation`. The connector sends the one applicable entry in that shape.
- **Open point:** the page's example shows one object per request, and the REST reference page did not load, so how several entries combine is
  unverified. A line with two applicable entries is refused. Confirm the shape with an operator-approved live check before relying on multi-word lines.
- SSML is not used: Google documents it for synchronous requests only and it is not needed here.
- The cache key includes the entries that occur in the line, so editing an entry changes that line's audio and re-synthesizes it; entries that
  do not occur in the line leave its cache alone.

## Cost notes
- Billing is per character. Google's cap counts the text of each Chirp line; ElevenLabs counts the text only.
- Listing voices, models, and quota is free. A cache hit is free.
- Nothing runs automatically: a script or the app must call the connector.

## ElevenLabs account limits (measured 6 Dec)
- The free plan answers **402 paid_plan_required** for library voices through the API (the default voice "Viraj - Energetic, Clear Narrator"
  is one). Premade voices work; a paid plan is needed for Viraj.
- The key used for the check had no `user_read` or `models_read`, so the quota check fails with 401. Voice listing and text-to-speech work.
  Without `models_read` the model "Eleven v4" resolves to its measured id `eleven_v4`.
- The voice is looked up by full name or by a unique first name; set `ELEVENLABS_VOICE_ID` when two voices share a first name.
