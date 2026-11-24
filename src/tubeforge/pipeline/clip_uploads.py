"""Owner-bound, resumable uploads of local recordings that become normal clip jobs.

Parts are written atomically under ``<root>/incoming/<id>``; finalization assembles, hashes and probes them, moves the
file to ``<root>/sources/<id>.<ext>`` and creates exactly one job (its id is derived from the session id). Every step
can be repeated: a repeated part, a repeated finish and a restart in the middle all converge on the same result.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Callable
from uuid import uuid4

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from tubeforge.clipping.stored_upload import EXTENSIONS, stored_upload_url
from tubeforge.core import runtime_settings
from tubeforge.db.clip_uploads import ClipUploadPartRecord, ClipUploadSessionRecord

FINALIZE_LEASE_SECONDS = 600
MIN_CHUNK_BYTES = 256 * 1024
_NAME_SAFE = re.compile(r"[^A-Za-z0-9._ -]+")


class UploadError(Exception):
    status = 400


class UploadNotFound(UploadError):
    status = 404


class UploadConflict(UploadError):
    status = 409


class UploadInvalid(UploadError):
    status = 422


@dataclass(frozen=True)
class Limits:
    max_bytes: int
    max_seconds: int
    chunk_bytes: int
    session_hours: int
    keep_days: int
    min_free_bytes: int


def current_limits() -> Limits:
    """Read at the point of use so a Settings change applies to the next upload without a restart."""
    shared = runtime_settings.shared()
    return Limits(
        max_bytes=int(shared.value("clip_uploads.max_gb", 6)) * 1_000_000_000,
        max_seconds=int(shared.value("clip_uploads.max_minutes", 240)) * 60,
        chunk_bytes=int(shared.value("clip_uploads.chunk_mb", 8)) * 1_000_000,
        session_hours=int(shared.value("clip_uploads.session_hours", 24)),
        keep_days=int(shared.value("clip_uploads.keep_days", 7)),
        min_free_bytes=int(shared.value("clip_uploads.min_free_gb", 5)) * 1_000_000_000,
    )


def probe_media(ffprobe: str) -> Callable[[Path], dict[str, Any]]:
    def probe(path: Path) -> dict[str, Any]:
        try:
            done = subprocess.run([ffprobe, "-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of", "json", str(path)],
                                  capture_output=True, text=True, timeout=60, check=False)
            data = json.loads(done.stdout or "{}") if done.returncode == 0 else {}
        except (OSError, ValueError, subprocess.SubprocessError):
            data = {}
        streams = [item.get("codec_type") for item in data.get("streams", [])]
        try:
            duration = float((data.get("format") or {}).get("duration"))
        except (TypeError, ValueError):
            duration = 0.0
        return {"video": "video" in streams, "audio": "audio" in streams, "duration": duration}
    return probe


def _now() -> datetime:
    return datetime.now(UTC)


def _fsync_dir(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class ClipUploadService:
    def __init__(self, session_factory: sessionmaker[Session], root: Path, *, ffprobe: str = "ffprobe",
                 create_job: Callable[[str, dict[str, Any], str, float], str] | None = None,
                 probe: Callable[[Path], dict[str, Any]] | None = None) -> None:
        """``create_job(job_id, options, upload_id, duration)`` creates the clip job and returns its id; it must raise
        ``IntegrityError`` (or return the existing id) when ``job_id`` already exists."""
        self.sessions, self.root = session_factory, Path(root)
        self.create_job, self.probe = create_job, probe or probe_media(ffprobe)
        (self.root / "incoming").mkdir(parents=True, exist_ok=True)
        (self.root / "sources").mkdir(parents=True, exist_ok=True)

    # ---- paths -------------------------------------------------------------------------------------------------
    def _incoming(self, upload_id: str) -> Path:
        return self.root / "incoming" / upload_id

    def source_path(self, upload_id: str, extension: str) -> Path:
        return self.root / "sources" / f"{upload_id}.{extension}"

    # ---- sessions ----------------------------------------------------------------------------------------------
    def _owned(self, db: Session, owner: str, upload_id: str) -> ClipUploadSessionRecord:
        row = db.get(ClipUploadSessionRecord, upload_id) if re.fullmatch(r"[0-9a-f]{32}", upload_id or "") else None
        if row is None or row.owner_user_id != owner:
            raise UploadNotFound("upload not found")  # the same answer for a missing and a foreign upload
        return row

    @staticmethod
    def _extension(filename: str) -> str:
        extension = Path(filename).suffix.lower().lstrip(".")
        if extension not in EXTENSIONS:
            raise UploadInvalid("Choose a video file: " + ", ".join("." + item for item in EXTENSIONS) + ".")
        return extension

    def create(self, owner: str, filename: str, size_bytes: int, chunk_bytes: int | None = None) -> dict[str, Any]:
        limits = current_limits()
        extension = self._extension(filename)
        if not isinstance(size_bytes, int) or size_bytes <= 0:
            raise UploadInvalid("The file is empty.")
        if size_bytes > limits.max_bytes:
            raise UploadInvalid(f"That file is {size_bytes / 1e9:.1f} GB; the limit is {limits.max_bytes // 1_000_000_000} GB (Settings, Clip uploads).")
        free = shutil.disk_usage(self.root).free
        if free < size_bytes * 2 + limits.min_free_bytes:
            raise UploadInvalid("There is not enough free disk space for this upload right now.")
        chunk = min(max(int(chunk_bytes or limits.chunk_bytes), MIN_CHUNK_BYTES), limits.chunk_bytes)
        total = -(-size_bytes // chunk)
        now = _now()
        clean = _NAME_SAFE.sub("_", Path(filename).name)[:200] or f"recording.{extension}"
        row = ClipUploadSessionRecord(id=uuid4().hex, owner_user_id=owner, filename=clean, extension=extension, size_bytes=size_bytes,
                                      chunk_bytes=chunk, total_chunks=total, state="open", created_at=now, updated_at=now,
                                      expires_at=now + timedelta(hours=limits.session_hours))
        with self.sessions.begin() as db:
            db.add(row)
        self._incoming(row.id).mkdir(parents=True, exist_ok=True)
        try:
            self.reclaim()
        except OSError:
            pass  # cleanup must never block a new upload
        return self.status(owner, row.id)

    def status(self, owner: str, upload_id: str) -> dict[str, Any]:
        with self.sessions() as db:
            row = self._owned(db, owner, upload_id)
            parts = sorted(db.scalars(select(ClipUploadPartRecord.idx).where(ClipUploadPartRecord.session_id == upload_id)))
            received = int(db.scalar(select(func.coalesce(func.sum(ClipUploadPartRecord.size_bytes), 0)).where(ClipUploadPartRecord.session_id == upload_id)) or 0)
            return {"id": row.id, "filename": row.filename, "state": row.state, "error": row.error, "size_bytes": row.size_bytes,
                    "chunk_bytes": row.chunk_bytes, "total_chunks": row.total_chunks, "received_parts": parts, "received_bytes": received,
                    "progress": round(received / row.size_bytes, 4) if row.size_bytes else 0.0, "job_id": row.job_id,
                    "duration_seconds": row.duration_seconds, "expires_at": _utc(row.expires_at).isoformat()}

    # ---- parts -------------------------------------------------------------------------------------------------
    def expected_size(self, row: ClipUploadSessionRecord, index: int) -> int:
        return row.size_bytes - row.chunk_bytes * (row.total_chunks - 1) if index == row.total_chunks - 1 else row.chunk_bytes

    def put_part(self, owner: str, upload_id: str, index: int, data: bytes, claimed_sha256: str | None = None) -> dict[str, Any]:
        digest = hashlib.sha256(data).hexdigest()
        with self.sessions() as db:
            row = self._owned(db, owner, upload_id)
            if row.state != "open":
                raise UploadConflict(f"This upload is {row.state}; start a new one.")
            if _utc(row.expires_at) <= _now():
                raise UploadConflict("This upload expired; start a new one.")
            if not 0 <= index < row.total_chunks:
                raise UploadInvalid("No such part.")
            if len(data) != self.expected_size(row, index):
                raise UploadInvalid(f"Part {index} must be {self.expected_size(row, index)} bytes (got {len(data)}).")
            if claimed_sha256 and claimed_sha256.lower() != digest:
                raise UploadInvalid("Part checksum does not match; send it again.")
            existing = db.get(ClipUploadPartRecord, (upload_id, index))
            if existing is not None:
                if existing.sha256 == digest:
                    return {"part": index, "duplicate": True}
                raise UploadConflict(f"Part {index} was already stored with different content.")
            directory = self._incoming(upload_id)
            directory.mkdir(parents=True, exist_ok=True)
            target, temporary = directory / f"{index:06d}.part", directory / f"{index:06d}.{uuid4().hex}.tmp"
            with open(temporary, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, target)
            _fsync_dir(directory)
            try:
                db.add(ClipUploadPartRecord(session_id=upload_id, idx=index, size_bytes=len(data), sha256=digest))
                db.execute(update(ClipUploadSessionRecord).where(ClipUploadSessionRecord.id == upload_id).values(updated_at=_now()))
                db.commit()
            except IntegrityError:  # a concurrent request stored the same part first
                db.rollback()
                again = db.get(ClipUploadPartRecord, (upload_id, index))
                if again is not None and again.sha256 == digest:
                    return {"part": index, "duplicate": True}
                raise UploadConflict(f"Part {index} was already stored with different content.")
        return {"part": index, "duplicate": False}

    # ---- finish ------------------------------------------------------------------------------------------------
    def _result(self, row: ClipUploadSessionRecord) -> dict[str, Any]:
        return {"id": row.id, "state": row.state, "job_id": row.job_id, "sha256": row.sha256, "duration_seconds": row.duration_seconds,
                "stored_url": stored_upload_url(row.id)}

    def finish(self, owner: str, upload_id: str, options: dict[str, Any]) -> dict[str, Any]:
        if self.create_job is None:
            raise UploadError("job creation is not configured")
        limits, now = current_limits(), _now()
        with self.sessions.begin() as db:
            row = self._owned(db, owner, upload_id)
            if row.state == "complete":
                return self._result(row)
            if row.state in {"cancelled", "expired", "rejected", "reclaimed"}:
                raise UploadConflict(f"This upload is {row.state}" + (f": {row.error}" if row.error else "") + ".")
            if row.state == "finalizing" and row.finalizing_since and _utc(row.finalizing_since) > now - timedelta(seconds=FINALIZE_LEASE_SECONDS):
                raise UploadConflict("This upload is being finalized; try again in a moment.")
            if row.state == "open" and _utc(row.expires_at) <= now:
                raise UploadConflict("This upload expired; start a new one.")
            claimed = db.execute(update(ClipUploadSessionRecord).where(ClipUploadSessionRecord.id == upload_id, ClipUploadSessionRecord.state == row.state)
                                 .values(state="finalizing", finalizing_since=now, updated_at=now)).rowcount
            if claimed != 1:
                raise UploadConflict("This upload is being finalized; try again in a moment.")
            parts = {idx: size for idx, size in db.execute(select(ClipUploadPartRecord.idx, ClipUploadPartRecord.size_bytes).where(ClipUploadPartRecord.session_id == upload_id))}
            meta = (row.extension, row.total_chunks, row.size_bytes)
        extension, total, size = meta
        missing = [index for index in range(total) if index not in parts]
        if missing or sum(parts.values()) != size:
            self._release(upload_id)
            raise UploadConflict(f"{len(missing)} part(s) are missing (first: {missing[:5]}); resume the upload.")
        destination = self.source_path(upload_id, extension)
        try:
            digest, duration = self._assemble(upload_id, extension, total, size, destination, limits)
        except UploadInvalid as error:
            self._reject(upload_id, str(error))
            raise
        except BaseException:
            self._release(upload_id)
            raise
        try:
            job_id = self._ensure_job(upload_id, options, duration)
        except BaseException:
            self._release(upload_id)  # the source stays stored; finishing again creates the job
            raise
        with self.sessions.begin() as db:
            db.execute(update(ClipUploadSessionRecord).where(ClipUploadSessionRecord.id == upload_id)
                       .values(state="complete", sha256=digest, duration_seconds=duration, job_id=job_id, finalizing_since=None, error=None, updated_at=_now()))
            row = self._owned(db, owner, upload_id)
            result = self._result(row)
        with self.sessions.begin() as db:
            db.execute(delete(ClipUploadPartRecord).where(ClipUploadPartRecord.session_id == upload_id))
        shutil.rmtree(self._incoming(upload_id), ignore_errors=True)
        return result

    def _release(self, upload_id: str) -> None:
        with self.sessions.begin() as db:
            db.execute(update(ClipUploadSessionRecord).where(ClipUploadSessionRecord.id == upload_id, ClipUploadSessionRecord.state == "finalizing")
                       .values(state="open", finalizing_since=None, updated_at=_now()))

    def _reject(self, upload_id: str, message: str) -> None:
        with self.sessions.begin() as db:
            db.execute(update(ClipUploadSessionRecord).where(ClipUploadSessionRecord.id == upload_id)
                       .values(state="rejected", error=message[:500], finalizing_since=None, updated_at=_now()))
        shutil.rmtree(self._incoming(upload_id), ignore_errors=True)

    def _assemble(self, upload_id: str, extension: str, total: int, size: int, destination: Path, limits: Limits) -> tuple[str, float]:
        if destination.is_file():  # a repeated finish after the move: trust the stored bytes only if they match
            digest, written = self._hash_file(destination)
            if written == size:
                return digest, self._validated_duration(destination, limits)
            destination.unlink()
        directory = self._incoming(upload_id)
        staging = directory / "assembled.tmp"
        digest = hashlib.sha256()
        written = 0
        with open(staging, "wb") as out:
            for index in range(total):
                part = directory / f"{index:06d}.part"
                try:
                    chunk = part.read_bytes()
                except OSError as error:
                    raise UploadConflict(f"Part {index} is missing on disk; resume the upload.") from error
                digest.update(chunk)
                out.write(chunk)
                written += len(chunk)
            out.flush()
            os.fsync(out.fileno())
        if written != size:
            staging.unlink(missing_ok=True)
            raise UploadConflict("The stored parts do not add up to the file size; resume the upload.")
        try:
            duration = self._validated_duration(staging, limits)
        except UploadInvalid:
            staging.unlink(missing_ok=True)
            raise
        os.replace(staging, destination)
        _fsync_dir(destination.parent)
        return digest.hexdigest(), duration

    def _validated_duration(self, path: Path, limits: Limits) -> float:
        info = self.probe(path)
        if not info.get("video") or float(info.get("duration") or 0) <= 0:
            raise UploadInvalid("That file is not a playable video (no video stream was found).")
        if float(info["duration"]) > limits.max_seconds:
            raise UploadInvalid(f"That video is {info['duration'] / 60:.0f} minutes; the limit is {limits.max_seconds // 60} (Settings, Clip uploads).")
        return float(info["duration"])

    @staticmethod
    def _hash_file(path: Path) -> tuple[str, int]:
        digest, total = hashlib.sha256(), 0
        with open(path, "rb") as handle:
            for block in iter(lambda: handle.read(1 << 20), b""):
                digest.update(block)
                total += len(block)
        return digest.hexdigest(), total

    def _ensure_job(self, upload_id: str, options: dict[str, Any], duration: float) -> str:
        job_id = f"upload-{upload_id}"
        try:
            return self.create_job(job_id, options, upload_id, duration)
        except IntegrityError:
            return job_id  # the job was already created by an earlier, interrupted finish

    # ---- cancel and cleanup ------------------------------------------------------------------------------------
    def cancel(self, owner: str, upload_id: str) -> dict[str, Any]:
        with self.sessions.begin() as db:
            row = self._owned(db, owner, upload_id)
            if row.state == "complete":
                raise UploadConflict("This upload already started a clip job; delete that job instead.")
            if row.state == "finalizing":
                raise UploadConflict("This upload is being finalized; wait a moment.")
            if row.state == "open":
                row.state, row.updated_at = "cancelled", _now()
            state = row.state
        shutil.rmtree(self._incoming(upload_id), ignore_errors=True)
        return {"id": upload_id, "state": state}

    def reclaim(self, now: datetime | None = None) -> dict[str, int]:
        """Free abandoned work. Sources that a job still references are never touched."""
        now, limits = now or _now(), current_limits()
        counts = {"expired": 0, "stray": 0, "sources": 0, "rows": 0}
        with self.sessions.begin() as db:
            for row in db.scalars(select(ClipUploadSessionRecord).where(ClipUploadSessionRecord.state == "open", ClipUploadSessionRecord.expires_at <= now)):
                row.state, row.updated_at, counts["expired"] = "expired", now, counts["expired"] + 1
                shutil.rmtree(self._incoming(row.id), ignore_errors=True)
            known = set(db.scalars(select(ClipUploadSessionRecord.id)))
            stale = now - timedelta(hours=limits.session_hours)
            for directory in (self.root / "incoming").iterdir() if (self.root / "incoming").is_dir() else ():
                if directory.name not in known and datetime.fromtimestamp(directory.stat().st_mtime, UTC) < stale:
                    shutil.rmtree(directory, ignore_errors=True)
                    counts["stray"] += 1
            cutoff = now - timedelta(days=limits.keep_days)
            from tubeforge.db.models import PipelineJobRecord
            for row in db.scalars(select(ClipUploadSessionRecord).where(ClipUploadSessionRecord.state == "complete", ClipUploadSessionRecord.updated_at < cutoff)):
                if row.job_id and db.get(PipelineJobRecord, row.job_id) is not None:
                    continue  # a job still uses this source (and later revisions will)
                self.source_path(row.id, row.extension).unlink(missing_ok=True)
                self.source_path(row.id, row.extension).with_suffix(".moment.json").unlink(missing_ok=True)  # live captures' sidecar
                row.state, row.updated_at, counts["sources"] = "reclaimed", now, counts["sources"] + 1
            old = list(db.scalars(select(ClipUploadSessionRecord.id).where(
                ClipUploadSessionRecord.state.in_(("cancelled", "expired", "rejected", "reclaimed")), ClipUploadSessionRecord.updated_at < cutoff)))
            if old:
                db.execute(delete(ClipUploadPartRecord).where(ClipUploadPartRecord.session_id.in_(old)))
                db.execute(delete(ClipUploadSessionRecord).where(ClipUploadSessionRecord.id.in_(old)))
            counts["rows"] = len(old)
        return counts
