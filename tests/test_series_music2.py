"""Focused tests for the second music pass: plan structure, anchors, the Discovery Hit loop and the fades (synthetic signals, no media files)."""
import json
import shutil
import subprocess

import numpy as np
import pytest

from scripts.series import make_audio_music2 as m
from scripts.series import music2_plans as plans

RATE = 8000
TIMES = {'D': 50.0, 'VE': 46.8, 'L': [0.0, 5.0, 10.0, 15.0, 20.0, 25.0, 30.0, 40.0]}


def test_anchor_resolution():
    assert m.resolve('0', TIMES) == 0
    assert m.resolve('L3-0.7', TIMES) == pytest.approx(14.3)
    assert m.resolve('L7+0.3', TIMES) == pytest.approx(40.3)
    assert m.resolve('VE+0.4', TIMES) == pytest.approx(47.2)
    assert m.resolve('D', TIMES) == 50
    with pytest.raises(ValueError):
        m.resolve('L3 minus 1', TIMES)


@pytest.mark.parametrize('episode', sorted(plans.PLANS))
def test_plan_changes_sit_on_line_starts_with_a_full_crossfade(episode):
    plan = plans.PLANS[episode]
    segments = plan['segments']
    assert segments[0]['start'] == '0'
    for previous, nxt in zip(segments, segments[1:]):
        start, end = m.resolve(nxt['start'], TIMES), m.resolve(previous['end'], TIMES)
        assert nxt['start'].startswith('L') and nxt['start'].endswith('-0.7')      # the incoming segment starts 0.7 s before a line
        assert end - start >= m.CROSSFADE - 1e-9                                      # and overlaps its predecessor by at least the crossfade
        assert abs((start + 0.7) - m.resolve(nxt['start'].split('-')[0], TIMES)) < 1e-9
    assert segments[-1]['end'] in ('D', 'VE+0.2', 'VE+0.4')


@pytest.mark.parametrize('episode', sorted(plans.PLANS))
def test_plan_uses_only_the_six_chosen_tracks_and_valid_references(episode):
    plan = plans.PLANS[episode]
    ids = {s['id'] for s in plan['segments']}
    seen = set()
    for seg in plan['segments']:
        assert seg['track'] in plans.TRACKS
        if isinstance(seg.get('src'), str):
            ref = seg['src'].split(':')[1]
            assert ref in seen and next(s for s in plan['segments'] if s['id'] == ref)['track'] == seg['track']
        seen.add(seg['id'])
    assert len(ids) == len(plan['segments'])
    for stem in plan.get('hits', []):
        assert stem['track'] == plans.STOMP and stem['at'].startswith('L')
    if plan['sting']:
        assert plan['sting']['track'] == plans.CURTAIN


def test_all_six_tracks_are_used_across_the_series():
    used = {s['track'] for p in plans.PLANS.values() for s in p['segments']} | {h['track'] for p in plans.PLANS.values() for h in p['hits']}
    used |= {p['sting']['track'] for p in plans.PLANS.values() if p['sting']}
    assert used == set(plans.TRACKS)


def test_discovery_hit_loop_is_continuous_and_periodic(monkeypatch):
    t = np.arange(round(4.4 * RATE)) / RATE
    base = (0.5 * np.sin(2 * np.pi * 220 * t) * np.linspace(0.2, 1, len(t))).astype(np.float32)
    monkeypatch.setattr(m, 'track_path', lambda track_id: 'unused')
    monkeypatch.setattr(m.ma, 'decode', lambda path, rate, offset=0, duration=None: base[: round(duration * rate)] if duration else base)
    loop = m.loop_discovery_hit(RATE, RATE * 20)
    assert len(loop) == RATE * 20 and np.isfinite(loop).all()
    steps = np.abs(np.diff(loop))
    assert steps.max() < 2 * np.abs(np.diff(base)).max()          # no click at any loop point
    period = len(base) - round(m.LOOP_CROSSFADE * RATE)
    assert np.allclose(loop[period + RATE:period + 2 * RATE], loop[2 * period + RATE:2 * period + 2 * RATE], atol=1e-4)


def test_fade_curves_keep_power_or_level():
    n = 1000
    up, down = m.edge_curve(n, 'power', True), m.edge_curve(n, 'power', False)
    assert np.allclose(up ** 2 + down ** 2, 1, atol=1e-5)
    lin_up, lin_down = m.edge_curve(n, 'linear', True), m.edge_curve(n, 'linear', False)
    assert np.allclose(lin_up + lin_down, 1, atol=1e-5)


def test_dropout_detector_flags_a_gap_in_steady_audio():
    t = np.arange(RATE * 6) / RATE
    x = (0.3 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
    assert m.dropouts(x, RATE) == 0
    x[RATE * 3:RATE * 3 + 320] = 0
    assert m.dropouts(x, RATE) > 0


def test_credits_text_contains_only_cc_by_blocks(monkeypatch):
    rows = {'a': {'licence': 'CC-BY 4.0', 'attribution': '"A" Kevin MacLeod (incompetech.com)\nLicensed under CC'},
            'b': {'licence': 'Pixabay Content Licence', 'attribution': None}}
    monkeypatch.setattr(m, 'load_track', lambda track_id, root: rows[track_id])
    text = m.credits_text(['a', 'b'])
    assert text.startswith('"A" Kevin MacLeod') and 'Pixabay' not in text and text.endswith('\n')
    assert m.credits_text(['b']) == ''



@pytest.mark.skipif(shutil.which('ffmpeg') is None or shutil.which('ffprobe') is None, reason='ffmpeg/ffprobe missing')
def test_mux_fit(tmp_path):
    video, wav, dst = (tmp_path / name for name in ('source.mp4', 'source.wav', 'final.mp4'))
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=size=64x64:rate=25:duration=1',
                    '-f', 'lavfi', '-i', 'sine=frequency=440:duration=1', '-c:v', 'mpeg4', '-c:a', 'aac',
                    '-shortest', str(video)], check=True)
    subprocess.run(['ffmpeg', '-v', 'error', '-i', str(video), '-vn', str(wav)], check=True)
    m.mux_fit(video, wav, dst, tmp_path)
    streams = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-show_streams', '-of', 'json', str(dst)],
                                        check=True, capture_output=True, text=True).stdout)['streams']
    assert sorted(s['codec_type'] for s in streams) == ['audio', 'video']
    with pytest.raises(FileExistsError):
        m.mux_fit(video, wav, dst, tmp_path)
