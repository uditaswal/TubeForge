# Reference-reel analysis (4 Dec 2026)

Ten operator-supplied reels, stored only in the git-ignored `data/reference-reels/` (never uploaded). Evidence: ffprobe, keyframe sheets, local faster-whisper (`small`, Hindi forced, so English reels transcribe badly and were read from on-screen captions), spectrogram and loudness. Transcripts are rough; they are for structure and pace, not wording.
No source separation was run (no torch/demucs on this host, 3.7 GiB RAM). BGM must therefore come from a licensed or generated library, not extraction.

## Patterns that repeat in the best reels (OG Krantikaari ×2, Vedas to Vikings)

| Element | What they do | Rule for us |
|---|---|---|
| Hook (0–3 s) | A claim that contradicts what the viewer believes, or links something known to something unknown. "Muhammad Ghori ek aurat se jaan bachakar bhaga tha." "Aap Jhansi ki Rani ko jaante hain. Lekin unse 300 saal pehle…" | Hook = belief reversal or known-to-unknown bridge. Never "Kya aap jaante hain…". `hook_lint.py` enforces the mechanical part. |
| Pace | About 2.0–2.1 spoken words/s (≈125 wpm), phrases of 2–5 s with a beat between | Target 2.0 wps, one thought per line, gaps ≥ 0.3 s after reveals. |
| Concrete detail | Names, year, place ("1175, Patan", General Peixoto kept one burnt arrow on his desk) | One dated or physical detail every ~10 s; claims stay source-checked. |
| Defiance beat | A short quotable line ("Main jhukungi nahi.") | One-line payoff at the emotional peak; becomes the caption punch-in. |
| Ending | Open loop / next part ("Dekhiye Part 2") or a question about the real plan | End on an unresolved stake, not a summary. |
| Language | Roman/Hindi Hinglish, plain spoken, second-person | Hinglish by default; Gen-Z slang only where it fits the character (see `docs/viral-hinglish-style.md`). |
| Visuals | One illustrated still per beat, held 3–20 s, slow push, ember/dust/light-streak overlays, short phrase captions (yellow, 2 lines, low-centre) | Style A/G in the showcase. Motion is 2D, not generated video. |
| Audio | Constant music bed, SFX on cuts and events, dense spectrum (voice + bed + hits), no dead air | T4 `dramatic_cue.py` + real BGM and SFX library; duck bed under voice, impact/stinger on dramatic beats. |
| Loudness | Abbakka reel: peak −0.4 dBFS, LRA 5.5 LU | Do not copy the peak; master to project rule (−15…−13 LUFS, TP ≤ −1.5). |

## Per reel

