"""Small transaction-scoped repositories for deterministic pipeline state."""

from __future__ import annotations

import json
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import hashlib
import secrets

from sqlalchemy import and_, delete, exists, func, or_, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from tubeforge.domain.contracts import ContentRequest
from tubeforge.domain.states import ApprovalGate, ApprovalStatus, JobState
from tubeforge.db.models import ClipRevisionRecord, ClipEditAdmissionRecord, AccountGroupRecord, AnalyticsSnapshotRecord, ApprovalRecord, ArtifactRecord, AssetCacheRecord, ChannelBaselineRecord, CreatorSourceRecord, ExperimentOutcomeRecord, ExternalOperationRecord, GenerationCacheRecord, HeavyWorkLeaseRecord, JobEventRecord, LearningEventRecord, NextVideoBriefRecord, NextVideoRecommendationRecord, OptimizationCandidateRecord, OptimizationCandidateSetRecord, OptimizationExecutionRecord, OptimizationExperimentRecord, OptimizationProposalRecord, PerformanceEvaluationRecord, PipelineJobRecord, PublicationObservationRecord, PublicationRecord, SourceMediaRecord, TopicRecord, ScheduleRecord, ScheduleRunRecord, SocialAccountRecord, VideoDestinationIntentRecord


@dataclass(frozen=True, slots=True)
class PipelineJob:
    id: str
    request: ContentRequest
    state: JobState
    resume_state: JobState | None
    failure_message: str | None
    claim_owner: str | None = None
    attempt_count: int = 0
    next_retry_at: datetime | None = None
    cancellation_requested_at: datetime | None = None
    authentication_restored_at: datetime | None = None
    created_at: datetime | None = None
    reference_only: bool = False


# Stages a worker may stop at between checkpoints; approval waits, failures and anything near a publish side effect are excluded.
PAUSABLE_STATES = frozenset(JobState) - frozenset({
    JobState.SCRIPT_APPROVAL_REQUIRED, JobState.PREVIEW_READY, JobState.PUBLICATION_APPROVAL_REQUIRED, JobState.PUBLICATION_READY,
    JobState.CANCELLED, JobState.FAILED_VALIDATION, JobState.FAILED_RETRYABLE, JobState.FAILED_EXHAUSTED, JobState.AUTH_REQUIRED,
    JobState.PUBLICATION_VERIFICATION_PENDING, JobState.PUBLISHING, JobState.PUBLICATION_RECONCILING, JobState.PREVIEW_APPROVAL_REQUIRED,
    JobState.PRIVATE_UPLOAD_READY, JobState.PRIVATE_UPLOADING, JobState.PUBLISH_APPROVAL_REQUIRED, JobState.PUBLISHED,
})


@dataclass(frozen=True, slots=True)
class Topic:
    id: str
    title: str
    notes: str
    priority: int
    status: str
    options: dict[str, object]
    generation_job_id: str | None
    attempts: int
    account_id: str | None = None


@dataclass(frozen=True, slots=True)
class Schedule:
    id: str
    name: str
    cron: str
    timezone: str
    enabled: bool
    options: dict[str, object]
    last_run_at: datetime | None
    next_run_at: datetime | None
    account_id: str | None = None


@dataclass(frozen=True, slots=True)
class SocialAccount:
    id: str; platform: str; display_name: str; external_account_id: str | None; auth_type: str; scopes: tuple[str, ...]; status: str; capabilities: tuple[str, ...]; is_default: bool; disabled: bool; token_expires_at: datetime | None; last_validated_at: datetime | None; category: str; default_description: str; group_id: str | None = None


@dataclass(frozen=True, slots=True)
class Artifact:
    job_id: str
    stage: JobState
    name: str
    path: str
    checksum_sha256: str
    provenance: dict[str, object]


@dataclass(frozen=True, slots=True)
class JobEvent:
    id: int
    job_id: str
    event_type: str
    details: dict[str, object]
    created_at: datetime


@dataclass(frozen=True, slots=True)
class SourceMedia:
    job_id: str
    provider: str
    source_url: str
    external_id: str | None
    creator_id: str | None
    title: str | None
    duration_seconds: float | None
    metadata: dict[str, object]


@dataclass(frozen=True, slots=True)
class GenerationCacheReservation:
    cache_key: str
    token: str


@dataclass(frozen=True, slots=True)
class GenerationExhausted:
    cache_key: str


@dataclass(frozen=True, slots=True)
class CachedGeneration:
    package: dict[str, object]
    provenance: dict[str, object]
    usage: dict[str, object]


def _snapshot_video_destinations(session: Session, job_id: str, account_ids: tuple[str, ...], description: str | None, now: datetime) -> None:
    """Save exact account metadata in the same transaction as the new job."""
    if len(account_ids) > 20 or len(set(account_ids)) != len(account_ids):
        raise ValueError("select at most 20 distinct destination accounts")
    if any(not isinstance(account_id, str) or not account_id for account_id in account_ids):
        raise ValueError("destination account IDs must be nonempty strings")
    if description is not None and (not isinstance(description, str) or not description.strip() or len(description) > 5000):
        raise ValueError("video description must contain 1–5000 characters")
    if not account_ids:
        return
    accounts = {item.id: item for item in session.scalars(select(SocialAccountRecord).where(SocialAccountRecord.id.in_(account_ids)))}
    if len(accounts) != len(account_ids) or any(accounts[item].disabled for item in account_ids):
        raise ValueError("selected destination account is missing or disabled")
    for account_id in account_ids:
        account = accounts[account_id]
        session.add(VideoDestinationIntentRecord(job_id=job_id, account_id=account_id, platform=account.platform, account_name=account.display_name, category=account.category, description=description.strip() if description is not None else account.default_description, created_at=now))


def _require_active_account(session: Session, account_id: str | None) -> None:
    if account_id is None:
        return
    account = session.get(SocialAccountRecord, account_id)
    if account is None or account.disabled:
        raise ValueError("selected account is missing or disabled")


_ALL_ACCOUNTS = object()


