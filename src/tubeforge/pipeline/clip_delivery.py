"""Measured audio correction before engine outputs become TubeForge artifacts."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import tempfile
import time

from tubeforge.core import runtime_settings
from tubeforge.core.errors import ProviderValidationError, RetryableProviderError
from tubeforge.pipeline.clip_quality import _run
from tubeforge.rendering.loudness import (
    LOUDNESS_VERSION, LoudnessCancelled, analyze, second_pass_filter,
)

PROFILE = "source-clip-audio-v2"


def _digest(path, deadline, cancelled):
    result = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            if cancelled and cancelled():
                raise LoudnessCancelled('clip audio correction cancelled')
            if time.monotonic() >= deadline:
                raise RetryableProviderError('clip audio correction timed out')
            result.update(chunk)
    return result.hexdigest()


def _in_range(measured):
    return -15 <= measured['input_i'] <= -13 and measured['input_tp'] <= -1.5


def prepare(path: Path, work_dir: Path, *, cancelled=None) -> Path:
    deadline = time.monotonic() + runtime_settings.shared().value('clips.qa_timeout_seconds', 180)
    source_hash = _digest(path, deadline, cancelled)
    source_map = path.with_suffix('.source_map.json')
    source_map_hash = _digest(source_map, deadline, cancelled) if source_map.is_file() else None
    identity = hashlib.sha256(json.dumps([PROFILE, LOUDNESS_VERSION, source_hash, source_map_hash, 'aac-192k-48k-shortest']).encode()).hexdigest()
    directory = work_dir / 'delivery'
    target = directory / (identity + '.mp4')
    record = directory / (identity + '.json')
    if target.exists() and record.exists():
        saved = json.loads(record.read_text())
        if (saved.get('source_sha256') != source_hash or saved.get('source_map_sha256') != source_map_hash or saved.get('profile') != PROFILE
                or saved.get('sha256') != _digest(target, deadline, cancelled)):
            raise ProviderValidationError('stored clip audio correction changed')
        return target
    measured = analyze(path, ffmpeg='ffmpeg', deadline=deadline, cancelled=cancelled, poll_seconds=.1)
    if _in_range(measured):
        return path
    directory.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(dir=directory, suffix='.mp4')
    os.close(handle)
    temporary = Path(name)
    metadata_temp = None
    try:
        _run(['ffmpeg', '-v', 'error', '-y', '-i', str(path), '-map', '0:v:0', '-map', '0:a:0',
              '-c:v', 'copy', '-af', second_pass_filter(measured), '-c:a', 'aac', '-b:a', '192k',
              '-ar', '48000', '-shortest', '-movflags', '+faststart', str(temporary)], deadline, cancelled)
        encoded = analyze(temporary, ffmpeg='ffmpeg', deadline=deadline, cancelled=cancelled, poll_seconds=.1)
        if not _in_range(encoded):
            raise ProviderValidationError(f"corrected clip audio remains outside target: {encoded['input_i']:.2f} LUFS / {encoded['input_tp']:.2f} dBTP")
        saved = {'profile': PROFILE, 'source_sha256': source_hash, 'source_map_sha256': source_map_hash,
                 'sha256': _digest(temporary, deadline, cancelled), 'measured': encoded}
        with temporary.open('rb') as stream:
            os.fsync(stream.fileno())
        with tempfile.NamedTemporaryFile(mode='w', dir=directory, delete=False) as stream:
            metadata_temp = Path(stream.name)
            json.dump(saved, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(metadata_temp, record)
        metadata_temp = None
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
        if metadata_temp is not None:
            metadata_temp.unlink(missing_ok=True)
    return target
