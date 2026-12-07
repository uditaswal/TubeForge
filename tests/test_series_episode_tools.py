import json
import struct

import pytest

from scripts.series import check_stills, make_import_manifest


def _png(path, w, h):
    path.write_bytes(b'\x89PNG\r\n\x1a\n' + struct.pack('>I', 13) + b'IHDR' + struct.pack('>II', w, h) + b'\x08\x02\x00\x00\x00')


def test_check_stills_flags_wrong_shape(tmp_path):
    (tmp_path / 'stills').mkdir()
    _png(tmp_path / 'stills/s1.png', 941, 1672)
    assert check_stills.main([str(tmp_path)]) == 0
    _png(tmp_path / 'stills/s2.png', 1051, 1496)
    assert check_stills.main([str(tmp_path)]) == 1


def test_manifest_built_and_not_overwritten(tmp_path):
    s = tmp_path / 'series'
    (s / 'ep07').mkdir(parents=True)
    (s / 'ep07_music2').mkdir()
    (s / 'ep07/final.mp4').write_bytes(b'x')
    (s / 'ep07/episode.json').write_text(json.dumps({'title': 'T', 'source': 'S'}))
    (s / 'ep07_music2/credits.txt').write_text('c')
    out = tmp_path / 'm.json'
    assert make_import_manifest.main([str(s), '7', '--out', str(out), '--date', '2026-12-07']) == 0
    v = json.loads(out.read_text())['videos'][0]
    assert v['title'].endswith('भाग 7: T') and v['path'].endswith('ep07/final.mp4')
    with pytest.raises(SystemExit):
        make_import_manifest.main([str(s), '7', '--out', str(out)])
