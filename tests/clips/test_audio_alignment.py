"""Distinct, consistent audio evidence is required for a clock correction."""
import numpy as np
import pytest
from tubeforge.clips.media.audio_alignment import estimate_start

RATE=2000


def distinctive(seconds=40):
    return np.random.default_rng(20261125).normal(0,.08,int(seconds*RATE))


@pytest.mark.parametrize('shift',[0,-2.375,1.417])
def test_three_anchors_recover_gain_noise_and_clock_shift_within_a_frame(shift):
    full=distinctive();actual=15+shift
    part=full[round(actual*RATE):round((actual+8)*RATE)]*.7
    part+=np.random.default_rng(7).normal(0,.002,len(part))
    result=estimate_start(full,part,15,sample_rate=RATE,search_seconds=4)
    assert result['accepted'] and abs(result['start_seconds']-actual)<=1/30
    assert result['reason']==('aligned' if shift==0 else 'confident-shift')
    assert len(result['probes'])==3


def test_silence_does_not_move_the_existing_map():
    result=estimate_start(np.zeros(RATE*40),np.zeros(RATE*8),15,sample_rate=RATE,search_seconds=4)
    assert not result['accepted'] and result['start_seconds']==15
    assert result['reason']=='silent-or-constant-audio'


def test_repeated_music_does_not_choose_an_arbitrary_cycle():
    motif=np.random.default_rng(2).normal(0,.1,RATE)
    full=np.tile(motif,40);part=full[15*RATE:23*RATE]
    result=estimate_start(full,part,15.3,sample_rate=RATE,search_seconds=4)
    assert not result['accepted'] and result['start_seconds']==15.3
    assert result['reason']=='ambiguous-match'


def test_unrelated_audio_is_not_a_correction():
    result=estimate_start(distinctive(),np.random.default_rng(8).normal(0,.08,RATE*8),15,sample_rate=RATE,search_seconds=4)
    assert not result['accepted'] and result['start_seconds']==15
    assert result['reason']=='weak-match'


def test_drifting_anchors_do_not_justify_one_constant_offset():
    full=distinctive();part=full[15*RATE:23*RATE].copy()
    part[-2*RATE:]=full[22*RATE:24*RATE]
    result=estimate_start(full,part,15,sample_rate=RATE,search_seconds=4)
    assert not result['accepted'] and result['reason']=='inconsistent-anchors'
    assert result['start_seconds']==15


def test_short_samples_and_nonfinite_pcm_cannot_change_the_map():
    assert not estimate_start(distinctive(),np.zeros(RATE*2),15,sample_rate=RATE)['accepted']
    with pytest.raises(ValueError):estimate_start([float('nan')],[0],1,sample_rate=RATE)


@pytest.mark.parametrize('rate',[0,.25,float('inf'),float('nan')])
def test_invalid_sample_clocks_are_rejected(rate):
    with pytest.raises(ValueError):estimate_start([0],[0],1,sample_rate=rate)
