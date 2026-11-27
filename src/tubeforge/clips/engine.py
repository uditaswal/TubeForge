"""The clip engine's single entry point.

``ClipEngine.run`` turns one source video into rendered vertical clips: download,
transcribe the engaging parts, let the AI pick the best standalone moments, then
render each one. Everything it needs from the host (where to keep state, how to
report progress, how to ask for cancellation, how to reach the AI) is passed in,
so this package imports nothing from the rest of TubeForge.

State lives in a ``ClipStore``: a resumed run reads the checkpoint and cached
analysis and renders only the clips that are still missing. Each clip is rendered
into a scratch folder and moved into place only when it is complete, so a
cancelled or crashed run never leaves a half-written clip behind.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import os
import shutil
import tempfile
from dataclasses import dataclass, field, replace
from pathlib import Path
from time import perf_counter
from typing import Any, Awaitable, Callable, Dict, List, Optional, Protocol

from . import decisions
from .cancellation import TaskCancelled
from .config import Config, get_config, set_config_override
from .runner_model import Transport, set_transport
from .services.video_service import VideoService
from .utils.async_helpers import run_in_thread
from .youtube_source import load_time_map, localize_segment, restore_clip_timeline

logger = logging.getLogger(__name__)

ENGINE_VERSION = "clips-v2"
MAX_CLIPS = 12

ProgressCallback = Callable[[int, str], Awaitable[None]]
CancelCallback = Callable[[], Awaitable[bool]]
ClipCallback = Callable[[int, int, Dict[str, Any]], Awaitable[None]]


class ClipStore(Protocol):
    """What the engine needs to remember between attempts."""

    def load_checkpoint(self, key: str) -> Dict[str, Any]: ...

    def save_checkpoint(self, key: str, patch: Dict[str, Any]) -> None: ...

    def get_cache(self, key: str) -> Optional[Dict[str, Any]]: ...

    def put_cache(self, key: str, value: Dict[str, Any]) -> None: ...


class FileClipStore:
    """A ``ClipStore`` kept as small JSON files, written atomically."""

    def __init__(self, folder: Path) -> None:
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)

    def _path(self, kind: str, key: str) -> Path:
        digest = hashlib.sha256(key.encode()).hexdigest()[:40]
        return self.folder / f"{kind}-{digest}.json"

    @staticmethod
    def _read(path: Path) -> Optional[Dict[str, Any]]:
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return value if isinstance(value, dict) else None

    @staticmethod
    def _write(path: Path, value: Dict[str, Any]) -> None:
        handle, temporary = tempfile.mkstemp(dir=str(path.parent), prefix=path.name, suffix=".tmp")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                json.dump(value, stream)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
            directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise

    def load_checkpoint(self, key: str) -> Dict[str, Any]:
        path = self._path("checkpoint", key)
        if not path.exists():
            return {}
        saved = self._read(path)
        if path.is_symlink() or saved is None:
            raise ValueError("The engine checkpoint is unreadable; inspect it before replaying paid work")
        return saved

    def save_checkpoint(self, key: str, patch: Dict[str, Any]) -> None:
        current = self.load_checkpoint(key)
        current.update(patch)
        self._write(self._path("checkpoint", key), current)

    def get_cache(self, key: str) -> Optional[Dict[str, Any]]:
        return self._read(self._path("cache", key))

    def put_cache(self, key: str, value: Dict[str, Any]) -> None:
        self._write(self._path("cache", key), value)


@dataclass(frozen=True)
class ClipRequest:
    """What to make. ``work_dir`` holds the download, scratch files and finished clips."""

    url: str
    work_dir: Path
    source_type: str = "youtube"
    clip_count: int = 5
    clip_length: str = "auto"
    captions: bool = True
    engaging_only: bool = True
    caption_template: str = "default"
    max_video_duration: Optional[int] = None
    max_clip_seconds: Optional[float] = None
    max_download_bytes: Optional[int] = None
    source_window: Optional[tuple[float, float]] = None  # (start, end) seconds of the source to use
    cache_dir: Optional[Path] = None  # shared download cache (same disk as work_dir, so files are linked, not copied)
    # Operator-tunable limits (Settings page); unset means the engine's own default.
    signal_windows: Optional[int] = None
    signal_fetch_timeout_seconds: Optional[int] = None
    signal_window_before: Optional[float] = None
    signal_window_after: Optional[float] = None
    whisper_threads: Optional[int] = None
    max_height: Optional[int] = None
    cache_days: Optional[int] = None
    direct_sections: Optional[bool] = None  # audio first, then only the chosen sections of the video
    download_connections: Optional[int] = None  # fragments fetched at once
    cookies_file: Optional[Path] = None  # YouTube cookies (a credential): passed to yt-dlp only
    instructions: Optional[str] = None  # the operator's steering text for the AI ("find scenes about X"); empty means none
    analysis_window_max_chars: Optional[int] = None
    early_previews: bool = False
    early_preview_seconds: float = 15.0

    def __post_init__(self) -> None:
        if not 1 <= self.clip_count <= MAX_CLIPS:
            raise ValueError(f"clip_count must be between 1 and {MAX_CLIPS}")
        if self.source_type not in {"youtube", "upload"}:
            raise ValueError("source_type must be youtube or upload")
        if self.early_previews and not 3 <= self.early_preview_seconds <= 60:
            raise ValueError("early preview length must be between 3 and 60 seconds")


@dataclass
class ClipRunResult:
    clips: List[Dict[str, Any]] = field(default_factory=list)
    summary: Optional[str] = None
    key_topics: Optional[List[str]] = None
    stage_seconds: Dict[str, float] = field(default_factory=dict)
    resumed_clips: int = 0


# Always sent to the AI, before the creator's own instructions: the point of a clip is to bring viewers to the whole video.
DEFAULT_GOAL = (
    "These clips are advertisements for the full video or stream: each one should make a viewer want to go and watch the whole thing. "
    "Prefer a moment with a clear hook in its first seconds and a payoff (a reveal, a punchline, a surprising or tense turn, a strong "
    "opinion or reaction) that makes sense without having seen the rest. Skip crosstalk, dead air, chatter about the stream itself, "
    "setup without a payoff, and anything that starts or ends mid-thought."
)


def steering_text(instructions: Optional[str]) -> str:
    """The default goal followed by the creator's own instructions, when there are any."""
    own = (instructions or "").strip()
    return DEFAULT_GOAL + (f"\n\nThe creator also asks: {own}" if own else "")