class JobRepository:
    """Persist jobs without retaining a session across provider work."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def create(self, job_id: str, request: ContentRequest, *, destination_account_ids: tuple[str, ...] = (), video_description: str | None = None, transaction: Session | None = None) -> PipelineJob:
        now = datetime.now(UTC)
        record = PipelineJobRecord(
            id=job_id, request_json=request.model_dump_json(), video_description=video_description.strip() if video_description is not None else None, state=JobState.TOPIC_CREATED.value,
            resume_state=None, failure_message=None, created_at=now, updated_at=now,
            claim_owner=None, claimed_at=None, lease_expires_at=None, heartbeat_at=None,
            attempt_count=0, next_retry_at=None, cancellation_requested_at=None,
            authentication_restored_at=None,
        )
        if transaction is not None:
            transaction.add(record)
            _snapshot_video_destinations(transaction, job_id, destination_account_ids, video_description, now)
            transaction.flush()
            return _job_from_record(record)
        try:
            with self._session_factory.begin() as session:
                session.add(record)
                _snapshot_video_destinations(session, job_id, destination_account_ids, video_description, now)
        except IntegrityError as error:
            raise ValueError(f"job already exists: {job_id}") from error
        return _job_from_record(record)

    def destination_intents(self, job_id: str) -> list[dict[str, str]]:
        with self._session_factory() as session:
            rows = session.scalars(select(VideoDestinationIntentRecord).where(VideoDestinationIntentRecord.job_id == job_id).order_by(VideoDestinationIntentRecord.platform, VideoDestinationIntentRecord.account_name)).all()
            return [{"account_id": row.account_id, "platform": row.platform, "account_name": row.account_name, "category": row.category, "description": row.description} for row in rows]

    def video_description(self, job_id: str) -> str | None:
        with self._session_factory() as session:
            row = session.get(PipelineJobRecord, job_id)
            if row is None: raise KeyError("job not found")
            return row.video_description

    def set_video_description(self, job_id: str, description: str) -> None:
        """Replace the stored description (used by the Description & files panel and publishing drafts)."""
        with self._session_factory.begin() as session:
            row = session.get(PipelineJobRecord, job_id)
            if row is None: raise KeyError("job not found")
            row.video_description = description.strip() or None

    def create_scene_revision(self, job_id: str, parent_id: str, request: ContentRequest, artifacts: tuple[Artifact, ...], *, scene_id: str, actor: str, content_checksum: str, ai_revision: bool = False, expected_parent_checksum: str | None = None) -> PipelineJob:
        """Expose a complete, unclaimed review draft in one database commit."""
        now = datetime.now(UTC)
        with self._session_factory.begin() as session:
            session.execute(text("BEGIN IMMEDIATE"))
            parent = session.get(PipelineJobRecord, parent_id)
            if parent is None:
                raise KeyError(f"job not found: {parent_id}")
            if parent.claim_owner is not None or JobState(parent.state) not in {
                JobState.SCRIPT_APPROVAL_REQUIRED, JobState.PREVIEW_READY,
                JobState.FINAL_READY, JobState.PUBLICATION_APPROVAL_REQUIRED,
            }:
                raise ValueError("scene revisions require an unclaimed local review job")
            if ai_revision:
                if parent.state != JobState.SCRIPT_APPROVAL_REQUIRED.value:
                    raise ValueError('AI revision requires a pending script review')
                content = session.scalar(select(ArtifactRecord).where(ArtifactRecord.job_id == parent_id,
                    ArtifactRecord.stage == JobState.CONTENT_GENERATING.value, ArtifactRecord.name == 'content_package'))
                if content is None or content.checksum_sha256 != expected_parent_checksum:
                    raise ValueError('script changed; reload before requesting revision')
                previous_request = ContentRequest.model_validate_json(parent.request_json)
                from tubeforge.core import runtime_settings
                revision_limit = runtime_settings.shared().value('script.ai_revision_limit', 2)
                if previous_request.script_revision_depth >= revision_limit or request.script_revision_depth != previous_request.script_revision_depth + 1:
                    raise ValueError('AI revision limit reached; review manually or change the limit in Settings')
                parent.state, parent.updated_at = JobState.CANCELLED.value, now
                topic = session.scalar(select(TopicRecord).where(TopicRecord.generation_job_id == parent_id))
                if topic:
                    topic.generation_job_id, topic.updated_at = job_id, now
            record = PipelineJobRecord(
                id=job_id, request_json=request.model_dump_json(), video_description=parent.video_description,
                state=(JobState.CONTENT_GENERATING.value if ai_revision else JobState.SCRIPT_APPROVAL_REQUIRED.value), resume_state=None,
                failure_message=None, created_at=now, updated_at=now,
                claim_owner=None, claimed_at=None, lease_expires_at=None,
                heartbeat_at=None, attempt_count=0, next_retry_at=None,
                cancellation_requested_at=None, authentication_restored_at=None,
            )
            session.add(record)
            for intent in session.scalars(select(VideoDestinationIntentRecord).where(VideoDestinationIntentRecord.job_id == parent_id)):
                session.add(VideoDestinationIntentRecord(job_id=job_id, account_id=intent.account_id, platform=intent.platform, account_name=intent.account_name, category=intent.category, description=intent.description, created_at=now))
            for artifact in artifacts:
                if artifact.job_id != job_id:
                    raise ValueError("revision artifact belongs to another job")
                session.add(ArtifactRecord(
                    job_id=job_id, stage=artifact.stage.value, name=artifact.name,
                    path=artifact.path, checksum_sha256=artifact.checksum_sha256,
                    provenance_json=json.dumps(artifact.provenance, sort_keys=True),
                    created_at=now,
                ))
            session.add(JobEventRecord(
                job_id=parent_id, event_type="ai_script_revision_queued" if ai_revision else "scene_revision_created",
                details_json=json.dumps({"child_job_id": job_id, "scene_id": scene_id, "actor": actor, "content_package_checksum": content_checksum}, sort_keys=True),
                created_at=now,
            ))
            session.add(JobEventRecord(
                job_id=job_id, event_type="ai_script_revision_queued" if ai_revision else "scene_revision_created",
                details_json=json.dumps({"parent_job_id": parent_id, "scene_id": scene_id, "actor": actor, "content_package_checksum": content_checksum}, sort_keys=True),
                created_at=now,
            ))
        return _job_from_record(record)

    def get(self, job_id: str) -> PipelineJob:
        with self._session_factory() as session:
            record = session.get(PipelineJobRecord, job_id)
            if record is None:
                raise KeyError(f"job not found: {job_id}")
            return _job_from_record(record)

    def list_recent(self, *, limit: int = 50, offset: int = 0, search: str = "") -> list[PipelineJob]:
        """Return a bounded newest-first view for the private local dashboard."""
        with self._session_factory() as session:
            query = select(PipelineJobRecord)
            if search:
                query = query.where(PipelineJobRecord.request_json.icontains(search, autoescape=True))
            rows = session.scalars(query.order_by(PipelineJobRecord.updated_at.desc(), PipelineJobRecord.id.desc()).offset(offset).limit(limit))
            return [_job_from_record(row) for row in rows]

    def recent_channel_angles(self, job: PipelineJob, *, limit: int = 12) -> list[dict[str, object]]:
        """Bounded local brief memory, isolated by channel and creation boundary."""
        if not 1 <= limit <= 50 or job.created_at is None:
            raise ValueError("angle history requires a creation boundary and limit 1–50")
        with self._session_factory() as session:
            rows = session.scalars(select(PipelineJobRecord).where(
                PipelineJobRecord.id != job.id,
                PipelineJobRecord.created_at < job.created_at,
                func.coalesce(func.json_extract(PipelineJobRecord.request_json, "$.channel_identity"), "default") == job.request.channel_identity,
            ).order_by(PipelineJobRecord.created_at.desc(), PipelineJobRecord.id.desc()).limit(limit))
            return [{"job_id": row.id, "created_at": row.created_at.isoformat(),
                     "topic": request.topic, "angle": request.angle}
                    for row in rows for request in [ContentRequest.model_validate_json(row.request_json)]]

    def delete_completed_or_paused(self, job_id: str) -> list[Artifact]:
        """Remove a non-running local generation and return its registered files.

        A claimed or actively processing job is deliberately never deletable: this
        keeps a worker from writing a checkpoint after its database row vanished.
        Publication states that may have crossed a remote side-effect boundary
        are excluded. Publication approval itself is safe: no publishing call
        can occur until that explicit decision exists.
        """
        deletable = {
            JobState.SCRIPT_APPROVAL_REQUIRED,
            JobState.PREVIEW_READY,
            JobState.FINAL_READY,
            JobState.PUBLICATION_APPROVAL_REQUIRED,
            JobState.FAILED_RETRYABLE,
            JobState.FAILED_VALIDATION,
            JobState.FAILED_EXHAUSTED,
            JobState.CANCELLED,
        }
        with self._session_factory.begin() as session:
            record = session.get(PipelineJobRecord, job_id)
            if record is None:
                raise KeyError(f"job not found: {job_id}")
            if record.claim_owner is not None or JobState(record.state) not in deletable:
                raise ValueError("only paused, completed, cancelled, or failed local generations can be deleted")
            artifacts = [_artifact_from_record(row) for row in session.scalars(
                select(ArtifactRecord).where(ArtifactRecord.job_id == job_id)
            )]
            session.execute(delete(ApprovalRecord).where(ApprovalRecord.job_id == job_id))
            session.execute(delete(ArtifactRecord).where(ArtifactRecord.job_id == job_id))
            session.execute(delete(ExternalOperationRecord).where(ExternalOperationRecord.job_id == job_id))
            session.execute(delete(SourceMediaRecord).where(SourceMediaRecord.job_id == job_id))
            session.execute(delete(VideoDestinationIntentRecord).where(VideoDestinationIntentRecord.job_id == job_id))
            session.execute(delete(PipelineJobRecord).where(PipelineJobRecord.id == job_id))
            return artifacts

    def claim_oldest_eligible(self, worker_id: str, *, now: datetime, lease_seconds: int, job_kinds: str = "all", only_job_id: str | None = None) -> PipelineJob | None:
        """Atomically lease the oldest runnable job; provider work occurs after commit.

        The conditional UPDATE is the correctness primitive on SQLite and remains
        valid on PostgreSQL, where callers may additionally benefit from row locks.
        """
        blocked = {
            JobState.SCRIPT_APPROVAL_REQUIRED, JobState.PREVIEW_READY,
            JobState.PUBLICATION_APPROVAL_REQUIRED, JobState.PUBLICATION_READY, JobState.CANCELLED, JobState.FAILED_VALIDATION,
            JobState.AUTH_REQUIRED, JobState.FAILED_EXHAUSTED,
            JobState.PUBLICATION_VERIFICATION_PENDING,
            JobState.FAILED_RETRYABLE,
            JobState.KAHANI_RENDERING,  # claimable below, once any 'waiting for pictures' back-off has passed
            # Retained only so M8 rows remain readable; never resume them
            # automatically because they may represent external side effects.
            JobState.PREVIEW_APPROVAL_REQUIRED, JobState.PRIVATE_UPLOAD_READY,
            JobState.PRIVATE_UPLOADING, JobState.PUBLISH_APPROVAL_REQUIRED,
            JobState.PUBLISHED,
        }
        runnable = [state.value for state in JobState if state not in blocked]
        lease_expiry = now + __import__("datetime").timedelta(seconds=lease_seconds)
        with self._session_factory.begin() as session:
            # Reclaiming abandoned leases is deliberately part of the brief transaction.
            session.execute(update(PipelineJobRecord).where(PipelineJobRecord.lease_expires_at.is_not(None), PipelineJobRecord.lease_expires_at <= now).values(claim_owner=None, claimed_at=None, lease_expires_at=None, heartbeat_at=None))
            def approved(gate: ApprovalGate):
                return exists(
                    select(ApprovalRecord.id).where(
                        ApprovalRecord.job_id == PipelineJobRecord.id,
                        ApprovalRecord.gate == gate.value,
                        ApprovalRecord.status == ApprovalStatus.APPROVED.value,
                    )
                )

            eligible = or_(
                PipelineJobRecord.state.in_(runnable),
                # Only explicit auto-review jobs may re-enter an approval
                # state without a recorded human decision. Manual jobs remain
                # paused and cannot starve automatic work in FIFO order.
                and_(
                    PipelineJobRecord.state.in_([JobState.SCRIPT_APPROVAL_REQUIRED.value, JobState.PREVIEW_READY.value]),
                    func.json_extract(PipelineJobRecord.request_json, "$.review_mode") == "auto",
                ),
                # An approval can be stale (the preview was re-rendered after it was given): the orchestrator then
                # leaves the job waiting, and without a back-off it would be re-claimed several times a second.
                and_(PipelineJobRecord.state == JobState.SCRIPT_APPROVAL_REQUIRED.value, approved(ApprovalGate.SCRIPT), or_(PipelineJobRecord.next_retry_at.is_(None), PipelineJobRecord.next_retry_at <= now)),
                and_(PipelineJobRecord.state == JobState.PREVIEW_READY.value, approved(ApprovalGate.PREVIEW), or_(PipelineJobRecord.next_retry_at.is_(None), PipelineJobRecord.next_retry_at <= now)),
                and_(PipelineJobRecord.state == JobState.KAHANI_RENDERING.value, or_(PipelineJobRecord.next_retry_at.is_(None), PipelineJobRecord.next_retry_at <= now)),
                and_(PipelineJobRecord.state == JobState.PUBLICATION_APPROVAL_REQUIRED.value, approved(ApprovalGate.PUBLICATION_PREPARATION)),
                and_(PipelineJobRecord.state == JobState.PUBLICATION_READY.value, approved(ApprovalGate.PUBLISH)),
                and_(PipelineJobRecord.state == JobState.FAILED_RETRYABLE.value, PipelineJobRecord.next_retry_at <= now),
                and_(PipelineJobRecord.state == JobState.AUTH_REQUIRED.value, PipelineJobRecord.authentication_restored_at.is_not(None)),
                and_(PipelineJobRecord.state == JobState.PUBLICATION_VERIFICATION_PENDING.value, PipelineJobRecord.next_retry_at <= now),
            )
            # Batch jobs remain FIFO even across worker processes and approval waits.
            # Completed batches never advance into the publication pipeline.
            from sqlalchemy.orm import aliased
            batch_topic, earlier_topic = aliased(TopicRecord), aliased(TopicRecord)
            earlier_job = aliased(PipelineJobRecord)
            # A crash between a terminal checkpoint and QA must resume only QA.
            pending_qa_topic = aliased(TopicRecord)
            eligible = or_(eligible, and_(
                PipelineJobRecord.state.in_([JobState.FAILED_VALIDATION.value, JobState.FAILED_EXHAUSTED.value, JobState.CANCELLED.value]),
                exists(select(pending_qa_topic.id).where(
                    pending_qa_topic.generation_job_id == PipelineJobRecord.id,
                    func.json_extract(pending_qa_topic.options_json, "$.batch_plan.id").is_not(None),
                    func.json_extract(pending_qa_topic.options_json, "$.batch_qa").is_(None),
                ).correlate(PipelineJobRecord)),
            ))
            finished = [JobState.FINAL_READY.value, JobState.FAILED_VALIDATION.value,
                        JobState.FAILED_EXHAUSTED.value, JobState.CANCELLED.value,
                        JobState.FAILED_RETRYABLE.value, JobState.AUTH_REQUIRED.value]
            batch_blocked = exists(select(batch_topic.id).where(
                batch_topic.generation_job_id == PipelineJobRecord.id,
                func.json_extract(batch_topic.options_json, "$.batch_plan.id").is_not(None),
                or_(and_(PipelineJobRecord.state == JobState.FINAL_READY.value,
                         func.json_extract(batch_topic.options_json, "$.batch_qa").is_not(None),
                         or_(func.json_extract(batch_topic.options_json, "$.batch_thumbnail").is_not(None),
                             func.json_extract(batch_topic.options_json, "$.batch_history") == 1)),
                    exists(select(earlier_topic.id).join(earlier_job, earlier_job.id == earlier_topic.generation_job_id).where(
                        func.json_extract(earlier_topic.options_json, "$.batch_plan.id").is_not(None),
                        or_(earlier_job.created_at < PipelineJobRecord.created_at,
                            and_(earlier_job.created_at == PipelineJobRecord.created_at, earlier_job.id < PipelineJobRecord.id)),
                        earlier_job.state.not_in(finished),
                    ).correlate(PipelineJobRecord)))
            ).correlate(PipelineJobRecord))
            from tubeforge.db.batch_automation import is_held
            if is_held(session):
                held_topic = aliased(TopicRecord)
                eligible = and_(eligible, ~exists(select(held_topic.id).where(
                    held_topic.generation_job_id == PipelineJobRecord.id,
                    func.json_extract(held_topic.options_json, "$.batch_plan.id").is_not(None),
                ).correlate(PipelineJobRecord)))
            if only_job_id is not None:
                eligible = and_(eligible, PipelineJobRecord.id == only_job_id)  # a focus is set: nothing else runs
            if job_kinds != "all":
                # A worker started for one kind of work leaves the other kind queued for a different worker.
                clip_job = func.coalesce(func.json_extract(PipelineJobRecord.request_json, "$.production_mode"), "generated") == "source_clip"
                eligible = and_(eligible, clip_job if job_kinds == "clips" else ~clip_job)
            # An ordinary (non-batch) Illustrated Cuts job that reached Final ready waits for review: the Story publication
            # stages need a timing map an illustrated video does not have. Batch illustrated jobs keep their QA claim above.
            plain_link = aliased(TopicRecord)
            eligible = and_(eligible, ~and_(
                PipelineJobRecord.state == JobState.FINAL_READY.value,
                func.json_extract(PipelineJobRecord.request_json, "$.prompt_version") == "m6-content-illustrated-v1",
                ~exists(select(plain_link.id).where(
                    plain_link.generation_job_id == PipelineJobRecord.id,
                    func.json_extract(plain_link.options_json, "$.batch_plan.id").is_not(None),
                ).correlate(PipelineJobRecord)),
            ))
            eligible = and_(eligible, PipelineJobRecord.reference_only.is_(False))
            eligible = and_(eligible, ~and_(
                func.json_extract(PipelineJobRecord.request_json,"$.clip_revision_id").is_not(None),
                PipelineJobRecord.state == JobState.FINAL_READY.value))
            candidate = session.scalar(select(PipelineJobRecord.id).where(eligible, ~batch_blocked, PipelineJobRecord.claim_owner.is_(None)).order_by(PipelineJobRecord.created_at, PipelineJobRecord.id).limit(1))
            if candidate is None:
                return None
            result = session.execute(update(PipelineJobRecord).where(PipelineJobRecord.id == candidate, PipelineJobRecord.claim_owner.is_(None)).values(claim_owner=worker_id, claimed_at=now, heartbeat_at=now, lease_expires_at=lease_expiry, updated_at=now))
            if result.rowcount != 1:
                return None
            return _job_from_record(session.get(PipelineJobRecord, candidate))

    def heartbeat(self, job_id: str, worker_id: str, *, now: datetime, lease_seconds: int) -> bool:
        with self._session_factory.begin() as session:
            result = session.execute(update(PipelineJobRecord).where(PipelineJobRecord.id == job_id, PipelineJobRecord.claim_owner == worker_id).values(heartbeat_at=now, lease_expires_at=now + __import__("datetime").timedelta(seconds=lease_seconds), updated_at=now))
            return result.rowcount == 1

    def owns_lease(self, job_id: str, worker_id: str, *, now: datetime) -> bool:
        """Return whether this worker still owns an unexpired job claim."""
        with self._session_factory() as session:
            return session.scalar(
                select(PipelineJobRecord.id).where(
                    PipelineJobRecord.id == job_id,
                    PipelineJobRecord.claim_owner == worker_id,
                    PipelineJobRecord.lease_expires_at.is_not(None),
                    PipelineJobRecord.lease_expires_at > now,
                )
            ) is not None

    def update_state_if_claimed(self, job_id: str, worker_id: str, *, now: datetime, state: JobState, resume_state: JobState | None = None, failure_message: str | None = None) -> PipelineJob | None:
        """Persist a transition only while the caller still owns the live lease."""
        with self._session_factory.begin() as session:
            record = session.scalar(
                select(PipelineJobRecord).where(
                    PipelineJobRecord.id == job_id,
                    PipelineJobRecord.claim_owner == worker_id,
                    PipelineJobRecord.lease_expires_at.is_not(None),
                    PipelineJobRecord.lease_expires_at > now,
                )
            )
            if record is None:
                return None
            record.state, record.resume_state, record.failure_message = state.value, (resume_state.value if resume_state else None), failure_message
            record.next_retry_at = None
            record.updated_at = now
            session.flush()
            return _job_from_record(record)

    def finish_kahani_if_claimed(self, job_id: str, worker_id: str, *, now: datetime) -> bool:
        """Atomically finish only an uncancelled Kahani render owned by this worker."""
        with self._session_factory.begin() as session:
            result = session.execute(update(PipelineJobRecord).where(
                PipelineJobRecord.id == job_id,
                PipelineJobRecord.state == JobState.KAHANI_RENDERING.value,
                PipelineJobRecord.claim_owner == worker_id,
                PipelineJobRecord.lease_expires_at.is_not(None),
                PipelineJobRecord.lease_expires_at > now,
                PipelineJobRecord.cancellation_requested_at.is_(None),
            ).values(state=JobState.FINAL_READY.value, resume_state=None, failure_message=None,
                     next_retry_at=None, updated_at=now))
            return result.rowcount == 1

    def release_claim(self, job_id: str, worker_id: str) -> None:
        with self._session_factory.begin() as session:
            session.execute(update(PipelineJobRecord).where(PipelineJobRecord.id == job_id, PipelineJobRecord.claim_owner == worker_id).values(claim_owner=None, claimed_at=None, heartbeat_at=None, lease_expires_at=None))

    def pause(self, job_id: str, *, now: datetime) -> str:
        """Pause at the next checkpoint: "paused" when idle, "pausing" when a worker holds it and will park it itself."""
        with self._session_factory.begin() as session:
            if session.bind.dialect.name=="sqlite":
                session.execute(text("BEGIN IMMEDIATE"))
            record = session.get(PipelineJobRecord, job_id)
            if record is None:
                raise KeyError(f"job not found: {job_id}")
            state = JobState(record.state)
            if state not in PAUSABLE_STATES:
                raise ValueError("this job is not in a stage that can be paused")
            if record.claim_owner is None:
                record.state, record.resume_state, record.failure_message = JobState.CANCELLED.value, state.value, None
                record.next_retry_at, record.updated_at = None, now
                if json.loads(record.request_json).get("clip_revision_id")==job_id:
                    revision=session.get(ClipRevisionRecord,job_id)
                    if revision is not None:
                        revision.state,revision.updated_at="cancelled",now
                        admission=session.get(ClipEditAdmissionRecord,revision.clip_id)
                        if admission is not None and admission.active_revision_id==job_id:
                            admission.active_revision_id,admission.updated_at=None,now
                return "paused"
            record.cancellation_requested_at, record.updated_at = now, now
            return "pausing"

    def resume_paused(self, job_id: str) -> PipelineJob:
        """Return a parked job to the stage it stopped in; that stage restarts from its saved checkpoints."""
        with self._session_factory.begin() as session:
            record = session.get(PipelineJobRecord, job_id)
            if record is None:
                raise KeyError(f"job not found: {job_id}")
            if record.state != JobState.CANCELLED.value or record.resume_state is None or record.claim_owner is not None:
                raise ValueError("only a paused job that no worker is stopping can be resumed")
            record.state, record.resume_state, record.failure_message = record.resume_state, None, None
            record.cancellation_requested_at, record.next_retry_at, record.updated_at = None, None, datetime.now(UTC)
            session.flush()
            return _job_from_record(record)

    def request_cancellation(self, job_id: str, *, now: datetime) -> None:
        with self._session_factory.begin() as session:
            session.execute(update(PipelineJobRecord).where(PipelineJobRecord.id == job_id).values(cancellation_requested_at=now, updated_at=now))

    def mark_authentication_restored(self, job_id: str, *, now: datetime) -> None:
        with self._session_factory.begin() as session:
            session.execute(update(PipelineJobRecord).where(PipelineJobRecord.id == job_id, PipelineJobRecord.state == JobState.AUTH_REQUIRED.value).values(authentication_restored_at=now, updated_at=now))

    def schedule_retry(self, job_id: str, worker_id: str, *, now: datetime, next_retry_at: datetime, exhausted: bool, transaction: Session | None = None) -> PipelineJob:
        with nullcontext(transaction) if transaction is not None else self._session_factory.begin() as session:
            record = session.get(PipelineJobRecord, job_id)
            if record is None or record.claim_owner != worker_id: raise KeyError(f"job is not claimed by {worker_id}")
            record.attempt_count += 1
            record.state = (JobState.FAILED_EXHAUSTED if exhausted else JobState.FAILED_RETRYABLE).value
            record.next_retry_at = None if exhausted else next_retry_at
            record.claim_owner = record.claimed_at = record.heartbeat_at = record.lease_expires_at = None
            record.updated_at = now
            session.flush(); return _job_from_record(record)

    def defer_verification(self, job_id: str, worker_id: str, *, now: datetime, next_retry_at: datetime) -> PipelineJob:
        """Release a pending M14 check without consuming a transient-failure retry."""
        with self._session_factory.begin() as session:
            record = session.get(PipelineJobRecord, job_id)
            if record is None or record.claim_owner != worker_id: raise KeyError(f"job is not claimed by {worker_id}")
            record.next_retry_at = next_retry_at
            record.claim_owner = record.claimed_at = record.heartbeat_at = record.lease_expires_at = None
            record.updated_at = now; session.flush(); return _job_from_record(record)

    def update_state(self, job_id: str, state: JobState, resume_state: JobState | None = None, failure_message: str | None = None) -> PipelineJob:
        with self._session_factory.begin() as session:
            record = session.get(PipelineJobRecord, job_id)
            if record is None:
                raise KeyError(f"job not found: {job_id}")
            record.state, record.resume_state, record.failure_message = state.value, (resume_state.value if resume_state else None), failure_message
            record.next_retry_at = None
            record.updated_at = datetime.now(UTC)
            session.flush()
            return _job_from_record(record)

    def retry_approved_asset_validation(self, job_id: str, *, package_identity: str, actor: str) -> PipelineJob:
        """Requeue a failed asset-stage validation with its exact approved script.

        The caller must verify registered checkpoint files before invoking this
        method. The transaction rechecks state, ownership, checkpoint records and
        the immutable script approval before restoring the asset-stage cursor.
        """
        now = datetime.now(UTC)
        with self._session_factory.begin() as session:
            record = session.get(PipelineJobRecord, job_id)
            if record is None:
                raise KeyError(f"job not found: {job_id}")
            refresh = record.state == JobState.PREVIEW_READY.value
            retry = record.state == JobState.FAILED_VALIDATION.value and record.resume_state in {JobState.ASSET_ACQUISITION.value, JobState.PREVIEW_RENDERING.value}
            if not (refresh or retry) or record.claim_owner is not None:
                raise ValueError("only unclaimed approved media checkpoints can be retried")
            if refresh and session.scalar(select(ApprovalRecord).where(
                ApprovalRecord.job_id == job_id,
                ApprovalRecord.gate == ApprovalGate.PREVIEW.value,
                ApprovalRecord.status == ApprovalStatus.APPROVED.value,
            )) is not None:
                raise ValueError("an approved preview requires its own revision workflow")
            if not refresh and record.resume_state == JobState.PREVIEW_RENDERING.value and session.scalar(select(ArtifactRecord).where(
                ArtifactRecord.job_id == job_id,
                ArtifactRecord.stage == JobState.PREVIEW_RENDERING.value,
                ArtifactRecord.name == "preview",
            )) is not None:
                raise ValueError("an existing preview requires its own review/revision workflow")
            package = session.scalar(select(ArtifactRecord).where(
                ArtifactRecord.job_id == job_id,
                ArtifactRecord.stage == JobState.CONTENT_GENERATING.value,
                ArtifactRecord.name == "content_package",
            ))
            packet = session.scalar(select(ArtifactRecord).where(
                ArtifactRecord.job_id == job_id,
                ArtifactRecord.stage == JobState.CONTENT_GENERATING.value,
                ArtifactRecord.name == "source_packet",
            ))
            approval = session.scalar(select(ApprovalRecord).where(
                ApprovalRecord.job_id == job_id,
                ApprovalRecord.gate == ApprovalGate.SCRIPT.value,
                ApprovalRecord.status == ApprovalStatus.APPROVED.value,
                ApprovalRecord.reviewed_identity == package_identity,
            ))
            if package is None or package.checksum_sha256 != package_identity or packet is None or approval is None:
                raise ValueError("exact approved script and source checkpoints are required")
            from_state = record.state
            record.state = JobState.ASSET_ACQUISITION.value
            record.resume_state = None
            record.failure_message = None
            record.next_retry_at = None
            record.updated_at = now
            session.add(JobEventRecord(
                job_id=job_id,
                event_type="validation_retry_requested",
                details_json=json.dumps({
                    "actor": actor,
                    "from_state": from_state,
                    "resume_state": JobState.ASSET_ACQUISITION.value,
                    "reviewed_script_identity": package_identity,
                    "source_packet_checksum": packet.checksum_sha256,
                }, sort_keys=True),
                created_at=now,
            ))
            session.flush()
            return _job_from_record(record)


class TopicRepository:
    """Queue operations with short transactions and a scheduler reservation fence."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def create(self, topic_id: str, *, title: str, notes: str = "", priority: int = 0, options: dict[str, object] | None = None, account_id: str | None = None) -> Topic:
        now = datetime.now(UTC)
        record = TopicRecord(id=topic_id, account_id=account_id, title=title.strip(), notes=notes.strip(), priority=priority, status="ready", options_json=json.dumps(options or {}, sort_keys=True), generation_job_id=None, reserved_by=None, reserved_at=None, lease_expires_at=None, failure_message=None, attempts=0, created_at=now, updated_at=now)
        if not record.title:
            raise ValueError("topic title must not be blank")
        with self._session_factory.begin() as session:
            _require_active_account(session, account_id)
            session.add(record)
        return _topic_from_record(record)

    def create_many(self, entries: tuple[tuple[str, str], ...], *, priority: int = 0, account_id: str | None = None) -> list[Topic]:
        """Bulk backlog entry in one short transaction, rejecting blank lines."""
        now = datetime.now(UTC); records: list[TopicRecord] = []
        for topic_id, title in entries:
            normalized = title.strip()
            if not normalized: raise ValueError("topic title must not be blank")
            records.append(TopicRecord(id=topic_id, account_id=account_id, title=normalized, notes="", priority=priority, status="ready", options_json="{}", generation_job_id=None, reserved_by=None, reserved_at=None, lease_expires_at=None, failure_message=None, attempts=0, created_at=now, updated_at=now))
        with self._session_factory.begin() as session:
            _require_active_account(session, account_id)
            session.add_all(records)
        return [_topic_from_record(item) for item in records]

    def list(self, *, status: str | None = None, limit: int | None = 200, account_id: str | None | object = _ALL_ACCOUNTS) -> list[Topic]:
        with self._session_factory() as session:
            query = select(TopicRecord)
            if status:
                query = query.where(TopicRecord.status == status)
            if account_id is not _ALL_ACCOUNTS:
                query = query.where(TopicRecord.account_id == account_id)
            rows = session.scalars(query.order_by(TopicRecord.priority.desc(), TopicRecord.created_at, TopicRecord.id).limit(limit))
            return [_topic_from_record(row) for row in rows]

    def get(self, topic_id: str) -> Topic:
        with self._session_factory() as session:
            record = session.get(TopicRecord, topic_id)
            if record is None: raise KeyError("topic not found")
            return _topic_from_record(record)

    def reserve_and_create_job(self, *, topic_id: str, scheduler_id: str, job_id: str, request: ContentRequest, lease_seconds: int, destination_account_ids: tuple[str, ...] = (), video_description: str | None = None, account_id: str | None = None, batch_run=None, expected_batch_plan=None) -> PipelineJob | None:
        """Atomically convert one READY topic into exactly one ordinary job."""
        now = datetime.now(UTC)
        with self._session_factory.begin() as session:
            _require_active_account(session, account_id)
            existing = session.get(TopicRecord, topic_id)
            if expected_batch_plan is not None and (existing is None or json.loads(existing.options_json).get('batch_plan') != expected_batch_plan):
                raise ValueError('episode changed during preparation; reload before producing')
            if expected_batch_plan is not None:
                for destination_id in destination_account_ids:
                    identities = expected_batch_plan.get('destination_identities', {})
                    if destination_id in identities:
                        account = session.get(SocialAccountRecord, destination_id)
                        if account is None or account.external_account_id != identities[destination_id]:
                            raise ValueError('profile destination identity changed; review account bindings')
            if existing and 'batch_plan' in json.loads(existing.options_json):
                from tubeforge.db.batch_automation import is_held
                if is_held(session):
                    raise ValueError('batch production is on hold')
                if batch_run:
                    run_id, token, run_now = batch_run
                    run = session.get(ScheduleRunRecord, run_id)
                    details = json.loads(run.details_json) if run else {}
                    if not run or run.state != 'running' or details.get('owner') != token or datetime.fromisoformat(details['lease_until']) <= run_now:
                        raise ValueError('batch scheduler ownership lost')
            if existing and 'batch_plan' in json.loads(existing.options_json) and scheduler_id != 'batch-operator':
                return None
            result = session.execute(update(TopicRecord).where(TopicRecord.id == topic_id, TopicRecord.account_id == account_id, TopicRecord.status == "ready").values(status="generating", generation_job_id=job_id, reserved_by=scheduler_id, reserved_at=now, lease_expires_at=now + timedelta(seconds=lease_seconds), attempts=TopicRecord.attempts + 1, updated_at=now))
            if result.rowcount != 1:
                return None
            record = PipelineJobRecord(id=job_id, request_json=request.model_dump_json(), video_description=video_description.strip() if video_description is not None else None, state=JobState.TOPIC_CREATED.value, resume_state=None, failure_message=None, created_at=now, updated_at=now, claim_owner=None, claimed_at=None, lease_expires_at=None, heartbeat_at=None, attempt_count=0, next_retry_at=None, cancellation_requested_at=None, authentication_restored_at=None)
            session.add(record)
            _snapshot_video_destinations(session, job_id, destination_account_ids, video_description, now)
            session.flush()
            return _job_from_record(record)


