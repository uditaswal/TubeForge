"""Audio clarity report: measure "foggy" narration as numbers (numpy only; faster-whisper optional).

Metrics (all in dB unless noted):
- ``lufs`` / ``true_peak_db``: FFmpeg loudnorm analysis, reusing ``rendering/loudness.py``.
- ``presence_to_mud_db``: 2-5 kHz energy over 150-500 Hz energy. Higher is clearer; a muddy mix has a low or negative value.
- ``speech_to_background_db``: voice stem level over (mix minus voice) level while the voice is speaking.
- ``reverb_tail_db``: energy 100-300 ms after a phrase ends relative to the last 100 ms of the phrase. Close to 0 means a long
  room tail; a dry voice falls well below -20.
- ``clipping``: crest factor, samples above -0.5 dBFS and runs of flat-topped samples.
- ``intelligibility``: character error rate of a multilingual Whisper transcript of the mix against the script (NFC, punctuation
  and whitespace removed). Lower is better. Skipped when faster-whisper or a model is unavailable.
"""
from __future__ import annotations

import json
import math
import re
import time
import unicodedata
from pathlib import Path
from typing import Any

import numpy as np

REPORT_VERSION = "kahani-clarity-v1"
PRESENCE_BAND = (2000.0, 5000.0)
MUD_BAND = (150.0, 500.0)
FRAME_SECONDS = 0.05
CLIP_LEVEL = 10 ** (-0.5 / 20)
_NOT_TEXT = re.compile(r"[\s,.;:!?।॥…\-–—\"'“”‘’()\[\]·]+")


# ───────────────────────────── loading ─────────────────────────────
def load_mono(path: Path) -> tuple[np.ndarray, int]:
    import soundfile as sf

    data, rate = sf.read(str(path), dtype="float64", always_2d=True)
    return data.mean(axis=1), int(rate)


def _db(x: float, floor: float = 1e-12) -> float:
    return 10.0 * math.log10(max(x, floor))


# ───────────────────────────── spectrum ─────────────────────────────
def band_energy(signal: np.ndarray, rate: int, band: tuple[float, float], frame: int = 4096) -> float:
    """Mean power spectral energy inside ``band`` (averaged Hann-windowed frames, 50 % overlap)."""
    if len(signal) < frame:
        signal = np.pad(signal, (0, frame - len(signal)))
    window = np.hanning(frame)
    hop = frame // 2
    freqs = np.fft.rfftfreq(frame, 1.0 / rate)
    mask = (freqs >= band[0]) & (freqs <= band[1])
    total = np.zeros(mask.sum())
    count = 0
    for start in range(0, len(signal) - frame + 1, hop):
        spectrum = np.abs(np.fft.rfft(signal[start:start + frame] * window)) ** 2
        total += spectrum[mask]
        count += 1
    return float(total.sum() / max(count, 1))


def presence_to_mud_db(signal: np.ndarray, rate: int) -> float:
    return _db(band_energy(signal, rate, PRESENCE_BAND)) - _db(band_energy(signal, rate, MUD_BAND))


# ───────────────────────────── voice activity ─────────────────────────────
def frame_rms_db(signal: np.ndarray, rate: int, frame_seconds: float = FRAME_SECONDS) -> np.ndarray:
    n = max(1, int(rate * frame_seconds))
    frames = len(signal) // n
    if frames == 0:
        return np.array([_db(float(np.mean(signal ** 2)))])
    shaped = signal[: frames * n].reshape(frames, n)
    return 10.0 * np.log10(np.maximum(np.mean(shaped ** 2, axis=1), 1e-12))


def active_frames(voice: np.ndarray, rate: int, *, below_peak_db: float = 25.0) -> np.ndarray:
    levels = frame_rms_db(voice, rate)
    return levels > (np.percentile(levels, 95) - below_peak_db)


def phrase_ends(active: np.ndarray, *, min_gap_frames: int = 3, min_phrase_frames: int = 6) -> list[int]:
    """Frame indices where a phrase of speech ends followed by at least ``min_gap_frames`` of silence."""
    ends: list[int] = []
    run = 0
    gap = 0
    for i, flag in enumerate(active):
        if flag:
            if gap >= min_gap_frames and run >= min_phrase_frames:
                ends.append(i - gap)
            run = run + 1 if gap < min_gap_frames else 1
            gap = 0
        else:
            gap += 1
    if gap >= min_gap_frames and run >= min_phrase_frames:
        ends.append(len(active) - gap)
    return ends


def estimate_lag(voice: np.ndarray, mix: np.ndarray, rate: int, max_ms: float = 60.0) -> int:
    """Samples by which the mix lags the voice stem (positive = later), from the cross-correlation of the first 20 s."""
    span = min(len(voice), len(mix), 20 * rate)
    window = int(rate * max_ms / 1000)
    size = 1 << (2 * span - 1).bit_length()
    corr = np.fft.irfft(np.fft.rfft(mix[:span], size) * np.conj(np.fft.rfft(voice[:span], size)), size)
    corr = np.concatenate([corr[-window:], corr[: window + 1]])
    return int(np.argmax(np.abs(corr))) - window


