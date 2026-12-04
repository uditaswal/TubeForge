import json
from pathlib import Path
import subprocess
import sys

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'save_audio.py'


def run(root, metadata, *files):
    return subprocess.run([sys.executable, str(SCRIPT), '--root', str(root), '--metadata', str(metadata),
                           *map(str, files)], text=True, capture_output=True)


def test_intake_registers_audio_and_remuxes_mp4_idempotently(tmp_path):
    mp3, mp4 = tmp_path / 'A Modern Mantra.mp3', tmp_path / 'vidssave.com The Child In Us 128KBPS.mp4'
    for path in (mp3, mp4):
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi', '-i', 'sine=frequency=440:duration=0.2',
                        '-y', str(path)], check=True)
    root, metadata = tmp_path / 'music', tmp_path / 'tracked.json'
    result = run(root, metadata, mp3, mp4)
    assert result.returncode == 0, result.stderr
    picker = json.loads((root / 'catalog.json').read_text())
    library = json.loads((root / 'library.json').read_text())['tracks']
    tracked = json.loads(metadata.read_text())['tracks']
    assert {r['name'] for r in picker} == {'A Modern Mantra', 'The Child In Us'}
    assert all(r['publishing_allowed'] is None and not r['license_name'] for r in picker)
    assert {r['sha256'] for r in library} == {r['sha256'] for r in tracked}
    assert all(Path(r['path']).is_file() for r in picker)
    assert next(Path(r['path']).suffix for r in picker if r['name'] == 'The Child In Us') == '.m4a'
    before = {p: p.read_bytes() for p in (root / 'catalog.json', root / 'library.json', metadata)}
    again = run(root, metadata, mp3, mp4)
    assert again.returncode == 0 and again.stdout.count('Already registered') == 2
    assert all(p.read_bytes() == value for p, value in before.items())


def test_rejects_invalid_audio_without_changing_existing_catalog(tmp_path):
    root, metadata = tmp_path / 'music', tmp_path / 'tracked.json'
    root.mkdir()
    original = '[{"name":"existing"}]'
    (root / 'catalog.json').write_text(original)
    broken = tmp_path / 'broken.mp3'
    broken.write_bytes(b'not audio')
    result = run(root, metadata, broken)
    assert result.returncode != 0
    assert (root / 'catalog.json').read_text() == original
    assert not metadata.exists()
