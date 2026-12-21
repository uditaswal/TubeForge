"""Build a new audio-only mix of one episode from the existing narration and sound design plus the story-driven music plan (no video, no network).

    PYTHONPATH=src python -m scripts.series.make_audio_music2 data/series/mahabharata/ep01 [--out-dir DIR] [--dry-run]

Reads the episode's ``work/voice.npy|json`` and ``work/cuts.json``, resolves ``scripts/series/music2_plans.py`` against the measured line times, renders the
music beds, hits and closing sting from the registered licensed tracks, and reuses the shared mix chain (``tubeforge.media.mix``/``mastering``) and the
series sound design (``make_audio.add_effects``). Writes ``final_new.wav``, ``final_new.mp3``, ``music_plan.json`` and ``credits.txt`` into
``<episode>_music2`` (default). It never touches the episode's own files and refuses to overwrite its own outputs.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

from scripts.series import make_audio as ma
from scripts.series import music2_plans as plans
from scripts.series.add_licensed_track import DEFAULT_ROOT, load_track
from scripts.series.episode_spec import load_episode
from tubeforge.media import mastering, mix

CROSSFADE = 1.0            # seconds, equal power, around a line start (0.7 before, 0.3 after)
NORMALISED_RMS = 0.07      # every music segment is brought to this RMS (about -23 dBFS) before its plan gain
LOOP_REGION = (0.3, 4.7)   # inside the first 5 s of Discovery Hit; the first 0.3 s is silence
LOOP_CROSSFADE = 1.2
ANCHOR = re.compile(r'^(0|D|VE|L(\d+))([+-]\d+(?:\.\d+)?)?$')


def resolve(anchor, times):
    m = ANCHOR.match(anchor)
    if not m:
        raise ValueError(f'bad anchor {anchor!r}')
    base = {'0': 0.0, 'D': times['D'], 'VE': times['VE']}.get(m.group(1))
    if base is None:
        base = times['L'][int(m.group(2))]
    return base + (float(m.group(3)) if m.group(3) else 0.0)


def rms(x):
    return float(np.sqrt(np.mean(np.square(x, dtype=np.float64)))) if len(x) else 0.0


def track_path(track_id):
    return load_track(track_id, DEFAULT_ROOT)['path']


def loop_discovery_hit(rate, length):
    """The first 5 s of Discovery Hit, looped with an equal-power crossfade at every loop point."""
    base = ma.decode(Path(track_path(plans.DH)), rate, LOOP_REGION[0], LOOP_REGION[1])
    cf = round(LOOP_CROSSFADE * rate)
    t = np.linspace(0, 1, cf, dtype=np.float32)
    out = base.copy()
    while len(out) < length + cf:
        out[-cf:] = out[-cf:] * np.cos(t * np.pi / 2) + base[:cf] * np.sin(t * np.pi / 2)
        out = np.concatenate([out, base[cf:]])
    return out[:length]


def dropouts(x, rate):
    """Number of 20 ms spans more than 12 dB under the local median level (AI-generated bansuri has a few)."""
    n = int(.02 * rate)
    frames = len(x) // n
    level = 20 * np.log10(np.sqrt((x[:frames * n].reshape(frames, n) ** 2).mean(axis=1)) + 1e-9)
    median = np.convolve(level, np.ones(50) / 50, 'same')
    return int((level[25:-25] < median[25:-25] - 12).sum())


def edge_curve(n, kind, rising):
    t = np.linspace(0, 1, max(n, 1), dtype=np.float32)
    if kind == 'linear':
        return t if rising else 1 - t
    return np.sin(t * np.pi / 2) if rising else np.cos(t * np.pi / 2)


def render_bed(ep_plan, times, rate, length):
    bed = np.zeros(length, dtype=np.float32)
    rows, rendered = [], {}
    segments = ep_plan['segments']
    for i, seg in enumerate(segments):
        start, end = resolve(seg['start'], times), min(resolve(seg['end'], times), times['D'])
        n = round((end - start) * rate)
        src = seg.get('src')
        if seg.get('loop'):
            x = loop_discovery_hit(rate, n)
            src_in = None
        else:
            if isinstance(src, str) and src.startswith('cont:'):
                ref = rendered[src[5:]]
                if ref['track'] != seg['track']:
                    raise ValueError('cont: must reference the same track')
                src_in = ref['src_in'] + (start - ref['start'])
            else:
                src_in = float(src)
            x = ma.decode(Path(track_path(seg['track'])), rate, max(0.0, src_in), n / rate + 0.05)[:n]
            if len(x) < n:
                raise ValueError(f"segment {seg['id']}: {seg['track']} has only {len(x) / rate:.1f} s after {src_in:.1f} s, need {n / rate:.1f} s")
        drop = dropouts(x, rate) if seg['track'] == plans.BANSURI else 0
        if drop:
            raise ValueError(f"segment {seg['id']}: {drop} dropout(s) in the chosen bansuri window")
        if seg.get('hpf'):
            x = mastering.ffmpeg_filter(x, rate, f"highpass=f={seg['hpf']}:poles=2")[:n]
        x = x * (NORMALISED_RMS / max(rms(x), 1e-9)) * 10 ** (seg.get('gain_db', 0) / 20)
        nxt = segments[i + 1] if i + 1 < len(segments) else None
        out_kind = 'linear' if nxt and str(nxt.get('src', '')).startswith('cont:') and nxt['track'] == seg['track'] else 'power'
        in_kind = 'linear' if str(seg.get('src', '')).startswith('cont:') else 'power'
        fin = round(seg.get('fade_in', CROSSFADE if i else 0.05) * rate)
        fout = round(seg.get('fade_out', CROSSFADE if nxt else 0.05) * rate)
        x = x.astype(np.float32)
        if fin:
            x[:fin] *= edge_curve(min(fin, n), in_kind, True)[:min(fin, n)]
        if fout:
            x[-fout:] *= edge_curve(min(fout, n), out_kind, False)[-min(fout, n):]
        ma.place(bed, x, rate, start)
        rendered[seg['id']] = {'track': seg['track'], 'src_in': src_in, 'start': start}
        rows.append({**seg, 'start_s': round(start, 2), 'end_s': round(end, 2), 'src_in_s': None if src_in is None else round(src_in, 2),
                     'track_title': plans.TRACKS[seg['track']], 'dropouts': drop})
    return bed, rows


def onset(x, rate, lo, hi):
    """Time (s) of the sharpest level rise between lo and hi seconds of x."""
    n = int(.01 * rate)
    seg = x[int(lo * rate):int(hi * rate)]
    frames = len(seg) // n
    level = 20 * np.log10(np.sqrt((seg[:frames * n].reshape(frames, n) ** 2).mean(axis=1)) + 1e-9)
    smooth = np.convolve(level, np.ones(3) / 3, 'same')
    return lo + (int(np.argmax(np.diff(smooth))) + 1) * .01


def post_stems(ep_plan, times, voice, rate, length):
    """Stomp hits (aligned to cue lines) and the closing sting, placed outside the ducked bed at a level relative to the speaking voice."""
    active = np.repeat(mastering.voice_activity(voice, rate), max(1, rate // 100))[:len(voice)]
    voice_rms = rms(voice[:len(active)][active])
    out, rows = np.zeros(length, dtype=np.float32), []
    for hit in ep_plan.get('hits', []):
        full = ma.decode(Path(track_path(hit['track'])), rate, 0, 60)
        src = onset(full, rate, 6.0, 9.5) - .02
        stem = ma.decode(Path(track_path(hit['track'])), rate, src, 1.8)
        stem = mastering.ffmpeg_filter(stem, rate, 'highpass=f=70,lowpass=f=2500')[:len(stem)]
        stem = ma.fade(stem * (voice_rms * 10 ** (hit['db'] / 20) / max(rms(stem[:rate]), 1e-9)), rate, .01, .7)
        at = resolve(hit['at'], times)
        ma.place(out, stem, rate, at - .25)
        rows.append({**hit, 'time_s': round(at - .25, 2), 'src_in_s': round(src, 2)})
    sting = ep_plan.get('sting')
    sting_row = None
    if sting:
        full = ma.decode(Path(track_path(sting['track'])), rate, 0, 40)
        peak = 18 + float(np.argmax(np.abs(full[int(18 * rate):int(24 * rate)]))) / rate
        src = peak - sting['peak_after_ve']
        n = round((times['D'] - times['VE']) / 1.0 * rate)
        stem = ma.decode(Path(track_path(sting['track'])), rate, src, n / rate + .05)[:n]
        stem = ma.fade(stem * (voice_rms * 10 ** (sting['db'] / 20) / max(rms(stem), 1e-9)), rate, .25, 1.0)
        ma.place(out, stem, rate, times['VE'])
        sting_row = {**sting, 'time_s': round(times['VE'], 2), 'src_in_s': round(src, 2), 'source_peak_s': round(peak, 2)}
    return out, rows, sting_row, voice_rms


def encode_mp3(wav, mp3, bitrate='192k'):
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(wav), '-c:a', 'libmp3lame', '-b:a', bitrate, '-ar', '44100', str(mp3)], check=True)


def fit_encoded(mastered, mp3, tmp):
    """The encoded file is what is gated: -15..-13 LUFS, true peak <= -1.5 dBTP. Aim at -14.5 LUFS with a margin on both gates; if it is off, apply the
    measured gain through a limiter whose ceiling drops when the encoded true peak is too high, and re-encode (at most five times)."""
    ceiling = 0.80
    for _ in range(5):
        encode_mp3(mastered, mp3)
        lufs, peak = ma.measure_encoded(mp3)
        print(f'encoded check: {lufs:.1f} LUFS / {peak:.2f} dBTP (ceiling {ceiling:.2f})', flush=True)
        if -14.9 < lufs < -13.4 and peak <= -1.7:
            return lufs, peak
        if peak > -1.7:
            ceiling = max(0.5, ceiling - 0.05)
        fitted = Path(tmp) / 'fitted.wav'
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(mastered), '-af',
                        f'volume={-14.5 - lufs:.2f}dB,alimiter=limit={ceiling:.2f}:attack=5:release=60:level=disabled', '-c:a', 'pcm_s24le', str(fitted)], check=True)
        fitted.replace(mastered)
    encode_mp3(mastered, mp3)
    return ma.measure_encoded(mp3)


def mux_fit(video, wav, dst, tmp):
    """Mux and measure AAC, applying up to three measured corrections."""
    dst = Path(dst)
    if dst.exists():
        raise FileExistsError(f'refusing to overwrite {dst}')
    current = Path(wav)
    candidate = Path(tmp) / 'mux_candidate.mp4'
    for attempt in range(4):
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(video), '-i', str(current),
                        '-map', '0:v:0', '-map', '1:a:0', '-c:v', 'copy', '-c:a', 'aac',
                        '-ar', '48000', '-ac', '2', '-b:a', '192k', '-shortest', str(candidate)], check=True)
        lufs, peak = ma.measure_encoded(candidate)
        if (-15 <= lufs <= -13.2 and peak <= -1.6) or attempt == 3:
            break
        fitted = Path(tmp) / f'mux_fitted_{attempt}.wav'
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(current), '-af',
                        f'volume={-14.5 - lufs:.2f}dB,alimiter=limit=0.75:attack=5:release=60:level=disabled',
                        '-c:a', 'pcm_s24le', str(fitted)], check=True)
        current = fitted
    with dst.open('xb') as out, candidate.open('rb') as src:
        shutil.copyfileobj(src, out)
    print(f'mp4: {lufs:.1f} LUFS / {peak:.2f} dBTP', flush=True)
    return lufs, peak


def credits_text(used):
    blocks = []
    for track_id in used:
        row = load_track(track_id, DEFAULT_ROOT)
        if row['licence'].startswith('CC-BY'):
            blocks.append(row['attribution'].strip())
    return '\n\n'.join(blocks) + '\n' if blocks else ''


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('episode', type=Path)
    p.add_argument('--out-dir', type=Path)
    p.add_argument('--dry-run', action='store_true')
    p.add_argument('--mux', type=Path, metavar='VIDEO_PATH')
    a = p.parse_args(argv)
    ep = load_episode(a.episode)
    n_ep = int(ep.data['episode'])
    ep_plan = plans.PLANS[n_ep]
    work = ep.directory / 'work'
    meta = json.loads((work / 'voice.json').read_text())
    base = ma.plan_mix(ep, meta)
    cuts_raw = json.loads((work / 'cuts.json').read_text())
    cuts = cuts_raw['cuts'] if isinstance(cuts_raw, dict) else cuts_raw
    rate = int(meta['rate'])
    voice = np.load(work / 'voice.npy', allow_pickle=False)
    times = {'D': float(meta['dur']), 'VE': float(meta['voice_end']), 'L': [float(t) for t in meta['starts']]}
    if abs(len(voice) / rate - times['D']) > 0.05:
        raise ValueError(f'voice length {len(voice) / rate:.2f} s differs from episode duration {times["D"]:.2f} s')
    out_dir = a.out_dir or ep.directory.with_name(ep.directory.name + '_music2')
    bed, rows = render_bed(ep_plan, times, rate, len(voice))
    stems, hit_rows, sting_row, voice_rms = post_stems(ep_plan, times, voice, rate, len(voice))
    if a.dry_run:
        print(json.dumps({'segments': rows, 'hits': hit_rows, 'sting': sting_row}, indent=1))
        return 0
    mixed = mix.narration_mix(voice, rate, bed)
    v = mixed.voice if mixed.voice.ndim == 1 else mixed.voice.mean(axis=0)
    b = mixed.bed if mixed.bed.ndim == 1 else mixed.bed.mean(axis=0)
    result = ma.shape_mix(v, b, rate, base['cues'], base['climax_start'], base['voice_end'])
    ma.add_effects(result, rate, {**base, 'cuts': cuts}, cuts)
    result = result + stems
    out_dir.mkdir(parents=True, exist_ok=True)
    targets = [out_dir / n for n in ('final_new.wav', 'final_new.mp3', 'music_plan.json', 'credits.txt')]
    if any(t.exists() for t in targets) or (a.mux and (out_dir / 'final_new.mp4').exists()):
        raise FileExistsError(f'refusing to overwrite outputs in {out_dir}')
    with tempfile.TemporaryDirectory(prefix='music2-') as tmp:
        raw, mastered, mp3 = (Path(tmp) / n for n in ('raw.wav', 'mastered.wav', 'new.mp3'))
        sf.write(raw, result, rate, subtype='FLOAT')
        info = mix.master_or_glue(raw, mastered, rate=rate)
        lufs, peak = fit_encoded(mastered, mp3, tmp)
        wav_lufs, wav_peak = ma.measure_encoded(mastered)
        used = list(dict.fromkeys([r['track'] for r in rows] + [h['track'] for h in hit_rows] + ([sting_row['track']] if sting_row else [])))
        document = {'episode': n_ep, 'title': ep.data['title'], 'summary': ep_plan['summary'], 'voice_end_s': times['VE'], 'duration_s': times['D'],
                    'line_starts_s': [round(t, 2) for t in times['L']], 'segments': rows, 'hits': hit_rows, 'sting': sting_row, 'tracks_used': used,
                    'measured': {'mp3_lufs': lufs, 'mp3_true_peak_dbtp': peak, 'wav_lufs': wav_lufs, 'wav_true_peak_dbtp': wav_peak,
                                 'gate': 'LUFS -15..-13 and true peak <= -1.5 dBTP, measured on the encoded mp3', 'voice_rms': round(voice_rms, 5)},
                    'master': {k: v for k, v in info.items() if isinstance(v, (str, int, float, bool))}}
        for source, target in ((mastered, targets[0]), (mp3, targets[1])):
            with target.open('xb') as dst, source.open('rb') as src:
                dst.write(src.read())
        if a.mux:
            mp4_lufs, mp4_peak = mux_fit(a.mux, targets[0], out_dir / 'final_new.mp4', tmp)
            document['measured'].update(mp4_lufs=mp4_lufs, mp4_true_peak_dbtp=mp4_peak)
        targets[2].open('x', encoding='utf-8').write(json.dumps(document, indent=1, ensure_ascii=False, default=str))
        targets[3].open('x', encoding='utf-8').write(credits_text(used))
    print(json.dumps({'episode': n_ep, 'mp3_lufs': lufs, 'mp3_tp': peak, 'wav_lufs': wav_lufs, 'wav_tp': wav_peak, 'tracks': used}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
