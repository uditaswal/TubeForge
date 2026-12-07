"""Timing and ASS artwork for documentary overlays. All positions are in play-resolution pixels."""
from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field

from .schema import DocuPlan, Overlay
from .timeline import HEIGHT, WIDTH, Timeline, _ass_time

OVERLAY_FONTS = {"place": "Yatra One", "calc": "Teko", "heading": "Rozha One", "body": "Hind SemiBold"}

SAFFRON = "3AA3F2"
GOLD = "70C1E8"
CREAM = "D6ECF6"
INDIGO = "30120B"
MARGIN = 90


def _styles() -> tuple[str, ...]:
    colors = {"place": CREAM, "calc": CREAM, "heading": GOLD, "body": CREAM}
    return tuple(
        f"Style: Overlay{key.title()},{font},48,&H00{colors[key]},&H00{colors[key]},&H00{INDIGO},&H00{INDIGO},"
        f"0,0,0,0,100,100,0,0,1,0,0,7,{MARGIN},{MARGIN},{MARGIN},1"
        for key, font in OVERLAY_FONTS.items()
    )


def _escape(text: str) -> str:
    # Backslashes can become ASS line breaks or override tags; escape braces for libass.
    return " ".join(text.split()).replace("\\", "＼").replace("{", r"\{").replace("}", r"\}")


def _glyph_units(text: str) -> float:
    # approximate advance in em: Devanagari code points (matras included) average ~0.6 em, Latin ~0.55 em, wide Latin 0.9 em
    return max(0.6, sum(0.9 if char in "MW@%&" else 0.6 if not char.isascii() else 0.55 for char in text))


def _fit(text: str, size: int, width: int, *, pulse: float = 1.0) -> int:
    # Reserve room for wide glyphs and font fallback, including at the result's peak scale.
    return min(size, max(1, int(width / (_glyph_units(text) * pulse))))


def _rounded_rect(width: int, height: int) -> str:
    radius, control = 24, 13
    return (
        f"m {radius} 0 l {width-radius} 0 b {width-control} 0 {width} {control} {width} {radius} "
        f"l {width} {height-radius} b {width} {height-control} {width-control} {height} {width-radius} {height} "
        f"l {radius} {height} b {control} {height} 0 {height-control} 0 {height-radius} "
        f"l 0 {radius} b 0 {control} {control} 0 {radius} 0"
    )


def _rect(width: int, height: int) -> str:
    return f"m 0 0 l {width} 0 {width} {height} 0 {height}"