def align_voice(voice: np.ndarray, lag: int) -> np.ndarray:
    """Shift the voice stem to line up with the mix (delay when lag > 0)."""
    if lag > 0:
        return np.concatenate([np.zeros(lag, dtype=voice.dtype), voice])
    return voice[-lag:] if lag < 0 else voice


def voice_gain_in_mix(voice: np.ndarray, mix: np.ndarray, rate: int) -> float:
    """Least-squares gain of the voice stem inside the mix, fitted while the voice speaks.

    Stems are often saved before mastering, so ``mix - voice`` is wrong unless the gains match; this makes the background
    estimate (``mix - gain * voice``) independent of the master's level.
    """
    n = min(len(voice), len(mix))
    voice, mix = voice[:n], mix[:n]
    active = np.repeat(active_frames(voice, rate), max(1, int(rate * FRAME_SECONDS)))[:n]
    if active.size < n:
        active = np.pad(active, (0, n - active.size))
    if not active.any():
        return 1.0
    v, m = voice[active], mix[active]
    return float(np.dot(v, m) / max(np.dot(v, v), 1e-12))


def background_of(voice: np.ndarray, mix: np.ndarray, rate: int) -> tuple[np.ndarray, float]:
    n = min(len(voice), len(mix))
    gain = voice_gain_in_mix(voice, mix, rate)
    return mix[:n] - gain * voice[:n], gain


def speech_to_background_db(voice: np.ndarray, mix: np.ndarray, rate: int) -> float:
    n = min(len(voice), len(mix))
    background, gain = background_of(voice, mix, rate)
    voice = voice[:n] * gain
    active = np.repeat(active_frames(voice, rate), max(1, int(rate * FRAME_SECONDS)))[:n]
    if active.size < n:
        active = np.pad(active, (0, n - active.size))
    if not active.any():
        return float("nan")
    return _db(float(np.mean(voice[active] ** 2))) - _db(float(np.mean(background[active] ** 2)))


def reverb_tail_db(signal: np.ndarray, rate: int, ends: list[int]) -> float | None:
    """Median drop from the last 100 ms of a phrase to 100-300 ms after it. Near 0 = long reverb tail; very negative = dry."""
    hop = int(rate * FRAME_SECONDS)
    drops: list[float] = []
    for frame_index in ends:
        end = frame_index * hop
        last = signal[max(0, end - int(0.1 * rate)):end]
        tail = signal[end + int(0.1 * rate):end + int(0.3 * rate)]
        if len(last) < 100 or len(tail) < int(0.15 * rate):
            continue
        drops.append(_db(float(np.mean(tail ** 2))) - _db(float(np.mean(last ** 2))))
    return float(np.median(drops)) if drops else None


# ───────────────────────────── clipping ─────────────────────────────
def thd_percent(signal: np.ndarray, rate: int, fundamental: float, harmonics: int = 5) -> float:
    """Total harmonic distortion of a probe tone, as a percentage of the fundamental amplitude."""
    window = np.hanning(len(signal))
    spectrum = np.abs(np.fft.rfft(signal * window))
    freqs = np.fft.rfftfreq(len(signal), 1.0 / rate)

    def peak(freq: float) -> float:
        idx = int(np.argmin(np.abs(freqs - freq)))
        return float(np.max(spectrum[max(0, idx - 3):idx + 4]))

    base = peak(fundamental)
    rest = math.sqrt(sum(peak(fundamental * k) ** 2 for k in range(2, harmonics + 1) if fundamental * k < rate / 2))
    return 100.0 * rest / max(base, 1e-12)


def clipping_metrics(signal: np.ndarray) -> dict[str, float]:
    peak = float(np.max(np.abs(signal))) if signal.size else 0.0
    rms = float(math.sqrt(np.mean(signal ** 2))) if signal.size else 0.0
    above = np.abs(signal) >= CLIP_LEVEL
    flat = 0
    if peak > 0:
        near_peak = np.abs(signal) >= peak * 0.999
        runs = near_peak[1:] & near_peak[:-1] & (np.sign(signal[1:]) == np.sign(signal[:-1]))
        flat = int(runs.sum())
    return {
        "peak_dbfs": round(20 * math.log10(max(peak, 1e-9)), 2),
        "crest_factor_db": round(20 * math.log10(max(peak, 1e-9) / max(rms, 1e-9)), 2),
        "samples_above_minus_0_5_dbfs": int(above.sum()),
        "flat_top_samples": flat,
    }


# ───────────────────────────── intelligibility ─────────────────────────────
def normalize_text(text: str) -> str:
    return _NOT_TEXT.sub("", unicodedata.normalize("NFC", text))


def edit_distance(a: str, b: str) -> int:
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb)))
        previous = current
    return previous[-1]


