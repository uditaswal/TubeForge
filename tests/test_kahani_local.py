from types import SimpleNamespace

import pytest

from tubeforge.core.errors import ProviderValidationError
from tubeforge.pipeline.kahani_local import KahaniLocalProducer


def test_preflight_requires_local_models_and_renderer_dependencies(tmp_path, monkeypatch):
    from tubeforge.pipeline import kahani_local
    from tubeforge.rendering.kahani import alignment, hyperframes_renderer
    models = tmp_path / 'models'
    english = models / 'models--Systran--faster-whisper-base.en' / 'snapshots' / 'abc'
    english.mkdir(parents=True)
    kokoro, voices = tmp_path / 'kokoro.onnx', tmp_path / 'voices.bin'
    kokoro.write_bytes(b'model'); voices.write_bytes(b'voices')
    node = tmp_path / 'node'
    for package in ('react', 'react-dom', 'esbuild'):
        (node / package).mkdir(parents=True)
        (node / package / 'package.json').write_text('{}')
    reel = tmp_path / 'reel'
    reel.mkdir()
    (reel / 'Reel.tsx').touch()
    monkeypatch.setattr(alignment, 'configured_options', lambda: ('small', 2, 600))
    monkeypatch.setattr(hyperframes_renderer, 'DEFAULT_REEL_SRC', reel)
    monkeypatch.setattr(kahani_local.importlib.util, 'find_spec', lambda module: object())
    monkeypatch.setattr(kahani_local.shutil, 'which', lambda binary: '/installed/' + binary)
    monkeypatch.setenv('NODE_PATH', str(node))
    producer = KahaniLocalProducer(SimpleNamespace(model_path=kokoro, voices_path=voices),
                                   SimpleNamespace(alignment_model_path=english), ffmpeg='ffmpeg')
    with pytest.raises(ProviderValidationError, match='multilingual Whisper small'):
        producer.preflight()
    snapshot = models / 'models--Systran--faster-whisper-small' / 'snapshots' / 'def'
    snapshot.mkdir(parents=True)
    (snapshot / 'model.bin').write_bytes(b'model')
    with pytest.raises(ProviderValidationError, match='multilingual Whisper small'):
        producer.preflight()
    for name in ('config.json', 'tokenizer.json', 'vocabulary.txt'):
        (snapshot / name).write_text('fixture')
    assert producer.preflight()[:3] == (snapshot, 2, 600)
    kokoro.write_bytes(b'')
    with pytest.raises(ProviderValidationError, match='Kokoro model'):
        producer.preflight()
    kokoro.write_bytes(b'model')
    (node / 'esbuild/package.json').unlink()
    with pytest.raises(ProviderValidationError, match='React and esbuild'):
        producer.preflight()


def test_browser_environment_is_unique_and_cleaned_without_changing_home():
    import os
    from pathlib import Path
    from tubeforge.pipeline.kahani_local import browser_environment
    original_home=os.environ.get('HOME')
    with browser_environment() as first:
        with browser_environment() as second:
            assert first['TMPDIR'] != second['TMPDIR']
            assert os.environ.get('HOME') == original_home and 'HOME' not in first
            assert all(Path(value).is_dir() for value in first.values())
        assert not Path(second['TMPDIR']).exists()
    assert not Path(first['TMPDIR']).exists()
