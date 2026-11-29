"""Measured source-clip delivery profile shared by the worker and QA command."""
from __future__ import annotations

import hashlib
import json
import math
import subprocess
import tempfile
import time
from fractions import Fraction
from pathlib import Path

from tubeforge.core import runtime_settings
from tubeforge.core.errors import ProviderValidationError, RetryableProviderError
from tubeforge.rendering.loudness import analyze, LoudnessCancelled

PROFILE = "source-clip-v1"
PREVIEW_PROFILE = "source-clip-preview-v1"


def options(plan):
    values = runtime_settings.shared()
    resolved = {
        "min_seconds": values.value("clips.qa_min_seconds", 3),
        "max_seconds": float(plan.get("max_clip_seconds") or values.value("clips.max_clip_seconds", 60)),
        "timeout_seconds": values.value("clips.qa_timeout_seconds", 180),
        "sync_tolerance_ms": values.value("clips.qa_sync_tolerance_ms", 250),
    }
    if plan.get("provisional_preview") is True:
        resolved.update(preview=True, min_seconds=1/30)
    return resolved


def _run(command, deadline, cancelled):
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        process = subprocess.Popen(command, stdout=output, stderr=errors)
        try:
            while process.poll() is None:
                if cancelled and cancelled():
                    raise LoudnessCancelled("clip quality check cancelled")
                if time.monotonic() >= deadline:
                    raise RetryableProviderError("clip quality check timed out")
                time.sleep(.1)
        finally:
            if process.poll() is None:
                process.kill()
            process.wait()
        if process.returncode:
            errors.seek(0)
            raise ProviderValidationError(errors.read(2000).decode(errors="replace"))
        output.seek(0)
        return output.read()


def validate(path: Path, *, ffmpeg="ffmpeg", ffprobe="ffprobe", cancelled=None, **settings):
    preview = settings.get("preview") is True
    report = {"profile": PREVIEW_PROFILE if preview else PROFILE, "quality_inputs": settings,
              "passed": False, "findings": [], "media": {}}
    if preview:
        report["publishable"] = False
    deadline = time.monotonic() + float(settings["timeout_seconds"])
    def check(code, passed, message):
        report["findings"].append({"code": code, "severity": "info" if passed else "error", "message": message})

    try:
        digest = hashlib.sha256()
        with path.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                if cancelled and cancelled():
                    raise LoudnessCancelled("clip quality check cancelled")
                if time.monotonic() >= deadline:
                    raise RetryableProviderError("clip quality check timed out")
                digest.update(chunk)
    except OSError as error:
        check("clip_file", False, str(error))
        return report
    report["final_checksum_sha256"] = digest.hexdigest()
    try:
        raw = json.loads(_run([
            ffprobe, "-v", "error", "-show_entries",
            "format=duration:stream=codec_type,width,height,duration,start_time,r_frame_rate",
            "-of", "json", str(path),
        ], deadline, cancelled))
        video = next((item for item in raw["streams"] if item["codec_type"] == "video"), None)
        audio = next((item for item in raw["streams"] if item["codec_type"] == "audio"), None)
        check("clip_streams", video is not None and audio is not None, "Video and audio streams are required")
        if video is None or audio is None:
            return report
        duration = float(raw["format"]["duration"])
        fps = float(Fraction(video["r_frame_rate"]))
        expected_geometry = (360, 640) if preview else (1080, 1920)
        check("clip_geometry", (video.get("width"), video.get("height")) == expected_geometry,
              f"{'Provisional preview' if preview else 'Delivery'} frame must be {expected_geometry[0]} by {expected_geometry[1]}")
        check("clip_frame_rate", math.isfinite(fps) and abs(fps - 30) < .01, "Delivery frame rate must be 30 fps")
        check("clip_duration", math.isfinite(duration) and settings["min_seconds"] <= duration <= settings["max_seconds"] + 1 / 30,
              f"Duration {duration:.3f}s must fit the job bounds")
        start_delta = abs(float(video.get("start_time", 0)) - float(audio.get("start_time", 0)))
        end_delta = abs(float(video.get("start_time", 0)) + float(video["duration"])
                        - float(audio.get("start_time", 0)) - float(audio["duration"]))
        tolerance = settings["sync_tolerance_ms"] / 1000
        check("clip_sync", math.isfinite(start_delta + end_delta) and max(start_delta, end_delta) <= tolerance,
              f"Audio/video start drift {start_delta:.3f}s, end drift {end_delta:.3f}s")
        _run([ffmpeg, "-nostdin", "-v", "error", "-xerror", "-i", str(path),
              "-map", "0:v:0", "-map", "0:a:0", "-threads", "1", "-f", "null", "-"], deadline, cancelled)
        check("clip_decode", True, "Entire selected video and audio decoded")
        levels = analyze(path, ffmpeg=ffmpeg, deadline=deadline, cancelled=cancelled, poll_seconds=.1)
        check("clip_loudness", -15 <= levels["input_i"] <= -13,
              f"Encoded integrated loudness {levels['input_i']:.2f} LUFS")
        check("clip_true_peak", levels["input_tp"] <= -1.5, f"Encoded true peak {levels['input_tp']:.2f} dBTP")
        report["media"] = {"duration_seconds": duration, "width": video["width"], "height": video["height"],
                           "fps": fps, "audio_start_delta": start_delta, "audio_end_delta": end_delta,
                           "loudness": levels}
    except (ProviderValidationError, OSError, ValueError, KeyError, TypeError, StopIteration, ZeroDivisionError) as error:
        check("clip_media_validation", False, str(error)[:1000])
    report["passed"] = not any(item["severity"] == "error" for item in report["findings"])
    return report
