"""Local Illustrated Cuts producer: explicit dependency checks, optional local Whisper and no HyperFrames, no model downloads.

Same call signature as ``KahaniLocalProducer`` so the orchestrator installs and calls it the same way; the extra keyword
arguments (``job_id``, ``audio_preset``) are optional. Pictures come from ``data/illustrated-stills/<job id>/`` when files exist
there (free, operator- or Codex-made earlier), otherwise from the Codex image provider capped by the ``illustrated.max_images``
setting. Nothing here approves or publishes anything.
"""
from __future__ import annotations

import shutil
from pathlib import Path

from tubeforge.core.errors import ProviderValidationError, StillsPending  # noqa: F401  (StillsPending re-exported)
from tubeforge.pipeline.illustrated_short import SFX_ROOT


def _scene_images(folder: Path) -> dict[int, Path]:
    from tubeforge.docu.images import IMAGE_SUFFIXES
    found: dict[int, Path] = {}
    if folder is None or not folder.is_dir():
        return found
    for path in sorted(folder.glob("scene*")):
        digits = path.stem[5:]
        if path.suffix in IMAGE_SUFFIXES and digits.isdigit() and path.is_file() and not path.is_symlink() and path.stat().st_size > 1024:
            found.setdefault(int(digits), path)
    return found


def stills_status(stills_root, job_id: str, scene_count: int) -> dict:
    """``{"needed": scene_count, "ready": n}``: how many of scenes 1..scene_count have a picture in ``<stills_root>/<job id>/``."""
    folder = Path(stills_root) / job_id if stills_root is not None and job_id else None
    have = _scene_images(folder)
    return {"needed": int(scene_count), "ready": sum(1 for n in range(1, scene_count + 1) if n in have)}


class IllustratedLocalProducer:
    def __init__(self, kokoro, *, ffmpeg: str, stills_root: Path | None = None, codex: str = "codex",
                 alignment_cache: Path = Path("data/benchmark/models")):
        self.kokoro, self.ffmpeg, self.codex = kokoro, ffmpeg, codex
        self.alignment_cache = alignment_cache
        self.stills_root = Path(stills_root) if stills_root is not None else None

    def preflight(self, audio_preset: str | None = None):
        from tubeforge.media import audio_presets
        for label, path in [("Kokoro model", self.kokoro.model_path), ("Kokoro voices", self.kokoro.voices_path)]:
            if path is None or not Path(path).is_file() or Path(path).stat().st_size == 0:
                raise ProviderValidationError(f"{label} is missing for Illustrated Cuts production")
        if not shutil.which(self.ffmpeg):
            raise ProviderValidationError("Illustrated Cuts needs FFmpeg installed")
        try:
            preset = audio_presets.get(audio_preset)
        except KeyError as error:
            raise ProviderValidationError(str(error.args[0])) from error
        if not preset.is_standard and preset.sfx_pack:
            pack = SFX_ROOT / preset.sfx_pack
            if not pack.is_dir() or not any(f.stat().st_size > 0 for f in pack.glob("*.wav")):
                raise ProviderValidationError(f"the sound-effect pack {preset.sfx_pack!r} is missing for audio preset {preset.id!r}")
        return preset

    def image_provider(self, job_id: str | None, max_images: int, target: Path, scene_count: int):
        """Copy any pictures from ``data/illustrated-stills/<job id>/`` into the render's own ``stills`` folder (where the renderer
        looks). All there: FolderProvider. Some missing: the Codex provider capped at ``max_images`` new pictures, or, when codex is
        not available in this process, ``StillsPending`` (the worker waits; nothing fails)."""
        from tubeforge.docu import images
        folder = self.stills_root / job_id if (self.stills_root is not None and job_id) else None
        found = _scene_images(folder)
        ready = sum(1 for n in range(1, scene_count + 1) if n in found)
        if ready < scene_count and shutil.which(self.codex) is None:
            raise StillsPending(scene_count, ready, f"waiting for pictures: {ready} of {scene_count} ready; codex is not available here, "
                                f"run scripts/illustrated_stills.py on the host")
        if found:
            (target / "stills").mkdir(parents=True, exist_ok=True)
            for number, path in found.items():
                shutil.copyfile(path, target / "stills" / f"scene{number:02d}{path.suffix}")
        if ready >= scene_count:
            return images.FolderProvider()
        return images.CodexImageProvider(codex=self.codex, max_images=max_images)

    def __call__(self, plan, sources, folder, cancelled, *, music_selection=None, job_id=None, audio_preset=None):
        from tubeforge.core import runtime_settings
        from tubeforge.media import voice
        from tubeforge.pipeline import illustrated_short
        from tubeforge.rendering.shorts.encode import RenderCancelled
        preset = self.preflight(audio_preset)
        if cancelled():
            raise RenderCancelled("cancelled before Illustrated Cuts models load")
        cap = int(runtime_settings.shared().value("illustrated.max_images", 10))
        provider = self.image_provider(job_id, cap, Path(folder), len(plan.scenes))
        tts = voice.kokoro_tts(Path(self.kokoro.model_path), Path(self.kokoro.voices_path), speed=preset.voice_speed or 1.0, lang="hi")
        illustrated_short.produce(plan, folder, sources=sources, tts=tts, image_provider=provider, audio_preset=audio_preset,
                                  max_images=cap, alignment_cache=self.alignment_cache, music_selection=music_selection, ffmpeg=self.ffmpeg, cancelled=cancelled)
