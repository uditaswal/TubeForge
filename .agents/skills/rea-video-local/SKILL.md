---
name: rea-video-local
description: Reverse-engineer how a reference video was made, using only local free tools (ffmpeg, local Whisper, Demucs, audio-listening, earshot). Per shot, decide live action / film clip / AI still with camera move / 3D / 2D animation / code render / screen capture; list the overlay layer (captions, titles, stickers); break the audio into voice, music and SFX with timing and loudness; give a remake recipe. Use when the operator shares a reference reel and asks how it was made, whether it is AI, or how to recreate it.
---

# rea-video-local: how was this video made?

A local, free, safe adaptation of the open-source `rea-video` method (taxonomy and audio checks are copied unchanged in
`references/`). It does **not** use the `rea-video` CLI, ChatCut, capsule-cinema, any paid generator, any cloud vision
or audio model, or any installer. Never run `curl | sh`, `pip install` from git, or a plugin installer on this skill's
behalf; never upload a reference video anywhere. If a needed tool is missing, say so and stop.

Core rule: **every claim needs evidence; if you cannot tell, write "unconfirmed" and what is missing.** You cannot hear:
sound is read from numbers and spectrograms; say what the operator must listen to.

## Tools (all local, already on this host)
| Need | Use |
|---|---|
| shot list, frames | `ffmpeg` scene filter on a **downscaled** copy (`-vf scale=360:-2,select='gt(scene,0.25)'`), contact sheets `tile=6x2`, single frames with `-ss` |
| speech | `scripts/reference_reels/transcribe.py` (faster-whisper, auto language) |
| music / voice split | Demucs in `~/venvs/separate` (one reel at a time, about 2x realtime) |
| loudness, spectrogram, waveform | `audio-listening/scripts/look_at_audio.py` (local, no network) and `ffmpeg -af ebur128` |
| sound effects | `earshot make "words" -o file.wav` |

Heavy steps (Demucs, Whisper) run one at a time at low priority; check `MemAvailable >= 1 GiB` first.

## Method
1. **Shots.** Count cuts, note the average shot length, and classify each shot's base picture with `references/taxonomy.md`
   (look at frames, not the style: an illustrated look can be AI, 2D or code). Note camera move per shot (push, pan, hold).
2. **Overlay layer.** Captions (colour, outline, position, size, words per phrase, timing against the voice), titles,
   stickers, particles/light streaks, vignettes, transitions.
3. **Voice.** Language, register (shuddh Hindi, Hinglish, Gen-Z), pace in words/second, pauses, delivery.
4. **Music.** Separate the stem, measure its loudness and dynamics, note when it swells, drops or stops (`references/audio.md`).
5. **SFX.** Locate hits on the music-free stem; map each to a picture event (cut, reveal, caption pop). Count hits per cut.
6. **Script.** Hook type (belief reversal / known-to-unknown / question), beats, detail density, ending (open loop or payoff).
7. **Recipe.** For each layer, the cheapest local way to recreate it with the TubeForge spine (`src/tubeforge/media`), the
   cue layer (`dramatic_cue.py`) and licensed or operator-supplied music. Say what needs an image source and what is free.

## Output
Follow `references/output-template.md`, but keep it short: one-line verdict, shot table, overlay list, audio table
(voice / music / SFX with numbers), script structure, recipe, unconfirmed points. Host any artifact for the operator on a
loopback port and give the link (AGENTS.md); never only a path.
