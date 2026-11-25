"""Gameplay-layout helpers for the clip editor: a source frame to crop on and a local camera proposal.

Both are read-only and make no model, network or writer call; they never admit, select or approve a revision.
"""
from pathlib import Path

from fastapi import HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field

from tubeforge.domain.states import JobState
from tubeforge.pipeline import clip_gameplay
from tubeforge.pipeline.clip_review import _document


class DetectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ranges_us: list[tuple[int, int]] = Field(min_length=1, max_length=64)


def register_gameplay_routes(app, runtime, service, actor):
    root = Path(app.state.settings.pipeline.voice.artifact_root)

    def retained(job_id: str, name: str) -> Path:
        try:
            service().revision_status(job_id, name)
            info = _document(runtime.artifacts.get(job_id, JobState.SOURCE_INSPECTING, "source_metadata"), root)
        except (ValueError, OSError, KeyError, TypeError) as error:
            raise HTTPException(409, str(error)) from error
        path = clip_gameplay.retained_source(root, str(info.get("id") or ""))
        if path is None:
            raise HTTPException(409, "The source video is not stored on this machine (the clip was analysed from audio only), so there are no frames to crop. Gameplay without a camera still works.")
        return path

    @app.get("/api/clip-jobs/{job_id}/clips/{name}/source-frame", tags=["clips"])
    async def frame(job_id: str, name: str, t_us: int, request: Request):
        actor(request)
        if not 0 <= t_us <= 172_800_000_000:
            raise HTTPException(422, "Choose a time inside the source")
        path = retained(job_id, name)
        try:
            data, size = await run_in_threadpool(clip_gameplay.source_frame, path, t_us / 1_000_000)
        except (OSError, ValueError, Exception) as error:  # ffmpeg failures and unreadable times
            raise HTTPException(409, f"No frame could be read at that time ({type(error).__name__}).") from error
        return Response(data, media_type="image/jpeg", headers={"X-Source-Width": str(size[0]), "X-Source-Height": str(size[1]), "Cache-Control": "private, max-age=300"})

    @app.post("/api/clip-jobs/{job_id}/clips/{name}/camera-detection", tags=["clips"])
    async def detection(job_id: str, name: str, body: DetectRequest, request: Request):
        actor(request)
        if any(not 0 <= a < b for a, b in body.ranges_us) or sum(b - a for a, b in body.ranges_us) > 600_000_000:
            raise HTTPException(422, "Send source ranges of at most ten minutes in total")
        path = retained(job_id, name)
        return await run_in_threadpool(clip_gameplay.detect_camera, path, [(a / 1e6, b / 1e6) for a, b in body.ranges_us])
