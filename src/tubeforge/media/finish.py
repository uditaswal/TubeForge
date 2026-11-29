"""Final steps every narrated Short shares: mux the silent picture with the master, check the encoded loudness, grab a thumbnail."""
from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path

from tubeforge.media.mastering import QA_LUFS, QA_TRUE_PEAK
from tubeforge.rendering import loudness


def _checked(command: list[str], *, seconds: float, cancelled: Callable[[], bool]) -> None:
    from tubeforge.rendering.shorts.encode import checked
    checked(command, deadline=time.monotonic() + seconds, cancelled=cancelled)


def mux(silent: Path, audio: Path, final: Path, *, ffmpeg: str = "ffmpeg", cancelled: Callable[[], bool] = lambda: False,
        bitrate: str = "192k", seconds: float = 120) -> Path:
    """Copy the picture, encode the master to AAC, web-optimised. Raises ``FileNotFoundError`` if nothing was written."""
    _checked([ffmpeg, "-y", "-v", "error", "-i", str(silent), "-i", str(audio), "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
              "-c:a", "aac", "-b:a", bitrate, "-shortest", "-movflags", "+faststart", str(final)], seconds=seconds, cancelled=cancelled)
    if not final.is_file():
        raise FileNotFoundError("muxing produced no final video")
    return final


def encoded_loudness(final: Path, *, ffmpeg: str = "ffmpeg", cancelled: Callable[[], bool] = lambda: False) -> dict[str, float]:
    return loudness.analyze(final, ffmpeg=ffmpeg, deadline=time.monotonic() + 120, cancelled=cancelled, poll_seconds=0.1)


def within_shorts_gate(measured: dict[str, float]) -> bool:
    """The delivery contract: integrated loudness inside QA_LUFS and true peak at or under QA_TRUE_PEAK."""
    return QA_LUFS[0] <= float(measured["input_i"]) <= QA_LUFS[1] and float(measured["input_tp"]) <= QA_TRUE_PEAK


def thumbnail(final: Path, target: Path, *, at_seconds: float = 1.0, ffmpeg: str = "ffmpeg",
              cancelled: Callable[[], bool] = lambda: False) -> Path:
    _checked([ffmpeg, "-y", "-v", "error", "-ss", f"{at_seconds}", "-i", str(final), "-frames:v", "1", "-q:v", "3", str(target)],
             seconds=120, cancelled=cancelled)
    if not target.is_file():
        raise FileNotFoundError("could not make the thumbnail")
    return target
