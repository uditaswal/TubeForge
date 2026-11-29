"""Signal analysis of one track with numpy only (no librosa): what the ear would notice first, as numbers.

This is *analysis*, not listening: tempo, key/mode, loudness arc, brightness, busyness and fades are measured; instruments and
characters are NOT guessed from the sound (the file name and the operator's notes carry those).
"""
from __future__ import annotations

import subprocess
from dataclasses import asdict, dataclass

import numpy as np

RATE = 22_050
N_FFT = 2048
HOP = 512
FLUX_FLOOR = 0.04
NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
# Krumhansl-Kessler key profiles (tonic first)
MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


@dataclass(frozen=True)
class Features:
    duration: float
    loudness_db: float          # mean level, dBFS RMS
    dynamic_range_db: float     # 95th - 10th percentile of one-second levels
    arc: str                    # steady | builds | fades | swells
    fade_in: bool
    fade_out: bool
    tempo_bpm: float            # 0 when the track has no steady pulse
    tempo_confidence: float     # 0..1
    onsets_per_second: float
    centroid_hz: float
    brightness: str             # dark | warm | bright
    low_ratio: float            # share of energy under 250 Hz
    high_ratio: float           # share of energy over 4 kHz
    flatness: float             # 0 tonal .. 1 noisy
    key: str                    # e.g. "D minor"
    mode: str                   # major | minor
    key_strength: float         # correlation with the best key profile
    texture: str                # pulse | ambient | sparse
    flux_ratio: float = 0.0     # relative spectral movement (diagnostic)

    def as_dict(self) -> dict:
        return {k: (round(v, 3) if isinstance(v, float) else v) for k, v in asdict(self).items()}


