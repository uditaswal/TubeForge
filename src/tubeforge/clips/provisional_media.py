"""One separately named, never-publishable preview of a completed analysis window."""
from __future__ import annotations

from dataclasses import replace
import asyncio
import hashlib
import json
from pathlib import Path
import time
import threading

from .progressive import identity
from .utils.async_helpers import run_in_thread

PROFILE = "provisional-clip-v1"


def _hash(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def read_preview(work_dir: Path, *, verify: bool = True) -> dict | None:
    directory = Path(work_dir) / "provisional"
    record = directory / "preview.json"
    if not record.exists():
        return None
    if directory.is_symlink() or record.is_symlink() or record.stat().st_size > 128_000:
        raise ValueError("early-preview record is invalid")
    saved = json.loads(record.read_text(encoding="utf-8"))
    if (not isinstance(saved, dict) or saved.get("profile") != PROFILE or saved.get("provisional") is not True
            or saved.get("publishable") is not False):
        raise ValueError("early-preview contract changed")
    relative = Path(saved["path"])
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("early-preview path is invalid")
    path = directory / relative
    if (path.suffix.lower() != ".mp4" or path.is_symlink() or not path.is_file()
            or not path.resolve(strict=True).is_relative_to(directory.resolve())
            or path.stat().st_size != saved["size_bytes"]):
        raise ValueError("early-preview media changed")
    if verify and _hash(path) != saved["checksum_sha256"]:
        raise ValueError("early-preview checksum changed")
    return saved


def media_path(work_dir: Path, saved: dict) -> Path:
    return Path(work_dir) / "provisional" / saved["path"]


async def render_preview(engine, request, raw, status, source, *, should_cancel=None, finalize=None):
    # Lazy imports keep the engine's entry point acyclic and all calls inside clips/.
    from .ai import (TranscriptAnalysis, _parse_transcript_lines, _parse_transcript_spans,
                     _segment_bounds_seconds, _validate_segments, dedupe_overlapping_segments)
    from .engine import ClipAnalysis, ClipEngine, FileClipStore
    from .revision_source import prepare
    from .cancellation import TaskCancelled

    binding = identity({"profile": PROFILE, "source": source["source_id"], "url": request.url,
                        "captions": request.captions, "template": request.caption_template,
                        "seconds": request.early_preview_seconds, "height": request.max_height})
    directory = Path(request.work_dir) / "provisional"
    directory.mkdir(parents=True, exist_ok=True)
    saved = await run_in_thread(read_preview, request.work_dir)
    if saved is not None:
        if saved["request_identity"] != binding:
            raise ValueError("the saved early preview belongs to different inputs")
        # Coverage updates cannot replace a ready preview or regress its progress.
        if status["completed_windows"] >= saved.get("completed_windows", 0):
            saved = {**saved, **status, "publishable": False}
            FileClipStore._write(directory / "preview.json", saved)
        return saved

    parsed = TranscriptAnalysis.model_validate(raw)
    candidates = dedupe_overlapping_segments(_validate_segments(
        parsed.most_relevant_segments, _parse_transcript_lines(source["transcript"]),
        _parse_transcript_spans(source["transcript"]), request.clip_length,
    ))
    for candidate in candidates:
        start, end = _segment_bounds_seconds(candidate)
        end = min(end, start + request.early_preview_seconds, start + (request.max_clip_seconds or 60))
        words = [word for word in source["transcript_data"]["words"]
                 if float(word["start"]) / 1000 >= start and float(word["end"]) / 1000 <= end
                 and float(word["end"]) > float(word["start"])]
        if not words:
            continue
        start, end = float(words[0]["start"]) / 1000, float(words[-1]["end"]) / 1000
        if end - start <= 0.05:
            continue
        ranges_us = [[round(start * 1_000_000), round(end * 1_000_000)]]
        candidate_id = "preview-" + identity([source["source_id"], ranges_us])
        segment = {**candidate.model_dump(mode="json"), "source_ranges": [[start, end]],
                   "start_time": f"{start:.6f}", "end_time": f"{end:.6f}", "exact_edit": True}
        preview_request = replace(request, work_dir=directory / "render" / candidate_id,
                                  clip_count=1, early_previews=False)
        stopped = threading.Event()

        async def cancelled():
            if should_cancel and await should_cancel():
                stopped.set()
            return stopped.is_set()

        if await cancelled():
            raise TaskCancelled()
        # The ordinary worker keeps its heavy-work and ownership lease for this
        # callback. Retain it until a synchronous source restore has stopped.
        preparation = asyncio.create_task(run_in_thread(
            prepare, preview_request, source["source_id"], segment, source["transcript_data"],
            duration=source["duration"], cancelled=stopped.is_set,
        ))
        try:
            while not preparation.done():
                await asyncio.wait({preparation}, timeout=.2)
                await cancelled()
            path = await preparation
        except BaseException:
            stopped.set()
            while not preparation.done():
                try:
                    await asyncio.shield(preparation)
                except asyncio.CancelledError:
                    continue
                except BaseException:
                    break
            if preparation.done() and not preparation.cancelled():
                preparation.exception()
            raise
        if await cancelled():
            raise TaskCancelled()
        preview_engine = ClipEngine(FileClipStore(preview_request.work_dir / "state"),
                                    transport=engine.transport, whisper_model=engine.whisper_model)
        result = await preview_engine.render(
            preview_request, ClipAnalysis(video_path=str(path), segments=[segment]),
            should_cancel=cancelled, preserve_source=True, _session_active=True, max_short_side=360,
        )
        if await cancelled():
            raise TaskCancelled()
        if len(result.clips) != 1:
            raise ValueError("the provisional preview did not produce exactly one video")
        if finalize:
            result.clips = await finalize(result.clips)
            if await cancelled():
                raise TaskCancelled()
            if len(result.clips) != 1:
                raise ValueError("provisional delivery did not return exactly one preview")
        video = Path(result.clips[0]["path"])
        saved = {**status, "profile": PROFILE, "publishable": False, "request_identity": binding,
                 "candidate_id": candidate_id, "source_id": source["source_id"], "source_ranges_us": ranges_us,
                 "path": str(video.relative_to(directory)), "checksum_sha256": await run_in_thread(_hash, video),
                 "size_bytes": video.stat().st_size, "first_playable_seconds": time.time() - status["started_at"],
                 "duration": end - start, "label": "Provisional excerpt; final clips may differ"}
        FileClipStore._write(directory / "preview.json", saved)
        return saved
    return None
