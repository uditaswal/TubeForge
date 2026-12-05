"""Measure Hindi voice-lab artifacts and reference vocals without network access."""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import re
import resource
import subprocess
import time
import unicodedata
from pathlib import Path

import numpy as np

RATE = 16_000
REFERENCES = ("Dd_b2hahISJ", "DgP7lD_PwRN", "De_9x0ix85W")
IPA_VOWEL = re.compile(r"[aeiouyɑɐɒæəɚɛɜɝɞɘɤɨɪɯʊʌœøɔɵʏʉ]")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def decode(path):
    result = subprocess.run(
        ["ffmpeg", "-v", "info", "-nostdin", "-i", str(path), "-ac", "1", "-ar", str(RATE),
         "-af", "aformat=channel_layouts=mono,ebur128", "-f", "f32le", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True,
    )
    summary = result.stderr.decode(errors="replace").rsplit("Summary:", 1)[-1]
    lra = re.search(r"LRA:\s+([\d.]+) LU", summary)
    integrated = re.search(r"I:\s+(-?[\d.]+) LUFS", summary)
    return np.frombuffer(result.stdout, dtype="<f4"), {
        "lra_lu": float(lra[1]) if lra else None,
        "lufs_i": float(integrated[1]) if integrated else None,
    }


def pitch_hz(signal, threshold):
    # YIN-style fixed-window periodicity, 60–450 Hz; select the first
    # normalized difference valley below 0.2 and skip nonperiodic frames.
    low, high = RATE // 450, RATE // 60
    window, hop = RATE // 25, RATE // 50
    samples = np.lib.stride_tricks.sliding_window_view(signal, window + high)[::hop]
    lags = np.arange(1, high + 1)
    pitches = []
    for frames in np.array_split(samples, max(1, (len(samples) + 127) // 128)):
        frames = frames[np.mean(frames[:, :window] ** 2, axis=1) >= threshold]
        if not len(frames):
            continue
        center = frames - frames.mean(axis=1, keepdims=True)
        template = center[:, :window]
        cross = np.fft.irfft(
            np.fft.rfft(center, n=2048) * np.fft.rfft(template, n=2048).conj(), n=2048
        )[:, 1:high + 1]
        energy = np.pad(np.cumsum(center**2, axis=1, dtype=np.float64), ((0, 0), (1, 0)))
        diff = np.maximum(energy[:, window, None] + energy[:, window + lags] - energy[:, lags] - 2 * cross, 0)
        normalized = diff * lags / np.maximum(np.cumsum(diff, axis=1), 1e-12)
        valleys = (normalized[:, 1:-1] < normalized[:, :-2]) & (normalized[:, 1:-1] <= normalized[:, 2:])
        valleys[:, :low - 2] = False
        valleys &= normalized[:, 1:-1] < 0.2
        voiced = valleys.any(axis=1)
        pitches.extend(RATE / (np.argmax(valleys[voiced], axis=1) + 2))
    return np.asarray(pitches)


def syllable_counter():
    import espeakng_loader

    folder = Path(espeakng_loader.__file__).parent
    espeak = ctypes.CDLL(str(folder / "libespeak-ng.so"))
    espeak.espeak_Initialize.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
    espeak.espeak_SetVoiceByName.argtypes = [ctypes.c_char_p]
    espeak.espeak_TextToPhonemes.argtypes = [ctypes.POINTER(ctypes.c_void_p), ctypes.c_int, ctypes.c_int]
    espeak.espeak_TextToPhonemes.restype = ctypes.c_char_p
    if espeak.espeak_Initialize(2, 0, str(folder).encode(), 0) < 0 or espeak.espeak_SetVoiceByName(b"hi"):
        raise RuntimeError("cannot initialize bundled eSpeak NG Hindi phonemizer")

    def count(text):
        # Count phonemized vowel symbols. This includes the model's treatment
        # of schwa deletion but can count a diphthong as two vowel nuclei.
        buffer = ctypes.create_string_buffer(text.encode())
        cursor = ctypes.c_void_p(ctypes.addressof(buffer))
        total = 0
        while cursor:
            ipa = espeak.espeak_TextToPhonemes(ctypes.byref(cursor), 1, 2)
            if ipa:
                total += len(IPA_VOWEL.findall(ipa.decode()))
        return total

    return count


def prosody(path, syllables):
    signal, levels = decode(path)
    hop = RATE // 50
    power = np.mean(signal[: len(signal) // hop * hop].reshape(-1, hop) ** 2, axis=1)
    threshold = max(1e-10, float(np.quantile(power, 0.95)) / 10**3)
    below = power < threshold
    edges = np.flatnonzero(np.diff(np.r_[False, below, False])).reshape(-1, 2)
    pauses = sum(end - start for start, end in edges if end - start >= 8)
    duration = len(signal) / RATE
    speaking = duration - pauses / 50
    pitch = pitch_hz(signal, threshold) if len(signal) >= 1000 else np.array([])
    return {
        **levels,
        "sha256": sha256(path),
        "duration_s": duration,
        "pause_ratio": pauses / 50 / duration,
        "estimated_syllables": syllables,
        "estimated_syllables_per_active_s": syllables / speaking if speaking else None,
        "f0_mean_hz": float(np.mean(pitch)) if len(pitch) else None,
        "f0_std_hz": float(np.std(pitch)) if len(pitch) else None,
        "f0_p05_p95_hz": np.percentile(pitch, [5, 95]).tolist() if len(pitch) else None,
        "voiced_frames": len(pitch),
    }


def words(text):
    text = unicodedata.normalize("NFC", text).casefold()
    return "".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in text).split()


def edit_distance(expected, actual):
    previous = list(range(len(actual) + 1))
    for i, left in enumerate(expected, 1):
        current = [i]
        for j, right in enumerate(actual, 1):
            current.append(min(current[-1] + 1, previous[j] + 1, previous[j - 1] + (left != right)))
        previous = current
    return previous[-1]


def round_trip(model, path, line):
    segments, _ = model.transcribe(str(path), language="hi", vad_filter=False, beam_size=5)
    actual = " ".join(segment.text.strip() for segment in segments)
    expected_words, actual_words = words(line), words(actual)
    encoded, decoded = "".join(expected_words), "".join(actual_words)
    return {
        "expected": line,
        "hypothesis": actual,
        "sha256": sha256(path),
        "word_edits": edit_distance(expected_words, actual_words),
        "word_count": len(expected_words),
        "char_edits": edit_distance(encoded, decoded),
        "char_count": len(encoded),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--script", type=Path, required=True)
    parser.add_argument("--references", type=Path, required=True)
    parser.add_argument("--candidates", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--whisper-model", default="medium", help="Local faster-whisper model name or path")
    parser.add_argument("--prosody-only", action="store_true")
    parser.add_argument("--only", action="append", help="Limit checks to named candidate folders")
    args = parser.parse_args()
    lines = read_json(args.script)["lines"]
    if len(lines) != 8 or any(not words(line) for line in lines):
        parser.error("expected eight nonempty script lines")
    count_syllables = syllable_counter()
    began = time.monotonic()
    output = {"script_sha256": sha256(args.script), "references": {}, "candidates": {}}
    for reel in REFERENCES:
        folder = args.references / reel
        transcript = folder / "transcript.json"
        text = " ".join(segment["text"] for segment in read_json(transcript)["segments"])
        audio = folder / "stems" / "htdemucs" / reel / "vocals.wav"
        output["references"][reel] = {**prosody(audio, count_syllables(text)), "transcript_sha256": sha256(transcript)}
        print(f"reference {reel}", flush=True)
    model = None
    if not args.prosody_only:
        from faster_whisper import WhisperModel

        model = WhisperModel(args.whisper_model, device="cpu", compute_type="int8", cpu_threads=2,
                             local_files_only=True)
    if model is not None:
        output["whisper_model"] = args.whisper_model
    for folder in sorted(args.candidates.glob("*")):
        if args.only and folder.name not in args.only:
            continue
        if not folder.is_dir() or not (folder / "full.wav").is_file():
            continue
        paths = [folder / f"{i:02}.wav" for i in range(1, len(lines) + 1)]
        if not all(path.is_file() for path in paths):
            print(f"skip {folder.name}: missing line WAVs", flush=True)
            continue
        print(f"candidate {folder.name}", flush=True)
        candidate = {"prosody": prosody(folder / "full.wav", count_syllables(" ".join(lines)))}
        if model is not None:
            checks = [round_trip(model, path, line) for path, line in zip(paths, lines, strict=True)]
            candidate["lines"] = checks
            for units in ("word", "char"):
                candidate[f"{units}_error_rate"] = sum(item[f"{units}_edits"] for item in checks) / sum(
                    item[f"{units}_count"] for item in checks
                )
        output["candidates"][folder.name] = candidate
    if args.only and set(args.only) != output["candidates"].keys():
        parser.error("one or more selected candidates were missing complete artifacts")
    output["screen_wall_s"] = time.monotonic() - began
    output["screen_peak_rss_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    staging = args.output.with_suffix(".tmp")
    staging.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    staging.replace(args.output)


if __name__ == "__main__":
    main()
