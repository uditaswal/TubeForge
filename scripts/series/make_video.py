"""Build the silent illustrated episode video from local stills and narration timing."""
from __future__ import annotations

import argparse
import json
import logging
import os
import subprocess
import tempfile
import time
from pathlib import Path

import numpy as np
from scripts.series.episode_spec import ROOT, load_episode, video_work_lock
from tubeforge.media import mastering, word_timing
from scripts.series import parallax
from tubeforge.rendering.illustrated.renderer import phrase_timings

FPS = 30
DEFAULT_CROPS = [(0, 0, 1), (0, .08, .85), (.15, 0, .85), (0, .15, .80)]   # large windows: faces stay inside the frame
FONT = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
OVERLAY_ACCENTS = {
    'citation': '0xE8B84B',
    'term_card': '0xF4C95D',
    'lineage': '0x7AD7F0',
    'callout': '0xFF9F5A',
}


def build_shots(stills, starts, duration, target=2.4):
    if not starts or starts[0] != 0 or any(b <= a for a, b in zip(starts, starts[1:])) or duration <= starts[-1]:
        raise ValueError('voice starts must begin at zero and increase within duration')
    by_line = {i: still for still in stills for i in still['lines']}
    if set(by_line) != set(range(len(starts))):
        raise ValueError('stills must cover all voice lines')
    shots, counts = [], {}
    for i, (start, end) in enumerate(zip(starts, starts[1:] + [duration])):
        still = by_line[i]
        crops = [crop for crop in still.get('crops', DEFAULT_CROPS) if crop[2] >= .6]
        if not crops:
            raise ValueError(f"still {still['id']} has no crop with size >= 0.6")
        count = 1 if still.get('video_clip') else max(1, round((end - start) / target))
        length = (end - start) / count
        for j in range(count):
            n = counts.get(still['id'], 0)
            shot = {'t': start + j * length, 'dur': length, 'still': still['id'],
                    'crop': crops[n % len(crops)], 'beat_start': j == 0}
            if still.get('video_clip'):
                shot['video_clip'] = still['video_clip']
            shots.append(shot)
            counts[still['id']] = n + 1
    return shots


def build_caption_events(captions, starts, duration, words=()):
    events = []
    for i, (phrases, start, end) in enumerate(zip(captions, starts, starts[1:] + [duration], strict=True)):
        for cue in phrase_timings(phrases, start, end, [w for w in words if w.scene == i], scene=i, count_bars=True):
            lines = cue.phrase.split('|')
            if len(lines) > 2:
                raise ValueError('video captions may have at most two displayed lines')
            events.append((cue.start, cue.end, lines))
    return events


def build_timeline(spoken_lines, captions, starts, duration, words=(), voice_end=None):
    """The schedule actually used, in the format scripts/caption_sync_check.py reads (scene ids are 1-based)."""
    ends = list(starts[1:]) + [duration]
    rows = []
    for i, (phrases, start, end) in enumerate(zip(captions, starts, ends, strict=True)):
        for cue in phrase_timings(phrases, start, end, [w for w in words if w.scene == i], scene=i, count_bars=True):
            rows.append({'text': cue.phrase, 'start': round(cue.start, 3), 'end': round(cue.end, 3), 'scene': i + 1})
    return {'scenes': [{'id': i + 1, 'start': a, 'end': b} for i, (a, b) in enumerate(zip(starts, ends, strict=True))],
            'captions': rows,
            'voice_lines': [{'scene': i + 1, 'text': t, 'start': a, 'end': (min(b, voice_end) if voice_end else b)} for i, (t, a, b) in enumerate(zip(spoken_lines, starts, ends, strict=True))]}


def escape_text(text):
    # FFmpeg filter parser and drawtext expansion both process this string.
    return text.replace('\\', r'\\\\').replace("'", r"'\\\''").replace(':', r'\:').replace('%', r'\%').replace(',', r'\,').replace(';', r'\;').replace('[', r'\[').replace(']', r'\]')


def build_overlay_events(overlays, starts, duration):
    """Map episode editorial overlays (citation, term_card, lineage, callout) onto line timestamps."""
    if not overlays:
        return []
    ends = list(starts[1:]) + [duration]
    events = []
    for ov in overlays:
        idx = int(ov['line'])
        start = float(starts[idx])
        end = float(ends[idx])
        events.append((start, end, ov['kind'], ov['title'].strip(), (ov.get('subtitle') or '').strip()))
    return events


