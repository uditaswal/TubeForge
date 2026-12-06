"""Describe the registered tracks numerically (no network, numpy only): tempo, energy over time, tone.

    PYTHONPATH=src python -m scripts.series.analyse_music OUT.json [--id ID ...]

For each registered licensed track it decodes mono 22.05 kHz audio with ffmpeg and reports duration, a tempo estimate (autocorrelation of the onset
envelope), loudness (RMS dBFS) and spectral centroid per 2 s window, band balance (low < 250 Hz, mid, high > 2 kHz) and onset density. These are
measurements, not listening: the instrument labels in the plan come from the track pages and the band balance, not from a model.
"""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

import numpy as np

from scripts.series.add_licensed_track import DEFAULT_ROOT, load_track

RATE = 22050
WIN = 2.0


def decode(path: str, seconds: float | None = None) -> np.ndarray:
    cmd = ['ffmpeg', '-v', 'error', '-i', path, '-ac', '1', '-ar', str(RATE)]
    if seconds:
        cmd += ['-t', str(seconds)]
    cmd += ['-f', 'f32le', '-']
    return np.frombuffer(subprocess.run(cmd, check=True, capture_output=True).stdout, dtype=np.float32).copy()


def onset_envelope(x: np.ndarray, hop: int = 512, n: int = 1024):
    frames = 1 + (len(x) - n) // hop
    idx = np.arange(n)[None, :] + hop * np.arange(frames)[:, None]
    spec = np.abs(np.fft.rfft(x[idx] * np.hanning(n), axis=1))
    flux = np.maximum(0, np.diff(np.log1p(spec * 20), axis=0)).sum(axis=1)
    return flux, RATE / hop


def tempo(x: np.ndarray) -> float | None:
    flux, fps = onset_envelope(x)
    flux = flux - flux.mean()
    ac = np.correlate(flux, flux, mode='full')[len(flux) - 1:]
    lo, hi = int(fps * 60 / 180), int(fps * 60 / 55)
    lag = lo + int(np.argmax(ac[lo:hi]))
    return round(60 * fps / lag, 1) if ac[lag] > 0 else None


def windows(x: np.ndarray):
    step = int(WIN * RATE)
    freqs = np.fft.rfftfreq(step, 1 / RATE)
    rows = []
    for i in range(0, len(x) - step + 1, step):
        seg = x[i:i + step]
        mag = np.abs(np.fft.rfft(seg * np.hanning(step))) ** 2
        total = mag.sum() + 1e-12
        rows.append({'t': round(i / RATE, 1), 'rms_db': round(float(20 * np.log10(np.sqrt(np.mean(seg ** 2)) + 1e-9)), 1),
                     'centroid_hz': int(float((freqs * mag).sum() / total)),
                     'low': round(float(mag[freqs < 250].sum() / total), 2), 'high': round(float(mag[freqs > 2000].sum() / total), 2)})
    return rows


def analyse(track_id: str, root=DEFAULT_ROOT) -> dict:
    row = load_track(track_id, root)
    x = decode(row['path'])
    win = windows(x)
    flux, fps = onset_envelope(x)
    peaks = int(((flux[1:-1] > flux[:-2]) & (flux[1:-1] > flux[2:]) & (flux[1:-1] > flux.mean() + flux.std())).sum())
    db = np.array([w['rms_db'] for w in win])
    return {'id': track_id, 'title': row['title'], 'duration_s': round(len(x) / RATE, 1), 'tempo_bpm': tempo(x[:RATE * 120]),
            'rms_db_mean': round(float(db.mean()), 1), 'rms_db_range': [round(float(db.min()), 1), round(float(db.max()), 1)],
            'onsets_per_s': round(peaks / (len(x) / RATE), 2), 'windows': win}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('out', type=Path)
    p.add_argument('--id', action='append')
    a = p.parse_args(argv)
    ids = a.id or sorted(d.name for d in DEFAULT_ROOT.iterdir() if d.is_dir())
    a.out.parent.mkdir(parents=True, exist_ok=True)
    result = [analyse(i) for i in ids]
    with a.out.open('w', encoding='utf-8') as f:
        json.dump(result, f, indent=1)
    for r in result:
        print(f"{r['id']:34} {r['duration_s']:6.1f}s  tempo {r['tempo_bpm']}  rms {r['rms_db_mean']} dB {r['rms_db_range']}  onsets/s {r['onsets_per_s']}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
