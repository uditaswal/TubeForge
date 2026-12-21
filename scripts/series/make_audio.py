"""Mix an episode's prepared voice, music and effects; no network calls."""
from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf
from tubeforge.media import dramatic_cue as dc, mix
from scripts.series.episode_spec import ROOT, load_episode

MUSIC = ROOT / 'data/music/mahabharata-intake'
SFX = ROOT / 'src/tubeforge/assets/sfx/epic'


def plan_mix(ep, meta):
    starts = meta['starts']
    if len(starts) != len(ep.data['lines']) or any(t < 0 for t in starts):
        raise ValueError('voice starts must correspond to episode lines')
    impacts = [c['line'] for c in ep.data.get('cues', []) if c['kind'] == 'impact']
    climax = impacts[-1] if impacts else max(0, len(starts) - 2)
    tracks = {}
    for name, row in ep.music.items():
        if 'path' in row:
            tracks[name] = {'file': row['path'], 'offset': 30.0 if name == 'bed' and float(row.get('duration_seconds', 0)) > 90 else 0.0}
            continue
        filename = row['file']
        if Path(filename).name != filename:
            raise ValueError(f'unsafe music filename: {filename}')
        tracks[name] = {'file': str(MUSIC / filename), 'offset': 30.0 if name == 'bed' and float(row.get('duration_seconds', 0)) > 90 else 0.0}
    return {'tracks': tracks, 'climax_line': climax, 'climax_start': max(0., starts[climax] - 1.2),
            'voice_end': meta['voice_end'], 'duration': meta['dur'],
            'cues': [{'kind': c['kind'], 'time': starts[c['line']]} for c in ep.data.get('cues', [])],
            'river': ep.data.get('setting') == 'river'}


def fade(signal, rate, fade_in=0., fade_out=0.):
    result = np.asarray(signal, dtype=np.float32).copy()
    a, b = min(len(result), round(fade_in * rate)), min(len(result), round(fade_out * rate))
    if a: result[:a] *= np.linspace(0, 1, a)
    if b: result[-b:] *= np.linspace(1, 0, b)
    return result


def place(target, sound, rate, time, gain=1.):
    start = round(time * rate)
    source = max(0, -start)
    start = max(0, start)
    count = min(len(sound) - source, len(target) - start)
    if count > 0: target[start:start + count] += sound[source:source + count] * gain


def build_bed(length, rate, bed, climax, theme, climax_start, voice_end):
    result = np.zeros(length, dtype=np.float32)
    stop = min(len(bed), round((climax_start + 3) * rate))
    place(result, fade(bed[:stop], rate, 1.5, 3), rate, 0)
    place(result, fade(climax, rate, 2, 3), rate, climax_start, 1.1)
    tail = max(0, length - round(voice_end * rate))
    place(result, fade(theme[:tail], rate, min(0.6, tail / rate), min(1.6, tail / rate)), rate, voice_end, 1.4)
    return result


def shape_mix(voice, bed, rate, cues, climax_start, voice_end):
    beats = [dc.TimedBeat(c['time'], ('dramatic',), {'silence': 'silence_beat', 'bell': 'impact', 'boom': 'impact'}.get(c['kind'], c['kind'])) for c in cues]
    duck = dc.ducking_envelope(dc.derive_cues(beats), len(voice), rate)
    # Smooth RMS in 50 ms windows without a costly long convolution.
    window = max(1, round(.05 * rate))
    power = np.pad(np.asarray(voice, dtype=np.float64) ** 2, (window, 0))
    sums = np.cumsum(power)
    speaking = np.clip((np.sqrt((sums[window:] - sums[:-window]) / window) - .02) / .04, 0, 1)
    times = np.arange(len(voice)) / rate
    arc = np.interp(times, [0, max(0, climax_start), max(climax_start + .01, voice_end), max(voice_end + .6, climax_start + .02)], [3.7, 3.7, 8.2, 12.0])
    return (voice + bed * duck * (0.45 + 1.25 * (1 - speaking)) * arc).astype(np.float32)


def decode(path, rate, offset=0, duration=None):
    if not path.is_file(): raise FileNotFoundError(f'needed audio file missing: {path}')
    cmd = ['ffmpeg', '-v', 'error', '-ss', str(offset), '-i', str(path)]
    if duration is not None: cmd += ['-t', str(duration)]
    cmd += ['-ac', '1', '-ar', str(rate), '-f', 'f32le', '-']
    return np.frombuffer(subprocess.run(cmd, check=True, capture_output=True).stdout, dtype=np.float32).copy()


def measure_encoded(path):
    """(integrated LUFS, true peak dBTP) of the encoded file's audio."""
    out = subprocess.run(['ffmpeg', '-nostats', '-i', str(path), '-af', 'ebur128=peak=true', '-f', 'null', '-'], capture_output=True, text=True).stderr
    summary = out[out.rindex('Summary:'):]
    import re
    return (float(re.search(r'I:\s+(-?[\d.]+) LUFS', summary).group(1)), float(re.search(r'Peak:\s+(-?[\d.]+) dBFS', summary).group(1)))


