# Google voice (connector and choice), 4 Dec 2026

> **Read first (7 Dec 2026):** the operator's voice is **Google Cloud Text-to-Speech Chirp 3 HD** (`texttospeech.googleapis.com`), not the Gemini/Vertex path described below. The key works against it (voices listed, English and Hindi audio synthesized). The Gemini sections below are history; the 403 about `aiplatform.googleapis.com` does not apply to Chirp. See `tech-short.md` and `tts-connectors.md`.

Optional, paid, off by default. The free local Kokoro voice stays the default until you choose otherwise. **Nothing here has been run against Google yet**: the project's key is not set and the
Text-to-Speech API is not enabled (plan T12). Every behaviour below is covered by tests against stand-ins for Google, not by a live call.

## When your key arrives
1. Put `GOOGLE_TTS_API_KEY=...` in `.env` and restart the stack (`scripts/restart_stack.sh`). The key is read from the environment only: it is sent in the `x-goog-api-key` header, never stored, shown, logged, cached or put in an error message.
2. Settings, bottom of the page, **Voice: Google (preview)**: press **Check key (free)**. It asks Google to list the Hindi voices; nothing is synthesized, billed or counted. A refusal shows Google's reason
   (a 403 usually means the Text-to-Speech API is not enabled for that key's project).
3. Pick a voice (type or choose from the list), press **Save voice**, then **Play sample**. A sample is billed once (a few dozen characters) and cached, so replaying it is free.
4. Choose where it is used: Settings, "Use the Google voice for kahani Shorts" (the default for every Kahani Short), or per video (below).

## Choosing the narrator for one video
- **Studio**, New generation, section **Narrator, audio and music**: **Voice source** (My default, Local voice, Google voice) and **Google voice** (enabled only when the source is Google; "Settings voice" or one of the 30).
- **Batch plans** (markdown, per short): `voice_source: local|google`, `google_voice: Algenib`. Leave them out to follow Settings.
- The choice rides on the request but is invisible to script writers and to the paid script cache (like `audio_delivery`), so it never causes a paid retry.
- **No key**: a video that asks for `google` outright fails with the reason before anything renders. A Settings-wide default falls back to Kokoro per sentence with a visible note instead.
- **Cap**: `google_tts.monthly_char_cap` (default 20,000 characters a month) refuses the call before it is made; Kokoro covers that sentence and the note says so. Cached repeats are free. The style line is sent with every
  sentence and counts toward the cap, so it is kept short.
- **Record**: `reference/mix/audio-provenance.json` has a `voice` block (source, voice, model, prompt, Google and fallback sentence counts, notes) and the audio licence entries name the provider actually used.

## The voices
`providers/voice/google_tts.py` `GEMINI_VOICES` lists the 30 prebuilt Gemini voices. Google's documentation labels the gender of only some (Achernar, Aoede, Autonoe, Sulafat, Vindemiatrix, Zephyr female; Achird, Algenib, Algieba, Alnilam, Umbriel,
Zubenelgenubi male); those are shown, the rest are left unlabelled rather than guessed. Nothing I could verify says how any voice sounds in Hindi, so there is no ranking. `AUDITION_FIRST` (Algenib, Alnilam, Algieba, Umbriel, Sulafat,
Vindemiatrix, Schedar) is only a starting list for a storyteller: the labelled male voices (the reference narrator is a deep male voice), two labelled female voices and the saved default. Play samples and choose by ear.

## Style direction
Gemini voices take plain-language direction in `input.prompt`. While the saved Speaking style is the generic default ("Read aloud in a warm, welcoming tone."), Kahani sends `STORYTELLER_PROMPT` instead (130 characters:
a calm Hindi storyteller who leans on each sentence's key word, lets questions rise and statements settle, and pauses before a reveal). Write your own in Settings to override it. Stress is the model's job here, so the local
pitch lift (`docs/voice-emphasis.md`) switches itself off whenever a Google sentence was used.

## What is not verified
Request shape (`input.prompt` + `input.text`, `voice.modelName`, LINEAR16, `audioConfig.pitch` 0 and `speakingRate`) is the operator-supplied one and has never been answered by Google. If Google rejects `pitch` or `speakingRate` for a Gemini model,
the error appears in the sample button's message and in the job's note: tell me and I will drop the field. The default model name (`gemini-3.1-flash-tts-preview`) is editable; Google's own pages disagree about which Gemini TTS model is current.
Pricing and terms: https://cloud.google.com/text-to-speech/pricing and https://cloud.google.com/terms/service-terms. Disclose synthetic narration (the Kahani description already does).
