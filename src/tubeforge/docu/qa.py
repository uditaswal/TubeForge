"""Checks on a finished documentary: probe facts against the contract, and a contact sheet to look at (frames, not tests, decide)."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

MIN_SECONDS, MAX_SECONDS = 570.0, 840.0
LUFS_RANGE = (-17.0, -13.0)
TRUE_PEAK_MAX = -1.0


def probe_problems(probe: dict, *, lufs: float | None = None, true_peak: float | None = None) -> list[str]:
    """Reasons a probed MP4 breaks the documentary contract (1920x1080, 25 fps, h264+aac, 9.5-14 min, loudness)."""
    problems: list[str] = []
    streams = probe.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if video is None:
        return ["no video stream"]
    if (video.get("width"), video.get("height")) != (1920, 1080):
        problems.append(f"size {video.get('width')}x{video.get('height')} is not 1920x1080")
    if video.get("codec_name") != "h264":
        problems.append(f"video codec {video.get('codec_name')} is not h264")
    num, _, den = str(video.get("r_frame_rate", "0/1")).partition("/")
    if abs(float(num) / float(den or 1) - 25.0) > 0.01:
        problems.append(f"frame rate {video.get('r_frame_rate')} is not 25")
    if audio is None:
        problems.append("no audio stream")
    elif audio.get("codec_name") != "aac":
        problems.append(f"audio codec {audio.get('codec_name')} is not aac")
    seconds = float(probe.get("format", {}).get("duration", 0.0))
    if not MIN_SECONDS <= seconds <= MAX_SECONDS:
        problems.append(f"duration {seconds:.0f}s is outside {MIN_SECONDS:.0f}-{MAX_SECONDS:.0f}s")
    if lufs is not None and not LUFS_RANGE[0] <= lufs <= LUFS_RANGE[1]:
        problems.append(f"loudness {lufs:.1f} LUFS is outside {LUFS_RANGE}")
    if true_peak is not None and true_peak > TRUE_PEAK_MAX:
        problems.append(f"true peak {true_peak:.1f} dBTP is above {TRUE_PEAK_MAX}")
    return problems


def ffprobe(path: Path, *, ffprobe_bin: str = "ffprobe") -> dict:
    done = subprocess.run([ffprobe_bin, "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(path)],
                          capture_output=True, text=True, timeout=120, check=True)
    return json.loads(done.stdout)


def contact_sheet_command(video: Path, out: Path, *, seconds: float, columns: int = 6, rows: int = 4, ffmpeg: str = "ffmpeg") -> list[str]:
    """One PNG of ``columns*rows`` evenly spaced frames; read it with the image viewer, as the project rules require."""
    count = columns * rows
    return [ffmpeg, "-y", "-v", "error", "-i", str(video), "-vf",
            f"fps={count}/{max(seconds, 1.0):.3f},scale=480:-2,tile={columns}x{rows}", "-frames:v", "1", str(out)]


def frame_at_command(video: Path, out: Path, at: float, *, ffmpeg: str = "ffmpeg") -> list[str]:
    return [ffmpeg, "-y", "-v", "error", "-ss", f"{at:.2f}", "-i", str(video), "-frames:v", "1", str(out)]
