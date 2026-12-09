"""Local Kahani producer: explicit dependency checks, no model downloads or API calls."""
from __future__ import annotations

import importlib.util
import os
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path

from tubeforge.core.errors import ProviderValidationError
from tubeforge.media import hindi_pronunciation
from tubeforge.media import word_timing as alignment
from tubeforge.rendering.kahani import hyperframes_renderer


@contextmanager
def browser_environment():
    """Writable child-process cache for arbitrary container UIDs; no HOME mutation."""
    with tempfile.TemporaryDirectory(prefix='kahani-browser-') as temporary:
        root = Path(temporary)
        for name in ('config', 'cache'):
            (root / name).mkdir()
        yield {'TMPDIR':str(root), 'XDG_CONFIG_HOME':str(root/'config'), 'XDG_CACHE_HOME':str(root/'cache')}


class KahaniLocalProducer:
    def __init__(self, kokoro, reference, *, ffmpeg: str):
        self.kokoro, self.reference, self.ffmpeg = kokoro, reference, ffmpeg

    def preflight(self):
        model, threads, budget = alignment.configured_options()
        root = self.reference.alignment_model_path
        if root is None or len(Path(root).parents) < 3:
            raise ProviderValidationError('Kahani needs a configured local multilingual Whisper model')
        snapshots = Path(root).parents[2] / f'models--Systran--faster-whisper-{model}' / 'snapshots'
        required = ('model.bin', 'config.json', 'tokenizer.json', 'vocabulary.txt')
        candidates = sorted(path.parent for path in snapshots.glob('*/model.bin')
                            if all((path.parent / name).is_file() and (path.parent / name).stat().st_size > 0
                                   for name in required))
        if not candidates:
            raise ProviderValidationError(f'Install the local multilingual Whisper {model} model before Kahani production')
        for label, path in [('Kokoro model', self.kokoro.model_path), ('Kokoro voices', self.kokoro.voices_path)]:
            if path is None or not Path(path).is_file() or Path(path).stat().st_size == 0:
                raise ProviderValidationError(f'{label} is missing for Kahani production')
        for module in ('kokoro_onnx', 'faster_whisper'):
            if importlib.util.find_spec(module) is None:
                raise ProviderValidationError(f'{module} is missing for Kahani production')
        binary = os.environ.get('TUBEFORGE_HYPERFRAMES_BIN', 'hyperframes')
        node_path = os.environ.get('NODE_PATH', '/usr/local/lib/node_modules')
        if not shutil.which(binary) or not shutil.which('node') or not shutil.which(self.ffmpeg):
            raise ProviderValidationError('Kahani needs HyperFrames, Node and FFmpeg installed')
        if any(not (Path(node_path) / module / 'package.json').is_file() for module in ('react', 'react-dom', 'esbuild')):
            raise ProviderValidationError('Kahani needs the local React and esbuild packages')
        if not (hyperframes_renderer.DEFAULT_REEL_SRC / 'Reel.tsx').is_file():
            raise ProviderValidationError('Kahani reel templates are missing')
        return candidates[-1], threads, budget, binary, node_path

    def __call__(self, plan, sources, folder, cancelled, watermark=None, *, music_selection=None, audio_delivery=None, voice_source=None, google_voice=None):
        from tubeforge.pipeline import kahani_short
        model, threads, budget, binary, node_path = self.preflight()
        if cancelled():
            from tubeforge.rendering.shorts.encode import RenderCancelled
            raise RenderCancelled('cancelled before Kahani models load')
        from tubeforge.media import delivery as delivery_choice
        from tubeforge.providers.voice import google_tts
        pronunciation_enabled = self.kokoro.kahani_hindi_pronunciation
        local = kahani_short.kokoro_hindi_tts(Path(self.kokoro.model_path), Path(self.kokoro.voices_path), speed=delivery_choice.named(audio_delivery).voice_speed,
                                              hindi_pronunciation=pronunciation_enabled)
        try:
            tts = google_tts.kahani_voice(local, voice_source, google_voice)     # local, or Google first with the local voice as the per-sentence fallback
        except google_tts.GoogleTtsKeyMissing as error:
            raise ProviderValidationError(str(error)) from error
        aligner = alignment.WhisperLineAligner(str(model), threads=threads)
        from tubeforge.core import runtime_settings
        from tubeforge.rendering.cutout import choose
        cast_library = choose.library_for(plan) if runtime_settings.shared().value('kahani.cutout_art', True) else None
        if cast_library is not None:
            # a library has art for every character of this plan: draw the cast-library look (picture checks stop a wrong picture before it renders)
            from tubeforge.rendering.cutout.renderer import CutoutRenderer
            kahani_short.produce(plan, folder, sources=sources, tts=tts, aligner=aligner, renderer=CutoutRenderer(cast_library, strict=True),
                                 ffmpeg=self.ffmpeg, cancelled=cancelled, alignment_budget_seconds=budget, width=720, height=1280,
                                 music_selection=music_selection, watermark=watermark, audio_delivery=audio_delivery)
            try:
                from tubeforge.rendering.cutout import catalog
                catalog.write_index()        # keep the readable art catalogue current (best effort: a read-only art directory must not fail a finished Short)
            except OSError:
                pass
            return
        with browser_environment() as env:
            renderer = hyperframes_renderer.HyperFramesRenderer(hyperframes_bin=binary, node_path=node_path,
                cancelled=cancelled, env=env)
            kahani_short.produce(plan, folder, sources=sources, tts=tts, aligner=aligner, renderer=renderer,
                                 ffmpeg=self.ffmpeg, cancelled=cancelled, alignment_budget_seconds=budget,
                                 music_selection=music_selection, watermark=watermark, audio_delivery=audio_delivery,
                                 voice_profile=hindi_pronunciation.PROFILE if pronunciation_enabled else None)
