"""Creative Studio defaults shared by series profiles and individual episodes."""
from typing import Literal
from pydantic import BaseModel, Field


class StudioCreativeOptions(BaseModel):
    audience: str = Field(default='general', min_length=1, max_length=200)
    visual_style: str | None = Field(default=None, min_length=1, max_length=100)
    visual_source: Literal['generated', 'stock'] = 'generated'
    show_source_credit: bool = False
    show_mascot: bool = False
    channel_watermark: str | None = Field(default=None, max_length=40)
    thumbnail_guidance: str | None = Field(default=None, max_length=1000)
    # Kahani audio: 'reel' (drone, sound effects, closing boom), 'standard', or unset to follow Settings (reel by default). Unset is omitted from every dump,
    # so request identities and older runners never see the field.
    audio_delivery: Literal['reel', 'standard'] | None = Field(default=None, exclude_if=lambda v: v is None)


CREATIVE_OPTION_KEYS = tuple(StudioCreativeOptions.model_fields)
