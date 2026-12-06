import numpy as np
from types import SimpleNamespace
from scripts.series.make_audio import build_bed, fade, place, plan_mix, shape_mix
from scripts.series.qa_episode import loudness_gate, parse_ebur128, probe_gates


def test_plan_uses_last_impact_and_track_offsets():
    ep = SimpleNamespace(data={'lines': ['a', 'b', 'c'], 'cues': [{'line': 1, 'kind': 'impact'}, {'line': 2, 'kind': 'impact'}], 'setting': 'river'}, music={k: {'file': k + '.mp3', 'duration_seconds': d} for k, d in [('bed', 91), ('climax', 100), ('end_theme', 100)]})
    plan = plan_mix(ep, {'starts': [0, 1, 2], 'voice_end': 2.5, 'dur': 3})
    assert plan['climax_line'] == 2 and plan['climax_start'] == .8
    assert [plan['tracks'][k]['offset'] for k in ('bed', 'climax', 'end_theme')] == [30, 0, 0]
    assert plan['river'] and plan['cues'][0]['time'] == 1


def test_array_placement_and_bed_tail():
    target = np.zeros(6, dtype=np.float32)
    place(target, np.array([1, 2, 3], dtype=np.float32), 2, -.5)
    assert target.tolist() == [2, 3, 0, 0, 0, 0]
    assert fade(np.ones(4), 2, 1, 1).tolist() == [0, 1, 1, 0]
    bed = build_bed(30, 10, np.zeros(30), np.zeros(30), np.ones(30), 1, 2)
    assert not bed[:20].any() and bed[25] > 0


def test_silence_cue_ducks_only_bed():
    voice = np.zeros(30, dtype=np.float32)
    bed = np.ones(30, dtype=np.float32)
    result = shape_mix(voice, bed, 10, [{'kind': 'silence', 'time': 1}], 1, 2)
    assert result[10] == 0 and result[20] > 0


def test_probe_gates_and_invalid_values():
    probe = {'streams': [{'codec_type': 'video', 'width': 1080, 'height': 1920, 'avg_frame_rate': '30/1'}, {'codec_type': 'audio', 'codec_name': 'aac'}], 'format': {'duration': '45'}}
    assert all(x['status'] == 'PASS' for x in probe_gates(probe).values())
    probe['streams'][0]['avg_frame_rate'] = '0/0'
    probe['format']['duration'] = 'nan'
    gates = probe_gates(probe)
    assert gates['frame_rate']['status'] == gates['duration']['status'] == 'FAIL'
    assert loudness_gate(-14, -1.5)['status'] == 'PASS'
    assert loudness_gate(-14, -1.49)['status'] == 'FAIL'
    assert loudness_gate(float('nan'), -2)['status'] == 'FAIL'


def test_parse_final_loudness_summary():
    text = 'Summary:\n I: -20 LUFS\n Peak: -4 dBFS\nSummary:\n I: -14.1 LUFS\n Peak: -1.8 dBFS'
    assert parse_ebur128(text) == (-14.1, -1.8)
