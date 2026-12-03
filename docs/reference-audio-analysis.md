# Reference reel: what was measured, what it means, what changed

Status (1 Dec 2026): **IMPLEMENTED and measured; not listened to by anyone.** The reference is an audio file the operator supplied (a Hindi story
reel, 49 s container, 47.5 s of audio, the Hanuman and the Sanjeevani mountain episode). The file is not stored in the repository
(copyright unknown; the media guard blocks audio); `docs/reference-audio-profile.json` holds the measurements only, and `scripts/audio_profile.py`
reproduces them from the file.

**Read this first: nobody here can hear.** Everything below is measured with ffmpeg, numpy and Whisper, or inferred from those numbers and marked
*inference*. What a voice *sounds like* (warmth, naturalness, how a line is stressed) is not measured and not claimed.

## Measured

| What | Reference | Our standard Kahani (same story) |
|---|---|---|
| Length | 47.5 s (speech to 43.0 s, closing to 45.0 s) | 53.7 s |
| Integrated loudness / range | **−13.9 LUFS** / 4.2 LU | −14.2 LUFS / 1.9 LU |
| True peak | 0 dBFS (the boom; an mp3, so a hot master) | −1.9 dBTP |
| Level steadiness (std of 1 s RMS in the speech) | 2.05 dB | 2.3 dB |
| Stereo | near-mono (side channel 14-20 dB under the middle) | mono |
| Pace | **3.18 words/s including its pauses** (138 words, 25 lines in 43 s, median line 4 words) | 2.75 words/s (148 words) |
| Energy by band (speech part) | 40-120 Hz **10.6 %**, 120-250 22.6, 250-500 **36.4**, 500-2k 25.6, 2-6k 3.8, 6k+ 0.9 | 1.5, **51.4**, 25.2, 16.2, 3.3, 2.4 |
| Bed | continuous, never below −42 dB; tonal lines at about 72, 109, 232, 294, 330 Hz (a drone and a few pad notes, D-centred); **no steady tempo** (autocorrelation of the bass envelope ≤ 0.06) | chord-and-pluck synth bed |
| Ending | music fades; **about 0.6 s of true silence** (−60 dB or lower; digital silence about 0.55 s); then **one full-scale hit**: peak 0.999, centre of energy 121-141 Hz, 94-95 % of its energy under 200 Hz, held about 0.7 s then dropped within 0.3 s; silence to the end | no closing beat |
| Other sound effects | none separable (see limits) | none |

## Inference (from the numbers and the transcript; marked as such)

- **A deep male narrator over a bass-heavy bed.** The reference has 10.6 % of its energy under 120 Hz and 36 % at 250-500 Hz. The two Kokoro male Hindi voices carry 8-10 % under 120 Hz, the female voices 0.1-0.2 %. The bed also contributes bass, so this is not proof; pitch could not be tracked (the bed's partials sit exactly where a pitch tracker looks for the voice).
- **The story is built, not described.** Whisper's Hindi spelling is poor, but the line structure is reliable: a crisis in the first line, then very short lines carrying dialogue ("is Hanuman alive?", a surprised reply, a condition that changes the plan), a concrete instruction (four herbs, between two named mountains), an obstacle (the herbs vanish), a bold solution (lift the whole mountain), a payoff (the fragrance revives the army), a grace note (he returns the mountain), and a **closing maxim** ("when everyone falls, one Hanuman is enough"), followed by silence and the boom. Honorifics (जी) repeat.
- **Rhythm.** Setup lines of 11-15 words, then runs of 2-6 words (word counts per line come from Whisper's line splits and are reliable; per-line speeds are not, so no claim is made about them).
- **Consistent loudness.** The speech section moves only 2 dB; the boom is the one loud event (7 dB over the speech).

## What it means for us, and what changed

| Reference trait | Our change | Evidence |
|---|---|---|
| Short punchy lines, dialogue, escalation, closing maxim | `yt-script/kahani-v1.md`: a "Reel narrator style" block (the writer reads it on every Kahani job; the application's own checks still apply: question first, no quote marks, no ellipsis, sentences at most 20 words) | `tests/test_reel_delivery.py` guards the markers |
| Pace 3.18 words/s | `kahani.reel_delivery`: line gap 0.10 s (0.30), scene gap 0.25 s (0.55), internal pauses capped at 0.18 s with the shared `compress_pauses` (the voice pauses at every comma and danda), Hindi speed 1.2 (1.08) | Hindi voices at 1.08 vs 1.2, robust median letter error: 0.23 → 0.20 (`hf_alpha`), 0.19 → 0.19 (`hf_beta`), 0.24 → 0.17 (`hm_omega`), 0.25 → 0.22 (`hm_psi`): no clarity cost in Hindi (unlike English `af_bella`, where 1.15 costs +44 %) |
| Drone bed | `media/delivery.py::drone_bed`, a synthesized D drone and pad (a little louder under the voice, 16 dB below instead of 20, still carved and ducked) | spectrum test; QA "music close to speech" warnings rise (33 → 69-78 stretches): the price of a louder bed, judge by ear |
| Closing silence then boom | `delivery.closing` + `fade_bed_tail`: the bed fades inside the voice tail, 0.5 s of true silence, a synthesized boom (centre 118 Hz, 94 % under 200 Hz) | real render: silence before the hit 0.61 s (reference 0.61), −14.3 LUFS and −1.9 dBTP, inside the Shorts gate |
| Male low-register narrator | not changed: the voice is the plan's choice. Listening samples with `hf_beta` and `hm_omega` are in `artifacts/review/reel-delivery-20261201/` | operator to choose |

Everything is **off by default** (Settings → Kahani Shorts → "Use the reel delivery"). Nothing is recorded or sampled, so no licence applies; `audio-provenance.json` records the boom as a synthesized effect.

## Real renders (accepted T11 plan, real Kokoro and Whisper timing, stub picture)

| | words/s | length | LUFS / dBTP | closing | notes |
|---|---|---|---|---|---|
| reference | 3.18 | 47.5 s | −13.9 / 0 | silence 0.61 s, boom centre 141 Hz | |
| standard `hf_beta` | 2.75 | 53.7 s | −14.3 / −1.9 | none | |
| reel `hf_beta` (first try, gaps only) | 2.87 | 53.3 s | −14.4 / −1.9 | silence 0.6 s, boom centre 52 Hz (too low) | the internal pauses were the problem, not the line gaps |
| reel `hf_beta` (pause cap) | 2.90 | 52.6 s | −14.3 / −1.9 | silence 0.61 s, boom 100 Hz | pace still short of 3.0 at speed 1.08 |
| reel, speed 1.2 | see `scripts/audio_profile.py` on the samples | | | | recorded in the handoff after listening |

## Limits (be honest about these)

- **Pauses cannot be measured in the reference.** The bed fills every gap (nothing is below −42 dB), and Whisper's line gaps are artifacts. An earlier claim here that the reference has "almost no silence between lines" was **withdrawn**: only its pace (3.18 words/s including pauses) is reliable.
- **Subtle effects.** Risers, whooshes or hits under the voice cannot be separated from voice and bed with these tools. If you want a specific sound matched, give a timestamp.
- **Whisper small is weak in Hindi** (transcription errors; letter-error scores have a high noise floor and a few garbage transcripts). Hindi comparisons here use medians and trimmed means.
- **Enunciation is not measured.** The Google voice is the best candidate for Hindi enunciation and is blocked until its API/billing is enabled (HTTP 403).
- One reference file is one data point. Treat the numbers as a target to approach, not a standard.
