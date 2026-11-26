"""Creates the clip job for a saved capture, the same kind of job an upload makes."""
from __future__ import annotations

from typing import Any, Callable

from tubeforge.api.clip_uploads import clip_request_for_upload
from tubeforge.db.clip_uploads import ClipUploadSessionRecord


def make_job_creator(jobs, events, session_factory, settings) -> Callable[[str, dict[str, Any], str, float], str]:
    def create_job(job_id: str, options: dict[str, Any], upload_id: str, duration: float) -> str:
        if not settings.pipeline.source_clips.enabled:
            raise RuntimeError("source clipping is disabled in the configuration")
        with session_factory() as db:
            filename = db.get(ClipUploadSessionRecord, upload_id).filename
        try:
            job = jobs.create(job_id, clip_request_for_upload(upload_id, filename, options))
        except Exception:  # noqa: BLE001 - a repeat after an interruption: the job already exists
            try:
                return jobs.get(job_id).id
            except KeyError:
                raise
        events.append(job.id, "source_clip_job_created", source_url=str(job.request.source_url), clip_count=job.request.clip_count, upload_id=upload_id, origin="live_capture")
        return job.id
    return create_job
