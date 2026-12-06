import importlib.util
import json
import math
from pathlib import Path
import struct
import subprocess
import wave

import pytest

MODULE = Path(__file__).resolve().parents[1] / 'scripts/series/build_music_compare.py'
spec = importlib.util.spec_from_file_location('music_compare', MODULE)
compare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compare)


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding='utf-8')


def wav(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), 'wb') as audio:
        audio.setparams((1, 2, 8000, 8000, 'NONE', 'not compressed'))
        audio.writeframes(b''.join(struct.pack('<h', int(5000 * math.sin(2 * math.pi * 440 * i / 8000))) for i in range(8000)))


@pytest.fixture
def library(tmp_path):
    root = tmp_path / 'data'
    intake = root / 'music/mahabharata-intake'
    tracks = []
    for name in ('Bed', 'Climax', 'Ending'):
        filename = name + '.wav'
        wav(intake / filename)
        tracks.append({'title': 'Track ' + name, 'file': filename, 'rights_status': 'operator reports permission'})
    write_json(intake / 'intake-catalog.json', {'tracks': tracks})
    episode = tmp_path / 'ep.json'
    write_json(episode, {'music': {'bed': 'Bed', 'climax': 'Climax', 'end_theme': 'Ending'}})
    candidate = root / 'music/candidates/01-flute'
    wav(candidate / 'audio.wav')
    write_json(candidate / 'candidate.json', {'id': '01', 'title': 'Flute <one>', 'artist': 'Artist',
        'role': 'calm flute', 'file': 'audio.wav', 'licence': 'CC BY', 'attribution_required': True,
        'credit_text': 'Exact & credit', 'content_id_note': 'No claim known', 'source_page': 'https://example.org/track'})
    return root, episode


def test_manifest_and_current_tracks(library):
    root, episode = library
    items = compare.load_items(root, episode)
    assert [x['group'] for x in items] == [compare.GROUPS[0]] * 3 + [compare.GROUPS[1]]
    assert items[0]['title'] == 'Track Bed'
    assert items[3]['credit_text'] == 'Exact & credit'
    assert compare.role_group('heroic percussion') == compare.GROUPS[2]
    assert compare.role_group('closing sting') == compare.GROUPS[3]
    write_json(root / 'music/mahabharata-intake/intake-catalog.json', {'tracks': []})
    with pytest.raises(ValueError, match='expected one catalog match'):
        compare.load_items(root, episode)


def test_manual_sidecars_and_missing_fields(library):
    root, episode = library
    manual = root / 'music/candidates/manual'
    wav(manual / 'one.mp3')
    wav(manual / 'two.mp3')
    write_json(manual / 'one.json', {'title': 'Hand added', 'artist': 'Musician'})
    items = [x for x in compare.load_items(root, episode) if x['group'] == compare.GROUPS[4]]
    assert len(items) == 2
    assert compare.display(items[0], 'title') == 'Hand added'
    assert compare.display(items[0], 'licence') == 'NOT VERIFIED'
    assert compare.display(items[1], 'title') == 'NOT VERIFIED'
    assert compare.display(items[1], 'attribution_required') == 'NOT VERIFIED'


def test_build_page_and_real_clips_without_overwrite(library, tmp_path):
    root, episode = library
    out_audio = tmp_path / 'proofs/music-compare'
    out_html = tmp_path / 'hosted/music-compare.html'
    compare.build(root, out_audio, out_html, episode)
    page = out_html.read_text()
    assert all(group in page for group in compare.GROUPS)
    assert 'Flute &lt;one&gt;' in page and 'Exact &amp; credit' in page
    assert 'Attribution required</dt><dd>yes' in page
    assert 'preload="none"' in page and 'https://example.org/track' in page
    clips = list(out_audio.glob('*.mp3'))
    assert len(clips) == 4
    probe = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'a:0', '-show_entries',
        'stream=codec_name,bit_rate', '-of', 'json', str(clips[0])], capture_output=True, text=True, check=True)
    stream = json.loads(probe.stdout)['streams'][0]
    assert stream['codec_name'] == 'mp3' and int(stream['bit_rate']) == 128000
    clips[0].write_bytes(b'existing')
    with pytest.raises(FileExistsError):
        compare.build(root, out_audio, out_html, episode)
    assert clips[0].read_bytes() == b'existing'
    assert out_html.read_text() == page


def test_long_source_command_and_skip(monkeypatch, tmp_path):
    source = tmp_path / 'source.wav'
    wav(source)
    item = {'path': source}
    commands = []
    monkeypatch.setattr(compare, 'duration', lambda _: 91)
    monkeypatch.setattr(compare.subprocess, 'run', lambda command, **kwargs: commands.append(command))
    output = compare.make_clip(item, tmp_path)
    command = commands[0]
    assert command[:4] == ['nice', '-n', '10', 'ffmpeg']
    assert command[command.index('-ss') + 1] == '30'
    assert command[command.index('-t') + 1] == '45'
    assert 'loudnorm=I=-20' in command[command.index('-af') + 1]
    assert 'afade=t=out:st=44.5:d=0.5' in command[command.index('-af') + 1]
    output.write_bytes(b'keep')
    compare.make_clip(item, tmp_path)
    assert len(commands) == 1 and output.read_bytes() == b'keep'
