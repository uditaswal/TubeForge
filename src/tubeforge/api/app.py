"""Application factory and operational endpoints."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from pathlib import Path
from datetime import UTC, datetime
import hashlib
import html
import json
import logging
import subprocess
import os
import secrets
import shlex
import shutil
import threading
import time
import wave
from uuid import uuid4
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError

from tubeforge.domain.watermark_choices import WatermarkStyle
from tubeforge.core.app_logging import configure_logging, request_id_var
from tubeforge.core.config import Settings, load_settings, validate_selected_provider
from tubeforge.media import speech_text
from tubeforge.api.scene_ui import SCENE_CONTROLS
from tubeforge.api.design_system import STATIC_PREFIX, register_design_assets
from tubeforge.api.link_intake_ui import LINK_INTAKE_SCRIPT
from tubeforge.api.studio_shell import STUDIO_NAV_ITEMS, STUDIO_SCRIPT
from tubeforge.api.design_system import spa_shell_close, spa_shell_open
from tubeforge.api.generation_ui import GENERATION_CONTROLS, JOB_EXTRAS_SCRIPT
from tubeforge.api.scheduling_ui import SCHEDULING_SCRIPT
from tubeforge.core.runtime import Runtime, create_runtime
from tubeforge.domain.contracts import ContentPackage, ContentRequest, SourceReference, VoiceRequest, video_plan_from_package
from tubeforge.core.errors import ProviderValidationError, RetryableProviderError
from tubeforge.domain.states import ApprovalGate, ApprovalStatus, JobState
from tubeforge.scheduling.service import next_run, schedule_destination_options
from tubeforge.providers.content.prompts import validate_video_package
from tubeforge.pipeline.manual_publish import ManualPublishService
from tubeforge.pipeline.music import NO_MUSIC_NAME, RESERVED_MUSIC_NAMES, SYNTHESIZED_MUSIC_NAME
from tubeforge.pipeline.scene_revisions import StaleSceneRevision, create_scene_revision
from tubeforge.pipeline.diagnostics import summarize_stage_events
from tubeforge.pipeline.usage_report import summarize_ai_usage
from tubeforge.pipeline.delivery_queue import DeliveryQueue
from tubeforge.pipeline.publishing_assets import PublishingAssetRegistry, READY_STATES
from tubeforge.db.repositories import PAUSABLE_STATES, AccountGroup, AccountGroupRepository, SocialAccount
from tubeforge.db.models import DeliveryAttemptRecord, PublishingAssetRecord, SocialAccountRecord
from tubeforge.publishing_worker.presence import PublisherWorkerPresence
from tubeforge.security.google_oauth import GoogleAccountOAuth
from tubeforge.api.instagram_connect import register_instagram_connection
from tubeforge.security.instagram_oauth import InstagramAccountOAuth
from tubeforge.security.oauth_state import OAuthStateStore


class ApprovalRequest(BaseModel):
    """An explicit, audit-friendly human decision from the private dashboard."""

    model_config = ConfigDict(extra="forbid")

    status: ApprovalStatus
    actor: str = Field(min_length=1, max_length=200)
    reviewed_identity: str | None = Field(default=None, min_length=1, max_length=128)


class RetryApprovedValidationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_script_identity: str = Field(pattern=r"^[a-f0-9]{64}$")


class ScriptRevisionRequest(BaseModel):
    """Operator-authored narration changes for a script awaiting review."""

    model_config = ConfigDict(extra="forbid")
    narrations: tuple[str, ...] = Field(min_length=1, max_length=500)
    actor: str = Field(default="local-dashboard", min_length=1, max_length=200)


class SceneRevisionRequest(BaseModel):
    """One scene edit forked into a new manually reviewed job."""

    model_config = ConfigDict(extra="forbid")
    scene_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
    expected_content_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    narration: str | None = Field(default=None, min_length=1, max_length=12_000)
    visual_type: str | None = Field(default=None, min_length=1, max_length=100)
    visual_subject: str | None = Field(default=None, min_length=1, max_length=200)
    visual_purpose: str | None = Field(default=None, min_length=1, max_length=300)
    composition: str | None = Field(default=None, min_length=1, max_length=200)
    on_screen_text: str | None = Field(default=None, max_length=500)
    visual_elements: tuple[str, ...] | None = Field(default=None, max_length=4)
    actor: str = Field(default="local-dashboard", min_length=1, max_length=200)

class ScriptAIRevisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    instruction: str = Field(min_length=1, max_length=4000)
    expected_checksum: str = Field(pattern=r"^[a-f0-9]{64}$")


class ScriptRevisionPromptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    instruction: str = Field(min_length=1, max_length=4000)


_RETRY_AS_NEW_STATES = frozenset({JobState.FAILED_VALIDATION, JobState.FAILED_EXHAUSTED, JobState.FAILED_RETRYABLE, JobState.CANCELLED})


class RetryJobRequest(BaseModel):
    """Optional edited ContentRequest JSON; omitted means retry with the saved request."""
    model_config = ConfigDict(extra="forbid")
    request: dict[str, object] | None = None


class ScriptRoutingPolicyRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    mode: str = Field(pattern=r'^(claude_only|codex_only|automatic)$')
    preferred_model: str = Field(pattern=r'^(sonnet-medium|opus|gpt-sol)$')
    expected_revision: int = Field(ge=0)


class VideoBriefRequest(BaseModel):
    """User-facing shorthand expanded into the durable provider-neutral request."""
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=500)
    notes: tuple[str, ...] = Field(min_length=1, max_length=30)
    angle: str | None = Field(default=None, max_length=4_000)
    sources: tuple[SourceReference, ...] | None = Field(default=None, min_length=1, max_length=8)
    preset: str | None = Field(default=None, max_length=100)
    duration_seconds: int | None = Field(default=None, ge=30, le=7_200)
    captions_enabled: bool | None = None
    music_track: str | None = Field(default=None, max_length=200)
    audio_delivery: Literal["reel", "standard"] | None = None   # Kahani audio; unset follows Settings (reel by default)
    voice_source: Literal["local", "google"] | None = None      # Kahani narrator; unset follows Settings
    google_voice: str | None = Field(default=None, pattern=r"^[A-Za-z][A-Za-z0-9._-]{0,79}$")   # a Gemini voice for this video; unset uses the Settings voice
    visual_style: str | None = Field(default=None, max_length=100)
    visual_source: str = Field(default="generated", pattern=r"^(generated|stock)$")
    review_mode: str | None = Field(default=None, pattern=r"^(manual|auto)$")
    mcp_servers: tuple[str, ...] | None = None
    language: str = Field(default="en", pattern=r"^[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})?$")
    audience: str = Field(default="general", min_length=1, max_length=200)
    voice_id: str | None = Field(default=None, min_length=1, max_length=200)
    source_url: str | None = Field(default=None, max_length=2_000)
    channel_identity: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
    destination_account_ids: tuple[str, ...] = Field(default=(), max_length=20)
    description: str | None = Field(default=None, min_length=1, max_length=5000)
    # What the operator wants on the thumbnail (words, picture, mood). It reaches the writer as a note, so every way of
    # starting a video (Studio, markdown plan, reference) carries it the same way.
    thumbnail_guidance: str | None = Field(default=None, max_length=1_000)
    source_title: str | None = Field(default=None, max_length=500)
    source_excerpt: str | None = Field(default=None, max_length=24_000)
    show_source_credit: bool = False
    show_mascot: bool = False
    channel_watermark: str | None = Field(default=None, max_length=40)
    watermark_style: WatermarkStyle | None = None   # font, colour, weight, size, italics, strength, place (needs channel_watermark)
    # How a reference Short ends: replay into the hook (retention) or a comment-debate question.
    ending: str = Field(default="loop", pattern=r"^(loop|debate)$")
    # Video style: "classic" cards or "story" (a purpose-built picture per scene).
    video_style: str = Field(default="classic", pattern=r"^(classic|story)$")
    # Optional operator-written narration (see pipeline/script_fit.py); the writer keeps its wording.
    operator_script: str | None = Field(default=None, max_length=12_000)
    # Use operator_script word for word (either writer): it only plans the visuals, and the writing checks are skipped.
    exact_script: bool | None = None   # None: follow the Settings default
    script_routing_mode: str | None = Field(default=None, pattern=r"^(claude_only|codex_only|automatic)$")
    script_owner: str | None = Field(default=None, pattern=r"^(codex|claude)$")
    # Studio's single "script writer" choice. Omitted = the configured default (Sonnet, medium effort).
    script_model: str | None = Field(default=None, pattern=r"^(sonnet-medium|opus|gpt-sol)$")
    # Optional Studio style preset (config/style-presets.json). Absent keeps today's behaviour exactly.
    style_preset: str | None = Field(default=None, pattern=r"^[a-z0-9-]{1,60}$")


THUMBNAIL_NOTE_PREFIX = "Thumbnail direction from the operator (shape the thumbnail text options and the hook's promise around it): "


# id -> (script owner, Claude model choice). Sonnet is the default for testing.
SCRIPT_MODELS = {"sonnet-medium": ("claude", "sonnet-medium"), "opus": ("claude", "opus"), "gpt-sol": ("codex", None)}
DEFAULT_SCRIPT_MODEL = "sonnet-medium"


class SourceClipRequest(BaseModel):
    """URL intake for the worker-owned source clip path."""
    model_config = ConfigDict(extra="forbid")
    source_url: str = Field(min_length=8, max_length=2_000)
    title: str | None = Field(default=None, min_length=1, max_length=500)
    clip_count: int = Field(default=1, ge=1, le=12)
    max_duration_seconds: int = Field(default=60, ge=10, le=900)
    captions_enabled: bool = False
    start_seconds: int | None = Field(default=None, ge=0, le=172_800)
    length_minutes: int | None = Field(default=None, ge=1, le=2_880)
    guidance: str | None = Field(default=None, max_length=1_000)  # what to look for, in the operator's words


class TopicCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=500)
    notes: str = Field(default="", max_length=24_000)
    priority: int = Field(default=0, ge=-1000, le=1000)
    options: dict[str, object] = Field(default_factory=dict)
    account_id: str | None = Field(default=None, min_length=1, max_length=64)


class TopicBulkCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    titles: tuple[str, ...] = Field(min_length=1, max_length=200)
    priority: int = Field(default=0, ge=-1000, le=1000)
    account_id: str | None = Field(default=None, min_length=1, max_length=64)


class ScheduleCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200)
    cron: str = Field(min_length=1, max_length=120)
    timezone: str = Field(default="UTC", min_length=1, max_length=100)
    options: dict[str, object] = Field(default_factory=dict)
    account_id: str | None = Field(default=None, min_length=1, max_length=64)


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=1024)


class SocialAccountCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    platform: str = Field(pattern=r"^(youtube|instagram|facebook|snapchat|x)$")
    display_name: str = Field(min_length=1, max_length=200)
    category: str = Field(default="general", min_length=1, max_length=100)
    default_description: str = Field(default="", max_length=5000)
    auth_type: str = Field(default="oauth", pattern=r"^(oauth|manual_handoff)$")


class AccountGroupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200)
    category: str = Field(default="general", min_length=1, max_length=100)
    default_description: str = Field(default="", max_length=5000)


class AccountConnectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    platform: str = Field(pattern=r"^(youtube|instagram|facebook|snapchat|x)$")


class SocialAccountProfileRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: str = Field(min_length=1, max_length=200)
    category: str = Field(min_length=1, max_length=100)
    default_description: str = Field(default="", max_length=5000)


class OAuthStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    account_id: str | None = Field(default=None, max_length=64)


class OAuthConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state: str = Field(min_length=1, max_length=200)


class ThumbnailRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str | None = Field(default=None, max_length=48)
    frame_time: float | None = Field(default=None, ge=0, le=7200)
    logo: str | None = Field(default=None, max_length=40)
    notes: str | None = Field(default=None, max_length=1000)


class ManualPublishDraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_id: str = Field(min_length=1, max_length=64)
    destinations: dict[str, dict[str, object]] = Field(min_length=1, max_length=20)


class ManualPublishSubmitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reviewed_identity: str = Field(pattern=r"^[0-9a-f]{64}$")


class DeliveryActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: str = Field(pattern=r"^(inspect|resume|retry_after_reconnect)$")

def _watermark(value: str | None) -> str | None:
    """Optional small channel name: trimmed, single line, no markup; empty means none."""
    text = " ".join((value or "").split())
    if not text:
        return None
    if len(text) > 40 or any(ord(c) < 32 or c in "<>" for c in text):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="channel name must be at most 40 characters without angle brackets")
    return text


def _with_page_text(source: SourceReference) -> SourceReference:
    """Fill a blank title/excerpt from the source page itself (HTTPS, public hosts, no redirects)."""
    from urllib.parse import urlparse
    from tubeforge.core.errors import ProviderValidationError, RetryableProviderError
    from tubeforge.pipeline.sources import SourceIngestor
    host = (urlparse(str(source.url)).hostname or "").casefold()
    title = (source.title or "").strip() or host
    excerpt = (source.excerpt or "").strip()
    if not excerpt and host and host != "local.invalid":
        try:
            excerpt = SourceIngestor(frozenset({host})).ingest(source.model_copy(update={"title": title})).excerpt
        except (ProviderValidationError, RetryableProviderError, ValueError) as error:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"could not read the source page {source.url} ({error}); paste the passage into its excerpt field instead") from error
    return source.model_copy(update={"title": title, "excerpt": excerpt})


def _reject_retired_format(request: ContentRequest, settings: Settings) -> None:
    if request.prompt_version == "m6-content-long-v1":
        raise HTTPException(status_code=422, detail="Long-form scripts use the dedicated preparation/review workflow; long-form rendering is not enabled.")
    if request.production_mode != "source_clip" and request.prompt_version in settings.pipeline.video_generation.retired_prompt_versions:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"the {request.prompt_version} video format is retired; use a current preset")


def _fit_prompt(request: ContentRequest, settings: Settings) -> ContentRequest:
    """Measure the assembled writer prompt now: shorten long source excerpts to fit, or refuse with the numbers."""
    from tubeforge.core import runtime_settings as runtime_values
    from tubeforge.pipeline.prompt_budget import PromptTooLarge, fit_request
    store = runtime_values.shared()
    configured = settings.pipeline.claude.max_prompt_chars if request.script_owner == "claude" else settings.pipeline.codex.max_prompt_chars
    try:
        fitted, report = fit_request(
            request, max_chars=runtime_values.effective_max_prompt_chars(request.script_owner, configured),
            min_per_source=store.value("prompt.min_chars_per_source", 1_500), margin=store.value("prompt.margin_chars", 2_500),
            auto_trim=store.value("prompt.auto_trim_sources", True))
    except PromptTooLarge as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from error
    except ValueError:  # a template this check does not know: leave it to the writer's own validation
        return request
    if report.changed:
        import logging
        logging.getLogger("tubeforge.prompt_budget").info(report.summary())
    return fitted


def _video_request(value: VideoBriefRequest, settings: Settings, *, available_music: set[str] | None = None) -> ContentRequest:
    generation = settings.pipeline.video_generation
    name = value.preset or generation.default_preset
    try:
        preset = generation.presets[name]
    except KeyError as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"unknown video preset: {name}") from error
    duration = value.duration_seconds or preset.duration_seconds
    from tubeforge.core import runtime_settings as runtime_values
    operator_script = (value.operator_script or "").strip() or None
    exact_script = bool(operator_script) and (value.exact_script if value.exact_script is not None else runtime_values.shared().value("script.exact_by_default", False))
    fit_notes: tuple[str, ...] = ()
    if exact_script:   # the wording is final, so the scenes and the video length adapt to it instead of the script failing
        from tubeforge.pipeline.exact_fit import fit_exact_script
        fitted = fit_exact_script(operator_script, duration)
        operator_script, fit_notes = fitted.text, fitted.notes
        duration = min(max(fitted.length_s, preset.minimum_duration_seconds), preset.maximum_duration_seconds)
    if not preset.minimum_duration_seconds <= duration <= preset.maximum_duration_seconds:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"{name} duration must be between {preset.minimum_duration_seconds} and {preset.maximum_duration_seconds} seconds")
    music = value.music_track if value.music_track is not None else preset.music_track
    catalog = available_music if available_music is not None else {track.name for track in generation.music_catalog}
    if music is not None and music not in catalog and music not in RESERVED_MUSIC_NAMES:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"unknown approved music track: {music}")
    mcp = value.mcp_servers if value.mcp_servers is not None else preset.mcp_servers
    # The Codex CLI remains the authority for actual configured MCP servers;
    # reject only malformed selections here and preserve the selection durably.
    if len(set(mcp)) != len(mcp) or any(not server.strip() for server in mcp):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="mcp_servers must be unique and nonblank")
    notes = tuple(note.strip() for note in value.notes if note.strip())
    if value.thumbnail_guidance and value.thumbnail_guidance.strip() and notes:
        notes = (*notes, THUMBNAIL_NOTE_PREFIX + " ".join(value.thumbnail_guidance.split()))
    if not notes:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="at least one nonblank note is required")
    if value.visual_source == "stock" and settings.pipeline.media.provider not in {"wikimedia", "hybrid"}:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="rights-safe stock is not enabled in this TubeForge configuration")
    if value.visual_source == "generated" and settings.pipeline.media.provider == "wikimedia":
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="local generated scene art is not enabled in this TubeForge configuration")
    if value.sources is not None:
        if value.source_url or value.source_title or value.source_excerpt:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="use either the multi-source packet or the single source fields, not both")
        source_ids = [source.source_id for source in value.sources]
        if len(set(source_ids)) != len(source_ids):
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="approved source packet must have unique source IDs")
        sources = [_with_page_text(source) for source in value.sources]
        if any(not source.title.strip() or not source.excerpt or not source.excerpt.strip() for source in sources):
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="each approved source needs a title and exact excerpt")
    else:
        sources = [SourceReference(source_id="operator-notes", url="https://local.invalid/operator-notes", title=("Brief notes (unverified)" if settings.pipeline.sources.research_enabled else "Operator-approved source notes"), excerpt="\n".join(notes))]
        if value.source_url:
            from urllib.parse import urlparse
            try:
                sources.append(_with_page_text(SourceReference(source_id="approved-source-1", url=value.source_url, title=(value.source_title or "").strip() or (urlparse(value.source_url).hostname or value.source_url), excerpt=(value.source_excerpt or "").strip())))
            except ValueError as error:
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="source URL must be an absolute HTTP(S) URL") from error
        elif value.source_title or value.source_excerpt:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="source title and excerpt require a source URL")
    from tubeforge.providers.content.youtube_skills import channel_voice_character_for, voice_for
    choice = value.script_model or ("gpt-sol" if value.script_owner == "codex" else DEFAULT_SCRIPT_MODEL)
    if value.script_routing_mode == "codex_only":
        choice = "gpt-sol"
    elif value.script_routing_mode == "claude_only" and choice == "gpt-sol":
        choice = DEFAULT_SCRIPT_MODEL
    if value.script_routing_mode in {"claude_only", "automatic"} and not settings.pipeline.claude.enabled:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="This routing mode requires the Claude runner to be enabled")
    if choice != "gpt-sol" and not settings.pipeline.claude.enabled:
        if value.script_model is None and value.script_owner is None:
            choice = "gpt-sol"  # Claude not configured: fall back to the Codex default
        else:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Claude script writers are not enabled in this TubeForge configuration")
    if value.watermark_style is not None and not _watermark(value.channel_watermark):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="type the watermark text, or press 'Use channel name', before choosing its look")
    owner, claude_model = SCRIPT_MODELS[choice]
    style_visual = None
    if value.style_preset:
        from tubeforge.domain.style_presets import get_preset
        try:
            style = get_preset(value.style_preset)
        except KeyError as error:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from error
        if style.pipeline == "illustrated":
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                                detail="Illustrated Cuts videos are made from Batch plans for now. Choose it there.")
        style_visual = style.visual_style
    channel, profile = voice_for(settings.pipeline.codex, value.channel_identity)
    voice_id, voice_speed_scale = channel_voice_character_for(settings.pipeline.codex, value.channel_identity, value.voice_id)
    request = ContentRequest(
        script_owner=owner, script_model=claude_model, script_routing_mode=value.script_routing_mode, ending=value.ending, video_style=value.video_style,
        operator_script=operator_script,
        exact_script=exact_script, script_fit_notes=fit_notes,
        show_source_credit=value.show_source_credit, show_mascot=value.show_mascot, channel_watermark=_watermark(value.channel_watermark), watermark_style=value.watermark_style,
        channel_identity=channel, channel_voice_profile=profile,
        topic=value.title, angle=value.angle.strip() if value.angle and value.angle.strip() else "\n".join(notes), target_duration_seconds=duration,
        language=value.language, audience=value.audience, prompt_version=preset.prompt_version or settings.pipeline.codex.prompt_template_version,
        sources=tuple(sources),
        notes=notes, review_mode=value.review_mode or preset.review_mode,
        captions_enabled=preset.captions_enabled if value.captions_enabled is None else value.captions_enabled,
        music_track=music, audio_delivery=value.audio_delivery, voice_source=value.voice_source, google_voice=value.google_voice, visual_style=value.visual_style or style_visual or preset.visual_style, visual_source=value.visual_source, mcp_servers=tuple(mcp), voice_id=voice_id, voice_speed_scale=voice_speed_scale,
        preset_name=name, aspect_ratio=preset.aspect_ratio,
    )
    return _fit_prompt(request, settings)


def _source_clip_request(value: SourceClipRequest) -> ContentRequest:
    from tubeforge.clipping.source import validate_source_url

    source_url = validate_source_url(value.source_url)
    title = value.title or "Source video highlights"
    return ContentRequest(
        topic=title, angle="Find self-contained, high-energy moments in the source video.",
        # A source can be shorter than the normal generated-video floor.  The
        # requested maximum controls source acquisition/rendering; the shared
        # ContentRequest duration remains a valid planning hint for the durable
        # job contract.
        target_duration_seconds=max(30, value.max_duration_seconds), language="en", audience="general",
        prompt_version="source-clip-v1", sources=(SourceReference(source_id="source-video", url=source_url, title=title),),
        review_mode="auto", captions_enabled=value.captions_enabled, production_mode="source_clip", source_url=source_url,
        clip_count=value.clip_count, notes=((value.guidance.strip(),) if value.guidance and value.guidance.strip() else ()),
        source_start_seconds=value.start_seconds, source_length_seconds=value.length_minutes * 60 if value.length_minutes else None,
    )


IST = ZoneInfo("Asia/Kolkata")


def _saved_json(runtime: object, job_id: str, name: str) -> dict[str, object] | None:
    """A saved content-stage JSON artifact, or None when it was never written or cannot be read."""
    record = runtime.artifacts.get(job_id, JobState.CONTENT_GENERATING, name)
    if record is None:
        return None
    try:
        value = json.loads(Path(record.path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _as_ist(value: datetime) -> datetime:
    """Present UTC-persisted timestamps to Studio operators in IST."""
    return (value.replace(tzinfo=UTC) if value.tzinfo is None else value).astimezone(IST)


def _clip_titles(job: object, runtime: object) -> dict[str, object]:
    """For source-video clip jobs: the source video's real title and each clip's hook title, for the Generations list."""
    if getattr(job.request, "prompt_version", "") != "source-clip-v1":
        return {}
    found: dict[str, object] = {}

    def load(name: str) -> dict | None:
        for artifact in runtime.artifacts.list_for_job(job.id):
            if artifact.name == name:
                try:
                    return json.loads(Path(artifact.path).read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    return None
        return None

    source = load("source_metadata")
    if source and str(source.get("title") or "").strip():
        found["display_title"] = str(source["title"]).strip()[:200]
    manifest = load("clip_manifest")
    if manifest:
        titles = [str((clip.get("candidate") or {}).get("hook_title") or "").strip() for clip in manifest.get("clips", []) if isinstance(clip, dict)]
        found["clip_titles"] = [title[:140] for title in titles if title]
    return found


def _job_payload(job: object) -> dict[str, object]:
    return {
        "id": job.id,
        "reference_only": job.reference_only,
        "state": job.state,
        "failure_message": job.failure_message,
        "blocked_reason": "insufficient_sources" if (job.failure_message or "").startswith("insufficient_sources:") else None,
        "attempt_count": job.attempt_count,
        "next_retry_at": _as_ist(job.next_retry_at) if job.next_retry_at is not None else None,
        "created_at": _as_ist(job.created_at),
    }


def _artifact_file_matches(artifact: object) -> bool:
    try:
        digest = hashlib.sha256()
        with Path(artifact.path).open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest() == artifact.checksum_sha256
    except OSError:
        return False


def _can_retry_approved_asset_validation(runtime: Runtime, job: object) -> tuple[bool, str | None]:
    refresh = job.state is JobState.PREVIEW_READY
    retry = job.state is JobState.FAILED_VALIDATION and job.resume_state in {JobState.ASSET_ACQUISITION, JobState.PREVIEW_RENDERING}
    if not (refresh or retry) or job.claim_owner is not None:
        return False, None
    if refresh and runtime.approvals.approved(job.id, ApprovalGate.PREVIEW) is not None:
        return False, None
    if not refresh and job.resume_state is JobState.PREVIEW_RENDERING and runtime.artifacts.get(job.id, JobState.PREVIEW_RENDERING, "preview") is not None:
        return False, None
    package = runtime.artifacts.get(job.id, JobState.CONTENT_GENERATING, "content_package")
    packet = runtime.artifacts.get(job.id, JobState.CONTENT_GENERATING, "source_packet")
    if package is None or packet is None or not _artifact_file_matches(package) or not _artifact_file_matches(packet):
        return False, None
    if runtime.approvals.approved(job.id, ApprovalGate.SCRIPT, reviewed_identity=package.checksum_sha256) is None:
        return False, None
    try:
        from tubeforge.pipeline.scene_contracts import compile_scene_contract

        compile_scene_contract(
            Path(package.path).read_bytes(),
            Path(packet.path).read_bytes(),
            accepted_script_identity=package.checksum_sha256,
        )
    except (OSError, ValueError, ValidationError):
        return False, None
    return True, package.checksum_sha256


DASHBOARD_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>TubeForge Studio</title></head>
<body>__SPA_SHELL_OPEN__<main class="shell"><div class="studio-grid"><section class="panel"><h2>New generation</h2><p class="sub">Give a title and the key points. You stay in control of review.</p><form id="createForm"><label>Title<input name="title" maxlength="500" required placeholder="e.g. Bare minimum for software engineers"></label><label>Notes<textarea name="notes" required placeholder="One point per line"></textarea></label><label>Target duration (seconds)<input name="duration_seconds" type="number" value="60" min="30" max="7200" required></label><label>Review mode<select name="review_mode"><option value="manual">Manual review</option><option value="auto">Automatic render</option></select></label><label>Audio style (Kahani Shorts)<select name="audio_delivery"><option value="">My default (reel + effects)</option><option value="reel">Reel: drone, effects, closing boom</option><option value="standard">Standard: no sound effects</option></select></label><label>Voice source (Kahani Shorts)<select name="voice_source"><option value="">My default (Settings)</option><option value="local">Local voice (free)</option><option value="google">Google voice (paid, needs the key)</option></select></label><label>Google voice<select name="google_voice" disabled><option value="">Settings voice</option>__GOOGLE_VOICE_OPTIONS__</select></label><script>document.querySelector('[name=voice_source]').addEventListener('change',function(e){document.querySelector('[name=google_voice]').disabled=e.target.value!=='google'})</script><label class="checkbox"><input name="captions_enabled" type="checkbox" checked> Include captions</label><button type="submit">Create video</button><div class="notice" id="notice" role="status"></div></form></section><section><div class="toolbar"><div><h2>Generations</h2><div class="sub">Updates in place every 30 seconds</div></div><input id="jobSearch" type="search" aria-label="Search generations" placeholder="Search generations"><select id="filter" aria-label="Filter generations"><option value="all">All generations</option><option value="active">In progress</option><option value="needs_review">Needs review</option><option value="failed">Failed</option><option value="complete">Video ready</option></select><button type="button" class="secondary" id="refreshJobs">Refresh</button></div><div id="jobs" class="jobs"><div class="loading">Loading generations…</div></div><button id="loadMoreJobs" type="button" class="secondary" hidden>Load more</button><div id="jobsPageStatus" role="status"></div></section></div></main>__SPA_SHELL_CLOSE__<dialog id="videoDialog" aria-labelledby="videoTitle"><div class="modal-head"><h2 id="videoTitle">Video</h2><button class="close" type="button" data-close="videoDialog" aria-label="Close video">×</button></div><div class="modal-body"><video id="player" class="video" controls preload="metadata" playsinline></video><p id="videoPath" class="sub" style="user-select:all;word-break:break-all;margin:.6rem 0 0"></p></div></dialog><dialog id="activityDialog" aria-labelledby="activityTitle"><div class="modal-head"><h2 id="activityTitle">Activity</h2><button class="close" type="button" data-close="activityDialog" aria-label="Close activity">×</button></div><div class="modal-body"><div id="timeline" class="timeline"><div class="loading">Loading activity…</div></div></div></dialog><script>
const jobsRoot=document.querySelector('#jobs'),filter=document.querySelector('#filter'),notice=document.querySelector('#notice'),cards=new Map();let jobLimit=50,jobRefreshSeq=0;const esc=v=>String(v??'');const ready=s=>['preview_ready','final_ready','publication_approval_required','publication_ready','published'].includes(s),failed=s=>['failed_validation','failed_exhausted'].includes(s);const needs=s=>['script_approval_required','preview_ready','publication_approval_required'].includes(s);function matches(j){return filter.value==='all'||filter.value==='active'&&(!ready(j.state)&&!failed(j.state)&&!needs(j.state))||filter.value==='needs_review'&&needs(j.state)||filter.value==='failed'&&failed(j.state)||filter.value==='complete'&&j.artifacts.includes('final')}function badgeClass(j){return j.state==='failed_retryable'?'pending':failed(j.state)?'failed':j.artifacts.includes('final')?'ready':''}function button(label,cls,fn){let b=document.createElement('button');b.type='button';b.className='small '+(cls||'secondary');b.textContent=label;b.onclick=fn;return b}function renderCard(card,j){card.replaceChildren();card.className='job';let head=document.createElement('div');head.className='jobhead';let name=document.createElement('div');name.className='title';name.textContent=j.display_title||j.topic;let badge=document.createElement('span');badge.className='badge '+badgeClass(j);badge.textContent=j.reference_only?'Reference':j.paused?'Paused':j.pausing?'Pausing…':j.blocked_reason==='insufficient_sources'?'Blocked: insufficient sources':j.state==='failed_retryable'?(j.next_retry_at?'Retry scheduled':'Retry pending'):j.state.replaceAll('_',' ');head.append(name,badge);card.append(head);if(j.clip_titles&&j.clip_titles.length){let clips=document.createElement('ol');clips.className='clip-titles';clips.style.color='var(--tf-muted)';clips.style.fontSize='13px';clips.setAttribute('aria-label','Clip titles');clips.style.margin='4px 0 0';clips.style.paddingLeft='20px';j.clip_titles.forEach(t=>{let li=document.createElement('li');li.textContent=t;clips.append(li)});card.append(clips)}if(j.failure_message){let msg=document.createElement('div');msg.className='failure'+(j.state==='failed_retryable'?' pending':'');msg.textContent=j.failure_message;card.append(msg)}let meta=document.createElement('div');meta.className='muted';meta.textContent=`${j.artifacts.length} saved artifacts · ${j.event_count} activity events`;if(j.state==='failed_retryable'&&j.next_retry_at)meta.textContent+=` · Next attempt ${new Date(j.next_retry_at).toLocaleString()} (attempt ${j.attempt_count})`;card.append(meta);let actions=document.createElement('div');actions.className='actions';if(j.artifacts.includes('preview'))actions.append(button('Preview','secondary',()=>openVideo(j,'preview','Preview')));if(j.artifacts.includes('final'))actions.append(button('Watch final','',()=>openVideo(j,'final','Final video')));for(const clip of j.artifacts.filter(name=>name.startsWith('clip_')))actions.append(button(clip.replace('_',' '),'secondary',()=>openVideo(j,clip,clip.replace('_',' '))));const fileLink=(label,name,view)=>{const a=document.createElement('a');a.className='small secondary button';a.textContent=label;a.href='/api/jobs/'+encodeURIComponent(j.id)+'/artifacts/'+encodeURIComponent(name)+(view?'':'?download=1');if(view){a.target='_blank';a.rel='noopener'}return a};const videoName=j.artifacts.includes('final')?'final':j.artifacts.includes('preview')?'preview':null;if(videoName)actions.append(fileLink('Download video',videoName,false));for(const clip of j.artifacts.filter(name=>name.startsWith('clip_')))actions.append(fileLink('Download '+clip.replace('_',' '),clip,false));if(j.artifacts.includes('thumbnail')){actions.append(fileLink('View thumbnail','thumbnail',true));actions.append(fileLink('Download thumbnail','thumbnail',false))}if(j.artifacts.includes('final')||j.artifacts.includes('description')||j.artifacts.includes('tags')||j.artifacts.includes('website_article')||j.artifacts.includes('website_bundle'))actions.append(button('Description & files','secondary',()=>openDetails(j)));actions.append(button('Activity','secondary',()=>openActivity(j)));if(!j.reference_only&&j.state==='script_approval_required')actions.append(button('Approve script','',()=>approve(j.id,'script')));if(!j.reference_only&&j.state==='preview_ready')actions.append(button('Approve preview','',()=>approve(j.id,'preview')));if(j.can_retry_validation)actions.append(button('Retry approved media stages','secondary',()=>retryValidation(j)));if(j.can_pause)actions.append(button('Pause','secondary',()=>pauseJob(j)));if(j.can_resume)actions.append(button('Resume','',()=>resumeJob(j)));if(j.deletable)actions.append(button('Delete','danger',()=>removeJob(j.id)));else if(j.can_pause||j.pausing)actions.append(button('Stop & delete','danger',()=>stopAndDelete(j)));card.append(actions)}async function refresh(){const seq=++jobRefreshSeq;try{const search=document.querySelector('#jobSearch').value.trim(), dataPages=[];let r;for(let offset=0;offset<jobLimit+1;offset+=50){const q=new URLSearchParams({limit:String(Math.min(50,jobLimit+1-offset)),offset:String(offset),search});r=await fetch('/api/jobs?'+q);if(r.status===401){location.assign('/login');return}if(!r.ok)throw Error('Could not load generations (HTTP '+r.status+')');const page=await r.json();dataPages.push(...page);if(page.length<Math.min(50,jobLimit+1-offset))break;}if(seq!==jobRefreshSeq)return;let data=dataPages;document.querySelector('#jobsPageStatus').textContent='';document.querySelector('#loadMoreJobs').hidden=data.length<=jobLimit;data=data.slice(0,jobLimit);let visible=data.filter(matches),seen=new Set;for(const job of visible){let card=cards.get(job.id);if(!card){card=document.createElement('article');cards.set(job.id,card);jobsRoot.append(card)}renderCard(card,job);seen.add(job.id)}for(const [id,card]of cards)if(!seen.has(id)){card.remove();cards.delete(id)}if(!visible.length)jobsRoot.innerHTML='<div class="empty">No matching generations yet.</div>';else{jobsRoot.querySelector('.empty')?.remove();jobsRoot.querySelector('.loading')?.remove()}document.querySelector('#connection').textContent='Dashboard connected'}catch(e){if(seq!==jobRefreshSeq)return;document.querySelector('#jobsPageStatus').textContent='Could not load generations. Try Refresh.';if(!cards.size)jobsRoot.textContent='Could not load generations. Try Refresh.';document.querySelector('#connection').textContent='Reconnecting…'}}async function openVideo(job,name,label){let dialog=document.querySelector('#videoDialog'),player=document.querySelector('#player'),where=document.querySelector('#videoPath')||document.createElement('p');where.textContent='';fetch(`/api/jobs/${job.id}/artifacts/${name}/location`).then(r=>r.ok?r.json():null).then(info=>{if(!info)return;where.textContent='';const path=document.createElement('code');path.textContent=info.host_path;const cmd=document.createElement('code');cmd.textContent=info.scp;where.append('Full path on the server: ',path,document.createElement('br'),'Download in full quality: ',cmd)}).catch(()=>{});document.querySelector('#videoTitle').textContent=`${label}: ${job.topic}`;player.pause();player.removeAttribute('src');player.load();player.src=`/api/jobs/${job.id}/artifacts/${name}`;player.autoplay=false;dialog.showModal()}async function openActivity(job){const dialog=document.querySelector('#activityDialog'),root=document.querySelector('#timeline');const el=(tag,cls,text)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(text!=null)n.textContent=text;return n};const dur=ms=>ms<1000?Math.round(ms)+' ms':ms<60000?(ms/1000).toFixed(1)+' s':Math.floor(ms/60000)+' min '+Math.round(ms%60000/1000)+' s',mem=b=>b==null?'n/a':b>=1073741824?(b/1073741824).toFixed(2)+' GiB':Math.round(b/1048576)+' MiB',num=n=>Number(n||0).toLocaleString(),compact=n=>n>=1e6?(n/1e6).toFixed(2)+'M':n>=1e4?(n/1e3).toFixed(1)+'k':num(n),usd=v=>v==null?'n/a':'$'+Number(v).toFixed(v<1?3:2);document.querySelector('#activityTitle').textContent='Activity: '+job.topic;root.replaceChildren(el('div','loading','Loading activity…'));dialog.showModal();let events=[],report=null,failed=false;try{const [er,dr]=await Promise.all([fetch('/api/jobs/'+job.id+'/events'),fetch('/api/jobs/'+job.id+'/diagnostics')]);if(er.ok)events=await er.json();else failed=true;if(dr.ok)report=await dr.json()}catch(_){failed=true}root.replaceChildren();const page=el('div','act');root.append(page);if(failed&&!events.length){page.append(el('div','error','Activity could not be loaded. Close this dialog and try again.'));return}
const top=el('div','act-top');top.append(el('span','sub',job.state.replaceAll('_',' ')+' · '+events.length+' events'));if(report){const a=el('a','act-link','Download diagnostics JSONL');a.href='/api/jobs/'+job.id+'/diagnostics.jsonl';top.append(a)}page.append(top);
if(report){const stages=Object.entries(report.stage_metrics),totalMs=stages.reduce((n,[,v])=>n+v.elapsed_ms,0),peaks=stages.map(([,v])=>v.cgroup_peak_bytes).filter(v=>v!=null),ai=report.ai_usage,total=ai&&ai.total,card=(label,value,sub)=>{const c=el('div','act-card');c.append(el('div','act-label',label),el('b',null,value),el('span',null,sub));return c};const cards=el('div','act-cards');cards.append(card('Pipeline time',stages.length?dur(totalMs):'n/a',stages.length+' measured stages'+(report.worker_retry_count?' · '+report.worker_retry_count+' retries':'')),card('Memory peak',peaks.length?mem(Math.max(...peaks)):'n/a','container lifetime, not per job'),card('AI tokens',total?compact(total.total_tokens):'n/a',total?total.calls+' calls · '+(ai.model||'model n/a'):'no script call recorded'),card('AI cost',total?usd(total.cost_usd):'n/a',total&&total.cost_usd!=null?'script'+(total.web_searches?' + research':''):'not reported by provider'));page.append(cards);
if(report.failure_reason){const f=el('div','act-panel act-fail');f.append(el('h3',null,'Failure'),el('div',null,report.failure_reason));page.append(f)}
const aiPanel=el('section','act-panel');aiPanel.append(el('h3',null,'AI usage (script and research)'));if(!ai){aiPanel.append(el('div','sub','No AI usage recorded for this job yet: the script has not been generated, or it was generated before usage was saved.'))}else{const wrap=el('div','act-scroll'),table=el('table','act-table'),head=el('tr');for(const h of ['Step','Calls','Fresh input','Cache write','Cache read','Output','Total','Cost'])head.append(el('th',null,h));table.append(head);const biggest=Math.max(1,...ai.steps.map(s=>s.total_tokens));const row=(s,isTotal)=>{const tr=el('tr',isTotal?'act-total':null),first=el('td');first.append(el('span',null,isTotal?'All steps':s.stage.replaceAll('_',' ')+(s.web_searches?' ('+s.web_searches+' searches)':'')));if(!isTotal){const bar=el('div','act-bar');const fill=el('i');fill.style.width=Math.max(2,Math.round(100*s.total_tokens/biggest))+'%';bar.append(fill);first.append(bar)}tr.append(first);for(const v of [s.calls,num(s.input_tokens),num(s.cache_write_tokens),num(s.cache_read_tokens),num(s.output_tokens),num(s.total_tokens),s.cost_usd==null?'n/a':usd(s.cost_usd)])tr.append(el('td',null,String(v)));return tr};for(const s of ai.steps)table.append(row(s,false));if(ai.steps.length>1)table.append(row(ai.total,true));wrap.append(table);aiPanel.append(wrap);const bits=[ai.provider,ai.model,ai.effort?'effort '+ai.effort:null,ai.script_seconds!=null?'script call time '+dur(ai.script_seconds*1000):null].filter(Boolean).join(' · ');aiPanel.append(el('div','sub act-note',bits+'. '+ai.note+(ai.per_call_detail?'':' This job saved one script-level total; the per-call split is recorded for newer jobs.')))}page.append(aiPanel);
const stagePanel=el('section','act-panel');stagePanel.append(el('h3',null,'Pipeline stages'));if(!stages.length)stagePanel.append(el('div','sub','No measured stages yet.'));const longest=Math.max(1,...stages.map(([,v])=>v.elapsed_ms));for(const [name,v] of stages){const r=el('div','stage-row'+(v.last_outcome&&v.last_outcome!=='succeeded'?' bad':''));const bar=el('div','act-bar big'),fill=el('i');fill.style.width=Math.max(1.5,100*v.elapsed_ms/longest)+'%';bar.append(fill);r.append(el('span','stage-name',name.replaceAll('_',' ')+(v.executions>1?' ×'+v.executions:'')),bar,el('span','stage-time',dur(v.elapsed_ms)),el('span','stage-mem',mem(v.cgroup_peak_bytes)));stagePanel.append(r)}if(stages.length)stagePanel.append(el('div','sub act-note',report.memory_note));page.append(stagePanel)}else page.append(el('div','sub','Diagnostics are unavailable; the event log below is still complete.'));
const logPanel=el('details','act-panel act-log');if(!report||report.failure_reason)logPanel.open=true;const sum=el('summary',null,'Event log ('+events.length+')');logPanel.append(sum);if(!events.length)logPanel.append(el('div','sub','No activity was recorded before the dashboard timeline was enabled.'));else{const kind=t=>/error|fail|cancel/.test(t)?'bad':/retry|released/.test(t)?'warn':/^stage_|state_transition/.test(t)?'info':'';const chips=el('div','act-chips'),list=el('div','ev-list');let mode='all';const apply=()=>{for(const r of list.children){const k=r.dataset.kind,show=mode==='all'||mode==='problems'&&(k==='bad'||k==='warn')||mode==='stages'&&k==='info';r.hidden=!show}};for(const [id,label] of [['all','All'],['problems','Problems'],['stages','Stages']]){const b=el('button','chip'+(id==='all'?' on':''),label);b.type='button';b.onclick=()=>{mode=id;for(const c of chips.children)c.classList.toggle('on',c===b);apply()};chips.append(b)}logPanel.append(chips,list);for(const event of events){const row=el('div','ev-row'),k=kind(event.event_type),when=new Date(event.created_at);row.dataset.kind=k;const t=el('span','ev-time',when.toLocaleTimeString());t.title=when.toLocaleString();const type=el('span','ev-type '+k,event.event_type.replaceAll('_',' '));const detail=el('span','ev-detail');for(const [key,value] of Object.entries(event.details||{})){const part=el('span','ev-kv');part.append(el('em',null,key.replaceAll('_',' ')),document.createTextNode(' '+(typeof value==='string'?value:JSON.stringify(value))));detail.append(part)}row.append(t,type,detail);list.append(row)}}page.append(logPanel)}async function retryValidation(job){if(!window.confirm('Retry local media stages from the saved, approved script and source packet? This resumes local media work; it will not regenerate narration.'))return;notice.textContent='Requesting checkpoint recovery…';const response=await fetch(`/api/jobs/${job.id}/retry-validation`,{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({expected_script_identity:job.retry_script_identity})});if(!response.ok){notice.textContent='Recovery was not queued: '+await response.text();await refresh();return}notice.textContent='Approved checkpoint queued at asset acquisition.';await refresh()}async function approve(id,gate){let r=await fetch(`/api/jobs/${id}/approvals/${gate}`,{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({status:'approved',actor:'local-dashboard',reviewed_identity:gate==='script'?(window.__reviewedScripts||{})[id]:undefined})});if(!r.ok)alert(await r.text());refresh()}async function pauseJob(j){notice.textContent='Pausing…';let r=await fetch(`/api/jobs/${j.id}/pause`,{method:'POST'});notice.textContent=r.ok?((await r.json()).status==='pausing'?'Pause requested: the job stops at its next checkpoint, so a running step may finish first.':'Paused.'):'Could not pause: '+await r.text();refresh()}async function resumeJob(j){let r=await fetch(`/api/jobs/${j.id}/resume`,{method:'POST'});notice.textContent=r.ok?'Resumed: the stage it stopped in restarts from its saved checkpoints.':'Could not resume: '+await r.text();refresh()}async function stopAndDelete(j){if(!confirm('Stop this generation at its next checkpoint and then delete it and its local files? A running step may take a while to finish. Keep this page open until it is gone.'))return;notice.textContent='Stopping before delete…';let p=await fetch(`/api/jobs/${j.id}/pause`,{method:'POST'});if(!p.ok&&p.status!==409){notice.textContent='Could not stop: '+await p.text();return}for(let i=0;i<150;i++){let s=await fetch(`/api/jobs/${j.id}`);if(s.status===404){notice.textContent='Deleted.';refresh();return}if(s.ok&&(await s.json()).state==='cancelled'){let d=await fetch(`/api/jobs/${j.id}`,{method:'DELETE'});notice.textContent=d.ok?'Stopped and deleted.':'Stopped, but could not delete: '+await d.text();refresh();return}await new Promise(res=>setTimeout(res,2000))}notice.textContent='Still stopping; delete it from the list once it shows Paused.';refresh()}async function removeJob(id){if(confirm('Delete this local generation and its saved files?')){let r=await fetch(`/api/jobs/${id}`,{method:'DELETE'});if(!r.ok)alert(await r.text());refresh()}}document.querySelectorAll('[data-close]').forEach(b=>b.onclick=()=>{let d=document.querySelector('#'+b.dataset.close);if(d.id==='videoDialog'){let p=document.querySelector('#player');p.pause();p.removeAttribute('src');p.load()}d.close()});document.querySelector('#createForm').onsubmit=async e=>{e.preventDefault();let d=new FormData(e.currentTarget),body={title:d.get('title'),notes:d.get('notes').split('\\n').map(x=>x.trim()).filter(Boolean),duration_seconds:Number(d.get('duration_seconds')),review_mode:d.get('review_mode'),captions_enabled:d.has('captions_enabled')};let r=await fetch('/api/videos',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(body)});if(!r.ok){notice.textContent='Could not create video: '+await r.text();return}notice.textContent='Generation created. It will appear in the list shortly.';e.currentTarget.reset();e.currentTarget.querySelector('[name=duration_seconds]').value=60;e.currentTarget.querySelector('[name=captions_enabled]').checked=true;refresh()};filter.onchange=refresh;document.querySelector('#jobSearch').oninput=()=>{jobLimit=50;document.querySelector('#jobsPageStatus').textContent='Searching…';refresh()};document.querySelector('#loadMoreJobs').onclick=()=>{jobLimit+=50;document.querySelector('#jobsPageStatus').textContent='Loading more…';refresh()};document.querySelector('#refreshJobs').onclick=async ev=>{const b=ev.currentTarget;b.disabled=true;b.textContent='Refreshing…';try{await refresh()}finally{b.disabled=false;b.textContent='Refresh'}};refresh();setInterval(refresh,30000);</script><dialog id="detailsDialog" aria-labelledby="detailsTitle"><div class="modal-head"><h2 id="detailsTitle">Description &amp; files</h2><button class="close" type="button" data-close-details aria-label="Close description and files">×</button></div><div class="modal-body"><div id="detailsBody"></div></div></dialog><style>#detailsDialog{width:min(980px,96vw)}#detailsBody{display:grid;gap:14px}#detailsBody .dt-sec{border:1px solid rgba(148,163,184,.18);border-radius:10px;padding:12px 14px;background:rgba(15,23,42,.45)}#detailsBody .dt-head{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;margin:0 0 8px}#detailsBody h3{margin:0;font-size:15px}#detailsBody .dt-text{white-space:pre-wrap;word-break:break-word;max-height:340px;overflow:auto;margin:0;padding:10px 12px;border-radius:8px;background:rgba(2,6,23,.6);font:13px/1.55 ui-monospace,SFMono-Regular,Menlo,monospace}#detailsBody .dt-desc{font:14px/1.6 system-ui,sans-serif;max-height:420px}#detailsBody .dt-btns{display:flex;gap:6px;flex-wrap:wrap}.dt-btns a.button{border:1px solid var(--tf-line-strong)}#detailsBody .dt-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px}#detailsBody img{width:100%;max-height:560px;object-fit:contain;border-radius:8px;border:1px solid rgba(148,163,184,.2);background:#000}#detailsBody audio{width:100%}#detailsBody code{user-select:all;word-break:break-all;font-size:12px}#detailsBody details>summary{cursor:pointer;padding:4px 0;font-weight:600}#detailsBody details>summary:focus-visible,#detailsBody button:focus-visible,#detailsBody a:focus-visible{outline:2px solid #38bdf8;outline-offset:2px}#detailsBody .dt-path{display:grid;gap:4px;font-size:13px;margin-top:6px}#detailsBody .dt-missing{font-size:13px}</style><script>
// Keep this in sync with generation_extras.normalize_tags for the editable publishing field.
function normalizeYoutubeTags(raw) {
  const limit = 500;
  const unique = new Map();
  let duplicates = 0;
  for (const item of raw.split(/[,\\r\\n]/)) {
    const tag = item.trim().replace(/^#+/, '').trim();
    if (!tag) continue;
    const key = tag.toLowerCase();
    if (unique.has(key)) duplicates++;
    else unique.set(key, tag);
  }

  const tags = [];
  let characters = 0;
  for (const tag of unique.values()) {
    const added = [...tag].length + (tags.length ? 2 : 0);
    if (characters + added > limit) break;
    tags.push(tag);
    characters += added;
  }
  const count = tags.length;
  const omitted = unique.size - count;
  let summary = count + (count === 1 ? ' tag · ' : ' tags · ') + characters + '/' + limit + ' characters';
  if (omitted) summary += ' · ' + omitted + ' omitted at the limit';
  if (duplicates) summary += ' · ' + duplicates + (duplicates === 1 ? ' duplicate removed' : ' duplicates removed');
  return {text: tags.join(', '), count, characters, omitted, summary};
}

async function copyYoutubeTags(button, text, status) {
  if (!text || button.disabled || button.hasAttribute('aria-busy')) return;
  button.setAttribute('aria-busy', 'true');
  const pending = 'Copying tags…';
  status.textContent = pending;
  try {
    await navigator.clipboard.writeText(text);
    if (status.textContent === pending) status.textContent = 'Tags copied.';
  } catch (_) {
    if (status.textContent === pending) {
      status.textContent = 'Could not copy tags automatically.';
      window.prompt('Copy these tags manually', text);
    }
  } finally {
    button.removeAttribute('aria-busy');
  }
}

async function openDetails(job){const dialog=document.querySelector('#detailsDialog'),root=document.querySelector('#detailsBody');const el=(tag,cls,text)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(text!=null)n.textContent=text;return n};const copyBtn=(label,get)=>{const b=el('button','small secondary',label);b.type='button';b.onclick=async()=>{try{await navigator.clipboard.writeText(get());b.textContent='Copied'}catch(_){const t=el('textarea');t.value=get();document.body.append(t);t.select();const ok=document.execCommand('copy');t.remove();b.textContent=ok?'Copied':'Copy failed: select the text'}setTimeout(()=>b.textContent=label,1800)};return b};const link=(label,href,view)=>{const a=el('a','small secondary button',label);a.href=href;if(view){a.target='_blank';a.rel='noopener'}return a};const size=b=>b==null?'':b>1048576?(b/1048576).toFixed(1)+' MB':Math.max(1,Math.round(b/1024))+' KB';const section=(title,...buttons)=>{const s=el('section','dt-sec'),h=el('div','dt-head');h.append(el('h3',null,title));const bx=el('div','dt-btns');buttons.forEach(x=>x&&bx.append(x));h.append(bx);s.append(h);return s};const pathRow=it=>{const p=el('div','dt-path sub');const a=el('code',null,it.host_path),c=el('code',null,it.scp);p.append(el('span',null,'On the server:'),a,el('span',null,'Download in full quality:'),c);const b=el('div','dt-btns');b.append(copyBtn('Copy path',()=>it.host_path),copyBtn('Copy scp command',()=>it.scp));p.append(b);return p};document.querySelector('#detailsTitle').textContent='Description & files: '+(job.display_title||job.topic);root.replaceChildren(el('div','loading','Loading description and files…'));dialog.showModal();let data;try{const r=await fetch('/api/jobs/'+encodeURIComponent(job.id)+'/details');if(r.status===401){location.assign('/login');return}if(!r.ok)throw Error('HTTP '+r.status);data=await r.json()}catch(e){root.replaceChildren(el('div','error','Could not load the files for this generation ('+(e.message||e)+'). Close the dialog and try again.'));return}root.replaceChildren();const items=data.items||[],by=n=>items.find(i=>i.name===n);
const d=section('Description');if(data.description){const text=el('pre','dt-text dt-desc',data.description);text.dataset.document='';text.dataset.documentName='description';d.append(text)}else d.append(el('p','sub','No description yet. Attach one with scripts/attach_generation_files.py (docs/generation-details.md).'));root.append(d);
const tags=by('tags');
if(tags?.available){
  const copy=button('Copy tags','secondary',()=>copyYoutubeTags(copy,tags.text,status));
  copy.disabled=!tags.text;
  const status=el('div','sub');status.setAttribute('role','status');
  const tagsSection=section(tags.label,copy,link('Download',tags.download_url));
  tagsSection.append(el('div','sub',tags.summary),status);
  if(tags.text)tagsSection.append(el('pre','dt-text',tags.text));
  root.append(tagsSection);
}
if(data.credits){const c=section('Credits'),text=el('pre','dt-text',data.credits);text.dataset.document='';text.dataset.documentName='credits';c.append(text);root.append(c)}
const media=el('div','dt-grid');const thumb=by('thumbnail');if(thumb){const t=section('Thumbnail',link('Open','/api/jobs/'+job.id+'/artifacts/thumbnail',true),link('Download',thumb.download_url));const img=el('img');img.src=thumb.url;img.alt='Thumbnail for '+data.title;img.loading='lazy';t.append(img,pathRow(thumb));media.append(t)}const vid=by('final')||by('preview');if(vid){const v=section(vid.label+(vid.size_bytes?' ('+size(vid.size_bytes)+')':''),link('Download',vid.download_url));v.append(pathRow(vid));media.append(v)}if(media.children.length)root.append(media);
const audios=items.filter(i=>i.group==='audio');if(audios.length){const a=section('Audio');const g=el('div','dt-grid');for(const it of audios){const box=el('div');box.append(el('div','sub',it.label+(it.size_bytes?' · '+size(it.size_bytes):'')));const au=el('audio');au.controls=true;au.preload='none';au.src=it.url;au.setAttribute('aria-label',it.label);const bx=el('div','dt-btns');bx.append(link('Download',it.download_url));box.append(au,bx);g.append(box)}a.append(g);root.append(a)}
for(const it of items.filter(i=>i.group==='download')){
  const card=section(it.available?it.label+' ('+size(it.size_bytes)+')':it.label,
    it.available?link('Download '+it.label,it.download_url):null);
  if(!it.available)card.append(el('p','sub','File unavailable on the server.'));
  root.append(card);
}
for(const it of items.filter(i=>i.group==='text'&&i.name!=='tags'&&i.text!=null)){const det=el('details','dt-sec');const sm=el('summary',null,it.label);det.append(sm);const text=el('pre','dt-text',it.text);text.dataset.document='';text.dataset.documentName=it.name;if(it.name==='website_bundle'){text.dataset.documentExt='json';text.dataset.documentMime='application/json;charset=utf-8'}det.append(link('Download original file',it.download_url),text);if(it.name==='research'||it.name==='style_notes'||it.name==='website_article')det.open=it.name==='style_notes'||it.name==='website_article';root.append(det)}
const pics=items.filter(i=>i.group==='image'&&i.name!=='thumbnail');for(const it of pics){const det=el('details','dt-sec');det.append(el('summary',null,it.label));const img=el('img');img.alt=it.label+' for '+data.title;img.loading='lazy';img.src=it.url;const bx=el('div','dt-btns');bx.style.margin='6px 0';bx.append(link('Open full size',it.url,true),link('Download',it.download_url));det.append(bx,img);root.append(det)}
if(data.missing&&data.missing.length)root.append(el('p','sub dt-missing','Not attached yet: '+data.missing.join(', ')+'.'))}
document.querySelector('[data-close-details]').onclick=()=>{document.querySelectorAll('#detailsBody audio').forEach(a=>a.pause());document.querySelector('#detailsDialog').close()};document.querySelector('#detailsDialog').addEventListener('close',()=>document.querySelectorAll('#detailsBody audio').forEach(a=>a.pause()));
</script></body></html>"""