class ScheduleRepository:
    """Cron configuration and exactly-once schedule-run registration."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def create(self, schedule_id: str, *, name: str, cron: str, timezone: str, next_run_at: datetime, options: dict[str, object] | None = None, account_id: str | None = None) -> Schedule:
        now = datetime.now(UTC)
        record = ScheduleRecord(id=schedule_id, account_id=account_id, name=name.strip(), cron=cron.strip(), timezone=timezone, enabled=True, options_json=json.dumps(options or {}, sort_keys=True), last_run_at=None, next_run_at=next_run_at, created_at=now, updated_at=now)
        if not record.name: raise ValueError("schedule name must not be blank")
        with self._session_factory.begin() as session:
            _require_active_account(session, account_id)
            session.add(record)
        return _schedule_from_record(record)

    def list(self) -> list[Schedule]:
        with self._session_factory() as session:
            return [_schedule_from_record(row) for row in session.scalars(select(ScheduleRecord).order_by(ScheduleRecord.name))]

    def due(self, now: datetime) -> list[Schedule]:
        with self._session_factory() as session:
            rows = session.scalars(select(ScheduleRecord).where(ScheduleRecord.enabled.is_(True), ScheduleRecord.next_run_at <= now).order_by(ScheduleRecord.next_run_at))
            return [_schedule_from_record(row) for row in rows]

    def begin_run(self, *, run_id: str, schedule_id: str, run_key: str, now: datetime) -> bool:
        try:
            with self._session_factory.begin() as session:
                session.add(ScheduleRunRecord(id=run_id, schedule_id=schedule_id, run_key=run_key, state="running", topic_id=None, job_id=None, details_json="{}", started_at=now, finished_at=None))
            return True
        except IntegrityError:
            return False

    def finish_run(self, *, run_id: str, state: str, now: datetime, topic_id: str | None = None, job_id: str | None = None, details: dict[str, object] | None = None) -> None:
        with self._session_factory.begin() as session:
            record = session.get(ScheduleRunRecord, run_id)
            if record is None: raise KeyError("schedule run not found")
            record.state, record.topic_id, record.job_id, record.details_json, record.finished_at = state, topic_id, job_id, json.dumps(details or {}, sort_keys=True), now

    def advance(self, schedule_id: str, *, now: datetime, next_run_at: datetime) -> None:
        with self._session_factory.begin() as session:
            record = session.get(ScheduleRecord, schedule_id)
            if record is None: raise KeyError("schedule not found")
            record.last_run_at, record.next_run_at, record.updated_at = now, next_run_at, now


class SocialAccountRepository:
    """Account metadata is safe to list; encrypted credentials are never returned."""
    def __init__(self, session_factory: sessionmaker[Session]) -> None: self._session_factory = session_factory
    def create(self, account_id: str, *, platform: str, display_name: str, external_account_id: str | None, auth_type: str, credential_ciphertext: str | None, scopes: tuple[str, ...], capabilities: tuple[str, ...], token_expires_at: datetime | None = None, category: str = "general", default_description: str = "", group_id: str | None = None) -> SocialAccount:
        if platform not in {"youtube", "instagram", "facebook", "snapchat", "x"}: raise ValueError("unsupported platform")
        if not category.strip() or len(category) > 100 or len(default_description) > 5000: raise ValueError("invalid account profile")
        now = datetime.now(UTC)
        record = SocialAccountRecord(id=account_id, group_id=group_id, platform=platform, display_name=display_name.strip(), category=category.strip(), default_description=default_description.strip(), external_account_id=external_account_id, auth_type=auth_type, credential_ciphertext=credential_ciphertext, scopes_json=json.dumps(scopes), token_expires_at=token_expires_at, status="unconfigured" if auth_type == "oauth" else "manual_handoff_required", capabilities_json=json.dumps(capabilities), is_default=False, disabled=False, last_validated_at=None, created_at=now, updated_at=now)
        if not record.display_name: raise ValueError("display name must not be blank")
        with self._session_factory.begin() as session: session.add(record)
        return _social_account_from_record(record)
    def list(self) -> list[SocialAccount]:
        with self._session_factory() as session: return [_social_account_from_record(row) for row in session.scalars(select(SocialAccountRecord).order_by(SocialAccountRecord.platform, SocialAccountRecord.display_name))]
    def update_profile(self, account_id: str, *, display_name: str, category: str, default_description: str) -> SocialAccount:
        if not display_name.strip() or not category.strip() or len(default_description) > 5000: raise ValueError("invalid account profile")
        with self._session_factory.begin() as session:
            row = session.get(SocialAccountRecord, account_id)
            if row is None: raise KeyError("account not found")
            row.display_name, row.category, row.default_description, row.updated_at = display_name.strip(), category.strip(), default_description.strip(), datetime.now(UTC)
            session.flush()
            result = _social_account_from_record(row)
        return result
    def assign_group(self, account_id: str, group_id: str) -> None:
        with self._session_factory.begin() as session:
            row = session.get(SocialAccountRecord, account_id)
            if row is None: raise KeyError("account not found")
            row.group_id, row.updated_at = group_id, datetime.now(UTC)
    def set_default(self, account_id: str) -> SocialAccount:
        """Select one local creation default without changing saved job intents."""
        with self._session_factory.begin() as session:
            row = session.get(SocialAccountRecord, account_id)
            if row is None: raise KeyError("account not found")
            if row.disabled: raise ValueError("disabled account cannot be the default")
            now = datetime.now(UTC)
            for account in session.scalars(select(SocialAccountRecord).where(SocialAccountRecord.is_default.is_(True))):
                account.is_default, account.updated_at = False, now
            row.is_default, row.updated_at = True, now
            session.flush()
            result = _social_account_from_record(row)
        return result
    def credential_ciphertext(self, account_id: str) -> str | None:
        with self._session_factory() as session:
            row = session.get(SocialAccountRecord, account_id)
            if row is None: raise KeyError("account not found")
            return row.credential_ciphertext
    def disable(self, account_id: str) -> None:
        with self._session_factory.begin() as session:
            row = session.get(SocialAccountRecord, account_id)
            if row is None: raise KeyError("account not found")
            row.disabled, row.is_default, row.status, row.updated_at = True, False, "disabled", datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class AccountGroup:
    id: str; name: str; category: str; default_description: str


class AccountGroupRepository:
    """Groups connections (one per platform) under a person or brand."""
    def __init__(self, session_factory: sessionmaker[Session]) -> None: self._session_factory = session_factory
    @staticmethod
    def _view(row: AccountGroupRecord) -> AccountGroup: return AccountGroup(row.id, row.name, row.category, row.default_description)
    def create(self, group_id: str, *, name: str, category: str = "general", default_description: str = "") -> AccountGroup:
        if not name.strip() or not category.strip() or len(name) > 200 or len(category) > 100 or len(default_description) > 5000: raise ValueError("invalid account")
        now = datetime.now(UTC)
        row = AccountGroupRecord(id=group_id, name=name.strip(), category=category.strip(), default_description=default_description.strip(), created_at=now, updated_at=now)
        with self._session_factory.begin() as session: session.add(row)
        return self._view(row)
    def list(self) -> list[AccountGroup]:
        with self._session_factory() as session: return [self._view(row) for row in session.scalars(select(AccountGroupRecord).order_by(AccountGroupRecord.name))]
    def get(self, group_id: str) -> AccountGroup | None:
        with self._session_factory() as session:
            row = session.get(AccountGroupRecord, group_id)
            return self._view(row) if row else None
    def update(self, group_id: str, *, name: str, category: str, default_description: str) -> AccountGroup:
        if not name.strip() or not category.strip() or len(default_description) > 5000: raise ValueError("invalid account")
        with self._session_factory.begin() as session:
            row = session.get(AccountGroupRecord, group_id)
            if row is None: raise KeyError("account not found")
            row.name, row.category, row.default_description, row.updated_at = name.strip(), category.strip(), default_description.strip(), datetime.now(UTC)
            session.flush()
            return self._view(row)


class ArtifactRepository:
    """Store artifact checkpoints after their on-disk content is validated."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def get(self, job_id: str, stage: JobState, name: str) -> Artifact | None:
        with self._session_factory() as session:
            record = session.scalar(select(ArtifactRecord).where(ArtifactRecord.job_id == job_id, ArtifactRecord.stage == stage.value, ArtifactRecord.name == name))
            return _artifact_from_record(record) if record else None

    def list_for_job(self, job_id: str) -> list[Artifact]:
        """Return registered artifacts for a job; paths remain server-controlled."""
        with self._session_factory() as session:
            records = session.scalars(
                select(ArtifactRecord)
                .where(ArtifactRecord.job_id == job_id)
                .order_by(ArtifactRecord.created_at, ArtifactRecord.stage, ArtifactRecord.name)
            )
            return [_artifact_from_record(record) for record in records]

    def remove_for_job(self, job_id: str) -> list[Artifact]:
        """Forget one retained job's local artifacts but preserve its audit trail."""
        with self._session_factory.begin() as session:
            records = list(session.scalars(select(ArtifactRecord).where(ArtifactRecord.job_id == job_id)))
            artifacts = [_artifact_from_record(record) for record in records]
            session.execute(delete(ArtifactRecord).where(ArtifactRecord.job_id == job_id))
            return artifacts

    def save(self, artifact: Artifact, *, transaction: Session | None = None) -> Artifact:
        with nullcontext(transaction) if transaction is not None else self._session_factory.begin() as session:
            record = session.scalar(select(ArtifactRecord).where(ArtifactRecord.job_id == artifact.job_id, ArtifactRecord.stage == artifact.stage.value, ArtifactRecord.name == artifact.name))
            if record is None:
                record = ArtifactRecord(job_id=artifact.job_id, stage=artifact.stage.value, name=artifact.name, path=artifact.path, checksum_sha256=artifact.checksum_sha256, provenance_json=json.dumps(artifact.provenance, sort_keys=True), created_at=datetime.now(UTC))
                session.add(record)
            else:
                record.path, record.checksum_sha256, record.provenance_json = artifact.path, artifact.checksum_sha256, json.dumps(artifact.provenance, sort_keys=True)
        return artifact

    def save_if_claimed(self, artifact: Artifact, worker_id: str, *, now: datetime) -> Artifact | None:
        """Save a checkpoint only if its job lease still belongs to the caller."""
        with self._session_factory.begin() as session:
            owned = session.scalar(
                select(PipelineJobRecord.id).where(
                    PipelineJobRecord.id == artifact.job_id,
                    PipelineJobRecord.claim_owner == worker_id,
                    PipelineJobRecord.lease_expires_at.is_not(None),
                    PipelineJobRecord.lease_expires_at > now,
                )
            )
            if owned is None:
                return None
            record = session.scalar(select(ArtifactRecord).where(ArtifactRecord.job_id == artifact.job_id, ArtifactRecord.stage == artifact.stage.value, ArtifactRecord.name == artifact.name))
            if record is None:
                session.add(ArtifactRecord(job_id=artifact.job_id, stage=artifact.stage.value, name=artifact.name, path=artifact.path, checksum_sha256=artifact.checksum_sha256, provenance_json=json.dumps(artifact.provenance, sort_keys=True), created_at=now))
            else:
                record.path, record.checksum_sha256, record.provenance_json = artifact.path, artifact.checksum_sha256, json.dumps(artifact.provenance, sort_keys=True)
        return artifact


    def save_bundle_if_claimed(self, artifacts: list[Artifact], worker_id: str, *, now: datetime) -> bool:
        """Atomically register a single job's bundle while its worker owns the lease."""
        if not artifacts or len({item.job_id for item in artifacts}) != 1:
            raise ValueError("artifact bundle must contain one job")
        if len({(item.stage, item.name) for item in artifacts}) != len(artifacts):
            raise ValueError("artifact bundle contains duplicate checkpoints")
        job_id = artifacts[0].job_id
        with self._session_factory.begin() as session:
            # A conditional write locks the job row for the duration of the
            # transaction, serializing a concurrent lease transfer or cancellation.
            owned = session.execute(update(PipelineJobRecord).where(
                PipelineJobRecord.id == job_id,
                PipelineJobRecord.claim_owner == worker_id,
                PipelineJobRecord.lease_expires_at.is_not(None),
                PipelineJobRecord.lease_expires_at > now,
                PipelineJobRecord.cancellation_requested_at.is_(None),
            ).values(claim_owner=worker_id))
            if owned.rowcount != 1:
                return False
            for artifact in artifacts:
                self.save(artifact, transaction=session)
        return True


