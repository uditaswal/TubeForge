"""Render one existing episode shot twice for an experimental comparison."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from scripts.series import parallax
from scripts.series.episode_spec import ROOT, load_episode
from scripts.series.make_video import FPS, build_shots


def preview_paths(episode_dir: Path, prefix: Path) -> tuple[Path, Path]:
    """Keep episode outputs in work/experimental, including through symlinks."""
    episode = episode_dir.resolve()
    outputs = tuple(Path(str(prefix) + suffix).resolve() for suffix in ('-plain.mp4', '-ambient.mp4'))
    series_root = (ROOT / 'data' / 'series').resolve()
    allowed = episode / 'work' / 'experimental'
    for output in outputs:
        if output.is_relative_to(episode) and not output.is_relative_to(allowed):
            raise ValueError('episode previews must be under work/experimental')
        # Also protect other episodes, including when the given episode is elsewhere.
        if output.is_relative_to(series_root):
            parts = output.relative_to(series_root).parts
            if len(parts) < 5 or not parts[1].startswith('ep') or parts[2:4] != ('work', 'experimental'):
                raise ValueError('series previews must be under an episode work/experimental directory')
        if output.exists():
            raise FileExistsError(f'preview already exists: {output}')
    return outputs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('episode', type=Path)
    parser.add_argument('--shot', type=int, required=True, help='1-based shot number')
    parser.add_argument('--seconds', type=float, default=3.0)
    parser.add_argument('--out', type=Path, required=True, help='output path prefix')
    args = parser.parse_args()
    if args.shot < 1 or not 0 < args.seconds <= 30:
        parser.error('--shot must be positive and --seconds must be in (0, 30]')
    plain, ambient = preview_paths(args.episode, args.out)
    ep = load_episode(args.episode)
    meta = json.loads((ep.directory / 'work' / 'voice.json').read_text(encoding='utf-8'))
    shots = build_shots(ep.data['stills'], meta['starts'], meta['dur'])
    if args.shot > len(shots):
        parser.error(f'episode has only {len(shots)} shots')
    index = args.shot - 1
    shot = shots[index]
    still = ep.directory / 'stills' / (shot['still'] + '.png')
    # Never generate a depth cache in the episode while making a comparison.
    depth = np.load(ep.directory / 'work' / 'depth' / (shot['still'] + '.npy')).astype(np.float32)
    for output, enabled in ((plain, False), (ambient, True)):
        parallax.render_shot(still, depth, shot['crop'], args.seconds, FPS,
                             1 if index % 2 == 0 else -1, index % 2 == 0,
                             output, ambient=enabled, shot_index=index)
        print(output)


if __name__ == '__main__':
    main()
