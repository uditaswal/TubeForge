"""Music library: naming standard, signal analysis on synthetic tracks, tier-aware suggestions, the mix graph. No real audio needed."""
from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np
import pytest

from tubeforge.music_library import analysis, catalog, mix, naming

RATE = analysis.RATE


def tone(seconds, freqs, *, pulse_bpm=None, rate=RATE):
    t = np.arange(int(seconds * rate)) / rate
    wave = sum(np.sin(2 * np.pi * f * t) for f in freqs) / len(freqs) * 0.3
    if pulse_bpm:
        beat = 60 / pulse_bpm
        wave = wave * (0.25 + 0.75 * np.exp(-((t % beat) / beat) * 7))
    return wave.astype(np.float32)


def test_slug_and_standard_name_follow_the_pattern():
    assert naming.slug("Krishna_Leela_(Humming_&_Flute_Version)_BGM_01_Mahabharat") == "krishna-leela-humming-flute-version-01" or naming.slug("Krishna_Leela_(Humming_&_Flute_Version)_BGM_01_Mahabharat").startswith("krishna-leela-humming-flute")
    assert naming.slug("Bansuri flute Instrumental music - Royalty Free Indian Background Tracks - Yellow Tunes [RDUcN75oD-o]") == "bansuri-flute-indian"
    assert naming.code("yellowtunes") == "yellowtunes"
    name = naming.standard_name(source="starplus", subject="krishna-leela-flute", mood="playful", energy="medium", bpm=90.4, seconds=123.2, sha256="a1b2c3d4" * 8, suffix=".MP3")
    assert name == "starplus_krishna-leela-flute_playful_medium_090bpm_0123s_a1b2c3.mp3" and naming.is_standard(name)
    assert not naming.is_standard("Draupadi_Sad_BGM.mp3")


def test_analysis_finds_tempo_and_minor_mode():
    a_minor = [220.0, 261.63, 329.63]                          # A C E
    features = analysis.analyze(tone(40, a_minor, pulse_bpm=100))
    assert features.mode == "minor" and features.key.startswith("A") and 94 <= features.tempo_bpm <= 106
    assert features.texture == "pulse"


def test_analysis_calls_a_steady_drone_ambient_and_sees_fades_and_arcs():
    drone = tone(30, [110.0, 165.0])
    quiet_to_loud = drone * np.linspace(0.05, 1.0, len(drone)).astype(np.float32)
    f = analysis.analyze(quiet_to_loud)
    assert f.texture == "ambient" and f.tempo_bpm == 0.0 and f.arc == "builds"
    faded = drone * np.minimum(1, np.minimum(np.arange(len(drone)) / (4 * RATE), (len(drone) - np.arange(len(drone))) / (4 * RATE))).astype(np.float32)
    g = analysis.analyze(faded)
    assert g.fade_in and g.fade_out


def make(id_, tier, moods, **kw):
    base = dict(id=id_, file=f"{id_}.mp3", original_name=f"{id_}.mp3", title=id_, source="pixabay" if tier < 3 else "starplus", tier=tier, rights_note="", kind="music",
                duration=120.0, sha256=id_ * 8, moods=moods, energy="medium", use=["bed"])
    base.update(kw)
    return catalog.Track(**base)


def test_suggest_prefers_free_tiers_and_falls_back_to_murky_only_when_it_fits_better():
    free_calm, free_epic = make("aaaaaa", 1, ["calm"]), make("bbbbbb", 2, ["epic"])
    murky_sad = make("cccccc", 3, ["sad", "romantic"], characters=["karna"])
    tracks = [free_calm, free_epic, murky_sad]
    assert catalog.suggest(tracks, moods=["calm"])[0]["id"] == "aaaaaa"                             # free and matching wins
    assert catalog.suggest(tracks, moods=["sad", "romantic"])[0]["id"] == "cccccc"                  # nothing free fits: the murky track is the fallback
    assert catalog.suggest(tracks, moods=["sad"], allow_murky=False)[0]["id"] != "cccccc"
    assert catalog.suggest(tracks, moods=["calm"], character="karna")[0]["id"] == "cccccc"          # a story about Karna gets Karna's theme


def test_infer_query_reads_character_and_moods_from_the_story():
    q = catalog.infer_query("A tragic story of Karna's loneliness")
    assert q["character"] == "karna" and "sad" in q["moods"]
    assert "devotional" in catalog.infer_query("Where does Sanatan Dharma begin? the cosmos, the Himalaya")["moods"]


def test_a_track_can_be_laid_under_a_clip(tmp_path):
    clip, track, out = tmp_path / "clip.mp4", tmp_path / "bed.wav", tmp_path / "out.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=64x64:d=6", "-f", "lavfi", "-i", "sine=frequency=300:duration=6", "-shortest", "-c:v", "libx264",
                    "-c:a", "aac", str(clip)], check=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=180:duration=3", str(track)], check=True)
    mix.add_music(clip, track, out)                       # the track is shorter than the clip: it loops
    duration, has_audio = mix.probe(out)
    assert has_audio and abs(duration - 6.0) < 0.2
    assert "sidechaincompress" in mix.graph(6.0, has_audio=True) and "sidechaincompress" not in mix.graph(6.0, has_audio=True, duck=False)
    assert "[0:a]" not in mix.graph(6.0, has_audio=False)
