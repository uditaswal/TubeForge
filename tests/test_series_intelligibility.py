import json
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest

from scripts.series import check_intelligibility as check


def test_mix_source_defaults_and_override(tmp_path):
    audio = tmp_path / "alternate.mp3"
    assert check.mix_source(tmp_path, None) == tmp_path / "final.mp4"
    assert check.mix_source(tmp_path, audio) == audio


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
def test_extract_audio_from_sine_wav(tmp_path):
    source = tmp_path / "sine.wav"
    destination = tmp_path / "mix.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=0.1", str(source)], check=True)
    check.extract_audio(source, destination)
    import soundfile as sf
    samples, rate = sf.read(destination)
    assert rate == 16000
    assert len(samples) > 0 and samples.ndim == 1


def test_cli_selects_audio_and_records_snapshot(tmp_path, monkeypatch):
    episode = tmp_path / "episode"
    snapshot = tmp_path / "snapshot-123"
    snapshot.mkdir()
    audio = tmp_path / "alternative.mp4"
    out = tmp_path / "reports" / "nested" / "result.json"
    monkeypatch.setattr(check, "load_episode", lambda _: SimpleNamespace(directory=episode, data={"lines": ["hello"]}))
    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=lambda *a, **kw: object()))
    sources = []
    monkeypatch.setattr(check, "extract_audio", lambda source, dest: sources.append(source))
    monkeypatch.setattr(check, "transcribe", lambda model, path: "hello")
    assert check.main([str(episode), "--model", str(snapshot), "--audio", str(audio), "--out", str(out)]) == 0
    result = json.loads(out.read_text())
    assert sources == [audio]
    assert result["mix_file"] == audio.name
    assert result["model"] == snapshot.name
    assert result["final_mix_similarity"] == 1


def test_refuses_existing_output_before_loading_model(tmp_path, monkeypatch):
    out = tmp_path / "existing.json"
    out.write_text("keep me")
    monkeypatch.setattr(check, "load_episode", lambda _: SimpleNamespace(directory=tmp_path, data={}))
    with pytest.raises(FileExistsError):
        check.main([str(tmp_path), "--out", str(out)])
    assert out.read_text() == "keep me"
    with pytest.raises(FileExistsError):
        check.write_result(out, {"new": True})
    assert out.read_text() == "keep me"
