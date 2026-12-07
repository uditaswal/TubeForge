"""ffmpeg rendering for stills: one small clip per shot (resumable), concat, then one final pass with captions and audio.

Chromium is not used, so a 10-minute film fits in the host's memory: each ffmpeg call handles one shot or one concat.
"""
from __future__ import annotations

import hashlib
import subprocess
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from .fx import Effect, filter_graph
from .timeline import FPS, HEIGHT, WIDTH, ZOOM, Shot, kenburns_filter

Size = tuple[int, int]

Runner = Callable[[list[str]], None]


def run_ffmpeg(command: list[str], *, timeout: float = 1800.0) -> None:
    result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg failed ({result.returncode}): {result.stderr[-600:]}")


def shot_command(image: Path, shot: Shot, out: Path, *, ffmpeg: str = "ffmpeg", threads: int = 2,
                 size: Size = (WIDTH, HEIGHT), effects: Sequence[Effect] = ()) -> list[str]:
    frames = max(2, round(shot.duration * FPS))
    base = kenburns_filter(shot.motion, shot.duration, width=size[0], height=size[1], zoom=shot.zoom)
    command = [ffmpeg, "-y", "-v", "error", "-i", str(image)]
    if effects:
        for effect in effects:
            command.extend(["-stream_loop", "-1", "-i", str(effect.path)])
        graph = filter_graph(base, effects, width=size[0], height=size[1], fps=FPS, frames=frames)
        command.extend(["-filter_complex_threads", str(threads), "-filter_complex", graph, "-map", "[outv]"])
    else:
        command.extend(["-vf", base])
    return command + ["-frames:v", str(frames), "-r", str(FPS), "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
            "-threads", str(threads), "-pix_fmt", "yuv420p", str(out)]


def render_shots(shots: tuple[Shot, ...], images: dict[str, Path], folder: Path, *, runner: Runner = run_ffmpeg,
                 ffmpeg: str = "ffmpeg", progress: Callable[[int, int], None] = lambda done, total: None,
                 cancelled: Callable[[], bool] = lambda: False, size: Size = (WIDTH, HEIGHT),
                 effects_by_scene: Mapping[str, Sequence[Effect]] | None = None) -> list[Path]:
    """Render every shot not already on disk (a restart resumes). A shot file is written under a temp name and renamed."""
    folder.mkdir(parents=True, exist_ok=True)
    clips: list[Path] = []
    for shot in shots:
        if cancelled():
            raise RuntimeError("render cancelled")
        effects = effects_by_scene.get(shot.scene, ()) if effects_by_scene else ()
        image = images[shot.image]
        identity = f"{size}|{shot.image}|{shot.motion}|{image.stat().st_mtime_ns if image.exists() else 0}"
        if shot.zoom != ZOOM and shot.motion != "hold":
            identity += f"|zoom={shot.zoom}"
        if effects:
            effect_identity = [(str(effect.path), effect.mode, effect.opacity, effect.path.stat().st_mtime_ns)
                               for effect in effects]
            identity += f"|fx={effect_identity!r}"
        stamp = hashlib.sha1(identity.encode()).hexdigest()[:8]
        target = folder / f"shot_{shot.index:04d}_{int(shot.duration * 1000)}ms_{stamp}.mp4"
        if not (target.exists() and target.stat().st_size > 2048):
            pending = target.with_suffix(".part.mp4")
            runner(shot_command(image, shot, pending, ffmpeg=ffmpeg, size=size, effects=effects))
            pending.replace(target)
        clips.append(target)
        progress(len(clips), len(shots))
    return clips


def concat(clips: list[Path], out: Path, *, runner: Runner = run_ffmpeg, ffmpeg: str = "ffmpeg") -> Path:
    listing = out.with_suffix(".txt")
    listing.write_text("".join(f"file '{clip.resolve()}'\n" for clip in clips), encoding="utf-8")
    runner([ffmpeg, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", str(out)])
    listing.unlink(missing_ok=True)
    return out


def final_command(silent: Path, audio: Path, subtitles: Path | None, out: Path, *, ffmpeg: str = "ffmpeg", fonts_dir: Path | None = None,
                  threads: int = 2, size: Size = (WIDTH, HEIGHT)) -> list[str]:
    """Encode video + audio. ``subtitles=None`` makes a caption-free film (reels): the video is then copied, not re-encoded."""
    if subtitles is None:
        return [ffmpeg, "-y", "-v", "error", "-i", str(silent), "-i", str(audio), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-shortest", "-movflags", "+faststart", str(out)]
    sub = str(subtitles).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    filter_ = f"subtitles='{sub}'"
    if fonts_dir:
        # Escape the option value before quoting it for the filtergraph parser.
        fonts = str(fonts_dir).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")
        quoted_fonts = fonts.replace("'", r"'\''")
        filter_ += f":fontsdir='{quoted_fonts}'"
    return [ffmpeg, "-y", "-v", "error", "-i", str(silent), "-i", str(audio), "-vf", filter_, "-map", "0:v", "-map", "1:a",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-threads", str(threads), "-pix_fmt", "yuv420p",
            "-r", str(FPS), "-s", f"{size[0]}x{size[1]}", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-shortest",
            "-movflags", "+faststart", str(out)]


def mux(silent: Path, audio: Path, subtitles: Path | None, out: Path, *, runner: Runner = run_ffmpeg, ffmpeg: str = "ffmpeg",
        fonts_dir: Path | None = None, size: Size = (WIDTH, HEIGHT)) -> Path:
    pending = out.with_suffix(".part.mp4")
    runner(final_command(silent, audio, subtitles, pending, ffmpeg=ffmpeg, fonts_dir=fonts_dir, size=size))
    pending.replace(out)
    return out
