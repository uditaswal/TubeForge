"""Local Illustrated Cuts producer: explicit dependency checks, no Whisper and no HyperFrames, no model downloads.

Same call signature as ``KahaniLocalProducer`` so the orchestrator installs and calls it the same way; the extra keyword
arguments (``job_id``, ``audio_preset``) are optional. Pictures come from ``data/illustrated-stills/<job id>/`` when files exist
there (free, operator- or Codex-made earlier), otherwise from the Codex image provider capped by the ``illustrated.max_images``
setting. Nothing here approves or publishes anything.
"""
from __future__ import annotations

import shutil
from pathlib import Path

from tubeforge.core.errors import ProviderValidationError
from tubeforge.pipeline.illustrated_short import SFX_ROOT


class IllustratedLocalProducer:
    def __init__(self, kokoro, *, ffmpeg: str, stills_root: Path | None = None, codex: str = "codex"):
        self.kokoro, self.ffmpeg, self.codex = kokoro, ffmpeg, codex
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

    def image_provider(self, job_id: str | None, max_images: int, target: Path):
        """FolderProvider when ``data/illustrated-stills/<job id>/`` holds pictures (copied into the render's own ``stills``
        folder, where the renderer looks), otherwise the Codex provider capped at ``max_images`` new pictures."""
        from tubeforge.docu import images
        folder = self.stills_root / job_id if (self.stills_root is not None and job_id) else None
        found = [p for p in sorted(folder.glob("scene*")) if p.suffix in images.IMAGE_SUFFIXES and p.is_file() and not p.is_symlink()] \
            if folder is not None and folder.is_dir() else []
        if found:
            (target / "stills").mkdir(parents=True, exist_ok=True)
            for path in found:
                shutil.copyfile(path, target / "stills" / path.name)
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
        provider = self.image_provider(job_id, cap, Path(folder))
        tts = voice.kokoro_tts(Path(self.kokoro.model_path), Path(self.kokoro.voices_path), speed=preset.voice_speed or 1.0, lang="hi")
        illustrated_short.produce(plan, folder, sources=sources, tts=tts, image_provider=provider, audio_preset=audio_preset,
                                  max_images=cap, music_selection=music_selection, ffmpeg=self.ffmpeg, cancelled=cancelled)
