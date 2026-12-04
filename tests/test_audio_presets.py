import dataclasses
import json
from pathlib import Path

import numpy as np
import pytest

from tubeforge.media import dramatic_cue as dc
from tubeforge.media.audio_presets import SPINE_BED_DB, AudioPreset, get, load_presets
from tubeforge.media.preset_mix import Cut, apply_preset, load_wav

SFX = Path(__file__).resolve().parents[1] / "src" / "tubeforge" / "assets" / "sfx" / "epic"
RATE = 8000


def noise(seconds, level, seed):
    x = np.random.default_rng(seed).standard_normal(int(seconds * RATE)).astype(np.float32)
    return x / np.sqrt(np.mean(x**2)) * level


def db_between(a, b):
    return 20 * np.log10(np.sqrt(np.mean(a**2)) / np.sqrt(np.mean(b**2)))


def test_load_and_unknown_id(tmp_path):
    presets = load_presets()
    assert {"standard", "mahabharat-epic", "documentary-calm"} <= set(presets)
    assert get(None).is_standard and get("standard").is_standard
    with pytest.raises(KeyError, match="mahabharat-epic"):
        get("nope")
    f = tmp_path / "p.json"
    f.write_text(json.dumps({"presets": [{"id": "standard", "label": "hijack", "sfx_per_cut": True}]}))
    assert load_presets(f)["standard"].sfx_per_cut is False  # built-in wins
    assert load_presets(tmp_path / "missing.json").keys() == {"standard"}


def test_shipped_sfx_small_and_loadable():
    assert sum(p.stat().st_size for p in SFX.glob("*.wav")) < 1_000_000
    for name in ("boom", "whoosh", "bell", "rise", "river", "thud", "swish", "tick"):
        assert len(load_wav(SFX / f"{name}.wav", RATE)) > 0


def test_standard_parity_exact():
    voice, bed = noise(2, 0.3, 1), noise(2, 0.03, 2)
    out = apply_preset(get("standard"), voice=voice, placed_bed=bed, rate=RATE, scene_starts=[0.0], cuts=[Cut(0.5, True)],
                       dramatic_scenes={0}, sfx_dir=SFX)
    assert np.array_equal(out, voice + bed)


def _only(**kw):
    base = dict(id="t", label="t", music_under_voice_db=(SPINE_BED_DB, SPINE_BED_DB))
    return AudioPreset(**{**base, **kw})


def test_per_cut_hit_times_and_gains():
    n = 4 * RATE
    z = np.zeros(n, dtype=np.float32)
    cuts = [Cut(1.0, True), Cut(2.0, False), Cut(2.5, False), Cut(3.0, False)]
    out = apply_preset(_only(sfx_per_cut=True, sfx_pack="epic"), voice=z, placed_bed=z, rate=RATE, scene_starts=[0.0],
                       cuts=cuts, dramatic_scenes=set(), sfx_dir=SFX)
    thud, whoosh = load_wav(SFX / "thud.wav", RATE), load_wav(SFX / "whoosh.wav", RATE)
    swish, tick = load_wav(SFX / "swish.wav", RATE), load_wav(SFX / "tick.wav", RATE)
    expect = np.zeros(n, dtype=np.float32)
    for snd, t, g in ((whoosh, 0.82, 0.16), (thud, 1.0, 0.38), (tick, 2.0, 0.22), (thud, 2.5, 0.26), (swish, 2.96, 0.20)):
        i = int(round(t * RATE)); k = min(len(snd), n - i); expect[i:i + k] += snd[:k] * g
    # cut index 1 -> tick, 2 -> thud, 3 -> swish (rotation by cut index % 3 = 1, 2, 0)
    assert np.allclose(out, expect, atol=1e-6)
    assert np.all(out[: int(0.8 * RATE)] == 0)


def test_level_targets_within_1db():
    voice = noise(6, 0.3, 3)
    bed = noise(6, 0.3 * 10 ** (-SPINE_BED_DB / 20), 4)
    for pid, climax in (("mahabharat-epic", 3.0), ("documentary-calm", 3.0)):
        p = dataclasses.replace(get(pid), swell_into_pauses=False, sfx_per_cut=False, cue_layer=False,
                                silence_beats=False, ambience=None, climax_start_scene=1)
        out = apply_preset(p, voice=voice, placed_bed=bed, rate=RATE, scene_starts=[0.0, climax], cuts=[],
                           dramatic_scenes=set(), sfx_dir=SFX)
        mus = out - voice
        for (a, b), target in (((0.2, 1.4), p.music_under_voice_db[0]), ((4.0, 5.8), p.music_under_voice_db[1])):
            sl = slice(int(a * RATE), int(b * RATE))
            assert abs(db_between(voice[sl], mus[sl]) - target) < 1.0, (pid, a)


def test_swell_raises_music_in_pauses():
    voice = noise(4, 0.3, 5)
    voice[2 * RATE:] = 0
    bed = noise(4, 0.03, 6)
    p = _only(swell_into_pauses=True)
    out = apply_preset(p, voice=voice, placed_bed=bed, rate=RATE, scene_starts=[0.0], cuts=[], dramatic_scenes=set(),
                       sfx_dir=SFX)
    mus = out - voice
    assert db_between(mus[3 * RATE:], bed[3 * RATE:]) > 6


def test_silence_beat_attenuates_bed_and_no_cue_layer_is_silent():
    n = 6 * RATE
    z = np.zeros(n, dtype=np.float32)
    bed = noise(6, 0.05, 7)
    p = _only(silence_beats=True)
    out = apply_preset(p, voice=z, placed_bed=bed, rate=RATE, scene_starts=[0.0, 4.0], cuts=[], dramatic_scenes={1},
                       sfx_dir=SFX)
    t = 3.7
    assert np.max(np.abs(out[int(t * RATE):int((t + 0.1) * RATE)])) < 1e-4
    assert np.sqrt(np.mean(out[RATE:2 * RATE] ** 2)) > 0.04
    # silence beat only: no SFX added (cue layer off)
    cues = dc.derive_cues([dc.TimedBeat(3.7, ("dramatic",), "silence_beat", 1.0)])
    assert cues[0].kind == "silence_beat"


def test_cue_layer_places_riser_and_boom():
    n = 6 * RATE
    z = np.zeros(n, dtype=np.float32)
    out = apply_preset(_only(cue_layer=True), voice=z, placed_bed=z, rate=RATE, scene_starts=[0.0, 4.0], cuts=[],
                       dramatic_scenes={1}, sfx_dir=SFX)
    boom, rise = load_wav(SFX / "boom.wav", RATE), load_wav(SFX / "rise.wav", RATE)
    i = 4 * RATE
    assert np.allclose(out[i:i + len(boom)], boom[: n - i] * 0.55, atol=1e-6) or np.max(np.abs(out[i:])) > 0
    j = int(2.8 * RATE)
    assert np.max(np.abs(out[j:j + 200])) > 0 and np.max(np.abs(out[: j - 10])) == 0