def build_filter(shots, events, living=False, clips=False, overlays=(), fps=FPS):
    parts = []
    for n, shot in enumerate(shots):
        if shot.get('video_clip'):
            # Hybrid Veo/Flow micro-clip: cover-fit to 1080x1920 at target fps and trim to shot duration.
            parts.append(
                f"[{n}:v]scale=1080:1920:force_original_aspect_ratio=increase,"
                f"crop=1080:1920,fps={fps},setsar=1,trim=duration={shot['dur']:.6f},setpts=PTS-STARTPTS[v{n}]"
            )
            continue
        if clips:     # pre-rendered parallax clips: just normalise and cut to length
            parts.append(f"[{n}:v]fps={fps},setsar=1,trim=duration={shot['dur']:.6f},setpts=PTS-STARTPTS[v{n}]")
            continue
        x, y, size = shot['crop']
        duration = shot['dur']
        frames = int(duration * fps) + 2
        z = f'1+0.07*on/{frames}' if n % 2 == 0 else f'1.07-0.07*on/{frames}'
        base = (f"[{n}:v]crop='min(iw,ih*9/16)':'min(ih,iw*16/9)',"
                f'crop=iw*{size}:ih*{size}:iw*{x}:ih*{y},scale=1188:2112:flags=lanczos,')
        if living:
            # A translucent, slightly larger copy drifts against the camera layer.
            parts.append(base + f'split=2[a{n}][b{n}]')
            parts.append(f"[a{n}]zoompan=z='{z}':x='iw/2-iw/zoom/2+2*sin(on/90)':y='ih/2-ih/zoom/2':d={frames}:s=1080x1920:fps={fps}[aout{n}]")
            parts.append(f"[b{n}]zoompan=z='{z}+0.02':x='iw/2-iw/zoom/2-2*sin(on/90)':y='ih/2-ih/zoom/2':d={frames}:s=1080x1920:fps={fps},format=yuva420p,colorchannelmixer=aa=0.08[bout{n}]")
            parts.append(f'[aout{n}][bout{n}]overlay=shortest=1,vignette=PI/8,setsar=1,trim=duration={duration:.6f},setpts=PTS-STARTPTS[v{n}]')
        else:
            parts.append(base + f"zoompan=z='{z}':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d={frames}:s=1080x1920:fps={fps},setsar=1,trim=duration={duration:.6f},setpts=PTS-STARTPTS[v{n}]")
    parts.append(''.join(f'[v{n}]' for n in range(len(shots))) + f'concat=n={len(shots)}:v=1:a=0[cat]')
    draws = []
    # Editorial overlays sit in the upper safe zone (y=225..345, x=64..920) above the action and caption zones.
    for start, end, kind, title, subtitle in overlays:
        accent = OVERLAY_ACCENTS.get(kind, '0xE8B84B')
        box_h = 112 if subtitle else 68
        enable = f"gte(t,{start:.3f})*lt(t,{end:.3f})"
        draws.append(f"drawbox=x=64:y=225:w=856:h={box_h}:color=0x0B0E18@0.78:t=fill:enable='{enable}'")
        draws.append(f"drawbox=x=64:y=225:w=10:h={box_h}:color={accent}@0.95:t=fill:enable='{enable}'")
        draws.append(f"drawtext=fontfile={FONT}:text='{escape_text(title)}':fontcolor={accent}:fontsize=34:x=94:y=242:enable='{enable}'")
        if subtitle:
            draws.append(f"drawtext=fontfile={FONT}:text='{escape_text(subtitle)}':fontcolor=0xF3F4F6:fontsize=28:x=94:y=288:enable='{enable}'")
    for start, end, lines in events:
        for k, line in enumerate(lines):
            draws.append(f"drawtext=fontfile={FONT}:text='{escape_text(line)}':fontcolor=yellow:fontsize=60:borderw=7:bordercolor=black:x=(w-text_w)/2:y=h-{500-k*98}:enable='gte(t,{start:.3f})*lt(t,{end:.3f})'")
    parts.append('[cat]' + (','.join(draws) if draws else 'null') + '[vout]')
    return ';\n'.join(parts)


