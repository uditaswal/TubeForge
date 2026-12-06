"""Check an episode's encoded video and write a machine-readable QA report."""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import math
import re
import subprocess
import tempfile
from fractions import Fraction
from pathlib import Path
from scripts.series.episode_spec import load_episode
from scripts.series.add_licensed_track import DEFAULT_ROOT, load_track


def gate(ok, detail):
    return {'status': 'PASS' if ok else 'FAIL', 'detail': detail}


def probe_gates(probe):
    streams = probe.get('streams', [])
    video = next((s for s in streams if s.get('codec_type') == 'video'), {})
    audio = [s for s in streams if s.get('codec_type') == 'audio']
    try:
        fps = float(Fraction(video.get('avg_frame_rate', '0/1')))
    except (ValueError, ZeroDivisionError, TypeError):
        fps = 0
    try:
        duration = float(probe.get('format', {}).get('duration', 0))
    except (ValueError, TypeError):
        duration = 0
    return {'resolution': gate(video.get('width') == 1080 and video.get('height') == 1920, [video.get('width'), video.get('height')]),
            'frame_rate': gate(any(abs(fps - x) < .01 for x in (24, 30)), fps),
            'duration': gate(math.isfinite(duration) and 25 <= duration <= 65, duration if math.isfinite(duration) else None),
            'audio': gate(any(s.get('codec_name') == 'aac' for s in audio), [s.get('codec_name') for s in audio])}


def loudness_gate(lufs, peak):
    valid = all(isinstance(x, (float, int)) and math.isfinite(x) for x in (lufs, peak))
    return gate(valid and -15 <= lufs <= -13 and peak <= -1.5, {'integrated_lufs': lufs if valid else None, 'true_peak_dbtp': peak if valid else None})


def parse_ebur128(output):
    # FFmpeg prints intermediate reports; the final summary is authoritative.
    summary = output.rsplit('Summary:', 1)[-1]
    loudness = re.findall(r'I:\s*(-?(?:\d+(?:\.\d+)?|inf))\s*LUFS', summary)
    peak = re.findall(r'Peak:\s*(-?(?:\d+(?:\.\d+)?|inf))\s*dBFS', summary)
    if not loudness or not peak: raise ValueError('ffmpeg did not report integrated loudness and true peak')
    return float(loudness[-1]), float(peak[-1])


def music_licence_gate(ep):
    notes, errors, tracks = [], [], []
    for slot, value in ep.data['music'].items():
        if slot not in ('bed', 'climax', 'end_theme'):
            continue
        if isinstance(value, str):
            notes.append(f'{slot}: intake (operator statement of permission, not a verified licence)')
        else:
            try:
                row = load_track(value['licensed'], ep.licensed_root or DEFAULT_ROOT)
                tracks.append({'slot': slot, 'track': row['title'], 'artist': row['artist'], 'licence': row['licence'], 'url': row['source_url'], 'licence_url': row['licence_url']})
            except (ValueError, KeyError, TypeError) as exc:
                errors.append(f'{slot}: {exc}')
    status = 'FAIL' if errors else 'NOTE' if notes else 'PASS'
    return {'status': status, 'detail': errors + notes, 'tracks': tracks}


def run_qa(ep, model=None):
    folder = ep.directory
    video, qa = folder / 'final.mp4', folder / 'qa'
    report_path, contact = qa / 'report.json', qa / 'contact.png'
    if report_path.exists() or contact.exists(): raise FileExistsError('Refusing to overwrite existing QA output')
    qa.mkdir(exist_ok=True)
    results = {'music_licence': music_licence_gate(ep)}
    try:
        probe = subprocess.run(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(video)], capture_output=True, text=True, check=True)
        results.update(probe_gates(json.loads(probe.stdout)))
    except (OSError, subprocess.CalledProcessError, ValueError) as exc:
        results['probe'] = gate(False, str(exc))
    try:
        measurement = subprocess.run(['ffmpeg', '-nostats', '-i', str(video), '-filter_complex', 'ebur128=peak=true', '-f', 'null', '-'], capture_output=True, text=True, check=True)
        results['loudness'] = loudness_gate(*parse_ebur128(measurement.stderr))
    except (OSError, subprocess.CalledProcessError, ValueError) as exc:
        results['loudness'] = gate(False, str(exc))
    try:
        with tempfile.TemporaryDirectory(prefix='series-qa-') as tmp:
            image = Path(tmp) / 'contact.png'
            subprocess.run(['ffmpeg', '-v', 'error', '-i', str(video), '-vf', 'fps=1/3,scale=216:384,tile=6x2', '-frames:v', '1', str(image)], check=True, capture_output=True)
            with contact.open('xb') as dest, image.open('rb') as src:
                import shutil
                shutil.copyfileobj(src, dest)
        results['contact_sheet'] = gate(True, str(contact))
    except (OSError, subprocess.CalledProcessError) as exc:
        results['contact_sheet'] = gate(False, str(exc))
    missing = [name for name in ('thumb_1280x720.jpg', 'thumb_1080x1920.jpg') if not (folder / name).is_file()]
    results['thumbnails'] = gate(not missing, {'missing': missing})
    timeline = folder / 'work/timeline.json'
    wav = folder / 'work/voice.wav' if (folder / 'work/voice.wav').is_file() else folder / 'work/final.wav'   # the narration alone aligns best
    if model is None or not (model / 'model.bin').is_file():
        results['caption_drift'] = {'status': 'SKIP', 'detail': 'Whisper model not supplied or model.bin missing; no alignment run'}
    elif not timeline.is_file() or not wav.is_file():
        results['caption_drift'] = gate(False, 'work/timeline.json and work/voice.wav (or final.wav) are required')
    else:
        try:
            from scripts.caption_sync_check import check
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                status = check(wav, json.loads(timeline.read_text()), model)
            results['caption_drift'] = gate(status == 0, output.getvalue())
        except (OSError, ValueError, KeyError, RuntimeError) as exc:
            results['caption_drift'] = gate(False, str(exc))
    passed = all(item['status'] != 'FAIL' for item in results.values())
    report = {'status': 'PASS' if passed else 'FAIL', 'gates': results, 'music': results['music_licence']['tracks']}
    with report_path.open('x', encoding='utf-8') as out: json.dump(report, out, indent=2, ensure_ascii=False, allow_nan=False)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('episode', type=Path)
    parser.add_argument('--model', type=Path, help='Installed multilingual Whisper model (optional; runs alignment)')
    args = parser.parse_args()
    report = run_qa(load_episode(args.episode, allow_invalid_licensed=True), args.model)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report['status'] == 'PASS' else 1

if __name__ == '__main__':
    raise SystemExit(main())
