"""Overlay and paper-tear layers from the operator's asset pack (docs/assets-library.md, tasks T3 and T4). FFmpeg only; every library file passes the rights gate.

* ``apply_overlay``: dust or light-leak clip (black background, no alpha) laid over a picture with a *screen* blend at a low opacity, looped to the picture length.
* ``paper_tear``: the pack's PaperRip clips are black/white mattes (not green screen). The matte's luma becomes the alpha of clip B, which is revealed over clip A as the paper tears.
Both keep the picture stream's size and frame rate and drop audio from the layer.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

from tubeforge.assets import rights


class LayerError(RuntimeError):
    pass


def _run(command: list[str], timeout: float) -> None:
    done = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    if done.returncode:
        raise LayerError(done.stderr.strip()[-400:] or "ffmpeg failed")


def _gate(path: Path, library_root: Path | None) -> None:
    """Rights check by the file's folder inside the library; a file outside the library (a test fixture, a render's own clip) has no folder verdict."""
    if library_root is None:
        rights.assert_usable(str(path))
        return
    try:
        rel = Path(path).resolve().relative_to(Path(library_root).resolve()).as_posix()
    except ValueError:
        return
    rights.assert_usable(rel)


def apply_overlay(video: Path, overlay: Path, out: Path, *, opacity: float = 0.15, library_root: Path | None = None,
                  width: int, height: int, fps: int = 30, ffmpeg: str = "ffmpeg", timeout: float = 1800) -> Path:
    """Screen-blend ``overlay`` at ``opacity`` (0.05-0.35) over ``video``; the picture stays untouched where the overlay is black. Audio is copied from ``video``."""
    if not 0.05 <= opacity <= 0.35:
        raise LayerError("overlay opacity must be between 0.05 and 0.35 (a layer, never the picture)")
    _gate(overlay, library_root)
    graph = (f"[1:v]scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},fps={fps},format=gbrp[ov];"
             f"[0:v]fps={fps},format=gbrp[base];[base][ov]blend=all_mode=screen:all_opacity={opacity}:shortest=1,format=yuv420p[v]")
    _run([ffmpeg, "-y", "-v", "error", "-i", str(video), "-stream_loop", "-1", "-i", str(overlay), "-filter_complex", graph,
          "-map", "[v]", "-map", "0:a?", "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-c:a", "copy", "-shortest", str(out)], timeout)
    return out


def paper_tear(clip_a: Path, clip_b: Path, matte: Path, out: Path, *, invert: bool = False, library_root: Path | None = None,
               width: int, height: int, fps: int = 30, seconds: float = 1.5, ffmpeg: str = "ffmpeg", timeout: float = 600) -> Path:
    """A ``seconds`` long transition: ``clip_b`` appears over ``clip_a`` where the matte is white (``invert`` swaps that). Both clips must be at least ``seconds`` long."""
    _gate(matte, library_root)
    flip = ",negate" if invert else ""
    graph = (f"[0:v]scale={width}:{height},fps={fps},trim=duration={seconds},setpts=PTS-STARTPTS,format=yuv420p[a];"
             f"[1:v]scale={width}:{height},fps={fps},trim=duration={seconds},setpts=PTS-STARTPTS,format=yuva420p[b0];"
             f"[2:v]scale={width}:{height},fps={fps},trim=duration={seconds},setpts=PTS-STARTPTS,format=gray{flip}[m];"
             f"[b0][m]alphamerge[b];[a][b]overlay=format=auto,format=yuv420p[v]")
    _run([ffmpeg, "-y", "-v", "error", "-i", str(clip_a), "-i", str(clip_b), "-i", str(matte), "-filter_complex", graph,
          "-map", "[v]", "-an", "-c:v", "libx264", "-preset", "medium", "-crf", "18", str(out)], timeout)
    return out
