"""Build the listening assets for the second music pass: 45 s track clips at -20 LUFS, CURRENT and NEW mp3 per episode, the joined full stories, and a manifest.

    PYTHONPATH=src python -m scripts.series.build_music2_assets [--series data/series/mahabharata] [--out data/hosted/music2]

Audio only, no network. Reads each ``epNN/work/final.wav`` (current mix, never modified) and ``epNN_music2/`` (new mix, plan, credits, intelligibility) and writes
into a new ``--out`` folder; it refuses to run if the folder already holds a manifest. ``manifest.json`` feeds ``build_music2_pages``.
"""
from __future__ import annotations

import argparse
import datetime
import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

from scripts.series import music2_plans as plans
from scripts.series.add_licensed_track import DEFAULT_ROOT, load_track
from scripts.series.episode_spec import ROOT
from scripts.series.make_audio import measure_encoded

CLIP_SECONDS = 45
CLIP_LUFS = -20.0
GAP_SECONDS = 1.0
ROLES = {
    plans.NU: 'Sorrow and reflection: slow phrased flute for grief, sadness and the mythic backstory.',
    plans.BANSURI: 'Calm and warmth: Indian bansuri for the meetings, the river, the reunion and the stillness after a sacrifice.',
    plans.DRUM: 'March and weight: drums under oaths, danger and resolve (high-passed at 140 Hz under the voice).',
    plans.STOMP: 'Impact: short stomp hits placed just before the cue lines.',
    plans.CURTAIN: "Closing sting after the last word (episodes 1, 3, 5) and the heavens' swell in episode 6.",
    plans.DH: 'Tension pulse: only its first 5 s, looped with a crossfade, for stakes, silence and the cliffhanger questions.',
}
# (start second in the track, seconds) of the 45 s listening excerpt; Discovery Hit is shown as its 5 s loop, Curtain Rises is shorter than 45 s
EXCERPTS = {plans.NU: (0.7, 45), plans.DRUM: (20, 45), plans.CURTAIN: (0, 28.1), plans.DH: (0, 5), plans.BANSURI: (60, 45), plans.STOMP: (15, 45)}


def run(cmd):
    subprocess.run(cmd, check=True, capture_output=True)


def encode(src, dst, bitrate='160k', rate=44100, af=None):
    cmd = ['ffmpeg', '-v', 'error', '-y', '-i', str(src)] + (['-af', af] if af else []) + ['-c:a', 'libmp3lame', '-b:a', bitrate, '-ar', str(rate), str(dst)]
    run(cmd)


def loudness_clip(src, start, seconds, dst, tmp):
    """Cut, set to -20 LUFS with a measured gain and a true-peak limiter, encode, and return the measured (LUFS, dBTP) of the mp3."""
    cut = Path(tmp) / 'cut.wav'
    run(['ffmpeg', '-v', 'error', '-y', '-ss', str(start), '-t', str(seconds), '-i', str(src), '-ac', '1', '-ar', '44100', '-c:a', 'pcm_f32le', str(cut)])
    lufs, _ = measure_encoded(cut)
    gain = CLIP_LUFS - lufs
    for _ in range(3):
        encode(cut, dst, '128k', af=f'volume={gain:.2f}dB,alimiter=limit=0.85:attack=5:release=50:level=disabled')
        got, peak = measure_encoded(dst)
        if abs(got - CLIP_LUFS) <= 0.3:
            break
        gain += CLIP_LUFS - got
    return got, peak


