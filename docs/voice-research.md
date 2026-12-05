# Hindi and Hinglish narration research

This lab uses the eight accepted Shantanu/Ganga lines, the isolated vocals of
three local Hindi reference reels, and the existing CPU host. Candidate
generation and measurement run locally. The reference stems are for comparison.

## Source identity and limitations

The accepted picture is `data/proofs/shantanu_v2/shantanu_ganga_v3.mp4`.
The measured candidates are regenerated voice-only files made from
`/home/uditaswal/tmp/v2/script.json`. They have a common loudness target, but
the scripted pauses and resulting durations vary. These files therefore
qualify individual voices and delivery treatments. Any full mix remuxed to the
accepted picture needs its own timing and listening review. The screen records
SHA-256 hashes of line WAVs, full audio and reference transcripts.

The current Kokoro eSpeak Hindi frontend emits distinct phonemes for
आठ, आठवें, सात and साथ, and those symbols survive Kokoro ONNX vocabulary
filtering. Existing Whisper confusions cannot identify whether model
realization, the recognizer or both caused the problem. The accepted display
script already spells सिम्प and पार्ट टू in Devanagari. The tuned experiment
changes pronunciation input only and retains the accepted display text.

## V1 model and licence evidence

| Candidate | Licence evidence | Qualification |
| --- | --- | --- |
| Kokoro hm_omega, tuned hm_omega, polished hm_omega | [Kokoro-82M model card, Apache-2.0](https://huggingface.co/hexgrad/Kokoro-82M) and [ONNX conversion and voice pack](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0) | Local int8 voice, no new production engine. |
| Piper hi_IN Rohan medium | [Piper voices model card](https://huggingface.co/rhasspy/piper-voices/blob/main/hi/hi_IN/rohan/medium/MODEL_CARD) shows MIT for the repository and separate IIT Madras Hindi Mono Male corpus terms. [IIT Madras database terms](https://www.iitm.ac.in/donlab/indictts/database) | Benchmark comparator. Confirm the applicable terms for the exact downloaded voice revision before commercial adoption. |
| Goonj-1-82M | [Released model card, Apache-2.0](https://huggingface.co/BH-Builds/goonj-1-82M) | **BLOCKED** on host I/O. The card describes synthetic training with ElevenLabs persona references and Fish Audio. Retain the exact checkpoint and voicepack provenance if the model advances. |
| IndicF5 | [Model card, MIT metadata, gated access and permission requirement](https://huggingface.co/ai4bharat/IndicF5) and [author source](https://github.com/AI4Bharat/IndicF5) | **BLOCKED** for this trial until access and an explicitly permitted prompt voice are available. Confirm the weight grant and any additional access terms before a commercial decision. |
| Indic Parler-TTS | [Model card, Apache-2.0](https://huggingface.co/ai4bharat/indic-parler-tts) | **NOT STARTED** on this host. The 0.94B weights alone are about 3.5 GiB at FP32 or 1.75 GiB at FP16, before runtime buffers and inference. Reconsider a measured quantized build or a larger CPU host. |

The Goonj CPU feasibility probe stopped after 242 s. At 195 s it had used
three seconds of CPU, with 196,728 KiB of last observed live RSS, and was waiting
in the kernel's folio I/O path. It produced neither a completed CPU model load
nor an audio sample. The second launch was deferred when host pressure exceeded
the gate or another media job held the slot. The observed RSS is a partial
startup reading. Goonj CPU inference and voice quality are unmeasured.

For IndicF5 feasibility, accept access terms on its Hugging Face model page and
provide a read-only token through the local environment. Pin and review the
repository revision before loading its custom model code. Provide a 3–10 second
voice recording cleared for this use and its exact transcript. A reference
reel is not authorization to clone its speaker. Load on CPU in an isolated
process, synthesize one line, and record peak RSS and seconds per generated
second before extending to all eight lines.

## V2 objective screen

The round-trip command is set up to transcribe every candidate line independently using the cached
faster-whisper `medium` model on CPU int8 with Hindi forced and VAD disabled.
WER and CER use edit distance on NFC/case-folded text with punctuation removed
and combining marks preserved. Rates are pooled over all eight lines. The
per-line evidence keeps the hypothesis and edit counts. Hindi spellings,
spacing and ASR confusions affect these rates.

Pitch uses 16 kHz mono, a 60–450 Hz YIN-style period estimate, and the 5th to
95th percentile of voiced frames. Pauses are consecutive low-energy bins
lasting at least 160 ms, relative to the 95th percentile frame energy of each
clip. Speaking rate is estimated eSpeak Hindi IPA vowel nuclei per active
second. The reference inputs use their retained automatic transcripts, so
transcription errors, schwa treatment and diphthongs affect the estimate.
FFmpeg EBU R128 reports integrated loudness and loudness range. Source
separation can leave music and effects in the reference vocals.

**VERIFIED for the prosody screen.** The offline pass measured four complete
candidate WAVs and three isolated reference vocal stems in 30.2 seconds, with
421 MiB peak Python RSS. Candidate generation and post-processing times exclude
setup and final loudness measurement. RTF is compute seconds per second of
voiced-line files, including any pauses within those files. Kokoro and Piper
RSS is measured in separate generation processes. The polish row is incremental
cost on pre-synthesized Kokoro audio.

| Audio | Duration s | F0 mean ± SD Hz | F0 p05–p95 Hz | Est. syllables/active s | Pause | I LUFS | LRA LU |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| ko-hindi | 57.78 | 135.1 ± 34.7 | 87–195 | 4.58 | 19.1% | -14.7 | 1.6 |
| ko-polished | 55.49 | 135.2 ± 31.7 | 91–193 | 4.80 | 19.7% | -14.7 | 2.4 |
| kokoro | 54.55 | 133.5 ± 31.8 | 90–193 | 4.87 | 19.4% | -14.7 | 2.2 |
| piper-rohan | 56.11 | 163.4 ± 48.6 | 114–213 | 5.50 | 30.7% | -14.7 | 2.1 |
| Dd_b2hahISJ | 146.58 | 230.6 ± 46.2 | 172–308 | 4.69 | 23.8% | -16.4 | 5.0 |
| DgP7lD_PwRN | 166.42 | 212.0 ± 44.1 | 165–288 | 4.88 | 28.0% | -15.1 | 4.7 |
| De_9x0ix85W | 91.60 | 191.1 ± 145.6 | 69–444 | 5.39 | 44.1% | -13.7 | 7.0 |

| Candidate | Setup s | Generation or processing s | RTF | Peak Python RSS MiB |
| --- | ---: | ---: | ---: | ---: |
| ko-hindi | 3.80 | 99.36 | 1.828 | 381 |
| ko-polished | 0.00 | 17.25 | 0.334 | 48 |
| kokoro | 13.70 | 87.03 | 1.703 | 402 |
| piper-rohan | 17.93 | 10.23 | 0.194 | 421 |

The three references span 4.7–7.0 LU of loudness range, versus 1.6–2.4 LU for the
synthetic candidates. Kokoro's estimated active speaking rate overlaps the
references, but its pause ratio is lower. Piper has more measured pause time
than any tested Kokoro variant and a faster estimated rate while active. The
Abhimanyu pitch estimate extends near both analysis bounds, so it is unsuitable
for a precise pitch target without inspecting the separated signal. Speaker
identity and residual effects can change pitch and pause measurements.

**BLOCKED for the fresh Whisper-medium round trip.** All three references
completed before model loading stalled. The medium process reached 1,435,064 KiB
RSS with only nine CPU seconds after 4m38s, and was waiting on host disk I/O.
At that check the host had 725,712 kB available, memory pressure some avg10 of
64.13, and I/O pressure some avg10 of 94.40. The process was stopped and
terminated with exit 143. It produced no fresh CER/WER or per-line hypotheses.
The older brief's scores used different scoring and audio, so use them only as
historical context. Repeat the prepared round trip when the host has sustained
headroom or on another authorized machine with the pinned local snapshot.
Use the blind clips now for pronunciation review.

## V3 processing result

The polish candidate starts from the same raw Kokoro lines. It reuses TubeForge
voice EQ, adds gentle de-essing and quiet early reflections, varies pitch and
tempo slightly by line, and adds 0.40 s total to three reveal holds. Compared
with baseline, total duration rose from 54.55 to 55.49 s, pause ratio from
19.4% to 19.7%, and loudness range from 2.2 to 2.4 LU. Pitch variation did not
widen on this sample. This is a measured conservative treatment, with delivery
preference still open. This V3 A/B applied processing to baseline Kokoro. The
picture audition applies the same polish to the tuned Kokoro voice before the
line-by-line fit, so the measured V3 delta cannot be attributed to the audition
as a whole.

## V4 picture audition

The full audition uses tuned Kokoro plus the polish chain. The eight lines were
fitted to the existing Shantanu v3 starts without changing the accepted text.
Per-line tempo ratios span 0.994–1.155×. The lab script preserves the original
video packets and mixes against the locally reconstructed music/effects stem.
The retained remux evidence reports a 54.500 s picture and a mastered mix at
−14.78 LUFS, −1.91 dBTP before AAC encoding. The output probe reports
1080×1920 H.264 at the original 24 fps, with mono AAC at 24 kHz.
The delivery check verified matching original picture packets
(`e1d839203b549e4a31a82a65a704997fcf5285a7905cdb857f4770268857569d`),
fully decoded all 1,308 frames, and inspected the frame contact sheet.
The encoded mix measured −14.82 LUFS and −1.84 dBTP. The canonical job QA
script stopped at the missing production `content_package.json` gate. This
standalone audition uses the retained eight-line script and its matching
digest. The packet, decode, loudness and contact-sheet checks were run
separately. Operator listening remains open.

## V5 opt-in integration

For the next controlled listening comparison, start with polished Kokoro as the
lowest-change candidate for this picture. It uses the same Apache-2.0 Kokoro
voice and adds 17.3 seconds of processing on the measured host. Budget for
baseline synthesis as well (87.0 seconds and 402 MiB peak for this run). Review
the tuned Kokoro clip directly for the आठ forms and पार्ट टू, since the polish
stage leaves the underlying pronunciation intact. Piper is the CPU-efficiency
candidate at 10.2 seconds of synthesis and 421 MiB peak. Its commercial terms
need confirmation and the operator has to judge its delivery. A listening
preference is still needed before adopting a production preset.

The implemented opt-in is `pipeline.kokoro.kahani_hindi_pronunciation`
in YAML. It defaults to false. The Kahani local producer passes the flag to the
existing shared `kokoro_tts` callable. The profile uses the same ONNX model and
voice pack, changes supported loanwords and the three आठ forms at synthesis
time, and inserts 140 ms between comma-separated clauses. The accepted script
continues to supply captions and alignment. Enabled renders record
`hindi-pronunciation-v1` in the audio provenance alongside the output mix hash.
The tuned dry study used speed 0.97; the Kahani production path continues to
use its existing 1.08 speed. A phoneme parity check compared the audition
and production profile on all eight lines and matched all 19 model calls
at the same synthesis speed.

The research polish and picture fitting are audition treatments outside that
profile. Listen to the tuned dry clip for the effect closest to the opt-in
change. Judge the full audition separately and review an exact new Kahani
artifact if the opt-in is used for production. The setting and restart steps
are described in [Settings](settings.md).

## Reproducing the screen

Run from the voice-research worktree after the candidate manifests exist.
Point the screen at the cached faster-whisper-medium snapshot directly to
avoid an external request. The original checkout supplies models and the
reference vocals. Run only after checking the host's available memory and
memory pressure as described in the research brief.

```bash
original=/home/uditaswal/docker/tubeforge/Youtube_Video_Producer
whisper=/home/uditaswal/.cache/huggingface/hub/models--Systran--faster-whisper-medium
nice -n 10 "$original/.venv-benchmark/bin/python" \
  scripts/voice_research/screen.py \
  --script /home/uditaswal/tmp/v2/script.json \
  --references "$original/data/reference-reels" \
  --candidates voice-lab/candidates \
  --whisper-model "$whisper/snapshots/$(cat "$whisper/refs/main")" \
  --output voice-lab/screen.json
```
