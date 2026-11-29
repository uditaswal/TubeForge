"""Source-frame preview and local camera proposals for the gameplay layout (read-only, no model calls).

The only gateway between the dashboard and ``tubeforge.clips.media.gameplay_*``. Everything is lazy: importing this
module loads neither OpenCV nor the face model. Nothing here writes to a job, selects a moment or renders a revision.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any, Sequence


def source_cache(artifact_root: Path) -> Path:
    """Where the engine keeps downloaded source videos (see orchestrator: artifact_root.parent/cache/clips-source)."""
    return Path(artifact_root).parent / "cache" / "clips-source"


def _has_video(path: Path) -> bool:
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(path)],
                             capture_output=True, text=True, timeout=30, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return out.strip().startswith("video")


def retained_source(artifact_root: Path, video_id: str) -> Path | None:
    """The retained full source video of this clip's source, or None (audio-only analysis keeps no frames)."""
    if not video_id or "/" in video_id or video_id.startswith("."):
        return None
    folders = [source_cache(artifact_root) / video_id, *sorted(Path(artifact_root).glob(f"*/clip-work/temp/youtube-cache/{video_id}"))]
    for folder in folders:
        manifest = folder / "manifest.json"
        try:
            name = str(json.loads(manifest.read_text(encoding="utf-8")).get("full") or "")
        except (OSError, ValueError):
            continue
        media = folder / name
        if name and media.is_file() and media.stat().st_size > 0 and _has_video(media):
            return media
    return None


def source_frame(path: Path, seconds: float, *, width: int = 960) -> tuple[bytes, tuple[int, int]]:
    """One JPEG of the source at ``seconds`` (scaled to ``width``) and the source's real size."""
    probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(path)],
                           capture_output=True, text=True, timeout=30, check=True).stdout.strip().split(",")
    size = (int(probe[0]), int(probe[1]))
    frame = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, seconds):.3f}", "-i", str(path), "-frames:v", "1", "-vf", f"scale={width}:-2", "-f", "image2pipe", "-vcodec", "mjpeg", "-q:v", "3", "-"],
                           capture_output=True, timeout=90, check=True).stdout
    if not frame:
        raise ValueError("no frame could be read at that time")
    return frame, size


def detect_camera(path: Path, ranges: Sequence[tuple[float, float]]) -> dict[str, Any]:
    from tubeforge.clips.media.gameplay_camera import detect_camera_in_file
    return detect_camera_in_file(Path(path), list(ranges))