def probe_clip_duration(path: Path) -> float:
    """Return conservative video-stream duration in seconds via ffprobe, raising ValueError if unreadable."""
    out = subprocess.run(
        ['ffprobe', '-v', 'error', '-select_streams', 'v:0',
         '-show_entries', 'stream=duration:format=duration', '-of', 'json', str(path)],
        capture_output=True, text=True, check=False,
    )
    if out.returncode != 0:
        raise ValueError(f'Cannot probe video_clip {path}: {out.stderr.strip()[:160]}')
    try:
        data = json.loads(out.stdout)
    except ValueError as exc:
        raise ValueError(f'Unreadable ffprobe JSON for {path}') from exc
    candidates: list[float] = []
    for stream in data.get('streams') or []:
        raw = stream.get('duration')
        if raw not in (None, '', 'N/A'):
            try:
                val = float(raw)
                if val > 0:
                    candidates.append(val)
            except ValueError:
                pass
    fmt_raw = (data.get('format') or {}).get('duration')
    if fmt_raw not in (None, '', 'N/A'):
        try:
            val = float(fmt_raw)
            if val > 0:
                candidates.append(val)
        except ValueError:
            pass
    if not candidates:
        raise ValueError(f'Non-positive or missing video stream duration for {path}')
    # Take min(video_stream_duration, format_duration) so container padding never masks a shorter video stream.
    return min(candidates)


VIDEO_OUTPUTS = ('timeline.json', 'video-filter.txt', 'cuts.json', 'video.mp4')
PROMOTING_MARKER = '.video-promoting'
DONE_MARKER = 'video.done.json'


def _unique_incomplete_path(path: Path, stamp: str) -> Path:
    dest = path.with_name(f'{path.name}.incomplete-{stamp}')
    n = 1
    while dest.exists():
        dest = path.with_name(f'{path.name}.incomplete-{stamp}-{n}')
        n += 1
    return dest


