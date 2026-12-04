"""Silent Illustrated Cuts video: one ffmpeg filter_complex_script, hard cuts via concat, slow push per shot, phrase captions."""
from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from pathlib import Path

from tubeforge.rendering.shorts.encode import RenderCancelled, checked

from .schema import IllustratedPlan
from .shots import CROPS, Shot

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
PUSH = 0.07                      # total zoom travel inside one shot
CAPTION_LEAD, CAPTION_TAIL = 0.1, 0.15
MAX_SECONDS = 600.0


def escape_drawtext(text: str) -> str:
    """Safe inside text='...' of drawtext: apostrophes are dropped (cannot live in single quotes); backslash, colon, percent escaped."""
    text = text.replace("'", "").replace('"', "")
    return text.replace("\\", "\\\\").replace(":", "\\:").replace("%", "\\%")


def caption_events(plan: IllustratedPlan, scene_times: Sequence[tuple[float, float]]) -> list[tuple[float, float, list[str]]]:
    """(t0, t1, lines) per phrase, timed by character count across each scene; always inside the scene bounds."""
    events = []
    for scene, (start, end) in zip(plan.scenes, scene_times):
        a = start + CAPTION_LEAD
        b = end - CAPTION_TAIL
        if b - a < 0.3:
            a, b = start, end
        weights = [len(p.replace("|", "")) for p in scene.caption_lines]
        total = sum(weights)
        t = a
        for phrase, weight in zip(scene.caption_lines, weights):
            t1 = t + (b - a) * weight / total
            events.append((t, t1, phrase.split("|")))
            t = t1
    return events


def build_filter_script(plan: IllustratedPlan, shots: Sequence[Shot], scene_times: Sequence[tuple[float, float]], *,
                        width: int, height: int, fps: int, font: str = FONT) -> str:
    big_w, big_h = round(width * 1.1 / 2) * 2, round(height * 1.1 / 2) * 2
    parts = []
    for n, shot in enumerate(shots):
        cx, cy, cs = CROPS[shot.framing]
        frames = int(shot.dur * fps) + 2
        z = f"1+{PUSH}*on/{frames}" if n % 2 == 0 else f"1+{PUSH}-{PUSH}*on/{frames}"
        parts.append(
            f"[{n}:v]crop='min(iw,ih*9/16)':'min(ih,iw*16/9)',crop=iw*{cs}:ih*{cs}:iw*{cx}:ih*{cy},"
            f"scale={big_w}:{big_h}:flags=lanczos,"
            f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={width}x{height}:fps={fps},"
            f"setsar=1,trim=duration={shot.dur:.3f},setpts=PTS-STARTPTS[v{n}]")
    parts.append("".join(f"[v{n}]" for n in range(len(shots))) + f"concat=n={len(shots)}:v=1:a=0[cat]")
    size = max(8, round(60 * height / 1920))
    border = max(1, round(7 * height / 1920))
    draws = []
    for t0, t1, lines in caption_events(plan, scene_times):
        for k, line in enumerate(lines):
            y = f"h-{round((500 - k * 98) * height / 1920)}"
            draws.append(f"drawtext=fontfile={font}:text='{escape_drawtext(line)}':fontcolor=yellow:fontsize={size}:"
                         f"borderw={border}:bordercolor=black:x=(w-text_w)/2:y={y}:enable='between(t,{t0:.2f},{t1:.2f})'")
    parts.append("[cat]" + ",".join(draws or ["null"]) + "[vout]")
    return ";\n".join(parts)


def render_silent(plan: IllustratedPlan, shots: Sequence[Shot], scene_times: Sequence[tuple[float, float]],
                  image_paths: Sequence[Path], out: Path, *, width: int = 1080, height: int = 1920, fps: int = 24,
                  ffmpeg: str = "ffmpeg", cancelled: Callable[[], bool] = lambda: False, font: str = FONT,
                  nice: int = 10) -> Path:
    """Write the silent H.264 video to ``out`` (atomically). Raises RenderCancelled when ``cancelled()`` turns true."""
    if len(image_paths) != len(plan.scenes) or len(scene_times) != len(plan.scenes):
        raise ValueError("need one image and one (start, end) per scene")
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    script = out.parent / f"{out.stem}.filter.txt"
    script.write_text(build_filter_script(plan, shots, scene_times, width=width, height=height, fps=fps, font=font), encoding="utf-8")
    total = scene_times[-1][1]
    inputs: list[str] = []
    for shot in shots:
        inputs += ["-framerate", str(fps), "-loop", "1", "-t", f"{1.0 / fps + 0.001:.4f}", "-i", str(image_paths[shot.scene_index])]
    pending = out.with_name(f"{out.stem}.part{out.suffix}")
    command = ["nice", "-n", str(nice), ffmpeg, "-v", "error", "-y", *inputs, "-filter_complex_script", str(script),
               "-map", "[vout]", "-t", f"{total:.3f}", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
               "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(pending)]
    try:
        if cancelled():
            raise RenderCancelled("local render cancelled")
        checked(command, deadline=time.monotonic() + MAX_SECONDS, cancelled=cancelled)
        pending.replace(out)
    finally:
        pending.unlink(missing_ok=True)
    return out
