#!/usr/bin/env python3
"""Build a local, listening-only comparison of series music."""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
from pathlib import Path
import subprocess
from urllib.parse import quote, urlsplit

ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / 'config/series/mahabharata/ep01.json'
UNKNOWN = 'NOT VERIFIED'
GROUPS = ('Current tracks', 'Calm flute openings', 'Heroic or percussion', 'Closing stings', 'Added by hand')


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def local_file(base, name):
    path = (base / name).resolve()
    if not path.is_relative_to(base.resolve()) or not path.is_file():
        raise ValueError(f'Invalid or missing audio file: {name}')
    return path


def role_group(role):
    role = str(role or '').lower()
    if any(word in role for word in ('clos', 'sting', 'end', 'outro')):
        return GROUPS[3]
    if any(word in role for word in ('hero', 'percussion', 'battle', 'climax', 'epic')):
        return GROUPS[2]
    return GROUPS[1]


def load_items(data_root, spec_path=SPEC):
    data_root = Path(data_root)
    candidate_root = data_root / 'music/candidates'
    items = []
    catalog_root = data_root / 'music/mahabharata-intake'
    catalog = read_json(catalog_root / 'intake-catalog.json')['tracks']
    slots = read_json(spec_path)['music']
    for slot in ('bed', 'climax', 'end_theme'):
        matches = [track for track in catalog if slots[slot].casefold() in track['title'].casefold()]
        if len(matches) != 1:
            raise ValueError(f'{slot}: expected one catalog match for {slots[slot]!r}, found {len(matches)}')
        track = matches[0]
        items.append(dict(group=GROUPS[0], title=track['title'], artist=UNKNOWN,
                          licence=track.get('rights_status') or UNKNOWN, attribution_required=UNKNOWN,
                          credit_text=UNKNOWN, content_id_note=UNKNOWN, source_page='',
                          path=local_file(catalog_root, track['file']), key=f'current-{slot}'))
    for manifest in sorted(candidate_root.glob('*/candidate.json')):
        if manifest.parent.name == 'manual':
            continue
        item = read_json(manifest)
        item.update(group=role_group(item.get('role')), path=local_file(manifest.parent, item['file']),
                    key='candidate-' + manifest.parent.name)
        items.append(item)
    manual = candidate_root / 'manual'
    for path in sorted(manual.glob('*.mp3')):
        sidecar = path.with_suffix('.json')
        item = read_json(sidecar) if sidecar.exists() else {}
        item.update(group=GROUPS[4], path=local_file(manual, path.name), key='manual-' + path.stem)
        items.append(item)
    return items


def duration(path):
    result = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                             '-of', 'default=noprint_wrappers=1:nokey=1', str(path)],
                            check=True, capture_output=True, text=True)
    return float(result.stdout.strip())


def make_clip(item, out_audio):
    # Include the source path in the name to avoid collisions between similar slugs.
    digest = hashlib.sha256(str(item['path']).encode()).hexdigest()[:12]
    destination = out_audio / f"{digest}.mp3"
    if destination.exists():
        return destination
    seconds = duration(item['path'])
    start = 30 if seconds > 90 else 0
    clip_length = min(45, seconds - start)
    if clip_length <= 0:
        raise ValueError(f'Empty audio: {item["path"]}')
    fade_start = max(0, clip_length - 0.5)
    filters = f'loudnorm=I=-20:TP=-1.5:LRA=11,afade=t=in:st=0:d=0.5,afade=t=out:st={fade_start}:d=0.5'
    subprocess.run(['nice', '-n', '10', 'ffmpeg', '-nostdin', '-v', 'error', '-n',
                    '-ss', str(start), '-i', str(item['path']), '-t', '45', '-vn',
                    '-af', filters, '-codec:a', 'libmp3lame', '-b:a', '128k', str(destination)], check=True)
    return destination


def display(item, field):
    value = item.get(field)
    if field == 'attribution_required' and isinstance(value, bool):
        return 'yes' if value else 'no'
    return str(value) if value is not None and value != '' else UNKNOWN


def render_html(items, html_path):
    esc = lambda value: html.escape(str(value), quote=True)
    sections = []
    for group in GROUPS:
        cards = []
        for item in (i for i in items if i['group'] == group):
            relative = os.path.relpath(item['clip'], html_path.parent)
            url = quote(relative, safe='/')
            source = display(item, 'source_page')
            parsed = urlsplit(source)
            link = f'<a href="{esc(source)}" rel="noopener noreferrer">Source</a>' if parsed.scheme in ('http', 'https') and parsed.netloc else esc(source)
            fields = ''.join(f'<dt>{label}</dt><dd>{esc(display(item, key))}</dd>' for label, key in (
                ('Artist', 'artist'), ('Licence', 'licence'), ('Attribution required', 'attribution_required'),
                ('Exact credit text', 'credit_text'), ('Content ID note', 'content_id_note')))
            cards.append(f'<article><h3>{esc(display(item, "title"))}</h3><audio controls preload="none" src="{esc(url)}"></audio><dl>{fields}<dt>Source</dt><dd>{link}</dd></dl></article>')
        sections.append(f'<section><h2>{esc(group)}</h2>{"".join(cards) if cards else "<p>No tracks.</p>"}</section>')
    return '''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Music comparison</title><style>body{background:#0b1424;color:#e9eef7;font:16px/1.5 system-ui,sans-serif;margin:0 auto;padding:1.25rem;max-width:64rem}h1,h2,h3{line-height:1.2}section{margin:2rem 0}article{background:#18263b;border:1px solid #34445e;border-radius:12px;padding:1rem;margin:1rem 0}audio{width:100%;max-width:36rem}dl{display:grid;grid-template-columns:minmax(8rem,12rem) 1fr;gap:.3rem .8rem}dt{color:#b8c8dd}dd{margin:0;overflow-wrap:anywhere;white-space:pre-wrap}a{color:#9ed2ff}@media(max-width:450px){dl{display:block}dt{margin-top:.7rem}}</style></head><body><h1>Music comparison</h1><p>Listen for: mood match, flute tone, percussion energy, how it sounds under narration; credits are needed for CC BY tracks.</p>''' + ''.join(sections) + '</body></html>\n'


def build(data_root, out_audio, out_html, spec_path=SPEC):
    out_audio, out_html = Path(out_audio), Path(out_html)
    items = load_items(data_root, spec_path)
    out_audio.mkdir(parents=True, exist_ok=True)
    out_html.parent.mkdir(parents=True, exist_ok=True)
    for item in items:
        item['clip'] = make_clip(item, out_audio)
    # Never replace a pre-existing page, matching the no-overwrite audio policy.
    with out_html.open('x', encoding='utf-8') as page:
        page.write(render_html(items, out_html))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-root', type=Path, default=ROOT / 'data')
    parser.add_argument('--out-audio', type=Path)
    parser.add_argument('--out-html', type=Path)
    args = parser.parse_args()
    build(args.data_root, args.out_audio or args.data_root / 'proofs/music-compare',
          args.out_html or args.data_root / 'hosted/music-compare.html')


if __name__ == '__main__':
    main()
