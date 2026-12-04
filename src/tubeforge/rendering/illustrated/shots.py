"""Shot planner: pure and deterministic. Each scene is cut into ~target-second shots, each a different framing of its still."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

TARGET_SECONDS = 2.4
# Crop windows (x, y, s): top-left corner and side fraction, in the 9:16 frame of the still. The same fraction is used for
# width and height, so the aspect is kept; s >= 0.6 means a still is never enlarged by more than ~1.7x by the crop.
MIN_CROP = 0.6
CROPS: dict[str, tuple[float, float, float]] = {
    "wide": (0.0, 0.0, 1.0),
    "upper-center": (0.19, 0.0, 0.62),
    "left-low": (0.0, 0.38, 0.62),
    "right-high": (0.38, 0.0, 0.62),
    "detail": (0.2, 0.2, 0.7),
}
FRAMINGS = tuple(CROPS)


@dataclass(frozen=True)
class Shot:
    start: float
    dur: float
    scene_index: int
    framing: str
    scene_start: bool


def shot_plan(scene_times: Sequence[tuple[float, float]], target: float = TARGET_SECONDS) -> list[Shot]:
    """scene_times are (start, end) seconds per scene. Shots tile each scene exactly; the first shot of a scene is always the
    wide establishing frame, later shots cycle through the other framings, offset by scene index so neighbours differ."""
    if target <= 0:
        raise ValueError("target must be positive")
    others = FRAMINGS[1:]
    shots: list[Shot] = []
    for index, (start, end) in enumerate(scene_times):
        if end <= start:
            raise ValueError(f"scene {index} has no duration")
        count = max(1, round((end - start) / target))
        length = (end - start) / count
        for j in range(count):
            shot_start = start + j * length
            shot_end = end if j == count - 1 else start + (j + 1) * length
            framing = "wide" if j == 0 else others[(index + j - 1) % len(others)]
            shots.append(Shot(shot_start, shot_end - shot_start, index, framing, j == 0))
    return shots
