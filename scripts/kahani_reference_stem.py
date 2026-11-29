#!/usr/bin/env python3
"""Reassemble the Rani A/B's cached dry Kokoro lines without a model call.

The cache keys and spacing mirror the retired reels/rani-lakshmibai/tools/make_audio.py (removed 30 Nov: the reel's audio now comes from pipeline/kahani_short.py; see git history).
This preparation step fails if a line is absent; it never synthesizes one.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import soundfile as sf

RATE = 44_100


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reel', type=Path, default=Path('reels/rani-lakshmibai'))
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--speed', type=float, default=1.0)
    parser.add_argument('--model', default='kokoro-v1.0.int8.onnx')
    args = parser.parse_args()
    spec = json.loads((args.reel / 'tools/script.json').read_text(encoding='utf-8'))
    lines = []
    for scene in spec['scenes']:
        for line in scene['lines']:
            key = hashlib.sha1(f"{line['text']}|{args.speed}|{spec['voice']}|1|{Path(args.model).name}".encode()).hexdigest()[:16]
            path = args.reel / 'tools/.cache' / f'{key}.npy'
            if not path.is_file():
                raise FileNotFoundError(f'missing cached dry line: {path}; no synthesis was attempted')
            samples = np.load(path, allow_pickle=False)
            if samples.ndim != 1 or not np.isfinite(samples).all():
                raise ValueError(f'invalid cached line: {path}')
            lines.append((scene['id'], samples))
    total = float(spec['totalSeconds'])
    lead, tail, inner_gap = .55, 1.6, .30
    inner = sum(max(len(scene['lines']) - 1, 0) for scene in spec['scenes']) * inner_gap
    slack = total - lead - tail - sum(len(samples) for _, samples in lines) / RATE - inner
    weights = np.array([1.0, 1.0, 1.4, 1.4, 1.0, 1.0])
    if len(spec['scenes']) != 7 or slack < .2 * 6:
        raise ValueError('cached lines do not fit the seven-scene reference timing')
    gaps = slack * weights / weights.sum()
    voice = np.zeros(round(total * RATE), dtype=np.float32)
    cursor, previous = lead, None
    for scene_id, samples in lines:
        if previous is not None:
            cursor += gaps[previous - 1] if scene_id != previous else inner_gap
        start = int(cursor * RATE)
        if start + len(samples) > len(voice):
            raise ValueError('cached line extends beyond the reference duration')
        voice[start:start + len(samples)] += samples
        cursor += len(samples) / RATE
        previous = scene_id
    args.output.parent.mkdir(parents=True, exist_ok=True)
    sf.write(args.output, voice, RATE, subtype='FLOAT')
    print(f'Wrote {len(lines)} cached dry lines to {args.output} ({total:.1f} s, {RATE} Hz); no model call')


if __name__ == '__main__':
    main()
