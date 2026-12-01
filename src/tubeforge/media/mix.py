"""Narration over a music bed, built once from ``media.mastering`` (Kahani Shorts and Docu used to copy this chain)."""
from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from tubeforge.media import mastering

VOICE_PEAK = 0.75
# A wide-dynamics narrator (long form): compress the voice alone, not the mix, so the bed can stay well below it.
NARRATOR_COMPRESSION = "acompressor=threshold=-26dB:ratio=3.5:attack=10:release=140:makeup=6,alimiter=limit=0.9"
# Glue compression used once when a mix cannot reach the loudness gate (long, quiet narration).
GLUE_COMPRESSION = "acompressor=threshold=-24dB:ratio=3.2:attack=12:release=160:makeup=5"


@dataclass(frozen=True)
class NarrationMix:
    mix: np.ndarray          # voice + placed bed (mono ``(n,)`` or stereo ``(2, n)``)
    voice: np.ndarray        # the processed voice stem the clarity metrics compare the mix against
    bed: np.ndarray | None   # the placed bed, or None when no music
    info: dict = field(default_factory=dict)


def _peak_normalized(signal: np.ndarray, peak: float = VOICE_PEAK) -> np.ndarray:
    return (signal * (peak / max(float(np.max(np.abs(signal))), 1e-6))).astype(np.float32)


def prepare_voice(voice: np.ndarray, rate: int, *, narrator_compression: bool = False, ffmpeg: str = "ffmpeg",
                  cancelled=None) -> np.ndarray:
    """Polish the voice and normalise its peak, so compression makeup never clips the stem."""
    clean = _peak_normalized(mastering.polish_voice(voice, rate, ffmpeg=ffmpeg, cancelled=cancelled))
    if narrator_compression:
        clean = _peak_normalized(mastering.ffmpeg_filter(clean, rate, NARRATOR_COMPRESSION, ffmpeg=ffmpeg, cancelled=cancelled))
    return clean


def narration_mix(voice: np.ndarray, rate: int, bed: np.ndarray | None, *, narrator_compression: bool = False,
                  ffmpeg: str = "ffmpeg", cancelled=None, bed_below_voice_db: float | None = None) -> NarrationMix:
    """Polished voice plus a carved, ducked bed placed below it. ``bed=None`` returns the voice alone."""
    clean = prepare_voice(voice, rate, narrator_compression=narrator_compression, ffmpeg=ffmpeg, cancelled=cancelled)
    if bed is None:
        return NarrationMix(clean, clean, None, {"music": "none"})
    extra = {} if bed_below_voice_db is None else {"below_voice_db": bed_below_voice_db}
    placed, info = mastering.place_bed(bed, clean, rate, ffmpeg=ffmpeg, cancelled=cancelled, **extra)
    base = np.stack([clean, clean]) if placed.ndim == 2 else clean
    return NarrationMix((base + placed).astype(np.float32), clean, placed, info)


def master_or_glue(raw: Path, final: Path, *, ffmpeg: str = "ffmpeg", rate: int | None = None, cancelled=None) -> dict:
    """Two-pass master; if the mix cannot reach the gate, glue-compress it once and master again (recorded in the report)."""
    from tubeforge.rendering.shorts.encode import RenderCancelled

    try:
        return mastering.master_two_pass(raw, final, ffmpeg=ffmpeg, rate=rate, cancelled=cancelled)
    except RenderCancelled:
        raise
    except RuntimeError as first:
        if "cancelled" in str(first):
            raise
        leveled = raw.with_name("mix-leveled.wav")
        subprocess.run([ffmpeg, "-y", "-v", "error", "-i", str(raw), "-af", GLUE_COMPRESSION, "-c:a", "pcm_f32le", str(leveled)],
                       capture_output=True, text=True, timeout=600, check=True)
        try:
            report = mastering.master_two_pass(leveled, final, ffmpeg=ffmpeg, rate=rate, cancelled=cancelled)
        finally:
            leveled.unlink(missing_ok=True)
        return {**report, "glue_compression": GLUE_COMPRESSION, "first_attempt": str(first)}
