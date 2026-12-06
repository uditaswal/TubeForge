"""Import a local reference bundle into an isolated, non-runnable job."""
from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from datetime import datetime
from uuid import uuid4

from tubeforge.db.models import PipelineJobRecord
from tubeforge.db.repositories import Artifact
from tubeforge.domain.contracts import ContentRequest, SourceReference
from tubeforge.domain.states import JobState
from tubeforge.reference.checksums import verify_manifest

_REQUIRED = {"final.mp4", "cover.jpg", "storyboard.jpg", "script.json", "timeline.json"}
_NAMES = {"final.mp4": "final", "cover.jpg": "cover", "storyboard.jpg": "storyboard", "script.json": "reference_script", "timeline.json": "reference_timeline", "qc.jpg": "qc", "SCENES.md": "scenes", "stems/mix.wav": "mix", "stems/voice.wav": "voice", "SHA256SUMS": "checksums"}


def import_reference(runtime, folder: Path, title: str, artifact_root: Path, *, language: str = "hi", duration_seconds: float | None = None,
                     angle: str | None = None, audience: str | None = None, description: str | None = None, created_at: datetime | None = None,
                     provenance: dict | None = None) -> str:
    """Copy a reference and record it atomically; unlisted files are not supplier-verified.

    The keyword arguments describe the video when it is known (all optional; the defaults are the original fixed values). ``created_at`` is
    when the video was made, so Generations shows its real date. ``provenance`` is merged into every artifact's provenance record.
    """
    folder = Path(folder)
    title = title.strip()
    if not title or len(title) > 500:
        raise ValueError("title must contain 1–500 characters")
    verified = verify_manifest(folder)
    if not {"final.mp4", "cover.jpg"}.issubset(verified):
        raise ValueError("manifest must include final.mp4 and cover.jpg")
    for name in _REQUIRED:
        path = folder / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"missing or unsafe reference file: {name}")
    for name in ("script.json", "timeline.json"):
        with (folder / name).open(encoding="utf-8") as stream:
            if not isinstance(json.load(stream), dict):
                raise ValueError(f"{name} must contain a JSON object")
    job_id = uuid4().hex
    given_root = Path(artifact_root)
    root = given_root.resolve()
    try:
        stored_root = root.relative_to(Path.cwd().resolve())
    except ValueError:
        stored_root = given_root
    root.mkdir(parents=True, exist_ok=True)
    staging = root / (".reference-" + job_id)
    destination = root / job_id
    staging.mkdir()
    promoted = False
    try:
        for name in sorted(set(_NAMES) | set(verified)):
            source = folder / name
            if not source.exists():
                continue
            if any((folder.joinpath(*Path(name).parts[:i])).is_symlink() for i in range(1, len(Path(name).parts) + 1)) or not source.is_file():
                raise ValueError(f"unsafe reference file: {name}")
            target = staging / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        # Rechecking the copied bytes detects changes between validation and copy.
        copied_verified = verify_manifest(staging)
        if copied_verified != verified:
            raise ValueError("reference files changed during import")
        seconds = 55 if not duration_seconds else min(max(round(duration_seconds), 25), 7200)
        request = ContentRequest(topic=title, angle=angle or "Read-only imported reference", target_duration_seconds=seconds,
                                 language=language, audience=audience or "Reference", prompt_version="reference-import-v1",
                                 sources=(SourceReference(source_id="reference", url="https://local.invalid/reference", title="Imported reference"),))
        if destination.exists():
            raise FileExistsError(f"reference destination already exists: {destination}")
        staging.rename(destination)
        promoted = True
        with runtime.database.session_factory.begin() as session:
            runtime.jobs.create(job_id, request, transaction=session)
            record = session.get(PipelineJobRecord, job_id)
            record.reference_only = True
            record.state = JobState.FINAL_READY.value
            if description:
                record.video_description = description
            if created_at is not None:
                record.created_at = created_at   # updated_at stays 'now': the dashboard lists the 50 most recently updated jobs
            for name, logical in _NAMES.items():
                path = destination / name
                if not path.is_file():
                    continue
                digest = hashlib.sha256()
                with path.open("rb") as stream:
                    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                        digest.update(chunk)
                runtime.artifacts.save(Artifact(job_id, JobState.FINAL_READY, logical, str(stored_root / job_id / name), digest.hexdigest(),
                                                {"reference_only": True, "supplier_checksum_verified": name in verified, **(provenance or {})}), transaction=session)
        return job_id
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        if promoted:
            shutil.rmtree(destination, ignore_errors=True)
        raise
