"""A subtle channel watermark for every video pipeline: what it says, where it sits, how it is drawn.

One implementation for Story, Kahani and Docu (and the classic Story layout). It is **off by default**. When the operator turns it on
(Settings -> Watermark) the text defaults to the channel name and the operator chooses the wording, the place and the strength.

Placement is inside a conservative *safe box* so the platform's own interface does not cover it: the top bar, the title and caption block
at the bottom (about 20 %) and the action buttons down the right side (portrait). That is an assumption, not a platform specification; check one
real video on a phone. "Moving corners" puts the mark in a different corner each scene, so cropping one corner of a re-upload does not
remove it from the whole video.

Nothing here edits audio, publishes or approves anything. The mark is drawn into the picture; the render identity of a job snapshots it.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import time
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

POSITIONS = ("top-left", "top-center", "top-right", "middle-left", "middle", "middle-right", "bottom-left", "bottom-center", "bottom-right")
MOVING = "moving"
CORNER_CYCLE = ("top-left", "top-right", "bottom-right", "bottom-left")
DEFAULT_POSITION = "top-left"
# size name -> (text height as a fraction of the frame width, opacity). Subtle is the default; both stay readable on a dark or a light picture.
SIZES = {"subtle": (0.030, 0.42), "normal": (0.042, 0.70)}
MAX_TEXT = 40
HISTORY = 20
_TEXT = re.compile(r"^[^\x00-\x1f<>]+$")
FONT_DIR = Path(__file__).resolve().parents[1] / "rendering" / "shorts" / "fonts"
DEVANAGARI_FONT = Path(__file__).resolve().parents[1] / "rendering" / "kahani" / "fonts" / "NotoSansDevanagari-Bold.ttf"


class WatermarkError(ValueError):
    pass


def clean_text(value: str | None) -> str:
    """Trimmed, single line, no markup, at most 40 characters; empty stays empty."""
    text = " ".join(unicodedata.normalize("NFC", value or "").split())
    if not text:
        return ""
    if len(text) > MAX_TEXT or not _TEXT.match(text):
        raise WatermarkError(f"the watermark text must be at most {MAX_TEXT} characters on one line without angle brackets")
    return text


@dataclass(frozen=True)
class Watermark:
    """What is drawn on one video."""
    text: str
    position: str = DEFAULT_POSITION
    size: str = "subtle"

    def __post_init__(self) -> None:
        if not self.text or self.position not in (*POSITIONS, MOVING) or self.size not in SIZES:
            raise WatermarkError("invalid watermark: text, position and size are required")

    def to_data(self) -> dict:
        return {"text": self.text, "position": self.position, "size": self.size}

    @classmethod
    def from_data(cls, data: dict) -> "Watermark":
        return cls(clean_text(data.get("text")), data.get("position", DEFAULT_POSITION), data.get("size", "subtle"))


@dataclass(frozen=True)
class WatermarkConfig:
    """The operator's saved choice (Settings -> Watermark)."""
    enabled: bool = False
    text: str = ""
    position: str = DEFAULT_POSITION
    size: str = "subtle"
    updated_by: str = ""
    updated_at: str = ""
    history: tuple[dict, ...] = field(default=(), compare=False)

    def validated(self) -> "WatermarkConfig":
        text = clean_text(self.text)
        if self.position not in (*POSITIONS, MOVING):
            raise WatermarkError(f"position must be one of {', '.join((*POSITIONS, MOVING))}")
        if self.size not in SIZES:
            raise WatermarkError(f"size must be one of {', '.join(SIZES)}")
        if self.enabled and not text:
            raise WatermarkError("type the text to show, or press 'Use channel name', before turning the watermark on")
        return replace(self, text=text)


def default_config_path() -> Path:
    override = os.environ.get("TUBEFORGE_WATERMARK_CONFIG")
    if override:
        return Path(override)
    from tubeforge.core import runtime_settings

    return runtime_settings.shared().path.parent / "watermark.json"


