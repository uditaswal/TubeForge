"""Runs the clip engine for a clip job, between TubeForge's durable stages.

Cancellation surfaces as ``tubeforge.clips.cancellation.TaskCancelled``. The engine is asynchronous; the worker is not. Each stage opens its own event loop, so a worker
that dies mid-stage simply repeats that stage and the engine's file-backed checkpoint resumes it.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable, Protocol


def read_early_preview(work_dir: Path) -> dict | None:
    """The only application gateway to checksum-bound provisional clip media."""
    from tubeforge.clips.provisional_media import read_preview, media_path
    saved = read_preview(work_dir)
    return {**saved, "media_path": str(media_path(work_dir, saved))} if saved else None

from tubeforge.core.config import SourceClipConfig


class ClipRunner(Protocol):
    def analyze(self, job_id: str, work_dir: Path, params: dict[str, Any], cancelled: Callable[[], bool] | None) -> dict[str, Any]: ...

    def render(self, job_id: str, work_dir: Path, params: dict[str, Any], cancelled: Callable[[], bool] | None) -> list[dict[str, Any]]: ...

    def revision_transcript(self, work_dir: Path, params: dict[str, Any], source_id: str) -> dict[str, Any]: ...

    def prepare_revision(self, job_id: str, work_dir: Path, params: dict[str, Any], *, source_id: str,
                         segment: dict[str, Any], transcript_data: dict[str, Any], source_duration: float,
                         cancelled: Callable[[], bool] | None = None) -> dict[str, Any]: ...

    def render_revision(self, job_id: str, work_dir: Path, params: dict[str, Any], analysis: dict[str, Any], *,
                        clip_identity: str, base_checksum: str, segment: dict[str, Any],
                        cancelled: Callable[[], bool] | None = None) -> list[dict[str, Any]]: ...


PROGRESS_FILE = "progress.json"


def selection_call_forecast(duration_seconds, source_window=None):
    from tubeforge.clips.analysis_windows import duration_forecast
    return duration_forecast(duration_seconds, source_window)


def write_progress(work_dir: Path, stage: str, percent: int, message: str) -> None:
    """Record what the engine is doing right now (read by the Clips page; never part of the job's durable state)."""
    try:
        work_dir.mkdir(parents=True, exist_ok=True)
        handle, temporary = tempfile.mkstemp(dir=str(work_dir), prefix=".progress", suffix=".tmp")
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump({"stage": stage, "percent": int(percent), "message": message, "updated_at": time.time()}, stream)
        os.replace(temporary, work_dir / PROGRESS_FILE)
    except OSError:
        pass  # progress is a convenience; a full disk must not fail the job


class EngineClipRunner:
    def __init__(self, config: SourceClipConfig, *, transport=None, whisper_model: str | None = None, keepalive_seconds: float = 30.0) -> None:
        self.config, self.transport, self.whisper_model, self.keepalive_seconds = config, transport, whisper_model, keepalive_seconds

    @contextlib.contextmanager
    def _keepalive(self, cancelled: Callable[[], bool] | None):
        """Poll the worker's guard while a long stage runs: a download or render can take far longer than
        the lease, and the guard renews the job and heavy-work leases only when it is polled."""
        stop = threading.Event()

        def poll() -> None:
            while not stop.wait(self.keepalive_seconds):
                try:
                    if cancelled:
                        cancelled()
                except Exception:  # a failed poll must never stop the stage; the next one retries
                    pass

        thread = threading.Thread(target=poll, daemon=True, name="clip-lease-keepalive")
        thread.start()
        try:
            yield
        finally:
            stop.set()
            thread.join(timeout=5)

    def _engine(self, work_dir: Path, params: dict[str, Any] | None = None):
        # Imported here so a worker image without the clip dependencies still starts and runs Shorts.
        from tubeforge.clips.engine import ClipEngine, FileClipStore

        return ClipEngine(FileClipStore(work_dir / "state"), transport=self.transport, whisper_model=(params or {}).get("whisper_model") or self.whisper_model)

    @staticmethod
    def request(work_dir: Path, params: dict[str, Any]):
        from tubeforge.clips.engine import ClipRequest

        from tubeforge.clipping.stored_upload import engine_reference, parse_stored_upload_url
        upload_id = parse_stored_upload_url(params["source_url"])
        source_url, source_extra = params["source_url"], {}
        if upload_id is not None:  # an operator upload: the engine reads it from the data volume, not the network
            root = Path(os.environ.get("TUBEFORGE_CLIP_UPLOAD_ROOT") or "data/clip-uploads") / "sources"
            from tubeforge.clipping.stored_upload import EXTENSIONS
            extension = next((ext for ext in EXTENSIONS if (root / f"{upload_id}.{ext}").is_file()), None)
            if extension is None:
                raise ValueError("the uploaded recording is no longer stored; upload it again")
            source_url, source_extra = engine_reference(upload_id, extension), {"source_type": "upload"}
        return ClipRequest(
            url=source_url, work_dir=work_dir, **source_extra, clip_count=int(params["clip_count"]),
            captions=bool(params["captions"]), caption_template=params.get("caption_template", "default"), engaging_only=bool(params.get("engaging_only", True)),
            max_clip_seconds=float(params["max_clip_seconds"]) if params.get("max_clip_seconds") else None,
            max_video_duration=int(params["max_source_seconds"]) if params.get("max_source_seconds") else None,
            max_download_bytes=int(params["max_download_bytes"]) if params.get("max_download_bytes") else None,
            source_window=tuple(params["source_window"]) if params.get("source_window") else None,
            cache_dir=Path(params["cache_dir"]) if params.get("cache_dir") else None,
            instructions=params.get("instructions") or None,
            direct_sections=params.get("direct_sections"), download_connections=params.get("download_connections"),
            early_previews=bool(params.get("early_previews", False)),
            early_preview_seconds=float(params.get("early_preview_seconds", 15)),
            cookies_file=Path(params["cookies_file"]) if params.get("cookies_file") else None,
            **{name: params[name] for name in ("signal_windows", "signal_fetch_timeout_seconds", "signal_window_before", "signal_window_after", "whisper_threads", "max_height", "cache_days", "analysis_window_max_chars") if params.get(name)},
        )

    @staticmethod
    def _cancel(cancelled: Callable[[], bool] | None):
        async def should_cancel() -> bool:
            return bool(cancelled and cancelled())
        return should_cancel

    @staticmethod
    def _progress(work_dir: Path, stage: str):
        from tubeforge.clips.stage_clock import StageClock, TIMINGS_FILE
        clock = StageClock(work_dir / TIMINGS_FILE)

        async def report(percent: int, message: str) -> None:
            write_progress(work_dir, stage, percent, message)
            clock.tick(message)
        return report

    @staticmethod
    def _close_timings(work_dir: Path) -> None:
        """This part of the run ended (or failed): the stage that was open stops counting here."""
        from tubeforge.clips.stage_clock import StageClock, TIMINGS_FILE
        StageClock(work_dir / TIMINGS_FILE).close()

    @staticmethod
    def _adopt_earlier_downloads(work_dir: Path, params: dict[str, Any]) -> None:
        """Videos that earlier jobs downloaded into their own folders join the shared cache, so a retry is not a new download."""
        if not params.get("cache_dir"):
            return
        from tubeforge.clips.youtube_source import adopt_cache_dirs

        artifact_root = work_dir.parent.parent  # <artifacts>/<job>/clip-work
        folders = [folder for folder in artifact_root.glob("*/clip-work/temp/youtube-cache/*") if folder.is_dir()]
        adopt_cache_dirs(folders, Path(params["cache_dir"]))

    def _saved_moment_analysis(self, work_dir, params, moment, cancelled=None):
        """A live capture: the operator already chose the moment, so there is nothing for the AI to select. The engine's
        own analysis checkpoint is filled in, and the normal render step then cuts exactly this moment."""
        write_progress(work_dir, "analyze", 20, "Using the moment you saved from the live recording")
        title = str(moment.get("title") or "Live moment")[:100]
        segment = {"start_time": f'{moment["start"]:.6f}', "end_time": f'{moment["end"]:.6f}', "duration": moment["end"] - moment["start"],
                   "source_ranges": [[moment["start"], moment["end"]]], "exact_edit": True,
                   "hook_title": title, "reasoning": f"Saved by the operator from a live recording ({moment.get('trigger') or 'manual'}): {moment.get('reason') or 'no reason given'}"}
        engine = self._engine(work_dir, params)
        with self._keepalive(cancelled):
            analysis = asyncio.run(engine.prepare_saved_moment(self.request(work_dir, params), Path(moment["path"]),
                                                             segment, should_cancel=self._cancel(cancelled))).__dict__
        write_progress(work_dir, "analyze", 65, "Moment ready")
        return analysis

    def analyze(self, job_id, work_dir, params, cancelled=None):
        from tubeforge.clipping.stored_upload import stored_moment
        moment = stored_moment(params.get("source_url"))
        if moment is not None:
            return self._saved_moment_analysis(work_dir, params, moment, cancelled)
        write_progress(work_dir, "analyze", 5, "Starting")
        self._adopt_earlier_downloads(work_dir, params)
        async def finalize_preview(clips):
            return await asyncio.to_thread(self._delivery_clips, clips, work_dir / "provisional", cancelled)
        try:
            with self._keepalive(cancelled):
                analysis = asyncio.run(self._engine(work_dir, params).analyze(
                    self.request(work_dir, params), progress=self._progress(work_dir, "analyze"),
                    should_cancel=self._cancel(cancelled),
                    **({"finalize_preview": finalize_preview} if params.get("early_previews") else {})))
        finally:
            self._close_timings(work_dir)
        return {"video_path": analysis.video_path, "segments": analysis.segments, "summary": analysis.summary, "key_topics": analysis.key_topics}

    def render(self, job_id, work_dir, params, cancelled=None):
        write_progress(work_dir, "render", 70, "Starting to render")
        try:
            with self._keepalive(cancelled):
                result = asyncio.run(self._engine(work_dir, params).render(self.request(work_dir, params), progress=self._progress(work_dir, "render"), should_cancel=self._cancel(cancelled)))
                return self._delivery_clips(result.clips, work_dir, cancelled)
        finally:
            self._close_timings(work_dir)

    @staticmethod
    def _delivery_clips(clips, work_dir, cancelled):
        from tubeforge.pipeline.clip_delivery import prepare
        from tubeforge.rendering.loudness import LoudnessCancelled
        from tubeforge.clips.cancellation import TaskCancelled

        write_progress(work_dir, 'render', 95, 'Checking clip audio')
        try:
            delivered = []
            for clip in clips:
                original = Path(clip['path'])
                target = prepare(original, work_dir, cancelled=cancelled)
                source_map = original.with_suffix('.source_map.json')
                target_map = target.with_suffix('.source_map.json')
                if target != original and source_map.is_file():
                    content = source_map.read_bytes()
                    correction_record = target.with_suffix('.json')
                    if correction_record.is_file():
                        import hashlib
                        if json.loads(correction_record.read_text()).get('source_map_sha256') != hashlib.sha256(content).hexdigest():
                            from tubeforge.core.errors import ProviderValidationError
                            raise ProviderValidationError('clip source mapping changed during audio correction')
                    if target_map.exists():
                        if target_map.read_bytes() != content:
                            from tubeforge.core.errors import ProviderValidationError
                            raise ProviderValidationError('corrected clip source mapping changed')
                    else:
                        temporary = None
                        try:
                            with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as stream:
                                temporary = Path(stream.name)
                                stream.write(content)
                                stream.flush()
                                os.fsync(stream.fileno())
                            os.replace(temporary, target_map)
                            temporary = None
                        finally:
                            if temporary is not None:
                                temporary.unlink(missing_ok=True)
                delivered.append({**clip, 'path': str(target)})
        except LoudnessCancelled as error:
            raise TaskCancelled() from error
        write_progress(work_dir, 'render', 100, 'Complete')
        return delivered

    def revision_transcript(self, work_dir, params, source_id):
        return self._engine(work_dir, params).revision_transcript(self.request(work_dir, params), source_id)

    def prepare_revision(self, job_id, work_dir, params, *, source_id, segment,
                         transcript_data, source_duration, cancelled=None):
        """Restore private source media and saved timings under the worker lease."""
        write_progress(work_dir, "analyze", 40, "Restoring the edited source range")
        try:
            with self._keepalive(cancelled):
                result = asyncio.run(self._engine(work_dir, params).prepare_revision(
                    self.request(work_dir, params), video_id=source_id, segment=segment,
                    transcript_data=transcript_data, duration=source_duration,
                    should_cancel=self._cancel(cancelled),
                ))
                return {"video_path": result.video_path, "segments": result.segments,
                        "summary": result.summary, "key_topics": result.key_topics}
        finally:
            self._close_timings(work_dir)

    def render_revision(self, job_id, work_dir, params, analysis, *, clip_identity,
                        base_checksum, segment, cancelled=None):
        """Render one operator revision while the worker keeps its leases alive."""
        from tubeforge.clips.engine import ClipAnalysis

        write_progress(work_dir, "render", 70, "Rendering the edited clip")
        try:
            with self._keepalive(cancelled):
                result = asyncio.run(self._engine(work_dir, params).render_revision(
                    self.request(work_dir, params), ClipAnalysis(**analysis),
                    clip_identity=clip_identity, base_checksum=base_checksum,
                    segment=segment, progress=self._progress(work_dir, "render"),
                    should_cancel=self._cancel(cancelled),
                ))
                return self._delivery_clips(result.clips, work_dir, cancelled)
        finally:
            self._close_timings(work_dir)


def inspect_audio_alignment(reference, section, expected_seconds, **options):
    """Read-only experiment; materialization retains its existing source map."""
    from tubeforge.clips.media.audio_alignment import estimate_start
    return estimate_start(reference, section, expected_seconds, **options)


def caption_layout_version():
    """Caption layout identity, available without loading renderer dependencies."""
    from tubeforge.clips.caption_contract import CAPTION_LAYOUT_VERSION
    return CAPTION_LAYOUT_VERSION
