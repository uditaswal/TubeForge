"""Authenticated, owner-bound upload routes for local recordings that become clip jobs (see docs/clip-upload-handoff.md)."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field

from tubeforge.clipping.stored_upload import stored_upload_url
from tubeforge.domain.contracts import ContentRequest, SourceReference
from tubeforge.pipeline.clip_uploads import ClipUploadService, UploadError


class UploadStart(BaseModel):
    model_config = ConfigDict(extra="forbid")
    filename: str = Field(min_length=1, max_length=255)
    size_bytes: int = Field(ge=1)
    chunk_bytes: int | None = Field(default=None, ge=1)


class UploadFinish(BaseModel):
    model_config = ConfigDict(extra="forbid")
    clip_count: int = Field(default=1, ge=1, le=12)
    max_duration_seconds: int = Field(default=60, ge=10, le=900)
    captions_enabled: bool = False
    guidance: str | None = Field(default=None, max_length=1_000)


def upload_root() -> Path:
    return Path(os.environ.get("TUBEFORGE_CLIP_UPLOAD_ROOT") or "data/clip-uploads")


def clip_request_for_upload(upload_id: str, filename: str, options: dict[str, Any]) -> ContentRequest:
    """The same clip request a pasted link makes, with the stored upload as its source."""
    url = stored_upload_url(upload_id)
    title = (Path(filename).stem.strip() or "Uploaded recording")[:500]
    guidance = (options.get("guidance") or "").strip()
    return ContentRequest(
        topic=title, angle="Find self-contained, high-energy moments in the source video.",
        target_duration_seconds=max(30, int(options.get("max_duration_seconds", 60))), language="en", audience="general",
        prompt_version="source-clip-v1", sources=(SourceReference(source_id="source-video", url=url, title=title),),
        review_mode="auto", captions_enabled=bool(options.get("captions_enabled", False)), production_mode="source_clip", source_url=url,
        clip_count=int(options.get("clip_count", 1)), notes=((guidance,) if guidance else ()),
    )


def register_clip_upload_routes(app, runtime, settings) -> ClipUploadService:
    def create_job(job_id: str, options: dict[str, Any], upload_id: str, duration: float) -> str:
        if not settings.pipeline.source_clips.enabled:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="source clipping is disabled")
        with service.sessions() as db:
            from tubeforge.db.clip_uploads import ClipUploadSessionRecord
            filename = db.get(ClipUploadSessionRecord, upload_id).filename
        job = runtime.jobs.create(job_id, clip_request_for_upload(upload_id, filename, options))
        runtime.events.append(job.id, "source_clip_job_created", source_url=str(job.request.source_url), clip_count=job.request.clip_count, upload_id=upload_id)
        return job.id

    service = ClipUploadService(runtime.database.session_factory, upload_root(), ffprobe=str(settings.pipeline.voice.ffprobe_executable), create_job=create_job)
    app.state.clip_uploads = service

    def owner(request: Request) -> str:
        session = runtime.auth.session(request.cookies.get("tubeforge_session"))
        if session is None:
            raise HTTPException(status_code=401, detail="Studio sign-in is required")
        return str(session.user_id)

    def guarded(call):
        try:
            return call()
        except UploadError as error:
            raise HTTPException(status_code=error.status, detail=str(error)) from error

    @app.post("/api/clip-uploads", status_code=status.HTTP_201_CREATED, tags=["clips"])
    def start_upload(value: UploadStart, request: Request) -> dict[str, Any]:
        return guarded(lambda: service.create(owner(request), value.filename, value.size_bytes, value.chunk_bytes))

    @app.get("/api/clip-uploads/{upload_id}", tags=["clips"])
    def upload_status(upload_id: str, request: Request) -> dict[str, Any]:
        return guarded(lambda: service.status(owner(request), upload_id))

    @app.put("/api/clip-uploads/{upload_id}/parts/{index}", tags=["clips"])
    async def put_part(upload_id: str, index: int, request: Request) -> dict[str, Any]:
        who = owner(request)
        declared = request.headers.get("content-length")
        if declared and declared.isdigit() and int(declared) > 70_000_000:
            raise HTTPException(status_code=413, detail="A part can be at most 64 MB.")
        body = await request.body()
        return guarded(lambda: service.put_part(who, upload_id, index, body, request.headers.get("x-chunk-sha256")))

    @app.post("/api/clip-uploads/{upload_id}/finish", tags=["clips"])
    def finish_upload(upload_id: str, value: UploadFinish, request: Request) -> dict[str, Any]:
        return guarded(lambda: service.finish(owner(request), upload_id, value.model_dump()))

    @app.delete("/api/clip-uploads/{upload_id}", tags=["clips"])
    def cancel_upload(upload_id: str, request: Request) -> dict[str, Any]:
        return guarded(lambda: service.cancel(owner(request), upload_id))

    return service