class ConfigStore:
    """One small JSON file shared by the dashboard and the workers (the same folder as the runtime settings)."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or default_config_path()

    def load(self) -> WatermarkConfig:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            config = WatermarkConfig(bool(data.get("enabled")), data.get("text", ""), data.get("position", DEFAULT_POSITION),
                                     data.get("size", "subtle"), data.get("updated_by", ""), data.get("updated_at", ""),
                                     tuple(data.get("history", ())))
            return config.validated()
        except (OSError, ValueError, TypeError, AttributeError):
            return WatermarkConfig()   # a missing or damaged file means off, never a failed render

    def save(self, config: WatermarkConfig, actor: str) -> WatermarkConfig:
        config = config.validated()
        now = datetime.now(UTC).replace(microsecond=0).isoformat()
        entry = {"at": now, "by": actor, "enabled": config.enabled, "text": config.text, "position": config.position, "size": config.size}
        history = (entry, *self.load().history)[:HISTORY]
        saved = replace(config, updated_by=actor, updated_at=now, history=history)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"enabled": saved.enabled, "text": saved.text, "position": saved.position, "size": saved.size,
                   "updated_by": saved.updated_by, "updated_at": saved.updated_at, "history": list(saved.history)}
        fd, temporary = tempfile.mkstemp(dir=self.path.parent, prefix=".watermark-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False, indent=1)
            os.replace(temporary, self.path)
        finally:
            Path(temporary).unlink(missing_ok=True)
        return saved


def resolve(per_video_text: str | None = None, *, store: ConfigStore | None = None) -> Watermark | None:
    """The watermark for one video, or None.

    - Settings switch on: the video's own text if it has one, else the saved text; the saved position and size.
    - Switch off but the video has its own text (Studio's "channel name on the video" box): that text, with the default place and size.
    - Otherwise nothing: **off by default**.
    """
    text = clean_text(per_video_text)
    config = (store or ConfigStore()).load()
    if config.enabled:
        return Watermark(text or config.text, config.position, config.size)
    if text:
        return Watermark(text, DEFAULT_POSITION, "subtle")
    return None


def for_options(per_video_text: str | None, *, store: ConfigStore | None = None) -> tuple[str | None, dict | None]:
    """(text, style) to write into a Story job's render options when the job is set up; the job keeps this snapshot.

    Switch on: text is the video's own or the saved one, style the saved place and size. Switch off: only the video's own text, and *no style*,
    which the classic layout reads as "keep the old small name in the top margin". Nothing at all when both are empty.
    """
    text = clean_text(per_video_text)
    config = (store or ConfigStore()).load()
    if config.enabled:
        return (text or config.text), {"position": config.position, "size": config.size}
    return (text or None), None


def from_options(text: str | None, style: dict | None) -> Watermark | None:
    """The mark a renderer should draw from a job's saved options (a text without a style gets the default place and strength)."""
    text = clean_text(text)
    if not text:
        return None
    style = style or {}
    return Watermark(text, style.get("position", DEFAULT_POSITION), style.get("size", "subtle"))


# ───────────────────────────── geometry ─────────────────────────────
def safe_box(width: int, height: int) -> tuple[float, float, float, float]:
    """(left, top, right, bottom) inside which a mark is not covered by platform interface elements."""
    if height >= width:   # portrait: top bar, title and caption block, action buttons on the right
        # bottom 0.795: the Story look's caption box ends at 76.6 % of the height, so a bottom mark sits just under it
        return 0.06 * width, 0.12 * height, 0.86 * width, 0.795 * height
    return 0.04 * width, 0.06 * height, 0.96 * width, 0.92 * height


_AXES = {"top-left": ("top", "left"), "top-center": ("top", "center"), "top-right": ("top", "right"),
         "middle-left": ("middle", "left"), "middle": ("middle", "center"), "middle-right": ("middle", "right"),
         "bottom-left": ("bottom", "left"), "bottom-center": ("bottom", "center"), "bottom-right": ("bottom", "right")}


def anchor(position: str, width: int, height: int, mark_width: int, mark_height: int) -> tuple[int, int]:
    """Top-left pixel of a mark of the given size at a named position, inside the safe box (centres are centred on the frame)."""
    if position not in _AXES:
        raise WatermarkError(f"unknown position {position!r}")
    vertical, horizontal = _AXES[position]
    left, top, right, bottom = safe_box(width, height)
    x = {"left": left, "center": (width - mark_width) / 2, "right": right - mark_width}[horizontal]
    y = {"top": top, "middle": (height - mark_height) / 2, "bottom": bottom - mark_height}[vertical]
    return round(x), round(y)


def position_for_scene(mark: Watermark, scene_index: int) -> str:
    return CORNER_CYCLE[scene_index % len(CORNER_CYCLE)] if mark.position == MOVING else mark.position


# ───────────────────────────── the picture of the text ─────────────────────────────
def _font(text: str, pixels: int) -> ImageFont.FreeTypeFont:
    if any("ऀ" <= ch <= "ॿ" for ch in text) and DEVANAGARI_FONT.is_file():
        return ImageFont.truetype(str(DEVANAGARI_FONT), pixels, layout_engine=ImageFont.Layout.RAQM)
    face = ImageFont.truetype(str(FONT_DIR / "Inter-Variable.ttf"), pixels)
    face.set_variation_by_axes([min(32, max(14, pixels)), 700])
    return face


def render_mark(mark: Watermark, frame_width: int) -> Image.Image:
    """The mark as a tight RGBA image: soft white text with a faint shadow, scaled to the frame width."""
    height_fraction, opacity = SIZES[mark.size]
    pixels = max(14, round(height_fraction * frame_width))
    face = _font(mark.text, pixels)
    pad = max(3, pixels // 5)
    box = ImageDraw.Draw(Image.new("RGBA", (1, 1))).textbbox((0, 0), mark.text, font=face)
    width, height = box[2] - box[0] + 2 * pad, box[3] - box[1] + 2 * pad
    shadow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).text((pad - box[0] + 2, pad - box[1] + 2), mark.text, font=face, fill=(0, 0, 0, round(255 * opacity * 0.8)))
    shadow = shadow.filter(ImageFilter.GaussianBlur(max(1.0, pixels / 18)))
    text = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    ImageDraw.Draw(text).text((pad - box[0], pad - box[1]), mark.text, font=face, fill=(255, 255, 255, round(255 * opacity)))
    picture = Image.alpha_composite(shadow, text)
    cap = round(255 * opacity)   # the shadow stacks under the text; the strongest pixel must still be the strength the operator chose
    picture.putalpha(picture.getchannel("A").point(lambda value: min(value, cap)))
    return picture


def paste_on(image: Image.Image, mark: Watermark, scene_index: int = 0) -> None:
    """Draw the mark straight onto a frame (the classic Story layout composes in Pillow)."""
    picture = render_mark(mark, image.width)
    x, y = anchor(position_for_scene(mark, scene_index), image.width, image.height, picture.width, picture.height)
    image.paste(picture, (x, y), picture)


# ───────────────────────────── ffmpeg ─────────────────────────────
def _position_expression(values: Sequence[tuple[float, float, int]], default: int) -> str:
    """Nested if() on time: (start, end, pixels) per scene."""
    expr = str(default)
    for start, end, pixels in reversed(list(values)):
        expr = f"if(between(t,{start:.3f},{end:.3f}),{pixels},{expr})"
    return expr


def overlay_filter(mark: Watermark, frame_width: int, frame_height: int, picture_size: tuple[int, int], windows: Sequence[tuple[float, float]] = (),
                   *, source: str = "[v]", mark_input: str = "[1:v]", output: str = "[vw]") -> str:
    """The filtergraph fragment that overlays the mark: ``source`` and ``mark_input`` in, ``output`` out.

    ``windows`` are the scene time ranges (start, end) in seconds; they only matter for moving corners.
    """
    if mark.position != MOVING:
        x, y = anchor(mark.position, frame_width, frame_height, *picture_size)
        return f"{source}{mark_input}overlay={x}:{y}:format=auto{output}"
    if not windows:
        windows = ((0.0, 10 ** 6),)
    points = [anchor(position_for_scene(mark, i), frame_width, frame_height, *picture_size) for i in range(len(windows))]
    x = _position_expression([(s, e, p[0]) for (s, e), p in zip(windows, points)], points[0][0])
    y = _position_expression([(s, e, p[1]) for (s, e), p in zip(windows, points)], points[0][1])
    return f"{source}{mark_input}overlay=x='{x}':y='{y}':format=auto{output}"


def save_mark(mark: Watermark, frame_width: int, folder: Path) -> tuple[Path, tuple[int, int]]:
    picture = render_mark(mark, frame_width)
    path = folder / "watermark.png"
    picture.save(path)
    return path, picture.size


def apply(source: Path, destination: Path, mark: Watermark, *, windows: Sequence[tuple[float, float]] = (), ffmpeg: str = "ffmpeg",
          ffprobe: str = "ffprobe", cancelled: Callable[[], bool] = lambda: False, timeout: float = 900.0) -> Path:
    """Re-encode a silent video with the mark drawn in (one extra video pass; used where a renderer has no ffmpeg pass of its own)."""
    import subprocess

    from tubeforge.rendering.shorts.encode import checked
    probe = subprocess.run([ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate", "-of", "json", str(source)],
                           capture_output=True, text=True, check=True)
    stream = json.loads(probe.stdout)["streams"][0]
    width, height = int(stream["width"]), int(stream["height"])
    with tempfile.TemporaryDirectory(prefix="watermark-", dir=destination.parent) as scratch:
        png, size = save_mark(mark, width, Path(scratch))
        graph = overlay_filter(mark, width, height, size, windows, source="[0:v]", output="[v]")
        pending = Path(scratch) / "out.mp4"
        checked([ffmpeg, "-y", "-v", "error", "-i", str(source), "-i", str(png), "-filter_complex", graph, "-map", "[v]", "-an",
                 "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p", "-r", stream["r_frame_rate"],
                 "-movflags", "+faststart", str(pending)], deadline=time.monotonic() + timeout, cancelled=cancelled)
        pending.replace(destination)
    return destination


# ───────────────────────────── the dashboard preview ─────────────────────────────
def preview_png(mark: Watermark | None, width: int = 270, height: int = 480) -> bytes:
    """A mock portrait frame showing the platform-interface zones and where the mark lands (all four corners for moving)."""
    import io

    frame = Image.new("RGB", (width, height), (16, 24, 40))   # RGB base: Pillow blends translucent shapes on RGB but replaces them on RGBA
    paint = ImageDraw.Draw(frame, "RGBA")
    for y in range(height):
        shade = int(24 + 40 * y / height)
        paint.line([(0, y), (width, y)], fill=(shade // 2, shade, shade + 18))
    left, top, right, bottom = safe_box(width, height)
    zone = (255, 90, 90, 46)
    paint.rectangle((0, 0, width, top), fill=zone)                    # platform top bar
    paint.rectangle((0, bottom, width, height), fill=zone)            # title, caption, progress
    paint.rectangle((right, top, width, bottom), fill=zone)           # action buttons (portrait)
    paint.rectangle((left, top, right, bottom), outline=(120, 220, 160, 140))
    for label, y in (("platform bar", 4), ("title and caption area", bottom + 4)):
        paint.text((6, y), label, fill=(255, 190, 190, 200))
    if mark is not None:
        positions = CORNER_CYCLE if mark.position == MOVING else (mark.position,)
        picture = render_mark(mark, width)
        for position in positions:
            x, y = anchor(position, width, height, picture.width, picture.height)
            frame.paste(picture, (x, y), picture)
    out = io.BytesIO()
    frame.save(out, "PNG")
    return out.getvalue()