def _fsync_dir(dir_path: Path) -> None:
    fd = os.open(dir_path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write_durable(path: Path, text: str) -> None:
    with path.open('w', encoding='utf-8') as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    _fsync_dir(path.parent)


def recover_incomplete_outputs(work: Path) -> list[Path]:
    """Detect and recover from an interrupted promotion before rendering.

    If ``.video-promoting`` is present or only a partial/empty subset of outputs exists, moves the incomplete files
    aside (never deleting them) so the next run can render cleanly. Raises FileExistsError only when a complete,
    non-empty set of validated outputs already exists without an active promoting marker.
    """
    promoting = work / PROMOTING_MARKER
    existing = [work / name for name in VIDEO_OUTPUTS if (work / name).exists()]
    complete = all((work / name).is_file() and (work / name).stat().st_size > 0 for name in VIDEO_OUTPUTS)
    done_marker = work / DONE_MARKER
    done_marker_valid = True
    if done_marker.exists():
        try:
            meta = json.loads(done_marker.read_text(encoding='utf-8'))
            done_marker_valid = isinstance(meta, dict) and set(VIDEO_OUTPUTS).issubset(set(meta.get('files') or []))
        except (OSError, ValueError, TypeError):
            done_marker_valid = False
    if not promoting.exists() and complete and done_marker_valid:
        raise FileExistsError('Video output already exists; preserve or move existing work before rendering.')
    done_part = work / f'{DONE_MARKER}.part'
    if not promoting.exists() and not existing and not done_marker.exists() and not done_part.exists():
        return []
    stamp = time.strftime('%Y%m%d-%H%M%S')
    moved: list[Path] = []
    for path in existing:
        dest = _unique_incomplete_path(path, stamp)
        os.replace(path, dest)
        moved.append(dest)
    if done_marker.exists():
        os.replace(done_marker, _unique_incomplete_path(done_marker, stamp))
    if done_part.exists():
        done_part.unlink()
    if promoting.exists():
        promoting.unlink()
    logging.warning('Recovered interrupted video promotion in %s: moved %d partial file(s) aside.', work, len(moved))
    return moved


def promote_staged_video(stage_dir: Path, work: Path, expected_duration: float) -> float:
    """Validate staged video duration and promote all outputs with a promoting/completion marker protocol."""
    staged_video = stage_dir / 'video.mp4'
    rendered_dur = probe_clip_duration(staged_video)
    if abs(rendered_dur - expected_duration) > 0.35:
        raise RuntimeError(f'Rendered video duration {rendered_dur:.2f}s differs from narration duration {expected_duration:.2f}s')
    promoting = work / PROMOTING_MARKER
    _write_durable(promoting, json.dumps({'started': time.time(), 'expected_duration': expected_duration}))
    for name in VIDEO_OUTPUTS:
        os.replace(stage_dir / name, work / name)
    _fsync_dir(work)
    done_tmp = work / f'{DONE_MARKER}.part'
    _write_durable(done_tmp, json.dumps({'duration': rendered_dur, 'files': list(VIDEO_OUTPUTS)}, indent=1))
    os.replace(done_tmp, work / DONE_MARKER)
    _fsync_dir(work)
    promoting.unlink()
    _fsync_dir(work)
    return rendered_dur


def validate_clip_durations(shots, ep_dir: Path, *, allow_short_clips: bool = False) -> dict[int, bool]:
    """Ensure every video_clip covers its full shot duration so concat never shifts captions or truncates audio.

    Returns a mapping ``shot_index -> needs_loop`` for shots that require bounded looping when ``allow_short_clips`` is True.
    """
    needs_loop: dict[int, bool] = {}
    for n, shot in enumerate(shots):
        rel = shot.get('video_clip')
        if not rel:
            continue
        clip_path = ep_dir / rel
        if not clip_path.is_file():
            raise FileNotFoundError(f'Missing video clip: {rel}')
        clip_dur = probe_clip_duration(clip_path)
        if clip_dur + 0.05 < shot['dur']:
            if not allow_short_clips:
                raise ValueError(
                    f"video_clip {rel} is {clip_dur:.2f}s, shorter than narration beat {shot['dur']:.2f}s; "
                    f"provide a longer clip or pass --allow-short-clips to loop cleanly."
                )
            needs_loop[n] = True
        else:
            needs_loop[n] = False
    return needs_loop


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('episode')
    parser.add_argument('--model', type=Path)
    parser.add_argument('--fps', type=int, default=FPS, choices=(24, 30), help='output frame rate (default: 30)')
    parser.add_argument('--allow-short-clips', action='store_true', help='loop short video_clips cleanly to cover the full narration beat')
    parser.add_argument('--living', action='store_true')
    parser.add_argument('--ambient', action='store_true', help='experimental ambient motion on depth-parallax shots')
    parser.add_argument('--classic', action='store_true', help='flat crop-and-push instead of the depth parallax camera')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    ep = load_episode(args.episode)
    work = ep.directory / 'work'
    meta = json.loads((work / 'voice.json').read_text(encoding='utf-8'))
    starts, duration = meta['starts'], meta['dur']
    if len(starts) != len(ep.data['lines']):
        raise ValueError('voice timing does not match narration lines')
    shots = build_shots(ep.data['stills'], starts, duration)
    words = ()
    if not args.dry_run:
        ends = starts[1:] + [meta['voice_end']]
        spans = [word_timing.LineSpan(text, a, b, i) for i, (text, a, b) in enumerate(zip(ep.data['lines'], starts, ends, strict=True))]
        voice = mastering.resample_soxr(np.load(work / 'voice.npy'), meta['rate'], word_timing.SAMPLE_RATE)
        model = args.model
        if model is None:
            snapshots = ROOT / 'data/benchmark/models/models--Systran--faster-whisper-small/snapshots'
            model = next((p.parent for p in sorted(snapshots.glob('*/model.bin'), reverse=True)), None)
        words = word_timing.align_local_lines(None, spans, model_dir=model, cache_root=ROOT / 'data/benchmark/models', audio_16k=voice).words
        if not any(w.source != 'estimate' for w in words):
            logging.warning('Word alignment unavailable; captions use estimated timing.')
    events = build_caption_events(ep.data['captions'], starts, duration, words)
    overlays = build_overlay_events(ep.data.get('overlays', []), starts, duration)
    use_parallax = (not args.classic) and parallax.model_available()
    if not args.classic and not use_parallax:
        logging.warning('Depth model missing (data/cache/depth/model_quantized.onnx); using the classic crop-and-push camera.')
    if args.ambient and not use_parallax:
        raise ValueError('--ambient requires the depth-parallax camera and its model')
    graph = build_filter(shots, events, args.living, clips=use_parallax, overlays=overlays, fps=args.fps)
    print(f'Filter size: {len(graph.encode())} bytes; shots: {len(shots)}; overlays: {len(overlays)}; fps: {args.fps}')
    for shot in shots:
        media = f"clip:{shot['video_clip']}" if shot.get('video_clip') else shot['still']
        print(f"{shot['t']:.2f} +{shot['dur']:.2f} {media} {shot['crop']} beat_start={shot['beat_start']}")
    if args.dry_run:
        return
    with video_work_lock(work):
        recover_incomplete_outputs(work)
        missing_clips = [s['video_clip'] for s in shots if s.get('video_clip') and not (ep.directory / s['video_clip']).is_file()]
        if missing_clips:
            raise FileNotFoundError(f'Missing video clips: {sorted(set(missing_clips))}')
        loop_map = validate_clip_durations(shots, ep.directory, allow_short_clips=args.allow_short_clips)
        missing = [s['still'] for s in shots if not s.get('video_clip') and not (ep.directory / 'stills' / (s['still'] + '.png')).is_file()]
        if missing:
            raise FileNotFoundError(f'Missing stills: {sorted(set(missing))}')
        timeline_payload = json.dumps(build_timeline(ep.data['lines'], ep.data['captions'], starts, duration, words, meta.get('voice_end')), ensure_ascii=False, indent=1)
        cuts_payload = json.dumps([{'t': round(s['t'], 2), 'beat_start': s['beat_start']} for s in shots[1:]], indent=2) + '\n'
        inputs = []
        clip_dir = work / ('shots-ambient' if args.ambient else 'shots')
        depths = {}
        for n, shot in enumerate(shots):
            if shot.get('video_clip'):
                if loop_map.get(n):
                    inputs += ['-stream_loop', '-1', '-t', f"{shot['dur'] + 0.2:.3f}", '-i', str(ep.directory / shot['video_clip'])]
                else:
                    inputs += ['-t', f"{shot['dur'] + 0.2:.3f}", '-i', str(ep.directory / shot['video_clip'])]
            elif use_parallax:
                clip = clip_dir / f'shot{n:02d}.mp4'
                if not clip.is_file():
                    still = ep.directory / 'stills' / (shot['still'] + '.png')
                    if shot['still'] not in depths:
                        depths[shot['still']] = parallax.depth_for(still, work / 'depth' / (shot['still'] + '.npy'))
                    parallax.render_shot(still, depths[shot['still']], shot['crop'], shot['dur'], args.fps, 1 if n % 2 == 0 else -1, n % 2 == 0, clip, ambient=args.ambient, shot_index=n)
                    print(f"parallax shot {n + 1}/{len(shots)} rendered", flush=True)
                inputs += ['-i', str(clip)]
            else:
                inputs += ['-loop', '1', '-t', f"{shot['dur'] + .2:.3f}", '-i', str(ep.directory / 'stills' / (shot['still'] + '.png'))]
        # Stage all outputs in a temporary directory inside work/ (same filesystem) and promote atomically only after duration passes.
        with tempfile.TemporaryDirectory(prefix='.video-stage-', dir=work) as stage_raw:
            stage = Path(stage_raw)
            (stage / 'timeline.json').write_text(timeline_payload, encoding='utf-8')
            graph_path = stage / 'video-filter.txt'
            graph_path.write_text(graph, encoding='utf-8')
            (stage / 'cuts.json').write_text(cuts_payload, encoding='utf-8')
            subprocess.run(['nice', '-n', '10', 'ffmpeg', '-v', 'error', '-n', *inputs, '-filter_complex_script', str(graph_path),
                            '-map', '[vout]', '-an', '-t', str(duration), '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20',
                            '-pix_fmt', 'yuv420p', '-movflags', '+faststart', str(stage / 'video.mp4')], check=True)
            promote_staged_video(stage, work, duration)


if __name__ == '__main__':
    main()