def character_error_rate(reference: str, hypothesis: str) -> float:
    ref, hyp = normalize_text(reference), normalize_text(hypothesis)
    if not ref:
        raise ValueError("reference text is empty")
    return edit_distance(ref, hyp) / len(ref)


def script_text(script: dict[str, Any]) -> str:
    """Narration of a Rani-style script.json (scenes[].lines[].text) or a kahani plan (scenes[].narration)."""
    parts: list[str] = []
    for scene in script.get("scenes", []):
        if "narration" in scene:
            parts.append(scene["narration"])
        for line in scene.get("lines", []):
            parts.append(line["text"])
    if not parts:
        raise ValueError("script has no narration text")
    return " ".join(parts)


def decode_16k_mono(path: Path, *, ffmpeg: str = "ffmpeg") -> np.ndarray:
    """Decode with FFmpeg (the PyAV decoder inside faster-whisper is version-fragile) to 16 kHz mono float32."""
    import subprocess

    result = subprocess.run([ffmpeg, "-v", "error", "-i", str(path), "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                            capture_output=True, check=False, timeout=180)
    if result.returncode or not result.stdout:
        raise RuntimeError(f"ffmpeg could not decode {path.name}: {result.stderr.decode(errors='replace')[-200:]}")
    return np.frombuffer(result.stdout, dtype=np.float32)


def transcribe(path: Path, *, model: str = "small", language: str = "hi", threads: int = 2, ffmpeg: str = "ffmpeg") -> str:
    from faster_whisper import WhisperModel

    audio = decode_16k_mono(path, ffmpeg=ffmpeg)
    engine = WhisperModel(model, device="cpu", compute_type="int8", cpu_threads=threads)
    segments, _ = engine.transcribe(audio, language=language, beam_size=1, vad_filter=False, condition_on_previous_text=False)
    return " ".join(segment.text.strip() for segment in segments)


# ───────────────────────────── report ─────────────────────────────
def loudness_metrics(path: Path, *, ffmpeg: str = "ffmpeg") -> dict[str, float]:
    from tubeforge.rendering import loudness

    measured = loudness.analyze(path, ffmpeg=ffmpeg, deadline=time.monotonic() + 180, cancelled=None, poll_seconds=0.2)
    return {"lufs": round(measured["input_i"], 2), "true_peak_db": round(measured["input_tp"], 2), "lra": round(measured["input_lra"], 2)}


def build_report(
    mix_path: Path,
    *,
    voice_path: Path | None = None,
    script_path: Path | None = None,
    transcribe_mix: bool = True,
    model: str = "small",
    language: str = "hi",
    ffmpeg: str = "ffmpeg",
    transcript: str | None = None,
) -> dict[str, Any]:
    mix, rate = load_mono(mix_path)
    report: dict[str, Any] = {
        "version": REPORT_VERSION,
        "mix": str(mix_path.name),
        "sample_rate": rate,
        "duration_s": round(len(mix) / rate, 2),
        "loudness": loudness_metrics(mix_path, ffmpeg=ffmpeg),
        "mix_presence_to_mud_db": round(presence_to_mud_db(mix, rate), 2),
        "clipping": clipping_metrics(mix),
    }
    if voice_path is not None:
        voice, voice_rate = load_mono(voice_path)
        if voice_rate != rate:
            raise ValueError(f"voice stem is {voice_rate} Hz but the mix is {rate} Hz; resample first")
        lag = estimate_lag(voice, mix, rate)
        voice = align_voice(voice, lag)
        report["stem_lag_ms"] = round(1000 * lag / rate, 2)
        background, gain = background_of(voice, mix, rate)
        ends = phrase_ends(active_frames(voice, rate))
        report["voice_gain_in_mix"] = round(gain, 3)
        report["voice_presence_to_mud_db"] = round(presence_to_mud_db(voice, rate), 2)
        report["background_presence_to_mud_db"] = round(presence_to_mud_db(background, rate), 2)
        report["speech_to_background_db"] = round(speech_to_background_db(voice, mix, rate), 2)
        tail_voice = reverb_tail_db(voice, rate, ends)
        tail_mix = reverb_tail_db(mix, rate, ends)
        report["reverb_tail_db"] = {
            "voice_stem": None if tail_voice is None else round(tail_voice, 2),
            "mix": None if tail_mix is None else round(tail_mix, 2),
            "phrases": len(ends),
        }
    if script_path is not None and (transcribe_mix or transcript is not None):
        reference = script_text(json.loads(script_path.read_text(encoding="utf-8")))
        text = transcript
        if text is None:
            started = time.monotonic()
            text = transcribe(mix_path, model=model, language=language, ffmpeg=ffmpeg)
            report["transcribe_seconds"] = round(time.monotonic() - started, 1)
        report["intelligibility"] = {
            "cer": round(character_error_rate(reference, text), 4),
            "model": model,
            "language": language,
            "reference_chars": len(normalize_text(reference)),
            "transcript": text,
        }
    return report
