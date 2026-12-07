"""Flag stills that are not 9:16 portrait (the image tool sometimes returns another shape).

    python -m scripts.series.check_stills data/series/mahabharata/ep09

Reads only the PNG header. Prints each still's size and exits 1 if any is outside 0.54..0.58 width/height (941x1672 is typical). Fix a flagged still by
renaming it ``sN.png.old-wrongshape``, appending ", tall vertical 9:16 portrait composition" to its prompt in the config and in ``epNN/episode.json``
(the catalogue reuses images by prompt hash, so the change forces a redraw), then re-running ``make_stills``. A draw can time out at 10 minutes: re-run.
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path


def png_size(path: Path) -> tuple[int, int]:
    with path.open('rb') as f:
        head = f.read(24)
    if head[:8] != b'\x89PNG\r\n\x1a\n':
        raise ValueError(f'{path} is not a PNG')
    return struct.unpack('>II', head[16:24])


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print(__doc__)
        return 2
    bad = 0
    for p in sorted(Path(args[0], 'stills').glob('s*.png')):
        w, h = png_size(p)
        ok = 0.54 <= w / h <= 0.58
        bad += not ok
        print(f'{p.name}: {w}x{h}{"" if ok else "  WRONG SHAPE"}')
    return 1 if bad else 0


if __name__ == '__main__':
    raise SystemExit(main())