def join(wavs, dst, tmp):
    parts = []
    for i, w in enumerate(wavs):
        data, rate = sf.read(w, dtype='float32')
        data = data.mean(axis=1) if data.ndim > 1 else data
        parts.append(data)
        if i + 1 < len(wavs):
            parts.append(np.zeros(round(GAP_SECONDS * rate), dtype=np.float32))
    joined = Path(tmp) / 'joined.wav'
    sf.write(joined, np.concatenate(parts), rate, subtype='FLOAT')
    encode(joined, dst, '192k')
    return sum(len(p) for p in parts) / rate


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--series', type=Path, default=ROOT / 'data/series/mahabharata')
    p.add_argument('--out', type=Path, default=ROOT / 'data/hosted/music2')
    a = p.parse_args(argv)
    if (a.out / 'manifest.json').exists():
        raise FileExistsError(f'{a.out} already holds a manifest; choose a new --out folder')
    (a.out / 'clips').mkdir(parents=True, exist_ok=True)
    used_in = {tid: [] for tid in plans.TRACKS}
    episodes = []
    with tempfile.TemporaryDirectory(prefix='music2-assets-') as tmp:
        for n in range(1, 7):
            ep = a.series / f'ep{n:02d}'
            new = a.series / f'ep{n:02d}_music2'
            spec = json.loads((ep / 'episode.json').read_text(encoding='utf-8'))
            plan = json.loads((new / 'music_plan.json').read_text(encoding='utf-8'))
            current_mp3, new_mp3 = a.out / f'ep{n:02d}_current.mp3', a.out / f'ep{n:02d}_new.mp3'
            encode(ep / 'work/final.wav', current_mp3, '192k')
            new_mp3.write_bytes((new / 'final_new.mp3').read_bytes())
            cl, cp = measure_encoded(current_mp3)
            intel = json.loads((new / 'intelligibility.json').read_text()) if (new / 'intelligibility.json').exists() else None
            for t in plan['tracks_used']:
                used_in[t].append(n)
            episodes.append({'episode': n, 'title': spec['title'], 'current': f'music2/{current_mp3.name}', 'new': f'music2/{new_mp3.name}', 'summary': plan['summary'],
                             'segments': [{'start_s': s['start_s'], 'end_s': s['end_s'], 'track': s['track_title'], 'role': s['role']} for s in plan['segments']],
                             'hits': [{'time_s': h['time_s'], 'why': h['why']} for h in plan['hits']], 'sting': plan['sting'] and {'time_s': plan['sting']['time_s'], 'why': plan['sting']['why']},
                             'tracks_used': [plans.TRACKS[t] for t in plan['tracks_used']], 'duration_s': plan['duration_s'],
                             'current_measure': {'lufs': cl, 'true_peak_dbtp': cp, 'note': 'work/final.wav encoded to mp3 for listening'},
                             'new_measure': {'lufs': plan['measured']['mp3_lufs'], 'true_peak_dbtp': plan['measured']['mp3_true_peak_dbtp']},
                             'intelligibility': intel and {k: intel[k] for k in ('clean_voice_similarity', 'final_mix_similarity', 'drop')},
                             'credits': (new / 'credits.txt').read_text(encoding='utf-8')})
        story = {}
        for key, wavs in (('current', [a.series / f'ep{n:02d}/work/final.wav' for n in range(1, 7)]), ('new', [a.series / f'ep{n:02d}_music2/final_new.wav' for n in range(1, 7)])):
            dst = a.out / f'full_story_{key}.mp3'
            seconds = join(wavs, dst, tmp)
            lufs, peak = measure_encoded(dst)
            story[key] = {'file': f'music2/{dst.name}', 'duration_s': round(seconds, 1), 'lufs': lufs, 'true_peak_dbtp': peak}
        tracks = []
        for tid, title in plans.TRACKS.items():
            row = load_track(tid, DEFAULT_ROOT)
            start, seconds = EXCERPTS[tid]
            clip = a.out / 'clips' / f'{tid}.mp3'
            lufs, peak = loudness_clip(row['path'], start, seconds, clip, tmp)
            required = row['licence'].startswith('CC-BY')
            tracks.append({'id': tid, 'title': title, 'artist': row['artist'], 'licence': row['licence'], 'licence_url': row['licence_url'], 'source_url': row['source_url'],
                           'credit_required': required, 'credit_text': row['attribution'] if required else f"Optional: {title} by {row['artist']} via Pixabay",
                           'content_id_note': row['content_id_note'], 'verified_by': row['verified_by'], 'verified_on': row['verified_on'], 'role': ROLES[tid],
                           'clip': f'music2/clips/{clip.name}', 'clip_note': f'first {seconds:g} s, looped on the page' if tid == plans.DH else f'{seconds:g} s from {start:g} s',
                           'loop': tid == plans.DH, 'clip_lufs': lufs, 'clip_true_peak_dbtp': peak, 'used_in_episodes': used_in[tid], 'duration_s': round(row['duration_seconds'], 1)})
    manifest = {'generated': datetime.date.today().isoformat(), 'gap_s': GAP_SECONDS, 'tracks': tracks, 'episodes': episodes, 'full_story': story}
    with (a.out / 'manifest.json').open('x', encoding='utf-8') as f:
        json.dump(manifest, f, indent=1, ensure_ascii=False)
    print(json.dumps({'out': str(a.out), 'story': story, 'clips': {t['id']: (t['clip_lufs'], t['clip_true_peak_dbtp']) for t in tracks}}, indent=1))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
