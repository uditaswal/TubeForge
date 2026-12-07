"""Local effect libraries and their FFmpeg blend chains."""
from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from .schema import DocuError, DocuPlan, FX_ID


class _ManifestEntry(BaseModel):
    file: str = Field(min_length=1)
    mode: Literal["screen", "overlay", "normal"]
    opacity: float = Field(ge=0, le=1)
    credit: str = Field(min_length=1)


@dataclass(frozen=True)
class Effect:
    path: Path
    mode: str
    opacity: float
    credit: str


def load_manifest(folder: Path) -> dict[str, Effect]:
    manifest = folder / "manifest.json"
    try:
        rows = json.loads(manifest.read_text(encoding="utf-8"))
        if not isinstance(rows, dict):
            raise ValueError("expected an object keyed by effect id")
        effects = {}
        for effect_id, row in rows.items():
            if not FX_ID.fullmatch(effect_id):
                raise ValueError(f"invalid effect id {effect_id!r}")
            entry = _ManifestEntry.model_validate(row)
            path = (folder / entry.file).resolve()
            if not path.is_relative_to(folder.resolve()):
                raise ValueError(f"{effect_id!r}: file must be inside the FX folder")
            effects[effect_id] = Effect(path, entry.mode, entry.opacity, entry.credit)
        return effects
    except (OSError, ValueError) as error:
        raise DocuError(f"invalid FX manifest {manifest}: {error}") from error


def resolve(plan: DocuPlan, folder: Path | None) -> tuple[dict[str, tuple[Effect, ...]], tuple[str, ...]]:
    """Resolve and check all used clips before the image or speech stages."""
    scenes = {scene.id: scene.fx for scene in plan.scenes if scene.fx}
    if not scenes:
        return {}, ()
    if folder is None:
        raise DocuError("this plan uses visual effects; provide --fx-dir with a manifest.json and the clips")
    manifest = load_manifest(folder)
    ids = dict.fromkeys(effect_id for scene_ids in scenes.values() for effect_id in scene_ids)
    for effect_id in ids:
        if effect_id not in manifest:
            available = ", ".join(sorted(manifest)) or "(none)"
            raise DocuError(f"unknown FX id {effect_id!r}; manifest ids: {available}")
        if not manifest[effect_id].path.is_file():
            raise DocuError(f"FX {effect_id!r} clip is missing: {manifest[effect_id].path}")
    return ({scene: tuple(manifest[key] for key in keys) for scene, keys in scenes.items()},
            tuple(manifest[key].credit for key in ids))


def filter_graph(base: str, effects: Sequence[Effect], *, width: int, height: int, fps: int, frames: int) -> str:
    """Normalize looping inputs to the shot, then blend in RGB so black is neutral in screen mode."""
    filters = [f"[0:v]{base},setsar=1,format=gbrp[base]"]
    current = "base"
    for i, effect in enumerate(effects, 1):
        filters.append(
            f"[{i}:v]fps={fps},trim=end_frame={frames},setpts=PTS-STARTPTS,"
            f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},"
            f"setsar=1,format=yuv420p,format=gbrp[fx{i}]"
        )
        # Normal samples the effect as the foreground. Screen and overlay interpolate from the base.
        inputs = f"[fx{i}][{current}]" if effect.mode == "normal" else f"[{current}][fx{i}]"
        current = f"mixed{i}"
        filters.append(f"{inputs}blend=all_mode={effect.mode}:all_opacity={effect.opacity}:shortest=1[{current}]")
    filters.append(f"[{current}]format=yuv420p[outv]")
    return ";".join(filters)