def decode(path, *, rate: int = RATE, ffmpeg: str = "ffmpeg") -> np.ndarray:
    """Mono float32 samples at ``rate``."""
    done = subprocess.run([ffmpeg, "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(rate), "-f", "f32le", "-"], capture_output=True, timeout=900, check=True)
    return np.frombuffer(done.stdout, dtype=np.float32)


def _levels(samples: np.ndarray, rate: int) -> np.ndarray:
    n = max(1, len(samples) // rate)
    seconds = samples[: n * rate].reshape(n, rate)
    return 20 * np.log10(np.sqrt(np.mean(seconds ** 2, axis=1)) + 1e-9)


def _arc(levels: np.ndarray) -> str:
    if len(levels) < 6:
        return "steady"
    thirds = np.array_split(levels, 3)
    first, middle, last = (float(np.mean(t)) for t in thirds)
    if middle - max(first, last) > 3:
        return "swells"
    if last - first > 3:
        return "builds"
    if first - last > 3:
        return "fades"
    return "steady"


def _tempo(envelope: np.ndarray, fps: float) -> tuple[float, float]:
    env = envelope - envelope.mean()
    if len(env) < int(fps * 8) or float(env.std()) < 1e-6:
        return 0.0, 0.0
    spectrum = np.fft.rfft(env, n=2 * len(env))
    ac = np.fft.irfft(spectrum * np.conj(spectrum))[: len(env)]
    ac /= ac[0] + 1e-12
    lo, hi = int(fps * 60 / 180), int(fps * 60 / 60)
    window = ac[lo:hi]
    if not len(window):
        return 0.0, 0.0
    peak = int(np.argmax(window)) + lo
    strength = float(ac[peak])
    # prefer the beat over its double or half when both are strong
    bpm = 60 * fps / peak
    for factor in (2.0, 0.5):
        other = int(round(peak * factor))
        if lo <= other < hi and ac[other] > 0.9 * strength:
            if 70 <= 60 * fps / other <= 140 and not (70 <= bpm <= 140):
                bpm, strength = 60 * fps / other, float(ac[other])
    while bpm > 150:                      # fold double-time readings into the range a listener would tap
        bpm /= 2
    while 0 < bpm < 60:
        bpm *= 2
    return float(bpm), float(np.clip(strength * 1.6, 0.0, 1.0))


def _key(chroma: np.ndarray) -> tuple[str, str, float]:
    best = (-2.0, 0, "major")
    for tonic in range(12):
        for mode, profile in (("major", MAJOR), ("minor", MINOR)):
            corr = float(np.corrcoef(chroma, np.roll(profile, tonic))[0, 1])
            if corr > best[0]:
                best = (corr, tonic, mode)
    return f"{NOTE_NAMES[best[1]]} {best[2]}", best[2], best[0]


def analyze(samples: np.ndarray, rate: int = RATE) -> Features:
    duration = len(samples) / rate
    if duration < 1.0:
        raise ValueError("track shorter than 1 s")
    levels = _levels(samples, rate)
    window = np.hanning(N_FFT).astype(np.float32)
    freqs = np.fft.rfftfreq(N_FFT, 1 / rate)
    pitch = np.full(len(freqs), -1, dtype=int)
    band = (freqs >= 65) & (freqs <= 2000)
    pitch[band] = np.round(12 * np.log2(freqs[band] / 440.0) + 69).astype(int) % 12
    chroma = np.zeros(12)
    flux, centroid_sum, flat_sum, frames = [], 0.0, 0.0, 0
    low = high = total = 0.0
    mag_total = 0.0
    previous = None
    starts = np.arange(0, max(1, len(samples) - N_FFT), HOP)
    for block in np.array_split(starts, max(1, len(starts) // 1500)):
        if not len(block):
            continue
        index = block[:, None] + np.arange(N_FFT)[None, :]
        spec = np.abs(np.fft.rfft(samples[index] * window, axis=1)).astype(np.float32)
        mag = np.log1p(10 * spec)
        diff = np.diff(mag, axis=0, prepend=(previous if previous is not None else mag[:1]))
        flux.append(np.maximum(diff, 0).sum(axis=1))
        mag_total += float(mag.sum())
        previous = mag[-1:]
        power = spec ** 2
        row = power.sum(axis=1) + 1e-12
        centroid_sum += float(((power * freqs).sum(axis=1) / row).sum())
        flat_sum += float((np.exp(np.mean(np.log(spec + 1e-9), axis=1)) / (spec.mean(axis=1) + 1e-9)).sum())
        frames += len(block)
        low += float(power[:, freqs < 250].sum()); high += float(power[:, freqs > 4000].sum()); total += float(row.sum())
        for pc in range(12):
            chroma[pc] += float(spec[:, pitch == pc].sum())
    envelope = np.concatenate(flux)
    flux_ratio = float(envelope.sum()) / (mag_total + 1e-9)    # how much the spectrum moves frame to frame, relative to its size
    fps = rate / HOP
    kernel = np.ones(int(fps * 0.6) | 1) / (int(fps * 0.6) | 1)
    envelope = np.maximum(envelope - np.convolve(envelope, kernel, mode="same"), 0)   # a slow swell is not a beat
    bpm, confidence = _tempo(envelope, fps)
    threshold = envelope.mean() + 1.2 * envelope.std()
    peaks = int(np.sum((envelope[1:-1] > threshold) & (envelope[1:-1] >= envelope[:-2]) & (envelope[1:-1] > envelope[2:])))
    onsets = peaks / duration
    centroid = centroid_sum / max(1, frames)
    brightness = "dark" if centroid < 1200 else "warm" if centroid < 2200 else "bright"
    key, mode, strength = _key(chroma / (chroma.sum() + 1e-9))
    if flux_ratio < FLUX_FLOOR:                      # a held tone's spectrum barely moves; the autocorrelation then only finds ripple
        bpm, confidence, onsets = 0.0, 0.0, 0.0
    texture = "pulse" if confidence >= 0.35 and onsets >= 0.8 else "ambient" if onsets < 0.5 else "sparse"
    head, tail = float(levels[0]), float(levels[-1])            # the first and the last full second against the track's usual level
    body = float(np.median(levels))
    return Features(duration=duration, loudness_db=float(np.mean(levels)), dynamic_range_db=float(np.percentile(levels, 95) - np.percentile(levels, 10)),
                    arc=_arc(levels), fade_in=head < body - 12, fade_out=tail < body - 12, tempo_bpm=bpm if confidence >= 0.25 else 0.0,
                    tempo_confidence=confidence, onsets_per_second=onsets, centroid_hz=centroid, brightness=brightness,
                    low_ratio=low / (total + 1e-12), high_ratio=high / (total + 1e-12), flatness=flat_sum / max(1, frames),
                    key=key, mode=mode, key_strength=strength, texture=texture, flux_ratio=flux_ratio)
