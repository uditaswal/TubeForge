"""Plan a music replacement; write a separate proposed spec only on request."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from scripts.series.add_licensed_track import DEFAULT_ROOT, load_track
from scripts.series.episode_spec import CATALOG, load_episode


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('episode', type=Path)
    for slot in ('bed', 'climax', 'end'):
        p.add_argument('--' + slot, required=True)
    p.add_argument('--out', type=Path)
    p.add_argument('--root', type=Path, default=DEFAULT_ROOT)
    p.add_argument('--catalog', type=Path, default=CATALOG)
    a = p.parse_args(argv)
    try:
        source = a.episode / 'episode.json' if a.episode.is_dir() else a.episode
        if a.out and a.out.resolve() == source.resolve():
            raise ValueError('--out must differ from the original episode spec')
        if a.out:
            dest = a.out.resolve()
            folder = source.parent.resolve()
            if dest in (folder / 'final.mp4', folder / 'final.wav') or any(parent in (folder / 'work', folder / 'qa') for parent in (dest, *dest.parents)):
                raise ValueError('--out cannot target final media, work/ or qa/')
        ep = load_episode(source, catalog=a.catalog, licensed_root=a.root)
        selected = {'bed': a.bed, 'climax': a.climax, 'end_theme': a.end}
        proposed = {slot: load_track(track_id, a.root) for slot, track_id in selected.items()}
        duration = None
        meta = ep.directory / 'work/voice.json'
        if meta.is_file():
            duration = json.loads(meta.read_text(encoding='utf-8')).get('dur')
        print('slot | current track (title, file) | proposed (title, artist, licence, duration, attribution) | warnings')
        for slot, row in proposed.items():
            current = ep.music[slot]
            warnings = []
            if isinstance(duration, (int, float)) and row['duration_seconds'] < duration:
                warnings.append('shorter than episode')
            if row['licence'].startswith('CC-BY'):
                warnings.append('attribution required')
            if row['commercial_use'] != 'yes':
                warnings.append('licence not commercial')
            print(f"{slot} | {current.get('title')}, {current.get('path', current.get('file'))} | {row['title']}, {row['artist']}, {row['licence']}, {row['duration_seconds']}s, {row.get('attribution') or 'none'} | {', '.join(warnings) or ('episode duration unavailable' if duration is None else 'none')}")
        if a.out:
            spec = {**ep.data, 'music': {slot: {'licensed': track_id} for slot, track_id in selected.items()}}
            with a.out.open('x', encoding='utf-8') as out:
                json.dump(spec, out, indent=2, ensure_ascii=False)
                out.write('\n')
            print(f'Proposed spec written: {a.out}')
        return 0
    except (ValueError, OSError) as exc:
        print(f'Error: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
