"""Illustrated Cuts plan: strict JSON the writer fills. Narration is Devanagari (TTS text); captions are Roman Hinglish.

Caption text ends up inside an ffmpeg drawtext filter, so characters that need escaping there (apostrophes, double quotes,
colons, backslashes, percent signs, semicolons) are removed or neutralised here, once, at the schema boundary.
"""
from __future__ import annotations

import re
import unicodedata

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MIN_SCENES = 4
MAX_SCENES = 12
MAX_LINE_CHARS = 24
MAX_LINES_PER_PHRASE = 2

_DEVANAGARI = re.compile(r"[ऀ-ॿ]")
_LATIN_WORD = re.compile(r"[A-Za-z]+")
MAX_LATIN_WORDS = 2
_DROP = re.compile(r"['‘’`´\"“”\\%;{}]")


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


def clean_caption_text(text: str) -> str:
    """Drop apostrophes/quotes/backslashes/percent; turn colons into spaces; collapse whitespace."""
    text = unicodedata.normalize("NFC", text).replace(":", " ")
    return re.sub(r"[ \t]+", " ", _DROP.sub("", text)).strip()


class IllustratedSource(StrictModel):
    id: str = Field(min_length=1)
    title: str = ""
    url: str = ""


class IllustratedScene(StrictModel):
    narration: str = Field(min_length=1)
    caption_lines: list[str] = Field(min_length=1)
    image_prompt: str = Field(min_length=1)
    dramatic: bool = False
    source_ids: list[str] = Field(default_factory=list)

    @field_validator("narration")
    @classmethod
    def _narration(cls, value: str) -> str:
        value = unicodedata.normalize("NFC", value).strip()
        if not _DEVANAGARI.search(value):
            raise ValueError("narration must be Devanagari")
        if len(_LATIN_WORD.findall(value)) > MAX_LATIN_WORDS:
            raise ValueError(f"narration may contain at most {MAX_LATIN_WORDS} Latin-letter words (TTS text is Devanagari)")
        return value

    @field_validator("image_prompt")
    @classmethod
    def _prompt(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("image_prompt is required")
        return value

    @field_validator("caption_lines")
    @classmethod
    def _captions(cls, phrases: list[str]) -> list[str]:
        out = []
        for phrase in phrases:
            lines = [clean_caption_text(line) for line in phrase.split("|")]
            if not 1 <= len(lines) <= MAX_LINES_PER_PHRASE or any(not line for line in lines):
                raise ValueError(f"caption phrase needs 1-{MAX_LINES_PER_PHRASE} non-empty lines: {phrase!r}")
            for line in lines:
                if len(line) > MAX_LINE_CHARS:
                    raise ValueError(f"caption line over {MAX_LINE_CHARS} characters: {line!r}")
                if _DEVANAGARI.search(line):
                    raise ValueError(f"captions are Roman Hinglish, not Devanagari: {line!r}")
            out.append("|".join(lines))
        return out


class IllustratedPlan(StrictModel):
    title: str = Field(min_length=1)
    voice: str = Field(min_length=1)
    scenes: list[IllustratedScene] = Field(min_length=MIN_SCENES, max_length=MAX_SCENES)
    sources: list[IllustratedSource] = Field(default_factory=list)
    series_name: str = ""
    part: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _source_refs(self):
        if self.sources:
            known = {source.id for source in self.sources}
            for number, scene in enumerate(self.scenes, 1):
                unknown = [sid for sid in scene.source_ids if sid not in known]
                if unknown:
                    raise ValueError(f"scene {number} cites unknown source ids {unknown}")
        return self
