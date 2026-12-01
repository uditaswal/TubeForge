"""The watermark choices a video can carry (Studio -> Watermark): one list shared by the request contract, the renderers and the dashboard.

Pure data, no imports from the rest of TubeForge, so the contract layer can use it. The renderer (``media/watermark.py``) maps a font id to
a bundled font file; the colours are the ones the videos already use (``rendering/shorts`` and the Kahani reel palette).
"""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator

POSITIONS = ("top-left", "top-center", "top-right", "middle-left", "middle", "middle-right", "bottom-left", "bottom-center", "bottom-right")
MOVING = "moving"
DEFAULT_POSITION = "top-left"

# id -> label. Popular open-licence families (SIL OFL), bundled under assets/fonts/watermark (Inter and Anton come with the Shorts renderer).
FONTS = {"inter": "Inter", "roboto": "Roboto", "open-sans": "Open Sans", "montserrat": "Montserrat", "poppins": "Poppins",
         "oswald": "Oswald", "playfair-display": "Playfair Display", "bebas-neue": "Bebas Neue", "anton": "Anton"}
FONTS_WITH_ONE_WEIGHT = ("bebas-neue", "anton")   # the weight control does not apply
DEFAULT_FONT = "inter"

# id -> (label, hex): the colours already used in the videos (ink white, warm cream, soft grey, accent cyan, amber, gold, green, red, dark navy).
COLORS = {"white": ("White", "#f4f7ff"), "cream": ("Cream", "#f3e7d0"), "grey": ("Soft grey", "#b5c0d0"), "cyan": ("Cyan", "#53e0ef"),
          "amber": ("Amber", "#ffc46b"), "gold": ("Gold", "#ffc93c"), "green": ("Green", "#79e8b0"), "red": ("Red", "#ff4d3d"),
          "dark": ("Dark navy", "#0a0b10")}
DEFAULT_COLOR = "white"

WEIGHTS = ((300, "Light"), (400, "Regular"), (500, "Medium"), (700, "Bold"), (800, "Extra bold"))
DEFAULT_WEIGHT = 700
SIZE_PCT = (1.8, 6.0, 3.0)        # min, max, default: text height as a percentage of the frame width
OPACITY_PCT = (15, 100, 45)       # min, max, default: soft by default
MAX_TEXT = 40


class WatermarkStyle(BaseModel):
    """How one video's watermark looks; the text itself is the request's ``channel_watermark``."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    position: str = DEFAULT_POSITION
    font: str = DEFAULT_FONT
    color: str = DEFAULT_COLOR
    weight: int = DEFAULT_WEIGHT
    size_pct: float = Field(default=SIZE_PCT[2], ge=SIZE_PCT[0], le=SIZE_PCT[1])
    italic: bool = False
    opacity_pct: int = Field(default=OPACITY_PCT[2], ge=OPACITY_PCT[0], le=OPACITY_PCT[1])

    @field_validator("position")
    @classmethod
    def _position(cls, value: str) -> str:
        if value not in (*POSITIONS, MOVING):
            raise ValueError(f"position must be one of {', '.join((*POSITIONS, MOVING))}")
        return value

    @field_validator("font")
    @classmethod
    def _font(cls, value: str) -> str:
        if value not in FONTS:
            raise ValueError(f"font must be one of {', '.join(FONTS)}")
        return value

    @field_validator("color")
    @classmethod
    def _color(cls, value: str) -> str:
        if value not in COLORS:
            raise ValueError(f"color must be one of {', '.join(COLORS)}")
        return value

    @field_validator("weight")
    @classmethod
    def _weight(cls, value: int) -> int:
        if value not in [w for w, _ in WEIGHTS]:
            raise ValueError(f"weight must be one of {', '.join(str(w) for w, _ in WEIGHTS)}")
        return value