class JobEventRepository:
    """Durable append-only dashboard activity, independent of Docker logs."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def append(self, job_id: str, event_type: str, **details: object) -> JobEvent:
        with self._session_factory.begin() as session:
            record = JobEventRecord(
                job_id=job_id,
                event_type=event_type,
                details_json=json.dumps(details, sort_keys=True, default=str),
                created_at=datetime.now(UTC),
            )
            session.add(record)
            session.flush()
            return _job_event_from_record(record)

    def list_for_job(self, job_id: str, *, limit: int = 100) -> list[JobEvent]:
        with self._session_factory() as session:
            rows = session.scalars(
                select(JobEventRecord)
                .where(JobEventRecord.job_id == job_id)
                .order_by(JobEventRecord.created_at.desc(), JobEventRecord.id.desc())
                .limit(limit)
            )
            return list(reversed([_job_event_from_record(row) for row in rows]))


class SourceMediaRepository:
    """Persist source identity separately from mutable job request JSON."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def save(self, media: SourceMedia) -> SourceMedia:
        now = datetime.now(UTC)
        with self._session_factory.begin() as session:
            record = session.scalar(select(SourceMediaRecord).where(SourceMediaRecord.job_id == media.job_id))
            values = {
                "provider": media.provider, "source_url": media.source_url,
                "external_id": media.external_id, "creator_id": media.creator_id,
                "title": media.title, "duration_seconds": media.duration_seconds,
                "metadata_json": json.dumps(media.metadata, sort_keys=True),
            }
            if record is None:
                record = SourceMediaRecord(job_id=media.job_id, created_at=now, updated_at=now, **values)
                session.add(record)
            else:
                for key, value in values.items(): setattr(record, key, value)
                record.updated_at = now
            session.flush()
        return media

    def get(self, job_id: str) -> SourceMedia | None:
        with self._session_factory() as session:
            record = session.scalar(select(SourceMediaRecord).where(SourceMediaRecord.job_id == job_id))
            if record is None: return None
            return SourceMedia(record.job_id, record.provider, record.source_url, record.external_id, record.creator_id, record.title, record.duration_seconds, json.loads(record.metadata_json))