| ID | Creator | Length / format | Style | Notes |
|---|---|---|---|---|
| Dd_b2hahISJ | OG Krantikaari (Rani Abbakka P1) | 146 s, 1080×1920@24 | Illustrated stills + overlays | Hero close-up held ≈20 s with ember streaks; 43 caption segments; 2.14 wps. Gold/orange/magenta palette. |
| DgP7lD_PwRN | OG Krantikaari (Ghori/Mulraj) | 166 s, 1440×2560@60 | Illustrated stills | 79 segments, 2.04 wps; reversal hook; cliffhanger end. |
| De_9x0ix85W | Vedas to Vikings (Abhimanyu, Day 13) | 92 s | Painterly stills + quote cards | Quote caption with speaker and parva reference; sunset light; English. |
| Des0UMOtMgl | Divyansh Mundra, Mahabharat in a Minute | 42 s | Photoreal macro footage | No speech detected; music/SFX-led cinematic. Needs real footage or a generator: out of reach. |
| DgJb2nJSIkp | uploader not in metadata | 60 s, landscape letterboxed | Cinematic animated clip | English captions; clip is 16:9 inside 9:16. |
| DgfFuInBAn8 | The Autonomy Studio (Wagh Nakh) | 82 s | 3D animation | Needs 3D/video engine: out of reach on this host. |
| DggUShiz_yI | Ranjan AS (Narayana's best bhakta) | 61 s | Flat vector cutout | English small captions + top title strip. |
| Dgh1ZwTRU5K | KENZO Anime Stories | 32 s | Meme card over borrowed clips | Not usable (rights). |
| Dgh3sAcCViq | KathaDrishya | 46 s | Pop-art comic panels | Halftone, boxed captions, English. |
| Dgh4DuIqP8H | The Story Teller (Vidura) | 60 s | Flat vector + glow | Big word-highlight captions, English. |

Pending: Hinglish transcripts for the last four (DggUShiz_yI, Dgh1ZwTRU5K, Dgh3sAcCViq, Dgh4DuIqP8H) were still running when this was written; they are English-captioned, so structure is read from captions.

## Open questions for the operator
1. Style choice (see `data/reference-reels/showcase/index.html`).
2. Source of the stills with no new subscription (Codex image tool on the plan, a free-tier API, or own art).
3. Penguin Club Studio sting: file or description needed; the hook point is ready (`dramatic_cue.py`).

## BGM / SFX sourcing (no separation tool on this host)
Openverse candidates (metadata only, not downloaded or listening-reviewed; all CC BY 4.0 so attribution is required in the credits):
- "Cinematic Battle Music (Star Wars Style)", humanoide9000, 92 s: freesound.org/people/humanoide9000/sounds/685841 (name suggests a soundalike; check before use).
- "Epic Movie Ending (BBC Symphony)", Tomentum+, 46 s: freesound.org/people/Tomentum+/sounds/704399.
- "Deepest Boom Yet", hykenfreak, 8 s impact/boom for the dramatic-cue layer: freesound.org/people/hykenfreak/sounds/248150.
A search for Indian flute/sitar ambience returned nothing; the operator's local Mahabharata music intake (`data/music/mahabharata-intake`, operator-reported permission) and Kokoro-side synthesised music remain the fallbacks. Next step: download one candidate, run `look_at_audio.py` loudness/spectrogram, and listen before any wiring.

Measured (ffmpeg ebur128 on the Freesound MP3 previews, 4 Dec; kept outside the repo in `~/tmp/bgm`): "Deepest Boom Yet" −15.9 LUFS, LRA 24.9 LU, peak −0.3 dBFS (a single high-dynamic hit: fine as an impact cue, must be limited to TP ≤ −1.5); "Epic Movie Ending" −13.5 LUFS, LRA 2.6 LU, peak +0.1 dBFS (steady bed, needs −6…−10 dB under voice and a limiter). These are previews, not masters; fetch the full-quality files and listen before use. I cannot judge musical taste by spectrogram alone: a human listening pass is still required.

## Tools now available (4 Dec, operator approved installing/building them)
- **BGM/voice separation:** Demucs `htdemucs` on CPU in an isolated venv `~/venvs/separate` (torch 2.15 CPU; the project venv is untouched). Command (one reel at a time, about 2x realtime, ≈1 GiB RAM): `TORCH_HOME=$HOME/tmp/torchhome ~/venvs/separate/bin/python -m demucs -n htdemucs --two-stems=vocals --segment 7 -j 1 -d cpu -o data/reference-reels/<id>/stems data/reference-reels/<id>.mp4`. Verified on `Dd_b2hahISJ` (147 s, 4 min 50 s): `no_vocals.wav` −17.8 LUFS, LRA 14.1 LU, shows a music bed with discrete broadband impact hits every ~10-20 s; `vocals.wav` −16.4 LUFS. The stems are for studying structure and SFX placement only; they are another creator's audio and must not ship.
- **Transcripts:** `scripts/reference_reels/transcribe.py` now auto-detects the language per reel. Detected: Hindi for the Krantikaari reels and Vedas to Vikings (narration is Hindi under English subtitles), English for Ram and Lakshmana. All 10 reels have `transcript.json` (earlier forced-Hindi runs kept as `transcript.forced-hi.json`).
- **Proof render:** `data/proofs/proof_hybrid_A_12s.mp4` (2 original stills from the Codex image tool, push-in, 2-line Hinglish captions, Openverse BGM + boom on the cut). Technical check: 1080×1920, 12.4 s, −14.3 LUFS, TP −1.8 dBFS, captions inside the frame. No voice yet; the first render's captions overflowed and audio was −16 LUFS/−0.5 dBFS, both fixed.

## Full proof: 36 s Gita short (hybrid G, 4 Dec)
Built with `scripts/viral_proof/01_voice.py` (shared Kokoro Hindi voice `hm_omega`, spine `media/voice.py`), `02_audio.py` (spine `media/mix.py` narration mix + Openverse bed + boom cues on the plot-twist and closing beats, spine two-pass master with its glue fallback), `03_video.py` (6 stills, push-in/out, 2-line Hinglish captions, fade). Stills: 5 original images from two Codex image-tool calls (operator-approved), local only in `data/proofs/`.
Result (`data/proofs/gita36/final.mp4`): 1080×1920, 35.5 s, −14.6 LUFS, TP −1.9 dBFS, 2.56 words/s. `qa_check.py`: no FAIL (warnings: no quality-report loudness, no thumbnail composed). Inspected a contact sheet at 3 s steps: captions inside the frame, story order reads, student now stressed. Known weaknesses: motion is a gentle push only (no ember/dust overlays yet), beats 2 and 4 reuse one still, the Penguin Club sting is not wired (no file supplied), and nobody has listened to it yet. Production wiring through `pipeline/registry.py` and `dramatic_cue.py` is still to do.

Update (4 Dec, later): `02_audio.py` now derives its cues from `media/dramatic_cue.py` (`derive_cues`, `ducking_envelope`): silence beat at 17.21 s, bed duck + impact at 17.41 s (the plot twist) and a lighter pair at 29.36 s, with the brand-stinger hook resolved to `None` because no Penguin Club file exists. Remastered through the spine: −14.8 LUFS in, TP −1.8; `qa_check.py` no FAIL; `test_dramatic_cue.py` passes. Still unlistened by a human.

Update (4 Dec, later still): `03_video.py` now adds 22 procedural round ember particles (drawtext glyphs, sway + rise, soft alpha) over every beat, no extra image calls; frames inspected, embers read as faint drifting sparks. `qa_check.py` still no FAIL. Beats 2 and 4 still share one still with different crops. Remaining: human listening pass, the Penguin Club sting file, and wiring through `pipeline/registry.py`.

Update (4 Dec, final of this round): beat 4 (the plot twist) now has its own still (extreme close-up of Arjun with Krishna's blue hand pointing at the battlefield; one more operator-approved Codex image call, six images in total). Beats 2 and 4 no longer share an image. Frame inspected; `qa_check.py` no FAIL; audio unchanged (−14.7 LUFS, TP −1.5).

## Music-stem measurements for all 10 reels (demucs `no_vocals`, 4 Dec)
| Reel | Music stem LUFS | LRA (LU) |
|---|---|---|
| Dd_b2hahISJ Abbakka | −17.8 | 14.1 |
| DgP7lD_PwRN Ghori | −19.6 | 10.5 |
| De_9x0ix85W Vedas to Vikings | −18.8 | 9.9 |
| DgJb2nJSIkp Ram/Lakshmana | −18.8 | 6.0 |
| Des0UMOtMgl Mahabharat in a Minute | −14.5 | 2.3 (music-led, no speech) |
| Dgh1ZwTRU5K Kenzo | −17.5 | 26.8 |
| DgfFuInBAn8 Autonomy | −27.2 | 18.9 |
| DggUShiz_yI Ranjan AS | −25.6 | 16.2 |
| Dgh3sAcCViq KathaDrishya | −28.6 | 5.2 |
| Dgh4DuIqP8H Story Teller | −31.4 | 14.0 |

**Finding (the likely cause of "stale" audio):** the reels the operator rates best (the two Krantikaari reels, Vedas to Vikings) keep the music loud (about −18 to −20 LUFS, only a few dB under the voice) and *dynamic* (LRA 10–14 LU: swells, drops and impact hits). Our Gita proof has a bed that is flat (whole-mix LRA 1.4 LU) and sits far under the voice. Next audio change to try: a bed that swells between lines and drops at reveals (ducking envelope from `dramatic_cue.py` plus gain automation by beat), music about 4–6 dB under voice instead of 10+, and SFX hits on every cut. Needs A/B listening by the operator; not yet done.

A/B for the operator's listening pass (`data/proofs/gita36/`): `final_A_flat_bed.mp4` (original, bed far under voice) vs `final_B_dynamic_bed.mp4` (`scripts/viral_proof/02b_audio_dynamic_bed.py`: bed about +6 dB, lifts into each new line, slow breathing, a soft tick on every cut, same cue layer and spine master). Same picture. B mastered −14.95 LUFS, TP −1.99 (the spine's master flattens overall LRA to about 1.6 LU, so the swell is perceptual and small; if B still feels flat, the next lever is mastering less or a separate music-dynamics stage). Not yet listened to by a human.

## Review round 2 (5 Dec) after operator feedback "both are bad: skills unused, voice/words/pronunciation bad, embers useless, need good audio"
Measured with `rea-video-local` (ffmpeg scene detect at 8 fps/216 px, onset detection on the Demucs music-free stems):
| Reel | Cuts | Avg shot | Audio hits (music-free stem) |
|---|---|---|---|
| Dd_b2hahISJ Abbakka | 75 | 1.9 s | 73 (5.0 per 10 s) |
| DgP7lD_PwRN Ghori | 67 | 2.4 s | 107 (6.4 per 10 s) |
| De_9x0ix85W Vedas to Vikings | 12 | 7.0 s | 47 (5.1 per 10 s) |
Our Gita proof had 8 shots (6.8 s each) and about 2 sound events per 10 s: the main reason it feels stale. Also its music sat 20-30 dB under the voice (Demucs shows the references' music only a few dB under it). Fixes made in v3: new story script (Shantanu and Ganga, belief-reversal hook, plain spoken Hindi, no exam analogy); 7 new original stills; ~2.4 s shots built from different framings of each still, hard cuts; a hit on every cut (earshot thud/swish/tick/whoosh) plus dramatic cues; music 14 dB under voice in the intimate half and 7 dB in the climax, swelling into pauses, flute bed then the operator-supplied "important scenes" track (unverified rights, local only); river ambience; silence beats before the reveals; embers removed; Whisper-medium round trip per line (0.57-0.81; flagged Kokoro softening Hindi "ठ"/"त" in "आठ"); voice picker page with 4 Kokoro and 3 Piper voices for the operator's ear (Piper scored lower on the ASR round trip but the ASR is weak, so it needs a human).
Known weak spots: a few crops frame a torso or mostly background; voice pronunciation unverified by ear; the master keeps overall LRA about 1.5 LU because the voice dominates every 3 s window; Penguin Club sting still not supplied (the operator says it is the composer, so the supplied track is used for important scenes instead).
