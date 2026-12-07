"""Pure timing and filter maths: scene audio durations -> shots, Ken Burns filters, ASS captions. No I/O, no ffmpeg calls."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace

from .schema import DocuPlan, GAP_SECONDS

WIDTH, HEIGHT, FPS = 1920, 1080, 25
LEAD_S = 0.6
TAIL_S = 1.2
FADE_S = 0.25
ZOOM = 0.14          # a zoom or pan moves across 14% of the frame over the shot
SAFE_ZOOM = 0.07


@dataclass(frozen=True)
class Shot:
    index: int
    scene: str
    chapter: int
    image: str
    start: float
    duration: float
    motion: str
    first_in_chapter: bool = False
    zoom: float = ZOOM


@dataclass(frozen=True)
class Timeline:
    shots: tuple[Shot, ...]
    scene_starts: dict[str, float]
    duration: float


def build(plan: DocuPlan, voice_seconds: dict[str, float]) -> Timeline:
    """Lay scenes end to end using the measured voice length of each; a scene's images split its time evenly."""
    cursor = LEAD_S
    shots: list[Shot] = []
    starts: dict[str, float] = {}
    zoom = plan.zoom if plan.zoom is not None else ZOOM
    for chapter_number, chapter in enumerate(plan.chapters):
        for scene_number, scene in enumerate(chapter.scenes):
            length = voice_seconds[scene.id]
            starts[scene.id] = cursor
            each = length / len(scene.images)
            for position, image in enumerate(scene.images):
                motion = scene.motion if position % 2 == 0 else _flip(scene.motion)
                shots.append(Shot(len(shots), scene.id, chapter_number, image, round(cursor + position * each, 3), round(each, 3),
                                  motion, first_in_chapter=scene_number == 0 and position == 0, zoom=zoom))
            cursor += length + GAP_SECONDS
    # the last gap would be silence on a still frame: stretch the last shot over it instead
    if shots:
        last = shots[-1]
        stretched = round(cursor - GAP_SECONDS + TAIL_S - last.start, 3)
        shots[-1] = replace(last, duration=stretched)
        cursor = cursor - GAP_SECONDS + TAIL_S
    # shots must tile the timeline: each one runs until the next begins, so the gaps between scenes are covered
    tiled = []
    for current, following in zip(shots, shots[1:] + [None]):
        end = following.start if following else current.start + current.duration
        tiled.append(replace(current, duration=round(end - current.start, 3)))
    if tiled:   # the lead-in belongs to the first shot
        first = tiled[0]
        tiled[0] = replace(first, start=0.0, duration=round(first.duration + first.start, 3))
    return Timeline(tuple(tiled), starts, round(cursor, 3))


def _flip(motion: str) -> str:
    return {"zoom_in": "zoom_out", "zoom_out": "zoom_in", "pan_left": "pan_right", "pan_right": "pan_left",
            "pan_up": "pan_down", "pan_down": "pan_up"}.get(motion, motion)


def kenburns_filter(motion: str, duration: float, *, width: int = WIDTH, height: int = HEIGHT, fps: int = FPS,
                    zoom: float = ZOOM) -> str:
    """ffmpeg filter chain turning one still into ``duration`` seconds of slow movement, ending with fades at both edges."""
    frames = max(2, round(duration * fps))
    n = f"(on/{frames - 1})"
    if motion == "zoom_in":
        z, x, y = f"1+{zoom}*{n}", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    elif motion == "zoom_out":
        z, x, y = f"1+{zoom}*(1-{n})", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    elif motion in ("pan_left", "pan_right", "pan_up", "pan_down"):
        z = f"{1 + zoom}"
        along = n if motion in ("pan_right", "pan_down") else f"(1-{n})"
        if motion in ("pan_left", "pan_right"):
            x, y = f"(iw-iw/zoom)*{along}", "ih/2-(ih/zoom/2)"
        else:
            x, y = "iw/2-(iw/zoom/2)", f"(ih-ih/zoom)*{along}"
    else:   # hold
        z, x, y = "1", "0", "0"
    fade = min(FADE_S, duration / 4)
    return (f"scale={width * 2}:{height * 2}:force_original_aspect_ratio=increase,crop={width * 2}:{height * 2},"
            f"zoompan=z='{z}':x='{x}':y='{y}':d={frames}:s={width}x{height}:fps={fps},"
            f"fade=t=in:st=0:d={fade:.3f},fade=t=out:st={max(0.0, duration - fade):.3f}:d={fade:.3f},format=yuv420p")


# ---- captions (ASS) -------------------------------------------------------------------------------------------------

def _ass_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    cs = round(seconds * 100)
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def _escape(text: str) -> str:
    return text.replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ")


def chunk_words(words: list[tuple[str, float, float]], *, max_words: int = 7, max_seconds: float = 3.2) -> list[tuple[str, float, float]]:
    """Group timed words into caption lines: cut at sentence ends, at a long pause, or at the word/time limit."""
    chunks: list[tuple[str, float, float]] = []
    current: list[tuple[str, float, float]] = []

    def flush() -> None:
        if current:
            chunks.append((" ".join(w for w, _, _ in current), current[0][1], current[-1][2]))
            current.clear()

    for word, start, end in words:
        if current and (len(current) >= max_words or end - current[0][1] > max_seconds or start - current[-1][2] > 0.45):
            flush()
        current.append((word, start, end))
        if word.rstrip()[-1:] in ".!?":
            flush()
    flush()
    return chunks


def ass_document(chunks: list[tuple[str, float, float]], chapter_cards: list[tuple[str, float]], *, width: int = WIDTH,
                 height: int = HEIGHT, font: str = "DejaVu Sans",
                 overlay_lines: Iterable[str] = (), overlay_styles: Iterable[str] = ()) -> str:
    """Bottom captions plus a title card at each chapter start. Plain text, so the subtitles filter needs no browser."""
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Caption,{font},54,&H00FFFFFF,&H000000FF,&H00101010,&H80000000,-1,0,0,0,100,100,0,0,1,4,1,2,160,160,70,1
Style: Chapter,{font},86,&H00FFFFFF,&H000000FF,&H00101010,&H80000000,-1,0,0,0,100,100,2,0,1,5,2,5,200,200,60,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [f"Dialogue: 1,{_ass_time(start)},{_ass_time(start + 3.4)},Chapter,,0,0,0,,{{\\fad(400,500)}}{_escape(title)}"
             for title, start in chapter_cards]
    lines += [f"Dialogue: 0,{_ass_time(start)},{_ass_time(end + 0.12)},Caption,,0,0,0,,{_escape(text)}" for text, start, end in chunks]
    styles = list(overlay_styles)
    if styles:
        head = head.replace("WrapStyle: 0", "WrapStyle: 2").replace("\n\n[Events]", "\n" + "\n".join(styles) + "\n\n[Events]")
        # Preserve wrapping for the existing caption and chapter styles.
        lines = [line.replace(",0,0,0,,", r",0,0,0,,{\q0}", 1) for line in lines]
    lines.extend(overlay_lines)
    return head + "\n".join(lines) + "\n"