class HeavyWorkLeaseRepository:
    """Database-backed singleton admission lease shared by all worker processes."""

    LEASE_NAME = "pipeline-heavy-work"

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def acquire(self, owner: str, *, now: datetime, lease_seconds: int, reclaim_prefix: str | None = None) -> bool:
        """Claim the global lease if it is absent, expired, or already ours."""
        now = _as_utc(now)
        expires_at = now + timedelta(seconds=lease_seconds)
        try:
            with self._session_factory.begin() as session:
                record = session.get(HeavyWorkLeaseRecord, self.LEASE_NAME)
                if record is None:
                    session.add(HeavyWorkLeaseRecord(name=self.LEASE_NAME, owner=owner, acquired_at=now, heartbeat_at=now, lease_expires_at=expires_at))
                    return True
                # A stale read must not overwrite another worker's new lease.
                # SQLite readers can observe the same released row before either
                # transaction writes; admission therefore needs a conditional CAS.
                available=or_(HeavyWorkLeaseRecord.owner==owner,HeavyWorkLeaseRecord.lease_expires_at.is_(None),HeavyWorkLeaseRecord.lease_expires_at<=now)
                # LF2 may transfer an uncertain invocation's admission only after
                # claiming that exact run with a fresh durable fencing token.
                if reclaim_prefix:
                    available=or_(available,HeavyWorkLeaseRecord.owner.startswith(reclaim_prefix,autoescape=True))
                result=session.execute(update(HeavyWorkLeaseRecord).where(
                    HeavyWorkLeaseRecord.name==self.LEASE_NAME,
                    available,
                ).values(owner=owner,acquired_at=now,heartbeat_at=now,lease_expires_at=expires_at).execution_options(synchronize_session=False))
                return result.rowcount==1
        except IntegrityError:
            # A simultaneous first insert won. Re-read under a fresh transaction.
            return self.acquire(owner, now=now, lease_seconds=lease_seconds, reclaim_prefix=reclaim_prefix)

    def heartbeat(self, owner: str, *, now: datetime, lease_seconds: int) -> bool:
        now = _as_utc(now)
        with self._session_factory.begin() as session:
            result = session.execute(
                update(HeavyWorkLeaseRecord)
                .where(
                    HeavyWorkLeaseRecord.name == self.LEASE_NAME,
                    HeavyWorkLeaseRecord.owner == owner,
                    HeavyWorkLeaseRecord.lease_expires_at.is_not(None),
                    HeavyWorkLeaseRecord.lease_expires_at > now,
                )
                .values(heartbeat_at=now, lease_expires_at=now + timedelta(seconds=lease_seconds))
            )
            return result.rowcount == 1

    def owns(self, owner: str, *, now: datetime) -> bool:
        now = _as_utc(now)
        with self._session_factory() as session:
            return session.scalar(
                select(HeavyWorkLeaseRecord.name).where(
                    HeavyWorkLeaseRecord.name == self.LEASE_NAME,
                    HeavyWorkLeaseRecord.owner == owner,
                    HeavyWorkLeaseRecord.lease_expires_at.is_not(None),
                    HeavyWorkLeaseRecord.lease_expires_at > now,
                )
            ) is not None

    def release(self, owner: str) -> None:
        with self._session_factory.begin() as session:
            session.execute(
                update(HeavyWorkLeaseRecord)
                .where(HeavyWorkLeaseRecord.name == self.LEASE_NAME, HeavyWorkLeaseRecord.owner == owner)
                .values(owner=None, acquired_at=None, heartbeat_at=None, lease_expires_at=None)
            )


