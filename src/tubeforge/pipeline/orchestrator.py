"""Checkpointed M4 pipeline runner with no worker, lease, or live integration."""

from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import shutil
import time
import uuid
from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import Path
from typing import Callable

from pydantic import ValidationError

from tubeforge.core.config import FinalRenderConfig, PreviewRenderConfig, PublicationPreparationConfig, PublicationVerificationConfig, Settings, ShortsFinalRenderConfig, ShortsPreviewRenderConfig, SourceClipConfig, VoicePipelineConfig, YouTubePublishingConfig
from tubeforge.core.errors import AmbiguousProviderError, ProviderAuthenticationError, ProviderCancellation, ProviderValidationError, RemoteResourceMissingError, RepairableAlignmentResult, RetryableProviderError, StillsPending
from tubeforge.core.state_machine import PipelineSnapshot, PipelineStateMachine
from tubeforge.db.repositories import PAUSABLE_STATES, ApprovalRepository, Artifact, ArtifactRepository, AssetCacheRepository, ExternalOperationRepository, JobEventRepository, JobRepository, PipelineJob, PublicationRepository, SourceMedia, SourceMediaRepository
from tubeforge.domain.contracts import AssetCandidate, AssetSearchRequest, ContentPackage, ContentRequest, PublishPrivacy, PublishRequest, RemoteProcessingState, RemotePublicationSnapshot, SourceReference, VideoMetadata, VoiceRequest, video_plan_from_package
from tubeforge.domain.providers import ContentProvider, MediaProvider, Publisher, VoiceProvider
from tubeforge.domain.states import ApprovalGate, JobState
from tubeforge.pipeline.assets import ASSET_VALIDATION_VERSION, AssetAcquisitionCancelled, AssetAcquisitionService, AssetDownloader, AssetLimits, asset_policy_valid, attribution_manifest, inspect_media, scene_request, select_candidate, validate_shorts_visual_manifest
from tubeforge.domain.video_duration import SHORTS_MAX_DURATION_SECONDS, SHORTS_MIN_DURATION_SECONDS, shorts_duration_allowed
from tubeforge.pipeline.direction import direction_report
from tubeforge.pipeline.alignment import LocalWhisperDTWAligner, LocalWordAligner, WordTiming, verify_word_alignment
from tubeforge.pipeline.captions import render_highlighted_ass, render_srt, render_vtt, timed_phrases
from tubeforge.pipeline.narration import NarrationPhrase, segment_content_package
from tubeforge.pipeline.music import MusicCatalog, MusicSelection, catalog_track, resolve_bed
from tubeforge.pipeline.publication import identity as publication_identity, metadata_from_package, render_thumbnail, validate_thumbnail
from tubeforge.pipeline.quality import validate_final_artifact
from tubeforge.pipeline.storyboard import render_contact_sheets, storyboard_manifest
from tubeforge.pipeline.scene_contracts import EXPLICIT_SCENE_LAYOUTS, SceneContractDriftError, ScriptBoundSceneContract, compile_scene_contract
from tubeforge.providers.media.local_graphics import storyboard_style_for
from tubeforge.pipeline.visual_router import VisualRouter
from tubeforge.pipeline.variants import plan_variants
from tubeforge.pipeline.sources import SourceIngestor, resolve_source_packet, source_packet
from tubeforge.providers.content.prompts import CONTENT_TEMPLATE_VERSION
from tubeforge.pipeline import reference_short
from tubeforge.pipeline import registry as pipeline_registry
from tubeforge.pipeline.clip_identity import IDENTITY_FIELDS, identity as clip_identity, inherited_identity
from tubeforge.core.config import ReferenceShortConfig
from tubeforge.pipeline.diagnostics import stage_clock, stage_measurement
from tubeforge.rendering.audio import FFmpegAudioAssembler, FFprobe
from tubeforge.rendering.loudness import MUSIC_LOUDNESS_VERSION, LoudnessCancelled
from tubeforge.rendering.preview import PreviewRenderCancelled, PreviewRenderer, build_timeline, maximum_static_hold, pace_segments
from tubeforge.rendering.shorts.encode import RenderCancelled
from tubeforge.clipping.source import YtDlpSourceProvider
from tubeforge.clips.cancellation import TaskCancelled
from tubeforge.pipeline.clip_runs import ClipRunner, EngineClipRunner


class PipelineInterrupted(RuntimeError):
    """Test-only interruption after a durable checkpoint has been written."""


def artifacts_cookies(artifact_root) -> Path:
    """data/config/youtube-cookies.txt, next to the artifacts folder."""
    return Path(artifact_root).parent / "config" / "youtube-cookies.txt"


RELAXED_ACCURACY_NOTE = ("Accuracy mode set by the operator: the operator's notes, script and reference are the evidence. Do not return insufficient_sources and do not refuse for "
                         "missing outside sources. Where a fact is uncertain, say it plainly or leave it out, and mark that claim human_review_required.")
CLIP_PUBLIC_FIELDS = ("start_time", "end_time", "duration", "text", "hook_title", "relevance_score", "reasoning", "virality_score", "hook_score", "engagement_score", "value_score", "shareability_score", "hook_type")


class PipelineCancellation(RuntimeError):
    """Internal signal raised between costly phrase boundaries."""


class PipelineOwnershipLost(PipelineCancellation):
    """The worker no longer owns this job, so it must not promote work."""


_ownership_check: ContextVar[Callable[..., bool] | None] = ContextVar("tubeforge_ownership_check", default=None)
logger = logging.getLogger(__name__)


def _event(event: str, **fields: object) -> None:
    """Emit compact structured lifecycle events for the Compose worker logs."""
    logger.info(json.dumps({"event": event, **fields}, sort_keys=True, default=str))


STILLS_BACKOFF_SECONDS = 60  # a job waiting for Illustrated pictures is looked at again this often


