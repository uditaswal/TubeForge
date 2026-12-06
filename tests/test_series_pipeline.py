import json

import numpy as np
import pytest

from scripts.series.episode_spec import caption_lines, load_episode, resolve_music
from scripts.series.make_voice import join_lines


@pytest.fixture
def episode(tmp_path):
    catalog = tmp_path / 'catalog.json'
    catalog.write_text(json.dumps({'tracks': [{'title': 'Quiet Flute'}, {'title': 'Battle'}, {'title': 'Ending'}]}))
    path = tmp_path / 'episode.json'
    spec = {'episode': 1, 'title': 'पहला', 'lines': ['पहली पंक्ति', 'दूसरी पंक्ति'],
            'captions': [['Pehli|pankti'], ['Doosri pankti']],
            'thumbnail': {'headline_devanagari': 'पहला', 'headline_roman': 'Pehla', 'still_id': 'a'},
            'stills': [{'id': 'a', 'prompt': 'A king', 'lines': [0, 1]}],
            'music': {'bed': 'flute', 'climax': 'battle', 'end_theme': 'ending'}}
    path.write_text(json.dumps(spec))
    return path, catalog, spec


def test_valid_spec_and_music(episode):
    path, catalog, _ = episode
    assert load_episode(path, catalog=catalog).music['bed']['title'] == 'Quiet Flute'
    with pytest.raises(ValueError, match='matched 0'):
        resolve_music('missing', catalog)
    with pytest.raises(ValueError, match='matched 2'):
        resolve_music('t', catalog)


def test_validation(episode):
    path, catalog, spec = episode
    for change, match in [({'lines': ['[whisper]', 'दूसरी']}, 'bracket'),
                          ({'captions': [['a' * 25], ['ok']]}, '24 characters'),
                          ({'stills': [{'id': 'a', 'prompt': 'x', 'lines': [0]}]}, 'uncovered')]:
        path.write_text(json.dumps({**spec, **change}))
        with pytest.raises(ValueError, match=match):
            load_episode(path, catalog=catalog)


def test_caption_and_voice_join():
    assert caption_lines('one|two') == ['one', 'two']
    audio, meta = join_lines([np.ones(10), np.ones(5)], 10, [0.2], 0.3)
    assert meta == {'rate': 10, 'starts': [0, 1.2], 'dur': 2.0, 'voice_end': 1.7}
    assert np.all(audio[10:12] == 0) and np.all(audio[-3:] == 0)


def test_thumbnail_devanagari(tmp_path):
    from PIL import Image, features
    from scripts.series.make_thumbnail import FONTS, render_thumbnail
    if not any(p.is_file() for p in FONTS) or not features.check_feature('raqm'):
        pytest.skip('Noto Devanagari or RAQM unavailable')
    source = tmp_path / 'still.png'
    Image.new('RGB', (100, 160), 'navy').save(source)
    result = render_thumbnail(source, 'क्षत्रिय', 1, (160, 90))
    assert result.size == (160, 90)
    assert len(set(result.getdata())) > 2


def test_run_episode_plan_lists_every_stage_and_skips_nothing_on_an_empty_folder(tmp_path, monkeypatch, capsys):
    import json
    import shutil
    from pathlib import Path
    from scripts.series import run_episode

    src = Path(__file__).resolve().parents[1] / "config/series/mahabharata/ep01.json"
    folder = tmp_path / "ep01"
    folder.mkdir()
    shutil.copy(src, folder / "episode.json")
    assert run_episode.main([str(folder), "--plan"]) == 0
    printed = capsys.readouterr().out
    for stage in run_episode.STAGES:
        assert f"{stage}: would run" in printed
    assert not (folder / "report.json").exists()
