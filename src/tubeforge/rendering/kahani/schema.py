"""Kahani scene plan: the strict JSON the script call fills and the renderer reads.

Semantic data only. Colours of the world, coordinates, fonts and caption layout belong to the renderer's
templates; the plan names a template, a setting, a cast and the moments that land on spoken words.
This module is separate from ``rendering/shorts/schema.py`` (English reference Shorts) on purpose: it has its own
language rules (Devanagari narration, no digits, word-anchored beats) and no dependency on the reference profile.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

WORDS_PER_SECOND = 2.9          # Kokoro hf_beta at speed 1.08, measured on the Rani reel
MIN_SECONDS = 30
MAX_SECONDS = 70
MIN_SCENES = 6
MAX_SCENES = 8
MAX_CAST = 4

Rig = Literal["queen", "king", "man", "woman", "child", "official", "soldier"]
Headwear = Literal["none", "crown", "turban", "helmet", "cap", "veil"]
JewelleryTier = Literal["none", "simple", "royal"]
Template = Literal["hero_entry", "court", "vigil", "confrontation", "muster", "battle", "journey", "legacy"]
TimeOfDay = Literal["dawn", "day", "dusk", "night"]
Place = Literal["fort", "palace", "chamber", "courtyard", "field", "hill", "road"]
Position = Literal["left", "centre", "right", "background"]
Expression = Literal["calm", "gentle", "proud", "determined", "fierce", "grief"]
Pose = Literal["stand", "ride", "raise_sword", "point", "kneel", "lie"]
Prop = Literal["scroll", "flag", "cannon", "torch", "diya", "horse", "union_jack", "sword", "map_table", "throne", "bed"]
Action = Literal["rear", "raise_sword", "flash", "cannon_fire", "unroll_scroll", "dissolve", "petals", "place_label"]
Voice = Literal["hf_alpha", "hf_beta", "hm_omega", "hm_psi"]

_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
_PUNCT = ",.;:!?।॥…-–—\"'“”‘’()[]"
_SENTENCE_END = ("।", ".", "!", "?", "…", "॥")


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def normalize(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def narration_words(text: str) -> list[str]:
    """Spoken words: NFC, split on whitespace, punctuation stripped from both ends, empties dropped."""
    return [w for w in (raw.strip(_PUNCT) for raw in normalize(text).split()) if w]


def estimated_seconds(words: int) -> float:
    return words / WORDS_PER_SECOND


class Palette(StrictModel):
    garment: str
    accent: str
    skin: str
    hair: str

    @field_validator("garment", "accent", "skin", "hair")
    @classmethod
    def _hex(cls, v: str) -> str:
        if not _HEX.match(v):
            raise ValueError(f"colour must be #RRGGBB, got {v!r}")
        return v.upper()


class CharacterSheet(StrictModel):
    """One per series; stored with the series and reused in every part so the character never drifts."""
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{1,23}$")
    display_name: str = Field(min_length=1, max_length=40)
    rig: Rig
    palette: Palette
    headwear: Headwear = "none"
    jewellery: JewelleryTier = "none"
    respectful: bool = False  # deities and saints: calm faces only, no fierce expression


class CastMember(StrictModel):
    character_id: str
    position: Position
    expression: Expression = "calm"
    pose: Pose = "stand"


class Beat(StrictModel):
    at_word: str = Field(min_length=1, max_length=40)
    action: Action
    text: str | None = Field(default=None, min_length=1, max_length=40)  # the label for place_label beats

    @model_validator(mode="after")
    def _label(self) -> "Beat":
        if self.action == "place_label" and not self.text:
            raise ValueError("a place_label beat needs 'text' (the label to show)")
        if self.action != "place_label" and self.text is not None:
            raise ValueError("'text' is only for place_label beats")
        return self


class Setting(StrictModel):
    time_of_day: TimeOfDay
    place: Place


class KahaniScene(StrictModel):
    template: Template
    setting: Setting
    cast: list[CastMember] = Field(min_length=1, max_length=MAX_CAST)
    props: list[Prop] = Field(default_factory=list, max_length=6)
    beats: list[Beat] = Field(default_factory=list, max_length=6)
    narration: str = Field(min_length=8, max_length=700)
    highlight_words: list[str] = Field(min_length=3, max_length=5)
    place_label: str | None = Field(default=None, min_length=1, max_length=40)
    # ids of the supplied (request) sources that ground this scene; the application checks they exist and binds their URLs/excerpts
    source_ids: list[str] = Field(default_factory=list, max_length=4)

    @field_validator("narration")
    @classmethod
    def _narration(cls, v: str) -> str:
        v = normalize(v).strip()
        if not any("\u0900" <= ch <= "\u097f" and unicodedata.category(ch).startswith("L") for ch in v):
            raise ValueError("narration must contain Devanagari text")
        if any(unicodedata.category(ch) == "Nd" for ch in v):
            raise ValueError("narration must not contain digits: spell numbers out (the voice misreads digits)")
        if not v.endswith(_SENTENCE_END):
            raise ValueError("narration must end with sentence punctuation (। . ! ? …)")
        return v

    @field_validator("highlight_words")
    @classmethod
    def _highlights(cls, v: list[str]) -> list[str]:
        return [normalize(w) for w in v]

    @field_validator("beats")
    @classmethod
    def _beat_words(cls, v: list[Beat]) -> list[Beat]:
        return [b.model_copy(update={"at_word": normalize(b.at_word)}) for b in v]

    @model_validator(mode="after")
    def _consistent(self) -> "KahaniScene":
        words = set(narration_words(self.narration))
        missing = [w for w in self.highlight_words if w not in words]
        if missing:
            raise ValueError(f"highlight_words not in the narration: {missing}")
        absent = [b.at_word for b in self.beats if b.at_word not in words]
        if absent:
            raise ValueError(f"beat at_word not in the narration: {absent}")
        if len(set(self.highlight_words)) != len(self.highlight_words):
            raise ValueError("highlight_words must be unique")
        positions = [c.position for c in self.cast]
        if len(set(positions)) != len(positions):
            raise ValueError("two cast members share a position")
        ids = [c.character_id for c in self.cast]
        if len(set(ids)) != len(ids):
            raise ValueError("a character appears twice in one scene")
        if len(set(self.props)) != len(self.props):
            raise ValueError("duplicate props")
        return self

    @property
    def word_count(self) -> int:
        return len(narration_words(self.narration))


class KahaniPlan(StrictModel):
    """A whole Short: characters, 6-8 scenes, sources. The writer returns this in one call."""
    title: str = Field(min_length=3, max_length=80)
    voice: Voice = "hf_beta"
    series_name: str | None = Field(default=None, min_length=2, max_length=60)
    part: int | None = Field(default=None, ge=1, le=999)
    characters: list[CharacterSheet] = Field(min_length=1, max_length=8)
    scenes: list[KahaniScene] = Field(min_length=MIN_SCENES, max_length=MAX_SCENES)
    sources: list[str] = Field(min_length=1, max_length=8)

    @field_validator("sources")
    @classmethod
    def _sources(cls, v: list[str]) -> list[str]:
        if any(len(s.strip()) < 12 for s in v):
            raise ValueError("each source must name the retelling, edition or reference (at least 12 characters)")
        return v

    @model_validator(mode="after")
    def _plan(self) -> "KahaniPlan":
        ids = [c.id for c in self.characters]
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate character ids")
        sheets = {c.id: c for c in self.characters}
        for n, scene in enumerate(self.scenes, 1):
            for member in scene.cast:
                sheet = sheets.get(member.character_id)
                if sheet is None:
                    raise ValueError(f"scene {n}: unknown character {member.character_id!r}")
                if sheet.respectful and member.expression != "calm":
                    raise ValueError(f"scene {n}: respectful character {sheet.id!r} must have a calm expression")
        if (self.series_name is None) != (self.part is None):
            raise ValueError("series_name and part go together")
        seconds = self.estimated_seconds
        if not MIN_SECONDS <= seconds <= MAX_SECONDS:
            raise ValueError(
                f"narration is about {seconds:.0f} s at {WORDS_PER_SECOND} words/s; it must be {MIN_SECONDS}-{MAX_SECONDS} s "
                f"({self.word_count} words now)"
            )
        return self

    @property
    def word_count(self) -> int:
        return sum(s.word_count for s in self.scenes)

    @property
    def estimated_seconds(self) -> float:
        return estimated_seconds(self.word_count)
