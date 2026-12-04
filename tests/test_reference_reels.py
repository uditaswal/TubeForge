"""Light tests for scripts/reference_reels. Temporary fake files only; no real media, no ffmpeg."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts" / "reference_reels"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(f"reference_reels_{name}", SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


manifest = _load("manifest")
extract_audio = _load("extract_audio")
frame_tile = _load("frame_tile")
separate_bgm = _load("separate_bgm")


def _make_reel(folder: Path, reel_id: str, info: dict | None, payload: bytes = b"fake-mp4-bytes") -> Path:
    mp4 = folder / f"{reel_id}.mp4"
    mp4.write_bytes(payload)
    if info is not None:
        (folder / f"{reel_id}.info.json").write_text(json.dumps(info), encoding="utf-8")
    return mp4


@pytest.fixture()
def reels(tmp_path: Path) -> Path:
    folder = tmp_path / "reference-reels"
    folder.mkdir()
    _make_reel(folder, "AAA111", {
        "id": "AAA111", "uploader": "Creator One", "channel": "chan1", "title": "t1",
        "webpage_url": "https://example.test/reel/AAA111/", "duration": 30.5, "width": 1080, "height": 1920,
    })
    _make_reel(folder, "BBB222", {
        "id": "BBB222", "uploader": "Creator Two", "webpage_url": "https://example.test/reel/BBB222/",
        "duration": None, "width": 1920, "height": 1080,
    })
    _make_reel(folder, "CCC333", None)  # no info.json: must be skipped
    return folder


def test_manifest_hashes_and_durations_without_touching_videos(reels: Path):
    before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in reels.glob("*.mp4")}
    probed = []

    def fake_probe(path: Path):
        probed.append(path.name)
        return 12.345

    data = manifest.build_manifest(reels, probe=fake_probe)

    assert data["count"] == 2
    by_id = {r["id"]: r for r in data["reels"]}
    assert sorted(by_id) == ["AAA111", "BBB222"]
    assert by_id["AAA111"]["duration_s"] == 30.5
    assert by_id["BBB222"]["duration_s"] == 12.345
    assert probed == ["BBB222.mp4"], "ffprobe is only needed when the info.json has no duration"
    assert by_id["AAA111"]["sha256"] == hashlib.sha256(b"fake-mp4-bytes").hexdigest()
    assert by_id["AAA111"]["uploader"] == "Creator One"
    assert by_id["AAA111"]["source_url"] == "https://example.test/reel/AAA111/"
    assert by_id["AAA111"]["size_bytes"] == len(b"fake-mp4-bytes")
    after = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in reels.glob("*.mp4")}
    assert before == after, "videos must be left untouched"


def test_manifest_main_writes_json_next_to_reels(reels: Path, monkeypatch):
    monkeypatch.setattr(manifest, "probe_duration", lambda _p: 1.0)
    assert manifest.main(["--dir", str(reels)]) == 0
    written = json.loads((reels / "manifest.json").read_text(encoding="utf-8"))
    assert written["count"] == 2


def test_manifest_main_refuses_empty_folder(tmp_path: Path):
    assert manifest.main(["--dir", str(tmp_path)]) == 1


def test_extract_audio_dry_run_builds_both_outputs(tmp_path: Path):
    src = tmp_path / "x.mp4"
    out = tmp_path / "x"
    mono, stereo = extract_audio.build_commands(src, out)
    assert mono[-1] == str(out / "audio_16k_mono.wav")
    assert ["-ac", "1", "-ar", "16000"] == mono[mono.index("-ac"):mono.index("-ac") + 4]
    assert stereo[-1] == str(out / "audio_44k_stereo.wav")
    assert ["-ac", "2", "-ar", "44100"] == stereo[stereo.index("-ac"):stereo.index("-ac") + 4]
    assert "-vn" in mono and "-vn" in stereo


def test_frame_tile_command_uses_6x2_grid_over_whole_reel(tmp_path: Path):
    cmd = frame_tile.build_tile_command(tmp_path / "x.mp4", tmp_path / "sheet.png", 30.0)
    vf = cmd[cmd.index("-vf") + 1]
    assert "tile=6x2" in vf
    assert "fps=0.4" in vf  # 12 frames over 30 s
    assert cmd[-1] == str(tmp_path / "sheet.png")
    with pytest.raises(ValueError):
        frame_tile.build_tile_command(tmp_path / "x.mp4", tmp_path / "s.png", 0)


def test_frame_tile_hook_sheet_covers_first_three_seconds(tmp_path: Path):
    cmd = frame_tile.build_hook_command(tmp_path / "x.mp4", tmp_path / "hook.png")
    assert cmd[cmd.index("-t") + 1] == "3"
    assert "tile=6x2" in cmd[cmd.index("-vf") + 1]


def test_separate_bgm_refuses_without_flag(tmp_path: Path, capsys):
    wav = tmp_path / "a.wav"
    wav.write_bytes(b"RIFF")
    assert separate_bgm.main(["--wav", str(wav), "--run"]) == 3
    assert "i-know-this-is-heavy" in capsys.readouterr().err


def test_separate_bgm_refuses_when_memory_is_low(tmp_path: Path, monkeypatch, capsys):
    meminfo = tmp_path / "meminfo"
    meminfo.write_text("MemTotal: 3900000 kB\nMemAvailable: 500000 kB\n", encoding="utf-8")
    assert separate_bgm.guard(True, meminfo=meminfo) is not None
    assert "need at least 1 GiB" in separate_bgm.guard(True, meminfo=meminfo)
    wav = tmp_path / "a.wav"
    wav.write_bytes(b"RIFF")
    monkeypatch.setattr(separate_bgm, "MEMINFO", meminfo)
    assert separate_bgm.main(["--wav", str(wav), "--run", "--i-know-this-is-heavy"]) == 3


def test_separate_bgm_guard_passes_with_flag_and_memory(tmp_path: Path):
    meminfo = tmp_path / "meminfo"
    meminfo.write_text("MemAvailable: 2097152 kB\n", encoding="utf-8")
    assert separate_bgm.guard(True, meminfo=meminfo) is None


def test_separate_bgm_dry_run_prints_command_without_running(tmp_path: Path, capsys):
    wav = tmp_path / "a.wav"
    wav.write_bytes(b"RIFF")
    assert separate_bgm.main(["--wav", str(wav), "--backend", "demucs"]) == 0
    out = capsys.readouterr().out
    assert "--two-stems=vocals" in out
    assert separate_bgm.build_command("spleeter", wav, tmp_path)[:2] == ["spleeter", "separate"]
    with pytest.raises(ValueError):
        separate_bgm.build_command("nope", wav, tmp_path)


def test_mem_available_parses_meminfo(tmp_path: Path):
    meminfo = tmp_path / "meminfo"
    meminfo.write_text("MemAvailable:    1048576 kB\n", encoding="utf-8")
    assert separate_bgm.mem_available_bytes(meminfo) == 1024**3
    assert separate_bgm.mem_available_bytes(tmp_path / "missing") is None
