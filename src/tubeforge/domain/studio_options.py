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
    # Kahani narrator: 'local' (free Kokoro), 'google' (paid, needs GOOGLE_TTS_API_KEY) or unset to follow Settings; google_voice names a Gemini voice for this video (unset: the Settings voice).
    # Unset values are omitted from every dump, like audio_delivery.
    voice_source: Literal['local', 'google'] | None = Field(default=None, exclude_if=lambda v: v is None)
    google_voice: str | None = Field(default=None, pattern=r'^[A-Za-z][A-Za-z0-9._-]{0,79}$', exclude_if=lambda v: v is None)


CREATIVE_OPTION_KEYS = tuple(StudioCreativeOptions.model_fields)
