"""Hindi previews reuse the local Kokoro adapter with language/model-bound caching."""
import wave

from fastapi.testclient import TestClient

from tubeforge.api.app import create_app
from tubeforge.core.config import AppConfig, DatabaseConfig, Settings
from tubeforge.core.errors import RetryableProviderError
from tubeforge.db.models import Base
from tubeforge.db.session import create_database
from tubeforge.providers.voice.kokoro import KokoroVoiceProvider


def test_hindi_preview_is_local_language_correct_cached_and_invalidated_by_model(tmp_path, monkeypatch):
    model, voices = tmp_path / 'kokoro.onnx', tmp_path / 'voices.bin'
    model.write_bytes(b'fixture-model'); voices.write_bytes(b'fixture-voices')
    settings = Settings(app=AppConfig(name='test', environment='test'), database=DatabaseConfig(url=f"sqlite:///{tmp_path / 'test.db'}"),
        pipeline={'voice':{'artifact_root':tmp_path/'artifacts'}, 'kokoro':{'model_path':model,'voices_path':voices}})
    db = create_database(settings.database); Base.metadata.create_all(db.engine)
    calls = []
    def synthesize(self, request):
        calls.append(request)
        assert request.language == 'hi' and 'हिंदी' in request.text
        if request.voice_id == 'hf_alpha':
            raise RetryableProviderError('local voice unavailable')
        path = tmp_path / 'artifacts' / 'voice-previews' / (request.output_path.rsplit('/',1)[-1])
        path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(path),'wb') as stream:
            stream.setparams((1,2,24000,0,'NONE','not compressed'));stream.writeframes(b'\0\0'*24000)
    monkeypatch.setattr(KokoroVoiceProvider, 'synthesize', synthesize)
    try:
        with TestClient(create_app(settings)) as client:
            choices = client.get('/api/voices?profile=kahani').json()
            from typing import get_args
            from tubeforge.rendering.kahani.schema import Voice
            assert {voice['id'] for voice in choices} == set(get_args(Voice))
            assert all(voice['language']=='hi' and voice['provider']=='kokoro' for voice in choices)
            first = client.get('/api/voices/hf_beta/preview')
            assert first.status_code == 200
            assert client.get('/api/voices/hf_beta/preview').content == first.content
            assert len(calls) == 1
            model.write_bytes(b'changed-model-identity')
            assert client.get('/api/voices/hf_beta/preview').status_code == 200
            assert len(calls) == 2
            failed = client.get('/api/voices/hf_alpha/preview')
            assert failed.status_code == 503 and 'local voice unavailable' in failed.text
    finally:
        db.dispose()
