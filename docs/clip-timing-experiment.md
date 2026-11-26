# Partial-download timing experiment

25 November 2026. **IMPLEMENTED** as a read-only diagnostic. No production timeline, cache manifest or reviewed artifact was changed.

## Finding and implementation

PeakCut's studio/media.py find_offset matches a section against full-source audio using FFT correlation, then accepts the strongest location. TubeForge's experiment normalizes for gain/DC and checks three separated two-second probes. Each needs correlation at least 0.85, a margin of at least 0.08 over competing peaks outside 100 ms, and agreement within one 30 fps frame. Weak evidence, ambiguity, silence, short samples, inconsistent anchors or a peak at the search boundary retain the expected start and report the reason.

The pure helper is clips/media/audio_alignment.py, reached outside clips only through pipeline/clip_runs.py inspect_audio_alignment. It accepts normalized mono PCM and an expected offset relative to the reference array, allowing a bounded source neighborhood. It performs no downloads, transcription, rendering or file mutation. It is not called by production materialization and adds no runtime overhead there.

## Real retained-source evidence

The full original audio and three cached sections from the operator-supplied ZIPCptw_Otg recording were decoded locally at 16 kHz. Each comparison used the first 30 seconds of its section and a bounded neighborhood of the full audio. Hashes of the full audio and all sections were unchanged afterward.

| Cached section | Recorded start | Measured start delta | Result |
|---|---:|---:|---|
| r-0000208000-0000255000.mp4 | 207.667 s | +12.25 ms | aligned within one frame |
| r-0000896000-0000945000.mp4 | 895.667 s | +19.50 ms | aligned within one frame |
| r-0001455000-0001512000.mp4 | 1453.667 s | +18.25 ms | aligned within one frame |

All three probes agreed for each file; correlations ranged approximately 0.953–0.998. A controlled +1.25-second error in the declared start (metadata only, using the same real audio) recovered the baseline measured start exactly in all three comparisons. This proves recovery of the controlled error; it does not claim that the downloader produced a naturally shifted file.

Evidence is retained locally in artifacts/review/clip-acceptance/inspection/source-alignment/proof.json, with full/section SHA-256 values, probe positions, scores, margins and unchanged-file checks. The local reproduction script is artifacts/review/clip-acceptance/check_source_alignment.py. Both paths are intentionally ignored with the retained media. There were zero new downloads and zero model calls.

## Validation and limits

Seventeen focused diagnostic/boundary checks passed in 16.38 seconds. They cover gain/noise, aligned starts, positive/negative shifts, silence, repeated waveform/music, unrelated sound, inconsistent anchors, short samples and invalid sample clocks. Ambiguous fixtures preserve the original offset. Boundary tests ensure clips imports remain isolated.

The existing real source mappings already satisfy the one-frame criterion. Automatic correction is therefore not enabled from this sample. Before integration, prove a real mismapped source benefits, preserve the original evidence, inspect playable A/B openings and listen, then add bounded Settings/timeout/cancellation behavior around actual decoding and promotion. Full listening and A/B video inspection were not performed in this experiment. A different dub/audio track, nonlinear clock drift, missing audio and long repeated passages must remain refusal/fallback cases rather than guessed corrections. Wider Phase 5 acceptance remains unverified.