def clip_cache_key(request: ClipRequest) -> str:
    material = json.dumps(
        [ENGINE_VERSION, request.url, request.source_type, request.clip_length, request.engaging_only, request.source_window, (request.instructions or "").strip()],
        sort_keys=True,
    )
    return hashlib.sha256(material.encode()).hexdigest()


def build_engine_config(request: ClipRequest, *, whisper_model: Optional[str] = None) -> Config:
    """The engine's settings for one run, taken from the request and the host."""
    config = Config()
    config.temp_dir = str(Path(request.work_dir) / "temp")
    config.max_clips = request.clip_count
    config.analysis_strategy = "signals" if request.engaging_only else "full"
    config.transcription_provider = "whisper"
    config.llm = "runner"
    config.llm_fallbacks = []
    if whisper_model:
        config.whisper_model = whisper_model
    if request.source_window:
        # Only the chosen part is read, so the whole video's length is no reason to refuse it.
        config.source_window = (float(request.source_window[0]), float(request.source_window[1]))
        config.max_video_duration = max(config.max_video_duration, 86_400)
    elif request.max_video_duration:
        config.max_video_duration = request.max_video_duration
    if request.direct_sections is not None:
        config.youtube_direct_sections = bool(request.direct_sections)
    if request.download_connections:
        config.youtube_fragment_concurrency = int(request.download_connections)
    if request.cookies_file:
        config.youtube_cookies_file = str(request.cookies_file)
    if request.cache_dir:
        config.youtube_source_cache_dir = str(request.cache_dir)
    for name, value in (("signal_windows", request.signal_windows), ("signal_fetch_timeout_seconds", request.signal_fetch_timeout_seconds), ("signal_window_before", request.signal_window_before),
                        ("signal_window_after", request.signal_window_after), ("whisper_threads", request.whisper_threads),
                        ("youtube_max_height", request.max_height), ("analysis_window_max_chars", request.analysis_window_max_chars)):
        if value:
            setattr(config, name, value)
    if request.cache_days:
        config.youtube_source_cache_ttl_seconds = int(request.cache_days) * 86_400
    if request.max_download_bytes:
        config.youtube_download_max_bytes = request.max_download_bytes
    return config


