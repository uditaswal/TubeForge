"""Devanagari caption track: 3-4 word chunks, key words gold, active word scaled, safe-zone placement.

Port of ``reels/rani-lakshmibai/src/Captions.tsx`` (chunking rules and timing windows are identical; the unit tests replay the
reel's own ``timeline.json`` through the original TypeScript algorithm and compare). Rules that must never change:
- No ``letter-spacing`` anywhere: it splits Devanagari conjuncts and matras ("झाँ सी").
- Trailing ``, । — -`` are stripped from the displayed word; ``! ?`` stay.
- The caption block is centred at y = 1380 of a 1080x1920 frame, at most 940 px wide (clear of the platform buttons).
"""
from __future__ import annotations

import html
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

GOLD = "#FFC93C"
FONT_FAMILY = "NotoDev"
FONT_DIR = Path(__file__).parent / "fonts"
FONT_FILES = {400: "NotoSansDevanagari-Regular.ttf", 700: "NotoSansDevanagari-Bold.ttf"}
BLOCK_CENTRE_Y = 1380
BLOCK_MAX_WIDTH = 940
FONT_SIZE = 96
ACTIVE_SCALE = 1.07

MAX_WORDS = 4
MAX_CHARS = 22
MAX_GAP_S = 0.45
LEAD_S = 0.04
TAIL_S = 0.28
BRIDGE_S = 0.30

_ENDS_PUNCT = re.compile(r"[,।!?—-]$")
_TRAILING = re.compile(r"[,।—-]+$")


@dataclass(frozen=True)
class CaptionWord:
    word: str
    start: float
    end: float
    hl: bool = False
    scene: int = 0

    @property
    def shown(self) -> str:
        return unicodedata.normalize("NFC", _TRAILING.sub("", self.word))


@dataclass(frozen=True)
class Chunk:
    words: tuple[CaptionWord, ...]

    @property
    def start(self) -> float:
        return self.words[0].start

    @property
    def end(self) -> float:
        return self.words[-1].end


def words_from_timeline(timeline: dict) -> list[CaptionWord]:
    return [CaptionWord(w["word"], float(w["start"]), float(w["end"]), bool(w.get("hl")), int(w.get("scene", 0))) for w in timeline["words"]]


def build_chunks(words: list[CaptionWord]) -> list[Chunk]:
    """Break on scene change, on a gap above 0.45 s, at 4 words, at punctuation after at least 2 words, or at 22 characters."""
    out: list[Chunk] = []
    current: list[CaptionWord] = []

    def flush() -> None:
        if current:
            out.append(Chunk(tuple(current)))
            current.clear()

    for word in words:
        if current and (word.scene != current[-1].scene or word.start - current[-1].end > MAX_GAP_S):
            flush()
        current.append(word)
        chars = len(" ".join(w.word for w in current))
        if len(current) >= MAX_WORDS or (_ENDS_PUNCT.search(word.word) and len(current) >= 2) or chars >= MAX_CHARS:
            flush()
    flush()
    return out


def windows(chunks: list[Chunk]) -> list[tuple[float, float]]:
    """Show-from / hide-at per chunk: it stays until just before the next chunk when they nearly touch, else 0.28 s past its end."""
    result: list[tuple[float, float]] = []
    for i, chunk in enumerate(chunks):
        nxt = chunks[i + 1] if i + 1 < len(chunks) else None
        stop = nxt.start - LEAD_S if nxt is not None and nxt.start - chunk.end < BRIDGE_S else chunk.end + TAIL_S
        result.append((chunk.start - LEAD_S, stop))
    return result


def chunk_at(chunks: list[Chunk], t: float) -> int | None:
    for i, (start, stop) in enumerate(windows(chunks)):
        if start <= t < stop:
            return i
    return None


def font_face_css(font_url_prefix: str = "fonts/") -> str:
    return "\n".join(
        f"@font-face{{font-family:'{FONT_FAMILY}';font-weight:{weight};src:url('{font_url_prefix}{name}') format('truetype');}}"
        for weight, name in FONT_FILES.items()
    )


CAPTION_CSS = f"""
.kcap{{position:absolute;left:70px;right:70px;top:{BLOCK_CENTRE_Y - 150}px;height:300px;display:flex;align-items:center;
  justify-content:center;pointer-events:none;opacity:0}}
.kcap-inner{{display:flex;flex-wrap:wrap;justify-content:center;align-items:center;gap:0 26px;max-width:{BLOCK_MAX_WIDTH}px}}
.kcap-w{{font-family:'{FONT_FAMILY}',sans-serif;font-weight:700;font-size:{FONT_SIZE}px;line-height:1.42;color:#fff;display:inline-block;
  text-shadow:0 5px 0 rgba(0,0,0,.85),0 8px 18px rgba(0,0,0,.9)}}
.kcap-w.hl{{color:{GOLD};text-shadow:0 0 26px rgba(255,170,30,.65),0 5px 0 rgba(60,30,0,.9),0 8px 18px rgba(0,0,0,.9)}}
""".strip()


def caption_track_html(chunks: list[Chunk]) -> str:
    """Static markup for the caption track. Each chunk is ``.kcap`` with ``data-start``/``data-duration`` (seconds, HyperFrames
    convention) and each word ``data-start``/``data-end`` so the timeline can scale the active word by ``ACTIVE_SCALE``."""
    parts: list[str] = []
    for i, (chunk, (start, stop)) in enumerate(zip(chunks, windows(chunks))):
        spans = "".join(
            f'<span class="kcap-w{" hl" if w.hl else ""}" data-start="{w.start:.3f}" data-end="{w.end:.3f}">{html.escape(w.shown)}</span>'
            for w in chunk.words
        )
        parts.append(
            f'<div class="kcap" id="kcap-{i}" data-start="{max(0.0, start):.3f}" data-duration="{stop - max(0.0, start):.3f}">'
            f'<div class="kcap-inner">{spans}</div></div>'
        )
    return "\n".join(parts)
