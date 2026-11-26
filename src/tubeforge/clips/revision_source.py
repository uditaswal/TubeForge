"""Restore revision inputs without running transcription or moment selection."""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import tempfile

from .cancellation import TaskCancelled
from .youtube_source import local_ranges_for, load_time_map, materialize_clip_source, save_time_map, shift_transcript

PROFILE = 'revision-source-v1'


def _hash(path, cancelled):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            _check(cancelled)
            digest.update(chunk)
    return digest.hexdigest()


def _check(cancelled):
    if cancelled and cancelled():
        raise TaskCancelled('cancelled while restoring clip source')


def _write(path, payload):
    with path.open('w') as stream:
        json.dump(payload, stream, sort_keys=True, allow_nan=False)
        stream.flush()
        os.fsync(stream.fileno())


def _ranges(segment):
    ranges = segment.get('source_ranges')
    if not isinstance(ranges, list) or not ranges:
        raise ValueError('revision requires explicit source ranges')
    result = []
    for pair in ranges:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ValueError('invalid revision source range')
        start, end = map(float, pair)
        if not math.isfinite(start + end) or start < 0 or end - start <= .05:
            raise ValueError('each revision source range must exceed 50 milliseconds')
        result.append((start, end))
    return result


def _verify(path, ranges, cancelled):
    _check(cancelled)
    # Mapping requires complete coverage, not the nearest available section.
    local_ranges_for(path, ranges, strict=True)
    if load_time_map(path) is None:
        from .media.ffmpeg import ffprobe_duration
        duration = ffprobe_duration(path)
        if not math.isfinite(duration) or duration <= 0 or max(end for _, end in ranges) > duration + 1/30:
            raise ValueError('restored source does not cover the edited ranges')


def prepare(request, video_id, segment, transcript_data, *, duration, cancelled=None):
    """Publish a private, checksum-bound input and its shifted saved word map."""
    ranges = _ranges(segment)
    if not isinstance(transcript_data, dict) or not isinstance(transcript_data.get('words'), list) or not transcript_data['words']:
        raise ValueError('saved word timings are unavailable; analyze the source before editing')
    transcript_json = json.dumps(transcript_data, sort_keys=True, allow_nan=False)
    inputs = {'profile': PROFILE, 'source_id': video_id, 'ranges': ranges, 'duration': duration,
              'height': request.max_height, 'transcript_sha256': hashlib.sha256(transcript_json.encode()).hexdigest()}
    identity = hashlib.sha256(json.dumps(inputs, sort_keys=True, allow_nan=False).encode()).hexdigest()
    parent = Path(request.work_dir) / 'revision-sources'
    folder = parent / identity
    target = folder / 'source.mp4'
    record = folder / 'prepared.json'
    _check(cancelled)
    if folder.exists():
        saved = json.loads(record.read_text())
        if saved.get('inputs') != json.loads(json.dumps(inputs)):
            raise ValueError('saved revision source inputs changed')
        if not {'source.mp4', 'source.transcript_cache.json'} <= set(saved.get('files', {})):
            raise ValueError('saved revision source is incomplete')
        for filename, checksum in saved['files'].items():
            if filename not in {'source.mp4', 'source.timeline.json', 'source.transcript_cache.json'} or _hash(folder/filename, cancelled) != checksum:
                raise ValueError('saved revision source changed')
        _verify(target, ranges, cancelled)
        return target
    parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(dir=parent, prefix='.preparing-'))
    try:
        if getattr(request, 'source_type', 'youtube') == 'upload':
            # A stored upload is already durable and its timeline is the source time: nothing is downloaded or mapped.
            from .media.upload_ingest import _stored_path
            source = _stored_path(request.url)
            if source is None or not source.is_file():
                raise ValueError('the uploaded recording is no longer stored; upload it again')
        else:
            source = materialize_clip_source(request.url, video_id, [segment], task_id=identity,
                                             duration=duration)
        _check(cancelled)
        _verify(source, ranges, cancelled)
        media = temporary / 'source.mp4'
        try:
            os.link(source, media)
        except OSError:
            with source.open('rb') as incoming, media.open('wb') as outgoing:
                for chunk in iter(lambda: incoming.read(1024 * 1024), b''):
                    _check(cancelled)
                    outgoing.write(chunk)
        time_map = load_time_map(source)
        if time_map is not None:
            save_time_map(media, time_map)
        words = shift_transcript(transcript_data, time_map) if time_map is not None else transcript_data
        if not words.get('words'):
            raise ValueError('saved word timings do not cover the restored source')
        _write(media.with_suffix('.transcript_cache.json'), words)
        files = {path.name: _hash(path, cancelled) for path in temporary.iterdir() if path.is_file()}
        _write(temporary/'prepared.json', {'inputs': inputs, 'files': files})
        for path in temporary.iterdir():
            with path.open('rb') as stream:
                os.fsync(stream.fileno())
        _check(cancelled)
        os.replace(temporary, folder)
        return target
    finally:
        shutil.rmtree(temporary, ignore_errors=True)
