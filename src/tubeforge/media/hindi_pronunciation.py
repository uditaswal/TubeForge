"""Versioned, speech-only pronunciation changes for local Kokoro Hindi."""
from __future__ import annotations

import re
import unicodedata

import numpy as np


LOANWORDS = {"simp": "सिम्प", "part two": "पार्ट तू", "पार्ट टू": "पार्ट तू"}
LOANWORD_PATTERN = re.compile(r"(?<![^\s,.!?।])(?:" + "|".join(LOANWORDS) + r")(?=[\s,.!?।]|$)", re.IGNORECASE)
# Use Kokoro's IPA token alphabet. Explicitly reject unsupported symbols below.
OVERRIDES = {"आठ": "ˈɑːʈʰ", "आठवें": "ˈɑːʈʰʋẽː", "आठवाँ": "ˈɑːʈʰʋɑ̃ː"}
EXPLICIT_WORD = re.compile(r"(?<![^\s,.!?।])(" + "|".join(OVERRIDES) + r")(?=[\s,.!?।]|$)")
PROFILE = "hindi-pronunciation-v1"
CLAUSE_GAP_SECONDS = 0.14


def hindi_phonemes(tokenizer, text):
    """Preserve eSpeak context by replacing only the matched word in its clause."""
    words = EXPLICIT_WORD.findall(text)
    if not words:
        return tokenizer.phonemize(text, lang="hi")
    for marker_word in ("यही", "वैसा", "इतना"):
        marker = tokenizer.phonemize(marker_word, lang="hi")
        if not marker or marker_word in text:
            continue
        placeholders = EXPLICIT_WORD.sub(f" {marker_word} ", text)
        chunks = tokenizer.phonemize(placeholders, lang="hi").split(marker)
        if len(chunks) == len(words) + 1:
            break
    else:
        raise ValueError("Could not resolve Hindi pronunciation overrides for this clause")
    result = chunks[0]
    for word, chunk in zip(words, chunks[1:], strict=True):
        override = OVERRIDES[word]
        unsupported = set(override) - set(tokenizer.vocab)
        if unsupported:
            raise ValueError(f"Unsupported Hindi phonemes for {word}: {sorted(unsupported)}")
        result += override + chunk
    return result


def spoken_hindi(line: str) -> str:
    return LOANWORD_PATTERN.sub(lambda match: LOANWORDS[match[0].casefold()], unicodedata.normalize("NFC", line))


def synthesize(kokoro, line: str, voice, speed: float) -> tuple[np.ndarray, int]:
    clauses = [part.strip() for part in spoken_hindi(line).split(",") if part.strip()]
    pieces = []
    sample_rate = None
    for clause in clauses:
        ipa = hindi_phonemes(kokoro.tokenizer, clause)
        if not ipa:
            continue
        audio, rate = kokoro.create(ipa, voice=voice, speed=speed, lang="hi", is_phonemes=True)
        if sample_rate is not None:
            if rate != sample_rate:
                raise ValueError("Kokoro changed sample rate between Hindi clauses")
            pieces.append(np.zeros(round(CLAUSE_GAP_SECONDS * rate), dtype=np.float32))
        pieces.append(np.asarray(audio, dtype=np.float32))
        sample_rate = int(rate)
    if sample_rate is None:
        raise ValueError("Kokoro Hindi input contains no speakable clauses")
    return np.concatenate(pieces), sample_rate
