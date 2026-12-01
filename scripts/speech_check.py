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
import re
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


def letters(text: str, lang: str = "en") -> str:
    if lang == "hi":   # Devanagari letters only: Whisper's spacing and punctuation vary and are not what we are measuring
        import unicodedata
        return "".join(re.findall(r"[\u0900-\u097f]", unicodedata.normalize("NFC", text)))
    return "".join(normalize(text))


def cer(reference: str, heard: str, lang: str = "en") -> float:
    reference, heard = letters(reference, lang), letters(heard, lang)
    return edit_distance(reference, heard) / max(len(reference), 1)


def band_shares(samples: np.ndarray, rate: int) -> dict:
    spectrum = np.abs(np.fft.rfft(samples * np.hanning(len(samples)))) ** 2
    freqs = np.fft.rfftfreq(len(samples), 1 / rate)
    total = spectrum[(freqs >= 40) & (freqs < 11_000)].sum()
    return {name: round(100 * float(spectrum[(freqs >= lo) & (freqs < hi)].sum() / total), 1)
            for name, lo, hi in (("sub", 40, 120), ("low", 120, 250), ("lowmid", 250, 500), ("mid", 500, 2000), ("presence", 2000, 6000), ("air", 6000, 11_000))}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--run", action="append", required=True, help="mode:voice:speed (repeatable)")
    parser.add_argument("--kokoro-model", type=Path, default=REPO / "models/kokoro-v1.0.int8.onnx")
    parser.add_argument("--voices", type=Path, default=REPO / "models/voices-v1.0.bin")
    parser.add_argument("--whisper", type=Path, required=True, help="a faster-whisper model folder (multilingual small is fine)")
    parser.add_argument("--chunk-chars", type=int, default=400)
    parser.add_argument("--lang", choices=("en", "hi"), default="en", help="hi: speak the narration of --plan (a Kahani plan json) with Hindi voices")
    parser.add_argument("--plan", type=Path, default=REPO / "docs/evidence/kahani/t11-plan.json")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    from faster_whisper import WhisperModel

    script = SCRIPT
    if args.lang == "hi":
        script = [scene["narration"] for scene in json.loads(args.plan.read_text(encoding="utf-8"))["scenes"]]
    whisper = WhisperModel(str(args.whisper), device="cpu", compute_type="int8", cpu_threads=2)
    rows = []
    for spec in args.run:
        mode, voice, speed = spec.split(":")
        tts = shared_voice.kokoro_tts(args.kokoro_model, args.voices, speed=float(speed), lang="hi" if args.lang == "hi" else "en-us")
        speaker = speech.Speaker(tts, rate=24_000, resample=lambda x, a, b: x, lang=args.lang, chunk_chars=args.chunk_chars)
        started = time.monotonic()
        errors, heard_all, seconds, pieces = [], [], 0.0, []
        # one utterance = one script sentence; chunked mode lets the shared path merge short ones inside a sentence only
        for sentence in script:
            if mode == "raw-sentence":
                samples = speaker.say_joined(sentence, voice, prepare=False)
                spoken = sentence
            elif mode == "prepared-sentence":
                spoken = speech_text.prepare(sentence, args.lang)
                samples = np.concatenate([c.samples for c in speaker.say(spoken, voice, prepare=False)])
            elif mode == "prepared-chunked":
                samples = speaker.say_joined(sentence, voice, gap=0.12)
                spoken = speech_text.prepare(sentence, args.lang)
            else:
                raise SystemExit(f"unknown mode {mode}")
            seconds += len(samples) / 24_000
            pieces += [samples, np.zeros(int(0.5 * 24_000), np.float32)]
            audio16 = np.interp(np.linspace(0, len(samples) - 1, int(len(samples) * 16_000 / 24_000)), np.arange(len(samples)), samples).astype(np.float32)
            segments, _ = whisper.transcribe(audio16, language=args.lang, beam_size=1, temperature=0.0, condition_on_previous_text=False, without_timestamps=True)
            heard = " ".join(s.text.strip() for s in segments)
            heard_all.append(heard)
            errors.append(min(cer(spoken, heard, args.lang), cer(sentence, heard, args.lang)))
        name = spec.replace(":", "_")
        sf.write(args.out / f"{name}.wav", np.concatenate(pieces), 24_000)   # listen to these too
        rows.append({"run": spec, "cer": round(float(np.mean(errors)), 4), "worst": round(float(max(errors)), 3), "audio_s": round(seconds, 1),
                     "wall_s": round(time.monotonic() - started, 1), "bands_percent": band_shares(np.concatenate(pieces), 24_000), "words_per_second": round(sum(len(x.split()) for x in script) / seconds, 2), "per_sentence": [round(e, 3) for e in errors], "heard": heard_all})
        b = rows[-1]["bands_percent"]
        print(f"{spec:42s} CER {rows[-1]['cer']:.4f}  worst {rows[-1]['worst']:.3f}  audio {seconds:5.1f}s  {rows[-1]['words_per_second']:.2f} w/s  bands {b['sub']}/{b['low']}/{b['lowmid']}/{b['mid']}", flush=True)
    (args.out / "speech-check.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
