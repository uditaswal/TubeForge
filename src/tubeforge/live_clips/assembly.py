"""Turn a queued capture into a stored clip source and a normal clip job.

The selected interval is joined from the buffered segments and cut exactly, then moved atomically into the durable
upload store (``<clip-upload-root>/sources/<id>.mp4``) with a ``<id>.moment.json`` sidecar that tells the clip adapter
the moment is already chosen, so no AI selection call is made. The job is the same kind of source-clip job an upload
makes; nothing here approves or publishes it.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable

from sqlalchemy.orm import Session, sessionmaker

from tubeforge.db.clip_uploads import ClipUploadSessionRecord
from tubeforge.live_clips.media import assemble_command, probe
from tubeforge.live_clips.store import LiveStore

DURATION_TOLERANCE = 1.0
HEARTBEAT_SECONDS = 8


class AssemblyError(Exception):
    """The capture could not be saved; the message is shown to the operator."""


def upload_store_root() -> Path:
    return Path(os.environ.get("TUBEFORGE_CLIP_UPLOAD_ROOT") or "data/clip-uploads")


def _fsync(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    temporary = path.with_suffix(path.suffix + ".part")
    temporary.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
    _fsync(temporary)
    os.replace(temporary, path)
    _fsync(path.parent)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def short_title(reason: str | None, trigger: str | None) -> str:
    """The title burned into the clip: short and readable. The full reason stays on the capture and in the sidecar."""
    if not reason or trigger == "manual" or reason == "manual":
        return "Live moment"
    labels: list[str] = []
    for part in reason.split(";"):
        label = part.split("(")[0].split(":")[0].strip().lower()
        if label and label not in labels:
            labels.append(label)
    return ("Live moment: " + ", ".join(labels))[:60] if labels else "Live moment"


class CaptureAssembler:
    def __init__(self, store: LiveStore, session_factory: sessionmaker[Session], create_job: Callable[[str, dict[str, Any], str, float], str], *,
                 ffmpeg: str = "ffmpeg", ffprobe: str = "ffprobe", clock: Callable[[], float] = time.time) -> None:
        self.store, self.sessions, self.create_job = store, session_factory, create_job
        self.ffmpeg, self.ffprobe, self.clock = ffmpeg, ffprobe, clock

    def assemble(self, capture: dict[str, Any], recording: dict[str, Any], heartbeat: Callable[[], bool], *, captions: bool = False) -> dict[str, str]:
        """Returns ``{"upload_id", "job_id"}``. Safe to run again after a crash at any point."""
        capture_id = capture["id"]
        upload_id = capture_id
        source = upload_store_root() / "sources" / f"{upload_id}.mp4"
        (upload_store_root() / "sources").mkdir(parents=True, exist_ok=True)
        if not (source.is_file() and source.with_suffix(".moment.json").is_file()):
            duration = self._cut(capture, heartbeat, source)
            write_json_atomic(source.with_suffix(".moment.json"), {
                "start": 0.0, "end": round(duration, 3), "title": short_title(capture.get("reason"), capture.get("trigger")), "reason": capture.get("reason"), "trigger": capture.get("trigger"),
                "capture_id": capture_id, "recording_id": capture["recording_id"], "source_interval": [capture["start_offset"], capture["end_offset"]]})
        else:
            duration = probe(source, self.ffprobe)["duration"]
        filename = f"{recording['title'][:80]} live clip.mp4"
        job_id = self._adopt(upload_id, capture["owner"], filename, source, duration, captions)
        return {"upload_id": upload_id, "job_id": job_id}

    def _cut(self, capture: dict[str, Any], heartbeat: Callable[[], bool], destination: Path) -> float:
        segments = self.store.segments_for(capture["recording_id"], capture["start_offset"], capture["end_offset"])
        directory = self.store.recording_dir(capture["recording_id"])
        if not segments or any(not (directory / s["filename"]).is_file() for s in segments):
            raise AssemblyError("The buffered stream no longer holds this moment.")
        staging = self.store.root / "captures" / capture["id"]
        staging.mkdir(parents=True, exist_ok=True)
        listing = staging / "segments.txt"
        listing.write_text("".join("file '{}'\n".format(str((directory / s["filename"]).resolve()).replace("'", "'\\''")) for s in segments), encoding="utf-8")
        output = staging / "capture.mp4.part"
        output.unlink(missing_ok=True)
        wanted = capture["end_offset"] - capture["start_offset"]
        command = assemble_command(self.ffmpeg, listing, output, skip=capture["start_offset"] - segments[0]["start_offset"], duration=wanted)
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        last = self.clock()
        try:
            while process.poll() is None:
                time.sleep(0.5)
                if self.clock() - last >= HEARTBEAT_SECONDS:
                    last = self.clock()
                    if not heartbeat():
                        raise AssemblyError("The capture lease was lost while it was being saved.")
        except BaseException:
            process.kill()
            process.wait()
            output.unlink(missing_ok=True)
            raise
        error = (process.stderr.read() if process.stderr else "")[-300:]
        info = probe(output, self.ffprobe) if output.is_file() else {"video": False, "duration": 0.0}
        if process.returncode != 0 or not info["video"]:
            output.unlink(missing_ok=True)
            raise AssemblyError("ffmpeg could not join the segments." + (f" ({error.strip()})" if error.strip() else ""))
        if abs(info["duration"] - wanted) > DURATION_TOLERANCE:
            output.unlink(missing_ok=True)
            raise AssemblyError(f"The saved clip is {info['duration']:.1f} s but {wanted:.1f} s was selected; the buffer has a hole in this interval.")
        _fsync(output)
        os.replace(output, destination)
        _fsync(destination.parent)
        for leftover in staging.glob("*"):
            leftover.unlink(missing_ok=True)
        staging.rmdir()
        return info["duration"]

    def _adopt(self, upload_id: str, owner: str, filename: str, source: Path, duration: float, captions: bool) -> str:
        """Record the stored source as a finished upload and create its clip job (once, whatever was interrupted before)."""
        with self.sessions.begin() as db:
            row = db.get(ClipUploadSessionRecord, upload_id)
            if row is None:
                now = datetime.now(UTC)
                size = source.stat().st_size
                db.add(ClipUploadSessionRecord(id=upload_id, owner_user_id=owner, filename=re.sub(r"[^A-Za-z0-9._ -]+", "_", filename)[:200], extension="mp4",
                                               size_bytes=size, chunk_bytes=max(size, 1), total_chunks=1, state="complete", sha256=_sha256(source),
                                               duration_seconds=duration, created_at=now, updated_at=now, expires_at=now))
            stored_name = row.filename if row is not None else re.sub(r"[^A-Za-z0-9._ -]+", "_", filename)[:200]
        options = {"clip_count": 1, "max_duration_seconds": max(10, min(900, int(duration) + 5)), "captions_enabled": captions, "guidance": None}
        job_id = self.create_job(f"upload-{upload_id}", options, upload_id, duration)
        with self.sessions.begin() as db:
            row = db.get(ClipUploadSessionRecord, upload_id)
            if row is not None and row.job_id is None:
                row.job_id, row.updated_at = job_id, datetime.now(UTC)
        return job_id
