"""Text preparation for the voice: clean it, say numbers and acronyms the way a person would, split it into chunks Kokoro handles well.

One implementation for every narrated pipeline (Story, Kahani, Docu). Kokoro is a phoneme model, not an SSML engine: it ignores
``<break>`` tags and ALL CAPS, reads markdown symbols and emoji aloud, and mis-says acronyms, times and codes. The rules here are
the ones that were measured to help (``rendering/shorts/spoken.py`` carries the acronym and number rules; ``docs/speech-pipeline.md``
has the evidence):

- strip SSML, markdown and emoji; turn ``--`` and ``…`` into the punctuation the voice does pause on;
- English only: acronyms spelled with letter *names* (bare "A P I" is swallowed, measured), times, phone numbers, error codes,
  years and thousands as words;
- chunks of about 100-200 tokens (default at most 400 characters) split on sentence ends, never a lone fragment: Kokoro is weak
  under 10-20 tokens and rushes past 400.

Hindi (``lang="hi"``) keeps its words exactly (Unicode NFC plus whitespace only): captions and word timing are built from the
reviewed Devanagari text, so rewriting it would break them.
"""
from __future__ import annotations

import re
import unicodedata

DEFAULT_CHUNK_CHARS = 400
MIN_CHUNK_CHARS = 60          # a chunk shorter than this is merged into its neighbour (about 12 tokens)
_SSML = re.compile(r"</?[A-Za-z][^>]{0,80}>")
_EMOJI = re.compile("[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F000-\U0001F2FF\U0000FE0F\U0000200D]")
_LINK = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_SENTENCE_END = re.compile(r"(?<=[.!?।॥])(?<!\.\.\.)\s+(?=[\"'“‘(\[]?[^\W\d_a-z]|[\"'“‘(\[]?\d)", re.UNICODE)
_CLAUSE = re.compile(r"(?<=[,;:—])\s+")
_STANDALONE_PUNCT = re.compile(r"(?<=\S)\s+([—–])(?=\s)")


def clean(text: str, lang: str = "en") -> str:
    """Remove what the voice would read aloud or ignore. Hindi keeps its words untouched (NFC and whitespace only)."""
    text = unicodedata.normalize("NFC", text)
    if lang.split("-")[0] == "hi":
        return " ".join(text.split())
    text = _SSML.sub(" ", text)
    text = _LINK.sub(r"\1", text)
    text = re.sub(r"`{1,3}([^`]*)`{1,3}", r"\1", text)
    text = re.sub(r"(?m)^\s{0,3}#{1,6}\s+", "", text)
    text = re.sub(r"(?m)^\s*[-*•]\s+", "", text)
    text = re.sub(r"\*{1,3}([^*\n]+)\*{1,3}", r"\1", text)
    text = re.sub(r"(?<!\w)_{1,2}([^_\n]+)_{1,2}(?!\w)", r"\1", text)
    text = _EMOJI.sub("", text)
    text = text.replace("…", "...").replace("--", "—")
    text = re.sub(r"\.{4,}", "...", text)
    text = _STANDALONE_PUNCT.sub(r"\1", text)   # "word — next" -> "word— next": one display token per pause for the spoken-form mapper
    return " ".join(text.split())


def prepare(text: str, lang: str = "en", *, lexicon: dict[str, str] | None = None) -> str:
    """Clean text and, for English, the spoken form (acronyms, numbers, times, codes). Idempotent for already prepared text."""
    text = clean(text, lang)
    if lang.split("-")[0] != "en" or not text:
        return text
    from tubeforge.rendering.shorts.spoken import prepare_spoken

    return prepare_spoken(text, profile="spoken-v1", lexicon=lexicon or {}).text


def _split_long(sentence: str, limit: int) -> list[str]:
    """A sentence over the limit: break at clause punctuation nearest the limit, else at a space."""
    pieces: list[str] = []
    rest = sentence
    while len(rest) > limit:
        window = rest[: limit + 1]
        cut = max((m.end() for m in re.finditer(r"[,;:—]\s", window)), default=0)
        if cut < limit // 3:
            cut = window.rfind(" ")
        if cut <= 0:
            cut = limit
        pieces.append(rest[:cut].strip())
        rest = rest[cut:].strip()
    if rest:
        pieces.append(rest)
    return pieces


def chunks(text: str, limit: int = DEFAULT_CHUNK_CHARS, *, minimum: int = MIN_CHUNK_CHARS) -> list[str]:
    """Split on sentence ends into chunks of at most ``limit`` characters; merge fragments shorter than ``minimum``.

    Words are never changed or dropped: ``" ".join(chunks(t)) == " ".join(t.split())`` for any text.
    """
    text = " ".join(text.split())
    if not text:
        return []
    if limit < 80:
        raise ValueError("chunk limit must be at least 80 characters")
    pieces: list[str] = []
    for sentence in _SENTENCE_END.split(text):
        pieces.extend(_split_long(sentence, limit) if len(sentence) > limit else [sentence])
    merged: list[str] = []
    for piece in pieces:
        if merged and (len(merged[-1]) < minimum or len(piece) < minimum) and len(merged[-1]) + 1 + len(piece) <= limit:
            merged[-1] = merged[-1] + " " + piece
        else:
            merged.append(piece)
    if len(merged) > 1 and len(merged[-1]) < minimum and len(merged[-2]) + 1 + len(merged[-1]) <= limit:
        merged[-2:] = [merged[-2] + " " + merged[-1]]
    return merged
