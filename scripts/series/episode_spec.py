"""Validated, local episode contract. Line indexes are zero-based."""
from __future__ import annotations

import contextlib
import fcntl
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

ROOT = Path(__file__).resolve().parents[2]
CATALOG = ROOT / 'data/music/mahabharata-intake/intake-catalog.json'
VIDEO_LOCK_NAME = '.video.lock'


@contextlib.contextmanager
def video_work_lock(work: Path) -> Iterator[None]:
    """Acquire the shared non-blocking per-episode video lock used by both make_video and run_episode redo."""
    work.mkdir(parents=True, exist_ok=True)
    with (work / VIDEO_LOCK_NAME).open('a+', encoding='utf-8') as lock_handle:
        try:
            fcntl.flock(lock_handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError(f'Another video render or redo is already running for {work.parent}') from exc
        try:
            yield
        finally:
            fcntl.flock(lock_handle, fcntl.LOCK_UN)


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
    licensed_root: Path | None = None

    @property
    def music_credits(self) -> list[dict[str, Any]]:
        """Licence credits derived from the resolved tracks, never spec input."""
        return [{key: row.get(key) for key in ('id', 'title', 'artist', 'licence', 'source_url', 'licence_url', 'attribution')}
                for row in {r['id']: r for r in self.music.values() if 'path' in r}.values()]


def load_episode(path: str | Path, *, catalog: Path = CATALOG, licensed_root: Path | None = None, allow_invalid_licensed: bool = False) -> Episode:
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
        clip_ref = still.get('video_clip')
        if clip_ref is not None:
            if not isinstance(clip_ref, str) or not clip_ref.strip() or Path(clip_ref).is_absolute() or '..' in Path(clip_ref).parts:
                raise ValueError(f'still {still["id"]} video_clip must be a safe relative path inside the episode folder')
            ep_root = path.parent.resolve()
            clip_candidate = path.parent / clip_ref
            if clip_candidate.exists() or clip_candidate.is_symlink():
                if not clip_candidate.resolve().is_relative_to(ep_root):
                    raise ValueError(f'still {still["id"]} video_clip symlink resolves outside the episode folder')
    if covered != set(range(len(lines))):
        raise ValueError(f'every line needs a still; uncovered: {sorted(set(range(len(lines))) - covered)}')
    overlays = data.get('overlays', [])
    if not isinstance(overlays, list):
        raise ValueError('overlays must be a list')
    for overlay in overlays:
        if (not isinstance(overlay, dict)
                or type(overlay.get('line')) is not int
                or not 0 <= overlay['line'] < len(lines)
                or overlay.get('kind') not in ('citation', 'term_card', 'lineage', 'callout')
                or not isinstance(overlay.get('title'), str)
                or not 0 < len(overlay['title'].strip()) <= 48):
            raise ValueError('overlay needs valid line, kind (citation|term_card|lineage|callout), and title (1-48 chars)')
        sub = overlay.get('subtitle')
        if sub is not None and (not isinstance(sub, str) or len(sub.strip()) > 56):
            raise ValueError('overlay subtitle must be a string of at most 56 chars')
    directions = data.get('voice_directions', [])
    if not isinstance(directions, list):
        raise ValueError('voice_directions must be a list')
    for direction in directions:
        if (not isinstance(direction, dict)
                or type(direction.get('line')) is not int
                or not 0 <= direction['line'] < len(lines)):
            raise ValueError('voice_direction needs a valid zero-based line index')
        if 'style' in direction and (not isinstance(direction['style'], str) or not 0 < len(direction['style'].strip()) <= 300):
            raise ValueError('voice_direction style must be 1-300 chars')
        if 'rate' in direction and (type(direction['rate']) not in (int, float) or not 0.5 <= float(direction['rate']) <= 2.0):
            raise ValueError('voice_direction rate must be between 0.5 and 2.0')
        if 'pause_after_s' in direction and (type(direction['pause_after_s']) not in (int, float) or not 0.0 <= float(direction['pause_after_s']) <= 4.0):
            raise ValueError('voice_direction pause_after_s must be between 0.0 and 4.0')
    thumb = data.get('thumbnail', {})
    if not isinstance(thumb, dict) or thumb.get('still_id') not in ids or any(not isinstance(thumb.get(k), str) or not thumb[k].strip() for k in ('headline_devanagari', 'headline_roman')):
        raise ValueError('thumbnail needs both headlines and an existing still_id')
    music = data.get('music', {})
    if not isinstance(music, dict):
        raise ValueError('music needs bed, climax and end_theme slots')
    from scripts.series.add_licensed_track import DEFAULT_ROOT, load_track
    resolved = {}
    for slot in ('bed', 'climax', 'end_theme'):
        value = music.get(slot)
        if isinstance(value, str):
            resolved[slot] = resolve_music(value, catalog)
        elif isinstance(value, dict) and set(value) == {'licensed'} and isinstance(value['licensed'], str):
            try:
                resolved[slot] = load_track(value['licensed'], licensed_root or DEFAULT_ROOT)
            except ValueError:
                if not allow_invalid_licensed:
                    raise
                resolved[slot] = {}
        else:
            raise ValueError(f'music {slot} must be a title substring or {{"licensed": "track-id"}}')
    if 'music_credits' in data:
        raise ValueError('music_credits is derived from registered tracks, not written in the spec')
    for cue in data.get('cues', []):
        if not isinstance(cue, dict) or type(cue.get('line')) is not int or not 0 <= cue['line'] < len(lines) or cue.get('kind') not in ('riser', 'boom', 'bell', 'impact', 'silence'):
            raise ValueError('cue needs a valid zero-based line and kind riser, boom, bell, impact or silence')
    return Episode(path.parent, data, resolved, licensed_root)
