#!/usr/bin/env python3
"""Measure how intelligible the shared voice path is: synthesize a test script, transcribe it with Whisper, report letter error.

    PYTHONPATH=src .venv-benchmark/bin/python scripts/speech_check.py --out ~/tmp/speech-check \
        --run raw-sentence:af_bella:1.0 --run prepared-chunked:af_bella:1.0 --run prepared-chunked:af_heart:1.0

A run is ``mode:voice:speed`` with mode ``raw-sentence`` (no preparation, one call per sentence: how Kahani and Docu used to speak),
``prepared-sentence`` (spoken form, one call per sentence) or ``prepared-chunked`` (the shared path). The score is the mean, over
sentences, of the better of two letter error rates (against the spoken form and the written form, as Whisper writes an acronym or a
year in whichever way it recognises). It is a proxy for clarity, not for pleasantness: listen to the WAVs it writes too.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402

from tubeforge.media import speech, speech_text, voice as shared_voice  # noqa: E402
from tubeforge.pipeline.pronunciation import normalize  # noqa: E402

SCRIPT = [
    "Most outages start with a cache that nobody remembered to invalidate.",
    "At 10:30 AM on a Tuesday, error 503 hit the API and the load balancer failed over to a second region.",
    "Netflix serves 1,200 requests every second through a CDN, a DNS lookup and a TLS handshake.",
    "Version 2.15.0 of Log4j shipped in 2021 and fixed the JNDI lookup hole.",
    "A queue absorbs bursts, but a bounded queue also tells the sender to slow down.",
    "Call 555-0194 if the dashboard stays red for more than twenty minutes.",
    "Why? Because state is hard. Caches lie. Always.",
    "The retry storm doubled the traffic, so the database fell over and nobody could sign in until the morning shift.",
    "Kubernetes schedules containers across nodes, and etcd stores the cluster state.",
    "Cloudflare replaced nginx with Pingora, a Rust proxy that handles over a trillion requests a day.",
    "The idempotent producer in Kafka deduplicates retries, so exactly-once delivery becomes possible.",
    "Sixth-generation processors throttle when the thermal sensors read ninety-five degrees Celsius.",
]


def edit_distance(a: str, b: str) -> int:
    previous = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        row = [i]
        for j, y in enumerate(b, 1):
            row.append(min(previous[j] + 1, row[j - 1] + 1, previous[j - 1] + (x != y)))
        previous = row
    return previous[-1]


def letters(text: str) -> str:
    return "".join(normalize(text))


def cer(reference: str, heard: str) -> float:
    reference, heard = letters(reference), letters(heard)
    return edit_distance(reference, heard) / max(len(reference), 1)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--run", action="append", required=True, help="mode:voice:speed (repeatable)")
    parser.add_argument("--kokoro-model", type=Path, default=REPO / "models/kokoro-v1.0.int8.onnx")
    parser.add_argument("--voices", type=Path, default=REPO / "models/voices-v1.0.bin")
    parser.add_argument("--whisper", type=Path, required=True, help="a faster-whisper model folder (multilingual small is fine)")
    parser.add_argument("--chunk-chars", type=int, default=400)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    from faster_whisper import WhisperModel

    whisper = WhisperModel(str(args.whisper), device="cpu", compute_type="int8", cpu_threads=2)
    rows = []
    for spec in args.run:
        mode, voice, speed = spec.split(":")
        tts = shared_voice.kokoro_tts(args.kokoro_model, args.voices, speed=float(speed), lang="en-us")
        speaker = speech.Speaker(tts, rate=24_000, resample=lambda x, a, b: x, lang="en", chunk_chars=args.chunk_chars)
        started = time.monotonic()
        errors, heard_all, seconds, pieces = [], [], 0.0, []
        # one utterance = one script sentence; chunked mode lets the shared path merge short ones inside a sentence only
        for sentence in SCRIPT:
            if mode == "raw-sentence":
                samples = speaker.say_joined(sentence, voice, prepare=False)
                spoken = sentence
            elif mode == "prepared-sentence":
                spoken = speech_text.prepare(sentence, "en")
                samples = np.concatenate([c.samples for c in speaker.say(spoken, voice, prepare=False)])
            elif mode == "prepared-chunked":
                samples = speaker.say_joined(sentence, voice, gap=0.12)
                spoken = speech_text.prepare(sentence, "en")
            else:
                raise SystemExit(f"unknown mode {mode}")
            seconds += len(samples) / 24_000
            pieces += [samples, np.zeros(int(0.5 * 24_000), np.float32)]
            audio16 = np.interp(np.linspace(0, len(samples) - 1, int(len(samples) * 16_000 / 24_000)), np.arange(len(samples)), samples).astype(np.float32)
            segments, _ = whisper.transcribe(audio16, language="en", beam_size=1, temperature=0.0, condition_on_previous_text=False, without_timestamps=True)
            heard = " ".join(s.text.strip() for s in segments)
            heard_all.append(heard)
            errors.append(min(cer(spoken, heard), cer(sentence, heard)))
        name = spec.replace(":", "_")
        sf.write(args.out / f"{name}.wav", np.concatenate(pieces), 24_000)   # listen to these too
        rows.append({"run": spec, "cer": round(float(np.mean(errors)), 4), "worst": round(float(max(errors)), 3), "audio_s": round(seconds, 1),
                     "wall_s": round(time.monotonic() - started, 1), "per_sentence": [round(e, 3) for e in errors], "heard": heard_all})
        print(f"{spec:42s} CER {rows[-1]['cer']:.4f}  worst {rows[-1]['worst']:.3f}  audio {seconds:5.1f}s", flush=True)
    (args.out / "speech-check.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
