"""Generate controlled local Shantanu narration candidates and exact line timings."""
from __future__ import annotations

import argparse
import json
import resource
import time
from pathlib import Path

import numpy as np
import soundfile as sf

from tubeforge.media.mastering import ffmpeg_filter, master_two_pass, polish_voice, resample_soxr
from tubeforge.media.hindi_pronunciation import PROFILE
from tubeforge.media.voice import kokoro_tts
from tubeforge.rendering import loudness

RATE = 24_000
BASE_GAPS = (0.80, 0.40, 0.40, 0.45, 0.35, 0.55, 0.50, 0.0)
REVEAL_HOLDS = (0.12, 0, 0.10, 0, 0, 0.18, 0, 0)
LISTENING_LUFS = -14.8


def load_kokoro():
    return (
        Path("models/kokoro-v1.0.int8.onnx"),
        Path("models/voices-v1.0.bin"),
    )


def baseline():
    speak = kokoro_tts(*load_kokoro(), speed=0.97, lang="hi")
    return lambda line: speak(line, "hm_omega")


def hindi():
    speak = kokoro_tts(*load_kokoro(), speed=0.97, lang="hi", hindi_pronunciation=True)
    return lambda line: speak(line, "hm_omega")


def goonj():
    import torch
    from kokoro import KModel
    from misaki.espeak import EspeakG2P

    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    cache = Path(".cache/goonj")
    config = json.loads((cache / "config.json").read_text())
    model = KModel(
        repo_id="hexgrad/Kokoro-82M",
        config=config,
        model=str(cache / "kokoro_hindi_final.pth"),
    ).to("cpu").eval()
    pack = torch.load(cache / "voices/hi_atul.pt", map_location="cpu", weights_only=True)
    g2p = EspeakG2P(language="hi")

    def speak(line):
        phonemes, _ = g2p(line)
        if not 0 < len(phonemes) <= len(pack):
            raise ValueError(f"Unexpected Goonj phoneme count: {len(phonemes)}")
        with torch.inference_mode():
            audio = model(phonemes, pack[len(phonemes) - 1], speed=1.0)
        return audio.cpu().numpy(), RATE

    return speak


def piper():
    import tempfile
    import wave

    from piper import PiperVoice

    model = PiperVoice.load(str(Path.home()/"tmp"/"piper/hi_IN-rohan-medium.onnx"))

    def speak(line):
        with tempfile.TemporaryFile() as target:
            with wave.open(target, "wb") as writer:
                model.synthesize_wav(line, writer)
            target.seek(0)
            return sf.read(target, dtype="float32")

    return speak


def polish(samples, line_number):
    """Use the shared voice chain, then add very quiet reflections and slight variation."""
    pitch = (1.007, 0.997, 1.004, 0.994)[line_number % 4]
    tempo = (1.008, 0.995, 1.004, 0.990)[line_number % 4]
    shifted_rate = round(RATE * pitch)
    processed = polish_voice(samples, RATE)
    return ffmpeg_filter(
        processed,
        RATE,
        f"deesser=i=0.18:m=0.45:f=0.55,asetrate={shifted_rate},"
        f"aresample={RATE}:resampler=soxr,atempo={tempo * RATE / shifted_rate:.6f},"
        "aecho=1:1:24|44|68:0.023|0.013|0.007",
    )


def match_loudness(master, measurement):
    """Match audition gain after the shared master once, with a measured peak ceiling."""
    gain = LISTENING_LUFS - float(measurement["input_i"])
    if abs(gain) < 0.05:
        return measurement
    if float(measurement["input_tp"]) + gain > -1.5:
        raise ValueError(f"Cannot match {master} to {LISTENING_LUFS} LUFS within the peak ceiling")
    signal, rate = sf.read(master, dtype="float32")
    pending = master.with_suffix(".matched.wav")
    try:
        sf.write(pending, signal * 10 ** (gain / 20), rate, subtype="PCM_24")
        checked = loudness.analyze(pending, ffmpeg="ffmpeg", deadline=time.monotonic() + 30, cancelled=None, poll_seconds=0.1)
        if abs(float(checked["input_i"]) - LISTENING_LUFS) > 0.10 or float(checked["input_tp"]) > -1.5:
            raise ValueError(f"Audition loudness verification failed for {master}: {checked}")
        pending.replace(master)
    finally:
        pending.unlink(missing_ok=True)
    return checked


def build(candidate, lines, root):
    destination = root / candidate
    destination.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    if candidate == "ko-polished":
        input_root = root / "kokoro"
        speak = None
    else:
        speak = {"kokoro": baseline, "ko-hindi": hindi, "piper-rohan": piper, "goonj": goonj}[candidate]()
    setup_s = time.monotonic() - started
    pieces, timings = [], []
    frames = 0
    inference_s = 0.0
    for index, (line, gap) in enumerate(zip(lines, BASE_GAPS, strict=True)):
        filename = f"{index + 1:02d}.wav"
        started = time.monotonic()
        if speak is None:
            base, rate = sf.read(input_root / filename, dtype="float32")
            samples = polish(base, index)
            gap += REVEAL_HOLDS[index]
        else:
            samples, rate = speak(line)
        inference_s += time.monotonic() - started
        samples = resample_soxr(samples, rate, RATE)
        if samples.size == 0 or not np.isfinite(samples).all():
            raise ValueError(f"Invalid {candidate} output on line {index + 1}")
        sf.write(destination / filename, samples, RATE, subtype="FLOAT")
        timings.append({"file": filename, "start_s": frames / RATE, "duration_s": len(samples) / RATE, "gap_s": gap})
        silence = np.zeros(round(gap * RATE), dtype=np.float32)
        pieces.extend((samples, silence))
        frames += len(samples) + len(silence)
    raw, master = destination / "raw.wav", destination / "full.wav"
    sf.write(raw, np.concatenate(pieces), RATE, subtype="FLOAT")
    report = master_two_pass(raw, master, rate=RATE)
    measurement = match_loudness(master, report["mastered_measurement"])
    duration = sf.info(master).duration
    summary = {
        "candidate": candidate,
        "lines": timings,
        "sample_rate": RATE,
        "voice_profile": PROFILE if candidate == "ko-hindi" else None,
        "duration_s": duration,
        "setup_s": setup_s,
        "inference_s": inference_s,
        "rtf": inference_s / sum(line["duration_s"] for line in timings),
        "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "measurement": measurement,
    }
    (destination / "manifest.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", choices=("kokoro", "ko-hindi", "piper-rohan", "ko-polished", "goonj"))
    parser.add_argument("--script", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("voice-lab/candidates"))
    args = parser.parse_args()
    lines = json.loads(args.script.read_text())["lines"]
    build(args.candidate, lines, args.output)


if __name__ == "__main__":
    main()
