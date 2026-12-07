"""The documentary plan: chapters of scenes, each scene narration plus the images that cover it.

The plan is the contract between the writer (Codex CLI or Claude), the image step and the renderer. It is topic-agnostic:
``style`` carries the look, ``topic`` is free text, nothing here knows about history.
"""
from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

WORDS_PER_SECOND = 2.5          # Kokoro bm_george reads about 150 words a minute; measured time replaces this estimate
GAP_SECONDS = 0.6               # silence between scenes
MIN_SCENE_WORDS, MAX_SCENE_WORDS = 12, 55
MAX_SHOT_SECONDS = 12.0         # nothing may stay on screen longer than this
MIN_SHOT_SECONDS = 3.0
Motion = Literal["zoom_in", "zoom_out", "pan_left", "pan_right", "pan_up", "pan_down", "hold"]
ImageKind = Literal["scene", "map", "portrait", "object", "diagram"]
_ID = re.compile(r"^[a-z][a-z0-9_]{1,40}$")
FX_ID = re.compile(r"^[a-z][a-z0-9_]{1,30}$")


class DocuError(ValueError):
    pass


class Source(BaseModel):
    id: str
    title: str = Field(min_length=3)
    url: str = ""

    @field_validator("id")
    @classmethod
    def _id(cls, value: str) -> str:
        if not _ID.match(value):
            raise ValueError("source id must be lower_snake_case")
        return value


class Style(BaseModel):
    """One look for the whole film. ``prompt`` is prefixed to every image prompt, so the images match."""
    name: str = Field(min_length=3)
    prompt: str = Field(min_length=20)
    palette: str = ""

    @field_validator("prompt")
    @classmethod
    def _no_text(cls, value: str) -> str:
        if "no text" not in value.lower():
            raise ValueError("style prompt must say 'no text' (generated lettering is always wrong)")
        return value


class ImageSpec(BaseModel):
    id: str
    kind: ImageKind = "scene"
    prompt: str = Field(min_length=15)

    @field_validator("id")
    @classmethod
    def _id(cls, value: str) -> str:
        if not _ID.match(value):
            raise ValueError("image id must be lower_snake_case")
        return value


class Overlay(BaseModel):
    kind: Literal["place", "calc", "list", "stat"]
    lines: list[Annotated[str, Field(min_length=1, max_length=90)]] = Field(min_length=1, max_length=8)
    at: float = Field(default=0.12, ge=0, le=0.9)
    hold: float = Field(default=2.5, ge=0, allow_inf_nan=False)

    @field_validator("lines")
    @classmethod
    def _visible_lines(cls, lines: list[str]) -> list[str]:
        if any(not line.strip() for line in lines):
            raise ValueError("overlay lines must contain visible text")
        return lines


class Scene(BaseModel):
    id: str
    narration: str
    images: list[str] = Field(min_length=1, max_length=4)
    motion: Motion = "zoom_in"
    claim_ids: list[str] = Field(default_factory=list)
    overlays: list[Overlay] = Field(default_factory=list)
    fx: list[str] = Field(default_factory=list)

    @field_validator("fx")
    @classmethod
    def _fx_ids(cls, ids: list[str]) -> list[str]:
        if any(not FX_ID.fullmatch(item) for item in ids):
            raise ValueError("fx ids must be lower_snake_case (2–31 characters)")
        return ids

    @field_validator("id")
    @classmethod
    def _id(cls, value: str) -> str:
        if not _ID.match(value):
            raise ValueError("scene id must be lower_snake_case")
        return value

    @field_validator("narration")
    @classmethod
    def _spoken(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value or value[-1] not in ".!?।॥…":
            raise ValueError("narration must end with sentence punctuation")
        count = len(value.split())
        if not MIN_SCENE_WORDS <= count <= MAX_SCENE_WORDS:
            raise ValueError(f"narration has {count} words; a scene is {MIN_SCENE_WORDS}-{MAX_SCENE_WORDS}")
        return value

    @property
    def words(self) -> int:
        return len(self.narration.split())


class Chapter(BaseModel):
    title: str = Field(min_length=3, max_length=60)
    scenes: list[Scene] = Field(min_length=1)


class DocuPlan(BaseModel):
    topic: str
    title: str = Field(min_length=5, max_length=100)
    hook_question: str
    voice: str = "bm_george"
    language: str = "en"
    style: Style
    sources: list[Source] = Field(default_factory=list)
    images: list[ImageSpec] = Field(min_length=1)
    chapters: list[Chapter] = Field(min_length=1)
    target_seconds: float = 600.0
    zoom: float | None = Field(default=None, ge=0, le=0.2)
    fx_notes: str = ""

    @model_validator(mode="after")
    def _consistent(self) -> "DocuPlan":
        image_ids = [image.id for image in self.images]
        if len(set(image_ids)) != len(image_ids):
            raise ValueError("duplicate image ids")
        scene_ids = [scene.id for scene in self.scenes]
        if len(set(scene_ids)) != len(scene_ids):
            raise ValueError("duplicate scene ids")
        known, claims = set(image_ids), {source.id for source in self.sources}
        for scene in self.scenes:
            for ref in scene.images:
                if ref not in known:
                    raise ValueError(f"scene {scene.id} uses unknown image {ref}")
            for claim in scene.claim_ids:
                if claim not in claims:
                    raise ValueError(f"scene {scene.id} cites unknown source {claim}")
        unused = known - {ref for scene in self.scenes for ref in scene.images}
        if unused:
            raise ValueError(f"images no scene uses: {sorted(unused)}")
        return self

    @property
    def scenes(self) -> list[Scene]:
        return [scene for chapter in self.chapters for scene in chapter.scenes]

    @property
    def words(self) -> int:
        return sum(scene.words for scene in self.scenes)

    @property
    def estimated_seconds(self) -> float:
        return round(self.words / WORDS_PER_SECOND + GAP_SECONDS * len(self.scenes), 1)


def length_problems(plan: DocuPlan, *, minimum: float = 570.0, maximum: float = 840.0) -> list[str]:
    """Why the plan would not make a 10-minute film. Empty when it would. Uses the word estimate until audio is measured."""
    problems: list[str] = []
    seconds = plan.estimated_seconds
    if seconds < minimum:
        problems.append(f"estimated {seconds:.0f}s is under the {minimum:.0f}s minimum: add about {(minimum - seconds) * WORDS_PER_SECOND:.0f} words")
    if seconds > maximum:
        problems.append(f"estimated {seconds:.0f}s is over the {maximum:.0f}s maximum")
    shots = shot_seconds(plan)
    longest = max(shots) if shots else 0.0
    if longest > MAX_SHOT_SECONDS:
        problems.append(f"a shot would stay {longest:.0f}s on screen (limit {MAX_SHOT_SECONDS:.0f}s): give long scenes more images")
    if not plan.sources:
        problems.append("no sources listed")
    return problems


def scene_seconds(scene: Scene) -> float:
    return scene.words / WORDS_PER_SECOND


def shot_seconds(plan: DocuPlan) -> list[float]:
    out: list[float] = []
    for scene in plan.scenes:
        out.extend([scene_seconds(scene) / len(scene.images)] * len(scene.images))
    return out
