import json
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from scripts.series import add_licensed_track as registry, swap_music
from scripts.series.episode_spec import load_episode, resolve_music
from scripts.series.make_audio import plan_mix, write_music_credits
from scripts.series.qa_episode import music_licence_gate


@pytest.fixture
def setup(tmp_path):
    audio = tmp_path / 'source.wav'
    sf.write(audio, np.zeros(800, dtype=np.float32), 8000)
    catalog = tmp_path / 'catalog.json'
    catalog.write_text(json.dumps({'tracks': [{'title': x, 'file': x + '.wav', 'duration_seconds': 20} for x in ('Bed', 'Battle', 'End')]}))
    episode = tmp_path / 'episode.json'
    spec = {'episode': 1, 'title': 'Test', 'lines': ['one'], 'captions': [['one']],
            'stills': [{'id': 'a', 'prompt': 'one', 'lines': [0]}],
            'thumbnail': {'still_id': 'a', 'headline_devanagari': 'एक', 'headline_roman': 'one'},
            'music': {'bed': 'Bed', 'climax': 'Battle', 'end_theme': 'End'}}
    episode.write_text(json.dumps(spec))
    fields = dict(id='track', title='Title', artist='Artist', source_url='https://example.org/track', licence='CC0', licence_url='https://example.org/licence', attribution='', commercial_use='yes', content_id_note='none stated', verified_by='reviewer', verified_on='2026-12-06', licence_other_reviewed=False)
    return audio, tmp_path / 'registry', catalog, episode, fields


@pytest.mark.parametrize('field', ['title', 'artist', 'source_url', 'licence', 'licence_url', 'commercial_use', 'content_id_note', 'verified_by', 'verified_on'])
def test_missing_fields_refused(setup, field):
    audio, root, _, _, fields = setup
    fields[field] = ''
    with pytest.raises(ValueError, match='missing'):
        registry.register(audio, root, **fields)
    assert not root.exists()


@pytest.mark.parametrize('change', [{'commercial_use': 'no'}, {'commercial_use': 'unknown'}, {'licence': 'CC-BY 4.0'}, {'licence': 'mystery'}, {'verified_on': 'invalid'}])
def test_bad_evidence_refused(setup, change):
    audio, root, _, _, fields = setup
    fields.update(change)
    with pytest.raises(ValueError):
        registry.register(audio, root, **fields)
    assert not root.exists()


def test_registration_duplicate_and_override(setup):
    audio, root, _, _, fields = setup
    row = registry.register(audio, root, **fields)
    assert row['duration_seconds'] == pytest.approx(.1)
    assert registry.load_track('track', root)['title'] == 'Title'
    with pytest.raises(ValueError, match='already exists'):
        registry.register(audio, root, **fields)
    fields.update(id='original', licence='original grant', licence_other_reviewed=True)
    registry.register(audio, root, **fields)
    assert registry.load_track('original', root)['licence_other_reviewed'] is True


def test_plan_and_separate_output(setup, capsys):
    audio, root, catalog, episode, fields = setup
    registry.register(audio, root, **fields)
    args = [str(episode), '--root', str(root), '--catalog', str(catalog), '--bed', 'track', '--climax', 'track', '--end', 'track']
    original = episode.read_bytes()
    assert swap_music.main(args) == 0
    assert 'Bed, Bed.wav' in capsys.readouterr().out
    assert episode.read_bytes() == original
    assert swap_music.main(args + ['--out', str(episode)]) == 1
    target = episode.parent / 'proposed.json'
    assert swap_music.main(args + ['--out', str(target)]) == 0
    assert json.loads(target.read_text())['music']['bed'] == {'licensed': 'track'}
    assert episode.read_bytes() == original


def test_string_resolution_and_licence_gate(setup):
    audio, root, catalog, episode, fields = setup
    ep = load_episode(episode, catalog=catalog, licensed_root=root)
    assert ep.music['bed'] == resolve_music('Bed', catalog)
    assert plan_mix(ep, {'starts': [0], 'voice_end': 1, 'dur': 2})['tracks']['bed']['file'].endswith('mahabharata-intake/Bed.wav')
    assert music_licence_gate(ep)['status'] == 'NOTE'
    registry.register(audio, root, **fields)
    spec = json.loads(episode.read_text())
    spec['music'] = {slot: {'licensed': 'track'} for slot in spec['music']}
    episode.write_text(json.dumps(spec))
    ep = load_episode(episode, catalog=catalog, licensed_root=root)
    assert music_licence_gate(ep)['status'] == 'PASS'
    assert plan_mix(ep, {'starts': [0], 'voice_end': 1, 'dur': 2})['tracks']['bed']['file'] == str((root / 'track/track.wav').resolve())
    (episode.parent / 'work').mkdir()
    write_music_credits(ep)
    assert 'No attribution required' in (episode.parent / 'credits.txt').read_text()
    assert json.loads((episode.parent / 'work/music.json').read_text())['music'][0]['artist'] == 'Artist'
    (root / 'track/licence.json').unlink()
    ep = load_episode(episode, catalog=catalog, licensed_root=root, allow_invalid_licensed=True)
    assert music_licence_gate(ep)['status'] == 'FAIL'


def test_cli_listing_and_protected_outputs(setup, capsys):
    audio, root, catalog, episode, fields = setup
    flags = []
    for key, value in fields.items():
        if key != 'licence_other_reviewed':
            flags.extend(['--' + key.replace('_', '-'), value])
    assert registry.main([str(audio), '--root', str(root), *flags]) == 0
    assert registry.main(['--root', str(root), '--list']) == 0
    assert registry.main(['--root', str(root), '--show', 'track']) == 0
    assert 'Title' in capsys.readouterr().out
    args = [str(episode), '--root', str(root), '--catalog', str(catalog), '--bed', 'track', '--climax', 'track', '--end', 'track']
    for target in ('final.mp4', 'final.wav', 'work/proposed.json', 'qa/proposed.json'):
        assert swap_music.main(args + ['--out', str(episode.parent / target)]) == 1


def test_mixed_slots_and_tampered_evidence(setup):
    audio, root, catalog, episode, fields = setup
    registry.register(audio, root, **fields)
    spec = json.loads(episode.read_text())
    spec['music']['bed'] = {'licensed': 'track'}
    episode.write_text(json.dumps(spec))
    ep = load_episode(episode, catalog=catalog, licensed_root=root)
    assert music_licence_gate(ep)['status'] == 'NOTE'
    licence = root / 'track/licence.json'
    row = json.loads(licence.read_text())
    row['commercial_use'] = 'no'
    licence.write_text(json.dumps(row))
    ep = load_episode(episode, catalog=catalog, licensed_root=root, allow_invalid_licensed=True)
    assert music_licence_gate(ep)['status'] == 'FAIL'