@dataclass
class _Card:
    """Events for a single card, sharing its exit fade and end time."""

    start: int
    end: int
    lines: list[tuple[int, str]] = field(default_factory=list)

    def emit(self, layer: int, style: str, start: int, tags: str, content: str, *, enter: int = 500) -> None:
        duration = (self.end - start) * 10
        fade_out = min(500, (self.end - self.start) * 10 // 3, duration // 2)
        fade_in = min(enter, duration - fade_out)
        line = (f"Dialogue: {layer},{_ass_time(start / 100)},{_ass_time(self.end / 100)},Overlay{style.title()},,0,0,0,,"
                rf"{{\q2\fad({fade_in},{fade_out}){tags}}}{content}")
        self.lines.append((start, line))

    def draw(self, start: int, pos: str, path: str, *, color: str = INDIGO, alpha: str = "26", extra: str = "",
             layer: int = 2) -> None:
        self.emit(layer, "body", start, rf"\an7{pos}\1c&H{color}&\1a&H{alpha}&{extra}\p1", path)

    def text(self, start: int, style: str, pos: str, text: str, size: int, *, align: int = 7, extra: str = "",
             enter: int = 500) -> None:
        self.emit(3, style, start, rf"\an{align}{pos}\fs{size}{extra}", _escape(text), enter=enter)


def _pos(x: int, y: int) -> str:
    return rf"\pos({x},{y})"


def _slide(x: int, y: int, dx: int = 0, dy: int = 0, *, ms: int = 500) -> str:
    return rf"\move({x+dx},{y+dy},{x},{y},0,{ms})"


def _place(card: _Card, lines: Sequence[str], width: int, height: int) -> None:
    x = MARGIN
    preferred_width = max(len(line) * size for line, size in zip(lines, [63] + [42] * (len(lines) - 1)))
    w = min(1572, width - 2 * MARGIN - 40, max(460, int(preferred_width * 0.65) + 72))
    h = 130 + (len(lines) - 1) * 46
    y = height - MARGIN - h - 80
    card.draw(card.start, _slide(x, y, dx=40), _rounded_rect(w, h))
    card.text(card.start, "place", _slide(x + 36, y + 22, dx=40), lines[0], _fit(lines[0], 63, w - 72))
    for i, line in enumerate(lines[1:]):
        card.text(card.start, "body", _slide(x + 36, y + 94 + i * 46, dx=40), line, _fit(line, 42, w - 72))
    card.draw(card.start, _slide(x + 36, y + 84, dx=40), _rect(166, 2), color=GOLD, alpha="00",
              extra=r"\fscx1\t(0,500,\fscx100)", layer=3)


def _calc(card: _Card, lines: Sequence[str], width: int, height: int, last: int) -> None:
    w, h = min(1580, width - 2 * MARGIN), 152 + 64 * (len(lines) - 1)
    x, y = (width - w) // 2, (height - h) // 2
    card.draw(card.start, _pos(x, y), _rounded_rect(w, h))
    steps = max(1, len(lines) - 1)
    for i, line in enumerate(lines):
        start = card.start + (last - card.start) * i // steps
        result = i == len(lines) - 1
        extra = ""
        if result:
            pulse = min(180, (card.end - start) * 2)
            extra = rf"\1c&H{SAFFRON}&\t(0,{pulse},\fscx112\fscy112)\t({pulse},{2*pulse},\fscx100\fscy100)"
        scale = 1.12 if result else 1
        size = _fit(line, 82 if result else 55, w - 80, pulse=scale)
        half = math.ceil(size * _glyph_units(line) * scale / 2)
        center = width // 2
        left, right = center - half, center + half
        reveal = min(340, (card.end - start) * 5)
        # A left-to-right reveal keeps shaping and ligatures intact, including in Devanagari.
        extra += rf"\clip({left},{y},{left+1},{y+h})\t(0,{reveal},\clip({left},{y},{right},{y+h}))"
        card.text(start, "calc", _slide(center, y + 57 + 64 * i, dy=18, ms=340),
                  line, size, align=8, extra=extra, enter=340)


def _list(card: _Card, lines: Sequence[str], width: int, height: int, last: int) -> None:
    x = width * 9 // 20
    w, h = width - MARGIN - x, 128 + 62 * (len(lines) - 1)
    y = (height - h) // 2
    card.draw(card.start, _pos(x, y), _rounded_rect(w, h))
    card.text(card.start, "heading", _pos(x + 34, y + 25), lines[0], _fit(lines[0], 49, w - 68))
    rule_x, rule_y = x + 34, y + 87
    card.draw(card.start, _pos(rule_x, rule_y), _rect(w - 68, 2), color=GOLD, alpha="00", layer=3,
              extra=rf"\clip({rule_x},{rule_y},{rule_x+1},{rule_y+2})\t(0,500,\clip({rule_x},{rule_y},{x+w-34},{rule_y+2}))")
    steps = max(1, len(lines) - 1)
    row_size = min(_fit(line, 46, w - 90) for line in lines[1:]) if len(lines) > 1 else 44
    for i, line in enumerate(lines[1:], 1):
        start = card.start + (last - card.start) * i // steps
        row_y = y + 104 + 62 * (i - 1)
        card.draw(start, _pos(x + 34, row_y + 12), "m 0 6 l 6 0 12 6 6 12", color=GOLD, alpha="00", layer=3)
        card.text(start, "body", _pos(x + 60, row_y), line, row_size)


def _stat(card: _Card, lines: Sequence[str], width: int, height: int) -> None:
    x = width // 2
    drift = 34
    rows = len(lines) - 1
    number_height = 132 if rows <= 2 else 104
    row_height = min(54, (height // 3 - MARGIN - drift - number_height) // max(1, rows))
    y = max(MARGIN, (height // 3 + MARGIN - drift - number_height - rows * row_height) // 2)
    duration = (card.end - card.start) * 10
    card.text(card.start, "calc", _slide(x, y, dy=drift, ms=duration), lines[0],
              _fit(lines[0], number_height + 12, min(1496, width - 2 * MARGIN - 4)),
              align=8, extra=rf"\1c&H{SAFFRON}&\3c&H{INDIGO}&\bord2")
    for i, line in enumerate(lines[1:]):
        card.text(card.start, "body", _slide(x, y + number_height + row_height * i, dy=drift, ms=duration),
                  line, _fit(line, row_height - 2, min(1496, width - 2 * MARGIN - 4)),
                  align=8, extra=rf"\3c&H{INDIGO}&\bord2")


def build(plan: DocuPlan, timeline: Timeline, voice_seconds: dict[str, float], *,
          width: int = WIDTH, height: int = HEIGHT) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Return chronologically ordered dialogue and styles, with each card limited to its scene's voice window."""
    events: list[tuple[int, str]] = []
    for scene in plan.scenes:
        if not scene.overlays:
            continue
        scene_start, seconds = timeline.scene_starts[scene.id], voice_seconds[scene.id]
        cursor = math.ceil(scene_start * 100 - 1e-8)
        scene_end = math.floor((scene_start + seconds) * 100 + 1e-8)
        for index, overlay in enumerate(scene.overlays):
            remaining = len(scene.overlays) - index
            if cursor >= scene_end:
                break
            # Leave room for the other cards and honor the requested start whenever the window allows it.
            minimum = max(1, min(80, (scene_end - cursor) // remaining))
            limit = scene_end - (remaining - 1) * minimum
            three_quarters = math.floor((scene_start + seconds * 0.75) * 100 + 1e-8)
            requested = round((scene_start + seconds * overlay.at) * 100)
            if overlay.kind == "calc":
                # Keep a reveal interval when a late start would run into the result deadline.
                requested = min(requested, three_quarters - (len(overlay.lines) - 1))
            start = max(cursor, min(limit - minimum, requested))
            card, last = _window(overlay, start, limit, three_quarters)
            if overlay.kind == "place":
                _place(card, overlay.lines, width, height)
            elif overlay.kind == "calc":
                _calc(card, overlay.lines, width, height, last)
            elif overlay.kind == "list":
                _list(card, overlay.lines, width, height, last)
            else:
                _stat(card, overlay.lines, width, height)
            events.extend(card.lines)
            cursor = card.end
    return tuple(line for _, line in sorted(events, key=lambda event: event[0])), _styles() if events else ()


def _window(overlay: Overlay, start: int, limit: int, three_quarters: int) -> tuple[_Card, int]:
    if overlay.kind in ("place", "stat"):
        return _Card(start, min(limit, start + 550)), start
    steps = len(overlay.lines) - 1
    hold = min(limit - start, max(1, round(min(overlay.hold, (limit - start) / 100) * 100)))
    # In a short window, compress the reveals and hold so the earlier lines still get time on screen.
    if steps:
        hold = min(hold, max(1, (limit - start) * 2 // 3))
    last = limit - hold
    if overlay.kind == "calc":
        last = max(start, min(last, three_quarters)) if steps else start
    else:
        last = min(last, start + steps * 60)
    return _Card(start, last + hold), last
