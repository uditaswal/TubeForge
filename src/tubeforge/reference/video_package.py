"""Building blocks for a video's publishing package: style-ledger frames and notes, SRT captions, audio extraction.

Used by scripts/series/package_episode.py and scripts/package_video.py. The style ledger (docs/style-ledger.md + one
folder of frames per video under data/style-ledger/) lets the next video see which templates and editing styles were
already used without watching earlier videos again: YouTube does not pay for templated, repetitive content.
"""
from __future__ import annotations

import json
import subprocess
from datetime import date
from pathlib import Path

LEDGER_DOC = Path("docs/style-ledger.md")
LEDGER_DATA = Path("data/style-ledger")


def probe(video: Path, *, ffprobe: str = "ffprobe") -> dict:
    out = subprocess.run([ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:format=duration",
                          "-of", "json", str(video)], check=True, capture_output=True, text=True, timeout=60).stdout
    data = json.loads(out)
    stream = data["streams"][0]
    return {"width": int(stream["width"]), "height": int(stream["height"]), "duration": float(data["format"]["duration"])}


def frames_strip(video: Path, out: Path, *, count: int = 6, ffmpeg: str = "ffmpeg", ffprobe: str = "ffprobe") -> Path:
    """``count`` evenly spaced frames in one JPEG: a row for portrait video, a 3-wide grid for landscape."""
    info = probe(video, ffprobe=ffprobe)
    portrait = info["height"] > info["width"]
    cols = count if portrait else 3
    width = 300 if portrait else 640
    step = info["duration"] / (count + 1)
    out.parent.mkdir(parents=True, exist_ok=True)
    tiles = []
    for index in range(count):
        tile = out.with_name(f".{out.stem}-{index}.jpg")
        subprocess.run([ffmpeg, "-y", "-v", "error", "-ss", f"{step * (index + 1):.2f}", "-i", str(video), "-frames:v", "1",
                        "-vf", f"scale={width}:-2", str(tile)], check=True, timeout=120)
        tiles.append(tile)
    images_grid(tiles, out, cols=cols, width=width)
    for tile in tiles:
        tile.unlink(missing_ok=True)
    return out


def images_grid(images: list[Path], out: Path, *, cols: int = 4, width: int = 360, ffmpeg: str = "ffmpeg") -> Path:
    """Contact sheet of still images (e.g. the AI storyboard stills), each scaled to ``width`` and padded to one size."""
    images = [p for p in images if p.is_file()]
    if not images:
        raise ValueError("no images for the grid")
    out.parent.mkdir(parents=True, exist_ok=True)
    count = len(images)
    cols = min(cols, count)
    from PIL import Image
    sizes = [Image.open(p).size for p in images]
    height = max(round(h * width / w) for w, h in sizes)
    sheet = Image.new("RGB", (cols * width, -(-count // cols) * height), "black")
    for index, path in enumerate(images):
        image = Image.open(path).convert("RGB")
        image = image.resize((width, round(image.height * width / image.width)))
        sheet.paste(image, ((index % cols) * width, (index // cols) * height))
    sheet.save(out, quality=88)
    return out


def _stamp(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def srt(segments: list[tuple[float, float, str]]) -> str:
    """SRT text from (start, end, text) segments; ``|`` in text is a line break."""
    blocks = []
    for number, (start, end, text) in enumerate(segments, 1):
        blocks.append(f"{number}\n{_stamp(start)} --> {_stamp(end)}\n{text.replace('|', chr(10)).strip()}\n")
    return "\n".join(blocks)


def extract_audio(video: Path, out: Path, *, ffmpeg: str = "ffmpeg") -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([ffmpeg, "-y", "-v", "error", "-i", str(video), "-vn", "-c:a", "libmp3lame", "-b:a", "192k", str(out)], check=True, timeout=1800)
    return out


def style_notes(title: str, *, template: str, recipe: str, traits: list[str], palette: str, audio: str, avoid_next: list[str],
                frames: str, made: str | None = None) -> str:
    lines = [f"# Style notes: {title}", "", f"- Made: {made or date.today().isoformat()}", f"- Template / pipeline: {template}",
             f"- Recipe: {recipe}", f"- Look: {palette}", f"- Sound: {audio}", f"- Frames: {frames}", "", "## Editing style (what a viewer sees)"]
    lines += [f"- {t}" for t in traits]
    lines += ["", "## Do differently next time (avoid repetition)"] + [f"- {t}" for t in avoid_next]
    return "\n".join(lines) + "\n"


def ledger_row(slug: str, title: str, template: str, signature: str, frames: str, made: str | None = None) -> str:
    return f"| {made or date.today().isoformat()} | {slug} | {title} | {template} | {signature} | `{frames}` |"


def add_to_ledger(row: str, slug: str, *, doc: Path = LEDGER_DOC) -> bool:
    """Append (or replace) the row for ``slug`` in docs/style-ledger.md. Returns True when the file changed."""
    text = doc.read_text(encoding="utf-8") if doc.is_file() else ""
    lines = text.splitlines()
    marker = f"| {slug} |"
    kept = [line for line in lines if marker not in line]
    if row in lines:
        return False
    doc.write_text("\n".join(kept + [row]) + "\n", encoding="utf-8")
    return True


FONT_BOLD = "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf"


def thumbnail(image: Path, out: Path, line1: str, line2: str = "", *, accent: str = "#ffd34d", size=(1280, 720),
              font: str = FONT_BOLD) -> Path:
    """A YouTube thumbnail from one artwork: cover-cropped, darkened on the text side, a big two-line headline.
    Works for Devanagari (needs Pillow with raqm) and Latin text."""
    from PIL import Image, ImageDraw, ImageFont, ImageFilter
    W, H = size
    art = Image.open(image).convert("RGB")
    scale = max(W / art.width, H / art.height)
    art = art.resize((round(art.width * scale), round(art.height * scale)), Image.LANCZOS)
    left = (art.width - W) // 2
    art = art.crop((left, (art.height - H) // 2, left + W, (art.height - H) // 2 + H))
    shade = Image.new("L", (W, H))
    for x in range(W):  # dark on the left 60%, clear on the right
        value = int(215 * max(0.0, 1 - x / (W * 0.62)))
        shade.paste(value, (x, 0, x + 1, H))
    art = Image.composite(Image.new("RGB", (W, H), "black"), art, shade)
    draw = ImageDraw.Draw(art)

    def fit(text: str, start: int, width: int) -> ImageFont.FreeTypeFont:
        px = start
        while px > 28:
            face = ImageFont.truetype(font, px, layout_engine=ImageFont.Layout.RAQM)
            if draw.textlength(text, font=face) <= width:
                return face
            px -= 4
        return ImageFont.truetype(font, px, layout_engine=ImageFont.Layout.RAQM)

    top = fit(line1, 150, int(W * 0.6))
    box = draw.textbbox((0, 0), line1, font=top)
    y = H // 2 - (box[3] - box[1]) - 10 if line2 else (H - (box[3] - box[1])) // 2
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(glow).text((58, y), line1, font=top, fill=(0, 0, 0, 255))
    art.paste(glow.filter(ImageFilter.GaussianBlur(8)), (0, 0), glow.filter(ImageFilter.GaussianBlur(8)))
    draw.text((54, y), line1, font=top, fill=accent, stroke_width=3, stroke_fill="black")
    if line2:
        second = fit(line2, 70, int(W * 0.58))
        draw.text((58, y + (box[3] - box[1]) + 46), line2, font=second, fill="white", stroke_width=3, stroke_fill="black")
    out.parent.mkdir(parents=True, exist_ok=True)
    art.save(out, quality=92)
    return out
