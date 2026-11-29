# T3 audio A/B: Rani reel, foggy chain against the clear chain (29 Nov 2026)

`before` re-runs the original chain (`KAHANI_CLEAR=0`) from the same script, voice lines and music; `after` is the clear chain (`KAHANI_CLEAR=1`, int8 Kokoro); `after-fp32` is the same with the fp32 Kokoro model. `original` is the committed reel mix, re-measured with the lag-aligned metric. Measured by `scripts/audio_clarity_report.py` (Whisper small, Hindi, CPU, int8).

| Measure | original | before | after | after-fp32 |
|---|---|---|---|---|
| Integrated loudness (LUFS) | -14.34 | -14.25 | -14.05 | -14.01 |
| True peak (dBTP) | -1.5 | -1.76 | -1.99 | -1.99 |
| Presence/mud, mix (dB) | -17.9 | -18.37 | -13.29 | -12.99 |
| Presence/mud, voice stem (dB) | -21.41 | -21.26 | -13.33 | -12.96 |
| Speech over background (dB) | 5.6 | 6.6 | 15.53 | 16.29 |
| Reverb tail, voice stem (dB, lower is drier) | -7.58 | -6.35 | -82.77 | -89.69 |
| Reverb tail, mix (dB) | 1.18 | 0.44 | -3.22 | -3.89 |
| CER, Whisper small hi (lower is better) | 0.6757 | 0.6913 | 0.1961 | 0.1592 |
| Stem lag (ms) | 0.0 | 0.0 | -0.05 | -0.05 |

**Voice-only control:** Whisper small on the original voice stem alone (reverb baked in, no music) scores CER 0.6583, almost the same as the full original mix (0.6757). So the fog the reel had was in the voice chain (room reverb on the voice, double `tanh` saturation, linear resampling), not in the music masking the voice.

## Acceptance (docs/kahani-video-plan.md, T3)

| Criterion | Target | `after` (int8) | `after-fp32` |
|---|---|---|---|
| CER down at least 30 % from baseline (or <= 0.10) | <= 0.473 | 0.1961 (71 % lower) | 0.1592 (76 % lower) |
| Presence/mud up at least 4 dB (mix) | >= -13.9 | -13.29 (+4.61) | -12.99 (+4.91) |
| Speech over background at least 15 dB | >= 15 | 15.53 | 16.29 |
| Reverb tail down at least 10 dB (voice stem) | <= -17.58 | -82.77 | -89.69 |
| LUFS -15..-13 and true peak <= -1.5 | inside | -14.05 / -1.99 | -14.01 / -1.99 |

Only the absolute CER <= 0.10 alternative is not met; the relative criterion is. fp32 Kokoro measured better than int8 on this one sample (single run, so a small, not a proven, difference); fp32 is the recommended model for kahani.

**Not verified:** the plan requires the operator to listen and say it is clear. Until then T3 is IMPLEMENTED. Files for listening: `artifacts/review/kahani-audio-ab/{before,after,after-fp32}/mix.wav` (git-ignored).

Changes that made the A/B honest: the metric now estimates and removes stem lag and fits the voice gain inside the mix (the mastered mix lagged the stem by 10 ms because FFmpeg `alimiter` delays by its attack; `master_two_pass` now trims it, so audio and video stay sample-aligned), and `loudnorm` is pinned to the input sample rate (it otherwise outputs 192 kHz).
