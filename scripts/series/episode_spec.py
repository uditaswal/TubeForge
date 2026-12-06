"""Validated, local episode contract. Line indexes are zero-based."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
CATALOG = ROOT / 'data/music/mahabharata-intake/intake-catalog.json'


def resolve_music(query: str, catalog: Path = CATALOG) -> dict[str, Any]:
    if not query or not query.strip():
        raise ValueError('music title substring must not be empty')
    try:
        data = json.loads(catalog.read_text(encoding='utf-8'))
    except FileNotFoundError as exc:
        raise ValueError(f'music catalogue missing: {catalog}') from exc
    rows = data.get('tracks', []) if isinstance(data, dict) else data
    if not isinstance(rows, list):
        raise ValueError('music catalogue must contain a tracks list')
    matches = [row for row in rows if isinstance(row, dict) and query.casefold() in str(row.get('title', '')).casefold()]
    if len(matches) != 1:
        raise ValueError(f'music title {query!r} matched {len(matches)} tracks; use a unique substring')
    return matches[0]


def caption_lines(phrase: str) -> list[str]:
    lines = [part.strip() for part in phrase.split('|')]
    if len(lines) > 2 or not all(lines) or any(len(line) > 24 for line in lines):
        raise ValueError(f'caption must have at most two nonempty displayed lines of at most 24 characters: {phrase!r}')
    return lines


@dataclass(frozen=True)
class Episode:
    directory: Path
    data: dict[str, Any]
    music: dict[str, dict[str, Any]]


def load_episode(path: str | Path, *, catalog: Path = CATALOG) -> Episode:
    path = Path(path)
    if path.is_dir():
        path = path / 'episode.json'
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise ValueError(f'cannot read episode spec {path}: {exc}') from exc
    if not isinstance(data, dict):
        raise ValueError('episode must be an object')
    number, title, lines = data.get('episode'), data.get('title'), data.get('lines')
    if type(number) is not int or number < 1 or not isinstance(title, str) or not title.strip():
        raise ValueError('episode must be a positive integer and title must be nonempty')
    if not isinstance(lines, list) or not lines or any(not isinstance(x, str) or not x.strip() for x in lines):
        raise ValueError('lines must be a nonempty list of narration strings')
    if any(re.search(r'[\[\]]', x) for x in lines):
        raise ValueError('narration lines cannot contain bracket notes')
    captions = data.get('captions')
    if not isinstance(captions, list) or len(captions) != len(lines):
        raise ValueError('captions must contain one phrase list per narration line')
    for phrases in captions:
        if not isinstance(phrases, list) or not phrases:
            raise ValueError('each narration line needs caption phrases')
        for phrase in phrases:
            if not isinstance(phrase, str):
                raise ValueError('caption phrases must be strings')
            caption_lines(phrase)
    stills = data.get('stills')
    if not isinstance(stills, list) or not stills:
        raise ValueError('stills must be a nonempty list')
    ids, covered = set(), set()
    for still in stills:
        if not isinstance(still, dict) or not isinstance(still.get('id'), str) or not re.fullmatch(r'[A-Za-z0-9_-]+', still['id']) or still['id'] in ids:
            raise ValueError('stills need unique safe IDs')
        ids.add(still['id'])
        if not isinstance(still.get('prompt'), str) or not still['prompt'].strip():
            raise ValueError('each still needs a prompt')
        indexes = still.get('lines')
        if not isinstance(indexes, list) or not indexes or any(type(i) is not int or not 0 <= i < len(lines) for i in indexes):
            raise ValueError('still line indexes must be zero-based and in range')
        if covered.intersection(indexes) or len(set(indexes)) != len(indexes):
            raise ValueError('each line must be covered by exactly one still')
        covered.update(indexes)
        crops = still.get('crops', [[0, 0, 1]])
        if not isinstance(crops, list) or not crops:
            raise ValueError('crops must be a nonempty list')
        for crop in crops:
            if not isinstance(crop, (list, tuple)) or len(crop) != 3 or any(type(x) not in (float, int) for x in crop):
                raise ValueError('crop must be [x, y, size]')
            x, y, size = crop
            if size <= 0 or x < 0 or y < 0 or x + size > 1 or y + size > 1:
                raise ValueError('crop window must fit within the still')
    if covered != set(range(len(lines))):
        raise ValueError(f'every line needs a still; uncovered: {sorted(set(range(len(lines))) - covered)}')
    thumb = data.get('thumbnail', {})
    if not isinstance(thumb, dict) or thumb.get('still_id') not in ids or any(not isinstance(thumb.get(k), str) or not thumb[k].strip() for k in ('headline_devanagari', 'headline_roman')):
        raise ValueError('thumbnail needs both headlines and an existing still_id')
    music = data.get('music', {})
    if not isinstance(music, dict) or any(not isinstance(music.get(k), str) for k in ('bed', 'climax', 'end_theme')):
        raise ValueError('music needs bed, climax and end_theme title substrings')
    resolved = {k: resolve_music(music[k], catalog) for k in ('bed', 'climax', 'end_theme')}
    for cue in data.get('cues', []):
        if not isinstance(cue, dict) or type(cue.get('line')) is not int or not 0 <= cue['line'] < len(lines) or cue.get('kind') not in ('riser', 'boom', 'bell', 'impact', 'silence'):
            raise ValueError('cue needs a valid zero-based line and kind riser, boom, bell, impact or silence')
    return Episode(path.parent, data, resolved)
