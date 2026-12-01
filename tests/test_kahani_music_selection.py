"""Selected catalogue music uses the existing decoder and shared mixer inputs."""
import hashlib
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf

from tubeforge.pipeline.kahani_short import KahaniError, _music_bed
from tubeforge.pipeline.music import MusicSelection, MusicTrackRecord, NO_MUSIC_NAME
from tubeforge.batch_plans import BatchShort
from tubeforge.core.config import load_settings
from tubeforge.scheduling.batch_requests import build_batch_request


def test_kahani_request_keeps_explicit_no_music():
    short = BatchShort(id='episode', title='Story', concept='Family tree', profile='kahani', music_track=NO_MUSIC_NAME)
    assert build_batch_request(short, load_settings(Path('config/default.yaml'))).music_track == NO_MUSIC_NAME


def test_music_choices_default_silence_and_real_catalogue_track(tmp_path):
    none, info, rights = _music_bed(MusicSelection('silence'), 48000, 'Story', ffmpeg='ffmpeg', cancelled=lambda:False)
    assert not np.any(none) and info['mode'] == rights['mode'] == 'silence'
    synth, info, rights = _music_bed(MusicSelection('synthesized'), 48000, 'Story', ffmpeg='ffmpeg', cancelled=lambda:False)
    assert np.any(synth) and rights['mode'] == 'synthesized'
    path = tmp_path / 'selected.wav'
    sf.write(path, np.sin(np.arange(48000) * 2 * np.pi * 220 / 48000) * .2, 48000)
    record = MusicTrackRecord(name='Calm bed', path=str(path), checksum_sha256=hashlib.sha256(path.read_bytes()).hexdigest(), duration_seconds=1)
    bed, info, rights = _music_bed(MusicSelection('track', record), 96000, 'Unrelated battle title', ffmpeg='ffmpeg', cancelled=lambda:False)
    assert len(bed) == 96000 and np.any(bed) and np.max(np.abs(bed)) <= .121
    assert info['source_sha256'] == record.checksum_sha256 and rights['name'] == 'Calm bed'
    path.write_bytes(b'changed')
    with pytest.raises(KahaniError, match='changed'):
        _music_bed(MusicSelection('track', record), 96000, 'Story', ffmpeg='ffmpeg', cancelled=lambda:False)


def test_decode_timeout_override_and_mutation_during_decode_are_enforced(tmp_path, monkeypatch):
    path = tmp_path / 'selected.wav'; path.write_bytes(b'original')
    record = MusicTrackRecord(name='Selected', path=str(path), checksum_sha256=hashlib.sha256(b'original').hexdigest(), duration_seconds=1)
    seen = []
    monkeypatch.setattr('tubeforge.core.runtime_settings.shared', lambda:SimpleNamespace(value=lambda key,default: seen.append(key) or 17))
    monkeypatch.setattr('tubeforge.pipeline.kahani_short.time.monotonic', lambda:100)
    def decode(path, count, **kwargs):
        assert kwargs['deadline'] == 117
        path.write_bytes(b'changed during decode')
        return np.zeros(count, dtype=np.float32)
    monkeypatch.setattr('tubeforge.pipeline.kahani_short.load_track_bed', decode)
    with pytest.raises(KahaniError, match='changed'):
        _music_bed(MusicSelection('track', record), 48000, 'Story', ffmpeg='ffmpeg', cancelled=lambda:False)
    assert seen == ['kahani.music_decode_timeout_seconds']


def test_kahani_music_checkpoint_freezes_catalogue_record_before_retry(tmp_path):
    from tubeforge.pipeline.orchestrator import PipelineOrchestrator
    from tubeforge.core.errors import ProviderValidationError
    path = tmp_path/'music.wav';path.write_bytes(b'approved bytes')
    record = MusicTrackRecord(name='Selected', path=str(path), checksum_sha256=hashlib.sha256(path.read_bytes()).hexdigest(), duration_seconds=1)
    class Runner:
        saved = None
        music_catalog = SimpleNamespace(resolve=lambda name:record)
        def __init__(self): self.artifacts=SimpleNamespace(get=lambda *args:self.saved)
        def _checkpoint_json(self, job_id, stage, name, value): self.saved=value
        def _required_json(self, *args): return self.saved
        def _checksum(self, path): return hashlib.sha256(path.read_bytes()).hexdigest()
    runner=Runner();job=SimpleNamespace(id='job',request=SimpleNamespace(music_track='Selected'))
    selected=PipelineOrchestrator._kahani_music_checkpoint(runner,job)
    assert selected.record==record
    path.write_bytes(b'new bytes')
    with pytest.raises(ProviderValidationError,match='changed'):
        PipelineOrchestrator._kahani_music_checkpoint(runner,job)
