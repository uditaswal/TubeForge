"""Transactional adoption and admission for immutable clip revisions.

This service never modifies a manifest, video, selected final or approval. Public
submission and worker dispatch are added together, once execution is connected.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal
import hashlib
import json
import math
import os
from pathlib import Path
import tempfile
from uuid import uuid4

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from tubeforge.core import runtime_settings
from tubeforge.db.models import ArtifactRecord, ClipEditAdmissionRecord, ClipEditHeadRecord, ClipRevisionRecord, JobEventRecord, PipelineJobRecord
from tubeforge.db.repositories import Artifact, ArtifactRepository
from tubeforge.domain.clip_edits import ClipEdit
from tubeforge.domain.states import JobState
from tubeforge.pipeline.clip_identity import inherited_identity
from tubeforge.pipeline.clip_review import _document, _hash_file

_LOCAL_REVIEW = {JobState.FINAL_READY.value, JobState.PUBLICATION_APPROVAL_REQUIRED.value,
                 JobState.PUBLICATION_READY.value}


class ClipEditConflict(ValueError):
    def __init__(self, message, *, revision_id=None, retry_after_seconds=None):
        super().__init__(message)
        self.revision_id, self.retry_after_seconds = revision_id, retry_after_seconds


def validate_edit(edit: ClipEdit, metadata: dict, plan: dict) -> None:
    """Read current bounds at each admission and execution, including overrides."""
    values = runtime_settings.shared()
    minimum = int(values.value("clips.edit_min_seconds", 3))
    maximum = int(values.value("clips.edit_max_seconds", 180))
    if minimum > maximum:
        raise ValueError("shortest edited clip exceeds the longest edited clip in Settings")
    if not minimum * 1_000_000 <= edit.duration_us <= maximum * 1_000_000:
        raise ValueError(f"edited clip must last {minimum}–{maximum} seconds")
    try:
        duration = Decimal(str(metadata["duration_seconds"]))
        if not duration.is_finite() or duration <= 0:
            raise ValueError("source duration is unavailable")
        end = int(duration * 1_000_000)
        start = 0
        window = plan.get("source_window")
        if window is not None:
            if not isinstance(window, list) or len(window) != 2:
                raise ValueError("saved source window is invalid")
            bounds = [Decimal(str(item)) for item in window]
            if any(not item.is_finite() or item < 0 for item in bounds) or bounds[1] <= bounds[0]:
                raise ValueError("saved source window is invalid")
            start = int(bounds[0] * 1_000_000)
            end = min(end, int(bounds[1] * 1_000_000))
    except (KeyError, ArithmeticError, TypeError) as error:
        raise ValueError("source availability is unavailable") from error
    if any(item.start_us < start or item.end_us > end for item in edit.ranges):
        raise ValueError("edited ranges exceed the source part available to this job")


def _utc(value):
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class ClipEditService:
    def __init__(self, sessions, root: Path, *, clock=None):
        self.sessions, self.root = sessions, Path(root)
        self.clock = clock or (lambda: datetime.now(UTC))

    @contextmanager
    def _transaction(self):
        with self.sessions.begin() as session:
            if session.bind.dialect.name == "sqlite":
                session.execute(text("BEGIN IMMEDIATE"))
            yield session

    @staticmethod
    def _actor(actor):
        if not isinstance(actor, str) or not actor.strip() or len(actor) > 64:
            raise ValueError("signed-in edit actor is required")

    def _context(self, session, job_id, name):
        job = session.scalar(select(PipelineJobRecord).where(PipelineJobRecord.id == job_id).with_for_update())
        if job is None or job.claim_owner is not None or job.state not in _LOCAL_REVIEW:
            raise ClipEditConflict("clip must be an unclaimed local review job")
        if json.loads(job.request_json).get("production_mode") != "source_clip":
            raise ValueError("only source clips can be edited")

        def artifact(stage, key):
            return session.scalar(select(ArtifactRecord).where(
                ArtifactRecord.job_id == job_id, ArtifactRecord.stage == stage.value, ArtifactRecord.name == key))

        metadata_artifact = artifact(JobState.SOURCE_INSPECTING, "source_metadata")
        metadata = _document(metadata_artifact, self.root)
        manifest_artifact = artifact(JobState.CLIP_RENDERING, "clip_manifest")
        manifest = _document(manifest_artifact, self.root)
        entry = next((item for item in manifest["clips"] if item.get("name") == name), None)
        video = artifact(JobState.CLIP_RENDERING, name)
        if entry is None or video is None or entry.get("checksum_sha256") != video.checksum_sha256:
            raise ValueError("clip is missing or its manifest changed")
        if _hash_file(Path(video.path), self.root) != video.checksum_sha256:
            raise ValueError("clip video changed")
        plan_artifact = artifact(JobState.SOURCE_ACQUIRING, "clip_plan")
        plan = _document(plan_artifact, self.root) if plan_artifact else {}
        return job, metadata, metadata_artifact, manifest_artifact, entry, video, plan, artifact

    def _persist_document(self, job_id, value):
        content = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
        digest = hashlib.sha256(content).hexdigest()
        folder = self.root / job_id / "clip-identities"
        if folder.is_symlink() or not folder.resolve().is_relative_to(self.root.resolve()):
            raise ValueError("clip identity directory is outside the artifact root")
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / (digest + ".json")
        if target.exists():
            if _hash_file(target, self.root) != digest:
                raise ValueError("stored clip identity changed")
            return target, digest
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=folder, delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            # Immutable, content-addressed promotion; never overwrite another record.
            try:
                os.link(temporary, target)
            except FileExistsError:
                if _hash_file(target, self.root) != digest:
                    raise ValueError("stored clip identity changed")
            descriptor = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        return target, digest

    def _adopt(self, session, job_id, name, *, actor=None, create=True):
        _, metadata, meta_artifact, manifest_artifact, entry, video, plan, artifact = self._context(session, job_id, name)
        source_plan = artifact(JobState.SOURCE_ACQUIRING, "clip_plan")
        plan_checksum = source_plan.checksum_sha256 if source_plan else None
        key = "clip_identity_" + name
        saved = artifact(JobState.CLIP_RENDERING, key)
        if saved is not None:
            value = _document(saved, self.root)
            anchor = inherited_identity(value["anchor"], metadata)
            if (value.get("version") != "adopted-clip-v1"
                    or value.get("source_plan_checksum") != plan_checksum
                    or value.get("source_metadata_checksum") != meta_artifact.checksum_sha256
                    or value.get("source_manifest_checksum") != manifest_artifact.checksum_sha256
                    or value.get("original_checksum") != video.checksum_sha256
                    or value.get("clip_name") != name):
                raise ClipEditConflict("adopted clip source evidence changed")
        else:
            if not create:
                raise ClipEditConflict("adopted clip identity is missing")
            anchor = inherited_identity(entry, metadata)
            value = {"version": "adopted-clip-v1", "anchor": anchor, "clip_name": name,
                     "original_checksum": video.checksum_sha256,
                     "source_plan_checksum": plan_checksum,
                     "source_metadata_checksum": meta_artifact.checksum_sha256,
                     "source_manifest_checksum": manifest_artifact.checksum_sha256}
            path, digest = self._persist_document(job_id, value)
            ArtifactRepository(self.sessions).save(Artifact(job_id, JobState.CLIP_RENDERING, key,
                str(path), digest, {"clip_id": anchor["clip_id"]}), transaction=session)
            session.add(JobEventRecord(job_id=job_id, event_type="clip_identity_adopted",
                details_json=json.dumps({"clip_id": anchor["clip_id"], "clip_name": name,
                                         "identity_checksum": digest, "actor": actor}), created_at=self.clock()))
            saved = artifact(JobState.CLIP_RENDERING, key)
        head = session.get(ClipEditHeadRecord, (job_id, anchor["clip_id"]))
        if head is None:
            if not create:
                raise ClipEditConflict("clip revision head is missing")
            head = ClipEditHeadRecord(job_id=job_id, clip_id=anchor["clip_id"],
                                     base_checksum=video.checksum_sha256, updated_at=self.clock())
            session.add(head)
            session.flush()
        return anchor, saved.checksum_sha256, head, metadata, plan

    def _admission(self, session, clip_id, *, create=True):
        query = select(ClipEditAdmissionRecord).where(ClipEditAdmissionRecord.clip_id == clip_id).with_for_update()
        row = session.scalar(query)
        if row is None and create:
            try:
                with session.begin_nested():
                    session.add(ClipEditAdmissionRecord(clip_id=clip_id, updated_at=self.clock()))
                    session.flush()
            except IntegrityError:
                pass  # Another source job adopted the same moment concurrently.
            row = session.scalar(query)
        if row is None:
            raise ClipEditConflict("clip render admission is missing")
        return row

    def adopt(self, job_id, name, *, expected_checksum, actor):
        self._actor(actor)
        with self._transaction() as session:
            anchor, digest, head, _, _ = self._adopt(session, job_id, name, actor=actor)
            if head.base_checksum != expected_checksum:
                raise ClipEditConflict("clip base changed; load the current revision")
            return {**anchor, "identity_checksum": digest, "base_checksum": head.base_checksum,
                    "base_revision_id": head.base_revision_id}

    @staticmethod
    def _payload(record, *, repeated=False):
        return {"id": record.id, "job_id": record.job_id, "clip_id": record.clip_id,
                "state": record.state, "base_checksum": record.base_checksum,
                "base_revision_id": record.base_revision_id, "repeated": repeated}

    def admit(self, job_id, name, *, expected_base_checksum, base_revision_id, edit: ClipEdit, actor):
        self._actor(actor)
        with self._transaction() as session:
            anchor, digest, head, metadata, plan = self._adopt(session, job_id, name, actor=actor)
            if head.base_checksum != expected_base_checksum or head.base_revision_id != base_revision_id:
                raise ClipEditConflict("clip base changed; load the current revision")
            validate_edit(edit, metadata, plan)
            edit_json = edit.model_dump_json()
            request_key = hashlib.sha256(json.dumps([job_id, anchor["clip_id"], digest,
                expected_base_checksum, base_revision_id, json.loads(edit_json)], sort_keys=True).encode()).hexdigest()
            existing = session.scalar(select(ClipRevisionRecord).where(ClipRevisionRecord.request_key == request_key))
            if existing is not None:
                return self._payload(existing, repeated=True)
            admission = self._admission(session, anchor["clip_id"])
            if admission.active_revision_id:
                raise ClipEditConflict("this clip already has a pending revision", revision_id=admission.active_revision_id)
            now = self.clock()
            cooldown = int(runtime_settings.shared().value("clips.edit_cooldown_seconds", 60))
            previous = [_utc(item) for item in (admission.last_admitted_at, admission.last_started_at) if item is not None]
            if previous:
                remaining = cooldown - (now - max(previous)).total_seconds()
                if remaining > 0:
                    raise ClipEditConflict("wait before rendering this clip again", retry_after_seconds=math.ceil(remaining))
            record = ClipRevisionRecord(id=uuid4().hex, job_id=job_id, clip_id=anchor["clip_id"],
                clip_name=name, base_checksum=expected_base_checksum, base_revision_id=base_revision_id,
                request_key=request_key, edit_json=edit_json, source_identity_checksum=digest,
                actor=actor, state="queued", created_at=now, updated_at=now)
            session.add(record)
            admission.active_revision_id, admission.last_admitted_at, admission.updated_at = record.id, now, now
            session.add(JobEventRecord(job_id=job_id, event_type="clip_revision_admitted",
                details_json=json.dumps({"revision_id": record.id, "clip_id": anchor["clip_id"],
                                         "base_checksum": expected_base_checksum, "actor": actor}), created_at=now))
            session.flush()
            return self._payload(record)

    def validate_for_execution(self, revision_id):
        """Recheck current source, base and Settings before future worker dispatch."""
        with self._transaction() as session:
            record = session.get(ClipRevisionRecord, revision_id)
            if record is None:
                raise ValueError("clip revision is missing")
            anchor, digest, head, metadata, plan = self._adopt(session, record.job_id, record.clip_name, create=False)
            admission = self._admission(session, record.clip_id, create=False)
            if (record.state != "queued" or admission.active_revision_id != record.id
                    or digest != record.source_identity_checksum or record.clip_id != anchor["clip_id"]
                    or head.base_checksum != record.base_checksum or head.base_revision_id != record.base_revision_id):
                raise ClipEditConflict("clip revision is no longer current")
            edit = ClipEdit.model_validate_json(record.edit_json)
            validate_edit(edit, metadata, plan)
            return {**self._payload(record), "edit": edit.model_dump(mode="json"),
                    "identity_checksum": digest, "anchor": anchor}

    def cancel_pending(self, revision_id, *, actor):
        """Cancel an unstarted edit; running work must use worker cancellation."""
        self._actor(actor)
        with self._transaction() as session:
            record = session.get(ClipRevisionRecord, revision_id)
            if record is None:
                raise ValueError("clip revision is missing")
            _, _, head, _, _ = self._adopt(session, record.job_id, record.clip_name, create=False)
            if record.state == "cancelled":
                return self._payload(record, repeated=True)
            admission = self._admission(session, record.clip_id, create=False)
            if record.state != "queued" or admission.active_revision_id != record.id:
                raise ClipEditConflict("only the current unstarted revision can be cancelled here")
            now = self.clock()
            record.state, record.updated_at = "cancelled", now
            admission.active_revision_id, admission.updated_at = None, now
            session.add(JobEventRecord(job_id=record.job_id, event_type="clip_revision_cancelled",
                details_json=json.dumps({"revision_id": record.id, "actor": actor}), created_at=now))
            return self._payload(record)