@dataclass
class ClipAnalysis:
    """What the AI chose: the source file on disk and the moments to render."""

    video_path: str
    segments: List[Dict[str, Any]]
    summary: Optional[str] = None
    key_topics: Optional[List[str]] = None


class ClipEngine:
    def __init__(
        self,
        store: ClipStore,
        *,
        transport: Optional[Transport] = None,
        whisper_model: Optional[str] = None,
    ) -> None:
        self.store = store
        self.transport = transport
        self.whisper_model = whisper_model

    @contextlib.contextmanager
    def _session(self, request: ClipRequest):
        """The engine's settings and AI transport, for the length of one stage."""
        if self.transport is not None:
            set_transport(self.transport)
        set_config_override(build_engine_config(request, whisper_model=self.whisper_model))
        decisions.begin(request.work_dir)
        try:
            yield
        finally:
            decisions.end()
            set_config_override(None)
            if self.transport is not None:
                set_transport(None)

    @staticmethod
    def _keys(request: ClipRequest) -> tuple[str, str]:
        cache_key = clip_cache_key(request)
        return cache_key, f"{cache_key}:{request.clip_count}"

    @staticmethod
    def _completed_analysis(checkpoint: dict) -> Optional[dict]:
        for name in ("clip_analysis", "analysis"):
            saved = checkpoint.get(name)
            if isinstance(saved, dict) and "video_path" in saved and "segments" in saved:
                return saved
        return None

    async def run(
        self,
        request: ClipRequest,
        *,
        progress: Optional[ProgressCallback] = None,
        should_cancel: Optional[CancelCallback] = None,
        on_clip: Optional[ClipCallback] = None,
    ) -> ClipRunResult:
        analysis = await self.analyze(request, progress=progress, should_cancel=should_cancel)
        return await self.render(request, analysis, progress=progress, should_cancel=should_cancel, on_clip=on_clip)

    async def analyze(
        self,
        request: ClipRequest,
        *,
        progress: Optional[ProgressCallback] = None,
        should_cancel: Optional[CancelCallback] = None,
        finalize_preview=None,
    ) -> ClipAnalysis:
        """Download, transcribe the engaging parts and let the AI pick the moments. Resumable."""
        work_dir = Path(request.work_dir)
        (work_dir / "temp").mkdir(parents=True, exist_ok=True)
        cache_key, input_key = self._keys(request)
        checkpoint = dict(self.store.load_checkpoint(input_key))
        journal_path = work_dir / "provisional" / "analysis.json"
        journal_key = hashlib.sha256(input_key.encode()).hexdigest()
        if request.early_previews and journal_path.exists():
            from .progressive import identity
            journal = FileClipStore._read(journal_path)
            if (journal_path.is_symlink() or not isinstance(journal, dict)
                    or journal.get("input_key") != journal_key
                    or identity(journal.get("state")) != journal.get("state_sha256")):
                raise ValueError("The progressive-analysis journal changed; no paid work will replay")
            # The journal is committed first and survives a missing main checkpoint.
            checkpoint["progressive"] = journal["state"]
        saved = self._completed_analysis(checkpoint)
        legacy = checkpoint.get("analysis")
        # Older completed engine runs used the same key as the pipeline's AI
        # selection checkpoint. Only the engine shape contains a media path.
        if isinstance(legacy, dict) and "video_path" in legacy:
            checkpoint.pop("analysis")
        if isinstance(saved, dict) and saved.get("video_path") and Path(saved["video_path"]).is_file():
            return ClipAnalysis(**saved)

        async def check_cancelled() -> None:
            if should_cancel and await should_cancel():
                raise TaskCancelled()

        async def report(percent: int, message: str, status: str = "processing") -> None:
            await check_cancelled()
            if progress:
                await progress(percent, message)

        with self._session(request):
            await check_cancelled()
            cache = self.store.get_cache(cache_key) or {}

            async def save_checkpoint(patch: Dict[str, Any]) -> None:
                if request.early_previews and "progressive" in patch:
                    from .progressive import identity
                    journal_path.parent.mkdir(parents=True, exist_ok=True)
                    FileClipStore._write(journal_path, {
                        "input_key": journal_key, "state": patch["progressive"],
                        "state_sha256": identity(patch["progressive"]),
                    })
                self.store.save_checkpoint(input_key, patch)
                checkpoint.update(patch)

            preview_lock = asyncio.Lock()

            async def early_preview(window_id, raw, status, source):
                from .provisional_media import render_preview
                async with preview_lock:
                    await check_cancelled()
                    await render_preview(self, request, raw, status, source, should_cancel=should_cancel,
                                         finalize=finalize_preview)

            pipeline = await VideoService.process_video_complete(
                url=request.url,
                source_type=request.source_type,
                task_id=hashlib.sha256(input_key.encode()).hexdigest()[:16],
                caption_template=request.caption_template,
                add_subtitles=request.captions,
                max_video_duration=86_400 if request.source_window else request.max_video_duration,
                cached_transcript=cache.get("transcript_text"),
                cached_analysis_json=cache.get("analysis_json"),
                instructions=steering_text(request.instructions),
                progress_callback=report,
                should_cancel=should_cancel,
                clip_length=request.clip_length,
                checkpoint=checkpoint,
                checkpoint_callback=save_checkpoint,
                **({"progressive_callback": early_preview} if request.early_previews else {}),
            )
        segments = list(pipeline.get("segments_to_render") or [])[: request.clip_count]
        if not segments:
            raise ValueError("No usable clip segments were selected for this video.")
        self.store.put_cache(
            cache_key,
            {"transcript_text": pipeline.get("transcript"), "analysis_json": pipeline.get("analysis_json")},
        )
        analysis = ClipAnalysis(
            video_path=str(pipeline["video_path"]),
            segments=segments,
            summary=pipeline.get("summary"),
            key_topics=pipeline.get("key_topics"),
        )
        self.store.save_checkpoint(input_key, {"clip_analysis": analysis.__dict__})
        return analysis

    async def prepare_saved_moment(self, request: ClipRequest, video_path: Path,
                                   segment: dict, should_cancel: Optional[CancelCallback] = None) -> ClipAnalysis:
        """Prepare already-selected local media, including its caption words; never select with AI."""
        from .media.transcription import get_video_transcript, load_cached_transcript_data

        async def check():
            if should_cancel and await should_cancel():
                raise TaskCancelled()

        await check()
        _, input_key = self._keys(request)
        saved = self.store.load_checkpoint(input_key)
        data = None
        with self._session(request):
            if request.captions:
                data = saved.get("transcript_data") or await run_in_thread(load_cached_transcript_data, video_path)
                if not isinstance(data, dict) or not data.get("words"):
                    await run_in_thread(get_video_transcript, video_path)
                    await check()
                    data = await run_in_thread(load_cached_transcript_data, video_path)
                if not isinstance(data, dict) or not data.get("words"):
                    raise ValueError("No timed speech words were recognized for this saved moment; disable captions or choose a moment with speech")
                await check()
                # Rendering reads the source-side cache; restore it on a checkpointed retry.
                FileClipStore._write(video_path.with_suffix(".transcript_cache.json"), data)
        await check()
        analysis = ClipAnalysis(video_path=str(video_path), segments=[segment], summary=None, key_topics=[])
        self.store.save_checkpoint(input_key, {"analysis": analysis.__dict__, "saved_moment": True,
                                              **({"transcript_data": data} if data else {})})
        return analysis

    def revision_transcript(self, request: ClipRequest, video_id: str) -> dict:
        """Read saved source-time words; never invoke a recognizer as a fallback."""
        with self._session(request):
            _, input_key = self._keys(request)
            saved = self.store.load_checkpoint(input_key).get("transcript_data")
            if not saved or not saved.get("words"):
                from .youtube_source import cache_dir_for, _load_manifest, _audio_path
                from .media.transcription import load_cached_transcript_data
                directory = cache_dir_for(video_id)
                audio = _audio_path(directory, _load_manifest(directory, video_id))
                saved = load_cached_transcript_data(audio) if audio else None
            if not isinstance(saved, dict) or not saved.get("words"):
                raise ValueError("saved word timings have expired; analyze the source before editing")
            return saved

    async def prepare_revision(self, request: ClipRequest, *, video_id: str,
                               segment: dict, transcript_data: dict, duration: float,
                               should_cancel=None) -> ClipAnalysis:
        """Rebuild the source and saved words without calling either model path."""
        from .revision_source import prepare
        import threading
        stopped = threading.Event()
        if should_cancel and await should_cancel():
            raise TaskCancelled()
        with self._session(request):
            operation = asyncio.create_task(run_in_thread(
                prepare, request, video_id, segment, transcript_data,
                duration=duration, cancelled=stopped.is_set,
            ))
            try:
                while not operation.done():
                    await asyncio.wait({operation}, timeout=.2)
                    if should_cancel and await should_cancel():
                        stopped.set()
                result = await operation
                if stopped.is_set():
                    raise TaskCancelled()
                return ClipAnalysis(video_path=str(result), segments=[dict(segment)])
            except BaseException:
                stopped.set()
                # A source download is synchronous. Retain its lease until the
                # thread stops; never leave it writing after returning cancellation.
                while not operation.done():
                    try:
                        await asyncio.shield(operation)
                    except asyncio.CancelledError:
                        continue
                    except BaseException:
                        break
                if operation.done() and not operation.cancelled():
                    operation.exception()
                raise

    async def render_revision(
        self,
        request: ClipRequest,
        analysis: ClipAnalysis,
        *,
        clip_identity: str,
        base_checksum: str,
        segment: Dict[str, Any],
        progress: Optional[ProgressCallback] = None,
        should_cancel: Optional[CancelCallback] = None,
    ) -> ClipRunResult:
        """Render one saved moment in an isolated, repeatable revision workspace.

        The host validates the expected base revision and holds the normal worker
        lease before invoking this operation. Selection and transcription are
        reused from analysis and the source's existing timing files.
        """
        if not clip_identity or not base_checksum:
            raise ValueError("A revision requires a clip identity and base checksum")
        if not Path(analysis.video_path).is_file():
            raise ValueError("The source has expired. Restore the source before editing this clip.")
        payload = {
            "engine": ENGINE_VERSION,
            "clip": clip_identity,
            "base": base_checksum,
            "segment": segment,
            "captions": request.captions,
            "caption_template": request.caption_template,
            "max_clip_seconds": request.max_clip_seconds,
        }
        if request.captions:
            from .caption_contract import CAPTION_LAYOUT_VERSION
            payload["caption_layout"] = CAPTION_LAYOUT_VERSION
        identity = hashlib.sha256(
            json.dumps(payload, sort_keys=True, allow_nan=False).encode("utf-8")
        ).hexdigest()
        work_dir = Path(request.work_dir) / "revisions" / identity
        revised_request = replace(request, work_dir=work_dir, clip_count=1)
        revised_analysis = replace(analysis, segments=[dict(segment)])
        engine = ClipEngine(
            FileClipStore(work_dir / "state"),
            transport=self.transport,
            whisper_model=self.whisper_model,
        )
        return await engine.render(
            revised_request, revised_analysis, progress=progress,
            should_cancel=should_cancel, preserve_source=True,
        )

    async def render(
        self,
        request: ClipRequest,
        analysis: Optional[ClipAnalysis] = None,
        *,
        progress: Optional[ProgressCallback] = None,
        should_cancel: Optional[CancelCallback] = None,
        on_clip: Optional[ClipCallback] = None,
        preserve_source: bool = False,
        _session_active: bool = False,
        max_short_side: Optional[int] = None,
    ) -> ClipRunResult:
        """Render the chosen moments, one clip at a time. Finished clips are never redone."""
        work_dir = Path(request.work_dir)
        clips_dir = work_dir / "clips"
        scratch_dir = work_dir / "scratch"
        clips_dir.mkdir(parents=True, exist_ok=True)
        shutil.rmtree(scratch_dir, ignore_errors=True)  # a crashed attempt's half-written files
        scratch_dir.mkdir(parents=True, exist_ok=True)
        _, input_key = self._keys(request)
        if analysis is None:
            saved = self._completed_analysis(self.store.load_checkpoint(input_key))
            if not saved:
                raise ValueError("The clip analysis is missing; analyze the source first.")
            analysis = ClipAnalysis(**saved)
        video_path = Path(analysis.video_path)
        result = ClipRunResult(summary=analysis.summary, key_topics=analysis.key_topics)

        async def check_cancelled() -> None:
            if should_cancel and await should_cancel():
                raise TaskCancelled()

        async def report(percent: int, message: str) -> None:
            await check_cancelled()
            if progress:
                await progress(percent, message)

        try:
            if _session_active:
                from .config import _config_override
                if _config_override is None:
                    raise ValueError("A provisional render requires the active analysis session")
            with (contextlib.nullcontext() if _session_active else self._session(request)):
                await check_cancelled()
                checkpoint = self.store.load_checkpoint(input_key)
                if request.captions and checkpoint.get("saved_moment"):
                    data = checkpoint.get("transcript_data")
                    if not isinstance(data, dict) or not data.get("words"):
                        raise ValueError("The saved moment's caption words are missing; analyze it again before rendering")
                    FileClipStore._write(video_path.with_suffix(".transcript_cache.json"), data)
                time_map = await run_in_thread(load_time_map, video_path)
                finished: Dict[str, Dict[str, Any]] = dict(checkpoint.get("clips") or {})
                segments = analysis.segments
                total = len(segments)
                render_started = perf_counter()
                for index, segment in enumerate(segments):
                    await check_cancelled()
                    position = str(index + 1)
                    existing = finished.get(position)
                    if existing and Path(existing["path"]).is_file():
                        result.resumed_clips += 1
                        continue
                    await report(70 + int(((index + 1) / total) * 25), f"Creating clip {index + 1}/{total}...")
                    decisions.set_clip(index + 1)
                    render_segment = localize_segment(segment, time_map) if time_map else segment
                    max_seconds = request.max_clip_seconds or (
                        float(segment["max_seconds"]) if segment.get("max_seconds") else 60.0
                    )
                    info = await VideoService.create_single_clip(
                        video_path,
                        render_segment,
                        index,
                        scratch_dir,
                        caption_template=request.caption_template,
                        add_subtitles=request.captions,
                        max_clip_seconds=max_seconds,
                        **({"max_short_side": max_short_side} if max_short_side else {}),
                    )
                    await check_cancelled()
                    if info is not None:
                        decisions.record("render", "done", "", seconds=info.get("duration"))
                    decisions.set_clip(None)
                    if info is None:
                        raise ValueError(f"Could not render clip {index + 1}. Retry to create the missing clips.")
                    if time_map:
                        info = await run_in_thread(restore_clip_timeline, info, time_map, segment)
                    info = self._promote(info, clips_dir, position)
                    finished[position] = info
                    self.store.save_checkpoint(input_key, {"clips": finished})
                    if on_clip:
                        await on_clip(index, total, info)
                result.stage_seconds["render_seconds"] = round(perf_counter() - render_started, 3)
                result.clips = [finished[key] for key in sorted(finished, key=int) if int(key) <= total]
                if not result.clips:
                    raise ValueError("No clips could be rendered. Please try again.")
                await report(100, "Complete!")
        finally:
            shutil.rmtree(scratch_dir, ignore_errors=True)
        if not preserve_source and len(result.clips) == len(analysis.segments):
            await run_in_thread(self._cleanup_source, video_path, request)
        return result

    @staticmethod
    def _promote(info: Dict[str, Any], clips_dir: Path, position: str) -> Dict[str, Any]:
        """Move a finished clip and its source map from scratch into the clips folder."""
        source = Path(info["path"])
        target = clips_dir / f"clip-{int(position):02d}{source.suffix}"
        os.replace(source, target)
        sidecar = source.with_suffix(".source_map.json")
        if sidecar.is_file():
            os.replace(sidecar, target.with_suffix(".source_map.json"))
        promoted = dict(info)
        promoted["path"] = str(target)
        promoted["filename"] = target.name
        return promoted

    @staticmethod
    def _cleanup_source(video_path: Path, request: ClipRequest) -> None:
        """Drop the multi-gigabyte download once the clips exist; keep word timings."""
        try:
            if request.source_type == "youtube":
                from .youtube_utils import cleanup_downloaded_files, extract_video_id

                video_id = extract_video_id(request.url)
                if video_id:
                    cleanup_downloaded_files(video_id, source_path=video_path)
                    return
            sidecar = video_path.with_name(f"{video_path.stem}.transcription.mp3")
            sidecar.unlink(missing_ok=True)
        except Exception:
            logger.warning("Could not clean up the downloaded source", exc_info=True)
