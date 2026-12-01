"""A subtle channel watermark for every video pipeline: what it says, where it sits, how it looks. Chosen per video in Studio.

One implementation for Story, Kahani, Docu and the classic Story layout. Nothing is drawn unless the video's request carries watermark text
(Studio -> Watermark, off by default; the text defaults to the channel name). The request also carries the look: font, colour, weight, size,
italics, strength and place (``domain/watermark_choices.py``).

Placement is inside a conservative *safe box* so the platform's own interface does not cover it: the top bar, the title and caption block
at the bottom (about 20 %) and the action buttons down the right side (portrait). That is an assumption, not a platform specification; check
one real video on a phone. "Moving corners" puts the mark in a different corner each scene, so cropping one corner of a re-upload does not
remove it from the whole video.

Fonts are bundled open-licence files (``assets/fonts/watermark/FONTS.md`` records source, licence and hash). Italics are a synthetic slant
(a shear of the letter shapes) for every font, so one family needs no second file. Nothing here edits audio, publishes or approves anything.
"""
from __future__ import annotations

import json
import re
import tempfile
import time
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from pydantic import ValidationError

from tubeforge.domain.watermark_choices import (COLORS, DEFAULT_COLOR, DEFAULT_FONT, DEFAULT_POSITION, DEFAULT_WEIGHT, FONTS, FONTS_WITH_ONE_WEIGHT,
                                                MAX_TEXT, MOVING, OPACITY_PCT, POSITIONS, SIZE_PCT, WEIGHTS, WatermarkStyle)

CORNER_CYCLE = ("top-left", "top-right", "bottom-right", "bottom-left")
ITALIC_SHEAR = 0.21   # tan of the slant, about 12 degrees
_TEXT = re.compile(r"^[^\x00-\x1f<>]+$")
_ASSETS = Path(__file__).resolve().parents[1]
FONT_DIR = _ASSETS / "assets" / "fonts" / "watermark"
SHORTS_FONT_DIR = _ASSETS / "rendering" / "shorts" / "fonts"
DEVANAGARI_FONT = FONT_DIR / "NotoSansDevanagari-Variable.ttf"

# font id -> ("variable", file) | ("static", {weight: file}) | ("fixed", file)
_FONT_FILES: dict[str, tuple] = {
    "inter": ("variable", SHORTS_FONT_DIR / "Inter-Variable.ttf"),
    "roboto": ("variable", FONT_DIR / "Roboto-Variable.ttf"),
    "open-sans": ("variable", FONT_DIR / "OpenSans-Variable.ttf"),
    "montserrat": ("variable", FONT_DIR / "Montserrat-Variable.ttf"),
    "oswald": ("variable", FONT_DIR / "Oswald-Variable.ttf"),
    "playfair-display": ("variable", FONT_DIR / "PlayfairDisplay-Variable.ttf"),
    "poppins": ("static", {300: FONT_DIR / "Poppins-Light.ttf", 400: FONT_DIR / "Poppins-Regular.ttf", 500: FONT_DIR / "Poppins-Medium.ttf",
                           700: FONT_DIR / "Poppins-Bold.ttf", 800: FONT_DIR / "Poppins-ExtraBold.ttf"}),
    "bebas-neue": ("fixed", FONT_DIR / "BebasNeue-Regular.ttf"),
    "anton": ("fixed", SHORTS_FONT_DIR / "Anton-Regular.ttf"),
}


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
    font: str = DEFAULT_FONT
    color: str = DEFAULT_COLOR
    weight: int = DEFAULT_WEIGHT
    size_pct: float = SIZE_PCT[2]
    italic: bool = False
    opacity_pct: int = OPACITY_PCT[2]

    def __post_init__(self) -> None:
        if not self.text:
            raise WatermarkError("a watermark needs text")
        try:   # one set of rules: the same validation as the request contract
            WatermarkStyle(position=self.position, font=self.font, color=self.color, weight=self.weight, size_pct=self.size_pct,
                           italic=self.italic, opacity_pct=self.opacity_pct)
        except ValidationError as error:
            raise WatermarkError(str(error.errors()[0]["msg"]).removeprefix("Value error, ")) from error

    def style(self) -> dict:
        return {"position": self.position, "font": self.font, "color": self.color, "weight": self.weight, "size_pct": self.size_pct,
                "italic": self.italic, "opacity_pct": self.opacity_pct}


_STYLE_KEYS = set(WatermarkStyle.model_fields)


def for_request(request) -> tuple[str | None, dict | None]:
    """(text, style) to write into a job's render options when the job is set up; the job keeps this snapshot.

    Nothing without text. Text without a style is the older "channel name on the video": the classic layout keeps its small top-margin name.
    """
    text = clean_text(getattr(request, "channel_watermark", None))
    if not text:
        return None, None
    style = getattr(request, "watermark_style", None)
    return text, (style.model_dump() if style is not None else None)


def from_options(text: str | None, style: dict | None) -> Watermark | None:
    """The mark a renderer should draw from a job's saved options. A text without a style gets the default look; unknown or invalid style
    keys never fail a render (they fall back to the defaults)."""
    text = clean_text(text)
    if not text:
        return None
    try:
        checked = WatermarkStyle.model_validate({k: v for k, v in (style or {}).items() if k in _STYLE_KEYS})
    except ValidationError:
        checked = WatermarkStyle()
    return Watermark(text, **checked.model_dump())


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
def _is_devanagari(text: str) -> bool:
    return any("ऀ" <= ch <= "ॿ" for ch in text)


