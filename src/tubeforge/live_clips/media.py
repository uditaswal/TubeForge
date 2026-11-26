"""ffmpeg and ffprobe helpers for the recorder: segment recording, segment-list reading, exact assembly."""
from __future__ import annotations

import csv
import json
import subprocess
from pathlib import Path

from tubeforge.live_clips.sources import StreamHandle


def record_command(ffmpeg: str, handle: StreamHandle, directory: Path, *, segment_seconds: int, start_number: int, run: int) -> list[str]:
    """Copy (or encode, for synthetic sources) the stream into short MPEG-TS segments, listing each one as it completes."""
    return [ffmpeg, "-hide_banner", "-loglevel", "warning", *handle.input_args, *handle.map_args, *handle.codec_args,
            "-f", "segment", "-segment_time", str(segment_seconds), "-segment_format", "mpegts", "-segment_start_number", str(start_number),
            "-segment_list", str(directory / f"list-{run:03d}.csv"), "-segment_list_type", "csv", "-reset_timestamps", "1",
            str(directory / "seg-%06d.ts")]


def read_segment_list(path: Path) -> list[tuple[str, float, float]]:
    """(filename, start, end) for every segment ffmpeg has finished, in order; a half-written last line is ignored."""
    rows: list[tuple[str, float, float]] = []
    try:
        for line in csv.reader(path.read_text(encoding="utf-8").splitlines()):
            if len(line) >= 3:
                try:
                    rows.append((line[0], float(line[1]), float(line[2])))
                except ValueError:
                    continue
    except OSError:
        return []
    return rows


def probe(path: Path, ffprobe: str = "ffprobe") -> dict:
    try:
        done = subprocess.run([ffprobe, "-v", "error", "-show_entries", "format=duration:stream=codec_type,duration", "-of", "json", str(path)],
                              capture_output=True, text=True, timeout=60, check=False)
        data = json.loads(done.stdout or "{}") if done.returncode == 0 else {}
    except (OSError, ValueError, subprocess.SubprocessError):
        data = {}
    kinds = {item.get("codec_type") for item in data.get("streams", [])}
    try:
        duration = float((data.get("format") or {}).get("duration"))
    except (TypeError, ValueError):
        duration = 0.0
    return {"video": "video" in kinds, "audio": "audio" in kinds, "duration": duration}


def assemble_command(ffmpeg: str, list_file: Path, output: Path, *, skip: float, duration: float) -> list[str]:
    """Join the covering segments and cut exactly the selected interval (frame accurate: it is re-encoded)."""
    return [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-f", "concat", "-safe", "0", "-i", str(list_file),
            "-ss", f"{max(skip, 0):.3f}", "-t", f"{duration:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", "-f", "mp4", str(output)]
