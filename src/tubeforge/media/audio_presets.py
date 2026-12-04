"""Named audio presets: how music, sound effects and pauses are mixed around a narration.

``standard`` is built in and always present. It means "no change": callers that receive ``standard`` or ``None``
must take their existing code path. Presets come from ``config/audio-presets.json``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

STANDARD_ID = "standard"
DEFAULT_PATH = Path(__file__).resolve().parents[3] / "config" / "audio-presets.json"
# The spine's place_bed puts the music bed about this far under the voice.
SPINE_BED_DB = 18.4


@dataclass(frozen=True)
class AudioPreset:
    id: str
    label: str
    description: str = ""
    voice_id: str | None = None
    voice_speed: float | None = None
    line_gap_s: float = 0.0
    hook_gap_s: float = 0.0
    reveal_gap_s: float = 0.0
    music_under_voice_db: tuple[float, float] = (SPINE_BED_DB, SPINE_BED_DB)
    swell_into_pauses: bool = False
    climax_start_scene: int | None = None
    sfx_per_cut: bool = False
    sfx_pack: str | None = None
    cue_layer: bool = False
    silence_beats: bool = False
    ambience: str | None = None
    brand_sting_path: str | None = None

    @property
    def is_standard(self) -> bool:
        return self.id == STANDARD_ID


STANDARD = AudioPreset(id=STANDARD_ID, label="Standard", description="Built-in: no change to the existing mix.")

_FIELDS = set(AudioPreset.__dataclass_fields__)


def _parse(raw: dict) -> AudioPreset:
    unknown = set(raw) - _FIELDS
    if unknown:
        raise ValueError(f"audio preset {raw.get('id')!r}: unknown fields {sorted(unknown)}")
    data = dict(raw)
    db = data.get("music_under_voice_db", (SPINE_BED_DB, SPINE_BED_DB))
    if isinstance(db, (int, float)):
        db = (db, db)
    if len(db) != 2:
        raise ValueError("music_under_voice_db must hold two numbers (intimate half, climax)")
    data["music_under_voice_db"] = (float(db[0]), float(db[1]))
    return AudioPreset(**data)


def load_presets(path: str | Path | None = None) -> dict[str, AudioPreset]:
    """Read the preset file. The built-in ``standard`` always exists and cannot be overridden by the file."""
    presets: dict[str, AudioPreset] = {}
    source = Path(path) if path is not None else DEFAULT_PATH
    if source.is_file():
        doc = json.loads(source.read_text(encoding="utf-8"))
        for raw in doc.get("presets", []):
            preset = _parse(raw)
            if preset.id in presets:
                raise ValueError(f"duplicate audio preset id {preset.id!r}")
            presets[preset.id] = preset
    presets[STANDARD_ID] = STANDARD
    return presets


def get(preset_id: str | None, path: str | Path | None = None) -> AudioPreset:
    """Return a preset by id (``None`` means standard). Unknown ids raise ``KeyError`` naming the known ones."""
    presets = load_presets(path)
    key = preset_id or STANDARD_ID
    if key not in presets:
        raise KeyError(f"unknown audio preset {key!r}; known: {sorted(presets)}")
    return presets[key]
