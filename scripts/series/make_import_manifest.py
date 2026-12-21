"""Write an importer manifest for finished episodes so they appear in Generations.

    PYTHONPATH=src python -m scripts.series.make_import_manifest data/series/mahabharata 7 8 9 --out docs/manual-imports-YYYYMMDD-NAME.json

Each entry points at ``epNN/final.mp4`` and ``epNN_music2/credits.txt`` with the title from ``episode.json``. Refuses to overwrite ``--out`` and to list
a missing file. Then import from the tubeforge-dev checkout (paths are repo-relative): ``scripts/import_videos.py MANIFEST --dry-run``, then without it.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def build(series: Path, numbers: list[int], date: str) -> dict:
    videos = []
    for n in numbers:
        ep = series / f'ep{n:02d}'
        credits = series / f'ep{n:02d}_music2/credits.txt'
        for need in (ep / 'final.mp4', ep / 'episode.json', credits):
            if not need.is_file():
                raise SystemExit(f'missing {need}')
        spec = json.loads((ep / 'episode.json').read_text())
        entry = {
            'path': str(ep / 'final.mp4'), 'title': f'महाभारत कथा भाग {n}: {spec["title"]}', 'language': 'hi',
            'description_file': str(ep / 'package/description.txt' if (ep / 'package/description.txt').is_file() else credits),
            'notes': f'Series pipeline, {date}: episode {n}. Source: {spec.get("source", "")}. Unpublished review copy; QA gates are technical only, not a listening review.',
        }
        if (ep / 'thumb_1080x1920.jpg').is_file():
            entry['cover_file'] = str(ep / 'thumb_1080x1920.jpg')
        if (ep / 'work/timeline.json').is_file():
            entry['timeline_file'] = str(ep / 'work/timeline.json')
        videos.append(entry)
    return {'videos': videos}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('series', type=Path)
    ap.add_argument('numbers', type=int, nargs='+')
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--date', default='')
    a = ap.parse_args(argv)
    if a.out.exists():
        raise SystemExit(f'{a.out} exists; choose a new name')
    import datetime
    manifest = build(a.series, a.numbers, a.date or datetime.date.today().isoformat())
    a.out.write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + '\n')
    print(f'wrote {a.out} ({len(manifest["videos"])} videos)')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
