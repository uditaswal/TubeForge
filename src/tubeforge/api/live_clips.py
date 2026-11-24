"""Authenticated live-clipping routes (see docs/clip-live-handoff.md). Saving a moment never approves or publishes it."""
from __future__ import annotations

import shutil
from typing import Any

from fastapi import HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field

from tubeforge.live_clips.limits import current_limits, live_root
from tubeforge.live_clips.sources import display_host, provider_for
from tubeforge.live_clips.store import LiveError, LiveStore


class StartRecording(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str = Field(min_length=3, max_length=2000)
    title: str | None = Field(default=None, max_length=200)


class SaveMoment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    seconds: int = Field(ge=2, le=600)
    request_id: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


def register_live_routes(app, runtime, settings) -> LiveStore:
    store = LiveStore(runtime.database.session_factory, live_root())
    app.state.live_store = store

    def owner(request: Request) -> str:
        session = runtime.auth.session(request.cookies.get("tubeforge_session"))
        if session is None:
            raise HTTPException(status_code=401, detail="Studio sign-in is required")
        return str(session.user_id)

    def guarded(call):
        try:
            return call()
        except LiveError as error:
            raise HTTPException(status_code=error.status, detail=str(error)) from error

    @app.get("/api/live/status", tags=["clips"])
    def live_status(request: Request) -> dict[str, Any]:
        who, limits = owner(request), current_limits()
        return {"recorder_online": store.recorder_online(),
                "recordings": store.list(who), "captures": store.list_captures(who, limit=20),
                "limits": {"buffer_seconds": limits.buffer_seconds, "max_capture_seconds": limits.max_capture_seconds, "max_recordings": limits.max_recordings}}

    @app.post("/api/live/recordings", status_code=status.HTTP_201_CREATED, tags=["clips"])
    def start_recording(value: StartRecording, request: Request) -> dict[str, Any]:
        who, limits = owner(request), current_limits()
        provider = provider_for(value.source.strip())
        if provider is None:
            raise HTTPException(status_code=422, detail="Use a public https stream link (an HLS .m3u8 or direct media URL).")
        root = live_root()
        root.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(root).free < limits.max_buffer_bytes + limits.min_free_bytes:
            raise HTTPException(status_code=507, detail="There is not enough free disk space to start a recording safely (buffer cap plus the free-space margin; Settings, Live clipping).")
        title = (value.title or "").strip() or f"Live recording from {display_host(value.source)}"
        view = guarded(lambda: store.create_recording(who, value.source.strip(), provider.name, title, limits=limits))
        return view | {"recorder_online": store.recorder_online()}

    @app.post("/api/live/recordings/{recording_id}/stop", tags=["clips"])
    def stop_recording(recording_id: str, request: Request) -> dict[str, Any]:
        return guarded(lambda: store.request_stop(owner(request), recording_id))

    @app.post("/api/live/recordings/{recording_id}/captures", status_code=status.HTTP_201_CREATED, tags=["clips"])
    def save_moment(recording_id: str, value: SaveMoment, request: Request) -> dict[str, Any]:
        return guarded(lambda: store.create_capture(owner(request), recording_id, value.seconds, value.request_id))

    @app.get("/api/live/captures/{capture_id}", tags=["clips"])
    def capture_status(capture_id: str, request: Request) -> dict[str, Any]:
        return guarded(lambda: store.get_capture(owner(request), capture_id))

    @app.delete("/api/live/captures/{capture_id}", tags=["clips"])
    def cancel_capture(capture_id: str, request: Request) -> dict[str, Any]:
        return guarded(lambda: store.cancel_capture(owner(request), capture_id))

    return store
