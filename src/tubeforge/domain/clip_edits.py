"""Typed, source-time edits; no model selection or implicit publication."""
from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator


class ClipSourceRange(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    start_us: int = Field(strict=True, ge=0)
    end_us: int = Field(strict=True, gt=0)

    @model_validator(mode="after")
    def ordered(self):
        if self.end_us <= self.start_us:
            raise ValueError("clip range must end after it starts")
        return self


class ClipEdit(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    ranges: tuple[ClipSourceRange, ...] = Field(min_length=1, max_length=64)
    hook_title: str = Field(default="", max_length=120)
    captions: StrictBool = True
    caption_template: Literal["default", "hormozi", "mrbeast", "minimal", "tiktok", "neon", "podcast"] = "default"
    framing: Literal["auto", "center", "reaction"] = "auto"

    @property
    def duration_us(self) -> int:
        return sum(item.end_us - item.start_us for item in self.ranges)
