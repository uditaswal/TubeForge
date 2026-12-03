---
name: om-audio-delivery
description: Use whenever a TubeForge video's narration, voice, music bed, sound effects, pacing or ending is generated, tuned, reviewed or compared with a reference. Covers the single speech path, the measured reel delivery (tight lines, drone bed, closing silence then boom), the voice and speed evidence, and how to verify audio by measurement because an agent cannot listen.
---

# Audio delivery for narrated videos

Load this before touching voice, speed, text rules, the music bed, sound effects or the ending of any narrated video (Story, Kahani, Docu, long form), and before reviewing one.
It is guidance for people and agents building video. It is not sent to the script writer: the writer's own style rules are in `yt-script/kahani-v1.md`.

## Rules that never bend
1. **One speech path.** All narration goes through `src/tubeforge/media/speech.py` (`Speaker`) and `media/speech_text.py` (clean, spoken form, chunks). Never call Kokoro, load a TTS model, write a text-normalising helper, or copy mix/master code into a new module, script or `reels/` folder. A new look is a renderer entry in `pipeline/registry.py`. Details: `docs/speech-pipeline.md`.
2. **You cannot listen.** Report what you measured (loudness, pace, pauses, spectrum, closing beat, Whisper letter error) and say plainly that nobody has listened. Never write "sounds natural/clear/warm". The operator decides by ear; hand them the WAV.
3. **Synthesize, do not source.** Sound effects and beds in the pipeline are synthesized (`media/delivery.py`), so no licence applies. A recorded effect or track needs a recorded licence entry (`audio_licenses` in `audio-provenance.json`) and the operator's approval. Paid cloud voices need the operator's go-ahead.
4. **Defaults stay unless the operator flips them.** The reel delivery is a Settings switch (`kahani.reel_delivery`, off). Do not change production voice or speed in `config/production.yaml` because a metric improved: show the evidence and the samples.

## The measured reference (`docs/reference-audio-analysis.md`, `docs/reference-audio-profile.json`)
A Hindi story reel the operator likes: 47 s, **−13.9 LUFS**, loudness range 4.2 LU, near-mono, one voice over a continuous drone, **3.18 words per second including its pauses**, **25 lines in 43 s (median 4 words)**, level steady within 2 dB. Its pauses cannot be measured (the bed fills every gap), so match its pace, not a pause length.
The ending: the music fades, **about 0.6-0.8 s of true silence**, then one **full-scale deep boom** (95 % of its energy under 200 Hz, centre ~120-140 Hz, held ~0.7 s, then dropped), then silence. Nothing else in the file measures as a sound effect.
Our standard delivery is 2.75 words per second with 14-17 % of the narration in silences, no drone, no closing beat.

## Pace, pauses and phrasing
- Pace comes from **pauses and line length first, speed second.** (Internal pauses at commas and dandas are the big one: cap them with `Speaker(max_pause=…)`, as the reel delivery does.) Speed past ~1.0 costs clarity (English `af_bella` 1.15: +44 % letter errors against 1.0; `af_heart` holds up best at 1.15: +6 %). Close the gaps before raising speed.
- Chunks: at most `speech.chunk_chars` (400) at sentence ends, never a lone fragment (Kokoro is weak under ~10-20 tokens and rushes past ~400).
- Pauses are punctuation (comma, danda, em dash), not stage directions. Acronyms by letter *names* ("eh pee eye"), never "A P I" (measured: swallowed). Hindi text is never rewritten (captions and word timing are built from it).

## The reel delivery (`src/tubeforge/media/delivery.py`, Settings → Kahani Shorts)
Tight timing (0.10 s between lines, 0.25 s between scenes), a synthesized D-centred drone bed (a little louder under the voice, still carved and ducked so speech stays clear), and the closing beat. Off by default until the operator has listened. The picture runs through the closing silence and boom; the voice stem keeps its own tail so the "no silent gap of 1 s" check still holds.

## Topic briefs
The craft rules for the script live in `yt-script/kahani-v1.md` and apply to every Kahani job. A topic brief carries only the story: use the template in `docs/master-prompts/kahani-reel-narrator.md` (stakes, the turn, dialogue worth keeping, the concrete instruction, obstacle, bold solution, payoff, closing line). Do not paste the craft rules into briefs.

## Verify, in this order
1. `python .agents/skills/om-video-quality/qa_check.py <job folder>`: loudness gate (−15…−13 LUFS, true peak ≤ −1.5), speaking rate, clipping, silences, `pause-share` (informational), `reel-pace` and `closing-beat` (reel only), licence trail.
2. `python scripts/audio_profile.py <mix.wav> --words <spoken words>`: your numbers beside the reference, with the differences marked.
3. `PYTHONPATH=src python scripts/speech_check.py --out <dir> --whisper <model> --run prepared-chunked:<voice>:<speed> [--lang hi]`: Whisper letter error for a voice/speed (a clarity proxy, not pleasantness). It writes WAVs for the operator to hear.
4. Look at a spectrogram when something is off: `ffmpeg -i mix.wav -lavfi showspectrumpic=s=1700x560:legend=1:scale=log:fscale=log:start=60:stop=12000 spec.png`, then view the PNG.
5. Hand the operator the WAV and the numbers; record their verdict in the handoff.

## What is not solved
Whisper small makes real Hindi errors, so Hindi letter error has a high noise floor. The Google voice (best candidate for Hindi enunciation) is blocked until its API/billing is enabled. Pitch cannot be tracked through a loud bed with these tools, and subtle effects under a voice cannot be separated from it: ask the operator for timestamps of any effect they want matched.
