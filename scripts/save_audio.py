#!/usr/bin/env python3
"""Register supplied music locally without AI or full-library signal analysis."""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

SUPPORTED = {'.mp3', '.wav', '.m4a', '.aac', '.flac', '.ogg', '.mp4'}


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def probe(path: Path) -> float:
    result = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'a:0', '-show_entries',
                             'stream=codec_type:format=duration', '-of', 'json', str(path)],
                            capture_output=True, text=True, check=True)
    data = json.loads(result.stdout)
    duration = float(data['format']['duration'])
    if duration <= 0 or not data.get('streams'):
        raise ValueError(f'{path.name}: no usable audio stream')
    return duration


def load(path: Path, default):
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.audio-index-', suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(data, stream, ensure_ascii=False, indent=1)
            stream.write('\n')
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def display_name(path: Path) -> str:
    name = re.sub(r'^vidssave\.com\s*', '', path.stem, flags=re.I)
    name = re.sub(r'\s+\d+KBPS\s*$', '', name, flags=re.I).strip()
    if not name or len(name) > 200:
        raise ValueError('audio name must be between 1 and 200 characters')
    return name


def save(files: list[Path], root: Path, metadata: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    with (root / '.save-audio.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        picker_path, library_path = root / 'catalog.json', root / 'library.json'
        intake_path = root / 'operator-audio-catalog.json'
        picker = load(picker_path, [])
        library = load(library_path, {'schema_version': 1, 'root': str(root), 'duplicates': [], 'tracks': []})
        intake = load(intake_path, {'schema_version': 1, 'description': 'Operator-supplied audio; rights and scene suitability unverified.', 'tracks': []})
        tracked = load(metadata, {'schema_version': 1, 'root': 'data/music', 'duplicates': [], 'tracks': []})
        if not isinstance(picker, list) or any(not isinstance(v.get('tracks'), list) for v in (library, intake, tracked)):
            raise ValueError('unexpected catalog format; no indexes changed')
        for source in files:
            if not source.is_file() or source.suffix.lower() not in SUPPORTED:
                raise ValueError(f'unsupported or missing file: {source}')
            original_hash = digest(source)
            existing = next((r for r in intake['tracks'] if r.get('source_sha256') == original_hash), None)
            if existing:
                path = root / existing['file']
                if not path.is_file() or digest(path) != existing['sha256']:
                    raise ValueError(f'existing entry for {source.name} is missing or changed')
                sha = existing['sha256']
                if not (any(r.get('checksum_sha256') == sha for r in picker)
                        and any(r.get('sha256') == sha for r in library['tracks'])
                        and any(r.get('sha256') == sha for r in tracked['tracks'])):
                    raise ValueError(f'existing entry for {source.name} is missing from a catalog')
                print(f'Already registered: {existing["title"]}')
                continue
            name = display_name(source)
            suffix = '.m4a' if source.suffix.lower() == '.mp4' else source.suffix.lower()
            with tempfile.TemporaryDirectory(prefix='.save-audio-', dir=root) as tmp:
                staged = Path(tmp) / ('audio' + suffix)
                if source.suffix.lower() == '.mp4':
                    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(source), '-map', '0:a:0',
                                    '-vn', '-c:a', 'copy', str(staged)], check=True)
                else:
                    shutil.copyfile(source, staged)
                duration = probe(staged)
                sha = digest(staged)
                same_name = next((r for r in picker if r.get('name', '').casefold() == name.casefold()), None)
                if same_name and same_name.get('checksum_sha256') != sha:
                    raise ValueError(f'catalog already contains the name {name!r}; refusing to overwrite')
                if any(r.get('sha256') == sha for r in library['tracks']) and not same_name:
                    raise ValueError(f'{source.name}: audio already present in library; inspect existing record')
                if any(r.get('id') == sha[:6] and r.get('sha256') != sha for r in library['tracks'] + tracked['tracks']):
                    raise ValueError(f'{source.name}: short ID collision')
                rel = Path('operator-supplied') / (sha + suffix)
                destination = root / rel
                destination.parent.mkdir(parents=True, exist_ok=True)
                if destination.exists():
                    if digest(destination) != sha:
                        raise ValueError(f'destination collision: {destination}')
                else:
                    os.replace(staged, destination)
            rights = 'operator-supplied audio; licence and publication rights not verified'
            track = {'id': sha[:6], 'file': str(rel), 'original_name': source.name, 'title': name, 'source': 'misc',
                     'tier': 2, 'rights_note': rights, 'kind': 'music', 'duration': round(duration, 3), 'sha256': sha,
                     'moods': [], 'characters': [], 'instruments': [], 'genres': [], 'energy': 'medium', 'tempo_bpm': 0.0,
                     'key': '', 'mode': '', 'texture': '', 'arc': '', 'brightness': '', 'use': [], 'source_url': '',
                     'attribution_required': False, 'attribution': '',
                     'tags_basis': 'not analysed or listening-reviewed; tempo and energy are placeholders', 'features': {}}
            entry = {'name': name, 'path': str(destination), 'checksum_sha256': sha, 'source_url': '', 'license_name': '',
                     'license_url': '', 'attribution_required': False, 'attribution': '', 'publishing_allowed': None,
                     'duration_seconds': duration, 'themes': [], 'theme_basis': 'not listening-reviewed', 'collection': 'operator-supplied'}
            provenance = {'title': name, 'file': str(rel), 'sha256': sha, 'source_sha256': original_hash,
                          'original_name': source.name, 'duration_seconds': duration, 'kind': 'music', 'rights_status': rights}
            if not same_name:
                picker.append(entry)
            if not any(r.get('sha256') == sha for r in library['tracks']):
                library['tracks'].append(track)
            if not any(r.get('sha256') == sha for r in tracked['tracks']):
                tracked['tracks'].append(track)
            intake['tracks'].append(provenance)
            # Save the deduplication index last, so an interrupted intake never looks complete.
            for path, data in ((picker_path, picker), (library_path, library), (metadata, tracked), (intake_path, intake)):
                write_json(path, data)
            print(f'Saved: {name} ({sha[:6]}, {duration:.1f}s)')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('files', nargs='+', type=Path)
    parser.add_argument('--root', type=Path, default=Path('data/music'))
    parser.add_argument('--metadata', type=Path, default=Path('config/music-library.json'))
    args = parser.parse_args()
    try:
        save(args.files, args.root, args.metadata)
    except (ValueError, OSError, KeyError, subprocess.SubprocessError) as error:
        parser.exit(1, f'Audio intake failed: {error}\n')


if __name__ == '__main__':
    main()
