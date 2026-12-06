import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from scripts.series.make_stills import make_requests, plan_requests
from scripts.series.make_video import build_shots, build_caption_events, build_filter
from tubeforge.assets.image_catalog import ImageCatalog


def test_prompt_expands_all_characters_and_hashes():
    bible = {'style': 'Indian epic.', 'negative': ['text', 'columns'], 'characters': {'a': 'A hero', 'b': 'B queen'}}
    req = make_requests([{'id': 'one', 'prompt': '{a} meets {b} and {a}'}], bible)[0]
    assert req.prompt.startswith('Indian epic.')
    assert 'A hero meets B queen and A hero' in req.prompt
    assert 'Avoid: text, columns.' in req.prompt
    assert req.digest == hashlib.sha256(req.prompt.encode()).hexdigest()
    with pytest.raises(ValueError, match='unknown character'):
        make_requests([{'id': 'one', 'prompt': '{missing}'}], bible)


def test_plan_is_read_only_and_reuses_catalogue(tmp_path):
    bible = {'style': 'style', 'negative': ['text'], 'characters': {}}
    requests = make_requests([{'id': 'a', 'prompt': 'one'}, {'id': 'b', 'prompt': 'two'}, {'id': 'c', 'prompt': 'two'}], bible)
    cat = ImageCatalog(tmp_path / 'library')
    folder = tmp_path / 'stills'
    assert [s for _, s in plan_requests(requests, folder, cat)] == ['draw', 'draw', 'reuse']
    assert not cat.root.exists()
    source = tmp_path / 'source.png'
    Image.new('RGB', (8, 8)).save(source)
    cat.add(source, {'prompt': requests[0].prompt, 'model': 'codex'})
    assert [s for _, s in plan_requests(requests, folder, cat)] == ['reuse', 'draw', 'reuse']


def test_shots_cover_timeline_and_cycle_per_still():
    stills = [{'id': 'a', 'lines': [0, 1]}, {'id': 'b', 'lines': [2], 'crops': [[0, 0, .5], [0, 0, .8]]}]
    shots = build_shots(stills, [0, 4.8, 7.2], 9.6)
    assert [s['still'] for s in shots] == ['a', 'a', 'a', 'b']
    assert [s['beat_start'] for s in shots] == [True, False, True, True]
    assert shots[2]['crop'] == (.15, 0, .85)
    assert shots[-1]['crop'] == [0, 0, .8]
    assert shots[-1]['t'] + shots[-1]['dur'] == pytest.approx(9.6)
    with pytest.raises(ValueError, match='no crop'):
        build_shots([{'id': 'a', 'lines': [0], 'crops': [[0, 0, .5]]}], [0], 1)


def test_captions_fallback_and_graph(caplog):
    events = build_caption_events([['Ek raja|aaya', 'Phir gaya']], [0], 5)
    assert len(events) == 2 and events[0][2] == ['Ek raja', 'aaya']
    assert events[0][0] < events[0][1] <= events[1][0] < events[1][1]
    assert 'proportional caption split' in caplog.text
    shot = {'t': 0, 'dur': 5, 'still': 'a', 'crop': (0, 0, 1), 'beat_start': True}
    graph = build_filter([shot], events, living=True)
    assert 'split=2' in graph and 'vignette=' in graph and 'drawtext=' in graph
    with pytest.raises(ValueError, match='at most two'):
        build_caption_events([['a|b|c']], [0], 3)


def test_captions_use_measured_words():
    words = [SimpleNamespace(scene=0, word='hello', start=1.0, end=1.5, source='whisper'),
             SimpleNamespace(scene=0, word='world', start=2.0, end=2.5, source='whisper')]
    events = build_caption_events([['hello', 'world']], [0], 4, words)
    assert [(e[0], e[1]) for e in events] == [(1, 1.5), (2, 2.5)]
