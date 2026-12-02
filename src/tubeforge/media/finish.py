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


# --- Title thumbnail (Kahani and any other illustrated Short): the picture's own best frame under a large headline ---------------

TITLE_MAX_CHARS = 80
TITLE_GOLD = (255, 214, 64)


def _wrap_title(title: str, width: int, draw, load) -> tuple[list[str], int]:
    """The largest headline size (<= 3 lines inside ``width``), greedy by measured pixel width so Devanagari conjuncts are never split."""
    words = title.split()
    lines: list[str] = []
    for pixels in (132, 116, 100, 88, 76, 64):
        face = load(pixels)
        lines, line = [], ""
        for word in words:
            trial = f"{line} {word}".strip()
            if line and draw.textlength(trial, font=face) > width:
                lines.append(line)
                line = word
            else:
                line = trial
        lines.append(line)
        if len(lines) <= 3:
            return lines, pixels
    return lines[:3], 64


def compose_title_thumbnail(frame, title: str, *, size: tuple[int, int] = (1080, 1920), accent: tuple[int, int, int] = TITLE_GOLD):
    """A 9:16 thumbnail: the frame fills the canvas, the top is shaded for legibility, the title is centred in up to three lines
    with the middle (or last) line in the accent colour. Returns a Pillow RGB image."""
    from PIL import Image, ImageDraw, ImageOps

    from tubeforge.media.watermark import load_font

    title = " ".join(title.split())[:TITLE_MAX_CHARS]
    if not title:
        raise ValueError("a thumbnail title is required")
    width, height = size
    canvas = ImageOps.fit(frame.convert("RGB"), size, Image.Resampling.LANCZOS)
    shade_height = round(height * 0.34)
    mask = Image.linear_gradient("L").resize((width, shade_height)).transpose(Image.Transpose.FLIP_TOP_BOTTOM).point(lambda v: int(v * 0.8))
    canvas.paste(Image.new("RGB", (width, shade_height), (10, 8, 24)), (0, 0), mask)
    # The frame comes from the finished video, so its burned-in captions sit in the lower third: a scrim hides them (and gives a calm base).
    ramp_top, ramp_bottom = round(height * 0.76), round(height * 0.795)
    ramp = Image.linear_gradient("L").resize((width, ramp_bottom - ramp_top)).point(lambda v: int(v * 0.99))
    canvas.paste(Image.new("RGB", ramp.size, (10, 8, 24)), (0, ramp_top), ramp)
    canvas.paste(Image.new("RGB", (width, height - ramp_bottom), (10, 8, 24)), (0, ramp_bottom), Image.new("L", (width, height - ramp_bottom), 252))
    draw = ImageDraw.Draw(canvas)
    lines, pixels = _wrap_title(title, width - 150, draw, lambda px: load_font("inter", 800, px, title))
    face = load_font("inter", 800, pixels, title)
    accent_index = 1 if len(lines) == 3 else len(lines) - 1
    y = round(height * 0.085) + pixels // 2
    for index, line in enumerate(lines):
        draw.text((width // 2, y), line, font=face, fill=accent if index == accent_index and len(lines) > 1 else (255, 255, 255),
                  anchor="mm", stroke_width=max(4, pixels // 14), stroke_fill=(12, 8, 22))
        y += round(pixels * 1.32)
    return canvas


def title_thumbnail(final: Path, target: Path, title: str, *, at_seconds: float = 1.0, ffmpeg: str = "ffmpeg",
                    cancelled: Callable[[], bool] = lambda: False, size: tuple[int, int] = (1080, 1920)) -> Path:
    """Grab the frame at ``at_seconds`` from ``final`` and write ``target`` (JPEG) with the title composed on it. The write is atomic."""
    from PIL import Image

    frame_file = target.with_name(f".{target.stem}-frame.png")
    pending = target.with_name(f".{target.stem}-pending.jpg")
    try:
        _checked([ffmpeg, "-y", "-v", "error", "-ss", f"{max(0.0, at_seconds):.3f}", "-i", str(final), "-frames:v", "1", str(frame_file)],
                 seconds=120, cancelled=cancelled)
        if not frame_file.is_file():
            raise FileNotFoundError("could not grab a frame for the thumbnail")
        with Image.open(frame_file) as frame:
            compose_title_thumbnail(frame, title, size=size).save(pending, "JPEG", quality=92)
        pending.replace(target)
    finally:
        frame_file.unlink(missing_ok=True)
        pending.unlink(missing_ok=True)
    return target
