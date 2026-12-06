"""Register locally supplied music and its reviewed licence evidence."""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import math
import re
import shutil
import subprocess
from pathlib import Path

from scripts.series.episode_spec import ROOT

DEFAULT_ROOT = ROOT / 'data/music/licensed'
ALLOWLIST = {'CC0', 'CC-BY 4.0', 'CC-BY 3.0', 'Pixabay Content Licence', 'YouTube Audio Library'}
FIELDS = ('title', 'artist', 'source_url', 'licence', 'licence_url', 'commercial_use', 'content_id_note', 'verified_by', 'verified_on')


def slug_ok(value):
    return isinstance(value, str) and bool(re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', value))


def validate_evidence(row, track_id):
    if not isinstance(row, dict) or not slug_ok(track_id) or row.get('id') != track_id:
        raise ValueError('invalid track id or licence evidence')
    for field in FIELDS:
        if not isinstance(row.get(field), str) or not row[field].strip():
            raise ValueError(f'missing {field.replace("_", "-")}')
    try:
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', row['verified_on']):
            raise ValueError('invalid date format')
        datetime.date.fromisoformat(row['verified_on'])
    except ValueError as exc:
        raise ValueError('verified-on must be YYYY-MM-DD') from exc
    if row['commercial_use'] != 'yes':
        raise ValueError('commercial-use must be yes')
    if row['licence'] not in ALLOWLIST and row.get('licence_other_reviewed') is not True:
        raise ValueError('licence is not allowlisted; use --licence-other-reviewed for an operator-reviewed override')
    if row['licence'].startswith('CC-BY') and not str(row.get('attribution') or '').strip():
        raise ValueError('CC-BY licence requires attribution')
    filename = row.get('file')
    if not isinstance(filename, str) or not re.fullmatch(re.escape(track_id) + r'\.[a-zA-Z0-9]+', filename):
        raise ValueError('invalid registered audio filename')
    duration = row.get('duration_seconds')
    if type(duration) not in (int, float) or not math.isfinite(duration) or duration <= 0:
        raise ValueError('invalid track duration')
    if not isinstance(row.get('sha256'), str) or not re.fullmatch(r'[0-9a-f]{64}', row['sha256']):
        raise ValueError('invalid sha256')


def load_track(track_id, root=DEFAULT_ROOT):
    if not slug_ok(track_id):
        raise ValueError(f'invalid licensed track id: {track_id!r}')
    folder = Path(root) / track_id
    try:
        row = json.loads((folder / 'licence.json').read_text(encoding='utf-8'))
        validate_evidence(row, track_id)
        audio = folder / row['file']
        if not audio.is_file() or hashlib.sha256(audio.read_bytes()).hexdigest() != row['sha256']:
            raise ValueError('audio file missing or sha256 mismatch')
    except (OSError, ValueError, TypeError) as exc:
        raise ValueError(f'licensed track {track_id!r}: {exc}') from exc
    return {**row, 'path': str(audio.resolve())}


def register(file, root, **row):
    track_id = row['id']
    if not slug_ok(track_id):
        raise ValueError('id must be a lowercase hyphenated slug')
    file = Path(file)
    if not file.is_file() or not re.fullmatch(r'\.[a-zA-Z0-9]+', file.suffix):
        raise ValueError('input audio file must exist and have an extension')
    destination = Path(root) / track_id
    if destination.exists():
        raise ValueError(f'track already exists: {track_id}')
    # Validate all evidence before probing or writing anything.
    row.update(file=track_id + file.suffix.lower(), duration_seconds=1, sha256='0' * 64)
    validate_evidence(row, track_id)
    try:
        probe = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'json', str(file)], check=True, capture_output=True, text=True)
        row['duration_seconds'] = float(json.loads(probe.stdout)['format']['duration'])
    except (OSError, subprocess.CalledProcessError, KeyError, TypeError, ValueError) as exc:
        raise ValueError(f'cannot probe audio duration: {exc}') from exc
    row['sha256'] = hashlib.sha256(file.read_bytes()).hexdigest()
    validate_evidence(row, track_id)
    Path(root).mkdir(parents=True, exist_ok=True)
    destination.mkdir()  # exclusive: never reuse a slug
    with file.open('rb') as source, (destination / row['file']).open('xb') as target:
        shutil.copyfileobj(source, target)
    with (destination / 'licence.json').open('x', encoding='utf-8') as target:
        json.dump(row, target, indent=2, ensure_ascii=False, allow_nan=False)
    return row


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('file', nargs='?', type=Path)
    p.add_argument('--root', type=Path, default=DEFAULT_ROOT)
    p.add_argument('--list', action='store_true')
    p.add_argument('--show')
    for field in ('id', 'title', 'artist', 'source-url', 'licence', 'licence-url', 'attribution', 'commercial-use', 'content-id-note', 'verified-by', 'verified-on'):
        p.add_argument('--' + field)
    p.add_argument('--licence-other-reviewed', action='store_true')
    a = p.parse_args(argv)
    try:
        if a.list and not a.show and not a.file:
            for folder in sorted(a.root.iterdir()) if a.root.exists() else []:
                if folder.is_dir():
                    try:
                        row = load_track(folder.name, a.root)
                        print(f"{row['id']}\t{row['title']}\t{row['artist']}\t{row['licence']}")
                    except ValueError as exc:
                        print(f'{folder.name}\tINVALID: {exc}')
            return 0
        if a.show and not a.list and not a.file:
            print(json.dumps(load_track(a.show, a.root), indent=2, ensure_ascii=False))
            return 0
        if not a.file or a.list or a.show:
            raise ValueError('supply FILE to register, or use --list or --show ID')
        row = {key: getattr(a, key) for key in ('id', *FIELDS, 'attribution', 'licence_other_reviewed')}
        print(json.dumps(register(a.file, a.root, **row), indent=2, ensure_ascii=False))
        return 0
    except (ValueError, OSError) as exc:
        print(f'Error: {exc}', file=__import__('sys').stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
