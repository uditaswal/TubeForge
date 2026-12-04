"""Plan dramatic audio cues on the aligned narration timeline."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from typing import Literal

import numpy as np

BeatCueKind = Literal["impact", "riser", "bgm_duck", "silence_beat"]
CueKind = Literal["stinger", "impact", "riser", "bgm_duck", "silence_beat"]
BRAND_STINGER_CONFIG_KEY = "penguin_club_studio_stinger_path"


@dataclass(frozen=True)
class TimedBeat:
    """Scene-plan beat projected onto the absolute audio timeline in seconds."""

    time_s: float
    tags: tuple[str, ...] = ()
    kind: BeatCueKind = "impact"
    intensity: float = 1.0


@dataclass(frozen=True)
class DramaticCue:
    time_s: float
    kind: CueKind
    intensity: float

    def __post_init__(self) -> None:
        if not isfinite(self.time_s) or self.time_s < 0:
            raise ValueError("cue time must be finite and nonnegative")
        if not 0 <= self.intensity <= 1:
            raise ValueError("cue intensity must be between 0 and 1")


def derive_cues(beats: Iterable[TimedBeat], *, include_brand_stinger: bool = False) -> list[DramaticCue]:
    """Emit a cue and bed duck per dramatic beat, sorted by time and kind.

    A silence beat supplies its own bed attenuation. At a shared timestamp,
    retain the strongest cue of each kind.
    """
    cues: dict[tuple[float, CueKind], DramaticCue] = {}
    for beat in beats:
        if "dramatic" not in beat.tags:
            continue
        kinds: list[CueKind] = [beat.kind]
        if beat.kind in ("impact", "riser"):
            kinds.append("bgm_duck")
        if include_brand_stinger:
            kinds.append("stinger")
        for kind in kinds:
            cue = DramaticCue(beat.time_s, kind, beat.intensity)
            if cue.intensity == 0:
                continue
            key = (cue.time_s, cue.kind)
            if key not in cues or cue.intensity > cues[key].intensity:
                cues[key] = cue
    return [cues[key] for key in sorted(cues)]


def ducking_envelope(cues: Iterable[DramaticCue], sample_count: int, rate: int) -> np.ndarray:
    """Return per-sample linear gain for the placed music bed.

    Start the attack 80 ms before the cue and reach the target at the cue.
    Hold for 120 ms, then release over 300 ms. Overlaps take the minimum
    gain. A full-intensity silence beat mutes the bed during the hold.
    """
    if sample_count < 0 or rate <= 0:
        raise ValueError("sample count must be nonnegative and rate must be positive")
    gain = np.ones(sample_count, dtype=np.float32)
    for cue in cues:
        if cue.kind not in ("bgm_duck", "silence_beat") or cue.intensity == 0:
            continue
        if cue.time_s >= sample_count / rate:
            continue
        start_s = cue.time_s - 0.08
        hold_end_s = cue.time_s + 0.12
        end_s = hold_end_s + 0.30
        start = max(0, int(start_s * rate))
        end = min(sample_count, int(end_s * rate) + 1)
        target = 1 - cue.intensity if cue.kind == "silence_beat" else 10 ** (-8 * cue.intensity / 20)
        times = np.arange(start, end) / rate
        curve = np.interp(times, (start_s, cue.time_s, hold_end_s, end_s), (1, target, target, 1))
        np.minimum(gain[start:end], curve, out=gain[start:end])
    return gain


def resolve_brand_stinger(config: Mapping[str, str | Path | None]) -> Path | None:
    """Return the configured Penguin Club Studio file if present."""
    configured = config.get(BRAND_STINGER_CONFIG_KEY)
    if not configured:
        return None
    path = Path(configured)
    return path if path.is_file() else None