class PublicationRepository:
    """Persist M13 remote progress before each externally visible operation."""
    def __init__(self, session_factory: sessionmaker[Session]) -> None: self._session_factory = session_factory
    def get(self, publication_identity: str) -> PublicationRecord | None:
        with self._session_factory() as session: return session.scalar(select(PublicationRecord).where(PublicationRecord.publication_identity == publication_identity))
    def ensure(self, job_id: str, identity: str, package_identity: str, channel_id: str, provenance: dict[str, object]) -> PublicationRecord:
        with self._session_factory.begin() as session:
            record = session.scalar(select(PublicationRecord).where(PublicationRecord.publication_identity == identity))
            if record is None:
                record = PublicationRecord(job_id=job_id, publication_identity=identity, package_identity=package_identity, channel_id=channel_id, state="pending", remote_video_id=None, metadata_applied=False, thumbnail_applied=False, provenance_json=json.dumps(provenance, sort_keys=True), error_message=None, created_at=datetime.now(UTC), updated_at=datetime.now(UTC)); session.add(record)
            session.flush(); return record
    def update(self, identity: str, **values: object) -> PublicationRecord:
        with self._session_factory.begin() as session:
            record = session.scalar(select(PublicationRecord).where(PublicationRecord.publication_identity == identity))
            if record is None: raise KeyError(identity)
            for key, value in values.items(): setattr(record, key, value)
            record.updated_at = datetime.now(UTC); session.flush(); return record
    def observe(self, identity: str, health: str, snapshot: dict[str, object], drift: dict[str, object]) -> None:
        with self._session_factory.begin() as session:
            session.add(PublicationObservationRecord(publication_identity=identity, health=health, snapshot_json=json.dumps(snapshot, sort_keys=True), drift_json=json.dumps(drift, sort_keys=True), observed_at=datetime.now(UTC)))
    def observations(self, identity: str) -> list[PublicationObservationRecord]:
        with self._session_factory() as session:
            return list(session.scalars(select(PublicationObservationRecord).where(PublicationObservationRecord.publication_identity == identity).order_by(PublicationObservationRecord.id)))
    def healthy_with_remote_ids(self) -> list[PublicationRecord]:
        with self._session_factory() as session:
            return list(session.scalars(select(PublicationRecord).where(PublicationRecord.state == "healthy", PublicationRecord.remote_video_id.is_not(None))))


class AnalyticsRepository:
    """Small durable store for independent M15/M16 observational work."""
    def __init__(self, session_factory: sessionmaker[Session]) -> None: self._session_factory = session_factory
    def save_snapshot(self, values: dict[str, object]) -> AnalyticsSnapshotRecord:
        with self._session_factory.begin() as session:
            record = session.scalar(select(AnalyticsSnapshotRecord).where(AnalyticsSnapshotRecord.snapshot_identity == values["snapshot_identity"]))
            if record is None:
                record = AnalyticsSnapshotRecord(**values); session.add(record)
            session.flush(); return record
    def snapshots(self, publication_identity: str) -> list[AnalyticsSnapshotRecord]:
        with self._session_factory() as session:
            return list(session.scalars(select(AnalyticsSnapshotRecord).where(AnalyticsSnapshotRecord.publication_identity == publication_identity).order_by(AnalyticsSnapshotRecord.observed_at)))
    def snapshot(self, identity: str) -> AnalyticsSnapshotRecord | None:
        with self._session_factory() as session: return session.scalar(select(AnalyticsSnapshotRecord).where(AnalyticsSnapshotRecord.snapshot_identity == identity))
    def channel_latest_snapshots(self, channel_id: str) -> list[AnalyticsSnapshotRecord]:
        with self._session_factory() as session:
            rows = list(session.scalars(select(AnalyticsSnapshotRecord).where(AnalyticsSnapshotRecord.channel_id == channel_id).order_by(AnalyticsSnapshotRecord.publication_identity, AnalyticsSnapshotRecord.observed_at.desc())))
            seen: set[str] = set(); return [row for row in rows if not (row.publication_identity in seen or seen.add(row.publication_identity))]
    def latest_snapshots(self) -> list[AnalyticsSnapshotRecord]:
        with self._session_factory() as session:
            rows = list(session.scalars(select(AnalyticsSnapshotRecord).order_by(AnalyticsSnapshotRecord.publication_identity, AnalyticsSnapshotRecord.observed_at.desc())))
            seen: set[str] = set(); latest = []
            for row in rows:
                if row.publication_identity not in seen: seen.add(row.publication_identity); latest.append(row)
            return latest
    def save_evaluation(self, values: dict[str, object]) -> PerformanceEvaluationRecord:
        with self._session_factory.begin() as session:
            record = session.scalar(select(PerformanceEvaluationRecord).where(PerformanceEvaluationRecord.evaluation_identity == values["evaluation_identity"]))
            if record is None: record = PerformanceEvaluationRecord(**values); session.add(record)
            session.flush(); return record
    def save_proposal(self, values: dict[str, object]) -> OptimizationProposalRecord:
        with self._session_factory.begin() as session:
            record = session.scalar(select(OptimizationProposalRecord).where(OptimizationProposalRecord.proposal_identity == values["proposal_identity"]))
            if record is None: record = OptimizationProposalRecord(**values); session.add(record)
            session.flush(); return record
    def proposal(self, identity: str) -> OptimizationProposalRecord | None:
        with self._session_factory() as session: return session.scalar(select(OptimizationProposalRecord).where(OptimizationProposalRecord.proposal_identity == identity))
    def evaluation(self, identity: str) -> PerformanceEvaluationRecord | None:
        with self._session_factory() as session: return session.scalar(select(PerformanceEvaluationRecord).where(PerformanceEvaluationRecord.evaluation_identity == identity))


