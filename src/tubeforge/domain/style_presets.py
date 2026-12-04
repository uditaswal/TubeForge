"""Read-only registry of style presets: look + audio + voice + language bundles selectable per video.

``standard`` means today's default behaviour. Presets come from ``config/style-presets.json``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

DEFAULT_ID = "standard"
DEFAULT_PATH = Path(__file__).resolve().parents[3] / "config" / "style-presets.json"


class StylePreset(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9-]{1,60}$")
    label: str = Field(min_length=1)
    description: str = ""
    pipeline: Literal["story", "kahani", "illustrated"]
    visual_style: str = Field(min_length=1)
    audio_preset: str = "standard"
    voice_id: str | None = None
    language: Literal["en", "hi"] = "en"
    prompt_profile: str | None = None
    topic_pack: str | None = None
    recommended_count: int | None = Field(default=None, ge=1)
    music_policy: Literal["selected-track", "synthesized", "none"] = "synthesized"
    notes: str = ""


def _validate(preset: StylePreset) -> None:
    from tubeforge.media.audio_presets import load_presets
    from tubeforge.pipeline.registry import PIPELINES

    keys = {spec.key for spec in PIPELINES}
    if preset.pipeline not in keys:
        raise ValueError(f"style preset {preset.id!r}: unknown pipeline {preset.pipeline!r}; known: {sorted(keys)}")
    audio = load_presets()
    if preset.audio_preset not in audio:
        raise ValueError(f"style preset {preset.id!r}: unknown audio_preset {preset.audio_preset!r}; known: {sorted(audio)}")


def load_style_presets(path: str | Path | None = None) -> dict[str, StylePreset]:
    source = Path(path) if path is not None else DEFAULT_PATH
    doc = json.loads(source.read_text(encoding="utf-8"))
    presets: dict[str, StylePreset] = {}
    for raw in doc.get("presets", []):
        try:
            preset = StylePreset(**raw)
        except ValueError as error:
            raise ValueError(f"style preset {raw.get('id')!r}: {error}") from error
        if preset.id in presets:
            raise ValueError(f"duplicate style preset id {preset.id!r}")
        _validate(preset)
        presets[preset.id] = preset
    if DEFAULT_ID not in presets:
        raise ValueError(f"style presets must include {DEFAULT_ID!r}")
    return presets


def get_preset(preset_id: str | None = None, path: str | Path | None = None) -> StylePreset:
    """Return a preset by id; ``None`` means ``standard``. Unknown ids raise ``KeyError`` listing known ids."""
    presets = load_style_presets(path)
    key = preset_id or DEFAULT_ID
    if key not in presets:
        raise KeyError(f"unknown style preset {key!r}; known: {sorted(presets)}")
    return presets[key]


def style_defaults(preset: StylePreset) -> dict:
    """Request fields a caller can merge into a TopicRequest-like payload."""
    return {
        "visual_style": preset.visual_style,
        "audio_preset": preset.audio_preset,
        "voice_id": preset.voice_id,
        "language": preset.language,
    }


def resolve(visual_style: str | None, audio_preset: str | None, path: str | Path | None = None) -> StylePreset | None:
    """Find the preset matching saved fields (``None`` audio means ``standard``). Earlier file entries win ties."""
    audio = audio_preset or "standard"
    for preset in load_style_presets(path).values():
        if preset.visual_style == visual_style and preset.audio_preset == audio:
            return preset
    return None