def _variable_face(path: Path, weight: int, pixels: int, *, raqm: bool = False) -> ImageFont.FreeTypeFont:
    face = ImageFont.truetype(str(path), pixels, layout_engine=ImageFont.Layout.RAQM if raqm else ImageFont.Layout.BASIC)
    values = []
    for axis in face.get_variation_axes():
        name = (axis["name"].decode() if isinstance(axis["name"], bytes) else axis["name"]).lower()
        low, high, default = axis["minimum"], axis["maximum"], axis["default"]
        if name.startswith("weight"):
            values.append(min(max(weight, low), high))   # always set: some families (Montserrat) default to Thin
        elif name.startswith("optical"):
            values.append(min(max(pixels, low), high))
        else:
            values.append(default)
    face.set_variation_by_axes(values)
    return face


def load_font(font_id: str, weight: int, pixels: int, text: str = "") -> ImageFont.FreeTypeFont:
    """The bundled font for an id at a weight (variable axis, nearest static file, or the font's only weight). Devanagari text uses Noto Sans
    Devanagari whatever the chosen family, because the Latin families have no Devanagari letters."""
    if _is_devanagari(text) and DEVANAGARI_FONT.is_file():
        return _variable_face(DEVANAGARI_FONT, weight, pixels, raqm=True)
    kind, source = _FONT_FILES[font_id]
    if kind == "variable":
        return _variable_face(source, weight, pixels)
    if kind == "static":
        nearest = min(source, key=lambda w: abs(w - weight))
        return ImageFont.truetype(str(source[nearest]), pixels)
    return ImageFont.truetype(str(source), pixels)


def _rgb(color: str) -> tuple[int, int, int]:
    value = COLORS[color][1].lstrip("#")
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


def render_mark(mark: Watermark, frame_width: int) -> Image.Image:
    """The mark as a tight RGBA image, scaled to the frame width, with a faint contrasting shadow."""
    pixels = max(12, round(mark.size_pct / 100 * frame_width))
    face = load_font(mark.font, mark.weight, pixels, mark.text)
    pad = max(3, pixels // 5)
    box = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), mark.text, font=face)
    width, height = box[2] - box[0] + 2 * pad, box[3] - box[1] + 2 * pad
    extra = round(ITALIC_SHEAR * height) if mark.italic else 0
    mask = Image.new("L", (width + extra, height), 0)
    ImageDraw.Draw(mask).text((pad - box[0], pad - box[1]), mark.text, font=face, fill=255)
    if mark.italic:   # x_src = x + k*(y - h): the top leans right, the baseline stays put
        mask = mask.transform(mask.size, Image.AFFINE, (1, ITALIC_SHEAR, -ITALIC_SHEAR * height, 0, 1, 0), resample=Image.BICUBIC)
    cap = round(255 * mark.opacity_pct / 100)
    red, green, blue = _rgb(mark.color)
    shadow_rgb = (0, 0, 0) if (0.2126 * red + 0.7152 * green + 0.0722 * blue) > 110 else (255, 255, 255)   # contrast with the text colour
    offset = max(1, pixels // 16)
    shadow_mask = Image.new("L", mask.size, 0)
    shadow_mask.paste(mask, (offset, offset))
    shadow_mask = shadow_mask.filter(ImageFilter.GaussianBlur(max(1.0, pixels / 18))).point(lambda v: round(v * 0.8))
    picture = Image.new("RGBA", mask.size, (*shadow_rgb, 0))
    picture.putalpha(shadow_mask.point(lambda v: round(v * cap / 255)))
    text = Image.new("RGBA", mask.size, (red, green, blue, 0))
    text.putalpha(mask.point(lambda v: round(v * cap / 255)))
    picture = Image.alpha_composite(picture, text)
    picture.putalpha(picture.getchannel("A").point(lambda value: min(value, cap)))   # shadow and text stack; the strongest pixel stays the chosen strength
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


# ───────────────────────────── the dashboard previews ─────────────────────────────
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


def sample_png(mark: Watermark, width: int = 640, height: int = 150) -> bytes:
    """The mark large on a dark and a light background side by side, so the font and colour can be judged."""
    import io

    frame = Image.new("RGB", (width, height), (16, 24, 40))
    ImageDraw.Draw(frame).rectangle((width // 2, 0, width, height), fill=(232, 236, 244))
    picture = render_mark(mark, width * 2)   # drawn at twice the 1080-wide-frame ratio so it is easy to read
    scale = min(1.0, (width // 2 - 24) / picture.width)
    if scale < 1.0:
        picture = picture.resize((max(1, round(picture.width * scale)), max(1, round(picture.height * scale))), Image.LANCZOS)
    for left in (0, width // 2):
        frame.paste(picture, (left + (width // 2 - picture.width) // 2, (height - picture.height) // 2), picture)
    out = io.BytesIO()
    frame.save(out, "PNG")
    return out.getvalue()


def catalog() -> dict:
    """Everything the Studio form offers, from the one shared list."""
    return {"fonts": [{"id": key, "label": label, "one_weight": key in FONTS_WITH_ONE_WEIGHT} for key, label in FONTS.items()],
            "colors": [{"id": key, "label": label, "hex": hexcode} for key, (label, hexcode) in COLORS.items()],
            "weights": [{"value": value, "label": label} for value, label in WEIGHTS],
            "positions": [*POSITIONS, MOVING], "size_pct": {"min": SIZE_PCT[0], "max": SIZE_PCT[1], "default": SIZE_PCT[2]},
            "opacity_pct": {"min": OPACITY_PCT[0], "max": OPACITY_PCT[1], "default": OPACITY_PCT[2]}, "max_text": MAX_TEXT,
            "defaults": WatermarkStyle().model_dump()}
