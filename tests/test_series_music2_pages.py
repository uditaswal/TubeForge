import json
from html.parser import HTMLParser

import pytest

from scripts.series.build_music2_pages import build


class AudioParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.audio = []

    def handle_starttag(self, tag, attrs):
        if tag == 'audio':
            self.audio.append(dict(attrs))


@pytest.fixture
def manifest(tmp_path):
    track = dict(id='one', title='<script>alert(1)</script>', artist='artist', licence='CC', licence_url='https://example.org/licence', source_url='https://example.org', credit_required=True, credit_text='credit', content_id_note='clear', verified_by='reviewer', verified_on='today', role='bed', clip='music2/clips/a.mp3', clip_note='excerpt', loop=True, clip_lufs=-20, clip_true_peak_dbtp=-2, used_in_episodes=[1], duration_s=5)
    second = dict(track, id='two', title='Second', clip='music2/clips/b.mp3', loop=False)
    ep = dict(episode=1, title='Episode', current='music2/current.mp3', new='music2/new.mp3', summary='summary', segments=[dict(start_s=0, end_s=10, track='one', role='bed')], hits=[dict(time_s=5, why='cue')], sting=None, tracks_used=['one'], duration_s=10, current_measure=dict(lufs=-15, true_peak_dbtp=-2, note='note'), new_measure=dict(lufs=-14, true_peak_dbtp=-1), intelligibility=dict(clean_voice_similarity=.9, final_mix_similarity=.8, drop=.1), credits='credits')
    full = dict(current=dict(file='music2/full-current.mp3', duration_s=10, lufs=-15, true_peak_dbtp=-2), new=dict(file='music2/full-new.mp3', duration_s=10, lufs=-14, true_peak_dbtp=-1))
    obj = dict(generated='today', gap_s=1, tracks=[track, second], episodes=[ep], full_story=full)
    path = tmp_path / 'manifest.json'
    path.write_text(json.dumps(obj))
    return path, obj


def test_pages_and_escaping(manifest, tmp_path):
    path, obj = manifest
    out = tmp_path / 'out'
    build(path, out)
    music = (out / 'music-six.html').read_text()
    story = (out / 'story-audio-compare.html').read_text()
    assert '&lt;script&gt;alert(1)&lt;/script&gt;' in music
    assert '<script>alert(1)</script>' not in music
    assert 'name="viewport"' in music and 'name="viewport"' in story
    assert 'NOT VERIFIED' not in music
    p = AudioParser()
    p.feed(music + story)
    assert {a['src'] for a in p.audio} == {'music2/clips/a.mp3', 'music2/clips/b.mp3', 'music2/current.mp3', 'music2/new.mp3', 'music2/full-current.mp3', 'music2/full-new.mp3'}
    assert [a['src'] for a in p.audio if 'loop' in a] == ['music2/clips/a.mp3']
    obj['tracks'][0]['verified_by'] = 'NOT VERIFIED'
    path.write_text(json.dumps(obj))
    build(path, tmp_path / 'other')
    assert (tmp_path / 'other/music-six.html').read_text().count('>NOT VERIFIED</span>') == 1


@pytest.mark.parametrize('existing', ['music-six.html', 'story-audio-compare.html'])
def test_refuses_either_existing_page(manifest, tmp_path, existing):
    path, _ = manifest
    out = tmp_path / 'out'
    out.mkdir()
    (out / existing).write_text('keep')
    with pytest.raises(FileExistsError):
        build(path, out)
    assert list(out.iterdir()) == [out / existing]
    assert (out / existing).read_text() == 'keep'
