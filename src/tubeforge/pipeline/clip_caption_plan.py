"""Turn saved words into bounded caption phrases on the output timeline, and an accepted receipt into display lines.

Pure functions, no I/O and no model access. The application owns the original words and every time; a receipt (see
``domain/clip_captions.bind_caption_output``) only supplies display text for phrases that this module cut.
"""
from __future__ import annotations

import re
from typing import Any, Sequence

from tubeforge.domain.clip_captions import CaptionPhrase, ClipCaptionRequest

MAX_PHRASES, MAX_CHARS, MAX_PHRASE_SECONDS, MAX_PHRASE_WORDS, PAUSE_MS = 120, 12_000, 5.0, 10, 600   # small source phrases keep translated lines short
SENTENCE_END = re.compile(r"[.!?؟۔।…]+[\"')\]]*$")


def phrases_from_words(words: Sequence[dict[str, Any]], ranges_us: Sequence[tuple[int, int]]) -> list[CaptionPhrase]:
    """Phrases of the saved words (source-time milliseconds) inside the edit ranges, timed on the output timeline (µs)."""
    selected: list[tuple[str, int, int, int]] = []  # text, output start µs, output end µs, range index
    offset = 0
    for number, (start_us, end_us) in enumerate(ranges_us):
        for word in words:
            text = str(word.get("text", "")).strip()
            if not text:
                continue
            start, end = round(float(word["start"]) * 1000), round(float(word["end"]) * 1000)
            if start < start_us or end > end_us or end <= start:
                continue  # a word cut by the range boundary is not shown
            selected.append((text, offset + start - start_us, offset + end - start_us, number))
        offset += end_us - start_us
    phrases: list[CaptionPhrase] = []
    current: list[tuple[str, int, int, int]] = []

    def flush() -> None:
        if current:
            phrases.append(CaptionPhrase(id=f"p{len(phrases) + 1:03d}", text=" ".join(w[0] for w in current), start_us=current[0][1], end_us=current[-1][2]))
            current.clear()
    for index, item in enumerate(selected):
        current.append(item)
        following = selected[index + 1] if index + 1 < len(selected) else None
        long_pause = following is not None and (following[1] - item[2] > PAUSE_MS * 1000 or following[3] != item[3])  # a cut starts a new phrase
        too_long = len(current) >= MAX_PHRASE_WORDS or (item[2] - current[0][1]) / 1e6 >= MAX_PHRASE_SECONDS
        if following is None or long_pause or too_long or SENTENCE_END.search(item[0]):
            flush()
    if not phrases:
        raise ValueError("the saved words do not cover this edit, so there is nothing to caption")
    if len(phrases) > MAX_PHRASES or sum(len(p.text) for p in phrases) > MAX_CHARS:
        raise ValueError(f"this edit has too many phrases to adapt at once (limit {MAX_PHRASES} phrases / {MAX_CHARS} characters); shorten the clip")
    return phrases


def caption_request(video_sha256: str, source_language: str, mode: str, phrases: Sequence[CaptionPhrase]) -> ClipCaptionRequest:
    return ClipCaptionRequest(video_sha256=video_sha256, source_language=source_language, mode=mode, phrases=tuple(phrases))


MAX_DISPLAY_CHARS = 140       # about three wrapped lines at the caption size; longer text is refused, never squeezed
MAX_DISPLAY_WORDS = 24


class UnreadableCaption(ValueError):
    """An adapted line that cannot be shown readably inside its phrase interval."""


def display_words(receipt: dict[str, Any]) -> list[dict[str, Any]]:
    """Renderer words (seconds, output timeline) for an accepted receipt.

    Every word of a line carries that phrase's own interval, so the line appears and disappears with the original phrase;
    nothing is split into timed pieces and no per-word or per-chunk timing is invented. The renderer wraps the line inside
    the interval. A line that would not be readable there (too long for roughly three lines, or too many words) is refused
    with a clear message instead of being compressed.
    """
    words: list[dict[str, Any]] = []
    for line in receipt["lines"]:
        text = " ".join(str(line["display_text"]).split())
        tokens = text.split()
        if not tokens:
            continue
        seconds = (line["end_us"] - line["start_us"]) / 1e6
        if len(text) > MAX_DISPLAY_CHARS or len(tokens) > MAX_DISPLAY_WORDS or len(text) / max(seconds, 0.1) > 28:
            raise UnreadableCaption(f"The adapted caption for {line['id']} is too long to read in {seconds:.1f} s ({len(text)} characters); shorten the clip range or use the original words.")
        start, end = line["start_us"] / 1e6, line["end_us"] / 1e6
        words.extend({"text": token, "start": round(start, 3), "end": round(end, 3),
                      "caption_line_id": line["id"]} for token in tokens)
    return words