class OptimizationRepository:
    """Durable M17--M19 candidate, execution, and experiment state."""
    def __init__(self, session_factory: sessionmaker[Session]) -> None: self._session_factory = session_factory
    def save_set(self, values: dict[str, object]) -> OptimizationCandidateSetRecord:
        with self._session_factory.begin() as session:
            row = session.scalar(select(OptimizationCandidateSetRecord).where(OptimizationCandidateSetRecord.generation_identity == values["generation_identity"]))
            if row is None: row = OptimizationCandidateSetRecord(**values); session.add(row)
            session.flush(); return row
    def save_candidate(self, values: dict[str, object]) -> OptimizationCandidateRecord:
        with self._session_factory.begin() as session:
            row = session.scalar(select(OptimizationCandidateRecord).where(OptimizationCandidateRecord.candidate_identity == values["candidate_identity"]))
            if row is None: row = OptimizationCandidateRecord(**values); session.add(row)
            session.flush(); return row
    def candidate(self, identity: str) -> OptimizationCandidateRecord | None:
        with self._session_factory() as session: return session.scalar(select(OptimizationCandidateRecord).where(OptimizationCandidateRecord.candidate_identity == identity))
    def select(self, identity: str) -> OptimizationCandidateRecord:
        with self._session_factory.begin() as session:
            row = session.scalar(select(OptimizationCandidateRecord).where(OptimizationCandidateRecord.candidate_identity == identity))
            if row is None: raise KeyError(identity)
            row.state = "SELECTED"; session.flush(); return row
    def execution(self, identity: str) -> OptimizationExecutionRecord | None:
        with self._session_factory() as session: return session.scalar(select(OptimizationExecutionRecord).where(OptimizationExecutionRecord.execution_identity == identity))
    def save_execution(self, values: dict[str, object]) -> OptimizationExecutionRecord:
        with self._session_factory.begin() as session:
            row = session.scalar(select(OptimizationExecutionRecord).where(OptimizationExecutionRecord.execution_identity == values["execution_identity"]))
            if row is None: row = OptimizationExecutionRecord(**values); session.add(row)
            session.flush(); return row
    def update_execution(self, identity: str, **values: object) -> OptimizationExecutionRecord:
        with self._session_factory.begin() as session:
            row = session.scalar(select(OptimizationExecutionRecord).where(OptimizationExecutionRecord.execution_identity == identity))
            if row is None: raise KeyError(identity)
            for key, value in values.items(): setattr(row, key, value)
            row.updated_at = datetime.now(UTC); session.flush(); return row
    def save_experiment(self, values: dict[str, object]) -> OptimizationExperimentRecord:
        with self._session_factory.begin() as session:
            row = session.scalar(select(OptimizationExperimentRecord).where(OptimizationExperimentRecord.execution_identity == values["execution_identity"]))
            if row is None: row = OptimizationExperimentRecord(**values); session.add(row)
            session.flush(); return row
    def experiments(self) -> list[OptimizationExperimentRecord]:
        with self._session_factory() as session: return list(session.scalars(select(OptimizationExperimentRecord).order_by(OptimizationExperimentRecord.started_at)))

class LearningRepository:
    """Durable, idempotent M20--M23 outcomes, channel learning, and briefs."""
    def __init__(self, session_factory: sessionmaker[Session]) -> None: self._session_factory = session_factory
    def _save(self, model, key: str, values: dict[str, object]):
        with self._session_factory.begin() as session:
            row = session.scalar(select(model).where(getattr(model, key) == values[key]))
            if row is None: row = model(**values); session.add(row)
            session.flush(); return row
    def save_outcome(self, values: dict[str, object]) -> ExperimentOutcomeRecord: return self._save(ExperimentOutcomeRecord, "outcome_identity", values)
    def save_event(self, values: dict[str, object]) -> LearningEventRecord: return self._save(LearningEventRecord, "event_identity", values)
    def save_baseline(self, values: dict[str, object]) -> ChannelBaselineRecord: return self._save(ChannelBaselineRecord, "baseline_identity", values)
    def save_recommendation(self, values: dict[str, object]) -> NextVideoRecommendationRecord: return self._save(NextVideoRecommendationRecord, "recommendation_identity", values)
    def save_brief(self, values: dict[str, object]) -> NextVideoBriefRecord: return self._save(NextVideoBriefRecord, "brief_identity", values)
    def active_recommendations(self, channel_id: str) -> list[NextVideoRecommendationRecord]:
        with self._session_factory() as session: return list(session.scalars(select(NextVideoRecommendationRecord).where(NextVideoRecommendationRecord.channel_id == channel_id, NextVideoRecommendationRecord.status == "ACTIVE").order_by(NextVideoRecommendationRecord.created_at)))