def _google_voice_options_html() -> str:
    """<option>s for the Gemini voices: the audition-first ones grouped first, then all of them. Gender only where Google's documentation gives it."""
    from tubeforge.providers.voice import google_tts

    def option(name: str, gender: str | None) -> str:
        return f'<option value="{name}">{name}{f" ({gender})" if gender else ""}</option>'
    first = "".join(option(n, g) for n, g in google_tts.GEMINI_VOICES if n in google_tts.AUDITION_FIRST)
    rest = "".join(option(n, g) for n, g in google_tts.GEMINI_VOICES)
    return f'<optgroup label="Audition first">{first}</optgroup><optgroup label="All voices">{rest}</optgroup>'


DASHBOARD_HTML = DASHBOARD_HTML.replace("__GOOGLE_VOICE_OPTIONS__", _google_voice_options_html())



def create_app(settings: Settings | None = None) -> FastAPI:
    """Create the HTTP application using explicit settings when supplied."""
    from tubeforge.core.tempdir import ensure_tempdir
    ensure_tempdir()
    application_settings = settings or load_settings()
    validate_selected_provider(application_settings)
    runtime: Runtime = create_runtime(application_settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
        try:
            yield
        finally:
            runtime.database.dispose()

    app = FastAPI(title=application_settings.app.name, lifespan=lifespan)
    configure_logging("web")
    app.state.settings = application_settings
    app.state.database = runtime.database
    app.state.runtime = runtime
    account_groups = AccountGroupRepository(runtime.database.session_factory)
    publishing_assets = PublishingAssetRegistry(
        runtime.database.session_factory, runtime.jobs, runtime.artifacts,
        application_settings.pipeline.voice.artifact_root,
        ffprobe=str(application_settings.pipeline.voice.ffprobe_executable),
    )
    from tubeforge.db.batch_review import BatchReviewRepository
    manual_posts = ManualPublishService(runtime.database.session_factory, review_repository=BatchReviewRepository(
        runtime.database.session_factory, runtime.orchestrator.artifact_root, runtime.orchestrator.music_catalog,
    ))
    delivery_queue = DeliveryQueue(runtime.database.session_factory)
    publisher_presence = PublisherWorkerPresence(runtime.database.session_factory)

    oauth_store = OAuthStateStore(runtime.database.session_factory, runtime.token_cipher) if runtime.token_cipher else None
    google_oauth: GoogleAccountOAuth | None = None
    google_oauth_values = tuple(os.environ.get(name, "") for name in (
        "TUBEFORGE_GOOGLE_OAUTH_CLIENT_ID",
        "TUBEFORGE_GOOGLE_OAUTH_CLIENT_SECRET",
        "TUBEFORGE_GOOGLE_OAUTH_REDIRECT_URI",
    ))
    if oauth_store and all(google_oauth_values):
        try:
            google_oauth = GoogleAccountOAuth(*google_oauth_values)
        except ValueError:
            pass
    instagram_oauth: InstagramAccountOAuth | None = None
    instagram_oauth_values = tuple(os.environ.get(name, "") for name in (
        "TUBEFORGE_INSTAGRAM_APP_ID",
        "TUBEFORGE_INSTAGRAM_APP_SECRET",
        "TUBEFORGE_INSTAGRAM_OAUTH_REDIRECT_URI",
    ))
    if oauth_store and all(instagram_oauth_values):
        try:
            instagram_oauth = InstagramAccountOAuth(*instagram_oauth_values)
        except ValueError:
            pass
    register_instagram_connection(app, runtime=runtime, auth_enabled=application_settings.auth.enabled, oauth_store=oauth_store, instagram_oauth=instagram_oauth)

    @app.exception_handler(RequestValidationError)
    async def redacted_validation_error(_: Request, error: RequestValidationError) -> JSONResponse:
        # Pydantic's default response includes the rejected input. A token
        # sent to a legacy account endpoint must not be echoed in the body.
        details = [{key: value for key, value in item.items() if key not in {"input", "ctx"}} for item in error.errors()]
        return JSONResponse({"detail": details}, status_code=status.HTTP_422_UNPROCESSABLE_ENTITY)

    attempts: dict[str, list[datetime]] = {}
    # A voice sample is a fixed, public-to-the-local-dashboard phrase. Keep it
    # outside individual job artifacts so selecting a narrator never launches
    # synthesis again after the first successful request. The lock also avoids
    # duplicate work when two browser tabs request the same new sample at once.
    voice_preview_lock = threading.Lock()
    voice_preview_text = "Welcome to TubeForge Studio. This is a local voice preview."
    hindi_preview_text = "यह हिंदी कहानी की आवाज़ का नमूना है। धर्म और साहस की यह कहानी सुनिए।"
    from typing import get_args
    from tubeforge.rendering.kahani.schema import Voice as KahaniVoice
    from tubeforge.providers.voice.kokoro import KokoroVoiceProvider
    hindi_voice_ids = get_args(KahaniVoice)
    kokoro_config = application_settings.pipeline.kokoro
    hindi_preview_provider = (KokoroVoiceProvider(kokoro_config.model_copy(update={
        'voices': tuple(dict.fromkeys((*kokoro_config.voices, *hindi_voice_ids)))}))
        if kokoro_config.enabled and kokoro_config.model_path and kokoro_config.voices_path else None)

    def cached_voice_preview_path(voice_id: str) -> Path:
        hindi = voice_id in hindi_voice_ids
        sample = hindi_preview_text if hindi else voice_preview_text
        voice_config = kokoro_config if hindi or voice_id != 'piper' else application_settings.pipeline.piper
        models = []
        for key in ('model_path', 'voices_path'):
            configured = getattr(voice_config, key, None)
            if configured is not None:
                path = KokoroVoiceProvider._path(configured)
                stamp = path.stat() if path.is_file() else None
                models.append((str(path), stamp.st_size if stamp else None, stamp.st_mtime_ns if stamp else None))
        key = hashlib.sha256(
            json.dumps({'version':2, 'voice':voice_id, 'language':'hi' if hindi else 'en',
                        'sample':sample, 'provider':'kokoro' if hindi else application_settings.pipeline.voice_provider,
                        'models':models, 'speed':getattr(voice_config, 'speed', None)}, sort_keys=True).encode('utf-8')
        ).hexdigest()
        return Path(runtime.orchestrator.artifact_root) / "voice-previews" / f"{key}.wav"

    def valid_voice_preview(path: Path) -> bool:
        try:
            if not path.is_file() or path.stat().st_size <= 44:
                return False
            with wave.open(str(path), "rb") as stream:
                return (
                    stream.getnframes() > 0
                    and stream.getnchannels() > 0
                    and stream.getsampwidth() > 0
                    and stream.getframerate() > 0
                    and stream.getcomptype() == "NONE"
                )
        except (wave.Error, OSError, EOFError):
            return False

    @app.middleware("http")
    async def reference_read_only(request: Request, call_next):
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            parts = request.url.path.strip("/").split("/")
            job_id = None
            if len(parts) >= 3 and parts[:2] in (["api", "jobs"], ["api", "clip-jobs"]):
                job_id = parts[2]
            elif len(parts) >= 4 and parts[:3] == ["api", "publishing", "jobs"]:
                job_id = parts[3]
            if job_id:
                try:
                    job = runtime.jobs.get(job_id)
                except KeyError:
                    pass
                else:
                    if job.reference_only:
                        return JSONResponse({"detail": "This reference is read-only and cannot be approved, changed, staged or published."}, status_code=409)
        return await call_next(request)

    @app.middleware("http")
    async def require_dashboard_auth(request: Request, call_next):
        if not application_settings.auth.enabled or request.url.path in {"/healthz", "/login", "/logout", "/favicon.ico", "/docs", "/openapi.json"} or request.url.path.startswith(STATIC_PREFIX + "/"):
            return await call_next(request)
        session = runtime.auth.session(request.cookies.get("tubeforge_session"))
        if session is None:
            if request.url.path.startswith("/api/"):
                return JSONResponse({"detail": "authentication required"}, status_code=status.HTTP_401_UNAUTHORIZED)
            return RedirectResponse("/login", status_code=status.HTTP_303_SEE_OTHER)
        if request.method not in {"GET", "HEAD", "OPTIONS"} and request.headers.get("x-csrf-token") != session.csrf_token:
            return JSONResponse({"detail": "CSRF validation failed"}, status_code=status.HTTP_403_FORBIDDEN)
        return await call_next(request)

    http_logger = logging.getLogger("tubeforge.http")

    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        # Path only: OAuth callbacks carry authorization codes in the query string.
        request_id = request.headers.get("x-request-id") or uuid4().hex[:16]
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers["x-request-id"] = request_id
            if response.headers.get("content-type", "").startswith("text/html"):
                # Dashboard pages are per-session and change on every deploy; never let a
                # browser serve a stale cached copy after a restart (this caused an
                # operator-visible "my change didn't land" false alarm once).
                response.headers["Cache-Control"] = "no-store"
            return response
        except Exception:
            http_logger.exception("http_request_failed", extra={"event": "http_request", "method": request.method, "path": request.url.path})
            raise
        finally:
            level = logging.ERROR if status_code >= 500 else logging.WARNING if status_code >= 400 else logging.INFO
            if request.url.path != "/healthz" or status_code >= 400:
                http_logger.log(level, "http_request", extra={"event": "http_request", "method": request.method, "path": request.url.path, "status": status_code, "duration_ms": round((time.perf_counter() - started) * 1000, 1), "client": request.client.host if request.client else None})
            request_id_var.reset(token)

    @app.get("/login", response_class=HTMLResponse, include_in_schema=False)
    def login_form() -> str:
        return """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Sign in — TubeForge Studio</title><script>try{document.documentElement.dataset.theme=localStorage.getItem("tubeforge-theme")==="navy"?"navy":"black"}catch(e){document.documentElement.dataset.theme="black"}</script><link rel="stylesheet" href="/static/ui/fonts.css"><link rel="stylesheet" href="/static/ui/tokens.css"><style>*{box-sizing:border-box}body{min-height:100vh;margin:0;display:grid;place-items:center;padding:20px;background:var(--tf-bg);color:var(--tf-text);font:15px/1.5 var(--tf-font-sans)}.card{width:min(100%,410px);padding:32px;border:1px solid var(--tf-line);border-radius:12px;background:var(--tf-surface)}.eyebrow{color:var(--tf-muted);font-size:12px;font-weight:600;letter-spacing:.06em;text-transform:uppercase}.brand{margin:8px 0;font-size:29px;letter-spacing:-.025em}.brand b{color:inherit}.sub{margin:0;color:var(--tf-muted)}label{display:block;margin-top:20px;color:var(--tf-text);font-size:13px;font-weight:600}input,button{width:100%;font:inherit;border-radius:8px;padding:11px}input{margin-top:6px;background:var(--tf-input);color:var(--tf-text);border:1px solid var(--tf-line-strong)}button{margin-top:22px;border:1px solid transparent;background:var(--tf-accent);color:var(--tf-accent-ink);font-weight:600;cursor:pointer}button:disabled{opacity:.65;cursor:wait}.password{display:block;position:relative}.password input{padding-right:80px}.toggle{position:absolute;right:6px;top:calc(50% + 3px);transform:translateY(-50%);width:auto;margin:0;padding:5px 8px;background:var(--tf-raised);color:var(--tf-text);border:1px solid var(--tf-line-strong);font-size:12px}.error{min-height:22px;margin:14px 0 0;color:var(--tf-bad);font-size:13px}</style><main class="card"><div class="eyebrow">Private workspace</div><h1 class="brand">Tube<b>Forge</b> Studio</h1><p class="sub">Sign in to create, review, and publish your local video work.</p><form id="loginForm"><label>Username<input name="username" autocomplete="username" required autofocus></label><label>Password<span class="password"><input id="password" name="password" type="password" autocomplete="current-password" required><button id="toggle" class="toggle" type="button" aria-controls="password">Show</button></span></label><div id="error" class="error" role="alert" aria-live="polite"></div><button id="submit" type="submit">Sign in</button></form></main><script>const form=document.querySelector('#loginForm'),submit=document.querySelector('#submit'),error=document.querySelector('#error'),password=document.querySelector('#password');document.querySelector('#toggle').onclick=()=>{const visible=password.type==='text';password.type=visible?'password':'text';document.querySelector('#toggle').textContent=visible?'Show':'Hide'};form.onsubmit=async event=>{event.preventDefault();error.textContent='';submit.disabled=true;submit.textContent='Signing in…';try{const data=new FormData(form),response=await fetch('/login',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({username:data.get('username'),password:data.get('password')})});if(response.ok){location.assign('/');return}error.textContent=response.status===429?'Too many attempts. Please wait and try again.':'The username or password is incorrect.'}catch(_){error.textContent='Could not reach the local dashboard. Please retry.'}finally{submit.disabled=false;submit.textContent='Sign in'}}</script></html>"""

    @app.post("/login", include_in_schema=False)
    def login(value: LoginRequest, request: Request) -> Response:
        now = datetime.now(UTC); key = request.client.host if request.client else "unknown"
        recent = [at for at in attempts.get(key, []) if (now - at).total_seconds() < application_settings.auth.login_window_seconds]
        attempts[key] = recent
        if len(recent) >= application_settings.auth.login_attempt_limit:
            raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="too many login attempts")
        issued = runtime.auth.authenticate(value.username, value.password, session_hours=application_settings.auth.session_hours)
        if issued is None:
            attempts[key].append(now)
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid credentials")
        attempts.pop(key, None)
        token, csrf = issued; response = JSONResponse({"status": "ok"})
        response.set_cookie("tubeforge_session", token, httponly=True, samesite="lax", secure=application_settings.auth.secure_cookies, max_age=application_settings.auth.session_hours * 3600)
        response.set_cookie("tubeforge_csrf", csrf, httponly=False, samesite="lax", secure=application_settings.auth.secure_cookies, max_age=application_settings.auth.session_hours * 3600)
        return response

    @app.post("/logout", include_in_schema=False)
    def logout(request: Request) -> Response:
        runtime.auth.logout(request.cookies.get("tubeforge_session")); response = JSONResponse({"status": "ok"})
        response.delete_cookie("tubeforge_session"); response.delete_cookie("tubeforge_csrf"); return response

    @app.get("/healthz", tags=["operations"])
    def healthz() -> dict[str, str]:
        """Report process and database reachability without exposing settings."""
        try:
            with runtime.database.engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except SQLAlchemyError as error:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="database unavailable",
            ) from error
        return {"status": "ok", "database": "ok"}

    @app.post("/api/topics", status_code=status.HTTP_201_CREATED, tags=["topics"])
    def create_topic(value: TopicCreateRequest) -> dict[str, object]:
        try:
            topic = runtime.topics.create(uuid4().hex, title=value.title, notes=value.notes, priority=value.priority, options=value.options, account_id=value.account_id)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        return {"id": topic.id, "title": topic.title, "status": topic.status, "priority": topic.priority, "account_id": topic.account_id}

    @app.post("/api/topics/bulk", status_code=status.HTTP_201_CREATED, tags=["topics"])
    def create_topics_bulk(value: TopicBulkCreateRequest) -> list[dict[str, object]]:
        try:
            topics = runtime.topics.create_many(tuple((uuid4().hex, title) for title in value.titles), priority=value.priority, account_id=value.account_id)
        except ValueError as error:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from error
        return [{"id": item.id, "title": item.title, "status": item.status, "priority": item.priority, "account_id": item.account_id} for item in topics]

    @app.get("/api/social-accounts", tags=["social accounts"])
    def list_social_accounts() -> list[dict[str, object]]:
        group_names = {group.id: group.name for group in account_groups.list()}
        return [{"id": item.id, "platform": item.platform, "display_name": item.display_name, "category": item.category, "default_description": item.default_description, "external_account_id": item.external_account_id, "auth_type": item.auth_type, "scopes": item.scopes, "status": item.status, "capabilities": item.capabilities, "is_default": item.is_default, "disabled": item.disabled, "token_expires_at": item.token_expires_at, "last_validated_at": item.last_validated_at, "group_id": item.group_id, "group_name": group_names.get(item.group_id or "", item.display_name)} for item in runtime.accounts.list()]

    @app.get("/api/oauth/youtube/status", tags=["social accounts"])
    def youtube_oauth_status() -> dict[str, object]:
        configured = application_settings.auth.enabled and google_oauth is not None and oauth_store is not None
        return {"configured": configured, "reason": None if configured else "Google application, HTTPS or loopback HTTP callback, account encryption key, and Studio login are required"}

    youtube_log = logging.getLogger("tubeforge.youtube_connection")

    @app.post("/api/oauth/youtube/start", tags=["social accounts"])
    def start_youtube_oauth(value: OAuthStartRequest, request: Request) -> dict[str, str]:
        if not application_settings.auth.enabled or google_oauth is None or oauth_store is None:
            raise HTTPException(status_code=503, detail="YouTube connection is not configured")
        login_session = runtime.auth.session(request.cookies.get("tubeforge_session"))
        if login_session is None:
            raise HTTPException(status_code=401, detail="Studio sign-in is required")
        if value.account_id:
            account = next((item for item in runtime.accounts.list() if item.id == value.account_id), None)
            if account is None or account.platform != "youtube":
                raise HTTPException(status_code=404, detail="YouTube account not found")
        youtube_log.info("YouTube connection started")
        verifier = secrets.token_urlsafe(64)
        state = oauth_store.begin(platform="youtube", account_id=value.account_id, session_id=login_session.id, redirect_uri=google_oauth.redirect_uri, code_verifier=verifier)
        try:
            url = google_oauth.authorization_url(state, verifier)
        except Exception as error:
            youtube_log.warning("YouTube authorization URL failed: %s", type(error).__name__)
            raise HTTPException(status_code=502, detail="Could not start Google authorization") from error
        return {"authorization_url": url}

    @app.get("/oauth/youtube/callback", response_class=HTMLResponse, include_in_schema=False)
    def youtube_oauth_callback(request: Request, state: str = "", code: str = "", error: str = "") -> str:
        if google_oauth is None or oauth_store is None:
            raise HTTPException(status_code=503, detail="YouTube connection is not configured")
        login_session = runtime.auth.session(request.cookies.get("tubeforge_session"))
        if login_session is None:
            raise HTTPException(status_code=401, detail="Studio sign-in is required")
        youtube_log.info("YouTube callback received")
        pending = oauth_store.consume(state, platform="youtube", session_id=login_session.id)
        if pending is None:
            youtube_log.warning("YouTube callback state rejected: expired, used, missing or session mismatch")
            raise HTTPException(status_code=400, detail="Google authorization state is expired or invalid")
        if error or not code or not pending.code_verifier:
            youtube_log.warning("YouTube callback incomplete: provider_error=%s code_present=%s verifier_present=%s", bool(error), bool(code), bool(pending.code_verifier))
            raise HTTPException(status_code=400, detail="Google authorization was declined or incomplete")
        try:
            verified = google_oauth.exchange_and_discover(code=code, state=state, code_verifier=pending.code_verifier)
            candidate = oauth_store.stage_verified(state, session_id=login_session.id, external_id=verified.channel_id, label=verified.label, credential=verified.credential, scopes=verified.scopes, expires_at=verified.expires_at)
        except Exception as failure:
            cause = failure.__cause__
            youtube_log.warning("YouTube channel verification failed: error_type=%s cause_type=%s", type(failure).__name__, type(cause).__name__ if cause else "none")
            raise HTTPException(status_code=400, detail="Google channel verification failed; reconnect and try again") from failure
        youtube_log.info("YouTube channel verified; awaiting confirmation")
        return f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Confirm YouTube channel — TubeForge</title><script>try{{document.documentElement.dataset.theme=localStorage.getItem("tubeforge-theme")==="navy"?"navy":"black"}}catch(e){{document.documentElement.dataset.theme="black"}}</script><link rel="stylesheet" href="/static/ui/fonts.css"><link rel="stylesheet" href="/static/ui/tokens.css"><style>body{{background:var(--tf-bg);color:var(--tf-text);font:16px var(--tf-font-sans);max-width:520px;margin:10vh auto;padding:20px}}main{{background:var(--tf-surface);border:1px solid var(--tf-line);border-radius:16px;padding:24px}}button{{background:var(--tf-accent);color:var(--tf-accent-ink);border:0;border-radius:9px;padding:12px;font:inherit;font-weight:700;cursor:pointer}}button:disabled{{opacity:.6}}a{{color:var(--tf-text)}}</style><main><h1>Confirm YouTube channel</h1><p>TubeForge found <strong>{html.escape(candidate.label)}</strong>.</p><p>Channel ID: <code>{html.escape(candidate.external_id)}</code></p><p>Confirm this exact destination before saving the encrypted connection.</p><input id="oauthState" type="hidden" value="{html.escape(state)}"><button id="confirm" type="button">Connect this channel</button><p id="result" role="status" aria-live="polite"></p><a href="/">Return to Studio</a></main><script>document.querySelector('#confirm').onclick=async()=>{{const button=document.querySelector('#confirm'),result=document.querySelector('#result');button.disabled=true;button.textContent='Saving connection…';const csrf=(document.cookie.match(/(?:^|; )tubeforge_csrf=([^;]+)/)||[])[1];try{{const response=await fetch('/api/oauth/youtube/confirm',{{method:'POST',headers:{{'content-type':'application/json','x-csrf-token':decodeURIComponent(csrf||'')}},body:JSON.stringify({{state:document.querySelector('#oauthState').value}})}});if(!response.ok)throw Error(await response.text());result.textContent='Channel connected. Returning to Studio…';location.assign('/');}}catch(_){{result.textContent='Could not save this connection. Start authorization again.';button.disabled=false;button.textContent='Connect this channel';}}}};</script></html>"""

    @app.post("/api/oauth/youtube/confirm", tags=["social accounts"])
    def confirm_youtube_oauth(value: OAuthConfirmRequest, request: Request) -> dict[str, object]:
        if oauth_store is None:
            raise HTTPException(status_code=503, detail="YouTube connection is not configured")
        login_session = runtime.auth.session(request.cookies.get("tubeforge_session"))
        if login_session is None:
            raise HTTPException(status_code=401, detail="Studio sign-in is required")
        try:
            account_id = oauth_store.confirm(value.state, session_id=login_session.id)
        except ValueError as failure:
            youtube_log.warning("YouTube account confirmation rejected")
            raise HTTPException(status_code=409, detail=str(failure)) from failure
        youtube_log.info("YouTube account connection confirmed")
        account = next(item for item in runtime.accounts.list() if item.id == account_id)
        return {"id": account.id, "platform": account.platform, "display_name": account.display_name, "external_account_id": account.external_account_id, "status": account.status}

    @app.get("/api/publishing/ready-videos", tags=["publishing"])
    def list_ready_videos() -> list[dict[str, object]]:
        ready: list[dict[str, object]] = []
        for job in runtime.jobs.list_recent(limit=200):
            if not job.reference_only and job.state in READY_STATES and job.claim_owner is None and runtime.artifacts.get(job.id, JobState.FINAL_RENDERING, "final") is not None:
                ready.append({"job_id": job.id, "title": job.request.topic, "state": job.state.value, "video_description": runtime.jobs.video_description(job.id), "destination_intents": runtime.jobs.destination_intents(job.id)})
        return ready

    @app.get("/api/jobs/{job_id}/destination-intents", tags=["jobs"])
    def job_destination_intents(job_id: str) -> list[dict[str, str]]:
        try:
            runtime.jobs.get(job_id)
        except KeyError as error:
            raise HTTPException(status_code=404, detail="job not found") from error
        return runtime.jobs.destination_intents(job_id)

    # -- upload-ready title / description / thumbnail for the Publishing page ---------------------------
    def _publishing_context(job_id: str):
        from tubeforge.pipeline.publishing_assets import READY_STATES
        try:
            job = runtime.jobs.get(job_id)
        except KeyError as error:
            raise HTTPException(status_code=404, detail="job not found") from error
        final = runtime.artifacts.get(job_id, JobState.FINAL_RENDERING, "final")
        content = runtime.artifacts.get(job_id, JobState.CONTENT_GENERATING, "content_package")
        if job.state not in READY_STATES or final is None:
            raise HTTPException(status_code=409, detail="the final video is not ready")
        folder = Path(final.path).parent / "publishing"
        if content is None:
            # Source-video clip jobs have no script package; build a light stand-in from the clip metadata.
            metadata = runtime.artifacts.get(job_id, JobState.PUBLICATION_PREPARING, "metadata")
            if metadata is None:
                raise HTTPException(status_code=409, detail="the final video is not ready")
            from types import SimpleNamespace
            info = json.loads(Path(metadata.path).read_text(encoding="utf-8"))
            final_manifest = runtime.artifacts.get(job_id, JobState.FINAL_RENDERING, "final_manifest")
            selected = json.loads(Path(final_manifest.path).read_text()) if final_manifest else {}
            if selected.get("selection_id"):
                provenance = info.get("provenance") or {}
                if (provenance.get("selection_id") != selected["selection_id"]
                        or provenance.get("final_checksum") != final.checksum_sha256):
                    raise HTTPException(status_code=409, detail="The worker is preparing metadata for the selected revision; retry shortly.")
            probe = subprocess.run([str(application_settings.pipeline.voice.ffprobe_executable), "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:format=duration", "-of", "csv=p=0", str(final.path)], capture_output=True, text=True, timeout=30, check=False)
            try:
                lines = probe.stdout.strip().splitlines()
                width, height = (int(part) for part in lines[0].split(",")[:2])
                clip_duration = float(lines[1])
            except ValueError as error:
                raise HTTPException(status_code=422, detail="the final video could not be inspected") from error
            title = str(info.get("title") or "Highlight")
            return SimpleNamespace(is_clip=True, clip_info=info, clip_duration=clip_duration, request=SimpleNamespace(aspect_ratio="9:16" if height > width else "16:9", topic=title), reference_short=None, thumbnail_brief=None), Path(final.path), folder
        data = json.loads(Path(content.path).read_text(encoding="utf-8"))
        if "kahani_plan" in data:   # Hindi Kahani packages have their own shape, not ContentPackage
            from types import SimpleNamespace
            meta = data.get("metadata") or {}
            package = SimpleNamespace(
                is_clip=False, reference_short=None, hook_options=[],
                request=SimpleNamespace(aspect_ratio="9:16", topic=str(data.get("title") or "Story"), sources=[]),
                metadata=SimpleNamespace(title_options=meta.get("title_options") or [data.get("title") or "Story"],
                                         description=meta.get("description") or "", tags=meta.get("tags") or [], call_to_action=None),
                thumbnail_brief=SimpleNamespace(text_options=(data.get("thumbnail_brief") or {}).get("text_options") or []))
            return package, Path(final.path), folder
        package = ContentPackage.model_validate(data)
        return package, Path(final.path), folder

    def _thumbnail_state(job_id: str, *, text: str | None = None, frame_time: float | None = None, logo: str | None | bool = False, force: bool = False, notes: str | None = None) -> dict[str, object]:
        """Current thumbnail for the job; (re)composed from the final video when asked or missing."""
        from tubeforge.pipeline import thumbnail as thumbs
        from tubeforge.pipeline.publication_suggest import suggest
        package, video, folder = _publishing_context(job_id)
        meta_path = folder / "thumbnail.json"
        meta: dict[str, object] = json.loads(meta_path.read_text()) if meta_path.is_file() else {}
        ffmpeg = application_settings.pipeline.voice.ffmpeg_executable
        duration = float(meta["duration"]) if meta.get("duration") else (float(package.clip_duration) if getattr(package, "is_clip", False) else float(runtime.orchestrator.ffprobe.inspect(video)["duration_seconds"]))
        wants_portrait = package.request.aspect_ratio == "9:16"
        stale_shape = bool(meta) and not meta.get("custom") and bool(meta.get("portrait", False)) != wants_portrait
        if force or stale_shape or not meta or not (folder / str(meta.get("file", "-"))).is_file():
            options = [package.request.topic] if getattr(package, "is_clip", False) else suggest(package)["thumbnail_text_options"]
            scenes = package.reference_short.scenes if package.reference_short is not None else ()
            default_logo = next((scene.logo for scene in scenes if scene.logo), None)
            new = {"text": text if text is not None else str(meta.get("text") or (options[0] if options else package.request.topic)),
                   "frame_time": frame_time if frame_time is not None else float(meta.get("frame_time") or thumbs.best_time(ffmpeg, video, duration)),
                   "logo": (logo if logo is not False else meta.get("logo", default_logo)), "custom": False}
            frame = thumbs.grab_frame(ffmpeg, video, float(new["frame_time"]))
            if package.request.aspect_ratio == "9:16":
                shorts = application_settings.pipeline.shorts_thumbnail
                image, _ = thumbs.compose_portrait(frame, str(new["text"]), new["logo"], config=shorts, brand=Path(shorts.brand_logo_path) if shorts.brand_logo_path else thumbs.BRAND_LOGO)
            else:
                image = thumbs.compose(frame, str(new["text"]), new["logo"])
            folder.mkdir(parents=True, exist_ok=True)
            temporary = folder / "thumbnail.tmp.jpg"
            digest = thumbs.save(image, temporary)
            target = folder / f"thumbnail-{digest[:12]}.jpg"
            temporary.replace(target)
            meta = {**new, "file": target.name, "sha256": digest, "portrait": wants_portrait, "duration": duration, "notes": notes if notes is not None else meta.get("notes")}
            meta_path.write_text(json.dumps(meta, indent=1))
            for stale in folder.glob("thumbnail-*.jpg"):
                if stale != target:
                    stale.unlink(missing_ok=True)
        portrait = package.request.aspect_ratio == "9:16"
        return {"url": f"/api/publishing/jobs/{job_id}/thumbnail.jpg?v={str(meta['sha256'])[:12]}", "sha256": meta["sha256"], "text": meta.get("text"), "portrait": portrait,
                "frame_time": meta.get("frame_time"), "logo": meta.get("logo"), "custom": bool(meta.get("custom")), "notes": meta.get("notes"),
                "frame_times": thumbs.candidate_times(duration), "logos": list(thumbs.LOGO_NAMES)}

    @app.get("/api/publishing/jobs/{job_id}/suggestion", tags=["publishing"])
    def publishing_suggestion(job_id: str) -> dict[str, object]:
        from tubeforge.pipeline.publication_suggest import suggest
        package, _, _ = _publishing_context(job_id)
        try:
            thumbnail = _thumbnail_state(job_id)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            raise HTTPException(status_code=500, detail="thumbnail could not be composed from the video") from error
        if getattr(package, "is_clip", False):
            info = package.clip_info
            heading = str(info.get("title") or "")
            copy = clip_copy(job_id, package)  # generated copy, then the frozen preset template, then this clip's own saved edit
            return {"title": copy["title"], "title_options": list(dict.fromkeys([copy["title"], heading[:100]])), "description": copy["description"], "tags": copy["tags"],
                    "thumbnail_text_options": [package.request.topic], "thumbnail": thumbnail,
                    "copy_sources": copy["sources"], "copy_identity": copy["copy_identity"], "override_version": copy["override_version"]}
        return {**suggest(package), "thumbnail": thumbnail}

    @app.post("/api/publishing/jobs/{job_id}/thumbnail", tags=["publishing"])
    def regenerate_thumbnail(job_id: str, value: ThumbnailRequest) -> dict[str, object]:
        try:
            return _thumbnail_state(job_id, text=value.text, frame_time=value.frame_time, logo=value.logo if "logo" in value.model_fields_set else False, force=True, notes=value.notes)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            raise HTTPException(status_code=422, detail=f"thumbnail could not be composed from the video ({type(error).__name__})") from error

    @app.post("/api/publishing/jobs/{job_id}/thumbnail/upload", tags=["publishing"])
    async def upload_thumbnail(job_id: str, request: Request) -> dict[str, object]:
        from io import BytesIO
        from PIL import Image
        from tubeforge.pipeline import thumbnail as thumbs
        _, _, folder = _publishing_context(job_id)
        data = await request.body()
        if not data or len(data) > 10_000_000:
            raise HTTPException(status_code=413, detail="thumbnail must be an image up to 10 MB")
        try:
            image = Image.open(BytesIO(data)).convert("RGB")
        except Exception as error:
            raise HTTPException(status_code=422, detail="thumbnail must be a PNG or JPEG image") from error
        if image.width < 640 or image.height < 360:
            raise HTTPException(status_code=422, detail="thumbnail must be at least 640×360")
        from PIL import ImageOps
        shorts = application_settings.pipeline.shorts_thumbnail
        package, _, _ = _publishing_context(job_id)
        image = ImageOps.fit(image, (shorts.width, shorts.height) if package.request.aspect_ratio == "9:16" else thumbs.SIZE, Image.Resampling.LANCZOS)
        folder.mkdir(parents=True, exist_ok=True)
        temporary = folder / "thumbnail.tmp.jpg"
        digest = thumbs.save(image, temporary)
        target = folder / f"thumbnail-{digest[:12]}.jpg"
        temporary.replace(target)
        for stale in folder.glob("thumbnail-*.jpg"):
            if stale != target:
                stale.unlink(missing_ok=True)
        (folder / "thumbnail.json").write_text(json.dumps({"file": target.name, "sha256": digest, "text": None, "frame_time": None, "logo": None, "custom": True}, indent=1))
        return _thumbnail_state(job_id)

    @app.get("/api/publishing/jobs/{job_id}/thumbnail.jpg", tags=["publishing"])
    def current_thumbnail(job_id: str, guides: int = 0) -> Response:
        package, _, folder = _publishing_context(job_id)
        meta_path = folder / "thumbnail.json"
        if not meta_path.is_file():
            raise HTTPException(status_code=404, detail="no thumbnail yet")
        path = folder / json.loads(meta_path.read_text())["file"]
        if not path.is_file():
            raise HTTPException(status_code=404, detail="thumbnail file is missing")
        if guides and package.request.aspect_ratio == "9:16":
            from io import BytesIO
            from PIL import Image
            from tubeforge.pipeline import thumbnail as thumbs
            buffer = BytesIO()
            thumbs.draw_guides(Image.open(path).convert("RGB"), application_settings.pipeline.shorts_thumbnail).save(buffer, "JPEG", quality=85)
            return Response(buffer.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "no-cache"})
        return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "no-cache", "Content-Disposition": f'inline; filename="thumbnail-{job_id[:8]}.jpg"'})

    @app.get("/api/publishing/status", tags=["publishing"])
    def publishing_worker_status() -> dict[str, object]:
        from tubeforge.pipeline.youtube_quota import YouTubeQuotaLedger
        platforms = sorted(publisher_presence.live_platforms())
        accounts = runtime.accounts.list()
        connected = lambda platform: any(
            item.platform == platform and item.status == "connected" and not item.disabled
            and item.external_account_id and item.last_validated_at for item in accounts
        )
        youtube_quota = YouTubeQuotaLedger(
            runtime.database.session_factory, daily_units=application_settings.pipeline.youtube.daily_quota_units,
            upload_units=application_settings.pipeline.youtube.upload_quota_units,
        ).status()
        youtube_oauth = bool(application_settings.auth.enabled and google_oauth and oauth_store)
        youtube_ready = bool("youtube" in platforms and youtube_oauth and connected("youtube")
                             and youtube_quota["remaining_units"] >= youtube_quota["upload_units"])
        return {
            "worker_online": publisher_presence.is_online(), "platforms": platforms,
            "manual_submission_enabled": youtube_ready,
            "readiness": {
                "youtube": {"worker_live": "youtube" in platforms, "oauth_configured": youtube_oauth,
                            "account_connected": bool(connected("youtube")), "quota": youtube_quota, "ready": youtube_ready,
                            "youtube_api_audited": application_settings.pipeline.youtube.youtube_api_audited,
                            "audit_state": "audited" if application_settings.pipeline.youtube.youtube_api_audited else "audit pending: private only"},
                "instagram": {"worker_live": "instagram" in platforms, "oauth_configured": bool(application_settings.auth.enabled and instagram_oauth and oauth_store),
                              "account_connected": bool(connected("instagram")), "quota": None, "ready": False},
            },
        }

    @app.post("/api/publishing/drafts", status_code=status.HTTP_201_CREATED, tags=["publishing"])
    def create_manual_publish_draft(value: ManualPublishDraftRequest) -> dict[str, object]:
        try:
            if runtime.jobs.get(value.job_id).reference_only:
                raise HTTPException(status_code=409, detail="This reference is read-only and cannot be staged or published.")
            staged_thumbnails: dict[str, Path] = {}
            for metadata in value.destinations.values():
                digest = metadata.get("thumbnail_sha256")
                if digest is not None and digest not in staged_thumbnails:
                    _, _, folder = _publishing_context(value.job_id)
                    meta_path = folder / "thumbnail.json"
                    current = json.loads(meta_path.read_text()) if meta_path.is_file() else {}
                    if current.get("sha256") != digest or not (folder / str(current.get("file"))).is_file():
                        raise ValueError("the thumbnail changed since it was reviewed; reload the Publishing page")
                    staged_thumbnails[digest] = publishing_assets.stage_thumbnail(
                        folder / str(current["file"]), digest,
                    )
            asset = publishing_assets.register_final(value.job_id)
            post = manual_posts.create_draft(asset.id, value.destinations)
        except KeyError as error:
            raise HTTPException(status_code=404, detail="generation not found") from error
        except ValueError as error:
            detail = str(error)
            code = 409 if "already reserved" in detail or "not available" in detail or "stable final" in detail else 422
            raise HTTPException(status_code=code, detail=detail) from error
        except OSError as error:
            raise HTTPException(status_code=409, detail="final video file is unavailable") from error
        return {"id": post.id, "state": post.state, "asset_id": asset.id, "asset_sha256": asset.sha256, "destinations": [{"account_id": item.account_id, "platform": item.platform, "external_account_id": item.external_account_id, "state": item.state} for item in manual_posts.deliveries(post.id)]}

    @app.get("/api/publishing/drafts", tags=["publishing"])
    def list_manual_publish_drafts() -> list[dict[str, object]]:
        posts = []
        for post in manual_posts.list_recent():
            deliveries = manual_posts.deliveries(post.id)
            with runtime.database.session_factory() as session:
                asset = session.get(PublishingAssetRecord, post.asset_id)
                recent_attempts = list(session.scalars(select(DeliveryAttemptRecord).where(
                    DeliveryAttemptRecord.delivery_id.in_([item.id for item in deliveries]),
                ).order_by(DeliveryAttemptRecord.started_at.desc(), DeliveryAttemptRecord.id.desc()).limit(100))) if deliveries else []
                account_rows = list(session.scalars(select(SocialAccountRecord).where(
                    SocialAccountRecord.id.in_([item.account_id for item in deliveries]),
                ))) if deliveries else []
            accounts_by_id = {item.id: item for item in account_rows}
            attempts_by_delivery: dict[str, list[dict[str, object]]] = {item.id: [] for item in deliveries}
            for attempt in recent_attempts:
                attempts_by_delivery[attempt.delivery_id].append({
                    "kind": attempt.kind, "state": attempt.state,
                    "remote_id": attempt.remote_id, "error_message": attempt.error_message,
                    "started_at": _as_ist(attempt.started_at),
                    "finished_at": _as_ist(attempt.finished_at) if attempt.finished_at else None,
                })
            posts.append({
                "id": post.id, "state": post.state, "asset_id": post.asset_id,
                "asset_sha256": asset.sha256 if asset else None,
                "video_url": f"/api/publishing/assets/{post.asset_id}/video",
                "reviewed_identity": manual_posts.review_identity(post.id),
                "dispatch_deadline": json.loads(post.metadata_json).get("dispatch_deadline"),
                "dispatch_preferences": json.loads(post.metadata_json).get("dispatch_preferences"),
                "created_at": _as_ist(post.created_at),
                "submitted_at": _as_ist(post.submitted_at) if post.submitted_at else None,
                "scheduled_for": _as_ist(post.scheduled_at) if post.scheduled_at else None,
                "destinations": [{
                    "id": item.id, "account_id": item.account_id, "platform": item.platform,
                    "external_account_id": item.external_account_id, "state": item.state,
                    "metadata": json.loads(item.metadata_json), "attempt_count": item.attempt_count,
                    "error_message": item.error_message, "remote_id": item.remote_id,
                    "remote_url": item.remote_url,
                    "scheduled_for": _as_ist(item.scheduled_for) if item.scheduled_for else None,
                    "youtube_schedule_audited": item.youtube_schedule_audited,
                    "can_pause_pending": item.state in {"pending", "retry_wait", "container_processing", "container_ready"} and not item.claim_owner and not item.remote_id and not (item.platform == "youtube" and item.remote_session_id),
                    "can_resume_pending": not item.claim_owner and (item.state == "quota_paused" or (item.state == "paused" and not item.remote_id and not (item.platform == "youtube" and item.remote_session_id))),
                    "can_cancel_pending": item.state in {"pending", "retry_wait", "container_processing", "container_ready", "paused"} and not item.claim_owner and not item.remote_id and not (item.platform == "youtube" and item.remote_session_id),
                    "requested_action": item.requested_action,
                    "requested_by": item.requested_by,
                    "requested_at": _as_ist(item.requested_at) if item.requested_at else None,
                    "attempts": attempts_by_delivery[item.id],
                    "can_inspect": item.platform in {"youtube", "instagram"} and item.state == "unknown_outcome" and bool(item.remote_session_id) and not item.remote_id and not item.requested_action,
                    "can_resume": item.platform in {"youtube", "instagram"} and item.state == "unknown_outcome" and bool(item.remote_session_id) and not item.remote_id and not item.requested_action and bool(item.error_message and item.error_message.startswith("remote upload is incomplete")),
                    "can_retry_after_reconnect": item.state == "auth_required" and not item.claim_owner and bool(accounts_by_id.get(item.account_id) and not accounts_by_id[item.account_id].disabled and accounts_by_id[item.account_id].status == "connected" and accounts_by_id[item.account_id].external_account_id == item.external_account_id and accounts_by_id[item.account_id].credential_ciphertext),
                } for item in deliveries],
            })
        return posts

    @app.get("/api/publishing/assets/{asset_id}/video", tags=["publishing"])
    def preview_publishing_asset(asset_id: str) -> FileResponse:
        try:
            path = publishing_assets.preview_path(asset_id)
        except KeyError as error:
            raise HTTPException(status_code=404, detail="publishing video not found") from error
        except (OSError, ValueError) as error:
            raise HTTPException(status_code=410, detail="publishing video is unavailable or changed") from error
        return FileResponse(path, media_type="video/mp4")

    @app.post("/api/publishing/drafts/{post_id}/submit", tags=["publishing"])
    def submit_manual_publish_draft(post_id: str, value: ManualPublishSubmitRequest, request: Request) -> dict[str, object]:
        login_session = runtime.auth.session(request.cookies.get("tubeforge_session"))
        if login_session is None:
            raise HTTPException(status_code=401, detail="Studio sign-in is required")
        supported = publisher_presence.live_platforms() & {"youtube", "instagram"} if runtime.token_cipher else set()
        if not supported:
            raise HTTPException(status_code=503, detail="publisher worker is unavailable")
        try:
            post = manual_posts.submit(post_id, reviewed_identity=value.reviewed_identity, actor=login_session.user_id, supported_platforms=supported)
        except KeyError as error:
            raise HTTPException(status_code=404, detail="publishing draft not found") from error
        except ValueError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        return {"id": post.id, "state": post.state, "reviewed_identity": post.reviewed_identity, "destinations": [{"account_id": item.account_id, "state": item.state} for item in manual_posts.deliveries(post.id)]}

    @app.post("/api/publishing/deliveries/{delivery_id}/actions", tags=["publishing"])
    def request_delivery_action(delivery_id: str, value: DeliveryActionRequest, request: Request) -> dict[str, str]:
        login_session = runtime.auth.session(request.cookies.get("tubeforge_session"))
        if login_session is None:
            raise HTTPException(status_code=401, detail="Studio sign-in is required")
        if not runtime.token_cipher or not publisher_presence.live_platforms() & {"youtube", "instagram"}:
            raise HTTPException(status_code=503, detail="publisher worker is unavailable")
        try:
            if value.action == "retry_after_reconnect":
                resulting_state = delivery_queue.retry_after_reconnect(delivery_id, login_session.user_id)
            else:
                delivery_queue.request_action(delivery_id, value.action, login_session.user_id)
                resulting_state = "pending"
        except KeyError as error:
            raise HTTPException(status_code=404, detail="publishing destination not found") from error
        except ValueError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        return {"delivery_id": delivery_id, "action": value.action, "state": resulting_state}

    def _group_view(group: AccountGroup, connections: list[SocialAccount]) -> dict[str, object]:
        mine = [item for item in connections if item.group_id == group.id and not item.disabled]
        return {"id": group.id, "name": group.name, "category": group.category, "default_description": group.default_description,
                "is_default": any(item.is_default for item in mine),
                "connections": [{"id": item.id, "platform": item.platform, "channel_name": item.display_name, "external_account_id": item.external_account_id, "status": item.status, "is_default": item.is_default, "token_expires_at": item.token_expires_at, "last_validated_at": item.last_validated_at} for item in mine]}

    @app.get("/api/account-groups", tags=["social accounts"])
    def list_account_groups() -> list[dict[str, object]]:
        connections = runtime.accounts.list()
        known = {group.id for group in account_groups.list()}
        orphans = [item for item in connections if (item.group_id is None or item.group_id not in known) and not item.disabled]
        if orphans:
            # A connection made through OAuth without a chosen account gets an account of its own.
            for item in orphans:
                account_groups.create(item.id, name=item.display_name, category=item.category, default_description=item.default_description)
                runtime.accounts.assign_group(item.id, item.id)
            connections = runtime.accounts.list()
        return [_group_view(group, connections) for group in account_groups.list()]

    @app.post("/api/account-groups", status_code=status.HTTP_201_CREATED, tags=["social accounts"])
    def create_account_group(value: AccountGroupRequest) -> dict[str, object]:
        try:
            group = account_groups.create(uuid4().hex, name=value.name, category=value.category, default_description=value.default_description)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        return _group_view(group, [])

    @app.put("/api/account-groups/{group_id}", tags=["social accounts"])
    def update_account_group(group_id: str, value: AccountGroupRequest) -> dict[str, object]:
        try:
            group = account_groups.update(group_id, name=value.name, category=value.category, default_description=value.default_description)
        except KeyError as error:
            raise HTTPException(status_code=404, detail="account not found") from error
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        return _group_view(group, runtime.accounts.list())

    @app.post("/api/account-groups/{group_id}/connections", status_code=status.HTTP_201_CREATED, tags=["social accounts"])
    def add_group_connection(group_id: str, value: AccountConnectionRequest) -> dict[str, object]:
        """Reserve a platform slot under the account; verified connection happens afterwards via OAuth."""
        group = account_groups.get(group_id)
        if group is None:
            raise HTTPException(status_code=404, detail="account not found")
        if any(item.group_id == group_id and item.platform == value.platform and not item.disabled for item in runtime.accounts.list()):
            raise HTTPException(status_code=409, detail=f"this account already has a {value.platform} connection")
        runtime.accounts.create(uuid4().hex, platform=value.platform, display_name=group.name, external_account_id=None, auth_type="oauth", credential_ciphertext=None, scopes=(), capabilities=(), category=group.category, default_description=group.default_description, group_id=group_id)
        return _group_view(group, runtime.accounts.list())

    @app.put("/api/account-groups/{group_id}/default", tags=["social accounts"])
    def set_default_account_group(group_id: str) -> dict[str, object]:
        target = next((item for item in runtime.accounts.list() if item.group_id == group_id and not item.disabled), None)
        if target is None:
            raise HTTPException(status_code=404, detail="account has no connection to make default")
        runtime.accounts.set_default(target.id)
        return {"id": group_id, "is_default": True}

    @app.post("/api/social-accounts", status_code=status.HTTP_201_CREATED, tags=["social accounts"])
    def create_social_account(value: SocialAccountCreateRequest) -> dict[str, object]:
        # This endpoint creates a visible placeholder only. A browser-supplied
        # token or claimed remote ID cannot prove account ownership and must
        # never create a "connected" publishing destination.
        try:
            account = runtime.accounts.create(uuid4().hex, platform=value.platform, display_name=value.display_name, external_account_id=None, auth_type=value.auth_type, credential_ciphertext=None, scopes=(), capabilities=(), category=value.category, default_description=value.default_description)
            account_groups.create(account.id, name=value.display_name, category=value.category, default_description=value.default_description)
            runtime.accounts.assign_group(account.id, account.id)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        return {"id": account.id, "platform": account.platform, "display_name": account.display_name, "category": account.category, "default_description": account.default_description, "status": account.status, "capabilities": account.capabilities}

    @app.put("/api/social-accounts/{account_id}/profile", tags=["social accounts"])
    def update_social_account_profile(account_id: str, value: SocialAccountProfileRequest) -> dict[str, object]:
        try:
            account = runtime.accounts.update_profile(account_id, display_name=value.display_name, category=value.category, default_description=value.default_description)
        except KeyError as error:
            raise HTTPException(status_code=404, detail="account not found") from error
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        return {"id": account.id, "platform": account.platform, "display_name": account.display_name, "category": account.category, "default_description": account.default_description, "status": account.status}

    @app.put("/api/social-accounts/{account_id}/default", tags=["social accounts"])
    def set_default_social_account(account_id: str) -> dict[str, object]:
        try:
            account = runtime.accounts.set_default(account_id)
        except KeyError as error:
            raise HTTPException(status_code=404, detail="account not found") from error
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        return {"id": account.id, "is_default": account.is_default}

    @app.post("/api/social-accounts/{account_id}/disable", tags=["social accounts"])
    def disable_social_account(account_id: str) -> Response:
        try: runtime.accounts.disable(account_id)
        except KeyError as error: raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="account not found") from error
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.get("/api/topics", tags=["topics"])
    def list_topics(status_filter: str | None = None, account_id: str | None = None, unassigned: bool = False, queue_overview: bool = False) -> list[dict[str, object]]:
        if account_id is not None and unassigned:
            raise HTTPException(status_code=422, detail="choose an account or unassigned topics")
        topics = runtime.topics.list(status=status_filter, limit=None if queue_overview else 200, **({"account_id": None if unassigned else account_id} if unassigned or account_id is not None else {}))
        result = []
        for item in topics:
            job_state = None
            if item.generation_job_id:
                try:
                    job_state = runtime.jobs.get(item.generation_job_id).state.value
                except KeyError:
                    pass
            result.append({"id": item.id, "title": item.title, "notes": item.notes, "priority": item.priority, "status": item.status, "generation_job_id": item.generation_job_id, "job_state": job_state, "attempts": item.attempts, "account_id": item.account_id})
        return result

    @app.post("/api/schedules", status_code=status.HTTP_201_CREATED, tags=["schedules"])
    def create_schedule(value: ScheduleCreateRequest) -> dict[str, object]:
        try:
            destination_ids, _ = schedule_destination_options(value.options)
            options = dict(value.options)
            if value.account_id is not None:
                if destination_ids and destination_ids != (value.account_id,):
                    raise ValueError("account schedule must target only its own account")
                options["destination_account_ids"] = [value.account_id]
                destination_ids = (value.account_id,)
            available = {account.id for account in runtime.accounts.list() if not account.disabled}
            if any(account_id not in available for account_id in destination_ids):
                raise ValueError("selected destination account is missing or disabled")
            schedule = runtime.schedules.create(uuid4().hex, name=value.name, cron=value.cron, timezone=value.timezone, next_run_at=next_run(value.cron, value.timezone, datetime.now(UTC)), options=options, account_id=value.account_id)
        except (ValueError, KeyError) as error:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"invalid schedule: {error}") from error
        return {"id": schedule.id, "name": schedule.name, "next_run_at": schedule.next_run_at, "account_id": schedule.account_id}

    @app.get("/api/schedules", tags=["schedules"])
    def list_schedules(account_id: str | None = None, unassigned: bool = False) -> list[dict[str, object]]:
        if account_id is not None and unassigned:
            raise HTTPException(status_code=422, detail="choose an account or unassigned schedules")
        schedules = runtime.schedules.list()
        if unassigned or account_id is not None:
            schedules = [item for item in schedules if item.account_id == (None if unassigned else account_id)]
        return [{"id": item.id, "name": item.name, "cron": item.cron, "timezone": item.timezone, "enabled": item.enabled, "next_run_at": item.next_run_at, "last_run_at": item.last_run_at, "options": item.options, "account_id": item.account_id} for item in schedules]

    @app.post("/api/schedules/{schedule_id}/run", tags=["schedules"])
    def run_schedule(schedule_id: str) -> dict[str, object]:
        schedule = next((item for item in runtime.schedules.list() if item.id == schedule_id), None)
        if schedule is None: raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="schedule not found")
        return runtime.scheduler.run(schedule, run_key=f"manual-{uuid4().hex}")

    from tubeforge.db.script_routing import ScriptRoutingRepository
    routing_policy = ScriptRoutingRepository(runtime.database.session_factory, claude_enabled=application_settings.pipeline.claude.enabled)

    @app.get('/api/script-routing', tags=['videos'])
    def get_script_routing():
        return routing_policy.get()

    @app.put('/api/script-routing', tags=['videos'])
    def save_script_routing(value: ScriptRoutingPolicyRequest, request: Request):
        auth_session = runtime.auth.session(request.cookies.get('tubeforge_session'))
        actor = (runtime.auth.username_for(auth_session.user_id) or str(auth_session.user_id)) if auth_session else 'local-operator'
        try:
            return routing_policy.save(**value.model_dump(), actor=actor)
        except ValueError as error:
            raise HTTPException(409, detail=str(error)) from error

    from tubeforge.api.batch import register_batch_routes
    def batch_request(short):
        from tubeforge.scheduling.batch_requests import build_batch_request
        return routing_policy.apply(build_batch_request(short, application_settings))
    runtime.scheduler.batch_request_factory = batch_request
    register_batch_routes(app, runtime, batch_request)
    from tubeforge.api.story_profiles import register_story_profile_routes
    register_story_profile_routes(app, runtime)
    from tubeforge.api.style_presets import register_style_preset_routes
    register_style_preset_routes(app, runtime)
    from tubeforge.api.batch_queue import register_batch_queue_routes
    from tubeforge.api.batch_schedule import register_batch_schedule_routes
    register_batch_queue_routes(app, runtime)
    register_batch_schedule_routes(app, runtime)
    from tubeforge.api.publishing_schedule import register_publishing_schedule_routes
    register_publishing_schedule_routes(app, runtime, publisher_presence, manual_posts, delivery_queue)
    from tubeforge.api.runtime_settings import register_settings_routes
    register_settings_routes(app, runtime)
    from tubeforge.api.watermark_ui import register_watermark_routes
    register_watermark_routes(app, runtime)
    from tubeforge.api.image_library import register_image_library_routes
    register_image_library_routes(app, runtime)
    from tubeforge.api.plans_hub import register_plans_routes
    register_plans_routes(app, runtime)
    from tubeforge.api.telemetry_ui import register_telemetry_routes
    register_telemetry_routes(app, runtime)
    from tubeforge.api.publishing_control_ui import register_publishing_control_routes
    register_publishing_control_routes(app, runtime, application_settings)
    from tubeforge.api.reference_intake import register_reference_routes
    register_reference_routes(app, runtime, application_settings, routing_policy)
    from tubeforge.api.long_form import register_long_form_routes
    register_long_form_routes(app, runtime, application_settings)

    @app.post("/api/jobs", status_code=status.HTTP_201_CREATED, tags=["jobs"])
    def create_job(request: ContentRequest) -> dict[str, object]:
        """Create a durable job; a separate worker advances it."""
        _reject_retired_format(request, application_settings)
        try:
            request = routing_policy.apply(request, enforce_current=True)
        except ValueError as error:
            raise HTTPException(422, detail=str(error)) from error
        job = runtime.jobs.create(uuid4().hex, request)
        runtime.events.append(job.id, "job_created", topic=job.request.topic, review_mode=job.request.review_mode)
        return _job_payload(job)

    @app.post("/api/videos", status_code=status.HTTP_201_CREATED, tags=["videos"])
    def create_video(brief: VideoBriefRequest) -> dict[str, object]:
        available_music = runtime.orchestrator.music_catalog.names() if runtime.orchestrator.music_catalog else set()
        try:
            video_request = _video_request(brief, application_settings, available_music=available_music)
            video_request = routing_policy.apply(video_request, enforce_current=True, preferred_model=brief.script_model)
            _reject_retired_format(video_request, application_settings)
            job = runtime.jobs.create(uuid4().hex, video_request, destination_account_ids=brief.destination_account_ids, video_description=brief.description)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        runtime.events.append(job.id, "job_created", topic=job.request.topic, review_mode=job.request.review_mode)
        if job.request.script_fit_notes:
            runtime.events.append(job.id, "script_fitted", notes=list(job.request.script_fit_notes), exact_script=True)
        return {**_job_payload(job), "video_description": runtime.jobs.video_description(job.id), "destination_intents": runtime.jobs.destination_intents(job.id), "watch_url": f"/api/jobs/{job.id}/artifacts/final"}

    def make_source_clip_job(brief: SourceClipRequest) -> dict[str, object]:
        if not application_settings.pipeline.source_clips.enabled:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="source clipping is disabled")
        job = runtime.jobs.create(uuid4().hex, _source_clip_request(brief))
        runtime.events.append(job.id, "source_clip_job_created", source_url=str(job.request.source_url), clip_count=job.request.clip_count)
        return {**_job_payload(job), "watch_url": f"/api/jobs/{job.id}/artifacts/final"}

    @app.post("/api/source-clips", status_code=status.HTTP_201_CREATED, tags=["videos"])
    def create_source_clips(brief: SourceClipRequest) -> dict[str, object]:
        return make_source_clip_job(brief)

    from tubeforge.api.clips_ui import register_clips_routes
    from tubeforge.api.clip_presets_api import register_clip_preset_routes
    from tubeforge.pipeline.clip_presets import PresetError, PresetService
    preset_service = PresetService(runtime.database.session_factory)

    def make_preset_clip_job(body, owner: str) -> dict[str, object]:
        """The Clips form's creator: resolves the preset, then creates the job and its frozen snapshot in one transaction."""
        if not application_settings.pipeline.source_clips.enabled:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="source clipping is disabled")
        explicit = {name: getattr(body, name) for name in ("clip_count", "max_duration_seconds", "captions_enabled", "guidance") if name in body.model_fields_set}

        def build(inputs: dict[str, object]) -> ContentRequest:
            return _source_clip_request(SourceClipRequest(source_url=body.source_url, start_seconds=body.start_seconds, length_minutes=body.length_minutes, **inputs))
        try:
            job, snapshot = preset_service.create_job(owner, runtime.jobs, uuid4().hex, body.preset_id, body.preset_version, explicit, build)
        except PresetError as error:
            raise HTTPException(status_code=error.status, detail=str(error)) from error
        runtime.events.append(job.id, "source_clip_job_created", source_url=str(job.request.source_url), clip_count=job.request.clip_count, preset_id=body.preset_id, preset_version=body.preset_version, actor=owner)
        return {**_job_payload(job), "watch_url": f"/api/jobs/{job.id}/artifacts/final", "preset": snapshot}

    def clip_copy(job_id: str, package=None) -> dict[str, object]:
        """Generated clip copy with the frozen preset template and this clip's own override applied (no render, no model call)."""
        package = package or _publishing_context(job_id)[0]
        info = package.clip_info
        job = runtime.jobs.get(job_id)
        parent = (job.request.clip_of or "").split(":")[0] or None
        variables = {"clip_title": str(info.get("title") or ""), "clip_description": str(info.get("description") or ""), "clip_duration": str(int(round(package.clip_duration)))}
        return preset_service.effective_copy(job_id, parent, {"title": str(info.get("title") or "")[:100], "description": str(info.get("description") or ""), "tags": list(info.get("tags") or [])[:30]}, variables)

    register_clips_routes(app, runtime, make_preset_clip_job)
    register_clip_preset_routes(app, runtime, preset_service, clip_copy)
    from tubeforge.api.clip_uploads import register_clip_upload_routes
    register_clip_upload_routes(app, runtime, application_settings)
    from tubeforge.api.live_clips import register_live_routes
    register_live_routes(app, runtime, application_settings)
    from tubeforge.api.clip_budget import register_clip_budget_routes
    register_clip_budget_routes(app, runtime)
    from tubeforge.api.clip_outcomes import register_clip_outcome_routes
    register_clip_outcome_routes(app, runtime)
    from tubeforge.api.clip_exports import register_clip_export_routes
    register_clip_export_routes(app, runtime, application_settings)
    register_design_assets(app)

    def legacy_video_form() -> str:
        return """<!doctype html><meta name=viewport content='width=device-width,initial-scale=1'><title>TubeForge</title><style>*{box-sizing:border-box}body{font:16px system-ui;max-width:760px;margin:20px auto;padding:0 14px;background:#101827;color:#e6edf3;overflow-x:hidden}label{display:block;margin:10px 0}input:not([type=checkbox]),textarea,select,button{font:inherit;padding:9px;margin-top:4px;width:100%;max-width:100%;border-radius:6px;border:1px solid #334155;background:#fff;color:#0f172a}textarea{min-height:88px;resize:vertical}input[type=checkbox]{width:auto;margin-right:7px}button{background:#38bdf8;border:0;color:#06233a;font-weight:700;cursor:pointer}.job{background:#172033;margin:10px 0;padding:12px;border-radius:8px;overflow-wrap:anywhere}.state{color:#7dd3fc}.actions{display:flex;gap:8px;flex-wrap:wrap;margin-top:9px}.actions button{width:auto;margin:0;padding:7px 10px}.danger{background:#fda4af}a{color:#7dd3fc}video{display:block;width:100%;max-width:100%;margin-top:10px;border-radius:6px;background:#000}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style><h1>TubeForge</h1><p>Create, review, and track local video generations.</p><form id=f><label>Title<input name=title required></label><label>Notes<textarea name=notes required placeholder='One point per line'></textarea></label><label>Duration (seconds)<input name=duration_seconds type=number value=60 min=30></label><label><input name=captions_enabled type=checkbox checked> Captions</label><label>Review<select name=review_mode><option value=manual>Manual: approve script and preview</option><option value=auto>Auto render</option></select></label><button>Create video</button></form><pre id=o></pre><h2>Generations</h2><div id=jobs>Loading…</div><script>const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));async function refresh(){let r=await fetch('/api/jobs');let j=await r.json();jobs.innerHTML=j.map(x=>{let a=x.artifacts||[],preview=a.includes('preview'),final=a.includes('final'),actions=(x.state==='script_approval_required'?`<button onclick=approve('${x.id}','script')>Approve script</button>`:'')+(x.state==='preview_ready'?`<button onclick=approve('${x.id}','preview')>Approve preview</button>`:'')+(x.deletable?`<button class=danger onclick=removeJob('${x.id}')>Delete</button>`:'');let media=final?`<video controls preload=metadata src='/api/jobs/${x.id}/artifacts/final'></video>`:preview?`<video controls preload=metadata src='/api/jobs/${x.id}/artifacts/preview'></video>`:'';return `<div class=job><b>${esc(x.topic)}</b><br><span class=state>${esc(x.state)}</span>${x.failure_message?'<br>'+esc(x.failure_message):''}${media}<div class=actions>${actions}</div></div>`}).join('')||'No generations yet.'}async function approve(id,gate){await fetch(`/api/jobs/${id}/approvals/${gate}`,{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({status:'approved',actor:'local-dashboard',reviewed_identity:gate==='script'?(window.__reviewedScripts||{})[id]:undefined})});refresh()}async function removeJob(id){if(confirm('Delete this generation and its local files?')){let r=await fetch(`/api/jobs/${id}`,{method:'DELETE'});if(!r.ok)alert(await r.text());refresh()}}f.onsubmit=async e=>{e.preventDefault();let d=new FormData(f),b={title:d.get('title'),notes:d.get('notes').split('\\n').filter(Boolean),duration_seconds:+d.get('duration_seconds'),captions_enabled:d.has('captions_enabled'),review_mode:d.get('review_mode')};let r=await fetch('/api/videos',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(b)});o.textContent=await r.text();refresh()};refresh();setInterval(refresh,3000)</script>"""

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def video_form(request: Request) -> str:
        # Keep JavaScript newline escapes literal inside the Python HTML string.
        # Without this normalization Python turns them into raw line breaks in
        # quoted JavaScript strings, which prevents the whole script from parsing.
        source_controls = """<script>
        (() => {
          // Persisted timestamps are serialized as IST; format them explicitly
          // too, so every browser shows the same operator-facing timezone.
          Date.prototype.toLocaleString = function(){return new Intl.DateTimeFormat('en-IN',{timeZone:'Asia/Kolkata',year:'numeric',month:'short',day:'numeric',hour:'numeric',minute:'2-digit',second:'2-digit',hour12:true}).format(this)+' IST';};
          const form = document.querySelector('#createForm');
          if (!form) return;
          const presetLabel=document.createElement('label'); presetLabel.textContent='Format preset';
          const presetSelect=document.createElement('select'); presetSelect.name='preset'; presetSelect.id='presetSelect';
          presetSelect.append(Object.assign(document.createElement('option'),{value:'',textContent:'Loading formats…'}));
          presetLabel.append(presetSelect); form.insertBefore(presetLabel,form.querySelector('[name=duration_seconds]').closest('label'));
          fetch('/api/presets').then(response=>response.ok?response.json():[]).then(presets=>{presetSelect.replaceChildren();presets.forEach(preset=>{const option=document.createElement('option');option.value=preset.name;option.textContent=preset.label;Object.assign(option.dataset,{duration:preset.duration_seconds,min:preset.minimum_duration_seconds,max:preset.maximum_duration_seconds,aspect:preset.aspect_ratio});presetSelect.append(option);});presetSelect.value=(presets.find(value=>value.default)||presets[0]||{}).name||'';presetSelect.onchange=()=>{const option=presetSelect.selectedOptions[0],duration=form.querySelector('[name=duration_seconds]');if(!option)return;duration.value=option.dataset.duration;duration.min=option.dataset.min;duration.max=option.dataset.max;};presetSelect.onchange();});
          const visualLabel=document.createElement('label'); visualLabel.textContent='Visuals';
          const visualSelect=document.createElement('select'); visualSelect.name='visual_source'; visualSelect.id='visualSource';
          visualSelect.append(Object.assign(document.createElement('option'),{value:'generated',textContent:'Generate local scene art'}),Object.assign(document.createElement('option'),{value:'stock',textContent:'Rights-safe stock (Wikimedia Commons; local fallback if unavailable)'}));
          const visualHelp=document.createElement('span'); visualHelp.className='sub'; visualHelp.textContent='Google Image results are not used: a search result does not prove reuse rights.'; visualLabel.append(visualSelect,visualHelp);
          form.insertBefore(visualLabel, form.querySelector('[name=duration_seconds]').closest('label'));
          const channelLabel=document.createElement('label');channelLabel.textContent='Channel voice profile';
          const channelSelect=document.createElement('select');channelSelect.name='channel_identity';channelSelect.disabled=true;
          channelSelect.append(Object.assign(document.createElement('option'),{value:'',textContent:'Loading profiles…'}));channelLabel.append(channelSelect);form.insertBefore(channelLabel,presetLabel);
          fetch('/api/content-profiles').then(async response=>{if(!response.ok)throw Error();const data=await response.json();channelSelect.replaceChildren();data.profiles.forEach(profile=>channelSelect.append(Object.assign(document.createElement('option'),{value:profile.identity,textContent:profile.identity+(profile.uses_default?' (default voice)':'')})));channelSelect.value=data.default_identity;channelSelect.disabled=false;}).catch(()=>{channelSelect.replaceChildren(Object.assign(document.createElement('option'),{value:'',textContent:'Configured default (profile list unavailable)'}));});
          const ownerLabel=document.createElement('label');ownerLabel.textContent='Writer for this video (automatic mode: preferred writer)';
          const ownerSelect=document.createElement('select');ownerSelect.name='script_model';ownerSelect.id='scriptModel';
          ownerSelect.append(Object.assign(document.createElement('option'),{value:'',textContent:'Loading models…'}));ownerLabel.append(ownerSelect);form.insertBefore(ownerLabel,presetLabel);
          /* SCRIPT_ROUTING_CONTROLS */
          const endingLabel=document.createElement('label');endingLabel.textContent='How the video ends';
          const endingSelect=document.createElement('select');endingSelect.name='ending';endingSelect.id='videoEnding';
          [['loop','Loop: the last line flows back into the first (better retention)'],['debate','Debate: close on a question that starts an argument in the comments']].forEach(([value,text])=>endingSelect.append(Object.assign(document.createElement('option'),{value,textContent:text})));
          const endingHelp=document.createElement('span');endingHelp.className='sub';endingHelp.textContent='Applies to 9:16 Shorts. Neither asks viewers to follow or subscribe.';endingLabel.append(endingSelect,endingHelp);form.insertBefore(endingLabel,presetLabel);
          const styleLabel=document.createElement('label');styleLabel.textContent='Video style';
          const styleSelect=document.createElement('select');styleSelect.name='video_style';styleSelect.id='videoStyle';
          [['classic','Classic: one card per scene (the original look)'],['story','Story: big headline and a purpose-built picture per scene']].forEach(([value,text])=>styleSelect.append(Object.assign(document.createElement('option'),{value,textContent:text})));
          const styleHelp=document.createElement('span');styleHelp.className='sub';styleHelp.textContent='Applies to 9:16 Shorts. Story needs the HyperFrames renderer to be installed on the worker.';styleLabel.append(styleSelect,styleHelp);form.insertBefore(styleLabel,presetLabel);
          const intentField=document.createElement('fieldset');intentField.id='videoDestinationIntent';intentField.style.marginTop='18px';
          intentField.style.minWidth='0';intentField.style.border='1px solid var(--tf-line)';intentField.style.borderRadius='9px';intentField.style.padding='14px';
          const intentLegend=document.createElement('legend');intentLegend.textContent='Where this video should go';
          const intentHelp=document.createElement('p');intentHelp.className='sub';intentHelp.textContent='Choose exact local account profiles. This saves a plan with the video; no upload or online connection starts.';
          const intentAccounts=document.createElement('div');intentAccounts.id='videoIntentAccounts';intentAccounts.textContent='Loading account profiles…';
          const descriptionLabel=document.createElement('label');descriptionLabel.textContent='Video description (optional)';
          const descriptionInput=document.createElement('textarea');descriptionInput.id='videoDescription';descriptionInput.maxLength=5000;descriptionInput.placeholder='Leave blank to use each selected account’s default description';descriptionLabel.append(descriptionInput);
          intentField.append(intentLegend,intentHelp,intentAccounts,descriptionLabel);
          form.querySelector('button[type="submit"]').before(intentField);
          let accountChoicesLoaded=false;
          async function loadIntentAccounts(){const selected=new Set([...intentAccounts.querySelectorAll('input[type="checkbox"]:checked')].map(item=>item.value));try{const response=await fetch('/api/social-accounts');if(!response.ok)throw Error();const accounts=(await response.json()).filter(account=>!account.disabled);intentAccounts.replaceChildren();if(!accounts.length){intentAccounts.textContent='No account profiles yet. Add one in Accounts, or create this video without a destination.';return;}let lastGroup=null,gKids=[],gMasterNow=null;accounts.sort((a,b)=>(a.group_name||'').localeCompare(b.group_name||'')||a.platform.localeCompare(b.platform));for(const account of accounts){if(account.group_id!==lastGroup){lastGroup=account.group_id;gKids=[];const gMaster=document.createElement('input');gMaster.type='checkbox';gMaster.setAttribute('aria-label','Plan every connected platform of '+account.group_name);const heading=document.createElement('label');heading.className='checkbox';heading.style.fontWeight='600';heading.style.marginTop='8px';heading.append(gMaster,document.createTextNode(account.group_name+' (all platforms)'));const mine=gKids;gMaster.onchange=()=>mine.forEach(item=>{item.checked=gMaster.checked;item.defaultChecked=item.checked;});gMasterNow=gMaster;intentAccounts.append(heading);}const label=document.createElement('label');label.className='checkbox';const check=document.createElement('input');check.type='checkbox';check.value=account.id;check.checked=accountChoicesLoaded?selected.has(account.id):account.is_default;check.defaultChecked=check.checked;check.setAttribute('aria-label','Plan for '+account.group_name+' on '+account.platform);const details=document.createElement('span');details.textContent=account.platform+(account.external_account_id?' · '+account.display_name:'')+' ('+(account.status==='unconfigured'?'not connected':account.status.replaceAll('_',' '))+')'+(account.is_default?' · default':'');label.append(check,details);label.style.marginLeft='22px';gKids.push(check);const mm=gMasterNow,kk=gKids;check.addEventListener('change',()=>{mm.checked=kk.every(item=>item.checked);});intentAccounts.append(label);}accountChoicesLoaded=true;}catch(_){if(intentAccounts.textContent==='Loading account profiles…')intentAccounts.textContent='Could not load account profiles. Reload before selecting destinations.';}}
          window.addEventListener('tubeforge:default-changed',()=>{accountChoicesLoaded=false;});window.addEventListener('tubeforge:accounts-changed',loadIntentAccounts);loadIntentAccounts();
          const originalFetch=window.fetch;
          window.fetch=(url, init={})=>{if(String(url)==='/api/videos'&&init.body){try{const body=JSON.parse(init.body);body.script_model=ownerSelect.value||null;body.ending=endingSelect.value||'loop';body.video_style=styleSelect.value||'classic';body.visual_source=visualSelect.value;body.preset=presetSelect.value;body.channel_identity=channelSelect.value||null;body.music_track=document.querySelector('#musicSelect')?.value||null;body.destination_account_ids=[...intentAccounts.querySelectorAll('input[type="checkbox"]:checked')].map(item=>item.value);body.description=descriptionInput.value.trim()||null;init={...init,body:JSON.stringify(body)};}catch(_){}}return originalFetch(url,init);};
          const panel = document.createElement('fieldset');
          panel.id = 'clipsLink'; panel.style.marginTop = '18px'; panel.style.border = '1px solid var(--tf-line)'; panel.style.borderRadius = '9px';
          panel.innerHTML = '<legend>Clip an existing video</legend><p class="sub">Clips have their own page: pick the best moments of a long video and review each one.</p><a class="button secondary" href="/clips">Open Clips</a>';
          form.append(panel);
          const voiceLabel=document.createElement('label'); voiceLabel.textContent='Narrator voice';
          const voiceSelect=document.createElement('select'); voiceSelect.name='voice_id'; voiceSelect.id='voiceSelect';
          const voicePreview=document.createElement('button'); voicePreview.type='button'; voicePreview.className='small secondary'; voicePreview.textContent='Preview voice'; voicePreview.style.marginTop='8px';
          const previewStatus=document.createElement('span'); previewStatus.className='sub'; previewStatus.style.marginLeft='8px'; previewStatus.setAttribute('aria-live','polite');
          voiceSelect.append(Object.assign(document.createElement('option'),{value:'',textContent:'Default local voice'})); voiceLabel.append(voiceSelect,voicePreview,previewStatus);
          form.querySelector('button[type="submit"]').before(voiceLabel);
          const voiceScope=document.createElement('select');voiceScope.id='voicePreviewProfile';voiceScope.setAttribute('aria-label','Voice sample pipeline');voiceScope.append(new Option('Configured Studio voices','standard'),new Option('Hindi Kahani samples','kahani'));voiceScope.hidden=location.hash!=='#media';voiceLabel.prepend(voiceScope);let standardVoice='',voiceLoad=0;
          async function loadVoiceChoices(scope,selected=''){const version=++voiceLoad;const response=await fetch('/api/voices?profile='+encodeURIComponent(scope));if(!response.ok){previewStatus.textContent='Could not load local voice choices.';return;}const voices=await response.json();if(version!==voiceLoad)return;voiceSelect.replaceChildren(new Option(scope==='kahani'?'Choose a Hindi voice sample':'Default local voice',''));for(const voice of voices)voiceSelect.append(new Option(voice.label+(voice.provider==='kokoro'?' — natural':''),voice.id));voiceSelect.value=selected;if(!voices.length)previewStatus.textContent='No local voices configured for this pipeline.';}
          voiceSelect.addEventListener('change',()=>{if(voiceScope.value==='standard')standardVoice=voiceSelect.value;});
          voiceScope.onchange=()=>{previewStatus.textContent=voiceScope.value==='kahani'?'Hindi samples are for the Kahani profile in Batch plans.':'';loadVoiceChoices(voiceScope.value,voiceScope.value==='standard'?standardVoice:'');};
          window.addEventListener('hashchange',()=>{voiceScope.hidden=location.hash!=='#media';if(voiceScope.hidden&&voiceScope.value!=='standard'){voiceScope.value='standard';previewStatus.textContent='';loadVoiceChoices('standard',standardVoice);}});
          loadVoiceChoices('standard');
          const musicLabel=document.createElement('label');musicLabel.textContent='Background music';const musicSelect=document.createElement('select');musicSelect.name='music_track';musicSelect.id='musicSelect';musicLabel.append(musicSelect);
          const musicPreviewRow=document.createElement('div');musicPreviewRow.style.marginTop='8px';musicPreviewRow.style.display='flex';musicPreviewRow.style.flexWrap='wrap';musicPreviewRow.style.gap='8px';const musicPreviewButton=Object.assign(document.createElement('button'),{type:'button',id:'musicPreviewButton',className:'secondary',textContent:'▶ Preview'});const musicPreviewAudio=Object.assign(document.createElement('audio'),{id:'musicPreviewAudio',controls:true});musicPreviewAudio.style.display='none';musicPreviewAudio.style.verticalAlign='middle';musicPreviewAudio.style.maxWidth='100%';musicPreviewRow.append(musicPreviewButton,musicPreviewAudio);musicLabel.append(musicPreviewRow);
          form.querySelector('button[type="submit"]').before(musicLabel);
          let musicIndex={};
          function updateMusicPreviewButton(){const track=musicIndex[musicSelect.value];const previewable=track&&track.previewable;musicPreviewButton.disabled=!previewable;musicPreviewButton.title=previewable?'Listen to this track before you pick it':'Nothing to preview — '+(track?track.license_name:'');musicPreviewAudio.style.display='none';musicPreviewAudio.pause();musicPreviewAudio.removeAttribute('src');}
          musicSelect.onchange=updateMusicPreviewButton;
          musicPreviewButton.onclick=()=>{const track=musicIndex[musicSelect.value];if(!track||!track.previewable)return;musicPreviewAudio.src='/api/music/'+encodeURIComponent(track.name)+'/preview';musicPreviewAudio.style.display='inline-block';musicPreviewAudio.play();};
          async function loadMusic(){const response=await fetch('/api/music');if(!response.ok)return;const selected=musicSelect.value;const tracks=await response.json();musicIndex=Object.fromEntries(tracks.map(track=>[track.name,track]));musicSelect.replaceChildren(...tracks.map(track=>Object.assign(document.createElement('option'),{value:track.name,textContent:track.name+' — '+(track.license_name||'Rights not recorded')+(track.attribution_required?' (credit required)':'')})));if(selected&&musicIndex[selected])musicSelect.value=selected;updateMusicPreviewButton();}
          loadMusic();
          const musicPanel=document.createElement('fieldset');musicPanel.style.marginTop='18px';musicPanel.style.border='1px solid var(--tf-line)';musicPanel.style.borderRadius='9px';musicPanel.innerHTML='<legend>Add music</legend><p class="sub">Source and rights details are optional; unknown rights are shown as not recorded.</p><label>Track name<input id="musicName" maxlength="200"></label><label>Audio file<input id="musicFile" type="file" accept="audio/*"></label><label>Source URL (optional)<input id="musicSource" type="url" placeholder="https://…"></label><label>Licence name (optional)<input id="musicLicenseName" placeholder="e.g. CC BY 4.0"></label><label>Licence terms URL (optional)<input id="musicLicenseUrl" type="url" placeholder="https://…"></label><label class="checkbox"><input id="musicAttributionRequired" type="checkbox"> Attribution is required</label><label>Attribution text<textarea id="musicAttribution" placeholder="Creator and required credit line"></textarea></label><button id="musicUpload" type="button" class="secondary">Upload track</button><div id="musicStatus" class="notice" role="status"></div>';
          form.append(musicPanel);
          document.querySelector('#musicUpload').onclick=async()=>{const file=document.querySelector('#musicFile').files[0],status=document.querySelector('#musicStatus');if(!file){status.textContent='Choose an audio file.';return;}const query=new URLSearchParams({name:document.querySelector('#musicName').value,filename:file.name,source_url:document.querySelector('#musicSource').value,license_name:document.querySelector('#musicLicenseName').value,license_url:document.querySelector('#musicLicenseUrl').value,attribution_required:String(document.querySelector('#musicAttributionRequired').checked),attribution:document.querySelector('#musicAttribution').value});status.textContent='Validating and uploading…';const response=await fetch('/api/music?'+query,{method:'POST',headers:{'content-type':'application/octet-stream'},body:file});const data=response.ok?await response.json():null;status.textContent=response.ok?'Track added to the catalog.':'Could not add track: '+await response.text();if(data){await loadMusic();musicSelect.value=data.name;updateMusicPreviewButton();}};
          voicePreview.onclick=async()=>{const voice=voiceSelect.value;if(!voice){previewStatus.textContent='Choose a voice first.';return;}voicePreview.disabled=true;voicePreview.textContent='Loading preview…';previewStatus.textContent='';try{const audio=new Audio(`/api/voices/${encodeURIComponent(voice)}/preview`);await audio.play();previewStatus.textContent='Playing local sample.';audio.onended=()=>previewStatus.textContent='';audio.onerror=()=>previewStatus.textContent='Voice preview could not be played.';}catch(_){previewStatus.textContent='Voice preview could not be loaded.';}finally{voicePreview.disabled=false;voicePreview.textContent='Preview voice';}};
        })();
        </script>"""
        operations_controls = SCHEDULING_SCRIPT
        account_controls = """<script>
        (() => {
          const shell=document.querySelector('.shell'); if(!shell)return;
          const PLATFORMS=[['youtube','YouTube'],['instagram','Instagram']];
          const ready={youtube:false,instagram:false};
          const panel=document.createElement('section');panel.className='panel';panel.style.marginTop='18px';
          const title=document.createElement('h2');title.textContent='Publishing accounts';
          const note=document.createElement('p');note.className='sub';note.textContent='An account is a person or brand. Add the platforms it publishes to underneath it; each platform needs its own verified connection before anything can be delivered.';
          const form=document.createElement('form');form.id='accountProfileForm';
          form.innerHTML='<fieldset><legend>Add account</legend><label>Account name<input name="name" maxlength="200" required placeholder="Example Creator"></label><label>Category<input name="category" maxlength="100" required placeholder="Tech"></label><label>Default video description<textarea name="default_description" maxlength="5000" placeholder="Used when a video has no custom description"></textarea></label><button type="submit" class="small secondary">Create account</button><div id="accountProfileStatus" role="status" aria-live="polite"></div></fieldset>';
          const field=form.querySelector('fieldset');field.style.minWidth='0';field.style.marginTop='14px';field.style.border='1px solid var(--tf-line)';field.style.borderRadius='9px';field.style.padding='14px';
          const setup=document.createElement('div');setup.className='sub';setup.setAttribute('role','status');setup.textContent='Checking connection setup…';
          const list=document.createElement('div');list.className='muted';list.setAttribute('aria-live','polite');list.textContent='Loading accounts…';
          panel.append(title,note,form,setup,list);shell.append(panel);
          Promise.all(PLATFORMS.map(([key])=>fetch('/api/oauth/'+key+'/status').then(r=>r.json()).catch(()=>({configured:false,reason:'could not check'})))).then(results=>{const notes=[];PLATFORMS.forEach(([key,label],index)=>{ready[key]=Boolean(results[index].configured);if(!ready[key])notes.push(label+' connection is not set up on this server.');});setup.textContent=notes.length?notes.join(' '):'YouTube and Instagram authorization are ready. Instagram needs a Professional (Business or Creator) account.';loadAccounts();});
          const changed=()=>{window.dispatchEvent(new Event('tubeforge:accounts-changed'));return loadAccounts();};
          async function call(url,method,body){const response=await fetch(url,{method,headers:{'content-type':'application/json'},body:body?JSON.stringify(body):undefined});if(!response.ok)throw Error(await response.text());return response.json();}
          async function connectPlatform(group,platform,connection,feedback){feedback.textContent='Starting authorization…';try{let id=connection&&connection.id;if(!id){const updated=await call('/api/account-groups/'+encodeURIComponent(group.id)+'/connections','POST',{platform});id=updated.connections.find(item=>item.platform===platform).id;}const result=await call('/api/oauth/'+platform+'/start','POST',{account_id:id});location.assign(result.authorization_url);}catch(error){feedback.textContent='Could not start authorization: '+error.message;}}
          function editor(group,card){const f=document.createElement('form');f.innerHTML='<label>Account name<input name="name" maxlength="200" required></label><label>Category<input name="category" maxlength="100" required></label><label>Default video description<textarea name="default_description" maxlength="5000"></textarea></label><button type="submit" class="small secondary">Save changes</button><div role="status"></div>';f.elements.name.value=group.name;f.elements.category.value=group.category;f.elements.default_description.value=group.default_description;f.onsubmit=async event=>{event.preventDefault();const status=f.querySelector('[role="status"]');status.textContent='Saving…';try{await call('/api/account-groups/'+encodeURIComponent(group.id),'PUT',Object.fromEntries(new FormData(f)));await changed();}catch(error){status.textContent='Could not save: '+error.message;}};card.append(f);}
          function statusText(connection){if(!connection||connection.status==='unconfigured')return 'Not connected';if(connection.status==='connected'&&connection.external_account_id)return 'Connected · '+connection.channel_name;return connection.status.replaceAll('_',' ');}
          async function loadAccounts(){try{const response=await fetch('/api/account-groups');if(!response.ok)throw Error();const groups=await response.json();list.replaceChildren();if(!groups.length){list.textContent='No accounts yet.';return;}for(const group of groups){const card=document.createElement('div');card.className='event';card.style.marginTop='14px';const name=document.createElement('strong');name.textContent=group.name+' · '+group.category+(group.is_default?' · default':'');card.append(name);const feedback=document.createElement('div');feedback.setAttribute('role','status');for(const [platform,label] of PLATFORMS){const connection=group.connections.find(item=>item.platform===platform);const row=document.createElement('div');row.className='sub';row.style.display='flex';row.style.flexWrap='wrap';row.style.alignItems='center';row.style.gap='8px';row.style.marginTop='8px';const text=document.createElement('span');text.style.flex='1 1 200px';text.textContent=label+': '+statusText(connection);const isConnected=connection&&connection.status==='connected'&&connection.external_account_id;const button=document.createElement('button');button.type='button';button.className='small secondary';button.textContent=isConnected?'Reconnect '+label:'Connect '+label;button.setAttribute('aria-label',button.textContent+' for '+group.name);button.disabled=!ready[platform];button.onclick=()=>connectPlatform(group,platform,connection,feedback);row.append(text,button);card.append(row);}card.append(feedback);const edit=document.createElement('button');edit.type='button';edit.className='small secondary';edit.style.marginTop='10px';edit.textContent='Edit account';edit.onclick=()=>{editor(group,card);edit.remove();};const def=document.createElement('button');def.type='button';def.className='small secondary';def.style.margin='10px 0 0 8px';def.textContent=group.is_default?'Default account':'Set as default';def.disabled=group.is_default||!group.connections.length;def.onclick=async()=>{def.disabled=true;def.textContent='Saving…';try{await call('/api/account-groups/'+encodeURIComponent(group.id)+'/default','PUT');window.dispatchEvent(new Event('tubeforge:default-changed'));await changed();}catch(error){def.textContent='Could not save default';def.disabled=false;}};card.append(edit,def);list.append(card);}}catch(_){if(list.textContent==='Loading accounts…')list.textContent='Could not load accounts. Reload to retry.';}}
          form.onsubmit=async event=>{event.preventDefault();const button=form.querySelector('button[type="submit"]'),feedback=document.querySelector('#accountProfileStatus');button.disabled=true;feedback.textContent='Saving…';try{await call('/api/account-groups','POST',Object.fromEntries(new FormData(form)));feedback.textContent='Account created. Connect its platforms below.';form.reset();await changed();}catch(error){feedback.textContent='Could not create account: '+error.message;}finally{button.disabled=false;}};
        })();
        </script>"""
        publishing_controls = """<script>
        (() => {
          const shell=document.querySelector('.shell');if(!shell)return;
          const panel=document.createElement('section');panel.className='panel publishing-panel';panel.style.marginTop='18px';
          const heading=document.createElement('h2');heading.textContent='Compose manual post';
          const help=document.createElement('p');help.className='sub';help.textContent='Choose a finished video and exact connected accounts. Saving creates a durable draft; nothing is uploaded.';
          const workerState=document.createElement('p');workerState.className='sub';workerState.style.marginTop='8px';workerState.textContent='Checking publisher worker…';
          const videoLabel=document.createElement('label');videoLabel.textContent='Finished video';
          const videoSelect=document.createElement('select');videoSelect.id='publishVideo';videoSelect.disabled=true;videoLabel.append(videoSelect);
          const preview=document.createElement('button');preview.type='button';preview.className='small secondary';preview.textContent='Preview selected video';preview.disabled=true;preview.onclick=()=>{const dialog=document.querySelector('#videoDialog'),player=document.querySelector('#player');if(!dialog||!player||!videoSelect.value)return;document.querySelector('#videoTitle').textContent='Publishing preview: '+videoSelect.selectedOptions[0].textContent;player.pause();player.src='/api/jobs/'+encodeURIComponent(videoSelect.value)+'/artifacts/final';player.autoplay=false;dialog.showModal();};
          const destinationLabel=document.createElement('div');destinationLabel.className='sub';destinationLabel.style.marginTop='14px';destinationLabel.textContent='Destinations and individual post details. YouTube requires an approved Day review and its disclosure decision for this exact final.';
          const planned=document.createElement('div');planned.id='plannedVideoDestinations';planned.className='sub';planned.style.marginTop='10px';planned.setAttribute('role','status');
          const destinations=document.createElement('div');destinations.id='publishDestinations';destinations.textContent='Loading connected accounts…';
          const save=document.createElement('button');save.type='button';save.id='savePublishDraft';save.textContent='Save publishing draft';save.disabled=true;
          const status=document.createElement('div');status.className='notice';status.id='publishDraftStatus';status.setAttribute('role','status');
          const historyHeading=document.createElement('h3');historyHeading.textContent='Publishing drafts';historyHeading.style.marginTop='20px';
          const refreshHistory=document.createElement('button');refreshHistory.type='button';refreshHistory.className='small secondary';refreshHistory.textContent='Refresh publishing activity';refreshHistory.style.marginBottom='12px';
          const history=document.createElement('div');history.id='publishDraftHistory';history.className='muted';history.textContent='Loading drafts…';
          panel.append(heading,help,workerState,videoLabel,preview,destinationLabel,planned,destinations,save,status,historyHeading,refreshHistory,history);shell.append(panel);
          const rows=new Map(),videosById=new Map(),accountsById=new Map();let workerReady=false,workerOnline=false;

          const pkgBox=document.createElement('fieldset');pkgBox.className='publishing-package';
          pkgBox.innerHTML='<legend>Post details</legend><div class="sub" id="pkgStatus" role="status">Select a finished video to prepare its title, two-line description and thumbnail.</div><div class="publishing-copy"><label>Video title<input id="pkgTitle" maxlength="100"></label><label>Description (two lines)<textarea id="pkgDesc" rows="3" maxlength="5000"></textarea></label><label>Keyword tags, comma separated<input id="pkgTags" aria-describedby="pkgTagsSummary"></label><div class="sub" id="pkgTagsSummary" role="status"></div><div class="actions"><button type="button" class="small secondary" id="pkgCopyTitle">Copy title</button><button type="button" class="small secondary" id="pkgCopyDesc">Copy description</button><button type="button" class="small secondary" id="pkgCopyTags" disabled>Copy tags</button><span class="sub" id="pkgTagsCopyStatus" role="status"></span></div></div><section class="publishing-thumbnail" aria-labelledby="pkgThumbnailHeading"><div><h3 id="pkgThumbnailHeading">Thumbnail</h3><p class="sub">Choose a moment and text, or upload your own image.</p></div><label class="checkbox" id="pkgGuidesRow" style="display:none"><input type="checkbox" id="pkgGuides"> Show Shorts safe-area guides (review only; not in the file)</label><img id="pkgThumb" alt="Thumbnail preview" style="display:none;width:100%;max-width:480px;border-radius:10px;margin-top:10px"><label>Thumbnail text (2–3 punchy words)<input id="pkgText" maxlength="48"></label><div class="publishing-thumbnail-options"><label>Video moment<select id="pkgFrame"></select></label><label>Logo badge<select id="pkgLogo"></select></label></div><label>Title ideas<select id="pkgTitles"></select></label><div class="actions"><button type="button" class="small" id="pkgUpdate" disabled>Update thumbnail</button><button type="button" class="small secondary" id="pkgUpload" disabled>Upload my own image</button><input id="pkgFile" type="file" accept="image/png,image/jpeg" hidden><a id="pkgDownload" class="small secondary" style="display:none;padding:8px 12px" download>Download thumbnail</a></div></section>';

          preview.after(pkgBox);const pkg=id=>pkgBox.querySelector('#'+id);let currentThumb=null;
          function renderThumb(t){currentThumb=t;const img=pkg('pkgThumb');img.dataset.url=t.url;pkg('pkgGuidesRow').style.display=t.portrait?'block':'none';img.style.maxWidth=t.portrait?'300px':'480px';img.src=t.url+(t.portrait&&pkg('pkgGuides').checked?'&guides=1':'');img.style.display='block';pkg('pkgText').value=t.text||'';pkg('pkgText').disabled=t.custom;
            const frame=pkg('pkgFrame');frame.replaceChildren();(t.frame_times||[]).forEach(sec=>frame.append(Object.assign(document.createElement('option'),{value:sec,textContent:sec.toFixed(1)+' s'})));if(t.frame_time!=null)frame.value=String((t.frame_times||[]).reduce((a,b)=>Math.abs(b-t.frame_time)<Math.abs(a-t.frame_time)?b:a));
            const logo=pkg('pkgLogo');logo.replaceChildren(Object.assign(document.createElement('option'),{value:'',textContent:'No logo'}));(t.logos||[]).forEach(name=>logo.append(Object.assign(document.createElement('option'),{value:name,textContent:name})));logo.value=t.logo||'';
            const link=pkg('pkgDownload');link.href=t.url;link.style.display='inline-block';pkg('pkgUpdate').disabled=false;}
          function propagate(){for(const row of rows.values()){const yt=row.account.platform==='youtube';if(yt&&row.title&&!row.title.dataset.edited)row.title.value=pkg('pkgTitle').value;if(!row.caption.dataset.edited)row.caption.value=pkg('pkgDesc').value;if(yt&&row.tags&&!row.tags.dataset.edited)row.tags.value=pkg('pkgTags').value;}}
          const tagsInput=pkg('pkgTags'), copyTagsButton=pkg('pkgCopyTags'), tagsCopyStatus=pkg('pkgTagsCopyStatus');
          let tagsToCopy='';
          function updateTagsCopy(){
            const tags=normalizeYoutubeTags(tagsInput.value);
            tagsToCopy=tags.text;
            copyTagsButton.disabled=!tagsToCopy;
            pkg('pkgTagsSummary').textContent=tags.summary;
            tagsCopyStatus.textContent='';
          }
          copyTagsButton.onclick=()=>copyYoutubeTags(copyTagsButton,tagsToCopy,tagsCopyStatus);
          for(const id of ['pkgTitle','pkgDesc','pkgTags'])pkg(id).addEventListener('input',event=>{
            event.target.dataset.edited='1';
            if(id==='pkgTags')updateTagsCopy();
            propagate();
          });
          for(const [id,source] of [['pkgCopyTitle','pkgTitle'],['pkgCopyDesc','pkgDesc']])pkg(id).onclick=async()=>{try{await navigator.clipboard.writeText(pkg(source).value);pkg(id).textContent='Copied';}catch(_){pkg(source).select();}setTimeout(()=>{pkg(id).textContent=id==='pkgCopyTitle'?'Copy title':'Copy description';},1800);};
          const copyRow=document.createElement('div');copyRow.className='actions';copyRow.style.display='none';copyRow.innerHTML='<button type="button" class="small secondary" id="pkgSaveCopy">Save as this clip posting copy</button><button type="button" class="small secondary" id="pkgResetCopy">Use preset or generated copy</button><span class="sub" id="pkgCopyState" role="status" aria-live="polite"></span>';pkg('pkgCopyDesc').parentElement.after(copyRow);const copyState=copyRow.querySelector('#pkgCopyState');let copyVersion=0;
          async function saveCopy(body){const id=videoSelect.value;copyState.textContent='Saving…';try{const r=await fetch('/api/clip-jobs/'+encodeURIComponent(id)+'/post-copy',{method:'PUT',headers:csrfHeaders(),body:JSON.stringify({expected_version:copyVersion,...body})});const d=await r.json().catch(()=>({}));if(!r.ok)throw Error(typeof d.detail==='string'?d.detail:r.status);copyVersion=d.override_version;const stale=(d.drafts||[]).filter(x=>x.matches_current_copy===false).length;copyState.textContent='Saved. '+(stale?stale+' prepared draft(s) still hold the older wording and were not changed; prepare a new draft to use this.':'No prepared draft used the older wording.');if(body.fields){pkg('pkgTitle').value=d.title;pkg('pkgDesc').value=d.description;pkg('pkgTags').value=(d.tags||[]).join(', ');delete pkg('pkgTitle').dataset.edited;delete pkg('pkgDesc').dataset.edited;delete pkg('pkgTags').dataset.edited;updateTagsCopy();propagate()}}catch(error){copyState.textContent='Not saved: '+error.message}}
          copyRow.querySelector('#pkgSaveCopy').onclick=()=>saveCopy({title:pkg('pkgTitle').value,description:pkg('pkgDesc').value,tags:pkg('pkgTags').value.split(',').map(t=>t.trim()).filter(Boolean)});
          copyRow.querySelector('#pkgResetCopy').onclick=()=>saveCopy({fields:['title','description','tags']});
          async function applySuggestion(){const id=videoSelect.value;tagsInput.value='';updateTagsCopy();pkg('pkgUpdate').disabled=true;pkg('pkgUpload').disabled=!id||videoSelect.disabled;currentThumb=null;pkg('pkgThumb').style.display='none';pkg('pkgDownload').style.display='none';pkg('pkgGuidesRow').style.display='none';if(!id||videoSelect.disabled)return;const note=pkg('pkgStatus');note.textContent='Preparing title, description and thumbnail from the finished video…';
            try{const response=await fetch('/api/publishing/jobs/'+encodeURIComponent(id)+'/suggestion');if(!response.ok)throw Error((await response.json().catch(()=>({}))).detail||response.status);const s=await response.json();if(videoSelect.value!==id)return;
              if(!pkg('pkgTitle').dataset.edited)pkg('pkgTitle').value=s.title;if(!pkg('pkgDesc').dataset.edited)pkg('pkgDesc').value=s.description;if(!tagsInput.dataset.edited){tagsInput.value=s.tags.join(', ');updateTagsCopy();}propagate();
              const titles=pkg('pkgTitles');titles.replaceChildren(Object.assign(document.createElement('option'),{value:'',textContent:'Suggested: '+s.title}));s.title_options.forEach(t=>titles.append(Object.assign(document.createElement('option'),{value:t,textContent:t})));
              copyRow.style.display=s.copy_identity?'flex':'none';copyVersion=s.override_version||0;copyState.textContent=s.copy_sources&&Object.values(s.copy_sources).some(v=>v!=='generated')?'Wording comes from: title '+s.copy_sources.title+', description '+s.copy_sources.description+', tags '+s.copy_sources.tags+'.':'';
              renderThumb(s.thumbnail);note.textContent='Review and edit anything below, then save the draft. The thumbnail is attached to the YouTube upload.';}
            catch(error){note.textContent='Could not prepare the package: '+error.message+'. You can still type the title and description yourself.';}}
          pkg('pkgGuides').onchange=()=>{const img=pkg('pkgThumb');img.src=img.dataset.url+(pkg('pkgGuides').checked?'&guides=1':'');};
          pkg('pkgTitles').onchange=event=>{if(!event.target.value)return;pkg('pkgTitle').value=event.target.value;pkg('pkgTitle').dataset.edited='1';propagate();};
          pkg('pkgUpdate').onclick=async()=>{const id=videoSelect.value,button=pkg('pkgUpdate');button.disabled=true;button.textContent='Composing…';try{const body={text:pkg('pkgText').value.trim()||null,frame_time:Number(pkg('pkgFrame').value),logo:pkg('pkgLogo').value||null};const response=await fetch('/api/publishing/jobs/'+encodeURIComponent(id)+'/thumbnail',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(body)});if(!response.ok)throw Error((await response.json().catch(()=>({}))).detail||response.status);renderThumb(await response.json());}catch(error){pkg('pkgStatus').textContent='Thumbnail not updated: '+error.message;}finally{button.disabled=!currentThumb||videoSelect.value!==id;button.textContent='Update thumbnail';}};
          pkg('pkgUpload').onclick=()=>pkg('pkgFile').click();
          pkg('pkgFile').onchange=async event=>{const file=event.target.files[0];if(!file)return;try{const response=await fetch('/api/publishing/jobs/'+encodeURIComponent(videoSelect.value)+'/thumbnail/upload',{method:'POST',headers:{'content-type':file.type||'image/jpeg'},body:file});if(!response.ok)throw Error((await response.json().catch(()=>({}))).detail||response.status);renderThumb(await response.json());pkg('pkgStatus').textContent='Your image is the thumbnail (cropped to 16:9).';}catch(error){pkg('pkgStatus').textContent='Image not used: '+error.message;}event.target.value='';};
          destinations.addEventListener('input',event=>{event.target.dataset.edited='1';});videoSelect.addEventListener('change',()=>{for(const id of ['pkgTitle','pkgDesc','pkgTags'])delete pkg(id).dataset.edited;for(const row of rows.values())for(const f of [row.title,row.caption,row.tags])if(f)delete f.dataset.edited;applySuggestion();});
          function inputField(labelText,kind){const label=document.createElement('label');label.textContent=labelText;const input=document.createElement(kind);input.maxLength=kind==='textarea'?5000:500;label.append(input);return {label,input};}
          const csrfHeaders=()=>({'content-type':'application/json','x-csrf-token':decodeURIComponent((document.cookie.match(/(?:^|; )tubeforge_csrf=([^;]+)/)||[])[1]||'')});
          function addScheduleControls(details,draft){
            const box=document.createElement('section');box.className='schedule-box';box.style.cssText='margin:16px 0;padding:14px;border:1px solid var(--tf-line);border-radius:9px';
            const heading=document.createElement('h4');heading.textContent='Schedule this reviewed draft';const note=document.createElement('p');note.className='sub';note.textContent='Choose a slot in India time. Public YouTube scheduling requires an audited connection and explicit authorization below; otherwise delivery remains private.';
            const dateLabel=document.createElement('label');dateLabel.textContent='Date';const date=document.createElement('input');date.type='date';dateLabel.append(date);
            const slotLabel=document.createElement('label');slotLabel.textContent='Available slots · Asia/Kolkata';const slots=document.createElement('select');slots.disabled=true;slotLabel.append(slots);
            const publicLabel=document.createElement('label');const publicRelease=document.createElement('input');publicRelease.type='checkbox';publicLabel.append(publicRelease,document.createTextNode(' Authorize this exact YouTube post to become public at the selected slot (requires an audited connection).'));
            const reviewLabel=document.createElement('label');reviewLabel.className='checkbox';const reviewed=document.createElement('input');reviewed.type='checkbox';reviewLabel.append(reviewed,document.createTextNode(' I reviewed this exact video, destination and post details for this slot.'));
            const submit=document.createElement('button');submit.type='button';submit.className='small';submit.textContent='Schedule reviewed delivery';submit.disabled=true;
            const message=document.createElement('p');message.className='sub';message.setAttribute('role','status');let override=false,warningButton=null;const clearWarning=()=>{override=false;if(warningButton){warningButton.remove();warningButton=null;}};
            const update=()=>{submit.disabled=!reviewed.checked||!slots.value||!workerReady;};reviewed.onchange=update;slots.onchange=()=>{clearWarning();message.textContent='';update();};
            date.onchange=async()=>{clearWarning();slots.replaceChildren();slots.disabled=true;update();if(!date.value)return;message.textContent='Loading slots…';try{const response=await fetch('/api/publishing/slots?day='+encodeURIComponent(date.value)+'&post_id='+encodeURIComponent(draft.id));if(!response.ok)throw Error('Could not load slots.');const data=await response.json();slotLabel.firstChild.textContent='Available slots · '+data.timezone;for(const time of data.slots){const option=document.createElement('option');option.value=time;option.textContent=new Date(time).toLocaleTimeString('en-IN',{timeZone:data.timezone,hour:'2-digit',minute:'2-digit'});slots.append(option);}slots.disabled=!data.slots.length;message.textContent=data.slots.length?'':'No slots available for this date.';update();}catch(e){message.textContent=e.message;}};
            submit.onclick=async()=>{if(!reviewed.checked||!slots.value)return;submit.disabled=true;message.textContent='Checking and saving schedule…';try{const response=await fetch('/api/publishing/drafts/'+encodeURIComponent(draft.id)+'/schedule',{method:'POST',headers:csrfHeaders(),body:JSON.stringify({reviewed_identity:draft.reviewed_identity,scheduled_for:slots.value,cadence_override:override,confirmed_public_accounts:draft.destinations.filter(item=>item.platform==='instagram'&&item.metadata.confirm_public===true).map(item=>item.account_id),allow_future_public_youtube:publicRelease.checked})});const data=await response.json();if(!response.ok){if(response.status===409&&data.detail?.warnings){message.textContent='Cadence warning: '+data.detail.warnings.map(x=>typeof x==='string'?x:JSON.stringify(x)).join('; ');const confirm=document.createElement('button');confirm.type='button';confirm.className='small secondary';confirm.textContent='Override warning and schedule';confirm.onclick=()=>{override=true;confirm.remove();warningButton=null;submit.click();};if(warningButton)warningButton.remove();warningButton=confirm;message.after(confirm);update();return;}throw Error(typeof data.detail==='string'?data.detail:'Could not schedule this draft.');}status.textContent='Schedule saved. Waiting for the publisher worker.';await loadDrafts();}catch(e){message.textContent=e.message;update();}};
            const deadlineLabel=document.createElement('label');deadlineLabel.textContent='Automatic dispatch deadline (your browser timezone)';const deadline=document.createElement('input');deadline.type='datetime-local';deadlineLabel.append(deadline);
            if(draft.dispatch_preferences?.scheduled_for){const stamp=draft.dispatch_preferences.scheduled_for;slots.append(new Option('Episode release · '+new Date(stamp).toLocaleString(),stamp));slots.value=stamp;slots.disabled=false;if(draft.dispatch_preferences.execute_at){const time=new Date(draft.dispatch_preferences.execute_at);deadline.value=new Date(time.getTime()-time.getTimezoneOffset()*60000).toISOString().slice(0,16);}}
            const arm=document.createElement('button');arm.type='button';arm.className='small secondary';arm.textContent='Automatically submit this reviewed draft at deadline';
            const deadlineState=document.createElement('p');deadlineState.className='sub';deadlineState.setAttribute('role','status');deadlineState.textContent=draft.dispatch_deadline?('Deadline: '+draft.dispatch_deadline.state+' · '+draft.dispatch_deadline.execute_at+(draft.dispatch_deadline.error?' · '+draft.dispatch_deadline.error:'')):'Manual dispatch. No automatic deadline configured.';
            arm.onclick=async()=>{if(!reviewed.checked||!slots.value||!deadline.value){deadlineState.textContent='Review the draft and choose a publication slot and earlier dispatch deadline.';return;}arm.disabled=true;try{const response=await fetch('/api/publishing/drafts/'+encodeURIComponent(draft.id)+'/deadline',{method:'PUT',headers:csrfHeaders(),body:JSON.stringify({reviewed_identity:draft.reviewed_identity,scheduled_for:slots.value,execute_at:new Date(deadline.value).toISOString(),cadence_override:override,confirmed_public_accounts:draft.destinations.filter(item=>item.platform==='instagram'&&item.metadata.confirm_public===true).map(item=>item.account_id),allow_future_public_youtube:publicRelease.checked})});const data=await response.json();if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:JSON.stringify(data.detail));deadlineState.textContent='Automatic dispatch armed for '+data.execute_at+'. The saved reviewed metadata will be used.';await loadDrafts();}catch(error){deadlineState.textContent='Could not arm deadline: '+error.message;}finally{arm.disabled=false;}};
            const manual=document.createElement('button');manual.type='button';manual.className='small secondary';manual.textContent='Return to manual dispatch';manual.disabled=draft.dispatch_deadline?.state!=='armed';manual.onclick=async()=>{manual.disabled=true;try{const response=await fetch('/api/publishing/drafts/'+encodeURIComponent(draft.id)+'/deadline',{method:'DELETE',headers:csrfHeaders()});if(!response.ok)throw Error(await response.text());deadlineState.textContent='Automatic deadline cancelled. Manual dispatch selected.';await loadDrafts();}catch(error){deadlineState.textContent='Could not cancel: '+error.message;manual.disabled=false;}};
            box.append(heading,note,dateLabel,slotLabel,publicLabel,reviewLabel,submit,deadlineLabel,arm,manual,deadlineState,message);details.append(box);
          }
          function addPendingControls(details,item){
            for(const [action,label,enabled] of [['pause','Pause pending',item.can_pause_pending],['resume','Resume pending',item.can_resume_pending&&item.state!=='quota_paused'],['cancel','Cancel pending',item.can_cancel_pending]]){if(!enabled)continue;const button=document.createElement('button');button.type='button';button.className='small secondary';button.textContent=label;button.onclick=async()=>{if(action==='cancel'&&!window.confirm('Cancel this pending destination?'))return;button.disabled=true;status.textContent='Saving '+action+'…';try{const response=await fetch('/api/publishing/deliveries/'+encodeURIComponent(item.id)+'/pending-action',{method:'POST',headers:csrfHeaders(),body:JSON.stringify({action})});const data=await response.json();if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:'Action failed.');status.textContent='Destination moved to '+data.state.replaceAll('_',' ')+'.';await loadDrafts();}catch(e){status.textContent='Could not '+action+': '+e.message;button.disabled=false;}};details.append(button);}
          }
          async function requestDeliveryAction(item,action,button){if(action==='resume'&&!window.confirm('Continue only this saved remote upload session? No new session will be opened.'))return;button.disabled=true;status.textContent=action==='inspect'?'Requesting read-only remote inspection…':action==='resume'?'Requesting saved-session continuation…':'Checking the reconnected destination…';try{const response=await fetch('/api/publishing/deliveries/'+encodeURIComponent(item.id)+'/actions',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({action})});if(!response.ok)throw Error(await response.text());const result=await response.json();status.textContent=action==='retry_after_reconnect'?'Destination moved to '+result.state.replaceAll('_',' ')+'. Refresh activity for the worker result.':'Action queued. Refresh publishing activity to see the durable result.';await loadDrafts();}catch(error){status.textContent='Could not request action: '+error.message;button.disabled=false;}}
          async function resumeQuota(item,button){button.disabled=true;status.textContent='Requesting a quota retry…';try{const response=await fetch('/api/publishing/deliveries/'+encodeURIComponent(item.id)+'/pending-action',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({action:'resume'})});if(!response.ok)throw Error(await response.text());const result=await response.json();status.textContent='Destination moved to '+result.state.replaceAll('_',' ')+'.';await loadDrafts();}catch(error){status.textContent='Could not resume destination: '+error.message;button.disabled=false;}}
          function addMetadataEditor(details,draft,item){
            const form=document.createElement('fieldset'),legend=document.createElement('legend');legend.textContent='Edit '+item.platform+' post details';form.append(legend);const fields={};
            for(const key of item.platform==='youtube'?['title','caption','tags','hashtags']:['caption','hashtags']){const label=document.createElement('label');label.textContent=key==='caption'?'Description / caption':key==='tags'?'YouTube keyword tags (comma separated)':key==='hashtags'?'Hashtags (comma separated)':key;const input=document.createElement(key==='caption'?'textarea':'input');input.value=Array.isArray(item.metadata[key])?item.metadata[key].join(', '):(item.metadata[key]||'');label.append(input);form.append(label);fields[key]=input;}
            const button=document.createElement('button');button.type='button';button.className='small secondary';button.textContent='Save post details';const message=document.createElement('p');message.setAttribute('role','status');button.onclick=async()=>{button.disabled=true;try{const patch={};for(const [key,input] of Object.entries(fields))patch[key]=['tags','hashtags'].includes(key)?input.value.split(',').map(s=>s.trim()).filter(Boolean):input.value.trim();const response=await fetch('/api/publishing/drafts/'+encodeURIComponent(draft.id)+'/metadata',{method:'PATCH',headers:csrfHeaders(),body:JSON.stringify({reviewed_identity:draft.reviewed_identity,destination_updates:{[item.account_id]:patch}})});if(!response.ok)throw Error(await response.text());message.textContent='Saved. Review the new metadata before scheduling or arming a deadline.';await loadDrafts();}catch(error){message.textContent='Could not save: '+error.message;}finally{button.disabled=false;}};form.append(button,message);details.append(form);
          }
          async function loadDrafts(){try{
            const response=await fetch('/api/publishing/drafts');if(!response.ok)throw Error();const drafts=await response.json();history.replaceChildren();
            if(!drafts.length){history.textContent='No publishing drafts yet.';return;}
            for(const draft of drafts){
              const row=document.createElement('div');row.className='event';row.style.marginTop='12px';
              const title=document.createElement('strong');title.textContent='Post '+draft.id.slice(0,8)+' · '+draft.state.replaceAll('_',' ');row.append(title);
              if(draft.submitted_at){const submittedAt=document.createElement('div');submittedAt.className='sub';submittedAt.textContent='Submitted '+draft.submitted_at;row.append(submittedAt);}
              const details=document.createElement('details');const summary=document.createElement('summary');summary.textContent='Review exact video, destinations and activity';details.append(summary);
              const video=document.createElement('video');video.controls=true;video.preload='metadata';video.playsInline=true;video.className='video';video.src=draft.video_url;video.style.maxWidth='min(280px, 100%)';details.append(video);
              const identity=document.createElement('p');identity.className='sub';identity.style.overflowWrap='anywhere';identity.textContent='Video SHA-256: '+draft.asset_sha256;details.append(identity);
              for(const item of draft.destinations){
                const account=document.createElement('p');account.style.overflowWrap='anywhere';account.textContent=item.platform+' · '+item.external_account_id+' · '+item.state.replaceAll('_',' ')+' · '+item.attempt_count+' attempt(s)';details.append(account);
                const metadata=document.createElement('p');metadata.style.whiteSpace='pre-wrap';metadata.style.overflowWrap='anywhere';const m=item.metadata;metadata.textContent=[m.title?'Title: '+m.title:null,'Description: '+m.caption,m.tags?.length?'Tags: '+m.tags.join(', '):null,item.platform==='youtube'?'Synthetic media disclosure: '+(m.contains_synthetic_media===true?'yes':m.contains_synthetic_media===false?'no':'not reviewed'):null].filter(Boolean).join('\\n');details.append(metadata);if(draft.state==='draft')addMetadataEditor(details,draft,item);
                if(item.error_message){const error=document.createElement('p');error.className='failure';error.style.overflowWrap='anywhere';error.textContent=item.error_message;details.append(error);}
                if(item.remote_id){const remote=document.createElement('p');remote.className='sub';remote.textContent='Remote ID: '+item.remote_id;details.append(remote);}
                if(item.remote_url){try{const url=new URL(item.remote_url);if(url.protocol==='https:'){const link=document.createElement('a');link.href=url.href;link.rel='noopener noreferrer';link.target='_blank';link.textContent='View remote post';details.append(link);}}catch(_){}}
                if(item.attempts.length){const activity=document.createElement('details');const activityLabel=document.createElement('summary');activityLabel.textContent='Destination attempt history ('+item.attempts.length+')';activity.append(activityLabel);for(const attempt of item.attempts){const event=document.createElement('p');event.className='sub';event.textContent=attempt.started_at+' · '+attempt.kind+' · '+attempt.state+(attempt.finished_at?' · ended '+attempt.finished_at:'')+(attempt.error_message?' · '+attempt.error_message:'')+(attempt.remote_id?' · remote '+attempt.remote_id:'');activity.append(event);}details.append(activity);}
                if(item.requested_action){const pending=document.createElement('p');pending.className='sub';pending.textContent=(item.requested_action==='inspect'?'Remote inspection':'Saved-session continuation')+' requested; waiting for the publisher worker.';details.append(pending);}
                if(item.scheduled_for){const slot=document.createElement('p');slot.className='sub';slot.textContent='Scheduled: '+item.scheduled_for;details.append(slot);addPendingControls(details,item);}
                if(item.state==='quota_paused'&&item.can_resume_pending){const quotaResume=document.createElement('button');quotaResume.type='button';quotaResume.className='small secondary';quotaResume.textContent='Resume after quota is available';quotaResume.onclick=()=>resumeQuota(item,quotaResume);details.append(quotaResume);}
                if(item.can_inspect){const inspect=document.createElement('button');inspect.type='button';inspect.className='small secondary';inspect.textContent='Inspect saved remote session';inspect.dataset.reconcile='true';inspect.disabled=!workerOnline;inspect.onclick=()=>requestDeliveryAction(item,'inspect',inspect);details.append(inspect);}
                if(item.can_resume){const resume=document.createElement('button');resume.type='button';resume.className='small secondary';resume.textContent='Continue saved upload session';resume.dataset.reconcile='true';resume.disabled=!workerOnline;resume.onclick=()=>requestDeliveryAction(item,'resume',resume);details.append(resume);}
                if(item.can_retry_after_reconnect){const retry=document.createElement('button');retry.type='button';retry.className='small secondary';retry.textContent='Resume after account reconnect';retry.dataset.reconcile='true';retry.disabled=!workerOnline;retry.onclick=()=>requestDeliveryAction(item,'retry_after_reconnect',retry);details.append(retry);}
                else if(item.state==='auth_required'){const reconnectNote=document.createElement('p');reconnectNote.className='sub';reconnectNote.textContent='Reconnect this exact account before resuming its destination.';details.append(reconnectNote);}
              }
              const supported=draft.destinations.length>0&&draft.destinations.every(item=>(item.platform==='youtube'&&(item.metadata.visibility||'private')==='private')||(item.platform==='instagram'&&item.metadata.confirm_public===true));
              if(draft.state==='draft'&&supported){
                const reviewLabel=document.createElement('label');reviewLabel.className='checkbox';const reviewed=document.createElement('input');reviewed.type='checkbox';reviewLabel.append(reviewed,document.createTextNode(' I reviewed this exact video and every destination detail'));details.append(reviewLabel);
                const submit=document.createElement('button');submit.type='button';submit.className='small';submit.textContent=draft.destinations.some(item=>item.platform==='instagram')?'Submit (Instagram posts are public)':'Submit private YouTube post';submit.dataset.submitDraft='true';submit.disabled=true;details.append(submit);
                reviewed.onchange=()=>{submit.dataset.reviewed=reviewed.checked?'true':'false';submit.disabled=!reviewed.checked||!workerReady;};
                submit.onclick=async()=>{submit.disabled=true;submit.textContent='Submitting…';status.textContent='Queueing the exact reviewed private post…';try{const result=await fetch('/api/publishing/drafts/'+encodeURIComponent(draft.id)+'/submit',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({reviewed_identity:draft.reviewed_identity,confirmed_public_accounts:draft.destinations.filter(item=>item.platform==='instagram'&&item.metadata.confirm_public===true).map(item=>item.account_id)})});if(!result.ok)throw Error(await result.text());status.textContent='Post queued. Waiting for durable destination results.';await loadDrafts();}catch(error){status.textContent='Could not submit post: '+error.message;submit.disabled=!reviewed.checked||!workerReady;}finally{submit.textContent=draft.destinations.some(item=>item.platform==='instagram')?'Submit (Instagram posts are public)':'Submit private YouTube post';}};
              }else if(draft.state==='draft'){const unavailable=document.createElement('p');unavailable.className='sub';unavailable.textContent='Submission is unavailable for this destination selection.';details.append(unavailable);}
              if(draft.state==='draft'&&supported)addScheduleControls(details,draft);
              row.append(details);history.append(row);
            }
          }catch(_){if(history.textContent==='Loading drafts…')history.textContent='Could not load publishing drafts.';}}
          async function loadWorkerState(){try{const response=await fetch('/api/publishing/status');if(!response.ok)throw Error();const result=await response.json();workerReady=Boolean(result.manual_submission_enabled);const yt=result.readiness?.youtube;workerOnline=Boolean(yt?.worker_live);workerState.textContent=yt?`YouTube: worker ${yt.worker_live?'online':result.worker_online?'idle (credentials required)':'offline'} · authorization ${yt.oauth_configured?'configured':'not configured'} · account ${yt.account_connected?'connected':'not connected'} · estimated upload quota ${yt.quota.remaining_units} / ${yt.quota.daily_units} units remaining · ${yt.audit_state}${workerReady?'':' · submission unavailable'}.`:'Publisher status unavailable.';}catch(_){workerReady=false;workerOnline=false;workerState.textContent='Publisher worker status is unavailable. Drafts can be saved; submission is disabled.';}for(const button of history.querySelectorAll('[data-submit-draft]'))button.disabled=!workerReady||button.dataset.reviewed!=='true';for(const button of history.querySelectorAll('[data-reconcile]'))button.disabled=!workerOnline;}
          refreshHistory.onclick=async()=>{refreshHistory.disabled=true;refreshHistory.textContent='Refreshing activity…';await loadDrafts();refreshHistory.disabled=false;refreshHistory.textContent='Refresh publishing activity';};
          function applyVideoIntent(){const video=videosById.get(videoSelect.value);planned.replaceChildren();for(const row of rows.values()){row.check.checked=false;row.caption.value='';if(row.title)row.title.value='';if(row.tags)row.tags.value='';}if(!video)return;const intents=video.destination_intents||[];if(!intents.length){planned.textContent='This video has no saved destination plan. Choose a connected account below to prepare a draft.';for(const row of rows.values()){if(video.video_description&&video.video_description.length<=row.caption.maxLength)row.caption.value=video.video_description;if(row.title)row.title.value=video.title.slice(0,100);}return;}const heading=document.createElement('strong');heading.textContent='Saved creation plan';planned.append(heading);for(const intent of intents){const account=accountsById.get(intent.account_id),row=rows.get(intent.account_id),fits=row&&intent.description.length<=row.caption.maxLength;const line=document.createElement('p');line.textContent=intent.platform+' · '+intent.account_name+' · '+intent.category+(fits?' — ready for draft review':row?' — description exceeds this platform’s limit; shorten it before selecting':' — '+(account?.status||'account unavailable')+'; connection or platform draft support required');planned.append(line);if(row){row.check.checked=Boolean(fits);row.caption.value=fits?intent.description:'';if(row.title)row.title.value=video.title.slice(0,100);}}}
          videoSelect.onchange=applyVideoIntent;
          async function loadChoices(){try{const [videosResponse,accountsResponse]=await Promise.all([fetch('/api/publishing/ready-videos'),fetch('/api/social-accounts')]);if(!videosResponse.ok||!accountsResponse.ok)throw Error();const videos=await videosResponse.json(),allAccounts=await accountsResponse.json(),accounts=allAccounts.filter(item=>item.status==='connected'&&!item.disabled&&item.external_account_id&&['youtube','instagram'].includes(item.platform)).sort((a,b)=>(a.group_name||'').localeCompare(b.group_name||'')||a.platform.localeCompare(b.platform));videosById.clear();accountsById.clear();rows.clear();for(const video of videos)videosById.set(video.job_id,video);for(const account of allAccounts)accountsById.set(account.id,account);videoSelect.replaceChildren();if(!videos.length){videoSelect.append(Object.assign(document.createElement('option'),{textContent:'No finished videos available'}));planned.textContent='Saved destination plans appear when a final video is ready.';}else{for(const video of videos)videoSelect.append(Object.assign(document.createElement('option'),{value:video.job_id,textContent:video.title+' · '+video.state.replaceAll('_',' ')}));videoSelect.disabled=false;preview.disabled=false;}destinations.replaceChildren();if(!accounts.length){destinations.textContent='No verified YouTube or Instagram accounts available for a manual publishing draft. Planned accounts remain visible above.';}let lastG=null,kids=[],master=null;for(const account of accounts){if(account.group_id!==lastG){lastG=account.group_id;kids=[];master=document.createElement('input');master.type='checkbox';master.setAttribute('aria-label','Select every connected platform of '+account.group_name);const head=document.createElement('label');head.style.display='block';head.style.marginTop='14px';head.style.fontWeight='600';head.append(master,document.createTextNode(' '+account.group_name+' (all connected platforms)'));const groupKids=kids,groupMaster=master;master.onchange=()=>groupKids.forEach(item=>{item.checked=groupMaster.checked;});destinations.append(head);}const card=document.createElement('fieldset');card.style.border='1px solid var(--tf-line)';card.style.borderRadius='9px';card.style.marginTop='10px';const legend=document.createElement('legend');const check=document.createElement('input');check.type='checkbox';check.setAttribute('aria-label','Publish to '+account.group_name+' on '+account.platform);kids.push(check);const groupKids2=kids,groupMaster2=master;check.onchange=()=>{groupMaster2.checked=groupKids2.every(item=>item.checked);};legend.append(check,document.createTextNode(' '+account.group_name+' · '+account.platform+' · '+account.display_name));card.append(legend);const caption=inputField(account.platform==='youtube'?'YouTube description':'Instagram caption','textarea');caption.input.maxLength=account.platform==='youtube'?5000:2200;card.append(caption.label);let title=null,tags=null;if(account.platform==='youtube'){title=inputField('YouTube title','input');title.input.maxLength=100;tags=inputField('YouTube keyword tags, comma separated','input');card.append(title.label,tags.label);}let publicConfirm=null;if(account.platform==='instagram'){const label=document.createElement('label');publicConfirm=document.createElement('input');publicConfirm.type='checkbox';label.append(publicConfirm,document.createTextNode(' I confirm this Instagram post goes public the moment it publishes (Instagram has no private mode).'));card.append(label);}destinations.append(card);rows.set(account.id,{account,check,caption:caption.input,title:title?.input,tags:tags?.input,publicConfirm});}save.disabled=!videos.length||!accounts.length;applyVideoIntent();applySuggestion();}catch(_){videoSelect.replaceChildren();destinations.textContent='Could not load videos or accounts. Reload to retry.';preview.disabled=true;save.disabled=true;}}
          save.onclick=async()=>{const selected=[...rows.values()].filter(row=>row.check.checked);if(!selected.length){status.textContent='Select at least one destination account.';return;}const destinationData={};for(const row of selected){const metadata={caption:row.caption.value.trim()};if(row.account.platform==='youtube'){metadata.title=row.title.value.trim();metadata.tags=row.tags.value.split(',').map(value=>value.trim()).filter(Boolean);if(currentThumb)metadata.thumbnail_sha256=currentThumb.sha256;}if(row.account.platform==='instagram'&&row.publicConfirm&&row.publicConfirm.checked)metadata.confirm_public=true;destinationData[row.account.id]=metadata;}save.disabled=true;save.textContent='Saving draft…';status.textContent='Validating and copying the selected video…';try{const response=await fetch('/api/publishing/drafts',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({job_id:videoSelect.value,destinations:destinationData})});if(!response.ok)throw Error(await response.text());const draft=await response.json();status.textContent='Draft '+draft.id.slice(0,8)+' saved for '+draft.destinations.length+' destination(s). No upload was started.';await loadDrafts();}catch(error){status.textContent='Could not save draft: '+error.message;}finally{save.disabled=false;save.textContent='Save publishing draft';}};
          loadChoices();loadDrafts();loadWorkerState();setInterval(loadWorkerState,20000);
        })();
        </script>"""
        reviewer_controls = """<dialog id="scriptDialog" aria-labelledby="scriptTitle"><div class="modal-head"><h2 id="scriptTitle">Review script and sources</h2><button class="close" type="button" id="scriptClose" aria-label="Close script">×</button></div><form id="scriptForm"><div class="modal-body"><p class="sub">Review the exact source packet and narration. Saving creates a new exact script revision and requires a fresh approval.</p><h3>Approved sources</h3><div id="scriptSources"></div><h3>Hook and title checks</h3><div id="creativeChecks" aria-live="polite"></div><details><summary>Scene, packaging and technical details</summary><pre id="skillReview" style="white-space:pre-wrap;overflow-wrap:anywhere"></pre></details><h3>Narration</h3><div class="actions" style="margin:2px 0 10px"><button id="copyFullScript" class="small secondary" type="button">Copy full script</button><span id="copyScriptStatus" class="sub" role="status" aria-live="polite"></span></div><div id="scriptSections"></div><label>Codex revision instruction<textarea id="codexInstruction" placeholder="e.g. Make the hook sharper, use a practical senior-engineer tone, and keep all claims accurate."></textarea></label><button id="copyCodexPrompt" class="secondary" type="button">Copy Codex prompt</button><div id="scriptNotice" class="notice"></div><div class="actions"><button class="small secondary" type="button" id="scriptCancel">Cancel</button><button class="small" type="submit">Save revision</button></div></div></form></dialog><script>
        (() => {
          let currentJob=null, currentPackage=null, scriptEditable=false;
          const dialog=document.querySelector('#scriptDialog'), sections=document.querySelector('#scriptSections'), sources=document.querySelector('#scriptSources'), creativeChecks=document.querySelector('#creativeChecks'), scriptNotice=document.querySelector('#scriptNotice');
          document.addEventListener('click', event=>{const button=event.target.closest('button');if(button&&(button.textContent==='Approve script'||button.textContent==='Approve preview')&&!button.disabled){button.disabled=true;button.textContent='Saving approval…';}},true);
          const makeButton=(label, cls, handler)=>{const b=document.createElement('button');b.type='button';b.className='small '+(cls||'secondary');b.textContent=label;b.onclick=handler;return b;};
          const textNode=(parent,tag,className,text)=>{const node=document.createElement(tag);if(className)node.className=className;node.textContent=text;parent.append(node);return node;};
          function renderCreativeChecks(pkg,checks){
            creativeChecks.replaceChildren();
            textNode(creativeChecks,'p','sub','Hook and title scores are heuristic review signals, not predictions of views. They do not replace source or creative review.');
            if(!checks||!Array.isArray(checks.hooks)||!Array.isArray(checks.titles)){
              textNode(creativeChecks,'p','failure pending',checks?.reason||'Automated creative checks are unavailable. Review the hook and packaging manually; no approval was applied.');
              return;
            }
            const hookTitle=textNode(creativeChecks,'h4','','Hook options');hookTitle.style.margin='12px 0 4px';
            const hooks=document.createElement('ol');hooks.className='creative-list';creativeChecks.append(hooks);
            const chosen=pkg.script_sections?.[0]?.narration?.match(/^.*?[.!?…](?:\\s|$)/)?.[0]?.trim();
            const selectedIndex=checks.hooks.findIndex(item=>item.selected||item.hook===chosen);
            checks.hooks.forEach((item,index)=>{
              const row=textNode(hooks,'li','creative-row','');
              textNode(row,'span','creative-score',`${item.verdict}/100 · ${item.band||'unrated'}`);
              textNode(row,'span','',`${item.selected||item.hook===chosen?'Selected opening · ':''}${item.hook}`);
              if(index===selectedIndex&&selectedIndex>1)textNode(row,'p','sub','This selected opening ranks below the two highest heuristic scores.');
            });
            const thumbnailOptions=pkg.thumbnail_brief?.text_options||[];
            textNode(creativeChecks,'p','sub',thumbnailOptions.length?`No title/thumbnail pair is selected. Title scores below compare against the first thumbnail option: “${thumbnailOptions[0]}”. Other thumbnail text options: ${thumbnailOptions.slice(1).map(value=>`“${value}”`).join(', ')||'none'}.`:'No thumbnail text options are available, so review the title choices manually.');
            const titleTitle=textNode(creativeChecks,'h4','','Top title checks');titleTitle.style.margin='12px 0 4px';
            const sortedTitles=[...checks.titles].sort((a,b)=>(b.score||0)-(a.score||0));
            const showTitle=(parent,item,index)=>{
              const row=textNode(parent,'li','creative-row','');
              textNode(row,'span','creative-score',`${item.score}/100`);
              textNode(row,'span','',`${item.title} · ${item.chars} characters`);
              const issues=Array.isArray(item.issues)?item.issues:[];
              if(issues.length){const list=document.createElement('ul');list.className='sub';issues.slice(0,2).forEach(issue=>textNode(list,'li','',Array.isArray(issue)?`${issue[0]}: ${issue[1]}`:String(issue)));row.append(list);}
            };
            const topTitles=document.createElement('ol');topTitles.className='creative-list';sortedTitles.slice(0,3).forEach((item,index)=>showTitle(topTitles,item,index));creativeChecks.append(topTitles);
            if(sortedTitles.length>3){const more=document.createElement('details');textNode(more,'summary','','Show all title checks');const all=document.createElement('ol');all.className='creative-list';sortedTitles.slice(3).forEach((item,index)=>showTitle(all,item,index+3));more.append(all);creativeChecks.append(more);}
          }
          async function review(jobId, editable){
            document.querySelector('#skillReview').textContent='';
            currentJob=jobId; scriptNotice.textContent='Loading script…'; sections.replaceChildren(); sources.replaceChildren(); creativeChecks.replaceChildren(); dialog.showModal();
            const response=await fetch(`/api/jobs/${jobId}/script`);
            if(!response.ok){scriptNotice.textContent='Could not load script: '+await response.text();return;}
            const reviewData=await response.json(); window.__reviewedScripts=window.__reviewedScripts||{};window.__reviewedScripts[jobId]=reviewData.reviewed_identity;scriptEditable=Boolean(editable && reviewData.editable!==false);dialog.dataset.aiRevisionAllowed=String(scriptEditable||reviewData.ai_revision_allowed===true);aiRevise.hidden=dialog.dataset.aiRevisionAllowed!=='true';currentPackage=reviewData.package;dialog.dataset.scriptChecksum=reviewData.reviewed_identity; document.querySelector('#codexInstruction').parentElement.hidden=reviewData.editable===false&&!reviewData.ai_revision_allowed;document.querySelector('#copyCodexPrompt').hidden=reviewData.editable===false;renderCreativeChecks(currentPackage,reviewData.skill_checks);document.querySelector('#skillReview').textContent=JSON.stringify({channel:currentPackage.request.channel_identity,voice:currentPackage.request.channel_voice_profile,scenes:currentPackage.scene_plans,reference_scenes:currentPackage.reference_short?.scenes||[],metadata:currentPackage.metadata,thumbnail:currentPackage.thumbnail_brief,skill_checks:reviewData.skill_checks},null,2); scriptNotice.textContent=scriptEditable?'Review the sources, creative checks and narration, then save or approve it.':reviewData.editable===false?'Review this Kahani script and sources. Manual editing is not available here; request an AI revision or approve the reviewed script from the job card.':'This saved script and its source packet are read-only because this generation has already moved past script review.';
            currentPackage.request.sources.forEach(source=>{const card=document.createElement('div');card.className='event';const title=document.createElement('div');title.className='event-type';title.textContent=source.title;const link=document.createElement('a');link.href=source.url;link.target='_blank';link.rel='noopener noreferrer';link.textContent=source.url;const excerpt=document.createElement('div');excerpt.className='event-detail';excerpt.textContent=source.excerpt||'No excerpt was stored.';card.append(title,link,excerpt);if(source.content_sha256){const checksum=document.createElement('div');checksum.className='sub';checksum.textContent='SHA-256 '+source.content_sha256;card.append(checksum);}sources.append(card);});
            currentPackage.script_sections.forEach((section,index)=>{const label=document.createElement('label');label.textContent=`Section ${index+1}`;const area=document.createElement('textarea');area.className='script-narration';area.value=section.narration;area.dataset.index=index;area.disabled=!scriptEditable;area.style.minHeight='130px';label.append(area);sections.append(label);});window.__scriptTargetSeconds=currentPackage.request.target_duration_seconds||reviewData.target_duration_seconds;document.dispatchEvent(new Event('tubeforge:script-loaded'));
            document.querySelector('#scriptForm button[type="submit"]').hidden=!scriptEditable;
          }
          async function removeLocalArtifacts(job){
            if(!confirm(`Remove the local files for "${job.topic}"? The published-video audit will be kept.`))return;
            const response=await fetch(`/api/jobs/${job.id}/artifacts`,{method:'DELETE'});
            if(!response.ok){alert('Could not remove local files: '+await response.text());return;}
            document.querySelector('#notice').textContent='Local files removed. The publication record and activity history were kept.';
          }
          async function decorate(){
            let response; try{response=await fetch('/api/jobs');if(!response.ok)return;}catch(_){return;}
            const jobs=new Map((await response.json()).map(job=>[job.id,job]));
            document.querySelectorAll('.job[data-job-id]').forEach(card=>{const job=jobs.get(card.dataset.jobId);if(!job)return;const meta=card.querySelector('.muted');if(meta&&!meta.dataset.created&&!meta.textContent.includes('· Created')){const created=job.created_at?new Date(job.created_at).toLocaleString():'unknown';meta.textContent+=' · Created '+created;meta.dataset.created='true';}const actions=card.querySelector('.actions');if(!actions)return;if(job.artifacts.includes('content_package')&&!card.querySelector('.script-review')){const editable=job.state==='script_approval_required';const button=makeButton(editable?'View / edit script':'View script','secondary',()=>review(job.id,editable));button.classList.add('script-review');actions.prepend(button);}if(job.artifact_cleanup_eligible&&!card.querySelector('.artifact-cleanup')){const button=makeButton('Remove local files','danger',()=>removeLocalArtifacts(job));button.classList.add('artifact-cleanup');actions.append(button);}});
          }
          document.querySelector('#scriptClose').onclick=()=>dialog.close(); document.querySelector('#scriptCancel').onclick=()=>dialog.close();
          document.querySelector('#scriptForm').onsubmit=async event=>{event.preventDefault();if(!scriptEditable||!currentJob||!currentPackage)return;const narrations=[...document.querySelectorAll('.script-narration')].map(area=>area.value.trim());if(narrations.some(value=>!value)){scriptNotice.textContent='Every script section needs narration.';return;}scriptNotice.textContent='Saving revision…';const response=await fetch(`/api/jobs/${currentJob}/script-revision`,{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({narrations,actor:'local-dashboard'})});scriptNotice.textContent=response.ok?'Revision saved. Approve the updated script to continue.':'Could not save: '+await response.text();if(response.ok){currentPackage.script_sections.forEach((section,index)=>section.narration=narrations[index]);setTimeout(()=>dialog.close(),700);}};
          document.querySelector('#copyFullScript').onclick=async()=>{const status=document.querySelector('#copyScriptStatus');const areas=[...document.querySelectorAll('.script-narration')];if(!areas.length){status.textContent='Load a script first.';return;}const text=areas.map(area=>area.value.trim()).join('\\n\\n');try{if(navigator.clipboard&&navigator.clipboard.writeText){await navigator.clipboard.writeText(text);}else{const temp=document.createElement('textarea');temp.value=text;temp.style.position='fixed';temp.style.opacity='0';document.body.append(temp);temp.focus();temp.select();document.execCommand('copy');temp.remove();}status.textContent='Copied full script.';}catch(_){status.textContent='Could not copy — select and copy manually.';}setTimeout(()=>{status.textContent='';},4000);};
          const aiRevise=document.createElement('button');aiRevise.type='button';aiRevise.className='small secondary';aiRevise.textContent='Ask AI to revise script';document.querySelector('#copyCodexPrompt').after(aiRevise);
          aiRevise.onclick=async()=>{if((!scriptEditable&&dialog.dataset.aiRevisionAllowed!=='true')||!currentJob)return;const instruction=document.querySelector('#codexInstruction').value.trim();if(!instruction){scriptNotice.textContent='Describe the changes you want first.';return;}aiRevise.disabled=true;try{const csrf=decodeURIComponent((document.cookie.match(/(?:^|; )tubeforge_csrf=([^;]+)/)||[])[1]||'');const response=await fetch('/api/jobs/'+encodeURIComponent(currentJob)+'/ai-script-revision',{method:'POST',headers:{'content-type':'application/json','x-csrf-token':csrf},body:JSON.stringify({instruction,expected_checksum:dialog.dataset.scriptChecksum})});if(!response.ok)throw Error(await response.text());const result=await response.json();sessionStorage.setItem('tubeforge:focus-job',result.job_id);scriptEditable=false;dialog.dataset.aiRevisionAllowed="false";document.querySelector('#scriptForm button[type="submit"]').hidden=true;scriptNotice.textContent='AI revision queued as '+result.job_id+'. Open its generation to review the returned script. No approval has been carried over.';}catch(error){scriptNotice.textContent='Could not queue AI revision: '+error.message;}finally{aiRevise.disabled=false;}};
          document.querySelector('#copyCodexPrompt').onclick=async()=>{if(!currentPackage||!currentJob){scriptNotice.textContent='Load a script first.';return;}const button=document.querySelector('#copyCodexPrompt');button.disabled=true;scriptNotice.textContent='Preparing revision prompt…';try{const response=await fetch(`/api/jobs/${currentJob}/script-revision-prompt`,{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({instruction:document.querySelector('#codexInstruction').value.trim()||'Improve clarity and pacing while preserving the source-supported payoff.'})});if(!response.ok)throw new Error(await response.text());const data=await response.json();await navigator.clipboard.writeText(data.prompt);scriptNotice.textContent='Revision prompt copied with the writing skill and approved sources. Review the returned narration, save it, and approve the new revision.';}catch(error){scriptNotice.textContent='Could not copy revision prompt: '+error.message;}finally{button.disabled=false;}};
          const originalRefresh=window.setInterval; decorate(); originalRefresh(decorate,1000);
        })();
        </script>"""
        reviewer_controls += SCENE_CONTROLS
        dashboard = DASHBOARD_HTML
        research_enabled = application_settings.pipeline.sources.research_enabled
        dashboard = dashboard.replace(
            "Give a title and the key points.",
            ("Give a title and brief notes. Codex researches primary sources before writing; unsupported angles are qualified. Supplied source packets keep their exact evidence."
             if research_enabled else "Give a title, brief notes, and approved sources. You approve the exact script and preview before rendering."),
        )
        dashboard = dashboard.replace(
            '<label>Notes<textarea name="notes" required placeholder="One point per line"></textarea></label>',
            '<label>Brief notes / key points<textarea name="notes" required placeholder="One point per line"></textarea></label>',
        )
        source_fields = """<label>Audience<input name="audience" maxlength="200" required value="general"></label>
        <label>Creative angle<textarea name="angle" maxlength="4000" placeholder="What should the viewer understand or be able to do?"></textarea><span class="sub">This guides the story. It stays separate from source evidence.</span></label>
        <label class="checkbox"><input name="show_source_credit" type="checkbox"> Show the source name on screen in the middle of the video (9:16 Shorts; off by default)</label>
        <label class="checkbox"><input name="show_mascot" type="checkbox"> Add the Chip mascot in a free corner (9:16 Shorts; off by default)</label>
        __WATERMARK_FIELDS__
<fieldset class="sources" id="sourceRows"><legend>Sources (optional)</legend><p class="sub">Add the pages the script should be based on. Give a URL and we read the whole page for you, or paste an exact passage to use only that. Up to 8.</p><div id="sourceList"></div><button type="button" class="secondary" id="addSource">+ Add source</button></fieldset>
        <script>(()=>{const list=document.querySelector('#sourceList'),add=document.querySelector('#addSource');if(!list||!add)return;
        const row=()=>{const r=document.createElement('div');r.className='source-row';r.innerHTML='<label>Page URL<input class="src-url" type="url" maxlength="2000" placeholder="https://…"></label><label>Title <span class="sub">(optional)</span><input class="src-title" maxlength="500" placeholder="Defaults to the site name"></label><label>Exact passage <span class="sub">(optional — leave empty to read the whole page)</span><textarea class="src-excerpt" maxlength="24000" placeholder="Paste only the part you want the script to rely on"></textarea></label><button type="button" class="small secondary src-remove">Remove source</button>';r.querySelector('.src-remove').onclick=()=>{r.remove();add.disabled=false;};list.append(r);add.disabled=list.children.length>=8;};
        add.onclick=row;row();window.collectSources=()=>[...list.querySelectorAll('.source-row')].map((r,i)=>{const url=r.querySelector('.src-url').value.trim();if(!url)return null;let host=url;try{host=new URL(url).hostname}catch(_){}return {source_id:'source-'+(i+1),url,title:r.querySelector('.src-title').value.trim()||host,excerpt:r.querySelector('.src-excerpt').value.trim()||null};}).filter(Boolean);})();</script>"""
        dashboard = dashboard.replace(
            "</label><label>Target duration (seconds)",
            "</label>" + source_fields + "<label>Target duration (seconds)",
        )
        from tubeforge.api.watermark_ui import STUDIO_HTML as WATERMARK_STUDIO_HTML
        dashboard = dashboard.replace("__WATERMARK_FIELDS__", WATERMARK_STUDIO_HTML)   # Studio -> Watermark, chosen per video (off by default)
        dashboard = dashboard.replace("join('\n')", r"join('\n')").replace("split('\n')", r"split('\n')")
        dashboard = dashboard.replace(
            "cards.set(job.id,card);jobsRoot.append(card)",
            "cards.set(job.id,card);card.dataset.jobId=job.id;jobsRoot.append(card)",
        )
        old_brief_submit = r"let d=new FormData(e.currentTarget),body={title:d.get('title'),notes:d.get('notes').split('\n').map(x=>x.trim()).filter(Boolean),duration_seconds:Number(d.get('duration_seconds')),review_mode:d.get('review_mode'),captions_enabled:d.has('captions_enabled')};let r=await fetch('/api/videos'"
        new_brief_submit = r"let d=new FormData(e.currentTarget),sources=(window.collectSources?window.collectSources():[]);if(!sources.length)sources=null;let body={title:d.get('title'),notes:d.get('notes').split('\n').map(x=>x.trim()).filter(Boolean),angle:String(d.get('angle')||'').trim()||null,audience:String(d.get('audience')||'general').trim()||'general',sources,duration_seconds:Number(d.get('duration_seconds')),review_mode:d.get('review_mode'),captions_enabled:d.has('captions_enabled'),voice_id:d.get('voice_id')||null,audio_delivery:d.get('audio_delivery')||null,show_source_credit:d.has('show_source_credit'),show_mascot:d.has('show_mascot'),channel_watermark:String(d.get('channel_watermark')||'').trim()||null};let r=await fetch('/api/videos'"
        assert dashboard.count(old_brief_submit) == 1, dashboard.count(old_brief_submit)
        dashboard = dashboard.replace(old_brief_submit, new_brief_submit)
        from tubeforge.api.script_routing_ui import GENERATION_SUBMIT_SCRIPT
        submit_start = dashboard.index("document.querySelector('#createForm').onsubmit=async e=>{")
        submit_end = dashboard.index(';filter.onchange=refresh;', submit_start)
        dashboard = dashboard[:submit_start] + GENERATION_SUBMIT_SCRIPT + dashboard[submit_end:]
        dashboard = dashboard.replace(
            "if(j.artifacts.includes('preview'))actions.append(button('Preview','secondary',()=>openVideo(j,'preview','Preview')));if(j.artifacts.includes('final'))actions.append(button('Watch final','',()=>openVideo(j,'final','Final video')))",
            "if(j.artifacts.includes('final'))actions.append(button('Review video','',()=>openVideo(j,'final','Final video')));else if(j.artifacts.includes('preview'))actions.append(button('Review video','secondary',()=>openVideo(j,'preview','Preview')))",
        )
        dashboard = dashboard.replace(
            "${j.artifacts.length} saved artifacts · ${j.event_count} activity events",
            "${j.artifacts.length} saved artifacts · ${j.event_count} activity events · Job ${j.id.slice(0,8)} ${j.reference_only?' · Added as a finished file: writer and style not recorded':` · Script: ${j.script_routing?.actual_owner||j.script_model||j.script_owner||'codex'}${j.script_routing?.attempts?.length>1?' (fallback from '+j.script_routing.preferred_owner+')':''} · Policy: ${j.script_routing_mode||'original selection'} · Style: ${j.video_style||'classic'}`} · Created ${j.created_at?new Date(j.created_at).toLocaleString():'unknown'}",
        )
        dashboard = dashboard.replace(
            "card.append(actions)}async function refresh()",
            "if(j.reference_only){for(const [name,label] of [['cover','Cover'],['storyboard','Storyboard'],['reference_script','Script']])actions.append(button(label,'secondary',()=>window.open(`/api/jobs/${j.id}/artifacts/${name}`,'_blank','noopener')));}else actions.append(button('Inputs & script','secondary',()=>window.openStudioRecord(j.id)));if(j.can_retry_as_new)actions.append(button('Retry…','',()=>window.openRetryJob(j.id)));actions.append(button('Copy job ID','secondary',async ev=>{const b=ev.currentTarget;try{await navigator.clipboard.writeText(j.id);b.textContent='Copied '+j.id.slice(0,8);}catch(_){window.prompt('Job ID',j.id);}setTimeout(()=>{b.textContent='Copy job ID'},2500);}));let format=document.createElement('div');format.className='generation-format';const kind=j.format.production_mode==='source_clip'?'Source clips':j.format.aspect_ratio==='9:16'&&j.format.duration_seconds<=120?'Shorts':j.format.aspect_ratio==='9:16'?'Vertical video':'Landscape video';format.textContent=(j.reference_only?'Imported video':kind)+' · '+j.format.preset+' · '+j.format.duration_seconds+'s · '+(j.destinations.length?j.destinations.map(item=>item.platform+' / '+item.account_name+' / '+item.category).join(', '):'No destination selected');card.append(format,actions)}async function refresh()",
        )
        dashboard = dashboard.replace(
            "card.append(format,actions)}async function refresh()",
            "if(!j.reference_only&&j.artifacts.includes('final')){const thumb=document.createElement('img');thumb.className='job-thumb';thumb.tabIndex=0;thumb.title='Click to see the full thumbnail';thumb.alt='Thumbnail for '+j.topic;thumb.loading='lazy';thumb.hidden=true;const make=button('Create thumbnail','secondary',ev=>{const b=ev.currentTarget;if(card.querySelector('.thumb-form')){card.querySelector('.thumb-form').remove();return;}const f=document.createElement('form');f.className='thumb-form';f.innerHTML='<label>Thumbnail text (optional, up to 48 characters)<input name=\"text\" maxlength=\"48\"></label><label>Notes on how it should look (saved with the thumbnail)<textarea name=\"notes\" maxlength=\"1000\" rows=\"3\" placeholder=\"For example: close-up of the speaker, bold yellow text, no logo\"></textarea></label><button type=\"submit\" class=\"small secondary\">Create thumbnail</button><div role=\"status\" aria-live=\"polite\"></div>';f.onsubmit=async e=>{e.preventDefault();const st=f.querySelector('[role=\"status\"]'),go=f.querySelector('button');go.disabled=true;st.textContent='Creating…';const body={};const t=f.elements.text.value.trim(),n=f.elements.notes.value.trim();if(t)body.text=t;if(n)body.notes=n;try{const r=await fetch('/api/publishing/jobs/'+j.id+'/thumbnail',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(body)});if(!r.ok){let d='';try{d=(await r.json()).detail||''}catch(_){}throw Error(d||('HTTP '+r.status));}thumb.src='/api/publishing/jobs/'+j.id+'/thumbnail.jpg?t='+Date.now();f.remove();}catch(err){st.textContent='Could not create the thumbnail: '+err.message;go.disabled=false;}};actions.after(f);});thumb.onload=()=>{thumb.hidden=false;make.remove()};thumb.onerror=()=>{thumb.hidden=true};thumb.src='/api/publishing/jobs/'+j.id+'/thumbnail.jpg';card.append(thumb);actions.append(make)}"
            "if(!j.reference_only&&['final_ready','publication_approval_required','publication_ready'].includes(j.state)&&j.artifacts.includes('final'))actions.append(button('Publish…','',()=>{try{sessionStorage.setItem('tubeforge:publish-job',j.id)}catch(_){}location.hash='#publishing'}));"
            "if(!['final_ready','script_approval_required','preview_ready','publication_approval_required','publication_ready','published','failed_validation','failed_exhausted','cancelled'].includes(j.state)){if(window.focusedJobId===j.id)actions.append(button('Running alone — release','secondary',()=>window.releaseFocus()));else actions.append(button('Run only this','secondary',()=>window.focusJob(j.id)))}"
            "card.append(format,actions)}async function refresh()",
        )
        dashboard = dashboard.replace(
            "const meta=card.querySelector('.muted');if(meta&&!meta.dataset.created&&!meta.textContent.includes('· Created')){const created=job.created_at?new Date(job.created_at).toLocaleString():'unknown';meta.textContent+=' · Created '+created;meta.dataset.created='true';}",
            "",
        )
        markdown_mode_controls = r"""<script>
        (() => {
          const form=document.querySelector('#createForm');
          if(!form)return;
          const toggle=document.createElement('button');toggle.type='button';toggle.className='small secondary';toggle.id='toggleMarkdownMode';toggle.textContent='Paste a markdown plan instead';toggle.style.margin='4px 0 14px';
          form.before(toggle);
          const mdPanel=document.createElement('div');mdPanel.id='markdownModePanel';mdPanel.hidden=true;
          const mdExample='## Short title\n\n```yaml\nid: my-short-id\ntitle: "Why Amazon Uses DynamoDB for Some Workloads"\nconcept: "SQL vs NoSQL: scalability and schema flexibility"\nlength_s: 60\nending: loop\nhook: "Billions of products load instantly. Is it really one relational database?"\nbeats:\n  - {t: "0-10", point: "Hook: how a product page loads fast at huge scale"}\n  - {t: "10-40", point: "Strict relational schemas get costly at huge read volume; key-value stores trade guarantees for scale"}\n  - {t: "40-60", point: "Use a key-value store for high-scale reads; keep SQL where you need joins and strong consistency"}\ncta: "Full deep-dive coming in the long-form video"\nclaims_to_verify:\n  - "Amazon uses DynamoDB for parts of its catalog and still uses relational databases elsewhere"\nsources: []\nthumbnail: {text: "SQL Dies at Scale?", visual: "SQL logo vs NoSQL logo with a VS badge"}\ntags: [system design, sql, nosql]\n```';
          mdPanel.innerHTML='<p class="sub">One <code>## Heading</code> plus exactly one fenced <code>```yaml</code> block, same format as Batch plans (<a href="/batch" target="_blank" rel="noopener">docs/batch-plans.md</a>). Required: <code>id, title, concept, beats: [{t, point}]</code>. Optional: <code>length_s</code> (30&ndash;90, default 60), <code>ending</code> (loop/debate), <code>channel</code>, <code>publish_at</code>, <code>hook</code>, <code>cta</code>, <code>claims_to_verify</code>, <code>sources</code>, <code>thumbnail: {text, visual}</code>, <code>tags</code>, <code>script</code> (your own narration; alias <code>narration</code>), <code>script_mode</code> (<code>exact</code> uses it word for word).</p><label for="studioMarkdownFile">Markdown file</label><input id="studioMarkdownFile" type="file" accept=".md,.markdown,text/markdown,text/plain"><label for="studioScriptMode">Script mode for shorts that have a script</label><select id="studioScriptMode"><option value="">As set in each short (default)</option><option value="assist">Assist: the writer fits and checks my script</option><option value="exact">Exact: use my script word for word</option></select><label for="studioMarkdownText">Markdown plan (same format as Batch plans)</label><textarea id="studioMarkdownText" data-document data-document-name="studio-plan" data-document data-document-name="studio-plan" required placeholder="'+mdExample.replace(/"/g,'&quot;')+'"></textarea><button id="studioMarkdownSubmit" type="button">Validate and create video</button><button id="studioMarkdownBack" type="button" class="secondary">Use the structured form instead</button><p id="studioMarkdownStatus" class="notice" role="status" aria-live="polite"></p>';
          form.after(mdPanel);
          function setMode(markdown){form.hidden=markdown;mdPanel.hidden=!markdown;toggle.hidden=markdown;}
          toggle.onclick=()=>setMode(true);
          mdPanel.querySelector('#studioMarkdownBack').onclick=()=>setMode(false);
          mdPanel.querySelector('#studioMarkdownFile').onchange=async event=>{const file=event.target.files[0];if(file)mdPanel.querySelector('#studioMarkdownText').value=await file.text();};
          mdPanel.querySelector('#studioMarkdownSubmit').onclick=async()=>{
            const button=mdPanel.querySelector('#studioMarkdownSubmit'),status=mdPanel.querySelector('#studioMarkdownStatus'),markdown=mdPanel.querySelector('#studioMarkdownText').value;
            if(!markdown.trim()){status.textContent='Paste a markdown plan first.';return;}
            if(window.scriptRoutingCanSubmit&&!window.scriptRoutingCanSubmit()){status.textContent='Save or reload routing defaults before queuing a plan.';return;}
            button.disabled=true;status.textContent='Validating…';
            try{
              const csrf=decodeURIComponent((document.cookie.match(/(?:^|; )tubeforge_csrf=([^;]+)/)||[])[1]||'');
              const importResponse=await fetch('/api/batch-plans/import',{method:'POST',headers:{'content-type':'application/json','x-csrf-token':csrf},body:JSON.stringify({markdown,commit:true,plan_id:'studio',script_mode:document.querySelector('#studioScriptMode')?.value||null})});
              const importData=await importResponse.json();
              if(!importResponse.ok)throw Error(Array.isArray(importData.detail)?importData.detail.map(e=>`Line ${e.line||'?'}: ${e.message||e.msg}`).join(' / '):importData.detail);
              if(!importData.items.length)throw Error('No shorts were found in this markdown plan.');
              const ids=importData.items.map(item=>item.short.id);
              status.textContent='Queuing generation…';
              const produceResponse=await fetch('/api/batch-plans/produce',{method:'POST',headers:{'content-type':'application/json','x-csrf-token':csrf},body:JSON.stringify({ids})});
              if(!produceResponse.ok)throw Error(await produceResponse.text());
              status.textContent='Generation queued. It will appear below shortly.'+(importData.cadence?.warnings?.length?' Cadence warnings: '+importData.cadence.warnings.map(w=>w.ids.join(', ')+': '+w.code).join(' · '):'')+(()=>{const left=(importData.cadence?.scope?.all_warnings||0)-(importData.cadence?.warnings?.length||0);return left>0?' ('+left+' warnings about older shorts are on the Batch plans page.)':'';})();
              mdPanel.querySelector('#studioMarkdownText').value='';
              if(typeof refresh==='function')refresh();
            }catch(error){status.textContent='Could not queue this plan: '+error.message;}
            finally{button.disabled=false;}
          };
        })();
        </script>"""
        from tubeforge.api.watermark_ui import STUDIO_SCRIPT as WATERMARK_STUDIO_SCRIPT
        from tubeforge.api.script_routing_ui import ROUTING_SCRIPT
        from tubeforge.api.script_tools_ui import SCRIPT_TOOLS_SCRIPT
        source_controls = source_controls.replace('/* SCRIPT_ROUTING_CONTROLS */', ROUTING_SCRIPT)
        source_controls = source_controls.replace("join('\n\n')", r"join('\n\n')")
        from tubeforge.api.design_system import _version as _asset_version
        dashboard = dashboard.replace("</head>", '<link rel="stylesheet" href="' + STATIC_PREFIX + '/dashboard.css?v=' + str(_asset_version("dashboard.css")) + '"></head>')
        login_session = runtime.auth.session(request.cookies.get("tubeforge_session"))
        username = (runtime.auth.username_for(login_session.user_id) or "") if login_session else ""
        dashboard = dashboard.replace('__SPA_SHELL_OPEN__', spa_shell_open(STUDIO_NAV_ITEMS)).replace('__SPA_SHELL_CLOSE__', spa_shell_close())
        assert dashboard.count('data-username=""') == 1
        dashboard = dashboard.replace('data-username=""', f'data-username="{html.escape(username)}"')
        from tubeforge.api.publishing_control_ui import _MARKUP as release_markup, _SCRIPT as release_script
        return dashboard.replace("</body>", source_controls + operations_controls + account_controls + publishing_controls + reviewer_controls + GENERATION_CONTROLS + JOB_EXTRAS_SCRIPT + markdown_mode_controls + SCRIPT_TOOLS_SCRIPT + release_markup + STUDIO_SCRIPT + "<script>" + release_script + "</script>" + LINK_INTAKE_SCRIPT + WATERMARK_STUDIO_SCRIPT + "</body>")

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon() -> Response:
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.get("/api/jobs", tags=["jobs"])
    def list_jobs(limit: int = 50, offset: int = 0, search: str = "") -> list[dict[str, object]]:
        if not 1 <= limit <= 200 or offset < 0 or len(search) > 500:
            raise HTTPException(status_code=422, detail="invalid pagination or search")
        deletable = {JobState.SCRIPT_APPROVAL_REQUIRED, JobState.PREVIEW_READY, JobState.FINAL_READY, JobState.PUBLICATION_APPROVAL_REQUIRED, JobState.FAILED_RETRYABLE, JobState.FAILED_VALIDATION, JobState.FAILED_EXHAUSTED, JobState.CANCELLED}
        payloads = []
        for job in runtime.jobs.list_recent(limit=limit, offset=offset, search=search.strip()):
            can_retry_validation, retry_identity = _can_retry_approved_asset_validation(runtime, job)
            events = runtime.events.list_for_job(job.id)
            payloads.append({
                **_job_payload(job), "topic": job.request.topic, **_clip_titles(job, runtime), "script_owner": job.request.script_owner, "script_model": job.request.script_model, "script_routing_mode": job.request.script_routing_mode, "video_style": job.request.video_style,
                "artifacts": [artifact.name for artifact in runtime.artifacts.list_for_job(job.id)],
                "script_routing": next((event.details for event in reversed(events) if event.event_type == "script_routing_completed"), None),
                "event_count": len(events),
                "latest_event": {"event_type": events[-1].event_type, "stage": events[-1].details.get("stage") if isinstance(events[-1].details.get("stage"), str) else None, "created_at": _as_ist(events[-1].created_at)} if events else None,
                "destinations": runtime.jobs.destination_intents(job.id),
                "format": {"preset": job.request.preset_name, "aspect_ratio": job.request.aspect_ratio, "duration_seconds": job.request.target_duration_seconds, "production_mode": job.request.production_mode},
                "deletable": not job.reference_only and job.claim_owner is None and job.state in deletable,
                "artifact_cleanup_eligible": job.claim_owner is None and job.state is JobState.PUBLISHED,
                "can_retry_validation": not job.reference_only and can_retry_validation,
                "paused": job.state is JobState.CANCELLED and job.resume_state is not None,
                "pausing": job.cancellation_requested_at is not None and job.state is not JobState.CANCELLED,
                "can_pause": not job.reference_only and job.state in PAUSABLE_STATES and job.cancellation_requested_at is None,
                "can_resume": not job.reference_only and job.state is JobState.CANCELLED and job.resume_state is not None and job.claim_owner is None,
                "can_retry_as_new": not job.reference_only and job.claim_owner is None and job.state in _RETRY_AS_NEW_STATES,
                "retry_script_identity": retry_identity,
            })
        return payloads

    @app.get("/api/jobs/{job_id}/studio-record", tags=["jobs"])
    def get_studio_record(job_id: str) -> dict[str, object]:
        """Return saved operator inputs and durable Codex invocation evidence."""
        try:
            job = runtime.jobs.get(job_id)
        except KeyError as error:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="job not found") from error
        commands: list[str] = []
        generation: dict[str, object] | None = None
        evidence = runtime.artifacts.get(job_id, JobState.CONTENT_GENERATING, "content_generation_evidence")
        if evidence is not None:
            try:
                saved = json.loads(Path(evidence.path).read_text(encoding="utf-8"))
                provenance, usage = saved.get("provenance") or {}, saved.get("usage") or {}
                if provenance.get("provider") == "codex-cli":
                    commands = [shlex.join(args) for args in provenance.get("commands", []) if isinstance(args, list) and all(isinstance(arg, str) for arg in args)]
                    generation = {"owner": "codex", "model": provenance.get("model")}
                elif provenance.get("provider") == "host-claude-runner":
                    # argv is not stored per call; this is the fixed shape the runner builds (prompt on stdin, schema omitted)
                    flags = ["claude", "-p", "--model", str(provenance.get("model")), "--output-format", "json", "--json-schema", "<schema>", "--no-session-persistence", "--system-prompt", "<system prompt>", "--tools", ""]
                    if provenance.get("effort"):
                        flags += ["--effort", str(provenance["effort"])]
                    commands = [shlex.join(flags) + "  # prompt via stdin; reconstructed, schema/prompt omitted"] * int(usage.get("attempts") or 1)
                    generation = {"owner": "claude", "model": provenance.get("model"), "effort": provenance.get("effort"), "choice": provenance.get("choice")}
                if generation is not None:
                    keys = ("attempts", "input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "total_cost_usd", "web_search_requests")
                    generation.update({key: usage[key] for key in keys if key in usage})
                    generation["elapsed_seconds"] = provenance.get("elapsed_seconds")
            except (OSError, ValueError, TypeError):
                pass
        return {"job_id": job_id, "request": job.request.model_dump(mode="json"), "destinations": runtime.jobs.destination_intents(job_id), "video_description": runtime.jobs.video_description(job_id), "codex_commands": commands, "generation": generation, "command_status": "recorded" if commands else "not_recorded"}

    from tubeforge.core.job_focus import FOCUS_ENDS, JobFocus, focus_path
    job_focus = JobFocus(focus_path(application_settings.pipeline.voice.artifact_root))

    @app.get("/api/job-focus", tags=["jobs"])
    def get_job_focus() -> dict[str, object]:
        """Whether one job is running alone (every other job waits) and which."""
        current = job_focus.current()
        if current is not None:
            try:
                if runtime.jobs.get(str(current["job_id"])).state in FOCUS_ENDS:
                    job_focus.clear()
                    current = None
            except KeyError:
                job_focus.clear()
                current = None
        return {"active": current is not None, "job_id": current["job_id"] if current else None, "since": current["since"] if current else None}

    @app.post("/api/jobs/{job_id}/focus", tags=["jobs"])
    def focus_job(job_id: str) -> dict[str, object]:
        """Run only this job: the worker takes nothing else until it reaches a resting state or the focus is released."""
        try:
            job = runtime.jobs.get(job_id)
        except KeyError as error:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="job not found") from error
        if job.state in FOCUS_ENDS:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This job has nothing left to run, so there is nothing to focus on.")
        job_focus.set(job_id)
        runtime.events.append(job_id, "job_focus_started", actor="local-dashboard")
        return {"active": True, "job_id": job_id}

    @app.delete("/api/job-focus", tags=["jobs"])
    def release_job_focus() -> dict[str, object]:
        current = job_focus.current()
        job_focus.clear()
        if current:
            try:
                runtime.events.append(str(current["job_id"]), "job_focus_released", actor="local-dashboard")
            except Exception:
                pass
        return {"active": False, "job_id": None}

    @app.post("/api/jobs/{job_id}/pause", tags=["jobs"])
    def pause_job(job_id: str) -> dict[str, str]:
        """Park a running or queued job at its next checkpoint; resume restarts the stage it stopped in."""
        try:
            outcome = runtime.jobs.pause(job_id, now=datetime.now(UTC))
        except KeyError as error:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="job not found") from error
        except ValueError as error:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error
        runtime.events.append(job_id, "pause_requested" if outcome == "pausing" else "job_paused", actor="local-dashboard")
        return {"status": outcome}

    @app.post("/api/jobs/{job_id}/resume", tags=["jobs"])
    def resume_job(job_id: str) -> dict[str, object]:
        try:
            job = runtime.jobs.resume_paused(job_id)
        except KeyError as error:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="job not found") from error
        except ValueError as error:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error
        runtime.events.append(job_id, "job_resumed", actor="local-dashboard", stage=job.state.value)
        return _job_payload(job)

    @app.post("/api/jobs/{job_id}/retry", status_code=status.HTTP_201_CREATED, tags=["jobs"])
    def retry_job_as_new(job_id: str, retry: RetryJobRequest) -> dict[str, object]:
        """Start a fresh job from a failed one, optionally with an edited request; the failed job and its allowances stay untouched."""
        try:
            job = runtime.jobs.get(job_id)
        except KeyError as error:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="job not found") from error
        if job.claim_owner is not None or job.state not in _RETRY_AS_NEW_STATES:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="only an idle failed or cancelled job can be retried")
        try:
            new_request = ContentRequest.model_validate(retry.request) if retry.request is not None else job.request
        except ValidationError as error:
            detail = "; ".join(f"{'.'.join(str(part) for part in item['loc']) or 'request'}: {item['msg']}" for item in error.errors())
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=detail) from error
        _reject_retired_format(new_request, application_settings)
        new_request = _fit_prompt(new_request, application_settings)   # an oversized retry is trimmed (or refused with numbers) before it is queued
        destinations = tuple(item["account_id"] for item in runtime.jobs.destination_intents(job_id))
        try:
            created = runtime.jobs.create(uuid4().hex, new_request, destination_account_ids=destinations, video_description=runtime.jobs.video_description(job_id))
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        runtime.events.append(created.id, "job_created", topic=created.request.topic, review_mode=created.request.review_mode)
        runtime.events.append(created.id, "job_retried_from", source_job_id=job_id, request_edited=new_request != job.request)
        runtime.events.append(job_id, "job_retry_started", new_job_id=created.id)
        return {**_job_payload(created), "retried_from": job_id, "request_edited": new_request != job.request}

    @app.post("/api/jobs/{job_id}/retry-validation", tags=["jobs"])
    def retry_approved_validation(job_id: str, decision: RetryApprovedValidationRequest, request: Request) -> dict[str, object]:
        """Resume only an intact, exact-approved asset checkpoint after validation code is repaired."""
        try:
            job = runtime.jobs.get(job_id)
            can_retry, identity = _can_retry_approved_asset_validation(runtime, job)
            if not can_retry or identity is None:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="job is not eligible for approved asset-checkpoint recovery")
            if decision.expected_script_identity != identity:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="approved script identity changed; reload Studio before retrying")
            auth_session = runtime.auth.session(request.cookies.get("tubeforge_session"))
            actor = f"admin:{auth_session.user_id}" if auth_session is not None else "local-dashboard"
            resumed = runtime.jobs.retry_approved_asset_validation(
                job_id, package_identity=identity, actor=actor,
            )
        except KeyError as error:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="job not found") from error
        except ValueError as error:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error
        return {"job_id": job_id, "state": resumed.state.value, "resumed_from": JobState.ASSET_ACQUISITION.value, "script_identity": identity}

    @app.get("/api/content-profiles", tags=["videos"])
    def content_profiles() -> dict[str, object]:
        config = application_settings.pipeline.codex
        identities = sorted(set(config.voice_profiles) | {config.default_channel_identity})
        claude = application_settings.pipeline.claude
        suffix = "" if claude.enabled else " — not enabled"
        models = [
            {"id": "sonnet-medium", "label": "Claude Sonnet 5.5 · medium effort (default)" + suffix, "enabled": claude.enabled},
            {"id": "opus", "label": "Claude Opus 5.5 · high effort" + suffix, "enabled": claude.enabled},
            {"id": "gpt-sol", "label": "Codex · " + config.model, "enabled": True},
        ]
        policy = routing_policy.get()
        all_models = models
        if policy['mode'] == 'codex_only':
            models = [model for model in models if model['id'] == 'gpt-sol']
        elif policy['mode'] == 'claude_only':
            models = [model for model in models if model['id'] != 'gpt-sol']
        default_model = policy['preferred_model']
        return {"default_identity": config.default_channel_identity, "script_models": models, "all_script_models": all_models, "default_script_model": default_model, "profiles": [{"identity": name, "uses_default": name not in config.voice_profiles} for name in identities]}

    @app.get("/api/voices", tags=["voices"])
    def list_voices(profile: Literal['standard', 'kahani'] = 'standard') -> list[dict[str, str]]:
        """Expose only configured local voices; no remote voice service is used."""
        pipeline = application_settings.pipeline
        if profile == 'kahani':
            return ([{'id':voice, 'label':'Hindi · '+voice, 'provider':'kokoro', 'language':'hi'}
                     for voice in hindi_voice_ids] if hindi_preview_provider is not None else [])
        options = [
            {"id": voice, "label": voice.replace("_", " ").title(), "provider": "kokoro"}
            for voice in pipeline.kokoro.voices
            if pipeline.kokoro.enabled and pipeline.voice_provider in {"kokoro", "hybrid", "hybrid-http"}
        ]
        if pipeline.voice_provider in {"piper", "piper-http", "hybrid", "hybrid-http"}:
            label = "Piper local voice" if pipeline.voice_provider == "piper-http" else "Piper reliable fallback"
            options.append({"id": "piper", "label": label, "provider": pipeline.voice_provider})
        return options

    @app.get("/api/presets", tags=["videos"])
    def list_video_presets() -> list[dict[str, object]]:
        return [
            {
                "name": name,
                "label": ("Shorts" if preset.aspect_ratio == "9:16" else name.replace("-", " ").title()) + f" — {preset.aspect_ratio}, {preset.minimum_duration_seconds}–{preset.maximum_duration_seconds}s",
                "duration_seconds": preset.duration_seconds,
                "minimum_duration_seconds": preset.minimum_duration_seconds,
                "maximum_duration_seconds": preset.maximum_duration_seconds,
                "aspect_ratio": preset.aspect_ratio,
                "default": name == application_settings.pipeline.video_generation.default_preset,
            }
            for name, preset in application_settings.pipeline.video_generation.presets.items()
        ]

    @app.get("/api/music", tags=["music"])
    def list_music() -> list[dict[str, object]]:
        """The two reserved, always-available entries first (no licence to show, nothing to
        preview — one is generated per video, the other is no track at all), then every
        approved catalog track, previewable via GET /api/music/{name}/preview."""
        reserved = [
            {"name": SYNTHESIZED_MUSIC_NAME, "reserved": True, "previewable": False,
             "license_name": "Not a licensed track — generated locally for this video", "duration_seconds": None},
            {"name": NO_MUSIC_NAME, "reserved": True, "previewable": False,
             "license_name": "No track is mixed in", "duration_seconds": None},
        ]
        catalog = runtime.orchestrator.music_catalog
        if catalog is None:
            return reserved
        return reserved + [
            {**track.model_dump(mode="json", exclude={"path"}), "reserved": False, "previewable": True}
            for track in catalog.list()
        ]

    @app.post("/api/music", status_code=status.HTTP_201_CREATED, tags=["music"])
    async def upload_music(
        request: Request,
        name: str,
        filename: str,
        source_url: str = "",
        license_name: str = "",
        license_url: str = "",
        attribution_required: bool = False,
        attribution: str = "",
        publishing_allowed: bool | None = None,
    ) -> dict[str, object]:
        catalog = runtime.orchestrator.music_catalog
        if catalog is None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="music catalog is not configured")
        payload = bytearray()
        async for chunk in request.stream():
            payload.extend(chunk)
            if len(payload) > catalog.max_bytes:
                raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="music upload exceeds the 50 MB limit")
        try:
            record = catalog.upload(
                name=name,
                filename=filename,
                payload=bytes(payload),
                source_url=source_url,
                license_name=license_name,
                license_url=license_url,
                attribution_required=attribution_required,
                attribution=attribution,
                publishing_allowed=publishing_allowed,
            )
        except ProviderValidationError as error:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from error
        return record.model_dump(mode="json", exclude={"path"})

    @app.get("/api/music/{name}/preview", tags=["music"])
    def preview_music(name: str) -> FileResponse:
        """Stream a real, operator-approved catalog track so it can be heard before selecting
        it — the synthesized default and "no background music" have no fixed file to stream
        (synthesized is generated per video, picked from the topic; "none" means no track)."""
        if name in RESERVED_MUSIC_NAMES:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="this entry has no fixed audio to preview")
        catalog = runtime.orchestrator.music_catalog
        if catalog is None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="music catalog is not configured")
        try:
            record = catalog.resolve(name)
        except ProviderValidationError as error:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from error
        return FileResponse(record.path, filename=Path(record.path).name)

    @app.get("/api/voices/{voice_id}/preview", tags=["voices"])
    def preview_voice(voice_id: str) -> FileResponse:
        """Return one persistent local sample for the selected configured voice."""
        available = {item["id"] for item in [*list_voices(), *list_voices('kahani')]}
        if voice_id not in available:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="voice is not available")
        path = cached_voice_preview_path(voice_id)
        with voice_preview_lock:
            if not valid_voice_preview(path):
                try:
                    provider = hindi_preview_provider if voice_id in hindi_voice_ids else runtime.orchestrator.voice
                    provider.synthesize(
                        VoiceRequest(
                            text=speech_text.prepare(hindi_preview_text if voice_id in hindi_voice_ids else voice_preview_text, "hi" if voice_id in hindi_voice_ids else "en"),
                            language="hi" if voice_id in hindi_voice_ids else "en",
                            voice_id=voice_id,
                            section_id="dashboard-preview",
                            phrase_id="dashboard-preview-v1",
                            output_path=str(path),
                        )
                    )
                except (ProviderValidationError, RetryableProviderError) as error:
                    raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=f"voice preview is unavailable: {error}") from error
        if not valid_voice_preview(path):
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="voice preview was not created")
        return FileResponse(path, media_type="audio/wav", filename=f"{voice_id}-preview.wav", headers={"Cache-Control": "private, max-age=31536000, immutable"})

    @app.get("/api/jobs/{job_id}/events", tags=["jobs"])
    def get_job_events(job_id: str) -> list[dict[str, object]]:
        try:
            runtime.jobs.get(job_id)
        except KeyError as error:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="job not found") from error
        return [
            {"id": event.id, "event_type": event.event_type, "details": event.details, "created_at": _as_ist(event.created_at)}
            for event in runtime.events.list_for_job(job_id)
        ]

    @app.get("/api/jobs/{job_id}/diagnostics", tags=["jobs"])
    def get_job_diagnostics(job_id: str) -> dict[str, object]:
        try:
            job = runtime.jobs.get(job_id)
        except KeyError as error:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="job not found") from error
        events = runtime.events.list_for_job(job_id, limit=2_000)
        evidence = _saved_json(runtime, job_id, "content_generation_evidence")
        research = _saved_json(runtime, job_id, "source_research")
        return {"job_id": job_id, **summarize_stage_events(events, attempt_count=job.attempt_count, failure_message=job.failure_message),
                "ai_usage": summarize_ai_usage(evidence, research)}

    @app.get("/api/jobs/{job_id}/diagnostics.jsonl", tags=["jobs"])
    def download_job_diagnostics(job_id: str) -> Response:
        try:
            runtime.jobs.get(job_id)
        except KeyError as error:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="job not found") from error
        rows = [
            json.dumps({"event_type": event.event_type, "created_at": _as_ist(event.created_at).isoformat(), **event.details}, sort_keys=True)
            for event in runtime.events.list_for_job(job_id, limit=2_000)
            if event.event_type in {"stage_started", "stage_execution", "job_retry_scheduled", "job_error", "job_claimed", "job_claim_released"}
        ]
        return Response("\n".join(rows) + ("\n" if rows else ""), media_type="application/x-ndjson", headers={"Content-Disposition": f'attachment; filename="{job_id}-diagnostics.jsonl"'})

    @app.get("/api/jobs/{job_id}", tags=["jobs"])
    def get_job(job_id: str) -> dict[str, object]:
        try:
            return _job_payload(runtime.jobs.get(job_id))
        except KeyError as error:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="job not found") from error

    @app.delete("/api/jobs/{job_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["jobs"])
    def delete_job(job_id: str) -> None:
        """Delete a paused/completed local generation and only its own artifacts."""
        try:
            runtime.events.append(job_id, "delete_requested", actor="local-dashboard")
            artifacts = runtime.jobs.delete_completed_or_paused(job_id)
        except KeyError as error:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="job not found") from error
        except ValueError as error:
            runtime.events.append(job_id, "delete_rejected", reason=str(error))
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error
        root = Path(runtime.orchestrator.artifact_root).resolve()
        for artifact in artifacts:
            path = Path(artifact.path).resolve()
            if path.is_relative_to(root) and path.is_file():
                path.unlink()
        job_directory = root / job_id
        if job_directory.is_dir():
            # The directory is a fully resolved child of the configured
            # artifact root and the DB deletion above only permits this job.
            # Remove empty nested source/analysis/clip directories as well.
            shutil.rmtree(job_directory)
        runtime.events.append(job_id, "delete_completed", artifact_count=len(artifacts))

    @app.delete("/api/jobs/{job_id}/artifacts", status_code=status.HTTP_204_NO_CONTENT, tags=["artifacts"])
    def delete_published_local_artifacts(job_id: str) -> None:
        """Reclaim published media without deleting the durable publication audit."""
        try:
            job = runtime.jobs.get(job_id)
        except KeyError as error:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="job not found") from error
        if job.claim_owner is not None or job.state is not JobState.PUBLISHED:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="local artifact cleanup is available only after publication is complete")
        artifacts = runtime.artifacts.remove_for_job(job_id)
        root = Path(runtime.orchestrator.artifact_root).resolve()
        for artifact in artifacts:
            path = Path(artifact.path).resolve()
            if path.is_relative_to(root) and path.is_file():
                path.unlink()
        job_directory = root / job_id
        if job_directory.is_dir():
            shutil.rmtree(job_directory)
        runtime.events.append(job_id, "local_artifacts_removed", actor="local-dashboard", artifact_count=len(artifacts))

    @app.post("/api/jobs/{job_id}/approvals/{gate}", tags=["approvals"])
    def decide(job_id: str, gate: ApprovalGate, decision: ApprovalRequest) -> dict[str, object]:
        """Record one immutable approval; the worker validates identities before use."""
        if gate is ApprovalGate.CLIP_REVIEW:
            raise HTTPException(status_code=409, detail="Clip rights review requires the dedicated review action.")
        try:
            job = runtime.jobs.get(job_id)
            reviewed_identity = decision.reviewed_identity
            if gate is ApprovalGate.SCRIPT:
                package = runtime.artifacts.get(job_id, JobState.CONTENT_GENERATING, "content_package")
                if package is None:
                    raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="script is unavailable")
                if job.request.prompt_version in ("m6-content-kahani-v1", "m6-content-illustrated-v1"):
                    if not _artifact_file_matches(package):
                        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="script is unavailable or changed")
                    if reviewed_identity is None:
                        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=("Review the Kahani script before approving it" if job.request.prompt_version == "m6-content-kahani-v1" else "Review the script before approving it"))
                if reviewed_identity is not None and reviewed_identity != package.checksum_sha256:
                    raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="script changed; reload before approving")
                reviewed_identity = package.checksum_sha256
            if gate is ApprovalGate.PREVIEW:
                manifest = runtime.artifacts.get(job_id, JobState.PREVIEW_RENDERING, "preview_manifest")
                if manifest is None:
                    raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="preview manifest is unavailable")
                import json
                preview_identity = str(json.loads(Path(manifest.path).read_text(encoding="utf-8"))["render_identity"])
                if reviewed_identity is not None and reviewed_identity != preview_identity:
                    raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="preview changed; reload before approving")
                reviewed_identity = preview_identity
            runtime.approvals.record(
                uuid4().hex,
                job_id,
                gate,
                decision.status,
                actor=decision.actor,
                reviewed_identity=reviewed_identity,
            )
            runtime.events.append(job_id, "approval_recorded", gate=gate.value, status=decision.status.value, actor=decision.actor, reviewed_identity=reviewed_identity)
        except KeyError as error:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="job not found") from error
        except ValueError as error:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error
        return {"job_id": job_id, "gate": gate, "status": decision.status}

    @app.get("/api/jobs/{job_id}/script", tags=["jobs"])
    def get_script(job_id: str) -> dict[str, object]:
        """Return the current immutable content package for human review."""
        try:
            job = runtime.jobs.get(job_id)
            if job.reference_only:
                reference = runtime.artifacts.get(job_id, JobState.FINAL_READY, "reference_script")
                if reference is None or not _artifact_file_matches(reference):
                    raise HTTPException(status_code=409, detail="reference script is unavailable or changed")
                return {"reference_only": True, "script": json.loads(Path(reference.path).read_text(encoding="utf-8"))}
            artifact = runtime.artifacts.get(job_id, JobState.CONTENT_GENERATING, "content_package")
            if artifact is None:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="script is unavailable")
            if job.request.prompt_version == "m6-content-illustrated-v1":
                if not _artifact_file_matches(artifact):
                    raise HTTPException(status_code=409, detail="Illustrated script is unavailable or changed")
                from tubeforge.pipeline.illustrated_short import build_content_package as build_illustrated_package
                from tubeforge.rendering.illustrated.schema import IllustratedPlan
                try:
                    package = json.loads(Path(artifact.path).read_text(encoding="utf-8"))
                    plan = IllustratedPlan.model_validate(package["illustrated_plan"])
                    if package != build_illustrated_package(plan, package["request"]["sources"], package.get("audio_preset") or "standard"):
                        raise ValueError("package contents differ from the plan")
                except (ValueError, KeyError, TypeError, OSError) as error:
                    raise HTTPException(status_code=409, detail="Illustrated script package is invalid") from error
                return {"package": package, "reviewed_identity": artifact.checksum_sha256,
                        "skill_checks": None, "direction": None, "editable": False, "ai_revision_allowed": False,
                        "target_duration_seconds": job.request.target_duration_seconds}
            if job.request.prompt_version == "m6-content-kahani-v1":
                if not _artifact_file_matches(artifact):
                    raise HTTPException(status_code=409, detail="Kahani script is unavailable or changed")
                from tubeforge.pipeline.kahani_short import build_content_package
                from tubeforge.rendering.kahani.schema import KahaniPlan
                try:
                    package = json.loads(Path(artifact.path).read_text(encoding="utf-8"))
                    plan = KahaniPlan.model_validate(package["kahani_plan"])
                    sources = package["request"]["sources"]
                    if package != build_content_package(plan, sources):
                        raise ValueError("package contents differ from the plan")
                except (ValueError, KeyError, TypeError, OSError) as error:
                    raise HTTPException(status_code=409, detail="Kahani script package is invalid") from error
                return {"package": package, "reviewed_identity": artifact.checksum_sha256,
                        "skill_checks": None, "direction": None, "editable": False,
                        "ai_revision_allowed": job.state is JobState.SCRIPT_APPROVAL_REQUIRED and job.claim_owner is None,
                        "target_duration_seconds": job.request.target_duration_seconds}
            package = ContentPackage.model_validate_json(Path(artifact.path).read_text(encoding="utf-8"))
            checks = None
            if package.hook_options:
                from tubeforge.providers.content.youtube_skills import evaluate
                try:
                    checks = evaluate(package)
                except ValueError as failure:
                    checks = {"status": "review_needed", "reason": str(failure)}
                except Exception as failure:
                    checks = {"status": "unavailable", "reason": str(failure)}
            from tubeforge.pipeline.direction import direction_report
            context = None
            saved = runtime.artifacts.get(job_id, JobState.CONTENT_GENERATING, "direction_context")
            if saved is not None:
                payload = Path(saved.path).read_bytes() if Path(saved.path).is_file() else b""
                if hashlib.sha256(payload).hexdigest() != saved.checksum_sha256:
                    raise HTTPException(status_code=409, detail="direction context is unavailable or changed")
                context = json.loads(payload)
                if context.get("job_id") != job_id or context.get("channel_identity") != package.request.channel_identity:
                    raise HTTPException(status_code=409, detail="direction context does not match this video")
            return {"package": package.model_dump(mode="json"), "reviewed_identity": artifact.checksum_sha256,
                    "skill_checks": checks, "direction": direction_report(package, context)}
        except KeyError as error:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="job not found") from error

    @app.post('/api/jobs/{job_id}/ai-script-revision', status_code=201, tags=['jobs'])
    def ai_script_revision(job_id: str, value: ScriptAIRevisionRequest, request: Request):
        login = runtime.auth.session(request.cookies.get('tubeforge_session'))
        if login is None:
            raise HTTPException(401, detail='Studio sign-in is required')
        from tubeforge.pipeline.ai_script_revision import queue_ai_script_revision
        try:
            child = queue_ai_script_revision(runtime, job_id, instruction=value.instruction,
                expected_checksum=value.expected_checksum, actor=login.user_id,
                request_transform=lambda value: _fit_prompt(value, application_settings))
            return {'job_id': child, 'parent_job_id':job_id, 'state':JobState.CONTENT_GENERATING.value}
        except KeyError as error:
            raise HTTPException(404, detail=str(error)) from error
        except (ValueError, ProviderValidationError) as error:
            raise HTTPException(409, detail=str(error)) from error

    @app.post("/api/jobs/{job_id}/script-revision-prompt", tags=["jobs"])
    def script_revision_prompt(job_id: str, revision: ScriptRevisionPromptRequest) -> dict[str, object]:
        """Prepare explicit skill/context for an operator's external Codex revision."""
        try:
            job = runtime.jobs.get(job_id)
            if job.state is not JobState.SCRIPT_APPROVAL_REQUIRED or job.claim_owner is not None:
                raise HTTPException(status_code=409, detail="revision requires an unclaimed pending script review")
            if job.request.prompt_version in ("m6-content-kahani-v1", "m6-content-illustrated-v1"):
                raise HTTPException(status_code=409, detail=("Kahani script revision is not available here" if job.request.prompt_version == "m6-content-kahani-v1" else "Script revision is not available for this video type here"))
            package = ContentPackage.model_validate(runtime.orchestrator._required_json(job_id, JobState.CONTENT_GENERATING, "content_package"))
            from tubeforge.providers.content.prompts import build_revision_prompt, prompt_evidence
            prompt = build_revision_prompt(package, revision.instruction, max_chars=settings.pipeline.codex.max_prompt_chars)
            evidence = prompt_evidence(prompt)
            runtime.events.append(job_id, "script_revision_prompt_prepared", **evidence)
            return {"prompt": prompt, "reviewed_identity": runtime.artifacts.get(job_id, JobState.CONTENT_GENERATING, "content_package").checksum_sha256, "evidence": evidence}
        except KeyError as error:
            raise HTTPException(status_code=404, detail="job not found") from error
        except (ValueError, ProviderValidationError) as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

    @app.post("/api/jobs/{job_id}/script-revision", tags=["jobs"])
    def revise_script(job_id: str, revision: ScriptRevisionRequest) -> dict[str, object]:
        """Save a local narration revision and require approval of its exact bytes."""
        try:
            job = runtime.jobs.get(job_id)
            if job.state is not JobState.SCRIPT_APPROVAL_REQUIRED or job.claim_owner is not None:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="script revisions are allowed only while an unclaimed script approval is pending")
            if job.request.prompt_version in ("m6-content-kahani-v1", "m6-content-illustrated-v1"):
                raise HTTPException(status_code=409, detail=("Kahani script revision is not available here" if job.request.prompt_version == "m6-content-kahani-v1" else "Script revision is not available for this video type here"))
            current = runtime.orchestrator._required_json(job_id, JobState.CONTENT_GENERATING, "content_package")
            package = ContentPackage.model_validate(current)
            if len(revision.narrations) != len(package.script_sections):
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="revision must include one narration for every script section")
            sections = tuple(section.model_copy(update={"narration": narration.strip()}) for section, narration in zip(package.script_sections, revision.narrations, strict=True))
            package = ContentPackage.model_validate({**package.model_dump(mode="json"), "script_sections": [section.model_dump(mode="json") for section in sections]})
            if job.request.aspect_ratio == "9:16":
                validate_video_package(package, job.request, provider_name="Revised")
            artifact = runtime.orchestrator._replace_json(
                job_id,
                JobState.CONTENT_GENERATING,
                "content_package",
                package.model_dump(mode="json"),
            )
            runtime.orchestrator._replace_json(
                job_id,
                JobState.CONTENT_GENERATING,
                "video_plan",
                video_plan_from_package(package, aspect_ratio=job.request.aspect_ratio).model_dump(mode="json"),
            )
            runtime.orchestrator._replace_json(
                job_id,
                JobState.CONTENT_GENERATING,
                "script_revision",
                {"actor": revision.actor, "content_package_checksum": artifact.checksum_sha256},
            )
            runtime.events.append(job_id, "script_revised", actor=revision.actor, content_package_checksum=artifact.checksum_sha256)
        except KeyError as error:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="job not found") from error
        except ProviderValidationError as error:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from error
        except ValueError as error:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from error
        return {"job_id": job_id, "reviewed_identity": artifact.checksum_sha256}

    @app.post("/api/jobs/{job_id}/scene-revisions", status_code=status.HTTP_201_CREATED, tags=["jobs"])
    def revise_scene(job_id: str, revision: SceneRevisionRequest) -> dict[str, object]:
        """Fork one scene into a paused draft; the original job stays immutable."""
        changes = revision.model_dump(exclude_none=True, exclude={"scene_id", "expected_content_sha256", "actor"})
        try:
            child_id, identity = create_scene_revision(
                runtime, job_id, scene_id=revision.scene_id,
                expected_content_sha256=revision.expected_content_sha256,
                actor=revision.actor, changes=changes,
            )
        except KeyError as error:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="job not found") from error
        except StaleSceneRevision as error:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error
        except (ValueError, ValidationError, ProviderValidationError) as error:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from error
        return {"job_id": child_id, "parent_job_id": job_id, "scene_id": revision.scene_id, "reviewed_identity": identity, "state": JobState.SCRIPT_APPROVAL_REQUIRED.value}

    @app.get("/api/jobs/{job_id}/artifacts/{name}", tags=["artifacts"])
    def get_artifact(job_id: str, name: str, download: bool = False) -> FileResponse:
        """Serve a registered logical artifact name or its exact file name; ``?download=1`` sends it as a named file."""
        artifact = next(
            (
                item
                for item in runtime.artifacts.list_for_job(job_id)
                if item.name == name or Path(item.path).name == name
            ),
            None,
        )
        if artifact is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="artifact not found")
        path = Path(artifact.path)
        if not path.is_file():
            raise HTTPException(status_code=status.HTTP_410_GONE, detail="artifact is unavailable")
        media_type = {
            ".mp4": "video/mp4", ".png": "image/png", ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg", ".wav": "audio/wav", ".mp3": "audio/mpeg", ".m4a": "audio/mp4",
            ".srt": "text/plain; charset=utf-8", ".txt": "text/plain; charset=utf-8", ".md": "text/plain; charset=utf-8",
            ".vtt": "text/vtt; charset=utf-8", ".zip": "application/zip",
        }.get(path.suffix.lower(), "application/json")
        filename = f"{job_id[:12]}-{artifact.name}{path.suffix.lower()}" if download else None
        return FileResponse(path, media_type=media_type, filename=filename)

    @app.get("/api/jobs/{job_id}/artifacts/{name}/location", tags=["artifacts"])
    def get_artifact_location(job_id: str, name: str) -> dict:
        """Where the file lives on the server, for scp: the dashboard sees /app/data, the host path comes from Settings."""
        artifact = next((item for item in runtime.artifacts.list_for_job(job_id) if item.name == name or Path(item.path).name == name), None)
        if artifact is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="artifact not found")
        path = Path(artifact.path)
        return {**_host_location(path), "container_path": str(path), "size_bytes": path.stat().st_size if path.is_file() else None}

    def _host_location(path: Path) -> dict:
        import shlex
        from tubeforge.core import runtime_settings as runtime_values
        parts = path.parts
        relative = Path(*parts[parts.index("data") + 1:]) if "data" in parts else Path(path.name)
        shared = runtime_values.shared()
        host_path = str(Path(str(shared.value("dashboard.host_data_path", os.environ.get("TUBEFORGE_HOST_DATA_PATH") or "data"))) / relative)
        target = str(shared.value("dashboard.ssh_target", "ua"))
        return {"host_path": host_path, "scp": f"scp {shlex.quote(target)}:{shlex.quote(host_path)} ."}

    @app.get("/api/jobs/{job_id}/details", tags=["artifacts"])
    def get_generation_details(job_id: str) -> dict:
        """Description, credits and every attached file (paths, scp, inline text) for the Description & files panel."""
        from tubeforge.reference import generation_extras
        try:
            return generation_extras.details(runtime, job_id, _host_location)
        except KeyError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="job not found") from exc

    def _voice_examples_root() -> Path:
        return Path(runtime.orchestrator.artifact_root).resolve().parent / "voice-examples"

    @app.get("/api/voice-examples", tags=["voices"])
    def list_voice_examples() -> list[dict]:
        """Saved narration examples (for comparison only): one folder per example with meta.json and voice.m4a/voice.wav."""
        from tubeforge.media import voice_examples
        return voice_examples.listing(_voice_examples_root(), _host_location)

    @app.get("/api/voice-examples/{slug}/audio", tags=["voices"])
    def voice_example_audio(slug: str, download: bool = False) -> FileResponse:
        from tubeforge.media import voice_examples
        path = voice_examples.audio_path(_voice_examples_root(), slug)
        if path is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="voice example not found")
        disposition = "attachment" if download else "inline"
        return FileResponse(path, media_type="audio/mp4" if path.suffix == ".m4a" else "audio/wav",
                            headers={"Content-Disposition": f'{disposition}; filename="{slug}{path.suffix}"'})

    return app
