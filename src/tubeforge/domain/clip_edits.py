"""Typed, source-time edits; no model selection or implicit publication."""
from __future__ import annotations

import math
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_serializer, model_validator

MIN_RECT_SIDE = 0.04  # a source rectangle narrower or shorter than 4% of the frame cannot hold a usable view


class ClipSourceRange(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    start_us: int = Field(strict=True, ge=0)
    end_us: int = Field(strict=True, gt=0)

    @model_validator(mode="after")
    def ordered(self):
        if self.end_us <= self.start_us:
            raise ValueError("clip range must end after it starts")
        return self


class SourceRect(BaseModel):
    """A rectangle in **source-frame** coordinates, each value a fraction (0..1) of the source width/height.

    The origin is the source's top-left. Output placement is decided by the layout, never by this rectangle.
    Values are rounded to 1/10000 so equal crops always produce equal identities.
    """
    model_config = ConfigDict(extra="forbid", frozen=True)
    x: float = Field(strict=True)
    y: float = Field(strict=True)
    w: float = Field(strict=True)
    h: float = Field(strict=True)

    @model_validator(mode="after")
    def inside_the_frame(self):
        values = (self.x, self.y, self.w, self.h)
        if not all(math.isfinite(v) for v in values):
            raise ValueError("crop values must be finite numbers")
        if self.x < 0 or self.y < 0 or self.w < MIN_RECT_SIDE or self.h < MIN_RECT_SIDE:
            raise ValueError("crop must start inside the frame and be at least 4% wide and tall")
        if self.x + self.w > 1.0 + 1e-9 or self.y + self.h > 1.0 + 1e-9:
            raise ValueError("crop extends past the source frame")
        for name in ("x", "y", "w", "h"):
            object.__setattr__(self, name, round(getattr(self, name), 4))
        if self.x + self.w > 1.0 or self.y + self.h > 1.0:  # rounding must not push a valid edge outside
            object.__setattr__(self, "w", round(min(self.w, 1.0 - self.x), 4))
            object.__setattr__(self, "h", round(min(self.h, 1.0 - self.y), 4))
        return self

    def overlaps(self, other: "SourceRect") -> bool:
        return self.x < other.x + other.w and other.x < self.x + self.w and self.y < other.y + other.h and other.y < self.y + self.h


class GameplayFraming(BaseModel):
    """Vertical gameplay composition (1080x1920): optional camera panel on top, gameplay view below.

    ``gameplay`` is the source region shown as the game view (None = the whole frame). ``camera`` is the source
    region shown as the camera panel; None means the deliberate no-camera layout. Both are fitted without
    stretching. ``hide_camera_in_gameplay`` blurs the camera's area inside the game view so the face is not
    shown twice. Rendering never detects anything: these rectangles are exactly what the creator accepted.
    """
    model_config = ConfigDict(extra="forbid", frozen=True)
    camera: SourceRect | None = None
    gameplay: SourceRect | None = None
    hide_camera_in_gameplay: StrictBool = True

    @model_validator(mode="after")
    def compatible(self):
        if self.camera is not None:
            c, g = self.camera, self.gameplay or SourceRect(x=0, y=0, w=1, h=1)
            if c.x >= g.x and c.y >= g.y and c.x + c.w <= g.x + g.w and c.y + c.h <= g.y + g.h and c.w * c.h > 0.6 * g.w * g.h:
                raise ValueError("the camera crop is almost the whole gameplay view; choose a smaller camera or a larger gameplay area")
        return self


class ClipEdit(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    ranges: tuple[ClipSourceRange, ...] = Field(min_length=1, max_length=64)
    hook_title: str = Field(default="", max_length=120)
    captions: StrictBool = True
    caption_template: Literal["default", "hormozi", "mrbeast", "minimal", "tiktok", "neon", "podcast"] = "default"
    framing: Literal["auto", "center", "reaction", "gameplay"] = "auto"
    framing_spec: GameplayFraming | None = None
    # Caption language: "original" burns the saved words as before. "romanized"/"english" show a bounded, reviewable
    # adaptation of the saved words (domain/clip_captions.py) as line-timed phrases; the source language is then required.
    caption_language: Literal["original", "romanized", "english"] = "original"
    caption_source_language: str | None = Field(default=None, pattern=r"^[a-z]{2,3}$")

    @model_validator(mode="after")
    def caption_language_matches(self):
        if self.caption_language == "original":
            if self.caption_source_language is not None:
                raise ValueError("a caption source language is only valid with romanized or English captions")
            return self
        if not self.captions:
            raise ValueError("turn captions on to choose a caption language")
        allowed = {"hi", "ar"} if self.caption_language == "romanized" else {"hi", "ar", "en"}
        if self.caption_source_language not in allowed:
            raise ValueError("romanization supports Hindi and Arabic; English captions support Hindi and Arabic (English passes through)")
        return self

    @model_validator(mode="after")
    def spec_matches_framing(self):
        if self.framing == "gameplay" and self.framing_spec is None:
            raise ValueError("gameplay framing needs a framing spec (use an empty one for the no-camera layout)")
        if self.framing != "gameplay" and self.framing_spec is not None:
            raise ValueError("a framing spec is only valid with gameplay framing")
        return self

    @model_serializer(mode="wrap")
    def _omit_unset_spec(self, handler):
        """Edits without a spec serialize exactly as before, so every earlier admission keeps its identity."""
        data = handler(self)
        if data.get("framing_spec") is None:
            data.pop("framing_spec", None)
        if data.get("caption_language") == "original":  # earlier edits keep their exact serialization and identity
            data.pop("caption_language", None)
            data.pop("caption_source_language", None)
        return data

    @property
    def duration_us(self) -> int:
        return sum(item.end_us - item.start_us for item in self.ranges)
