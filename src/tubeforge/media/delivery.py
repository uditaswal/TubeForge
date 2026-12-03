"""The reel delivery preset: tight line timing, a drone bed, and a closing beat of silence then a deep boom.

Derived from measurements of a reference Hindi story reel (``docs/reference-audio-analysis.md``): 3.18 words per second including its pauses (the
pauses themselves cannot be measured, a continuous bed fills them), a continuous low drone under the voice, and an ending where the music stops, a true-silence beat of about 0.8 s
follows, and one full-scale deep hit (95 % of its energy under 200 Hz, centred near 120 Hz, held about 0.7 s then dropped) rings out.

Everything here is synthesized from first principles, so no recording and no licence is involved. It is **off by default** (Settings:
``kahani.reel_delivery``) until the operator has listened to it; the writer-side style lives in ``yt-script/kahani-v1.md``.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

STANDARD_LINE_GAP_S = 0.30
STANDARD_SCENE_GAP_S = 0.55
STANDARD_HINDI_SPEED = 1.08


@dataclass(frozen=True)
class Delivery:
    name: str
    line_gap_s: float
    scene_gap_s: float
    bed_below_voice_db: float | None   # None: the mix chain's default (20 dB under the voice)
    drone: bool                         # synthesized drone bed instead of the chord-and-pluck bed
    closing_boom: bool
    voice_speed: float = STANDARD_HINDI_SPEED   # Kokoro Hindi speed (1.2 costs no measurable clarity in Hindi, unlike English: docs/reference-audio-analysis.md)
    max_pause_s: float | None = None    # cap on a silence inside a spoken line (the voice pauses at every comma and danda)
    closing_silence_s: float = 0.6      # true silence after the bed's fade, before the boom
    bed_fade_s: float = 0.6             # the bed fades to nothing over the last part of the voice tail
    beat_cues: bool = False             # licensed hit/whoosh/chime cues placed on the plan's beats (Kahani), quiet and ducked under the voice
    emphasis: bool = False              # a small pitch and level lift on the question word and key words (media.emphasis), timing untouched

    @property
    def tail_extra_s(self) -> float:
        """Seconds the closing adds after the voice array (silence then boom)."""
        return self.closing_silence_s + BOOM_SECONDS if self.closing_boom else 0.0


STANDARD = Delivery("standard", STANDARD_LINE_GAP_S, STANDARD_SCENE_GAP_S, None, False, False)
REEL = Delivery("reel", 0.10, 0.25, 16.0, True, True, voice_speed=1.2, max_pause_s=0.18, beat_cues=True, emphasis=True)


def named(name: str | None) -> Delivery:
    """The delivery a video asked for ('reel' or 'standard'); ``None`` follows the operator's default on /settings."""
    if name == "reel":
        return REEL
    if name == "standard":
        return STANDARD
    return current()


def current() -> Delivery:
    """The delivery the operator chose on /settings (read when a Short is produced)."""
    from tubeforge.core import runtime_settings

    return REEL if runtime_settings.shared().value("kahani.reel_delivery", True) else STANDARD


# ───────────────────────────── drone bed ─────────────────────────────
# D-centred, as measured: a sub drone on D2 (73 Hz) with its octave and a fifth (A2), and a few slow pad notes (Bb3, D4, E4).
_DRONE = ((36.71, 0.45), (73.42, 1.00), (110.0, 0.55), (146.83, 0.35))
_PAD = ((233.08, 0.16, 0.071), (293.66, 0.20, 0.093), (329.63, 0.13, 0.057), (466.16, 0.07, 0.11))


def drone_bed(count: int, rate: int) -> np.ndarray:
    """A deterministic low drone with a slowly breathing pad, ``count`` samples at ``rate``, peak about 0.12 (like the other beds)."""
    t = np.arange(count, dtype=np.float64) / rate
    signal = np.zeros(count)
    for index, (freq, weight) in enumerate(_DRONE):
        for detune, share in ((0.0, 0.6), (0.23 + 0.05 * index, 0.4)):          # two slightly detuned voices: a slow chorus, not a pure tone
            tone = np.sin(2 * np.pi * (freq + detune) * t) + 0.35 * np.sin(2 * np.pi * (freq + detune) * 2 * t)
            signal += weight * share * tone
    for freq, weight, lfo in _PAD:
        swell = 0.55 + 0.45 * np.sin(2 * np.pi * lfo * t + freq)                  # each pad note breathes at its own slow rate
        signal += weight * swell * (np.sin(2 * np.pi * freq * t) + 0.3 * np.sin(2 * np.pi * freq * 3 * t))
    fade = min(count, int(1.0 * rate))
    signal[:fade] *= np.linspace(0, 1, fade)
    signal *= 0.12 / max(float(np.max(np.abs(signal))), 1e-9)
    return signal.astype(np.float32)


# ───────────────────────────── closing boom ─────────────────────────────
BOOM_SECONDS = 1.0


def boom(rate: int) -> np.ndarray:
    """One deep hit: a body that sweeps 180 -> 88 Hz with its octave, a 55 Hz sub, a soft low-passed click; held about 0.7 s, then a quick fade. Peak 0.95."""
    n = int(BOOM_SECONDS * rate)
    t = np.arange(n, dtype=np.float64) / rate
    freq = 88 + 92 * np.exp(-t / 0.10)                                                   # 180 -> 88 Hz: the reference centres near 121-141 Hz
    body = np.sin(2 * np.pi * np.cumsum(freq) / rate) + 0.4 * np.sin(4 * np.pi * np.cumsum(freq) / rate)
    sub = 0.30 * np.sin(2 * np.pi * 55.0 * t)
    noise = np.random.default_rng(1857).standard_normal(n)
    click = np.convolve(noise, np.ones(48) / 48, mode="same") * np.exp(-t / 0.015)   # moving average = low-pass, a thud not a snap
    signal = body + sub + 0.6 * click
    envelope = np.exp(-t / 0.9)
    envelope *= np.clip(t / 0.003, 0, 1)                                                # 3 ms attack: no click from a hard start
    release = int(0.3 * rate)
    envelope[n - release:] *= 0.5 * (1 + np.cos(np.linspace(0, np.pi, release)))        # fade out over the last 0.3 s
    signal *= envelope
    return (0.95 * signal / max(float(np.max(np.abs(signal))), 1e-9)).astype(np.float32)


def fade_bed_tail(bed: np.ndarray, rate: int, voice_tail_s: float, fade_s: float) -> np.ndarray:
    """Fade the bed to nothing over ``fade_s`` seconds ending where the voice array ends, so the closing silence is real silence.

    ``voice_tail_s`` is the silent tail after the last word (the fade starts no earlier than the last word).
    """
    out = bed.copy()
    n = min(len(out), int(min(fade_s, voice_tail_s) * rate))
    if n > 0:
        out[-n:] *= np.linspace(1.0, 0.0, n, dtype=np.float32)
    return out


def closing(rate: int, silence_s: float) -> np.ndarray:
    """The audio appended after the voice array: true silence, then the boom."""
    return np.concatenate([np.zeros(int(silence_s * rate), dtype=np.float32), boom(rate)])