def write_music_credits(ep):
    """Write derived credits after a successful audio build."""
    rows = {row['id']: row for row in ep.music.values() if 'path' in row}
    if not rows:
        return
    lines = []
    for row in rows.values():
        credit = row.get('attribution') or f"No attribution required — {row['title']} by {row['artist']} ({row['licence']})"
        lines.append(credit)
    (ep.directory / 'credits.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    music = [{'slot': slot, 'track': row['title'], 'artist': row['artist'], 'licence': row['licence'], 'url': row['source_url'], 'licence_url': row['licence_url']} for slot, row in ep.music.items() if 'path' in row]
    (ep.directory / 'work/music.json').write_text(json.dumps({'music': music}, indent=2, ensure_ascii=False), encoding='utf-8')


def add_effects(result, rate, plan, cuts):
    """Place the episode's sound design (river ambience, cue sounds, cut whooshes and thuds) into ``result`` in place."""
    needed = {'whoosh', 'thud', 'swish', 'tick'} if cuts else set()
    needed |= {{'riser': 'rise', 'boom': 'boom', 'impact': 'boom', 'bell': 'bell'}[c['kind']] for c in plan['cues'] if c['kind'] != 'silence'}
    if plan['river']: needed.add('river')
    effects = {name: decode(SFX / f'{name}.wav', rate) for name in needed}
    if plan['river']:
        river = effects['river']
        if not len(river): raise ValueError('river effect is empty')
        ambience = np.resize(river, min(len(result), round(plan['climax_start'] * rate)))
        place(result, fade(ambience, rate, 1, 2), rate, 0, .20)
    for cue in plan['cues']:
        name = {'riser': 'rise', 'boom': 'boom', 'impact': 'boom', 'bell': 'bell'}.get(cue['kind'])
        if name: place(result, effects[name], rate, cue['time'], .45 if name == 'rise' else .55)
    for i, cut in enumerate(cuts):
        if cut['beat_start']:
            place(result, effects['whoosh'], rate, cut['t'] - .18, .16)
            place(result, effects['thud'], rate, cut['t'], .38)
        else:
            name = ('swish', 'tick', 'thud')[i % 3]
            place(result, effects[name], rate, cut['t'] - (.04 if i % 3 == 0 else 0), (.20, .22, .26)[i % 3])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('episode', type=Path)
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    ep = load_episode(args.episode)
    work = ep.directory / 'work'
    meta = json.loads((work / 'voice.json').read_text())
    plan = plan_mix(ep, meta)
    _cuts = json.loads((work / 'cuts.json').read_text())
    cuts = _cuts['cuts'] if isinstance(_cuts, dict) else _cuts
    plan['cuts'] = cuts
    print(json.dumps(plan, indent=2, ensure_ascii=False), flush=True)
    if args.dry_run: return
    outputs = [work / 'final.wav', ep.directory / 'final.mp4']
    if any(p.exists() for p in outputs): raise FileExistsError('Refusing to overwrite final.wav or final.mp4')
    rate = int(meta['rate'])
    voice = np.load(work / 'voice.npy', allow_pickle=False)
    if voice.ndim != 1 or rate <= 0 or len(voice) == 0: raise ValueError('voice must be a nonempty mono array with positive rate')
    tracks = {name: decode(Path(row['file']), rate, row['offset'], meta['dur'] + 4) for name, row in plan['tracks'].items()}
    bed = build_bed(len(voice), rate, tracks['bed'], tracks['climax'], tracks['end_theme'], plan['climax_start'], plan['voice_end'])
    mixed = mix.narration_mix(voice, rate, bed)
    v = mixed.voice if mixed.voice.ndim == 1 else mixed.voice.mean(axis=0)
    b = mixed.bed if mixed.bed.ndim == 1 else mixed.bed.mean(axis=0)
    result = shape_mix(v, b, rate, plan['cues'], plan['climax_start'], plan['voice_end'])
    add_effects(result, rate, plan, cuts)
    with tempfile.TemporaryDirectory(prefix='series-audio-') as tmp:
        raw, mastered, video = (Path(tmp) / n for n in ('raw.wav', 'final.wav', 'final.mp4'))
        sf.write(raw, result, rate, subtype='FLOAT')
        info = mix.master_or_glue(raw, mastered, rate=rate)
        subprocess.run(['ffmpeg', '-v', 'error', '-i', str(work / 'video.mp4'), '-i', str(mastered), '-map', '0:v:0', '-map', '1:a:0', '-c:v', 'copy', '-c:a', 'aac', '-ar', '48000', '-ac', '2', '-b:a', '192k', '-shortest', str(video)], check=True)
        for _ in range(3):     # the encoded file is what is gated: fit loudness into -15..-13 LUFS and true peak <= -1.5 dBTP, then re-encode
            lufs, peak = measure_encoded(video)
            if -15.0 < lufs < -13.0 and peak <= -1.55:
                break
            gain_db = -14.5 - lufs
            fitted = Path(tmp) / 'fitted.wav'
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(mastered), '-af', f'volume={gain_db:.2f}dB,alimiter=limit=0.80:attack=5:release=60:level=disabled',
                            '-c:a', 'pcm_s16le', str(fitted)], check=True)
            fitted.replace(mastered)
            video.unlink()
            subprocess.run(['ffmpeg', '-v', 'error', '-i', str(work / 'video.mp4'), '-i', str(mastered), '-map', '0:v:0', '-map', '1:a:0', '-c:v', 'copy', '-c:a', 'aac', '-ar', '48000', '-ac', '2', '-b:a', '192k', '-shortest', str(video)], check=True)
            print(f'loudness {lufs:.1f} LUFS / peak {peak:.2f} dBTP outside the gate; applied {gain_db:+.2f} dB with a true-peak limiter and re-encoded')
        for source, target in ((mastered, outputs[0]), (video, outputs[1])):
            with target.open('xb') as out, source.open('rb') as src:
                import shutil
                shutil.copyfileobj(src, out)
        write_music_credits(ep)
        print(json.dumps(info, default=str))

if __name__ == '__main__':
    main()
