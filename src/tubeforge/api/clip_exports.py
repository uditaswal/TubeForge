"""Multi-select ZIP export of finished clips (see docs/clip-export-handoff.md).

The browser names clips by (job id, artifact name, expected checksum); it never sends a path. Each reference is
resolved server-side against the job's clip manifest and artifact registry, must sit inside the artifact folder, and
is hashed while it is written into the ZIP: if the bytes differ from the checksum the operator selected, nothing is
offered for download. The ZIP is built on disk (scratch space) in a ``.part`` file and renamed when complete; it holds
only the selected MP4s and is deleted after it is downloaded, on failure, and when it expires.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import threading
import time
import unicodedata
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import HTTPException, Request, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.background import BackgroundTask

from tubeforge.core import runtime_settings
from tubeforge.domain.states import JobState

CHUNK = 1024 * 1024
_ARTIFACT = re.compile(r"^[a-z0-9_]{1,60}$")
_EXPORT_ID = re.compile(r"^[0-9a-f]{32}$")


class ExportError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


class ExportItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_id: str = Field(min_length=1, max_length=64)
    artifact: str = Field(pattern=_ARTIFACT.pattern)
    checksum_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class ExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[ExportItem] = Field(min_length=1, max_length=200)


class Limits:
    def __init__(self) -> None:
        shared = runtime_settings.shared()
        self.max_clips = int(shared.value("clip_exports.max_clips", 20))
        self.max_bytes = int(shared.value("clip_exports.max_mb", 1000)) * 1_000_000
        self.max_concurrent = int(shared.value("clip_exports.max_concurrent", 1))
        self.keep_seconds = int(shared.value("clip_exports.keep_minutes", 30)) * 60
        self.min_free_bytes = int(shared.value("clip_exports.min_free_gb", 2)) * 1_000_000_000


def export_root() -> Path:
    override = os.environ.get("TUBEFORGE_CLIP_EXPORT_ROOT")
    return Path(override) if override else Path(os.environ.get("TMPDIR") or "data/tmp") / "clip-exports"


def slug(text: object, limit: int = 60) -> str:
    """Readable ASCII file-name part: lower case words joined by hyphens."""
    plain = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:limit].strip("-") or "clip"


def archive_names(entries: list[dict[str, Any]]) -> list[str]:
    """``NN-title-jobid.mp4`` for each clip; a repeated name gets a counter, so no two files collide."""
    seen: dict[str, int] = {}
    names = []
    for entry in entries:
        base = f"{int(entry['index']):02d}-{slug(entry['title'])}-{'revision-' + str(entry['revision_id'])[:8] + '-' if entry.get('kind') == 'revision' else ''}{str(entry['job_id'])[:8]}"
        count = seen.get(base.lower(), 0) + 1
        seen[base.lower()] = count
        names.append(f"{base}.mp4" if count == 1 else f"{base}-{count}.mp4")
    return names


def sweep(root: Path, max_age_seconds: float, now: float | None = None) -> int:
    """Delete export files (finished, partial or sidecar) older than the keep time."""
    removed, now = 0, now or time.time()
    if not root.is_dir():
        return 0
    for path in root.iterdir():
        try:
            if path.is_file() and now - path.stat().st_mtime > max_age_seconds:
                path.unlink()
                removed += 1
        except OSError:
            continue
    return removed


class _Gate:
    """Bounds how many ZIPs this process builds at once."""

    def __init__(self) -> None:
        self.lock, self.active = threading.Lock(), 0

    def enter(self, limit: int) -> bool:
        with self.lock:
            if self.active >= limit:
                return False
            self.active += 1
            return True

    def leave(self) -> None:
        with self.lock:
            self.active = max(0, self.active - 1)


def _hash_matches(path: Path) -> str | None:
    try:
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(CHUNK), b""):
                digest.update(block)
        return digest.hexdigest()
    except OSError:
        return None


def register_clip_export_routes(app, runtime, settings) -> None:
    gate = _Gate()
    artifact_root = Path(settings.pipeline.voice.artifact_root)

    def owner(request: Request) -> str:
        session = runtime.auth.session(request.cookies.get("tubeforge_session"))
        if session is None:
            raise HTTPException(status_code=401, detail="Studio sign-in is required")
        return str(session.user_id)

    def manifest_entries(job_id: str) -> dict[str, dict[str, Any]]:
        artifact = runtime.artifacts.get(job_id, JobState.CLIP_RENDERING, "clip_manifest")
        if artifact is None or not Path(artifact.path).is_file():
            return {}
        try:
            data = json.loads(Path(artifact.path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return {str(entry.get("name")): entry for entry in data.get("clips", []) if isinstance(entry, dict)}

    def resolve(item: ExportItem, limits: Limits) -> dict[str, Any]:
        label = f"clip {item.artifact} of job {item.job_id[:8]}"
        try:
            job = runtime.jobs.get(item.job_id)
        except KeyError:
            raise ExportError(404, f"The job for {label} no longer exists. Reload the Clips page.") from None
        if job.request.production_mode != "source_clip" or job.request.clip_of:
            raise ExportError(403, f"{label.capitalize()} is not a finished clip, so it cannot be exported here.")
        revision_id = item.artifact[len("clip_revision_"):] if re.fullmatch(r"clip_revision_[0-9a-f]{32}", item.artifact) else None
        if revision_id is not None:
            from tubeforge.db.models import ClipRevisionRecord
            with runtime.database.session_factory() as db:
                row = db.get(ClipRevisionRecord, revision_id)
                clip_name = row.clip_name if row is not None and row.job_id == job.id and row.state == "ready" else None
            if clip_name is None:
                raise ExportError(403, f"{label.capitalize()} is not a finished revision of this job.")
            entry = manifest_entries(job.id).get(clip_name) or {}
            title = (entry.get("candidate") or {}).get("hook_title") or job.request.topic
            media = runtime.artifacts.get(revision_id, JobState.CLIP_RENDERING, item.artifact) or runtime.artifacts.get(job.id, JobState.CLIP_RENDERING, item.artifact)
            if media is None:
                raise ExportError(410, f"The revision file for {label} (\"{title}\") is no longer available.")
            if media.checksum_sha256 != item.checksum_sha256:
                raise ExportError(409, f"{label.capitalize()} (\"{title}\") changed after you selected it. Reload the Clips page and select it again.")
            registered, recorded, label = media, media.checksum_sha256, f"revision of clip {clip_name} of job {item.job_id[:8]}"
        else:
            entry = manifest_entries(job.id).get(item.artifact)
            if entry is None:
                raise ExportError(403, f"{label.capitalize()} is not one of this job's finished clips.")
            clip_name = item.artifact
            title = (entry.get("candidate") or {}).get("hook_title") or job.request.topic
            registered = next((a for a in runtime.artifacts.list_for_job(job.id) if a.name == item.artifact), None)
            recorded = entry.get("checksum_sha256")
            if recorded != item.checksum_sha256 or (registered is not None and registered.checksum_sha256 != item.checksum_sha256):
                raise ExportError(409, f"{label.capitalize()} (\"{title}\") changed after you selected it. Reload the Clips page and select it again.")
        raw = Path(str((registered.path if registered is not None else entry.get("path")) or ""))
        try:
            path, root = raw.resolve(strict=True), artifact_root.resolve(strict=True)
        except (OSError, RuntimeError):
            raise ExportError(410, f"The file for {label} (\"{title}\") is no longer available. It may have been deleted; make the clips again.") from None
        if raw.is_symlink() or not path.is_file() or not path.is_relative_to(root) or path.suffix.lower() != ".mp4":
            raise ExportError(403, f"{label.capitalize()} is not an exportable MP4 inside the TubeForge artifact folder.")
        size = path.stat().st_size
        if size > limits.max_bytes:
            raise ExportError(413, f"{label.capitalize()} is {size / 1e6:.0f} MB, over the {limits.max_bytes // 1_000_000} MB export limit (Settings, Clip exports).")
        index = next((n for n, name in enumerate(manifest_entries(job.id), 1) if name == clip_name), 1)
        return {"job_id": job.id, "artifact": item.artifact, "checksum_sha256": item.checksum_sha256, "path": path, "bytes": size, "title": title, "index": index, "label": label,
                "kind": "revision" if revision_id else "original", "revision_id": revision_id}

    def build(resolved: list[dict[str, Any]], names: list[str], target: Path) -> None:
        part = target.with_suffix(".zip.part")
        try:
            with zipfile.ZipFile(part, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as archive:
                for item, name in zip(resolved, names):
                    info = zipfile.ZipInfo(name, date_time=time.localtime(item["path"].stat().st_mtime)[:6])
                    info.compress_type, info.external_attr = zipfile.ZIP_STORED, 0o644 << 16
                    digest = hashlib.sha256()
                    try:
                        with item["path"].open("rb") as source, archive.open(info, "w", force_zip64=item["bytes"] > 2**30) as out:
                            for block in iter(lambda: source.read(CHUNK), b""):
                                digest.update(block)
                                out.write(block)
                    except OSError:
                        raise ExportError(410, f"The file for {item['label']} (\"{item['title']}\") could not be read. Make the clips again.") from None
                    if digest.hexdigest() != item["checksum_sha256"]:
                        raise ExportError(409, f"{item['label'].capitalize()} (\"{item['title']}\") changed while the ZIP was being made. Reload the Clips page and select it again.")
            os.replace(part, target)
        finally:
            part.unlink(missing_ok=True)

    @app.post("/api/clip-exports", status_code=status.HTTP_201_CREATED, tags=["clips"])
    def create_export(value: ExportRequest, request: Request) -> dict[str, Any]:
        who, limits = owner(request), Limits()
        unique: dict[tuple[str, str], ExportItem] = {}
        for item in value.items:
            key = (item.job_id, item.artifact)
            if key in unique and unique[key].checksum_sha256 != item.checksum_sha256:
                raise HTTPException(status_code=422, detail=f"Clip {item.artifact} of job {item.job_id[:8]} was selected with two different versions; reload the Clips page.")
            unique.setdefault(key, item)
        ignored = len(value.items) - len(unique)
        if len(unique) > limits.max_clips:
            raise HTTPException(status_code=422, detail=f"You selected {len(unique)} clips; one ZIP can hold {limits.max_clips} (Settings, Clip exports). Download in two parts.")
        if not gate.enter(limits.max_concurrent):
            raise HTTPException(status_code=429, detail="Another ZIP is being prepared. Try again in a moment.")
        root = export_root()
        export_id, target = uuid4().hex, None
        try:
            root.mkdir(parents=True, exist_ok=True)
            sweep(root, limits.keep_seconds)
            try:
                resolved = [resolve(item, limits) for item in unique.values()]
                total = sum(item["bytes"] for item in resolved)
                if total > limits.max_bytes:
                    raise ExportError(413, f"The selected clips total {total / 1e6:.0f} MB; one ZIP can hold {limits.max_bytes // 1_000_000} MB (Settings, Clip exports). Select fewer clips.")
                if shutil.disk_usage(root).free < total + limits.min_free_bytes:
                    raise ExportError(507, "There is not enough free disk space to prepare this ZIP right now.")
                names = archive_names(resolved)
                target = root / f"{export_id}.zip"
                build(resolved, names, target)
            except ExportError as error:
                raise HTTPException(status_code=error.code, detail=error.message) from None
            filename = f"tubeforge-clips-{datetime.now().strftime('%Y%m%d-%H%M')}-{len(resolved)}.zip"
            expires = datetime.now(UTC) + timedelta(seconds=limits.keep_seconds)
            (root / f"{export_id}.json").write_text(json.dumps({"owner": who, "filename": filename, "expires": expires.isoformat()}), encoding="utf-8")
            runtime.events.append(resolved[0]["job_id"], "clip_export_prepared", clips=len(resolved), bytes=target.stat().st_size, actor=who)
            return {"export_id": export_id, "download_url": f"/api/clip-exports/{export_id}/download", "filename": filename, "count": len(resolved),
                    "duplicates_ignored": ignored, "bytes": target.stat().st_size, "expires_at": expires.isoformat(),
                    "files": [{"name": name, "kind": item.get("kind", "original"), "job_id": item["job_id"], "artifact": item["artifact"], "bytes": item["bytes"], "sha256": item["checksum_sha256"]} for item, name in zip(resolved, names)]}
        except BaseException:
            for leftover in (root / f"{export_id}.zip", root / f"{export_id}.zip.part", root / f"{export_id}.json"):
                leftover.unlink(missing_ok=True)
            raise
        finally:
            gate.leave()

    @app.get("/api/clip-exports/{export_id}/download", tags=["clips"])
    def download_export(export_id: str, request: Request):
        who = owner(request)
        root = export_root()
        sidecar, archive = root / f"{export_id}.json", root / f"{export_id}.zip"
        if not _EXPORT_ID.fullmatch(export_id) or not sidecar.is_file() or not archive.is_file():
            raise HTTPException(status_code=410, detail="This ZIP has expired or was already downloaded. Select the clips and download again.")
        try:
            info = json.loads(sidecar.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise HTTPException(status_code=410, detail="This ZIP is no longer available. Select the clips and download again.") from None
        if info.get("owner") != who:
            raise HTTPException(status_code=404, detail="export not found")  # same answer as a missing one
        if datetime.fromisoformat(info["expires"]) <= datetime.now(UTC):
            archive.unlink(missing_ok=True)
            sidecar.unlink(missing_ok=True)
            raise HTTPException(status_code=410, detail="This ZIP has expired. Select the clips and download again.")

        def cleanup() -> None:
            archive.unlink(missing_ok=True)
            sidecar.unlink(missing_ok=True)

        return FileResponse(archive, media_type="application/zip", filename=info["filename"], background=BackgroundTask(cleanup),
                            headers={"Cache-Control": "no-store"})