class ApprovalRepository:
    """Record and query explicit approval gates."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def record(self, approval_id: str, job_id: str, gate: ApprovalGate, status: ApprovalStatus = ApprovalStatus.APPROVED, *, actor: str | None = None, reviewed_identity: str | None = None, audit: dict[str, object] | None = None, transaction: Session | None = None) -> None:
        """Store one immutable human decision; duplicate requests are idempotent."""
        with nullcontext(transaction) if transaction is not None else self._session_factory.begin() as session:
            existing = session.get(ApprovalRecord, approval_id)
            if existing is not None:
                if (existing.job_id, existing.gate, existing.status, existing.reviewed_identity) != (job_id, gate.value, status.value, reviewed_identity):
                    raise ValueError(f"approval id conflicts with existing decision: {approval_id}")
                return
            decision = self._decision_query(job_id, gate, reviewed_identity)
            effective = session.scalar(decision)
            if effective is not None:
                if effective.status != status.value:
                    raise ValueError("approval decision conflicts with existing decision")
                return
            session.execute(update(PipelineJobRecord).where(PipelineJobRecord.id == job_id, PipelineJobRecord.state.in_([JobState.SCRIPT_APPROVAL_REQUIRED.value, JobState.PREVIEW_READY.value])).values(next_retry_at=None))
            session.add(ApprovalRecord(id=approval_id, job_id=job_id, gate=gate.value, status=status.value, created_at=datetime.now(UTC), actor=actor, reviewed_identity=reviewed_identity, decision_identity=self._decision_identity(reviewed_identity), audit_json=json.dumps(audit or {}, sort_keys=True)))

    @staticmethod
    def _decision_identity(reviewed_identity: str | None) -> str:
        """Return the non-null database key for a reviewed identity."""
        return reviewed_identity or ""

    @staticmethod
    def _decision_query(job_id: str, gate: ApprovalGate, reviewed_identity: str | None):
        return select(ApprovalRecord).where(
            ApprovalRecord.job_id == job_id,
            ApprovalRecord.gate == gate.value,
            ApprovalRecord.decision_identity == ApprovalRepository._decision_identity(reviewed_identity),
        )

    def decision(self, job_id: str, gate: ApprovalGate, *, reviewed_identity: str | None = None) -> ApprovalRecord | None:
        with self._session_factory() as session:
            return session.scalar(self._decision_query(job_id, gate, reviewed_identity))

    def approved(self, job_id: str, gate: ApprovalGate, *, reviewed_identity: str | None = None) -> ApprovalRecord | None:
        with self._session_factory() as session:
            decision = session.scalar(self._decision_query(job_id, gate, reviewed_identity))
            return decision if decision and decision.status == ApprovalStatus.APPROVED.value else None

    def rejected(self, job_id: str, gate: ApprovalGate, *, reviewed_identity: str | None = None) -> ApprovalRecord | None:
        with self._session_factory() as session:
            decision = session.scalar(self._decision_query(job_id, gate, reviewed_identity))
            return decision if decision and decision.status == ApprovalStatus.REJECTED.value else None


def _job_from_record(record: PipelineJobRecord) -> PipelineJob:
    return PipelineJob(record.id, ContentRequest.model_validate_json(record.request_json), JobState(record.state), JobState(record.resume_state) if record.resume_state else None, record.failure_message, record.claim_owner, record.attempt_count, record.next_retry_at, record.cancellation_requested_at, record.authentication_restored_at, record.created_at, record.reference_only)


def _topic_from_record(record: TopicRecord) -> Topic:
    return Topic(record.id, record.title, record.notes, record.priority, record.status, json.loads(record.options_json), record.generation_job_id, record.attempts, record.account_id)


def _schedule_from_record(record: ScheduleRecord) -> Schedule:
    return Schedule(record.id, record.name, record.cron, record.timezone, record.enabled, json.loads(record.options_json), record.last_run_at, record.next_run_at, record.account_id)


def _social_account_from_record(record: SocialAccountRecord) -> SocialAccount:
    # Older API calls could mark browser-supplied tokens connected without
    # validating the remote identity. Never surface those rows as trusted.
    status = "verification_required" if record.status == "connected" and record.last_validated_at is None else record.status
    return SocialAccount(record.id, record.platform, record.display_name, record.external_account_id, record.auth_type, tuple(json.loads(record.scopes_json)), status, tuple(json.loads(record.capabilities_json)), record.is_default, record.disabled, record.token_expires_at, record.last_validated_at, record.category, record.default_description, record.group_id)


def _job_event_from_record(record: JobEventRecord) -> JobEvent:
    return JobEvent(record.id, record.job_id, record.event_type, json.loads(record.details_json), record.created_at)


class ExternalOperationRepository:
    """Persist idempotency reservations and completed receipts for publishers."""
    def __init__(self, session_factory: sessionmaker[Session]) -> None: self._session_factory = session_factory
    def receipt(self, key: str) -> dict[str, object] | None:
        with self._session_factory() as session:
            record = session.scalar(select(ExternalOperationRecord).where(ExternalOperationRecord.idempotency_key == key))
            return json.loads(record.receipt_json) if record and record.receipt_json else None
    def reserve(self, job_id: str, operation: str, key: str) -> bool:
        try:
            with self._session_factory.begin() as session:
                session.add(ExternalOperationRecord(job_id=job_id, operation=operation, idempotency_key=key, receipt_json=None, created_at=datetime.now(UTC), completed_at=None))
            return True
        except IntegrityError:
            return False
    def complete(self, key: str, receipt: dict[str, object]) -> None:
        with self._session_factory.begin() as session:
            record = session.scalar(select(ExternalOperationRecord).where(ExternalOperationRecord.idempotency_key == key))
            if record: record.receipt_json, record.completed_at = json.dumps(receipt, sort_keys=True), datetime.now(UTC)


def _artifact_from_record(record: ArtifactRecord) -> Artifact:
    return Artifact(record.job_id, JobState(record.stage), record.name, record.path, record.checksum_sha256, json.loads(record.provenance_json))


def _normalize_cache_value(value: object) -> object:
    """Canonicalize harmless serialization differences while preserving content."""
    import unicodedata

    if isinstance(value, str):
        return unicodedata.normalize("NFC", value.replace("\r\n", "\n").replace("\r", "\n")).strip()
    if isinstance(value, dict):
        return {key: _normalize_cache_value(item) for key, item in sorted(value.items())}
    if isinstance(value, (list, tuple)):
        return [_normalize_cache_value(item) for item in value]
    return value


class GenerationCacheRepository:
    """Durable content cache with expiring, token-bound single-writer reservations."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    @staticmethod
    def key_material(request: ContentRequest, provider: str, model: str, prompt_version: str) -> str:
        from tubeforge.domain.contracts import generation_request_key_payload
        value = {
            "model": model,
            "normalized_request": _normalize_cache_value(generation_request_key_payload(request)),
            "prompt_version": prompt_version,
            "provider": provider,
        }
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

    @classmethod
    def cache_key(cls, request: ContentRequest, provider: str, model: str, prompt_version: str) -> str:
        return hashlib.sha256(cls.key_material(request, provider, model, prompt_version).encode("utf-8")).hexdigest()

    def reserve_or_get(
        self, request: ContentRequest, provider: str, model: str, prompt_version: str, *, now: datetime, reservation_seconds: int
    ) -> CachedGeneration | GenerationCacheReservation | GenerationExhausted | None:
        """Return accepted data, a writer token, or None while another valid writer owns it."""
        now = _as_utc(now)
        key = self.cache_key(request, provider, model, prompt_version)
        material = self.key_material(request, provider, model, prompt_version)
        token = secrets.token_hex(32)
        expires = now + timedelta(seconds=reservation_seconds)
        try:
            with self._session_factory.begin() as session:
                session.add(GenerationCacheRecord(cache_key=key, normalized_request_json=material, provider=provider, model=model, prompt_version=prompt_version, state="reserved", reservation_token=token, reservation_expires_at=expires, package_json=None, provenance_json=None, usage_json=None, invocation_count=0, failure_json=None, created_at=now, updated_at=now, accepted_at=None))
            return GenerationCacheReservation(key, token)
        except IntegrityError:
            with self._session_factory.begin() as session:
                record = session.scalar(select(GenerationCacheRecord).where(GenerationCacheRecord.cache_key == key))
                if record is None:
                    return None
                if record.state == "accepted" and record.package_json and record.provenance_json and record.usage_json:
                    return CachedGeneration(json.loads(record.package_json), json.loads(record.provenance_json), json.loads(record.usage_json))
                if record.state == "exhausted":
                    return GenerationExhausted(key)
                expires_at = _as_utc(record.reservation_expires_at) if record.reservation_expires_at else None
                if record.state == "retryable" or (record.state == "reserved" and expires_at and expires_at <= now):
                    statement = (
                        update(GenerationCacheRecord)
                        .where(
                            GenerationCacheRecord.cache_key == key,
                            (GenerationCacheRecord.state == "retryable") | ((GenerationCacheRecord.state == "reserved") & (GenerationCacheRecord.reservation_expires_at <= now)),
                        )
                        .values(
                            state="reserved",
                            reservation_token=token,
                            reservation_expires_at=expires,
                            normalized_request_json=material,
                            updated_at=now,
                        )
                        .execution_options(synchronize_session=False)
                    )
                    result = session.execute(statement)
                    if result.rowcount == 1:
                        return GenerationCacheReservation(key, token)
                return None

    def accept(self, reservation: GenerationCacheReservation, package: dict[str, object], provenance: dict[str, object], usage: dict[str, object], *, now: datetime) -> bool:
        now = _as_utc(now)
        with self._session_factory.begin() as session:
            result = session.execute(
                update(GenerationCacheRecord)
                .where(
                    GenerationCacheRecord.cache_key == reservation.cache_key,
                    GenerationCacheRecord.state == "reserved",
                    GenerationCacheRecord.reservation_token == reservation.token,
                )
                .values(state="accepted", reservation_token=None, reservation_expires_at=None, package_json=json.dumps(package, sort_keys=True), provenance_json=json.dumps(provenance, sort_keys=True), usage_json=json.dumps(usage, sort_keys=True), accepted_at=now, updated_at=now)
                .execution_options(synchronize_session=False)
            )
            return result.rowcount == 1

    def abandon(self, reservation: GenerationCacheReservation) -> bool:
        """Release a failed generation reservation without disturbing a newer owner."""
        with self._session_factory.begin() as session:
            result = session.execute(
                delete(GenerationCacheRecord).where(
                    GenerationCacheRecord.cache_key == reservation.cache_key,
                    GenerationCacheRecord.state == "reserved",
                    GenerationCacheRecord.reservation_token == reservation.token,
                )
            )
            return result.rowcount == 1

    @staticmethod
    def _allowance_packet(material: str) -> dict:
        packet = dict(json.loads(material)["normalized_request"])
        for key in ("script_owner", "script_model", "script_routing_mode"):
            packet.pop(key, None)
        return packet

    def accepted(self, request, provider, model, prompt_version):
        key = self.cache_key(request, provider, model, prompt_version)
        with self._session_factory() as session:
            record = session.scalar(select(GenerationCacheRecord).where(GenerationCacheRecord.cache_key == key, GenerationCacheRecord.state == "accepted"))
            if record and record.package_json and record.provenance_json and record.usage_json:
                return CachedGeneration(json.loads(record.package_json), json.loads(record.provenance_json), json.loads(record.usage_json))
        return None

    def failure(self, key):
        with self._session_factory() as session:
            record = session.scalar(select(GenerationCacheRecord).where(GenerationCacheRecord.cache_key == key))
            return json.loads(record.failure_json) if record and record.failure_json else {}

    def consume_invocation(self, reservation: GenerationCacheReservation, *, maximum: int, now: datetime) -> bool:
        """Serialize the shared source-packet budget, including legacy owner/model rows.

        Counts are never moved or reset. Routing receipts consume no invocation.
        SQLite is the supported local database; BEGIN IMMEDIATE fences competing
        owners before either can consume the last remaining allowance.
        """
        with self._session_factory() as session:
            session.execute(text("BEGIN IMMEDIATE"))
            record = session.scalar(select(GenerationCacheRecord).where(GenerationCacheRecord.cache_key == reservation.cache_key, GenerationCacheRecord.state == "reserved", GenerationCacheRecord.reservation_token == reservation.token))
            if record is None:
                return False
            packet = self._allowance_packet(record.normalized_request_json)
            candidates = session.scalars(select(GenerationCacheRecord).where(GenerationCacheRecord.prompt_version == record.prompt_version, GenerationCacheRecord.provider != "script-owner-router", func.json_extract(GenerationCacheRecord.normalized_request_json, "$.normalized_request.topic") == packet.get("topic"), func.json_extract(GenerationCacheRecord.normalized_request_json, "$.normalized_request.angle") == packet.get("angle")))
            matching = [row for row in candidates if self._allowance_packet(row.normalized_request_json) == packet]
            if any(row.state == "exhausted" for row in matching) or sum(row.invocation_count for row in matching) >= maximum:
                return False
            record.invocation_count += 1
            record.updated_at = _as_utc(now)
            session.commit()
            return True

    def generation_retryable(self, cache_key: str) -> bool:
        """True while a failed attempt left the record retryable, i.e. the source packet still has an attempt to use."""
        with self._session_factory() as session:
            record = session.scalar(select(GenerationCacheRecord).where(GenerationCacheRecord.cache_key == cache_key))
            return record is not None and record.state == "retryable"

    def release_after_invocation_failure(self, reservation: GenerationCacheReservation, *, maximum: int, failure: dict[str, object], now: datetime) -> bool:
        """Preserve the count across retryable worker/job restarts; never reset it."""
        with self._session_factory.begin() as session:
            record = session.scalar(select(GenerationCacheRecord).where(GenerationCacheRecord.cache_key == reservation.cache_key, GenerationCacheRecord.state == "reserved", GenerationCacheRecord.reservation_token == reservation.token))
            if record is None:
                return False
            record.state = "exhausted" if record.invocation_count >= maximum else "retryable"
            record.reservation_token = None
            record.reservation_expires_at = None
            record.failure_json = json.dumps(failure, sort_keys=True)
            record.updated_at = _as_utc(now)
            return True


def _as_utc(value: datetime) -> datetime:
    """Treat SQLite's timezone-naive storage values as UTC, as do PostgreSQL values."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)

@dataclass(frozen=True, slots=True)
class AssetCacheReservation:
    cache_key: str
    token: str

@dataclass(frozen=True, slots=True)
class CachedAsset:
    path: str
    checksum_sha256: str
    metadata: dict[str, object]

class AssetCacheRepository:
    """Short-transaction durable cache ownership; IO occurs outside this class."""
    def __init__(self, session_factory: sessionmaker[Session]) -> None: self._session_factory = session_factory
    def reserve_or_get(self, key: str, *, now: datetime, reservation_seconds: int) -> CachedAsset | AssetCacheReservation | None:
        now=_as_utc(now); token=secrets.token_hex(32); expires=now+timedelta(seconds=reservation_seconds)
        try:
            with self._session_factory.begin() as session:
                record=session.scalar(select(AssetCacheRecord).where(AssetCacheRecord.cache_key==key))
                if record is None:
                    session.add(AssetCacheRecord(cache_key=key,state="reserved",reservation_token=token,reservation_expires_at=expires,path=None,checksum_sha256=None,metadata_json=None,failure_message=None,created_at=now,updated_at=now,accepted_at=None)); return AssetCacheReservation(key,token)
                if record.state=="accepted" and record.path and record.checksum_sha256 and record.metadata_json: return CachedAsset(record.path,record.checksum_sha256,json.loads(record.metadata_json))
                if record.reservation_expires_at is None or _as_utc(record.reservation_expires_at) <= now:
                    record.state="reserved"; record.reservation_token=token; record.reservation_expires_at=expires; record.updated_at=now; return AssetCacheReservation(key,token)
                return None
        except IntegrityError:
            # A competing insert committed; a fresh session observes its durable state.
            return self.reserve_or_get(key, now=now, reservation_seconds=reservation_seconds)
    def invalidate(self, key: str, *, now: datetime) -> None:
        """Release a corrupt accepted entry; the binary is deliberately retained."""
        with self._session_factory.begin() as session:
            session.execute(update(AssetCacheRecord).where(AssetCacheRecord.cache_key == key, AssetCacheRecord.state == "accepted").values(state="invalid", reservation_token=None, reservation_expires_at=None, failure_message="cached file failed revalidation", updated_at=_as_utc(now)))

    def abandon(self, reservation: AssetCacheReservation) -> bool:
        """Release a failed reservation without disturbing a replacement owner."""
        with self._session_factory.begin() as session:
            result = session.execute(
                delete(AssetCacheRecord).where(
                    AssetCacheRecord.cache_key == reservation.cache_key,
                    AssetCacheRecord.state == "reserved",
                    AssetCacheRecord.reservation_token == reservation.token,
                )
            )
            return result.rowcount == 1

    def accept(self, reservation: AssetCacheReservation, asset: CachedAsset, *, now: datetime) -> bool:
        with self._session_factory.begin() as session:
            result=session.execute(update(AssetCacheRecord).where(AssetCacheRecord.cache_key==reservation.cache_key,AssetCacheRecord.state=="reserved",AssetCacheRecord.reservation_token==reservation.token).values(state="accepted",path=asset.path,checksum_sha256=asset.checksum_sha256,metadata_json=json.dumps(asset.metadata,sort_keys=True),reservation_token=None,reservation_expires_at=None,updated_at=_as_utc(now),accepted_at=_as_utc(now),failure_message=None))
            return result.rowcount==1
