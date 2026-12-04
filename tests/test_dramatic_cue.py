import numpy as np
import pytest

from tubeforge.media.dramatic_cue import DramaticCue, TimedBeat, derive_cues, ducking_envelope


def test_derive_cues_uses_only_explicit_dramatic_beats_and_sorts_by_time():
    beats = [
        TimedBeat(3.0, ("dramatic",), "silence_beat", 0.75),
        TimedBeat(1.0, ("quiet",)),
        TimedBeat(0.5, ("dramatic", "reveal"), intensity=0.5),
        TimedBeat(2.0, ("dramatic",), "riser", 0.75),
        TimedBeat(4.0, ("dramatic",), "bgm_duck", 0.25),
        TimedBeat(5.0, ("dramatic",), intensity=0),
    ]

    assert derive_cues(beats) == [
        DramaticCue(0.5, "bgm_duck", 0.5),
        DramaticCue(0.5, "impact", 0.5),
        DramaticCue(2.0, "bgm_duck", 0.75),
        DramaticCue(2.0, "riser", 0.75),
        DramaticCue(3.0, "silence_beat", 0.75),
        DramaticCue(4.0, "bgm_duck", 0.25),
    ]


def test_brand_stinger_is_opt_in_and_shared_anchors_keep_the_strongest_cue():
    beats = [
        TimedBeat(2.0, ("dramatic",), intensity=0.25),
        TimedBeat(2.0, ("dramatic",), intensity=0.8),
        TimedBeat(2.0, ("dramatic",), "riser", 0.5),
    ]

    assert derive_cues(beats, include_brand_stinger=True) == [
        DramaticCue(2.0, "bgm_duck", 0.8),
        DramaticCue(2.0, "impact", 0.8),
        DramaticCue(2.0, "riser", 0.5),
        DramaticCue(2.0, "stinger", 0.8),
    ]
    assert derive_cues([TimedBeat(0)], include_brand_stinger=True) == []


@pytest.mark.parametrize(("time_s", "intensity"), [(-1, 1), (float("inf"), 1), (0, 1.1), (0, float("nan"))])
def test_invalid_dramatic_beat_values(time_s, intensity):
    with pytest.raises(ValueError):
        derive_cues([TimedBeat(time_s, ("dramatic",), intensity=intensity)])


def test_envelope_reaches_the_scaled_target_at_the_cue_and_recovers():
    gain = ducking_envelope([DramaticCue(0.2, "bgm_duck", 0.5)], 100, 100)
    target = 10 ** (-4 / 20)

    assert gain[[11, 12, 16, 20, 32, 47, 62, 99]] == pytest.approx(
        [1, 1, (1 + target) / 2, target, target, (target + 1) / 2, 1, 1]
    )
    assert gain.dtype == np.float32


def test_overlapping_envelopes_take_minimum_with_a_clipped_start_and_end():
    duck = DramaticCue(0, "bgm_duck", 1)
    silence = DramaticCue(0.2, "silence_beat", 1)
    gain = ducking_envelope([silence, duck], 25, 100)

    np.testing.assert_array_equal(
        gain,
        np.minimum(ducking_envelope([duck], 25, 100), ducking_envelope([silence], 25, 100)),
    )
    assert gain[0] == pytest.approx(10 ** (-8 / 20))
    assert gain[20:].tolist() == [0] * 5


def test_envelope_ignores_sound_effects_and_out_of_range_cues():
    cues = [DramaticCue(0, "impact", 1), DramaticCue(0.1, "stinger", 1), DramaticCue(0.2, "bgm_duck", 1)]

    np.testing.assert_array_equal(ducking_envelope(cues, 20, 100), np.ones(20))
    assert ducking_envelope([], 0, 100).size == 0


@pytest.mark.parametrize(("sample_count", "rate"), [(-1, 100), (20, 0)])
def test_envelope_rejects_invalid_sample_geometry(sample_count, rate):
    with pytest.raises(ValueError):
        ducking_envelope([], sample_count, rate)
