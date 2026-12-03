# Word stress for the narrator (4 Dec 2026)

**Goal:** the narration should lean on the words that carry the point, as a storyteller does, instead of reading every word with the same weight.

## How Google does it (researched, not run here)
Gemini TTS voices are language models. They decide which words to stress from the meaning of the sentence, and you steer them in plain language through `input.prompt`
(the repo's provider already sends `input.prompt` + `input.text`). Newer Gemini voices also accept inline mood tags such as `[whispers]` (English tags, square brackets).
There is no per-word emphasis markup: Cloud's Chirp 3 HD voices accept only `phoneme`, `p`, `s`, `sub` and `say-as` in SSML, not `<emphasis>` or `<prosody>`.
So the stress is a property of the model, not a tag we can place. Sources: Google Cloud Text-to-Speech release notes and the Gemini TTS pages (Hindi is listed as supported).
**Not yet tried live:** the project's Text-to-Speech API is not enabled (T12), so nothing about Google has been heard. The connector, per-video choice and key check are in `docs/google-voice.md`. What changed for Google: Kahani now sends a short
storyteller direction as the style prompt unless the operator wrote their own (`providers/voice/google_tts.py` `STORYTELLER_PROMPT`, 130 characters because the prompt is billed with every sentence),
and the local pitch lift below switches itself off when a Google sentence was used, so the voice is never stressed twice.

## How a neural voice stresses a word (what is known, and what is not)
Google has not published how Gemini decides; the model produces audio directly from the text and the style prompt, so the stress is learned, not marked. What speech science and any listener agree on are the
acoustic correlates of a stressed or focused word: a **pitch accent** (the pitch rises to a peak early in the word and falls back, the largest cue), a little more **loudness**, some extra **duration**, and often a
tiny **pause** before it. Which word gets it comes from meaning: the new or important content word, and the question word in a question. Nothing below is measured from Google's output, which I have not heard.

## What the local voice (Kokoro) now does (`media/emphasis.py`)
Kokoro has no stress control and no markup, so the cue is added after synthesis and alignment:
1. **Which words:** per sentence at most two, a question word first (क्यों, कैसे, क्या ...), then the writer's highlight words, the same words the captions show in gold. Only words whose timing came from Whisper forced
   alignment (a guessed time could be another word), at least 0.14 s and at most 1.4 s long, at least 0.9 s apart.
2. **How:** a pitch **accent** over the word (rises to 1.4 semitones, 2.0 for a question word, about a third of the way in, and falls back to normal by the end) with formants preserved (FFmpeg `rubberband`, quality mode, its pitch
   changed over time in one pass), and about 2 dB more level, blended in with 12 ms crossfades. A first version used a flat step up; a rise and fall is how stress actually sounds.
3. **Strength:** Settings, "Word stress strength on the local voice (percent)": 100 standard, 0 off, 200 double.
4. **Timing is untouched,** so captions, scene timings and the mix stay aligned.
5. **Proof:** `reference/mix/audio-provenance.json` has an `emphasis` block with each word's pitch and level before and after.
It is part of the reel delivery (on by default; `audio_delivery: standard` turns it off with the rest). It adds the cue; it does not make Kokoro understand the sentence.

**Not done: duration and the pre-word pause.** Lengthening a word and pausing before it would add roughly two seconds to a Short and move every later word, so the aligned timings, captions and scene boundaries would have to be re-timed
too. I left it until the pitch accent has been judged by ear; if it is worth it, it is a re-timing step after alignment.

## A fix it needed
The aligner split hyphenated Hindi words ("जड़ी-बूटी" came back as two words), so the lines containing them fell back to estimated timing, and the hook line was never stressed.
`word_timing.regroup_tokens` now puts the aligner's tokens back onto the script's words by their combined text. The Sanjeevani video now aligns every line by Whisper (it was 'mixed'),
which also tightens its captions.

## Measured (Sanjeevani, Kokoro `hf_beta`, reel audio, with and without the stress)
16 words stressed in 49 s, including the hook's "हनुमान" and "क्यों"; measured median lift 1.4 semitones and 1.4 dB; duration 49.06 s in both, loudness -14.24 and -14.26 LUFS.
The male voice (`hm_omega`) was run with the earlier alignment: 13 words, 1.35 semitones, 1.3 dB, 55.2 s in both.

## Limits
This is a rise in pitch and level on chosen words: a real, measurable cue, but a cruder one than a model that understands the sentence. Whether it sounds natural has to be judged by listening
(A/B files: `data/art/emphasis2-hf_beta/{plain,stressed}.m4a`, `data/art/emphasis-hm_omega/...`). If a lifted word sounds artificial, lower `KEY_SEMITONES` / `KEY_GAIN_DB` in `media/emphasis.py`.
The best route to Google-quality stress is enabling the Text-to-Speech API (T12) and using the Gemini voice.