class PipelineOrchestrator:
    """Run one job synchronously, committing only short persistence operations."""

    def __init__(self, jobs: JobRepository, artifacts: ArtifactRepository, approvals: ApprovalRepository, content: ContentProvider, media: MediaProvider, voice: VoiceProvider, publisher: Publisher, artifact_root: Path, external_operations: ExternalOperationRepository | None = None, voice_config: VoicePipelineConfig | None = None, audio_assembler: FFmpegAudioAssembler | None = None, ffprobe: FFprobe | None = None, asset_acquirer: AssetAcquisitionService | None = None, asset_limits: AssetLimits | None = None, preview_renderer: PreviewRenderer | None = None, final_renderer: PreviewRenderer | None = None, preview_config: PreviewRenderConfig | None = None, final_config: FinalRenderConfig | None = None, publication_config: PublicationPreparationConfig | None = None, youtube_config: YouTubePublishingConfig | None = None, verification_config: PublicationVerificationConfig | None = None, source_ingestor: SourceIngestor | None = None, source_clips: SourceClipConfig | None = None, source_provider: YtDlpSourceProvider | None = None, clip_runner: ClipRunner | None = None, source_media: SourceMediaRepository | None = None, shorts_preview_config: ShortsPreviewRenderConfig | None = None, shorts_final_config: ShortsFinalRenderConfig | None = None, word_aligner: LocalWordAligner | None = None, shorts_preview_renderer: PreviewRenderer | None = None, shorts_final_renderer: PreviewRenderer | None = None, music_catalog: MusicCatalog | None = None) -> None:
        self.jobs, self.artifacts, self.approvals = jobs, artifacts, approvals
        self.events = JobEventRepository(artifacts._session_factory)
        self._state_clock: dict[str, tuple[JobState, float]] = {}
        self.content, self.media, self.voice, self.publisher = content, media, voice, publisher
        self.artifact_root, self.machine = artifact_root, PipelineStateMachine()
        self.external_operations = external_operations
        self.voice_config = voice_config or VoicePipelineConfig()
        self.audio_assembler = audio_assembler or FFmpegAudioAssembler(str(self.voice_config.ffmpeg_executable), self.voice_config.ffmpeg_threads)
        self.ffprobe = ffprobe or FFprobe(str(self.voice_config.ffprobe_executable))
        self.preview_renderer = preview_renderer or PreviewRenderer(preview_config or PreviewRenderConfig())
        self.final_renderer = final_renderer or PreviewRenderer(final_config or FinalRenderConfig())
        self.shorts_preview_renderer = shorts_preview_renderer or PreviewRenderer(shorts_preview_config or ShortsPreviewRenderConfig())
        self.shorts_final_renderer = shorts_final_renderer or PreviewRenderer(shorts_final_config or ShortsFinalRenderConfig())
        self.word_aligner = word_aligner or (LocalWordAligner() if self.voice_config.alignment_provider == "local-waveform-v1" else None)
        self.publication_config = publication_config or PublicationPreparationConfig()
        self.youtube_config = youtube_config or YouTubePublishingConfig()
        self.verification_config = verification_config or PublicationVerificationConfig()
        self.publications = PublicationRepository(artifacts._session_factory)
        self.asset_limits = asset_limits or AssetLimits(frozenset({"example.invalid", "upload.wikimedia.org", "commons.wikimedia.org"}), frozenset({"CC0-1.0", "CC BY 4.0", "CC BY-SA 4.0", "Public Domain"}))
        self.asset_acquirer = asset_acquirer or AssetAcquisitionService(AssetCacheRepository(artifacts._session_factory), AssetDownloader(artifact_root.parent / "cache" / "assets", self.asset_limits))
        self.research_enabled = False
        self.source_ingestor = source_ingestor
        self.channel_approved_sources: dict[str, tuple[SourceReference, ...]] = {}
        self.source_clips = source_clips or SourceClipConfig()
        self.source_provider = source_provider or YtDlpSourceProvider(self.source_clips.ytdlp_executable, self.source_clips.timeout_seconds, cookies_file=artifacts_cookies(artifact_root))
        self.clip_runner: ClipRunner = clip_runner or EngineClipRunner(self.source_clips)
        self.source_media = source_media or SourceMediaRepository(artifacts._session_factory)
        self.visual_router = VisualRouter()
        self.music_catalog = music_catalog
        self.reference_config = ReferenceShortConfig()
        self.retired_prompt_versions: frozenset[str] = frozenset()
        self.kahani_producer = None  # Installed only when the worker's render dependencies are configured.
        self.stills_backoff: dict[str, int] = {}  # job id -> seconds: Illustrated pictures not ready, the worker waits (not a failure)
        self.illustrated_producer = None  # Same for Illustrated Cuts (Kokoro, FFmpeg and the sound-effect pack only).

    @classmethod
    def from_settings(cls, settings: Settings, jobs: JobRepository, artifacts: ArtifactRepository, approvals: ApprovalRepository, content: ContentProvider, media: MediaProvider, voice: VoiceProvider, publisher: Publisher, external_operations: ExternalOperationRepository | None = None) -> "PipelineOrchestrator":
        """Application-bound constructor that preserves configured render profiles."""
        orchestrator = cls(
            jobs, artifacts, approvals, content, media, voice, publisher,
            settings.pipeline.voice.artifact_root, external_operations,
            voice_config=settings.pipeline.voice, preview_config=settings.pipeline.preview,
            final_config=settings.pipeline.final, shorts_preview_config=settings.pipeline.shorts_preview,
            shorts_final_config=settings.pipeline.shorts_final, publication_config=settings.pipeline.publication,
            youtube_config=settings.pipeline.youtube, verification_config=settings.pipeline.verification, source_clips=settings.pipeline.source_clips,
            music_catalog=MusicCatalog(settings.pipeline.voice.artifact_root.parent / "music", settings.pipeline.video_generation.music_catalog, ffprobe=str(settings.pipeline.voice.ffprobe_executable)),
        )
        from tubeforge.pipeline.kahani_local import KahaniLocalProducer
        orchestrator.kahani_producer = KahaniLocalProducer(settings.pipeline.kokoro, settings.pipeline.reference_short,
                                                         ffmpeg=str(settings.pipeline.voice.ffmpeg_executable))
        from tubeforge.pipeline.illustrated_local import IllustratedLocalProducer
        alignment_model = settings.pipeline.reference_short.alignment_model_path
        orchestrator.illustrated_producer = IllustratedLocalProducer(
            settings.pipeline.kokoro, ffmpeg=str(settings.pipeline.voice.ffmpeg_executable),
            alignment_cache=alignment_model.parents[2] if alignment_model and len(alignment_model.parents) >= 3 else Path("data/benchmark/models"),
            stills_root=settings.pipeline.voice.artifact_root.parent / "illustrated-stills")
        orchestrator.reference_config = settings.pipeline.reference_short
        orchestrator.retired_prompt_versions = frozenset(settings.pipeline.video_generation.retired_prompt_versions)
        orchestrator.pixabay_config = settings.pipeline.pixabay
        orchestrator.capture_config = settings.pipeline.source_capture
        # Clip selection asks the host Claude runner; the clip engine shares the narration alignment's Whisper model.
        from tubeforge.providers.content.clip_runner import ClipRunnerTransport

        whisper_path = settings.pipeline.reference_short.alignment_model_path
        orchestrator.clip_runner = EngineClipRunner(
            settings.pipeline.source_clips,
            transport=ClipRunnerTransport(settings.pipeline.claude.socket_path) if settings.pipeline.claude.enabled else None,
            whisper_model=str(whisper_path) if whisper_path else None,
        )
        return orchestrator

    def run(self, job_id: str, *, operator_resolved: bool = False, authentication_restored: bool = False, interrupt_after: JobState | None = None, cancellation_requested: Callable[[], bool] | None = None, ownership_check: Callable[..., bool] | None = None) -> PipelineJob:
        """Run with an optional worker-owned execution guard."""
        token = _ownership_check.set(ownership_check)
        try:
            def guarded_cancellation() -> bool:
                return bool(cancellation_requested and cancellation_requested()) or bool(ownership_check and not ownership_check())

            try:
                return self._run(job_id, operator_resolved=operator_resolved, authentication_restored=authentication_restored, interrupt_after=interrupt_after, cancellation_requested=guarded_cancellation)
            except PipelineOwnershipLost:
                return self.jobs.get(job_id)
        finally:
            _ownership_check.reset(token)

    def settle_clip_revision(self, job_id, worker_id, now):
        job = self.jobs.get(job_id)
        if job.request.clip_revision_id and job.id == job.request.clip_revision_id:
            from tubeforge.pipeline.clip_edits import ClipEditService
            ClipEditService(self.jobs._session_factory,self.artifact_root,clock=lambda:now).settle_worker(
                job.request.clip_revision_id,worker_id)

    def retry_clip_revision(self, job, worker_id, now, next_retry_at, exhausted):
        from tubeforge.pipeline.clip_edits import ClipEditService
        if job.id != job.request.clip_revision_id:
            raise ProviderValidationError('revision job does not match its admission')
        return ClipEditService(self.jobs._session_factory,self.artifact_root,clock=lambda:now).retry_worker(
            job.request.clip_revision_id,worker_id,next_retry_at=next_retry_at,exhausted=exhausted)

    def alignment_retry_policy(self, job: PipelineJob) -> tuple[bool, int, int] | None:
        """Return switch, attempt cap and transient count for voice-stage retry."""
        if self.voice_config.alignment_provider != "whisper-base-en-dtw-v1" or job.resume_state is not JobState.VOICE_GENERATION:
            return None
        history = self._load_json_artifact(job.id, JobState.VOICE_GENERATION, "alignment_executions")
        if not isinstance(history, dict):
            return None
        alternate = history.get("next_configuration") == "alternate"
        failures = history.get("transient_failures")
        if type(failures) is not int or failures < 0:
            return None
        return bool(history.get("pending_alternate") and alternate), 4 if alternate else 3, failures

    def _run(self, job_id: str, *, operator_resolved: bool = False, authentication_restored: bool = False, interrupt_after: JobState | None = None, cancellation_requested: Callable[[], bool] | None = None) -> PipelineJob:
        """Advance until an approval gate, terminal state, or classified failure."""
        while True:
            self._ensure_ownership()
            job = self.jobs.get(job_id)
            if job.request.clip_revision_id and job.state is JobState.FINAL_READY:
                return job  # Preview-only revision; explicit selection belongs to the source job.
            if job.state in {JobState.CANCELLED, JobState.FAILED_EXHAUSTED, JobState.PUBLISHED} or (job.state is JobState.PUBLICATION_READY and not self.youtube_config.enabled):
                return job
            if cancellation_requested is not None and cancellation_requested():
                self._ensure_ownership(force=True)
                cancelled = self.machine.transition(PipelineSnapshot(job.state, job.resume_state), JobState.CANCELLED)
                self._update_state(job.id, cancelled.state, job.state if job.state in PAUSABLE_STATES else None)
                return self.jobs.get(job.id)
            if job.state in {JobState.FAILED_RETRYABLE, JobState.FAILED_VALIDATION, JobState.AUTH_REQUIRED}:
                target = job.resume_state
                assert target is not None
                self._transition(job, target, operator_resolved=operator_resolved, authentication_restored=authentication_restored)
                continue
            try:
                started = stage_clock()
                stage_error: Exception | None = None
                self.events.append(job.id, "stage_started", stage=job.state.value, worker_retry_count=job.attempt_count)
                try:
                    self._run_stage(job, cancellation_requested)
                except Exception as error:
                    stage_error = error
                    raise
                finally:
                    check = _ownership_check.get()
                    if check is None or check():
                        self.events.append(
                            job.id, "stage_execution", stage=job.state.value,
                            outcome="failed" if stage_error else "succeeded",
                            failure_type=type(stage_error).__name__ if stage_error else None,
                            worker_retry_count=job.attempt_count,
                            **stage_measurement(started),
                        )
            except PipelineOwnershipLost:
                return self.jobs.get(job.id)
            except (PipelineCancellation, ProviderCancellation, AssetAcquisitionCancelled, PreviewRenderCancelled, RenderCancelled, LoudnessCancelled):
                self._ensure_ownership(force=True)
                cancelled = self.machine.transition(PipelineSnapshot(job.state, job.resume_state), JobState.CANCELLED)
                self._update_state(job.id, cancelled.state, job.state if job.state in PAUSABLE_STATES else None)
                return self.jobs.get(job.id)
            except StillsPending as error:
                # Waiting for pictures is neither a failure nor a retry: keep the state, tell the worker to release the job and look again later.
                self._ensure_ownership(force=True)
                self.events.append(job.id, "stills_pending", needed=error.needed, ready=error.ready)
                self.stills_backoff[job.id] = STILLS_BACKOFF_SECONDS
                return self.jobs.get(job.id)
            except (RetryableProviderError, ProviderValidationError, ProviderAuthenticationError, ValidationError) as error:
                self._ensure_ownership(force=True)
                failure = JobState.AUTH_REQUIRED if isinstance(error, ProviderAuthenticationError) else JobState.FAILED_VALIDATION if isinstance(error, (ProviderValidationError, ValidationError)) else JobState.FAILED_RETRYABLE
                failed = self.machine.transition(PipelineSnapshot(job.state), failure)
                self._update_state(job.id, failed.state, failed.resume_state, str(error))
                return self.jobs.get(job.id)
            job = self.jobs.get(job_id)
            if interrupt_after is job.state:
                raise PipelineInterrupted(f"interrupted after {job.state.value}")
            if job.state in {JobState.SCRIPT_APPROVAL_REQUIRED, JobState.PREVIEW_READY, JobState.FINAL_READY, JobState.PUBLICATION_APPROVAL_REQUIRED, JobState.PUBLICATION_READY, JobState.PUBLICATION_VERIFICATION_PENDING}:
                return job

    def _parent_clip(self, job: PipelineJob) -> dict[str, object]:
        """The approved clip a child job was made from, re-verified against the checksum it was approved with."""
        parent_id, name, checksum = str(job.request.clip_of).split(":")
        artifact = self.artifacts.get(parent_id, JobState.CLIP_RENDERING, name)
        if artifact is None or artifact.checksum_sha256 != checksum:
            raise ProviderValidationError("the approved clip no longer matches the file that was approved")
        digest = hashlib.sha256()
        with Path(artifact.path).open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""): digest.update(chunk)
        if digest.hexdigest() != checksum:
            raise ProviderValidationError("the approved clip file changed after approval")
        manifest = self._required_json(parent_id, JobState.CLIP_RENDERING, "clip_manifest")
        entry = next((item for item in manifest["clips"] if item["name"] == name), None)
        if entry is None or entry.get("checksum_sha256") != checksum:
            raise ProviderValidationError("the approved clip manifest changed")
        source = self._required_json(parent_id, JobState.SOURCE_INSPECTING, "source_metadata")
        try:
            stable = inherited_identity(entry, source)
        except ValueError as error:
            # Old approved clips with no source timings remain deliverable. The
            # editor must require explicit adoption before accepting an edit.
            if any(key in entry for key in IDENTITY_FIELDS):
                raise ProviderValidationError(str(error)) from error
            stable = {}
        return {"path": artifact.path, "candidate": entry["candidate"], "source_metadata": source, "identity": stable}

    def _clip_limits(self) -> tuple[int, int]:
        """(longest source in seconds, largest download in bytes): the operator's Settings value, else the config default."""
        from tubeforge.core import runtime_settings
        values = runtime_settings.shared()
        minutes = values.value("clips.max_source_minutes", self.source_clips.max_source_duration_seconds // 60)
        gigabytes = values.value("clips.max_download_gb", -(-self.source_clips.max_download_bytes // 1_000_000_000))
        return int(minutes) * 60, int(gigabytes) * 1_000_000_000

    def _clip_window(self, job: PipelineJob, duration: float | None, limit: int) -> tuple[list[float] | None, bool]:
        """Which part of the source to use. A video longer than the limit is trimmed to its first stretch instead of refused."""
        start = job.request.source_start_seconds
        length = job.request.source_length_seconds
        chosen = start is not None or length is not None
        start = float(start or 0)
        length = float(min(length or limit, limit))
        if duration is None:
            return ([start, start + length] if chosen else None), False
        if start >= duration:
            raise ProviderValidationError(f"The start time is after the end of the video ({int(duration // 60)} minutes).")
        end = min(float(duration), start + length)
        if not chosen and duration <= limit:
            return None, False
        return [start, end], (not chosen and duration > limit)

    def _accurate_whisper_model(self) -> str | None:
        """The larger (small.en) Whisper snapshot next to the standard one, or ``None`` when it was not downloaded."""
        standard = str(getattr(getattr(self, "clip_runner", None), "whisper_model", None) or "")
        if len(Path(standard).parents) < 3:
            return None
        models = Path(standard).parents[2]
        found = sorted((models / "models--Systran--faster-whisper-small.en" / "snapshots").glob("*/model.bin"))
        return str(found[-1].parent) if found else None

    def _clip_speech_model(self, language: object, *, accurate: bool) -> str | None:
        """Known non-English speech must not be sent to an English-only model."""
        hint = language.lower().split('-')[0].split('_')[0] if isinstance(language, str) else None
        if not hint or hint == 'en':
            return self._accurate_whisper_model() if accurate else None
        standard = Path(str(getattr(getattr(self, 'clip_runner', None), 'whisper_model', None) or ''))
        if len(standard.parents) >= 3:
            models = standard.parents[2]
            for name in ('small', 'base') if accurate else ('base', 'small'):
                found = sorted((models / ('models--Systran--faster-whisper-' + name) / 'snapshots').glob('*/model.bin'))
                if found:
                    return str(found[-1].parent)
        raise ProviderValidationError('This source contains non-English speech. Install a multilingual Whisper model next to the configured speech model before clipping it.')

    def _clip_params(self, job: PipelineJob) -> dict[str, object]:
        limit, download_bytes = self._clip_limits()
        metadata = self._load_json_artifact(job.id, JobState.SOURCE_INSPECTING, "source_metadata") or {}
        duration = metadata.get("duration_seconds")
        window, trimmed = self._clip_window(job, float(duration) if duration else None, limit)
        from tubeforge.core import runtime_settings
        value = runtime_settings.shared().value
        from tubeforge.pipeline.clip_runs import selection_call_forecast
        return {"source_url": str(job.request.source_url), "clip_count": job.request.clip_count, "captions": bool(job.request.captions_enabled),
                "engaging_only": bool(value("clips.engaging_only", self.source_clips.engaging_only)),
                "max_clip_seconds": min(float(job.request.target_duration_seconds), float(value("clips.max_clip_seconds", self.source_clips.max_clip_seconds))),
                "signal_windows": value("clips.signal_windows", 8), "signal_window_before": value("clips.signal_window_before", 60),
                "signal_fetch_timeout_seconds": value("clips.signal_fetch_timeout_seconds", 90),
                "signal_window_after": value("clips.signal_window_after", 90), "whisper_threads": value("clips.whisper_threads", 4),
                "max_height": value("clips.max_height", 1080), "cache_days": value("clips.cache_days", 7),
                "direct_sections": bool(value("clips.direct_sections", True)), "download_connections": value("clips.download_connections", 1),
                "analysis_window_max_chars": value("clips.analysis_window_max_chars", 24_000),
                "early_previews": bool(value("clips.early_previews", False)),
                "early_preview_seconds": int(value("clips.early_preview_seconds", 15)),
                "whisper_model": self._clip_speech_model(metadata.get("language"), accurate=bool(value("clips.accurate_transcription", True))),
                "max_source_seconds": limit, "max_download_bytes": download_bytes, "cookies_file": str(artifacts_cookies(self.artifact_root)),
                "instructions": " ".join(note.strip() for note in job.request.notes if note.strip())[:1000] or None,
                "source_window": window, "source_trimmed": trimmed, "cache_dir": str(self.artifact_root.parent / "cache" / "clips-source"), "source_duration_seconds": duration,
                "selection_call_forecast": selection_call_forecast(duration, window)}

    def _clip_call(self, call, job: PipelineJob, cancellation_requested: Callable[[], bool] | None):
        params = self._required_json(job.id, JobState.SOURCE_ACQUIRING, "clip_plan")
        try:
            return call(job.id, self._artifact_path(job.id, "clip-work"), params, cancellation_requested)
        except TaskCancelled as error:
            raise PipelineCancellation("cancelled during clip processing") from error
        except (ProviderValidationError, RetryableProviderError, PipelineCancellation):
            raise
        except Exception as error:
            raise self._clip_failure(error) from error

    @staticmethod
    def _clip_failure(error: Exception) -> Exception:
        """An engine failure becomes a job outcome: retry what may recover, fail the job with a reason otherwise.
        Anything else escaping here would take the whole worker down."""
        kind, text = type(error).__name__, str(error)[:600]
        if "sign in to confirm" in text.replace("\u2019", "'").lower():
            return ProviderValidationError("YouTube asked to confirm this is not a bot. Export your YouTube cookies from a logged-in browser as a Netscape cookies.txt file, save it as data/config/youtube-cookies.txt, and retry (see docs/clips.md).")
        if kind == "DownloadBudgetExceeded":
            return ProviderValidationError(f"The video is larger than the download limit ({text}). Raise pipeline.source_clips.max_download_bytes or pick a shorter video.")
        if kind == "RunnerError" and ("not reachable" in text or "quota" not in text and "refused" not in text):
            return RetryableProviderError(f"The Claude runner is unavailable: {text}")
        if isinstance(error, (OSError, TimeoutError)):
            return RetryableProviderError(f"Clip processing hit a temporary problem ({kind}): {text}")
        return ProviderValidationError(f"Clip processing failed ({kind}): {text}")

    def _run_stage(self, job: PipelineJob, cancellation_requested: Callable[[], bool] | None = None) -> None:
        if job.request.clip_revision_id:
            from tubeforge.pipeline.clip_revision_runs import run_stage
            check = _ownership_check.get()
            if check is None:
                raise ProviderValidationError("revision execution requires a worker lease")
            worker_id, clock = self._ownership_context(check)
            if worker_id is None:
                raise ProviderValidationError("revision worker identity is missing")
            try:
                run_stage(self,job,worker_id,clock,cancellation_requested)
            except (ProviderValidationError,RetryableProviderError,PipelineCancellation,PipelineOwnershipLost):
                raise
            except Exception as error:
                raise self._clip_failure(error) from error
            return
        if pipeline_registry.key_for(prompt_version=job.request.prompt_version) == "long-form":
            raise ProviderValidationError("Use the long-form script preparation workflow. Landscape rendering is a separate phase.")
        if job.state is JobState.TOPIC_CREATED:
            if job.request.production_mode != "source_clip" and job.request.prompt_version in self.retired_prompt_versions:
                raise ProviderValidationError(f"the {job.request.prompt_version} video format is retired; create a new video with a current preset")
            self._transition(job, JobState.SOURCE_INSPECTING if job.request.production_mode == "source_clip" else JobState.CONTENT_GENERATING); return
        if job.state is JobState.SOURCE_INSPECTING:
            if not self.source_clips.enabled:
                raise ProviderValidationError("source clipping is disabled by local configuration")
            metadata = self._load_json_artifact(job.id, JobState.SOURCE_INSPECTING, "source_metadata")
            if metadata is None and job.request.clip_of:
                metadata = self._parent_clip(job)["source_metadata"]
                self._checkpoint_json(job.id, JobState.SOURCE_INSPECTING, "source_metadata", metadata)
                self.source_media.save(SourceMedia(job.id, "yt-dlp", str(metadata["url"]), str(metadata.get("id")) if metadata.get("id") else None, str(metadata.get("uploader")) if metadata.get("uploader") else None, str(metadata.get("title")) if metadata.get("title") else None, metadata.get("duration_seconds"), metadata))
            if metadata is None:
                from tubeforge.core import runtime_settings
                self.source_provider.timeout_seconds = int(runtime_settings.shared().value("clips.inspect_timeout_seconds", self.source_clips.timeout_seconds))
                metadata = self.source_provider.inspect(str(job.request.source_url))
                if metadata.get("duration_seconds") is not None and float(metadata["duration_seconds"]) > 43_200:
                    raise ProviderValidationError("source is longer than 12 hours; pick a part of it on the Clips page")
                self._checkpoint_json(job.id, JobState.SOURCE_INSPECTING, "source_metadata", metadata)
                self.source_media.save(SourceMedia(job.id, "yt-dlp", str(metadata["url"]), str(metadata.get("id")) if metadata.get("id") else None, str(metadata.get("uploader")) if metadata.get("uploader") else None, str(metadata.get("title")) if metadata.get("title") else None, float(metadata["duration_seconds"] or 0), metadata))
            self._transition(job, JobState.SOURCE_ACQUIRING); return
        if job.state is JobState.SOURCE_ACQUIRING:
            if self._load_json_artifact(job.id, JobState.SOURCE_ACQUIRING, "clip_plan") is None:
                plan = self._clip_params(job)
                self._checkpoint_json(job.id, JobState.SOURCE_ACQUIRING, "clip_plan", plan)
                if plan.get("source_window"):
                    self.events.append(job.id, "source_trimmed" if plan["source_trimmed"] else "source_part_selected", window=plan["source_window"], duration_seconds=plan.get("source_duration_seconds"), limit_seconds=plan["max_source_seconds"])
            self._transition(job, JobState.SOURCE_ANALYZING); return
        if job.state is JobState.SOURCE_ANALYZING:
            if self._load_json_artifact(job.id, JobState.SOURCE_ANALYZING, "highlight_candidates") is None and job.request.clip_of:
                parent = self._parent_clip(job)
                self._checkpoint_json(job.id, JobState.SOURCE_ANALYZING, "highlight_candidates", {"method": "approved_clip", "candidates": [parent["candidate"]]})
            if self._load_json_artifact(job.id, JobState.SOURCE_ANALYZING, "highlight_candidates") is None:
                if cancellation_requested and cancellation_requested(): raise PipelineCancellation("cancelled before source analysis")
                analysis = self._clip_call(self.clip_runner.analyze, job, cancellation_requested)
                if not analysis.get("segments"): raise ProviderValidationError("no highlight candidates could be selected")
                self._checkpoint_json(job.id, JobState.SOURCE_ANALYZING, "highlight_candidates", {"method": "transcript_ai_v1", "candidates": analysis["segments"], "summary": analysis.get("summary"), "key_topics": analysis.get("key_topics")})
            self._transition(job, JobState.CLIP_RENDERING); return
        if job.state is JobState.CLIP_RENDERING:
            manifest = self._load_json_artifact(job.id, JobState.CLIP_RENDERING, "clip_manifest")
            if manifest is None and job.request.clip_of:
                parent = self._parent_clip(job)
                work = self._artifact_path(job.id, "clip-work/approved.mp4"); work.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(parent["path"], work)
                artifact = self._save_file(job.id, JobState.CLIP_RENDERING, "clip_001", work, {"clip": parent["candidate"], "approved_from": job.request.clip_of})
                manifest = {"clips": [{"name": "clip_001", "path": artifact.path, "checksum_sha256": artifact.checksum_sha256, "candidate": parent["candidate"], **parent["identity"]}]}
                self._replace_json(job.id, JobState.CLIP_RENDERING, "clip_manifest", manifest)
            if manifest is None:
                if cancellation_requested and cancellation_requested(): raise PipelineCancellation("cancelled before clip render")
                clips = self._clip_call(self.clip_runner.render, job, cancellation_requested)
                entries = []
                source = self._required_json(job.id, JobState.SOURCE_INSPECTING, "source_metadata")
                anchors = self._required_json(job.id, JobState.SOURCE_ANALYZING, "highlight_candidates")["candidates"]
                for index, clip in enumerate(clips, 1):
                    name = f"clip_{index:03d}"
                    artifact = self._save_file(job.id, JobState.CLIP_RENDERING, name, Path(clip["path"]), {"clip": {key: clip.get(key) for key in CLIP_PUBLIC_FIELDS}})
                    try:
                        stable = clip_identity(source, anchors[index - 1])
                    except (ValueError, IndexError) as error:
                        raise ProviderValidationError("clip source identity is unavailable") from error
                    entries.append({"name": name, "path": artifact.path, "checksum_sha256": artifact.checksum_sha256, "candidate": {key: clip.get(key) for key in CLIP_PUBLIC_FIELDS}, **stable})
                if not entries: raise ProviderValidationError("source clip render produced no clips")
                self._replace_json(job.id, JobState.CLIP_RENDERING, "clip_manifest", {"clips": entries})
                manifest = {"clips": entries}
            first = manifest["clips"][0]
            final_path = self._artifact_path(job.id, "final.mp4")
            if not final_path.exists():
                final_path.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(str(first["path"]), final_path)
            final = self._save_file(job.id, JobState.FINAL_RENDERING, "final", final_path, {"source_clip": True, "primary_clip": first["name"], "candidate": first["candidate"], **{key: first[key] for key in IDENTITY_FIELDS if key in first}})
            self._replace_json(job.id, JobState.FINAL_RENDERING, "final_manifest", {"render_identity": final.checksum_sha256, "source_clip": True, "primary_clip": first["name"], **{key: first[key] for key in IDENTITY_FIELDS if key in first}})
            self._quality_gate(job, cancellation_requested)
            self._transition(job, JobState.FINAL_READY); return
        if job.state is JobState.KAHANI_RENDERING:
            illustrated = pipeline_registry.is_illustrated(job.request)
            producer = self.illustrated_producer if illustrated else self.kahani_producer
            if not pipeline_registry.is_local_reel(job.request) or producer is None:
                raise ProviderValidationError("Kahani rendering is not yet connected to this worker")
            check = _ownership_check.get()
            if check is None:
                raise ProviderValidationError("Kahani rendering requires a worker lease")
            worker_id, clock = self._ownership_context(check)
            if worker_id is None:
                raise ProviderValidationError("Kahani worker identity is missing")
            package = self._required_artifact(job.id, JobState.CONTENT_GENERATING, "content_package")
            if job.request.review_mode == "manual" and self.approvals.approved(job.id, ApprovalGate.SCRIPT, reviewed_identity=package.checksum_sha256) is None:
                raise ProviderValidationError("Kahani script approval is missing or stale")
            plan = (self._illustrated_plan_checkpoint if illustrated else self._kahani_plan_checkpoint)(job, cancellation_requested)
            effective = self._effective_content_request(job)
            sources = [source.model_dump(mode="json") for source in effective.sources]
            music_selection = self._kahani_music_checkpoint(job)
            music_options = {'music_selection': music_selection} if music_selection.kind != 'synthesized' else {}
            if illustrated:
                music_options.update(job_id=job.id, audio_preset=job.request.audio_preset)
            else:
                if job.request.audio_delivery:
                    music_options['audio_delivery'] = job.request.audio_delivery
                if job.request.voice_source:
                    music_options['voice_source'] = job.request.voice_source
                if job.request.google_voice:
                    music_options['google_voice'] = job.request.google_voice
            producer_extra = {} if illustrated else self._watermark_arguments(job)
            from tubeforge.pipeline.kahani_staging import stage_and_register
            cancelled = cancellation_requested or (lambda: False)
            with self.clip_runner._keepalive(cancelled):
                folder = stage_and_register(self, job, worker_id=worker_id, clock=clock, cancelled=cancelled,
                                            producer=lambda folder: producer(plan, sources, folder, cancelled, **music_options, **producer_extra),
                                            plan_key='illustrated_plan' if illustrated else 'kahani_plan')
            # Publishing requires the same durable evidence checkpoint as Day
            # review. Keep the captured source policy; this is not an approval.
            from tubeforge.pipeline.channel_safety import disclosure_record, read_audio
            final = self._required_artifact(job.id, JobState.FINAL_RENDERING, "final")
            self._replace_json(job.id, JobState.FINAL_RENDERING, "disclosure_record", disclosure_record(
                self._required_json(job.id, JobState.CONTENT_GENERATING, "content_package"),
                read_audio(folder / "final.mp4", self.music_catalog), job_id=job.id,
                final_checksum=final.checksum_sha256,
                verified_sources_required=self._kahani_verified_sources_required(job)))
            self._ensure_ownership(force=True)
            self.machine.transition(PipelineSnapshot(job.state, job.resume_state), JobState.FINAL_READY, kahani=True)
            if not self.jobs.finish_kahani_if_claimed(job.id, worker_id, now=clock()):
                self._ensure_ownership(force=True)
                if self.jobs.get(job.id).cancellation_requested_at is not None:
                    raise PipelineCancellation("cancelled before Kahani final readiness")
                raise PipelineOwnershipLost("Kahani job changed before final readiness")
            self.events.append(job.id, "state_transition", state=JobState.FINAL_READY.value, resume_state=None, failure_message=None)
            return
        if job.state is JobState.CONTENT_GENERATING and pipeline_registry.is_local_reel(job.request):
            illustrated = pipeline_registry.is_illustrated(job.request)
            if illustrated:
                from tubeforge.pipeline.illustrated_short import build_content_package
            else:
                from tubeforge.pipeline.kahani_short import build_content_package
            producer = self.illustrated_producer if illustrated else self.kahani_producer
            if producer is None:
                raise ProviderValidationError("Kahani rendering is not yet connected to this worker")
            preflight = getattr(producer, "preflight", None)
            if preflight is not None:
                preflight(job.request.audio_preset) if illustrated else preflight()  # Fail before a writer call when the worker cannot render.
            self._kahani_music_checkpoint(job)
            plan = (self._illustrated_plan_checkpoint if illustrated else self._kahani_plan_checkpoint)(job, cancellation_requested)
            effective = self._effective_content_request(job)
            sources = [source.model_dump(mode="json") for source in effective.sources]
            package = (build_content_package(plan, sources, job.request.audio_preset or "standard") if illustrated
                       else build_content_package(plan, sources))
            encoded = json.dumps(package, ensure_ascii=False, indent=2)
            existing = self.artifacts.get(job.id, JobState.CONTENT_GENERATING, "content_package")
            if existing is not None:
                valid = self._valid_artifact(job.id, JobState.CONTENT_GENERATING, "content_package")
                if valid is None or Path(valid.path).read_text(encoding="utf-8") != encoded:
                    raise ProviderValidationError("saved Kahani review package is missing or changed")
            else:
                self._checkpoint_generated(job.id, JobState.CONTENT_GENERATING, "content_package", "content_package.json", encoded)
            self._transition(job, JobState.CONTENT_READY); return
        if job.state is JobState.CONTENT_GENERATING:
            package = self._load_json_artifact(job.id, JobState.CONTENT_GENERATING, "content_package")
            if package is None:
                self._direction_context(job)
                package = self.content.generate_package(self._effective_content_request(job)).model_dump(mode="json")
                provenance = getattr(self.content, "last_provenance", None)
                if provenance:
                    self._checkpoint_json(job.id, JobState.CONTENT_GENERATING, "content_generation_evidence", {"provenance": provenance, "usage": getattr(self.content, "last_usage", None) or {}})
                self._checkpoint_json(job.id, JobState.CONTENT_GENERATING, "content_package", package)
                if package.get("script_routing"):
                    self.events.append(job.id, "script_routing_completed", **package["script_routing"])
            if self._load_json_artifact(job.id, JobState.CONTENT_GENERATING, "video_plan") is None:
                value = ContentPackage.model_validate(package)
                self._checkpoint_json(job.id, JobState.CONTENT_GENERATING, "video_plan", video_plan_from_package(value, aspect_ratio=value.request.aspect_ratio).model_dump(mode="json"))
            value = ContentPackage.model_validate(package)
            context = self._load_json_artifact(job.id, JobState.CONTENT_GENERATING, "direction_context")
            self._checkpoint_json(job.id, JobState.CONTENT_GENERATING, "video_direction_report", direction_report(value, context))
            self._transition(job, JobState.CONTENT_READY); return
        if job.state is JobState.CONTENT_READY:
            self._transition(job, JobState.SCRIPT_APPROVAL_REQUIRED); return
        if job.state is JobState.SCRIPT_APPROVAL_REQUIRED:
            if job.request.review_mode == "auto":
                self._transition(job, JobState.ASSET_ACQUISITION, approvals=frozenset({ApprovalGate.SCRIPT})); return
            package = self._required_artifact(job.id, JobState.CONTENT_GENERATING, "content_package")
            # New revisions require approval of these exact bytes.  The fallback
            # preserves pre-revision jobs created before identities were added.
            approval = self.approvals.approved(job.id, ApprovalGate.SCRIPT, reviewed_identity=package.checksum_sha256)
            revision = self._load_json_artifact(job.id, JobState.CONTENT_GENERATING, "script_revision")
            if approval is None and revision is None and not pipeline_registry.is_local_reel(job.request):
                approval = self.approvals.approved(job.id, ApprovalGate.SCRIPT)
            if approval is None: return
            self._transition(job, JobState.ASSET_ACQUISITION, approvals=frozenset({ApprovalGate.SCRIPT})); return
        if job.state is JobState.ASSET_ACQUISITION:
            if pipeline_registry.is_local_reel(job.request):
                if (self.illustrated_producer if pipeline_registry.is_illustrated(job.request) else self.kahani_producer) is None:
                    raise ProviderValidationError("Kahani rendering is not yet connected to this worker")
                self._transition(job, JobState.KAHANI_RENDERING, kahani=True); return
            package = ContentPackage.model_validate(self._required_json(job.id, JobState.CONTENT_GENERATING, "content_package"))
            if reference_short.is_reference(package):
                self._reference_assets(job, package, cancellation_requested); return
            scene_contract_checksum: str | None = None
            if any(scene.visual_type in EXPLICIT_SCENE_LAYOUTS for scene in package.scene_plans):
                script_artifact = self._required_artifact(job.id, JobState.CONTENT_GENERATING, "content_package")
                source_artifact = self._required_artifact(job.id, JobState.CONTENT_GENERATING, "source_packet")
                script_gate_identity = script_artifact.checksum_sha256 if job.request.review_mode == "auto" else None
                if job.request.review_mode == "manual":
                    decision = self.approvals.approved(job.id, ApprovalGate.SCRIPT, reviewed_identity=script_artifact.checksum_sha256)
                    script_gate_identity = decision.reviewed_identity if decision else None
                try:
                    scene_contract = compile_scene_contract(
                        Path(script_artifact.path).read_bytes(), Path(source_artifact.path).read_bytes(),
                        accepted_script_identity=script_gate_identity,
                    )
                except SceneContractDriftError as error:
                    # Deterministic from the approved script: a retry recompiles with current code instead of failing the job.
                    raise RetryableProviderError(str(error)) from error
                except ValueError as error:
                    raise ProviderValidationError(str(error)) from error
                if scene_contract is None:
                    raise ProviderValidationError("explicit scene layout contract was not created")
                contract_value = scene_contract.model_dump(mode="json")
                if self._load_json_artifact(job.id, JobState.ASSET_ACQUISITION, "scene_contract") != contract_value:
                    self._replace_json(job.id, JobState.ASSET_ACQUISITION, "scene_contract", contract_value)
                scene_contract_checksum = self._required_artifact(job.id, JobState.ASSET_ACQUISITION, "scene_contract").checksum_sha256
            manifest = self._load_json_artifact(job.id, JobState.ASSET_ACQUISITION, "asset_manifest") or {"scenes": {}}
            accepted = manifest["scenes"]
            for scene in package.scene_plans:
                if cancellation_requested and cancellation_requested(): raise PipelineCancellation("cancelled before asset search")
                route = self.visual_router.route(scene, visual_source=job.request.visual_source)
                request = scene_request(scene, visual_source=job.request.visual_source, aspect_ratio=job.request.aspect_ratio)
                current = accepted.get(scene.scene_id)
                if (isinstance(current, dict) and current.get("request") == request.model_dump(mode="json")
                        and (current.get("fallback") is not None or current.get("visual_route") == route.model_dump(mode="json"))
                        and self._accepted_asset_valid(current)):
                    continue
                resolved_request = request
                fallback: dict[str, str] | None = None
                try:
                    candidate = select_candidate(self.media.search(request), request, self.asset_limits)
                except (ProviderValidationError, RetryableProviderError) as error:
                    fallback_search = getattr(self.media, "search_local_fallback", None)
                    if job.request.visual_source != "stock" or not callable(fallback_search):
                        raise
                    resolved_request = request.model_copy(update={"visual_source": "generated"})
                    candidate = select_candidate(fallback_search(request), resolved_request, self.asset_limits)
                    route = self.visual_router.route(scene, visual_source="generated")
                    fallback = {
                        "from": "rights-safe stock (Wikimedia Commons)",
                        "to": "local generated CC0 scene art",
                        "reason": str(error),
                    }
                if cancellation_requested and cancellation_requested(): raise PipelineCancellation("cancelled before asset acquisition")
                provider_name = "local-generated-fallback" if fallback else (self.media.provider_name(resolved_request) if hasattr(self.media, "provider_name") else type(self.media).__name__)
                path, cache_key, metadata = self.asset_acquirer.acquire(provider_name, candidate, cancellation_requested)
                accepted[scene.scene_id] = {"scene_id": scene.scene_id, "visual_route": route.model_dump(mode="json"), "request": request.model_dump(mode="json"), "resolved_request": resolved_request.model_dump(mode="json"), "candidate": candidate.model_dump(mode="json"), "cache_key": cache_key, "path": str(path), "checksum_sha256": metadata["checksum_sha256"], "validation": metadata, **({"fallback": fallback} if fallback else {})}
                self._replace_json(job.id, JobState.ASSET_ACQUISITION, "asset_manifest", manifest)
            if any(not self._accepted_asset_valid(accepted.get(scene.scene_id)) for scene in package.scene_plans): raise ProviderValidationError("not every scene has a validated accepted asset")
            if job.request.aspect_ratio == "9:16":
                manifest["quality"] = validate_shorts_visual_manifest(manifest)
                self._replace_json(job.id, JobState.ASSET_ACQUISITION, "asset_manifest", manifest)
            selected = {scene_id: AssetCandidate.model_validate(item["candidate"]) for scene_id, item in accepted.items()}
            self._replace_json(job.id, JobState.ASSET_ACQUISITION, "license_manifest", attribution_manifest(selected))
            if cancellation_requested and cancellation_requested(): raise PipelineCancellation("cancelled before contact sheet")
            visual_plan = video_plan_from_package(package, aspect_ratio=job.request.aspect_ratio)
            self._replace_json(job.id, JobState.CONTENT_GENERATING, "video_plan", visual_plan.model_dump(mode="json"))
            visual_review = storyboard_manifest(package, visual_plan, accepted, scene_contract_sha256=scene_contract_checksum)
            visual_review["direction"] = direction_report(package, self._load_json_artifact(job.id, JobState.CONTENT_GENERATING, "direction_context"))
            pages = render_contact_sheets(visual_review, self._artifact_path(job.id, "storyboard"))
            if cancellation_requested and cancellation_requested(): raise PipelineCancellation("cancelled after contact sheet")
            for index, page in enumerate(pages, 1):
                self._save_file(job.id, JobState.ASSET_ACQUISITION, f"contact_sheet_{index:03d}", page,
                                {"generator": "ffmpeg", "scene_count": len(visual_review["scenes"]), "page": index})
            visual_review["contact_sheets"] = [str(page) for page in pages]
            self._replace_json(job.id, JobState.ASSET_ACQUISITION, "storyboard_manifest", visual_review)
            self._transition(job, JobState.ASSETS_READY); return
        if job.state is JobState.ASSETS_READY:
            self._transition(job, JobState.VOICE_GENERATION); return
        if job.state is JobState.VOICE_GENERATION:
            reference = ContentPackage.model_validate(self._required_json(job.id, JobState.CONTENT_GENERATING, "content_package"))
            if reference_short.is_reference(reference):
                self._reference_voice(job, reference, cancellation_requested); return
            if self.voice_config.alignment_provider == "whisper-base-en-dtw-v1" and not job.request.language.casefold().startswith("en"):
                raise ProviderValidationError("pinned English audio alignment cannot process this job language")
            package = ContentPackage.model_validate(self._required_json(job.id, JobState.CONTENT_GENERATING, "content_package"))
            phrases = segment_content_package(package)
            if not phrases:
                raise ProviderValidationError("approved script contains no narration phrases")
            self._replace_json(job.id, JobState.VOICE_GENERATION, "segmentation_manifest", {"phrases": [phrase.model_dump(mode="json") for phrase in phrases]})
            existing = self._load_json_artifact(job.id, JobState.VOICE_GENERATION, "voice_manifest") or {"voices": []}
            alignment_contract = {"provider": self.voice_config.alignment_provider, "model_sha256": self.voice_config.alignment_model_sha256 if self.voice_config.alignment_provider != "local-waveform-v1" else None}
            pinned = existing.get("alignment_contract")
            if pinned is None and existing.get("voices"):
                pinned = {"provider": "local-waveform-v1", "model_sha256": None}
            if pinned is not None and pinned != alignment_contract:
                raise ProviderValidationError("interrupted voice job requires its original alignment provider and model")
            if self.word_aligner is None:
                assert self.voice_config.alignment_model_path is not None and self.voice_config.alignment_model_sha256 is not None
                self.word_aligner = LocalWhisperDTWAligner(model_path=self.voice_config.alignment_model_path, model_sha256=self.voice_config.alignment_model_sha256, ffmpeg_executable=str(self.voice_config.ffmpeg_executable))
            accepted = {item["phrase_id"]: item for item in existing.get("voices", [])}
            voice_id = job.request.voice_id or getattr(getattr(self.voice, "settings", None), "voice_id", "fake-voice")
            for phrase in phrases:
                if cancellation_requested is not None and cancellation_requested():
                    raise PipelineCancellation("cancelled before phrase synthesis")
                result = accepted.get(phrase.phrase_id)
                if result is None or not self._result_is_valid(result):
                    response = self.voice.synthesize(VoiceRequest(text=phrase.text, language=job.request.language, voice_id=voice_id, section_id=phrase.section_id, phrase_id=phrase.phrase_id))
                    result = {**response.model_dump(mode="json"), "phrase_id": phrase.phrase_id, "section_id": phrase.section_id, "claim_ids": list(phrase.claim_ids), "text": phrase.text}
                    accepted[phrase.phrase_id] = result
                    self._replace_json(job.id, JobState.VOICE_GENERATION, "voice_manifest", {"alignment_contract": alignment_contract, "voices": [accepted[item.phrase_id] for item in phrases if item.phrase_id in accepted]})
            measured = []
            for phrase in phrases:
                item = accepted[phrase.phrase_id]
                measured.append({**item, "duration_seconds": float(self.ffprobe.inspect(Path(str(item["artifact_path"]))) ["duration_seconds"])})
            self._replace_json(job.id, JobState.VOICE_GENERATION, "voice_manifest", {"alignment_contract": alignment_contract, "voices": measured})
            assembly_key = hashlib.sha256(json.dumps({"pause_seconds": self.voice_config.pause_seconds, "phrases": [(item["phrase_id"], item["checksum_sha256"]) for item in measured]}, sort_keys=True).encode()).hexdigest()
            narration = self._valid_artifact(job.id, JobState.VOICE_GENERATION, "narration")
            narration_path = self._artifact_path(job.id, "narration.wav")
            if narration is None or narration.provenance.get("assembly_key") != assembly_key:
                if cancellation_requested is not None and cancellation_requested():
                    raise PipelineCancellation("cancelled before narration assembly")
                self.audio_assembler.assemble(tuple(Path(str(item["artifact_path"])) for item in measured), narration_path, pause_seconds=self.voice_config.pause_seconds)
                narration = self._save_file(job.id, JobState.VOICE_GENERATION, "narration", narration_path, {"generator": "ffmpeg", "phrase_count": len(measured), "assembly_key": assembly_key})
            final_duration = float(self.ffprobe.inspect(Path(narration.path))["duration_seconds"])
            durations = tuple(float(item["duration_seconds"]) for item in measured)
            expected_duration = sum(durations) + self.voice_config.pause_seconds * (len(durations) - 1)
            if abs(final_duration - expected_duration) > self.voice_config.duration_tolerance_seconds:
                raise ProviderValidationError("assembled narration duration exceeds configured tolerance")
            target_tolerance = max(self.voice_config.duration_tolerance_seconds, job.request.target_duration_seconds * self.voice_config.target_duration_tolerance_ratio)
            if job.request.aspect_ratio == "9:16" and not shorts_duration_allowed(final_duration):
                raise ProviderValidationError(f"Shorts narration duration must be {SHORTS_MIN_DURATION_SECONDS}–{SHORTS_MAX_DURATION_SECONDS} seconds")
            if job.request.aspect_ratio != "9:16" and abs(final_duration - job.request.target_duration_seconds) > target_tolerance:
                raise ProviderValidationError("narration duration is outside the requested target tolerance")
            cues = timed_phrases(phrases, durations, self.voice_config.pause_seconds)
            timing_map: dict[str, object] = {"final_duration_seconds": final_duration, "expected_duration_seconds": expected_duration, "target_duration_seconds": job.request.target_duration_seconds, "target_duration_tolerance_seconds": target_tolerance if job.request.aspect_ratio != "9:16" else None, "duration_policy": "shorts_30_to_120" if job.request.aspect_ratio == "9:16" else "target_tolerance", "phrases": [{"phrase_id": cue.phrase.phrase_id, "section_id": cue.phrase.section_id, "start_seconds": cue.start_seconds, "end_seconds": cue.end_seconds, "duration_seconds": cue.end_seconds - cue.start_seconds} for cue in cues]}
            needs_word_timing = job.request.aspect_ratio == "9:16" or any(
                scene.card_cues or scene.teaching_cues or scene.terminal_cues
                for scene in package.scene_plans
            )
            if needs_word_timing:
                alignment_configuration = "primary"
                execution_history: dict[str, object] | None = None
                if self.voice_config.alignment_provider == "whisper-base-en-dtw-v1":
                    execution_inputs = {"alignment_contract": alignment_contract, "narration_sha256": narration.checksum_sha256, "content_sha256": self._required_artifact(job.id, JobState.CONTENT_GENERATING, "content_package").checksum_sha256}
                    execution_identity = hashlib.sha256(json.dumps(execution_inputs, sort_keys=True).encode()).hexdigest()
                    history = self._load_json_artifact(job.id, JobState.VOICE_GENERATION, "alignment_executions")
                    if history is not None and not isinstance(history, dict):
                        raise ProviderValidationError("saved alignment execution history is invalid")
                    if history is not None and history.get("input_identity") != execution_identity:
                        raise ProviderValidationError("interrupted alignment requires its original script, audio and model")
                    if history is not None and ("executions_by_configuration" not in history or "total_executions" not in history):
                        raise ProviderValidationError("saved alignment execution counts are invalid")
                    counts = history.get("executions_by_configuration", {}) if history is not None else {}
                    if not isinstance(counts, dict) or (history is not None and set(counts) != {"primary", "alternate"}):
                        raise ProviderValidationError("saved alignment execution counts are invalid")
                    primary = counts.get("primary", 0)
                    alternate = counts.get("alternate", 0)
                    total = history.get("total_executions", 0) if history is not None else 0
                    if any(type(value) is not int or value < 0 for value in (primary, alternate, total)) or total != primary + alternate:
                        raise ProviderValidationError("saved alignment execution counts are invalid")
                    transient_failures = history.get("transient_failures", total) if history is not None else 0
                    if type(transient_failures) is not int or not 0 <= transient_failures <= total:
                        raise ProviderValidationError("saved alignment transient failure count is invalid")
                    alignment_configuration = history.get("next_configuration", "primary") if history is not None else "primary"
                    if not isinstance(alignment_configuration, str) or alignment_configuration not in {"primary", "alternate"} or (alignment_configuration == "alternate" and primary == 0):
                        raise ProviderValidationError("saved alignment configuration is invalid")
                    selected_count = primary if alignment_configuration == "primary" else alternate
                    if selected_count >= 3 or total >= 4:
                        raise ProviderValidationError("audio-grounded alignment execution allowance is exhausted")
                    execution_history = {"input_identity": execution_identity, **execution_inputs, "configuration": alignment_configuration, "next_configuration": alignment_configuration, "pending_alternate": False, "executions_by_configuration": {"primary": primary + int(alignment_configuration == "primary"), "alternate": alternate + int(alignment_configuration == "alternate")}, "total_executions": total + 1, "transient_failures": transient_failures}
                    self._replace_json(job.id, JobState.VOICE_GENERATION, "alignment_executions", execution_history)
                aligned: list[WordTiming] = []
                for cue, item in zip(cues, measured, strict=True):
                    if cancellation_requested is not None and cancellation_requested():
                        raise PipelineCancellation("cancelled before phrase alignment")
                    align_kwargs = {"audio_path": Path(str(item["artifact_path"])), "text": cue.phrase.text, "phrase_id": cue.phrase.phrase_id, "section_id": cue.phrase.section_id, "phrase_start_seconds": cue.start_seconds, "phrase_end_seconds": cue.end_seconds, "ordinal_start": len(aligned)}
                    if isinstance(self.word_aligner, LocalWhisperDTWAligner):
                        align_kwargs["cancellation_requested"] = cancellation_requested
                        if alignment_configuration == "alternate":
                            align_kwargs["configuration"] = "normalized-overlap-v1"
                    try:
                        aligned.extend(self.word_aligner.align(**align_kwargs))
                    except RepairableAlignmentResult:
                        if execution_history is None or alignment_configuration != "primary" or execution_history["executions_by_configuration"]["alternate"]:
                            raise ProviderValidationError("alternate audio-grounded alignment also failed")
                        execution_history = {**execution_history, "next_configuration": "alternate", "pending_alternate": True}
                        self._replace_json(job.id, JobState.VOICE_GENERATION, "alignment_executions", execution_history)
                        raise
                    except RetryableProviderError:
                        if execution_history is not None:
                            execution_history = {**execution_history, "transient_failures": execution_history["transient_failures"] + 1}
                            self._replace_json(job.id, JobState.VOICE_GENERATION, "alignment_executions", execution_history)
                        raise
                    if cancellation_requested is not None and cancellation_requested():
                        raise PipelineCancellation("cancelled after phrase alignment")
                words = tuple(aligned)
                timing_map["words"] = [{"word": word.word, "phrase_id": word.phrase_id, "section_id": word.section_id, "ordinal": word.ordinal, "start_seconds": word.start_seconds, "end_seconds": word.end_seconds} for word in words]
                timing_map["alignment"] = {**alignment_contract, "configuration": alignment_configuration, "independently_verified": False, **verify_word_alignment(words, final_duration=final_duration, tolerance=self.voice_config.duration_tolerance_seconds, require_last_word_end=self.voice_config.alignment_provider == "local-waveform-v1")}
            self._replace_json(job.id, JobState.VOICE_GENERATION, "timing_map", timing_map)
            self._transition(job, JobState.CAPTION_GENERATION); return
        if job.state is JobState.CAPTION_GENERATION:
            package = ContentPackage.model_validate(self._required_json(job.id, JobState.CONTENT_GENERATING, "content_package"))
            if reference_short.is_reference(package):
                self._reference_captions(job, package); return
            phrases = segment_content_package(package)
            voices = self._required_json(job.id, JobState.VOICE_GENERATION, "voice_manifest")["voices"]
            durations = tuple(float(item["duration_seconds"]) for item in voices)
            cues = timed_phrases(phrases, durations, self.voice_config.pause_seconds)
            if job.request.captions_enabled:
                srt = render_srt(cues, self.voice_config.caption_line_length)
                if job.request.aspect_ratio == "9:16":
                    timing = self._required_json(job.id, JobState.VOICE_GENERATION, "timing_map")
                    words = tuple(WordTiming(**value) for value in timing.get("words", []))
                    profile = self.shorts_final_renderer.config
                    vtt = render_highlighted_ass(words, width=profile.width, height=profile.height, font_size=profile.caption_font_size, margin_vertical=profile.caption_margin_vertical, margin_horizontal=profile.caption_margin_horizontal, center_x=profile.caption_center_x, phrases=cues)
                elif any(scene.card_cues or scene.teaching_cues for scene in package.scene_plans):
                    timing = self._required_json(job.id, JobState.VOICE_GENERATION, "timing_map")
                    words = tuple(WordTiming(**value) for value in timing.get("words", []))
                    vtt = render_highlighted_ass(words, width=1920, height=1080, font_size=64,
                        margin_vertical=65, margin_horizontal=100, center_x=960, phrases=cues)
                else:
                    vtt = render_vtt(cues, self.voice_config.caption_line_length)
            else:
                # Retain both typed artifacts so downstream render/checkpoint
                # contracts remain stable; an empty WebVTT document burns no text.
                srt, vtt = "", "WEBVTT\n\n"
            self._checkpoint_generated(job.id, JobState.CAPTION_GENERATION, "captions_srt", "captions.srt", srt)
            self._checkpoint_generated(job.id, JobState.CAPTION_GENERATION, "captions", "captions.ass" if vtt.startswith("[Script Info]") else "captions.vtt", vtt)
            self._required_artifact(job.id, JobState.VOICE_GENERATION, "narration")
            self._required_artifact(job.id, JobState.CAPTION_GENERATION, "captions_srt")
            self._required_artifact(job.id, JobState.CAPTION_GENERATION, "captions")
            self._transition(job, JobState.VOICE_READY); return
        if job.state is JobState.VOICE_READY:
            self._transition(job, JobState.PREVIEW_RENDERING); return
        if job.state is JobState.PREVIEW_RENDERING:
            preview, identity = self._render_checkpoint(job, self._preview_renderer_for(job), JobState.PREVIEW_RENDERING, "preview", "preview.mp4", cancellation_requested)
            self._transition(job, JobState.PREVIEW_READY); return
        if job.state is JobState.PREVIEW_READY:
            if not self._preview_is_current(job):
                self._transition(job, JobState.PREVIEW_RENDERING); return
            manifest = self._required_json(job.id, JobState.PREVIEW_RENDERING, "preview_manifest")
            identity = str(manifest["render_identity"])
            if job.request.review_mode == "auto":
                # Auto review remains explicit and durable.  The final renderer
                # still requires an approval tied to these exact preview bytes,
                # so record a system decision before crossing the same gate that
                # manual dashboard approval uses.
                decision_id = "auto-preview-" + hashlib.sha256(
                    f"{job.id}:{identity}".encode()
                ).hexdigest()
                self.approvals.record(
                    decision_id,
                    job.id,
                    ApprovalGate.PREVIEW,
                    actor="system-auto-review",
                    reviewed_identity=identity,
                    audit={"review_mode": "auto", "render_identity": identity},
                )
                self._transition(job, JobState.PREVIEW_APPROVED, approvals=frozenset({ApprovalGate.PREVIEW})); return
            approval = self.approvals.decision(job.id, ApprovalGate.PREVIEW, reviewed_identity=identity)
            if approval is not None and approval.status == "rejected":
                raise ProviderValidationError("preview was explicitly rejected")
            if approval is None or approval.status != "approved": return
            self._transition(job, JobState.PREVIEW_APPROVED, approvals=frozenset({ApprovalGate.PREVIEW})); return
        if job.state is JobState.PREVIEW_APPROVED:
            self._transition(job, JobState.FINAL_RENDERING); return
        if job.state is JobState.FINAL_RENDERING:
            if not self._preview_is_current(job):
                self._transition(job, JobState.PREVIEW_RENDERING); return
            preview_manifest = self._required_json(job.id, JobState.PREVIEW_RENDERING, "preview_manifest")
            identity = str(preview_manifest["render_identity"])
            approval = self.approvals.decision(job.id, ApprovalGate.PREVIEW, reviewed_identity=identity)
            if approval is None or approval.status != "approved":
                raise ProviderValidationError("final render requires approval of this exact preview")
            self._render_checkpoint(job, self._final_renderer_for(job), JobState.FINAL_RENDERING, "final", "final.mp4", cancellation_requested, approval_identity=identity, approval_id=approval.id)
            self._quality_gate(job, cancellation_requested)
            self._transition(job, JobState.FINAL_READY); return
        if job.state is JobState.FINAL_READY:
            if pipeline_registry.is_illustrated(job.request):
                return   # Illustrated finals wait for review; the Story publication stages need a timing map they do not have
            self._quality_gate(job, cancellation_requested)
            self._transition(job, JobState.PUBLICATION_PREPARING); return
        if job.state is JobState.PUBLICATION_PREPARING:
            self._publication_checkpoints(job, cancellation_requested)
            self._transition(job, JobState.PUBLICATION_APPROVAL_REQUIRED); return
        if job.state is JobState.PUBLICATION_APPROVAL_REQUIRED:
            package = self._publication_package(job)
            effective_identity = str(package["publication_identity"])
            saved = self._load_json_artifact(job.id, JobState.PUBLICATION_PREPARING, "publication_package")
            if saved is None or saved.get("publication_identity") != effective_identity:
                self._replace_json(job.id, JobState.PUBLICATION_PREPARING, "publication_package", package)
            decision = self.approvals.decision(job.id, ApprovalGate.PUBLICATION_PREPARATION, reviewed_identity=effective_identity)
            if decision is not None and decision.status == "rejected":
                raise ProviderValidationError("publication preparation was explicitly rejected")
            if decision is None or decision.status != "approved":
                return
            package["effective_approval_id"] = decision.id
            self._replace_json(job.id, JobState.PUBLICATION_PREPARING, "publication_package", package)
            self._transition(job, JobState.PUBLICATION_READY, approvals=frozenset({ApprovalGate.PUBLICATION_PREPARATION})); return
        if job.state is JobState.PUBLICATION_READY:
            self._publish_checkpoint(job, cancellation_requested); return
        if job.state is JobState.PUBLISHING:
            self._publish_checkpoint(job, cancellation_requested); return
        if job.state is JobState.PUBLICATION_VERIFICATION_PENDING:
            self._verify_publication(job, cancellation_requested); return
        if job.state is JobState.PUBLICATION_RECONCILING:
            self._transition(job, JobState.PUBLISHED); return
        raise RuntimeError(f"unsupported pipeline state: {job.state.value}")

    def _publish_checkpoint(self, job: PipelineJob, cancellation_requested: Callable[[], bool] | None) -> None:
        """M13's only mutating boundary; each remote step follows a durable update."""
        self._ensure_ownership(force=True)
        package = self._required_json(job.id, JobState.PUBLICATION_PREPARING, "publication_package")
        config = self.youtube_config
        if not config.enabled or config.dry_run: return
        if job.request.production_mode == "source_clip":
            from types import SimpleNamespace
            from tubeforge.pipeline.clip_review import reviewed_clip_disclosure
            try:
                with self.artifacts._session_factory() as session:
                    review = reviewed_clip_disclosure(
                        session, SimpleNamespace(source_job_id=job.id, sha256=package["final_video"]["checksum_sha256"]),
                        self.artifact_root,
                    )
                if review["thumbnail_sha256"] != package["thumbnail"]["checksum_sha256"]:
                    raise ValueError("publication thumbnail differs from the reviewed Publishing thumbnail")
                if package.get("provenance", {}).get("clip_review_record_sha256") != review["record_sha256"]:
                    raise ValueError("clip review changed; prepare and approve the current publication package")
            except (ValueError, OSError, KeyError, TypeError) as error:
                raise ProviderValidationError("clip publication requires current rights/disclosure review: " + str(error)) from error
        provider = self.publisher
        if not all(hasattr(provider, name) for name in ("authenticated_channel_id", "create_or_resume_video", "apply_metadata", "set_thumbnail", "fetch_video")):
            raise ProviderValidationError("configured publisher does not implement the YouTube publishing boundary")
        channel = provider.authenticated_channel_id()
        if channel != config.expected_channel_id: raise ProviderAuthenticationError("authenticated YouTube channel does not match configured channel")
        intent = {"package_identity": package["publication_identity"], "channel_id": channel, "privacy": config.privacy, "implementation_version": config.implementation_version}
        identity = publication_identity(intent)
        decision = self.approvals.approved(job.id, ApprovalGate.PUBLISH, reviewed_identity=identity)
        if decision is None: return
        record = self.publications.ensure(job.id, identity, str(package["publication_identity"]), channel, intent)
        if record.state == "creation_ambiguous":
            raise ProviderValidationError("upload outcome is ambiguous; reconcile manually before a new upload")
        if cancellation_requested and cancellation_requested(): raise PipelineCancellation("cancelled before YouTube mutation")
        metadata = VideoMetadata(title_options=(str(package["metadata"]["title"]),), description=str(package["metadata"]["description"]), tags=tuple(package["metadata"]["tags"]))
        request = PublishRequest(platform="youtube", artifact_path=str(package["final_video"]["path"]), metadata=metadata, privacy=PublishPrivacy(config.privacy), idempotency_key=identity, contains_synthetic_media=review["contains_synthetic_media"] if job.request.production_mode == "source_clip" else None)
        if record.remote_video_id is None:
            if provider.authenticated_channel_id() != channel:
                raise ProviderAuthenticationError("authenticated YouTube channel changed before upload")
            self._ensure_ownership(force=True)
            try: remote_id = provider.create_or_resume_video(request, cancellation_requested=cancellation_requested)
            except AmbiguousProviderError as error:
                self._ensure_ownership(force=True)
                self.publications.update(identity, state="creation_ambiguous", error_message="remote creation outcome unknown")
                raise ProviderValidationError("upload outcome is ambiguous; no automatic retry will create another video") from error
            self._ensure_ownership(force=True)
            record = self.publications.update(identity, remote_video_id=remote_id, state="remote_created")
        else:
            remote = provider.fetch_video(str(record.remote_video_id))
            if remote is None:
                self.publications.update(identity, state="reconciliation_required", error_message="recorded remote video is missing")
                raise RemoteResourceMissingError("recorded YouTube video is missing; manual reconciliation required")
        if cancellation_requested and cancellation_requested(): raise PipelineCancellation("cancelled after YouTube video creation")
        if not record.metadata_applied:
            if provider.authenticated_channel_id() != channel:
                raise ProviderAuthenticationError("authenticated YouTube channel changed before metadata update")
            self._ensure_ownership(force=True)
            provider.apply_metadata(str(record.remote_video_id), request)
            self._ensure_ownership(force=True)
            record = self.publications.update(identity, metadata_applied=True, state="metadata_applied")
        if cancellation_requested and cancellation_requested(): raise PipelineCancellation("cancelled before YouTube thumbnail update")
        if not record.thumbnail_applied:
            if provider.authenticated_channel_id() != channel:
                raise ProviderAuthenticationError("authenticated YouTube channel changed before thumbnail update")
            self._ensure_ownership(force=True)
            provider.set_thumbnail(str(record.remote_video_id), str(package["thumbnail"]["path"]))
            self._ensure_ownership(force=True)
            record = self.publications.update(identity, thumbnail_applied=True, state="thumbnail_applied")
        # Upload mutations are complete. M14 performs the first read-only health check separately.
        self.publications.update(identity, state="verification_pending")
        self._transition(job, JobState.PUBLISHING, approvals=frozenset({ApprovalGate.PUBLISH})) if job.state is JobState.PUBLICATION_READY else None
        if job.state is JobState.PUBLISHING: self._transition(job, JobState.PUBLICATION_VERIFICATION_PENDING)

    def _verify_publication(self, job: PipelineJob, cancellation_requested: Callable[[], bool] | None) -> None:
        """M14's strictly read-only remote reconciliation boundary."""
        if not self.verification_config.enabled:
            self._transition(job, JobState.PUBLICATION_RECONCILING); return
        if cancellation_requested and cancellation_requested():
            raise PipelineCancellation("cancelled before publication reconciliation")
        package = self._required_json(job.id, JobState.PUBLICATION_PREPARING, "publication_package")
        identity = publication_identity({"package_identity": package["publication_identity"], "channel_id": self.youtube_config.expected_channel_id, "privacy": self.youtube_config.privacy, "implementation_version": self.youtube_config.implementation_version})
        record = self.publications.get(identity)
        if record is None or not record.remote_video_id or record.package_identity != str(package["publication_identity"]):
            raise ProviderValidationError("publication identity is inconsistent; manual reconciliation required")
        provider = self.publisher
        if not hasattr(provider, "fetch_publication_snapshot"):
            raise ProviderValidationError("configured publisher cannot perform read-only publication reconciliation")
        snapshot: RemotePublicationSnapshot = provider.fetch_publication_snapshot(str(record.remote_video_id))
        if cancellation_requested and cancellation_requested():
            raise PipelineCancellation("cancelled after publication reconciliation")
        health, drift, message = self._publication_health(package, record.created_at, snapshot)
        self._ensure_ownership(force=True)
        self.publications.observe(identity, health, snapshot.model_dump(mode="json"), drift)
        self.publications.update(identity, state=health, error_message=message)
        if health == "healthy":
            self._transition(job, JobState.PUBLICATION_RECONCILING); return
        if health == "pending": return
        raise ProviderValidationError(message or f"publication health is {health}")

    def _publication_health(self, package: dict[str, object], created_at: datetime, snapshot: RemotePublicationSnapshot) -> tuple[str, dict[str, object], str | None]:
        if not snapshot.exists:
            return "remote_missing", {}, "recorded remote video is missing; TubeForge will not recreate it"
        if snapshot.processing is RemoteProcessingState.FAILED:
            return "failed", {}, snapshot.processing_reason or "YouTube processing failed"
        if snapshot.processing in {RemoteProcessingState.PROCESSING, RemoteProcessingState.UNKNOWN}:
            elapsed = (datetime.now(UTC) - created_at).total_seconds()
            if elapsed > self.verification_config.maximum_processing_wait_seconds:
                return "intervention_required", {}, "YouTube processing exceeded the configured wait limit"
            return "pending", {}, None
        expected = package["metadata"]
        drift: dict[str, object] = {}
        if snapshot.privacy is None or snapshot.privacy.value != self.youtube_config.privacy: drift["privacy"] = {"expected": self.youtube_config.privacy, "observed": snapshot.privacy.value if snapshot.privacy else None}
        if snapshot.title != expected["title"]: drift["title"] = {"expected": expected["title"], "observed": snapshot.title}
        if snapshot.description != expected["description"]: drift["description"] = {"expected": expected["description"], "observed": snapshot.description}
        if snapshot.tags is not None and {tag.casefold() for tag in snapshot.tags} != {str(tag).casefold() for tag in expected["tags"]}: drift["tags"] = {"expected": expected["tags"], "observed": list(snapshot.tags)}
        # Exact thumbnail bytes cannot be proven through Data API; missing metadata is a known problem.
        if snapshot.thumbnail_present is False: drift["thumbnail"] = {"expected": "present", "observed": "absent"}
        if drift: return "drift_detected", drift, "remote publication differs from approved package"
        return "healthy", {"thumbnail": "verification_limited" if snapshot.thumbnail_present is None else "present"}, None

    def _quality_gate(self, job: PipelineJob, cancellation_requested=None) -> None:
        """Persist an independent final-media validation before publication work."""
        existing = self._load_json_artifact(job.id, JobState.FINAL_READY, "quality_report")
        final = self._required_artifact(job.id, JobState.FINAL_RENDERING, "final")
        clip_options = None
        if job.request.production_mode == "source_clip":
            from tubeforge.pipeline import clip_quality
            plan = self._load_json_artifact(job.id, JobState.SOURCE_ACQUIRING, "clip_plan") or {}
            final_manifest=self._load_json_artifact(job.id,JobState.FINAL_RENDERING,"final_manifest") or {}
            if final_manifest.get("selected_revision_id"):
                from tubeforge.core import runtime_settings
                plan={**plan,"max_clip_seconds":runtime_settings.shared().value("clips.edit_max_seconds",180)}
            clip_options = clip_quality.options(plan)
            if existing and (existing.get("profile") != clip_quality.PROFILE or existing.get("quality_inputs") != clip_options):
                existing = None
        if existing is not None and existing.get("final_checksum_sha256") == final.checksum_sha256:
            if not existing.get("passed"):
                raise ProviderValidationError("final quality gate has unresolved hard failures")
            return
        if self._reference_package(job) is not None:
            report = self._reference_quality(job, final)
        elif job.request.production_mode == "source_clip":
            from tubeforge.rendering.loudness import LoudnessCancelled
            try:
                report = clip_quality.validate(
                    Path(final.path), ffmpeg=str(self.voice_config.ffmpeg_executable),
                    ffprobe=str(self.voice_config.ffprobe_executable),
                    cancelled=cancellation_requested, **clip_options,
                )
            except LoudnessCancelled as error:
                raise PipelineCancellation("cancelled during clip quality review") from error
        else:
            timing = self._required_json(job.id, JobState.VOICE_GENERATION, "timing_map")
            phrases = timing.get("phrases", [])
            expected = float(phrases[-1]["end_seconds"]) if isinstance(phrases, list) and phrases else 0.0
            captions = self._valid_artifact(job.id, JobState.CAPTION_GENERATION, "captions")
            renderer = self._final_renderer_for(job)
            report = validate_final_artifact(path=Path(final.path), expected_duration=expected, renderer=renderer, captions_path=Path(captions.path) if captions else None, captions_required=job.request.captions_enabled).model_dump(mode="json")
            if job.request.aspect_ratio == "9:16":
                findings = list(report["findings"])
                media = report.get("media", {})
                actual_duration = float(media.get("duration_seconds", 0)) if isinstance(media, dict) else 0.0
                alignment = timing.get("alignment")
                segments, *_ = self._render_inputs(job, renderer)
                paced = pace_segments(segments, renderer.config.scene_max_duration_seconds)
                maximum_hold = maximum_static_hold(segments, renderer.config.scene_max_duration_seconds)
                motion_variants = tuple(renderer.motion_variant(index) for index, segment in enumerate(paced) if segment.media_type == "image" and segment.animation is None)
                if not shorts_duration_allowed(actual_duration):
                    findings.append({"code": "shorts_duration", "severity": "error", "message": f"Shorts duration {actual_duration:.3f}s is outside {SHORTS_MIN_DURATION_SECONDS}–{SHORTS_MAX_DURATION_SECONDS} seconds"})
                if not isinstance(alignment, dict) or not alignment.get("verified") or float(alignment.get("first_word_seconds", 99)) > 3:
                    findings.append({"code": "shorts_word_alignment", "severity": "error", "message": "word alignment is missing, unverified, or starts after the three-second hook window"})
                if maximum_hold > renderer.config.scene_max_duration_seconds + 0.001:
                    findings.append({"code": "shorts_pacing", "severity": "error", "message": "a visual hold exceeds the Shorts pacing limit"})
                if len(motion_variants) >= 4 and len(set(motion_variants)) < 3:
                    findings.append({"code": "shorts_repetitive_motion", "severity": "error", "message": "Shorts camera motion repeats without enough direction or speed variation"})
                asset_quality = self._required_json(job.id, JobState.ASSET_ACQUISITION, "asset_manifest").get("quality")
                if not isinstance(asset_quality, dict) or not asset_quality.get("passed"):
                    findings.append({"code": "shorts_visual_style", "severity": "error", "message": "Shorts visual aspect ratio and style gate is missing or failed"})
                if captions and job.request.captions_enabled:
                    text = Path(captions.path).read_text(encoding="utf-8")
                    safe = f"PlayResX: {renderer.config.width}" in text and f"PlayResY: {renderer.config.height}" in text and f",{renderer.config.caption_margin_horizontal},{renderer.config.caption_margin_horizontal},{renderer.config.caption_margin_vertical},1" in text
                    if renderer.config.caption_center_x is not None:
                        safe = safe and f"\\pos({renderer.config.caption_center_x},{renderer.config.height - renderer.config.caption_margin_vertical})" in text
                    if not safe:
                        findings.append({"code": "shorts_caption_safe_area", "severity": "error", "message": "highlighted captions do not match the configured portrait safe area"})
                    for row in (line for line in text.splitlines() if line.startswith("Dialogue:")):
                        # ASS dialogue rows contain nine metadata fields before Text.
                        # Split by field count so margins are not mistaken for caption
                        # text, while preserving any commas that belong to the cue.
                        cue_text = _ass_dialogue_text(row)
                        visible = re.sub(r"\{[^}]*\}", "", cue_text)
                        if any(len(line.strip()) > 18 for line in visible.split(r"\N")):
                            findings.append({"code": "shorts_caption_line_width", "severity": "error", "message": "a highlighted caption line is too wide for the portrait safe area"})
                            break
                report["findings"] = findings
                report["passed"] = not any(item["severity"] == "error" for item in findings)
                report["shorts"] = {"aspect_ratio": "9:16", "maximum_visual_hold_seconds": maximum_hold, "motion_variants": list(motion_variants), "visual_quality": asset_quality, "word_alignment": alignment, "caption_safe_area": {"margin_horizontal": renderer.config.caption_margin_horizontal, "margin_vertical": renderer.config.caption_margin_vertical}}
        if clip_options is not None and report.get("final_checksum_sha256") != final.checksum_sha256:
            report["findings"].append({"code": "clip_checksum", "severity": "error", "message": "Final changed after its checkpoint"})
            report["passed"] = False
        report["final_checksum_sha256"] = final.checksum_sha256
        self._replace_json(job.id, JobState.FINAL_READY, "quality_report", report)
        self.events.append(job.id, "quality_gate_completed", passed=report["passed"], findings=report["findings"])
        if not report["passed"]:
            if clip_options is not None:
                errors = [item["message"] for item in report["findings"] if item["severity"] == "error"]
                raise ProviderValidationError("Clip quality failed. " + " ".join(errors))
            raise ProviderValidationError("final quality gate failed")

    # ---- reference-short-v1 path (shared rendering/shorts library) ----------

    def _reference_package(self, job: PipelineJob) -> ContentPackage | None:
        raw = self._load_json_artifact(job.id, JobState.CONTENT_GENERATING, "content_package")
        if raw is None or "reference_short" not in raw:
            return None
        package = ContentPackage.model_validate(raw)
        return package if reference_short.is_reference(package) else None

    def _reference_dir(self, job: PipelineJob) -> Path:
        return self._artifact_path(job.id, "reference")

    pixabay_config = None
    capture_config = None

    def _reference_assets(self, job: PipelineJob, package: ContentPackage, cancellation_requested=None) -> None:
        """Prepare optional real-imagery plates (never failing the job), then keep the contact sheet for review."""
        topic = package.reference_short
        from tubeforge.media import watermark as watermark_module   # the Studio choice is snapshotted into the job here
        mark_text, mark_style = watermark_module.for_request(job.request)
        reference_short.write_options(self._reference_dir(job), show_sources=job.request.show_source_credit, watermark=mark_text, mascot=job.request.show_mascot, style=job.request.video_style, watermark_style=mark_style)
        plates = self._reference_plates(job, topic, cancellation_requested)
        directory = self._reference_dir(job) / "layout"
        for index, page in enumerate(reference_short.layout_review(topic, directory), 1):
            self._save_file(job.id, JobState.ASSET_ACQUISITION, f"contact_sheet_{index:03d}", page,
                            {"generator": "rendering.shorts.review", "scene_count": len(topic.scenes), "page": index})
        self._replace_json(job.id, JobState.ASSET_ACQUISITION, "asset_manifest", {"scenes": {}, "profile": "reference-short-v1", "quality": {"passed": True, "method": "layout-qa"}, "plates": plates})
        self._transition(job, JobState.ASSETS_READY)

    def _reference_plates(self, job: PipelineJob, topic, cancellation_requested) -> dict[str, object]:
        """Pixabay B-roll and source screenshots; each scene falls back to its template on any failure."""
        from tubeforge.pipeline.capture import make_capture
        from tubeforge.pipeline.plates import prepare_plates
        from tubeforge.providers.media.pixabay import PixabayClient
        directory = self._reference_dir(job)
        directory.mkdir(parents=True, exist_ok=True)
        wants_visuals = any(scene.visual is not None for scene in topic.scenes)
        if not wants_visuals:
            (directory / "plates").mkdir(exist_ok=True)
            return {"scenes": {}}
        pixabay = PixabayClient(self.pixabay_config) if self.pixabay_config is not None else None
        capture = make_capture(self.capture_config) if self.capture_config is not None else None
        manifest = prepare_plates(topic, directory, pixabay=pixabay, capture=capture, cancelled=cancellation_requested or (lambda: False))
        self.events.append(job.id, "plates_prepared", scenes={key: value["kind"] for key, value in manifest["scenes"].items()},
                           fallbacks={key: value.get("reason") for key, value in manifest["scenes"].items() if value["kind"] == "none"})
        return {"scenes": {key: {k: v for k, v in value.items() if k != "evidence"} | ({"evidence": value["evidence"]} if "evidence" in value else {})
                           for key, value in manifest["scenes"].items()}}

    def _reference_voice(self, job: PipelineJob, package: ContentPackage, cancellation_requested) -> None:
        directory = self._reference_dir(job)
        topic = package.reference_short
        existing = self._valid_artifact(job.id, JobState.VOICE_GENERATION, "narration")
        timing_artifact = self._valid_artifact(job.id, JobState.VOICE_GENERATION, "timing_map")
        timeline = None
        if existing and timing_artifact and (directory / "topic.json").is_file():
            try:
                timeline = reference_short.load_timeline(topic, directory)
            except ProviderValidationError:
                timeline = None
        if timeline is None:
            self._ensure_ownership(force=True)
            voice = job.request.voice_id if job.request.voice_id and job.request.voice_id != "piper" else None
            timeline = reference_short.prepare_speech(topic, directory, self.reference_config, voice=voice,
                                                      speed_scale=job.request.voice_speed_scale,
                                                      cancelled=cancellation_requested or (lambda: False))
        self._save_file(job.id, JobState.VOICE_GENERATION, "narration", directory / "narration.wav", {"generator": "rendering.shorts.prepare", "sample_rate": 48000})
        self._save_file(job.id, JobState.VOICE_GENERATION, "voice_manifest", directory / "voice-manifest.json", {"generator": "rendering.shorts.prepare"})
        self._save_file(job.id, JobState.VOICE_GENERATION, "timing_map", directory / "timeline.json", {"alignment": [t.alignment for t in timeline.timings], "duration": timeline.duration})
        self.events.append(job.id, "reference_speech_ready", duration=round(timeline.duration, 2), alignment=sorted({t.alignment for t in timeline.timings}))
        report_path = directory / "pronunciation-report.json"
        if report_path.is_file():
            try:
                report = json.loads(report_path.read_text())
                suspects = [{"words": s["display"], "expected": s["expected"], "heard": s["heard"]}
                            for group in report["groups"] for s in group["suspects"]][:12]
                self.events.append(job.id, "pronunciation_checked", suspect_count=report["suspect_count"], suspects=suspects)
            except (OSError, ValueError, KeyError):
                pass
        self._transition(job, JobState.CAPTION_GENERATION)

    def _reference_captions(self, job: PipelineJob, package: ContentPackage) -> None:
        timeline = reference_short.load_timeline(package.reference_short, self._reference_dir(job))
        srt = reference_short.srt_from_timeline(timeline)
        self._checkpoint_generated(job.id, JobState.CAPTION_GENERATION, "captions_srt", "captions.srt", srt)
        self._checkpoint_generated(job.id, JobState.CAPTION_GENERATION, "captions", "captions-display.srt", srt)
        self._transition(job, JobState.VOICE_READY)

    def _reference_timing(self, job: PipelineJob, package: ContentPackage) -> dict[str, object]:
        """Legacy-shaped timing map for publication metadata; Shorts publish without chapters."""
        timeline = reference_short.load_timeline(package.reference_short, self._reference_dir(job))
        return {"final_duration_seconds": timeline.timings[-1].end, "phrases": []}

    def _reference_inputs(self, job: PipelineJob, package: ContentPackage) -> tuple[dict[str, object], str]:
        directory = self._reference_dir(job)
        content = self._required_artifact(job.id, JobState.CONTENT_GENERATING, "content_package")
        narration = self._required_artifact(job.id, JobState.VOICE_GENERATION, "narration")
        timing = self._required_artifact(job.id, JobState.VOICE_GENERATION, "timing_map")
        inputs = {"content": content.checksum_sha256, "narration": narration.checksum_sha256, "timing_map": timing.checksum_sha256}
        plates = reference_short.plates_identity(directory)
        if plates != "none":
            inputs["plates"] = plates
        options = reference_short.options_identity(directory)
        if options != "none":
            inputs["options"] = options
        return inputs, hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()

    def _reference_music(self, job: PipelineJob) -> MusicSelection:
        return resolve_bed(self.music_catalog, job.request.music_track)

    @staticmethod
    def _music_identity(music: MusicSelection) -> str:
        return f"track:{music.record.checksum_sha256}" if music.kind == "track" else music.kind

    @staticmethod
    def _music_bed(music: MusicSelection) -> "Path | str | None":
        if music.kind == "synthesized":
            return "synthesized"
        if music.kind == "silence":
            return None
        return Path(music.record.path)

    def _reference_source_identity(self, job: PipelineJob, package: ContentPackage, inputs: dict, name: str, approval_identity: str | None, *, music_sha: str = "none") -> str:
        return reference_short.render_identity(package.reference_short, str(inputs["narration"]), str(inputs["timing_map"]),
                                               draft=name == "preview", approval_identity=approval_identity,
                                               plates_sha=str(inputs.get("plates", "none")), options_sha=str(inputs.get("options", "none")),
                                               music_sha=music_sha, renderer=self.reference_config.renderer)

    def _reference_disclosure(self, job, stage, package, output, checksum):
        from tubeforge.pipeline.channel_safety import disclosure_record, read_audio
        self._replace_json(job.id, stage, "disclosure_record", disclosure_record(
            package.model_dump(mode="json"), read_audio(output, self.music_catalog),
            job_id=job.id, final_checksum=checksum))

    def _reference_render_checkpoint(self, job: PipelineJob, stage: JobState, name: str, filename: str, cancellation_requested, *, approval_identity: str | None, approval_id: str | None) -> tuple[Artifact, str]:
        package = self._reference_package(job)
        inputs, input_identity = self._reference_inputs(job, package)
        music = self._reference_music(job)
        music_sha = self._music_identity(music)
        source_identity = self._reference_source_identity(job, package, inputs, name, approval_identity, music_sha=music_sha)
        existing = self._valid_artifact(job.id, stage, name)
        manifest = self._load_json_artifact(job.id, stage, f"{name}_manifest")
        if existing and manifest and manifest.get("source_render_identity") == source_identity and manifest.get("input_identity") == input_identity:
            if name == "final":
                self._reference_disclosure(job, stage, package, Path(existing.path), existing.checksum_sha256)
            return existing, str(manifest["render_identity"])
        directory = self._reference_dir(job)
        timeline = reference_short.load_timeline(package.reference_short, directory)
        output = self._artifact_path(job.id, filename)
        self._ensure_ownership(force=True)
        selected_renderer = reference_short.renderer_version(self.reference_config, style=reference_short.load_style(directory))
        self.events.append(job.id, "render_started", render=name, renderer=selected_renderer)
        report = reference_short.render(timeline, directory, output, self.reference_config, draft=name == "preview",
                                        cancelled=cancellation_requested or (lambda: False), bed=self._music_bed(music))
        self._ensure_ownership(force=True)
        checksum = self._checksum(output)
        identity = hashlib.sha256(json.dumps({"source_render_identity": source_identity, "artifact_checksum": checksum, "render_instance": uuid.uuid4().hex}, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        provenance = {"render_identity": identity, "source_render_identity": source_identity, "renderer_template_version": selected_renderer, "render_strategy": "reference-shorts-library" if self.reference_config.renderer == "pil" else "hyperframes-scenes", "input_identity": input_identity, "inputs": inputs, "qa": {key: report.get(key) for key in ("passed", "loudness", "realtime_factor", "peak_process_rss_kib", "alignment", "distinct_frame_events", "draft")}, "approval_identity": approval_identity, "approval_id": approval_id}
        artifact = self._save_artifact(Artifact(job.id, stage, name, str(output), checksum, provenance))
        self._replace_json(job.id, stage, f"{name}_manifest", {**provenance, "artifact_checksum": artifact.checksum_sha256})
        qa_path = output.with_suffix(".qa.json")
        if qa_path.is_file():
            self._save_file(job.id, stage, f"{name}_qa", qa_path, {"generator": "rendering.shorts.encode"})
        if name == "final":
            self._reference_disclosure(job, stage, package, output, artifact.checksum_sha256)
        self.events.append(job.id, "render_completed", render=name, checksum_sha256=artifact.checksum_sha256)
        return artifact, identity

    def _reference_preview_is_current(self, job: PipelineJob) -> bool:
        try:
            package = self._reference_package(job)
            preview = self._required_artifact(job.id, JobState.PREVIEW_RENDERING, "preview")
            manifest = self._required_json(job.id, JobState.PREVIEW_RENDERING, "preview_manifest")
            inputs, input_identity = self._reference_inputs(job, package)
            music_sha = self._music_identity(self._reference_music(job))
            return (manifest.get("artifact_checksum") == preview.checksum_sha256 and manifest.get("input_identity") == input_identity
                    and manifest.get("source_render_identity") == self._reference_source_identity(job, package, inputs, "preview", None, music_sha=music_sha)
                    and self._checksum(Path(preview.path)) == preview.checksum_sha256)
        except (ProviderValidationError, OSError):
            return False

    def _reference_quality(self, job: PipelineJob, final: Artifact) -> dict[str, object]:
        """The library already decoded, probed and loudness-gated the final; re-verify bytes."""
        qa_path = Path(final.path).with_suffix(".qa.json")
        findings: list[dict[str, str]] = []
        report: dict[str, object] = {"media": {}}
        if not qa_path.is_file():
            findings.append({"code": "reference_qa_missing", "severity": "error", "message": "render QA report is missing"})
        else:
            qa = json.loads(qa_path.read_text())
            report["reference_qa"] = {key: qa.get(key) for key in ("passed", "loudness", "probe", "realtime_factor", "alignment", "narration_health", "audio_health", "temporal_qa")}
            if not qa.get("passed") or qa.get("draft") or qa.get("video_sha256") != final.checksum_sha256:
                findings.append({"code": "reference_qa_failed", "severity": "error", "message": "render QA did not pass for this exact final file"})
        report["findings"] = findings
        report["passed"] = not findings
        return report

    def _publication_checkpoints(self, job: PipelineJob, cancellation_requested: Callable[[], bool] | None) -> None:
        """Build independent, locally validated M12 metadata and thumbnail checkpoints."""
        if job.request.production_mode == "source_clip":
            self._source_clip_publication_checkpoints(job, cancellation_requested)
            return
        final = self._required_artifact(job.id, JobState.FINAL_RENDERING, "final")
        final_manifest = self._required_json(job.id, JobState.FINAL_RENDERING, "final_manifest")
        content = self._required_artifact(job.id, JobState.CONTENT_GENERATING, "content_package")
        package = ContentPackage.model_validate(self._required_json(job.id, JobState.CONTENT_GENERATING, "content_package"))
        reference = self._reference_package(job)
        timing = self._reference_timing(job, reference) if reference is not None else self._required_json(job.id, JobState.VOICE_GENERATION, "timing_map")
        metadata_inputs = {"content_identity": content.checksum_sha256, "final_render_identity": final_manifest.get("render_identity"), "generator": {"provider": "deterministic-local", "model": None}, "template_version": self.publication_config.metadata_template_version, "config": self.publication_config.model_dump(mode="json", include={"title_max_length", "description_max_length", "tag_max_count", "tag_max_length", "tag_payload_max_length", "metadata_template_version"}), "timing_identity": self._required_artifact(job.id, JobState.VOICE_GENERATION, "timing_map").checksum_sha256}
        music = catalog_track(self.music_catalog, job.request.music_track)
        if music is not None:
            metadata_inputs["music"] = music.model_dump(mode="json")
        metadata_identity = publication_identity(metadata_inputs)
        current = self._load_json_artifact(job.id, JobState.PUBLICATION_PREPARING, "metadata")
        if current is None or current.get("metadata_identity") != metadata_identity:
            data = metadata_from_package(package, timing, self.publication_config)
            if music is not None and music.attribution_required:
                description = str(data["description"]).rstrip() + "\n\nMusic: " + music.attribution
                if len(description) > self.publication_config.description_max_length:
                    raise ProviderValidationError("music attribution would exceed the publication description limit")
                data["description"] = description
                data["validation"]["music_attribution"] = "included"
            self._replace_json(job.id, JobState.PUBLICATION_PREPARING, "metadata", {**data, "metadata_identity": metadata_identity, "provenance": {**metadata_inputs, "validation": data["validation"]}})
        metadata = self._required_json(job.id, JobState.PUBLICATION_PREPARING, "metadata")
        if reference is not None:
            # Procedural scenes carry no acquired assets; bind the thumbnail to the exact final render instead.
            asset_identities = [final.checksum_sha256]
        else:
            assets = self._required_json(job.id, JobState.ASSET_ACQUISITION, "asset_manifest").get("scenes", {})
            if not isinstance(assets, dict) or not assets or any(not self._accepted_asset_valid(value) for value in assets.values()):
                raise ProviderValidationError("thumbnail requires currently approved source assets")
            asset_identities = sorted(str(value["checksum_sha256"]) for value in assets.values())
        thumbnail_inputs = {"asset_identities": asset_identities, "content_identity": content.checksum_sha256, "title": metadata["title"], "template_version": self.publication_config.thumbnail_template_version, "dimensions": [self.publication_config.thumbnail_width, self.publication_config.thumbnail_height], "renderer_version": "m12-local-png-v1"}
        thumbnail_identity = publication_identity(thumbnail_inputs)
        thumbnail = self._valid_artifact(job.id, JobState.PUBLICATION_PREPARING, "thumbnail")
        thumbnail_manifest = self._load_json_artifact(job.id, JobState.PUBLICATION_PREPARING, "thumbnail_provenance")
        reusable = thumbnail is not None and thumbnail_manifest is not None and thumbnail_manifest.get("thumbnail_identity") == thumbnail_identity
        if reusable:
            validate_thumbnail(Path(thumbnail.path), self.publication_config)
        else:
            if cancellation_requested and cancellation_requested():
                raise PipelineCancellation("cancelled before thumbnail generation")
            output = self._artifact_path(job.id, "thumbnail.png")
            temporary = output.with_suffix(".png.tmp")
            try:
                render_thumbnail(temporary, thumbnail_identity=thumbnail_identity, title=str(metadata["title"]), width=self.publication_config.thumbnail_width, height=self.publication_config.thumbnail_height)
                validation = validate_thumbnail(temporary, self.publication_config)
                if cancellation_requested and cancellation_requested():
                    raise PipelineCancellation("cancelled before thumbnail promotion")
                temporary.replace(output)
                thumbnail = self._save_file(job.id, JobState.PUBLICATION_PREPARING, "thumbnail", output, {"thumbnail_identity": thumbnail_identity, **thumbnail_inputs, **validation})
                self._replace_json(job.id, JobState.PUBLICATION_PREPARING, "thumbnail_provenance", {"thumbnail_identity": thumbnail_identity, "artifact_checksum": thumbnail.checksum_sha256, **thumbnail_inputs, **validation})
            finally:
                temporary.unlink(missing_ok=True)
        self._replace_json(job.id, JobState.PUBLICATION_PREPARING, "publication_package", self._publication_package(job, final=final, metadata=metadata))

    def _source_clip_publication_checkpoints(self, job: PipelineJob, cancellation_requested: Callable[[], bool] | None) -> None:
        """Prepare one selected short as a normal publication asset without a script."""
        final = self._required_artifact(job.id, JobState.FINAL_RENDERING, "final")
        final_manifest = self._required_json(job.id, JobState.FINAL_RENDERING, "final_manifest")
        source = self._required_json(job.id, JobState.SOURCE_INSPECTING, "source_metadata")
        candidate = final_manifest.get("selected_candidate") or self._required_json(job.id, JobState.CLIP_RENDERING, "clip_manifest")["clips"][0]["candidate"]
        title = str((candidate.get("hook_title") if final_manifest.get("selection_id") else None) or source.get("title") or job.request.topic)[:self.publication_config.title_max_length]
        metadata_inputs = {"source_external_id": source.get("id"), "final_checksum": final.checksum_sha256, "candidate": candidate, "template_version": "source-clip-metadata-v1", **({"selection_id":final_manifest["selection_id"]} if final_manifest.get("selection_id") else {})}
        metadata = {"title": title, "description": f"Short highlight from {source.get('webpage_url') or job.request.source_url}\n\nSelected by TubeForge transcript analysis.", "tags": ["shorts", "highlight"], "chapters": [], "metadata_identity": publication_identity(metadata_inputs), "provenance": metadata_inputs, "validation": "accepted"}
        self._replace_json(job.id, JobState.PUBLICATION_PREPARING, "metadata", metadata)
        thumbnail_inputs = {"final_checksum": final.checksum_sha256, "title": title, "template_version": "source-clip-thumbnail-v1", "dimensions": [self.publication_config.thumbnail_width, self.publication_config.thumbnail_height]}
        if final_manifest.get("selection_id"):
            thumbnail_inputs["selection_id"] = final_manifest["selection_id"]
        thumbnail_identity = publication_identity(thumbnail_inputs)
        thumbnail = self._valid_artifact(job.id, JobState.PUBLICATION_PREPARING, "thumbnail")
        manifest = self._load_json_artifact(job.id, JobState.PUBLICATION_PREPARING, "thumbnail_provenance")
        if thumbnail is None or manifest is None or manifest.get("thumbnail_identity") != thumbnail_identity:
            if cancellation_requested and cancellation_requested(): raise PipelineCancellation("cancelled before source clip thumbnail generation")
            output = (Path(final.path).parent/"thumbnail.png") if final_manifest.get("selection_id") else self._artifact_path(job.id,"thumbnail.png")
            temporary = output.with_suffix(".png.tmp")
            try:
                render_thumbnail(temporary, thumbnail_identity=thumbnail_identity, title=title, width=self.publication_config.thumbnail_width, height=self.publication_config.thumbnail_height)
                validation = validate_thumbnail(temporary, self.publication_config)
                temporary.replace(output)
                thumbnail = self._save_file(job.id, JobState.PUBLICATION_PREPARING, "thumbnail", output, {"thumbnail_identity": thumbnail_identity, **thumbnail_inputs, **validation})
                self._replace_json(job.id, JobState.PUBLICATION_PREPARING, "thumbnail_provenance", {"thumbnail_identity": thumbnail_identity, "artifact_checksum": thumbnail.checksum_sha256, **thumbnail_inputs, **validation})
            finally:
                temporary.unlink(missing_ok=True)
        self._replace_json(job.id, JobState.PUBLICATION_PREPARING, "publication_package", self._publication_package(job, final=final, metadata=metadata))

    def _publication_package(self, job: PipelineJob, *, final: Artifact | None = None, metadata: dict[str, object] | None = None) -> dict[str, object]:
        final = final or self._required_artifact(job.id, JobState.FINAL_RENDERING, "final")
        final_manifest = self._required_json(job.id, JobState.FINAL_RENDERING, "final_manifest")
        metadata = metadata or self._required_json(job.id, JobState.PUBLICATION_PREPARING, "metadata")
        thumbnail = self._required_artifact(job.id, JobState.PUBLICATION_PREPARING, "thumbnail")
        thumbnail_provenance = self._required_json(job.id, JobState.PUBLICATION_PREPARING, "thumbnail_provenance")
        variants = plan_variants(master_path=final.path, title=str(metadata["title"]), description=str(metadata["description"]), tags=tuple(str(tag) for tag in metadata["tags"]))
        value = {"final_video": {"path": final.path, "checksum_sha256": final.checksum_sha256, "render_identity": final_manifest.get("render_identity")}, "metadata": {key: metadata[key] for key in ("title", "description", "tags", "chapters", "metadata_identity", "engagement_comment") if key in metadata}, "variants": [item.model_dump(mode="json") for item in variants], "thumbnail": {"path": thumbnail.path, "checksum_sha256": thumbnail.checksum_sha256, "thumbnail_identity": thumbnail_provenance["thumbnail_identity"]}, "provenance": {"metadata": metadata["provenance"], "thumbnail": thumbnail_provenance}}
        if job.request.production_mode == "source_clip":
            source = self._required_json(job.id, JobState.SOURCE_INSPECTING, "source_metadata")
            candidate = final_manifest.get("selected_candidate") or self._required_json(job.id, JobState.CLIP_RENDERING, "clip_manifest")["clips"][0]["candidate"]
            value.pop("variants")
            value["provenance"]["source_clip"] = {"source_external_id": source.get("id"), "candidate": candidate}
            review_record = self._valid_artifact(job.id, JobState.FINAL_RENDERING, "clip_disclosure_record")
            if review_record is not None:
                value["provenance"]["clip_review_record_sha256"] = review_record.checksum_sha256
            if (Path(final.path).parent / "publishing" / "thumbnail.json").exists():
                from tubeforge.pipeline.clip_review import current_clip_thumbnail
                selected_thumbnail = current_clip_thumbnail(Path(final.path), self.artifact_root)
                value["thumbnail"] = selected_thumbnail
                value["provenance"]["thumbnail"] = {
                    **selected_thumbnail, "template_version": "publishing-jpeg-v1",
                }
        return {**value, "publication_identity": publication_identity(value), "effective_approval_id": None}

    def _render_checkpoint(self, job: PipelineJob, renderer: PreviewRenderer, stage: JobState, name: str, filename: str, cancellation_requested: Callable[[], bool] | None, *, approval_identity: str | None = None, approval_id: str | None = None) -> tuple[Artifact, str]:
        """Render only after every source checkpoint has been revalidated."""
        if self._reference_package(job) is not None:
            return self._reference_render_checkpoint(job, stage, name, filename, cancellation_requested, approval_identity=approval_identity, approval_id=approval_id)
        segments, narration, captions, input_identity, inputs = self._render_inputs(job, renderer)
        source_render_identity = self._render_identity(
            renderer, segments, narration, captions, input_identity, approval_identity,
        )
        existing = self._valid_artifact(job.id, stage, name)
        manifest = self._load_json_artifact(job.id, stage, f"{name}_manifest")
        if existing and manifest and manifest.get("source_render_identity") == source_render_identity and manifest.get("input_identity") == input_identity and manifest.get("renderer_template_version") == renderer.template_version:
            renderer.validate(Path(existing.path), segments[-1].end_seconds)
            return existing, str(manifest["render_identity"])
        output = self._artifact_path(job.id, filename)
        self._ensure_ownership(force=True)
        _event("render_started", job_id=job.id, render=name, output=str(output))
        self.events.append(job.id, "render_started", render=name)
        music_data = inputs.get("music")
        music_path = Path(str(music_data["path"])) if isinstance(music_data, dict) else None
        if music_path is None:
            result = renderer.render(segments, Path(narration.path), Path(captions.path), output, cancellation_requested=cancellation_requested)
        else:
            result = renderer.render(segments, Path(narration.path), Path(captions.path), output, music=music_path, cancellation_requested=cancellation_requested)
        self._ensure_ownership(force=True)
        identity = hashlib.sha256(json.dumps({"source_render_identity": source_render_identity, "artifact_checksum": result["checksum_sha256"], "render_instance": uuid.uuid4().hex}, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        provenance = {"render_identity": identity, "source_render_identity": source_render_identity, "renderer_template_version": renderer.template_version, "render_strategy": result.get("render_strategy", "single-graph"), "input_identity": input_identity, "inputs": inputs, "probe": result["metadata"], "validation": result["metadata"], "command": result["command"], "approval_identity": approval_identity, "approval_id": approval_id}
        artifact = self._save_artifact(Artifact(job.id, stage, name, str(output), str(result["checksum_sha256"]), provenance))
        self._replace_json(job.id, stage, f"{name}_manifest", {**provenance, "artifact_checksum": artifact.checksum_sha256})
        _event("render_completed", job_id=job.id, render=name, output=str(output), checksum_sha256=artifact.checksum_sha256)
        self.events.append(job.id, "render_completed", render=name, checksum_sha256=artifact.checksum_sha256)
        return artifact, identity

    def _render_inputs(self, job: PipelineJob, renderer: PreviewRenderer) -> tuple[tuple, Artifact, Artifact, str, dict[str, object]]:
        """Return checksummed render inputs used to bind preview approval."""
        content = self._required_artifact(job.id, JobState.CONTENT_GENERATING, "content_package")
        package = ContentPackage.model_validate(self._required_json(job.id, JobState.CONTENT_GENERATING, "content_package"))
        narration = self._required_artifact(job.id, JobState.VOICE_GENERATION, "narration")
        captions = self._required_artifact(job.id, JobState.CAPTION_GENERATION, "captions")
        timing_artifact = self._required_artifact(job.id, JobState.VOICE_GENERATION, "timing_map")
        timing = self._required_json(job.id, JobState.VOICE_GENERATION, "timing_map")
        assets = self._required_json(job.id, JobState.ASSET_ACQUISITION, "asset_manifest").get("scenes")
        if not isinstance(assets, dict): raise ProviderValidationError("accepted asset manifest is invalid")
        if any(not self._accepted_asset_valid(value) for value in assets.values()): raise ProviderValidationError("accepted asset was modified or is unsafe")
        scene_contract = None
        contract_artifact = None
        if any(scene.visual_type in EXPLICIT_SCENE_LAYOUTS for scene in package.scene_plans):
            contract_artifact = self._required_artifact(job.id, JobState.ASSET_ACQUISITION, "scene_contract")
            source_artifact = self._required_artifact(job.id, JobState.CONTENT_GENERATING, "source_packet")
            approved_identity = content.checksum_sha256 if job.request.review_mode == "auto" else None
            if job.request.review_mode == "manual":
                decision = self.approvals.approved(job.id, ApprovalGate.SCRIPT, reviewed_identity=content.checksum_sha256)
                approved_identity = decision.reviewed_identity if decision else None
            try:
                try:
                    scene_contract = ScriptBoundSceneContract.model_validate_json(Path(contract_artifact.path).read_bytes())
                    scene_contract.validate_against(Path(content.path).read_bytes(), Path(source_artifact.path).read_bytes(), accepted_script_identity=approved_identity)
                except SceneContractDriftError:
                    # The stored contract was compiled by older code; rebuild it from the exact approved script and retry the check once.
                    scene_contract = compile_scene_contract(Path(content.path).read_bytes(), Path(source_artifact.path).read_bytes(), accepted_script_identity=approved_identity)
                    if scene_contract is None: raise
                    self._replace_json(job.id, JobState.ASSET_ACQUISITION, "scene_contract", scene_contract.model_dump(mode="json"))
                    contract_artifact = self._required_artifact(job.id, JobState.ASSET_ACQUISITION, "scene_contract")
            except SceneContractDriftError as error:
                raise RetryableProviderError(str(error)) from error
            except ValueError as error:
                raise ProviderValidationError(str(error)) from error
        segments = build_timeline(package, timing, assets, tolerance=renderer.config.sync_tolerance_seconds, scene_contract=scene_contract)
        inputs = {"content": content.checksum_sha256, "timing_map": timing_artifact.checksum_sha256, "narration": narration.checksum_sha256, "captions": captions.checksum_sha256, "assets": [{"scene_id": segment.scene_id, "checksum_sha256": segment.asset_checksum} for segment in segments]}
        if contract_artifact is not None:
            inputs["scene_contract"] = contract_artifact.checksum_sha256
        track = catalog_track(self.music_catalog, job.request.music_track)
        if track is not None:
            inputs["music"] = track.model_dump(mode="json")
            if renderer.config.audio_normalization_enabled:
                inputs["audio_mix_version"] = MUSIC_LOUDNESS_VERSION
        input_identity = hashlib.sha256(json.dumps(inputs, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        return segments, narration, captions, input_identity, inputs

    def _preview_is_current(self, job: PipelineJob) -> bool:
        """Fail closed when the approved preview or any of its inputs changed."""
        if self._reference_package(job) is not None:
            return self._reference_preview_is_current(job)
        try:
            renderer = self._preview_renderer_for(job)
            preview = self._required_artifact(job.id, JobState.PREVIEW_RENDERING, "preview")
            manifest = self._required_json(job.id, JobState.PREVIEW_RENDERING, "preview_manifest")
            segments, narration, captions, input_identity, inputs = self._render_inputs(job, renderer)
            expected_source_identity = self._render_identity(
                renderer, segments, narration, captions, input_identity,
            )
            if manifest.get("artifact_checksum") != preview.checksum_sha256:
                return False
            if manifest.get("input_identity") != input_identity or manifest.get("inputs") != inputs:
                return False
            if manifest.get("source_render_identity") != expected_source_identity or manifest.get("renderer_template_version") != renderer.template_version:
                return False
            renderer.validate(Path(preview.path), segments[-1].end_seconds)
            return True
        except ProviderValidationError:
            return False

    def _preview_renderer_for(self, job: PipelineJob) -> PreviewRenderer:
        return self.shorts_preview_renderer if job.request.aspect_ratio == "9:16" else self.preview_renderer

    def _final_renderer_for(self, job: PipelineJob) -> PreviewRenderer:
        return self.shorts_final_renderer if job.request.aspect_ratio == "9:16" else self.final_renderer

    @staticmethod
    def _render_identity(renderer: PreviewRenderer, segments: tuple, narration: Artifact, captions: Artifact, input_identity: str, approval_identity: str | None = None) -> str:
        """Bind renderer settings and every durable input into one render identity."""
        renderer_identity = renderer.identity(
            segments, Path(narration.path), Path(captions.path), approval_identity=approval_identity,
        )
        material = {"renderer_identity": renderer_identity, "input_identity": input_identity}
        return hashlib.sha256(json.dumps(material, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    def _transition(self, job: PipelineJob, target: JobState, **kwargs: object) -> None:
        snapshot = self.machine.transition(PipelineSnapshot(job.state, job.resume_state), target, **kwargs)
        self._update_state(job.id, snapshot.state, snapshot.resume_state)

    def _ensure_ownership(self, *, force: bool = False) -> None:
        check = _ownership_check.get()
        if check is not None and not check(force=force):
            raise PipelineOwnershipLost("worker lease ownership was lost")

    def _update_state(self, job_id: str, state: JobState, resume_state: JobState | None = None, failure_message: str | None = None) -> None:
        self._ensure_ownership(force=True)
        now = time.monotonic()
        previous = self._state_clock.get(job_id)
        _event("job_state", job_id=job_id, state=state.value, previous_state=previous[0].value if previous else None, previous_state_duration_ms=round((now - previous[1]) * 1000, 1) if previous else None, error=failure_message)
        self._state_clock[job_id] = (state, now)
        check = _ownership_check.get()
        if check is None:
            self.jobs.update_state(job_id, state, resume_state, failure_message)
            _event("state_transition", job_id=job_id, state=state.value, resume_state=resume_state.value if resume_state else None)
            self.events.append(job_id, "state_transition", state=state.value, resume_state=resume_state.value if resume_state else None, failure_message=failure_message)
            return
        worker_id, clock = self._ownership_context(check)
        if worker_id is None:
            raise PipelineOwnershipLost("worker ownership callback does not identify its owner")
        now = clock()
        result = self.jobs.update_state_if_claimed(job_id, worker_id, now=now, state=state, resume_state=resume_state, failure_message=failure_message)
        if result is None:
            raise PipelineOwnershipLost("worker lease ownership was lost before state transition")
        _event("state_transition", job_id=job_id, state=state.value, resume_state=resume_state.value if resume_state else None)
        self.events.append(job_id, "state_transition", state=state.value, resume_state=resume_state.value if resume_state else None, failure_message=failure_message)

    def _artifact_path(self, job_id: str, filename: str) -> Path:
        return self.artifact_root / job_id / filename

    def _checkpoint_generated(self, job_id: str, stage: JobState, name: str, filename: str, contents: str) -> Artifact:
        existing = self._valid_artifact(job_id, stage, name)
        encoded = contents.encode()
        if existing and Path(existing.path).read_bytes() == encoded:
            return existing
        self._ensure_ownership(force=True)
        path = self._artifact_path(job_id, filename)
        self._atomic_write(path, encoded)
        return self._save_artifact(Artifact(job_id, stage, name, str(path), self._checksum(path), {"generator": "deterministic"}))

    def _checkpoint_json(self, job_id: str, stage: JobState, name: str, value: object) -> Artifact:
        return self._checkpoint_generated(job_id, stage, name, f"{name}.json", json.dumps(value, sort_keys=True))

    def _replace_json(self, job_id: str, stage: JobState, name: str, value: object) -> Artifact:
        path = self._artifact_path(job_id, f"{name}.json")
        contents = json.dumps(value, sort_keys=True).encode()
        self._ensure_ownership(force=True)
        if not path.is_file() or path.read_bytes() != contents:
            self._atomic_write(path, contents)
        return self._save_artifact(Artifact(job_id, stage, name, str(path), self._checksum(path), {"generator": "deterministic"}))

    def _save_file(self, job_id: str, stage: JobState, name: str, path: Path, provenance: dict[str, object]) -> Artifact:
        if not path.is_file() or path.stat().st_size == 0:
            raise ProviderValidationError(f"generated artifact missing or empty: {name}")
        self._ensure_ownership(force=True)
        return self._save_artifact(Artifact(job_id, stage, name, str(path), self._checksum(path), provenance))

    def _save_artifact(self, artifact: Artifact) -> Artifact:
        self._ensure_ownership(force=True)
        check = _ownership_check.get()
        if check is None:
            return self.artifacts.save(artifact)
        worker_id, clock = self._ownership_context(check)
        now = clock()
        if worker_id is None:
            raise PipelineOwnershipLost("worker ownership callback does not identify its owner")
        saved = self.artifacts.save_if_claimed(artifact, worker_id, now=now)
        if saved is None:
            raise PipelineOwnershipLost("worker lease ownership was lost before checkpoint promotion")
        return saved

    @staticmethod
    def _ownership_context(check: Callable[..., bool]) -> tuple[str | None, Callable[[], datetime]]:
        """Read ownership metadata from either a callback or its bound object."""
        owner = getattr(check, "__self__", None)
        worker_id = getattr(check, "worker_id", None) or getattr(owner, "worker_id", None)
        clock = getattr(check, "clock", None) or getattr(owner, "clock", None) or (lambda: datetime.now(UTC))
        return worker_id, clock

    @classmethod
    def _watermark_arguments(cls, job: PipelineJob) -> dict:
        """``{"watermark": mark}`` only when the job has one, so a producer that predates the option is called exactly as before."""
        mark = cls._watermark_for(job)
        return {"watermark": mark} if mark is not None else {}

    @staticmethod
    def _watermark_for(job: PipelineJob):
        """The job's watermark (Studio -> Watermark), or None: nothing is drawn unless the request carries text."""
        from tubeforge.media import watermark as watermark_module
        return watermark_module.from_options(*watermark_module.for_request(job.request))

    def _kahani_music_checkpoint(self, job: PipelineJob):
        """Freeze the existing catalogue selection before script generation."""
        from tubeforge.pipeline.music import MusicSelection, MusicTrackRecord, resolve_bed
        stage, name = JobState.CONTENT_GENERATING, 'kahani_music_selection'
        if self.artifacts.get(job.id, stage, name) is None:
            selected = resolve_bed(self.music_catalog, job.request.music_track)
            saved = {'requested_music': job.request.music_track, 'kind': selected.kind,
                     'record': selected.record.model_dump(mode='json') if selected.record else None}
            self._checkpoint_json(job.id, stage, name, saved)
        else:
            saved = self._required_json(job.id, stage, name)
        if saved.get('requested_music') != job.request.music_track or saved.get('kind') not in {'track', 'silence', 'synthesized'}:
            raise ProviderValidationError('saved Kahani music selection changed')
        record = MusicTrackRecord.model_validate(saved['record']) if saved['kind'] == 'track' else None
        if record and (not Path(record.path).is_file() or self._checksum(Path(record.path)) != record.checksum_sha256):
            raise ProviderValidationError('selected Kahani music changed or is unavailable')
        return MusicSelection(saved['kind'], record)

    def _kahani_verified_sources_required(self, job: PipelineJob) -> bool:
        """Freeze the operator's source policy before research or narration starts.

        A missing or tampered checkpoint after source work began fails closed;
        a changed Settings value applies only to later jobs, not this retry.
        """
        from tubeforge.core import runtime_settings
        stage = JobState.CONTENT_GENERATING
        name = "kahani_source_policy"
        artifact = self.artifacts.get(job.id, stage, name)
        try:
            saved = self._load_json_artifact(job.id, stage, name)
        except (OSError, ValueError) as error:
            raise ProviderValidationError("saved Kahani source policy is invalid") from error
        if artifact is not None and saved is None:
            raise ProviderValidationError("saved Kahani source policy is missing or changed")
        if saved is None:
            if any(self.artifacts.get(job.id, stage, item) is not None
                   for item in ("source_research", "source_packet", "effective_content_request")):
                raise ProviderValidationError("Kahani source policy is missing after source work began")
            required = runtime_settings.shared().value("script.require_verified_sources", True)
            if type(required) is not bool:
                raise ProviderValidationError("Kahani source policy must be a boolean")
            saved = {"schema_version": 1, "verified_sources_required": required}
            self._checkpoint_json(job.id, stage, name, saved)
        if (not isinstance(saved, dict) or set(saved) != {"schema_version", "verified_sources_required"}
                or type(saved.get("schema_version")) is not int or saved.get("schema_version") != 1
                or type(saved.get("verified_sources_required")) is not bool):
            raise ProviderValidationError("saved Kahani source policy is invalid")
        return saved["verified_sources_required"]

    def _kahani_plan_checkpoint(self, job: PipelineJob, cancellation_requested: Callable[[], bool] | None = None):
        """Recover or generate the trusted plan, using the job's frozen source policy."""
        from tubeforge.providers.content.kahani_binding import bind_kahani_output
        from tubeforge.providers.content.youtube_skills import KAHANI_PROFILE
        return self._reel_plan_checkpoint(job, cancellation_requested, label="Kahani", profile=KAHANI_PROFILE,
                                          generator="generate_kahani", bind=bind_kahani_output)

    def _illustrated_plan_checkpoint(self, job: PipelineJob, cancellation_requested: Callable[[], bool] | None = None):
        """The Illustrated Cuts plan under the same receipt, source policy and fences as Kahani (artifact name ``kahani_plan``)."""
        from tubeforge.providers.content.illustrated import bind_illustrated_output
        return self._reel_plan_checkpoint(job, cancellation_requested, label="Illustrated", profile=pipeline_registry.ILLUSTRATED_PROMPT,
                                          generator="generate_illustrated", bind=bind_illustrated_output)

    def _reel_plan_checkpoint(self, job: PipelineJob, cancellation_requested, *, label: str, profile: str, generator: str, bind):
        if job.request.prompt_version != profile:
            raise ProviderValidationError(f"{label} plan requested for a different profile")
        required = self._kahani_verified_sources_required(job)
        request = self._effective_content_request(job)
        name, stage = "kahani_plan", JobState.CONTENT_GENERATING
        artifact = self.artifacts.get(job.id, stage, name)
        try:
            saved = self._load_json_artifact(job.id, stage, name)
        except (OSError, ValueError) as error:
            raise ProviderValidationError(f"saved {label} plan is invalid") from error
        if artifact is not None and saved is None:
            raise ProviderValidationError(f"saved {label} plan is missing or changed")
        if saved is None:
            if cancellation_requested and cancellation_requested():
                raise PipelineCancellation(f"cancelled before {label} plan generation")
            self._ensure_ownership(force=True)
            generate = getattr(self.content, generator, None)
            if generate is None:
                raise ProviderValidationError(f"selected content provider does not support {label}")
            plan = generate(request, verified_sources_required=required, next_part_queued=False)
            if cancellation_requested and cancellation_requested():
                raise PipelineCancellation(f"cancelled after {label} plan generation")
            plan = bind(plan.model_dump(mode="json"), request, verified_sources_required=required)
            saved = {"schema_version": 1, "verified_sources_required": required,
                     "plan": plan.model_dump(mode="json"),
                     "provenance": getattr(self.content, "last_provenance", None) or {},
                     "usage": getattr(self.content, "last_usage", None) or {}}
            self._checkpoint_json(job.id, stage, name, saved)
        if (not isinstance(saved, dict) or set(saved) != {"schema_version", "verified_sources_required", "plan", "provenance", "usage"}
                or type(saved.get("schema_version")) is not int or saved["schema_version"] != 1
                or type(saved.get("verified_sources_required")) is not bool or saved["verified_sources_required"] != required
                or not isinstance(saved.get("provenance"), dict) or not isinstance(saved.get("usage"), dict)):
            raise ProviderValidationError(f"saved {label} plan receipt is invalid")
        try:
            return bind(saved["plan"], request, verified_sources_required=required)
        except (ValueError, TypeError, KeyError) as error:
            raise ProviderValidationError(f"saved {label} plan no longer matches its request") from error

    def _effective_content_request(self, job: PipelineJob) -> ContentRequest:
        """Checkpoint the exact, provenance-bearing request used for generation.

        Offline/fake runs retain operator-supplied metadata without network I/O.
        When source ingestion is enabled, immutable bounded snapshots replace
        those references before the content adapter receives the request.
        """
        from tubeforge.reference.short_prepare import CONTEXT_PREFIX
        from tubeforge.core import runtime_settings
        from tubeforge.providers.content.youtube_skills import KAHANI_PROFILE
        reel_profiles = {KAHANI_PROFILE, pipeline_registry.ILLUSTRATED_PROMPT}
        source_aware_profiles = {CONTENT_TEMPLATE_VERSION, "m6-content-v8", *reel_profiles}
        required = (self._kahani_verified_sources_required(job) if job.request.prompt_version in reel_profiles
                    else runtime_settings.shared().value("script.require_verified_sources", True))
        relaxed = not required
        if any(note.startswith(CONTEXT_PREFIX) for note in job.request.notes) and not self.research_enabled and not relaxed:
            raise ProviderValidationError("Reference Shorts require independent source research before writing")
        existing = self._load_json_artifact(job.id, JobState.CONTENT_GENERATING, "effective_content_request")
        if existing is None and self.artifacts.get(job.id, JobState.CONTENT_GENERATING, "effective_content_request") is not None:
            raise ProviderValidationError("saved effective source request is missing or has changed")
        packet = self._load_json_artifact(job.id, JobState.CONTENT_GENERATING, "source_packet")
        if packet is None and self.artifacts.get(job.id, JobState.CONTENT_GENERATING, "source_packet") is not None:
            raise ProviderValidationError("saved source snapshot is missing or has changed")
        if existing is not None:
            return ContentRequest.model_validate(existing)
        if packet is None:
            from tubeforge.providers.content.research import needs_research, ResearchResult, fetch_research_packet
            # Reference Shorts (m6-content-v8) research the same way: a notes-only brief has no evidence, and the
            # writer correctly refuses "insufficient_sources" rather than inventing facts for it.
            if relaxed and job.request.prompt_version in source_aware_profiles:
                # The operator accepted unverified facts: their notes are the evidence, so no web research runs.
                packet = resolve_source_packet(job.request.sources, channel_approved=self.channel_approved_sources.get(job.request.channel_identity, ()),
                                               ingestor=None, captured_at=job.created_at or datetime.now(UTC))
                self.events.append(job.id, "sources_unverified_accepted", source_count=len(packet["sources"]), setting="script.require_verified_sources")
            elif self.research_enabled and job.request.prompt_version in source_aware_profiles and needs_research(job.request):
                research = self._load_json_artifact(job.id, JobState.CONTENT_GENERATING, "source_research")
                if research is None:
                    if self.artifacts.get(job.id, JobState.CONTENT_GENERATING, "source_research") is not None:
                        raise ProviderValidationError("saved research result is missing or has changed")
                    researcher = getattr(self.content, "research_sources", None)
                    if researcher is None:
                        raise ProviderValidationError("Automatic topic research requires the host Codex provider")
                    self.events.append(job.id, "source_research_started", provider=f"host-{job.request.script_owner}-research")
                    research = researcher(job.request)
                    self._checkpoint_json(job.id, JobState.CONTENT_GENERATING, "source_research", research)
                packet = fetch_research_packet(ResearchResult.model_validate(research["package"]))
                self.events.append(job.id, "source_research_completed", source_count=len(packet["sources"]),
                                   assessment=packet["research_assessment"])
            elif job.request.prompt_version in reel_profiles and needs_research(job.request):
                # With verification on, unverified local notes are not a source
                # merely because independent research is disabled in config.
                from urllib.parse import urlparse
                from tubeforge.core.errors import InsufficientSourcesError
                approved = tuple(source for source in self.channel_approved_sources.get(job.request.channel_identity, ())
                                 if source.excerpt and source.excerpt.strip()
                                 and urlparse(str(source.url)).hostname != "local.invalid")
                if not approved:
                    raise InsufficientSourcesError("Enable independent research or provide approved source excerpts before generating a Kahani.")
                packet = resolve_source_packet((), channel_approved=approved, ingestor=None,
                                               captured_at=job.created_at or datetime.now(UTC))
            elif job.request.prompt_version in {CONTENT_TEMPLATE_VERSION, *reel_profiles}:
                packet = resolve_source_packet(
                    job.request.sources,
                    channel_approved=self.channel_approved_sources.get(job.request.channel_identity, ()),
                    ingestor=self.source_ingestor,
                    captured_at=job.created_at or datetime.now(UTC),
                )
            elif self.source_ingestor is None:
                packet = {
                    "schema_version": "1.0",
                    "retrieval_mode": "operator_supplied",
                    "sources": [source.model_dump(mode="json") for source in job.request.sources],
                }
            else:
                snapshots = tuple(self.source_ingestor.ingest(source) for source in job.request.sources)
                packet = {"retrieval_mode": "fetched", **source_packet(snapshots)}
            self._checkpoint_json(job.id, JobState.CONTENT_GENERATING, "source_packet", packet)

        sources = packet.get("sources")
        if not isinstance(sources, list) or not sources:
            raise ProviderValidationError("source packet contains no usable sources")
        allowed = set(SourceReference.model_fields)
        references = tuple(
            SourceReference.model_validate({key: value for key, value in item.items() if key in allowed})
            for item in sources if isinstance(item, dict)
        )
        if not references:
            raise ProviderValidationError("source packet contains no valid source references")
        updates = {"sources": references}
        if packet.get("retrieval_mode") == "codex_researched":
            # The brief remains a hypothesis; model-written assessment is context,
            # never an additional factual source or an operator approval.
            assessment = "Research assessment (verify against sources): " + str(packet["research_assessment"])
            updates["notes"] = ((*job.request.notes, assessment) if len(job.request.notes) < 30
                                else (*job.request.notes[:-1], job.request.notes[-1] + "\n" + assessment))
        if relaxed:
            # Say it to the writer in the request itself, so it does not refuse for thin sources.
            note = RELAXED_ACCURACY_NOTE
            updates["notes"] = ((*updates.get("notes", job.request.notes), note) if len(updates.get("notes", job.request.notes)) < 30
                                else (*updates.get("notes", job.request.notes)[:-1], updates.get("notes", job.request.notes)[-1] + "\n" + note))
        if job.request.prompt_version == KAHANI_PROFILE and runtime_settings.shared().value("kahani.cutout_art", True):
            # The stored art is part of the request the writer sees (frozen with it): casting from art that exists is how a Short is drawn without new images.
            from tubeforge.rendering.cutout import catalog
            art = catalog.brief()
            current = updates.get("notes", job.request.notes)
            if art and len(current) < 30 and not any(note.startswith(catalog.ART_BRIEF_PREFIX) for note in current):
                updates["notes"] = (*current, art)
        request = job.request.model_copy(update=updates)
        self._checkpoint_json(job.id, JobState.CONTENT_GENERATING, "effective_content_request", request.model_dump(mode="json"))
        return request

    def _direction_context(self, job: PipelineJob) -> dict[str, object]:
        # A retry must never resample history or modify the writer's cache key.
        saved = self.artifacts.get(job.id, JobState.CONTENT_GENERATING, "direction_context")
        if saved is not None:
            value = self._required_json(job.id, JobState.CONTENT_GENERATING, "direction_context")
            if value.get("version") != "channel-angle-context-v1" or value.get("job_id") != job.id or value.get("channel_identity") != job.request.channel_identity:
                raise ProviderValidationError("saved direction context does not match this job")
            return value
        value = {"version": "channel-angle-context-v1", "job_id": job.id,
                 "channel_identity": job.request.channel_identity,
                 "recent_angles": self.jobs.recent_channel_angles(job),
                 "scope": "local briefs; editorial review only; not sources or analytics"}
        self._checkpoint_json(job.id, JobState.CONTENT_GENERATING, "direction_context", value)
        return value

    def _load_json_artifact(self, job_id: str, stage: JobState, name: str) -> dict[str, object] | None:
        artifact = self._valid_artifact(job_id, stage, name)
        return json.loads(Path(artifact.path).read_text(encoding="utf-8")) if artifact else None

    def _required_json(self, job_id: str, stage: JobState, name: str) -> dict[str, object]:
        value = self._load_json_artifact(job_id, stage, name)
        if value is None: raise ProviderValidationError(f"required checkpoint missing or invalid: {name}")
        return value

    def _required_artifact(self, job_id: str, stage: JobState, name: str) -> Artifact:
        artifact = self._valid_artifact(job_id, stage, name)
        if artifact is None: raise ProviderValidationError(f"required checkpoint missing or invalid: {name}")
        return artifact

    def _valid_artifact(self, job_id: str, stage: JobState, name: str) -> Artifact | None:
        artifact = self.artifacts.get(job_id, stage, name)
        if artifact and Path(artifact.path).is_file() and self._checksum(Path(artifact.path)) == artifact.checksum_sha256: return artifact
        return None


    def _accepted_asset_valid(self, value: object) -> bool:
        try:
            if not isinstance(value, dict): return False
            path=Path(str(value["path"])); validation=value["validation"]
            candidate_data = value["candidate"]
            if not isinstance(candidate_data, dict) or not {"license_name", "editorial_only", "review_required", "attribution_required"}.issubset(candidate_data): return False
            candidate = AssetCandidate.model_validate(candidate_data)
            if candidate.provider_asset_id.startswith("local-motion-"):
                return False  # Rebuild abstract v1 graphics from the approved scene fields.
            request_data = value.get("request")
            expected_style = storyboard_style_for(str(request_data.get("visual_type"))) if isinstance(request_data, dict) else None
            if candidate.provider_asset_id.startswith("local-storyboard-") and (expected_style is None or not str(candidate.source_version or "").startswith(expected_style + ":")):
                return False  # A resumed asset stage must use the current graphics design.
            if not (
                path.is_file()
                and path.stat().st_size > 0
                and self._checksum(path) == value["checksum_sha256"]
                and validation["checksum_sha256"] == value["checksum_sha256"]
                and validation["validation_version"] == ASSET_VALIDATION_VERSION
                and asset_policy_valid(candidate, self.asset_limits)
            ):
                return False
            # A checkpoint is only a hint. Decode the current bytes again so a
            # forged or stale validation record cannot promote corrupt media.
            inspected = inspect_media(path, candidate.media_type, self.asset_limits)
            return all(validation.get(field) == inspected.get(field) for field in ("media_type", "width", "height"))
        except (KeyError, OSError, ProviderValidationError, TypeError, ValueError): return False
    def _result_is_valid(self, result: object) -> bool:
        if not isinstance(result, dict):
            return False
        try:
            path = Path(str(result["artifact_path"]))
            duration = float(result["duration_seconds"])
            return (
                path.is_file()
                and path.stat().st_size > 0
                and self._checksum(path) == result["checksum_sha256"]
                and math.isfinite(duration)
                and duration > 0
            )
        except (KeyError, OSError, ValueError, TypeError):
            return False

    @staticmethod
    def _atomic_write(path: Path, contents: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True); temporary = path.with_suffix(path.suffix + ".tmp"); temporary.write_bytes(contents); temporary.replace(path)

    @staticmethod
    def _checksum(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def _metadata(self, job: PipelineJob):
        from tubeforge.domain.contracts import VideoMetadata
        return VideoMetadata.model_validate(self._required_json(job.id, JobState.CONTENT_GENERATING, "content_package")["metadata"])

    def _upload_once(self, job: PipelineJob, operation: str, path: str, privacy: PublishPrivacy, approval_id: str | None = None):
        """Use a durable key/receipt so recovery never starts a second upload."""
        self._ensure_ownership(force=True)
        key = f"{job.id}:{operation}"
        if self.external_operations is not None:
            receipt = self.external_operations.receipt(key)
            if receipt is not None:
                from tubeforge.domain.contracts import PublishResult
                return PublishResult.model_validate(receipt)
            if not self.external_operations.reserve(job.id, operation, key):
                raise ProviderValidationError(f"external operation pending reconciliation: {operation}")
        self._ensure_ownership(force=True)
        result = self.publisher.upload(PublishRequest(platform="youtube", artifact_path=path, metadata=self._metadata(job), privacy=privacy, idempotency_key=key, public_publish_approval_id=approval_id))
        self._ensure_ownership(force=True)
        if self.external_operations is not None:
            self.external_operations.complete(key, result.model_dump(mode="json"))
        return result


def _ass_dialogue_text(row: str) -> str:
    """Return the ASS Text field without swallowing commas in the caption."""
    fields = row.split(",", 9)
    return fields[-1] if len(fields) == 10 else ""
