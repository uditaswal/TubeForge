"""Reliable, synchronous single-job worker with lease recovery and retries."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import json
import logging
import time
from typing import Callable

from tubeforge.core.config import WorkerConfig
from tubeforge.core.app_logging import job_context, process_stats
from tubeforge.db.repositories import HeavyWorkLeaseRepository, JobRepository, PipelineJob
from tubeforge.domain.states import JobState
from tubeforge.pipeline.orchestrator import PipelineInterrupted, PipelineOrchestrator


STALE_APPROVAL_BACKOFF_SECONDS = 60  # a stale approval is re-checked this often; a fresh approval clears the wait at once
logger = logging.getLogger(__name__)


def _event(event: str, **fields: object) -> None:
    """Emit one JSON log line so Docker can consume worker lifecycle events."""
    logger.info(json.dumps({"event": event, **fields}, sort_keys=True, default=str))


class WorkerService:
    """Claim and run at most one job; all database work brackets orchestration."""

    def _retry_waits(self) -> tuple[int, int]:
        """(first wait, longest wait) in seconds: the operator's Settings values, else the config."""
        from tubeforge.core import runtime_settings
        values = runtime_settings.shared()
        return values.value("worker.retry_base_seconds", self.config.retry_base_seconds), values.value("worker.retry_max_seconds", self.config.retry_max_seconds)

    def _max_attempts(self) -> int:
        """Worker retries for temporary failures: the configured value, or the operator's from the Settings page."""
        from tubeforge.core import runtime_settings
        return runtime_settings.shared().value("worker.max_attempts", self.config.max_attempts)

    def __init__(self, worker_id: str, jobs: JobRepository, orchestrator: PipelineOrchestrator, config: WorkerConfig = WorkerConfig(), clock: Callable[[], datetime] | None = None, heavy_work: HeavyWorkLeaseRepository | None = None) -> None:
        self.worker_id, self.jobs, self.orchestrator, self.config = worker_id, jobs, orchestrator, config
        self._clock = clock or (lambda: datetime.now(UTC))
        self.heavy_work = heavy_work or HeavyWorkLeaseRepository(jobs._session_factory)
        self.focus = None  # a JobFocus when the operator can run one job alone (set by the worker entry point)

    def _focused_job(self) -> str | None:
        """The job the operator chose to run alone, or None. The focus ends by itself once that job has nothing left to run."""
        if self.focus is None:
            return None
        job_id = self.focus.job_id()
        if job_id is None:
            return None
        from tubeforge.core.job_focus import FOCUS_ENDS
        try:
            state = self.jobs.get(job_id).state
        except KeyError:
            state = None
        if state is None or state in FOCUS_ENDS:
            self.focus.clear()
            _event("job_focus_ended", job_id=job_id, state=getattr(state, "value", "deleted"))
            return None
        return job_id

    def _event_stale_approval(self, result: PipelineJob) -> None:
        """Release a job whose recorded approval no longer matches its current script or preview, and re-check later."""
        now = self._now()
        self.jobs.defer_verification(result.id, self.worker_id, now=now, next_retry_at=now + timedelta(seconds=STALE_APPROVAL_BACKOFF_SECONDS))
        _event("approval_stale", job_id=result.id, state=result.state.value, retry_in_seconds=STALE_APPROVAL_BACKOFF_SECONDS)
        self._record(result.id, "approval_stale", state=result.state.value, retry_in_seconds=STALE_APPROVAL_BACKOFF_SECONDS)

    def run_once(self, *, interrupt_after: JobState | None = None) -> PipelineJob | None:
        """Lease one eligible job then execute without a database transaction open."""
        now = self._now()
        job = self.jobs.claim_oldest_eligible(self.worker_id, now=now, lease_seconds=self.config.lease_seconds, job_kinds=self.config.job_kinds, only_job_id=self._focused_job())
        if job is None:
            return None
        _event("job_claimed", job_id=job.id, worker_id=self.worker_id, state=job.state.value)
        self._record(job.id, "job_claimed", worker_id=self.worker_id, state=job.state.value)
        guard = _ExecutionLease(self.worker_id, job.id, self.jobs, self.heavy_work, self.config, self._now)
        if not guard.acquire():
            self.jobs.release_claim(job.id, self.worker_id)
            _event("job_claim_released", job_id=job.id, worker_id=self.worker_id, reason="heavy_work_unavailable")
            self._record(job.id, "job_claim_released", reason="heavy_work_unavailable")
            return None
        started = time.perf_counter()
        try:
            from tubeforge.db.batch_plans import BatchPlanRepository
            batch = BatchPlanRepository(self.jobs._session_factory).for_job(job.id)
            if batch is not None and job.state in {JobState.FINAL_READY, JobState.FAILED_VALIDATION, JobState.FAILED_EXHAUSTED, JobState.CANCELLED}:
                self._batch_thumbnail(job, guard)
                self._batch_qa(job, guard)
                return job
            with job_context(job.id):
                result = self.orchestrator.run(
                    job.id,
                    authentication_restored=job.authentication_restored_at is not None,
                    interrupt_after=interrupt_after,
                    cancellation_requested=lambda: self.jobs.get(job.id).cancellation_requested_at is not None,
                    ownership_check=guard.check,
                )
            from tubeforge.db.batch_plans import BatchPlanRepository
            if BatchPlanRepository(self.jobs._session_factory).for_job(job.id) is not None:
                self._record(job.id, "batch_run_finished", elapsed_seconds=round(time.perf_counter() - started, 3), state=result.state.value)
            self._batch_thumbnail(result, guard)
            self._batch_qa(result, guard)
            _event("job_run_finished", job_id=job.id, state=result.state.value, duration_ms=round((time.perf_counter() - started) * 1000, 1), **process_stats())
            waiting = getattr(self.orchestrator, "stills_backoff", {}).pop(result.id, None)
            if waiting is not None and result.state is JobState.KAHANI_RENDERING:
                # Pictures not ready: release without touching the retry count, the script allowance or any failure state.
                now = self._now()
                self.jobs.defer_verification(result.id, self.worker_id, now=now, next_retry_at=now + timedelta(seconds=waiting))
                _event("stills_pending", job_id=result.id, state=result.state.value, retry_in_seconds=waiting)
                self._record(result.id, "stills_backoff", state=result.state.value, retry_in_seconds=waiting)
                return result
            if result.state is JobState.FAILED_RETRYABLE:
                return self._schedule_retry(result)
            if result.state is JobState.PUBLICATION_VERIFICATION_PENDING:
                return self.jobs.defer_verification(result.id, self.worker_id, now=self._now(), next_retry_at=self._now() + timedelta(seconds=self.orchestrator.verification_config.pending_poll_seconds))
            if result.state in {JobState.SCRIPT_APPROVAL_REQUIRED, JobState.PREVIEW_READY} and result.state is job.state:
                # Claimed because an approval exists, yet still waiting: that approval is for an older script or
                # preview. Back off instead of re-claiming in a tight loop; a fresh approval clears the back-off.
                self._event_stale_approval(result)
            elif result.state in {JobState.SCRIPT_APPROVAL_REQUIRED, JobState.PREVIEW_READY, JobState.PUBLICATION_APPROVAL_REQUIRED}:
                _event("waiting_for_approval", job_id=result.id, state=result.state.value)
                self._record(result.id, "waiting_for_approval", state=result.state.value)
            elif result.failure_message:
                _event("job_error", job_id=result.id, state=result.state.value, error=result.failure_message)
                self._record(result.id, "job_error", state=result.state.value, error=result.failure_message)
            else:
                _event("job_finished", job_id=result.id, state=result.state.value)
                self._record(result.id, "job_finished", state=result.state.value)
            return result
        except PipelineInterrupted:
            # Simulates process death: leave the lease so another worker can recover it.
            raise
        except Exception as error:
            logger.exception("job_exception", extra={"event": "job_exception", "job_id": job.id, "duration_ms": round((time.perf_counter() - started) * 1000, 1), "error_type": type(error).__name__})
            from tubeforge.db.batch_plans import BatchPlanRepository
            if BatchPlanRepository(self.jobs._session_factory).for_job(job.id) is not None and guard.check(force=True):
                latest = self.jobs.get(job.id)
                failed = self.jobs.update_state_if_claimed(job.id, self.worker_id, now=self._now(), state=JobState.FAILED_VALIDATION, resume_state=latest.state, failure_message=str(error))
                if failed is not None:
                    self._record(job.id, "job_error", state=failed.state.value, error=str(error))
                    self._batch_qa(failed, guard)
                    return failed
            raise
        finally:
            try:
                settle=getattr(self.orchestrator,"settle_clip_revision",None)
                if settle is not None and guard.check(force=True):
                    settle(job.id,self.worker_id,self._now())
            finally:
                guard.release()
            latest = self.jobs.get(job.id)
            if latest.claim_owner == self.worker_id and latest.state is not JobState.FAILED_RETRYABLE:
                self.jobs.release_claim(job.id, self.worker_id)

    def _batch_thumbnail(self, job, guard):
        if job.state is JobState.FINAL_READY:
            from tubeforge.workers.batch_thumbnail import ensure_thumbnail
            ensure_thumbnail(self.jobs._session_factory, job.id, getattr(self.orchestrator, 'artifact_root', None), self.worker_id, guard)

    def _batch_qa(self, job, guard):
        from tubeforge.db.batch_plans import BatchPlanRepository
        repository = BatchPlanRepository(self.jobs._session_factory)
        if repository.for_job(job.id) is None:
            return
        if job.state not in {JobState.FINAL_READY, JobState.FAILED_VALIDATION,
                             JobState.FAILED_EXHAUSTED, JobState.FAILED_RETRYABLE, JobState.CANCELLED}:
            return
        import subprocess
        import sys
        from pathlib import Path
        from tubeforge.core.config import REPOSITORY_ROOT
        if not guard.check(force=True):
            return
        root = getattr(self.orchestrator, "artifact_root", None)
        try:
            if root is None:
                raise ValueError("artifact root unavailable")
            from tubeforge.db.batch_review import file_checksum
            qa_folder = Path(root) / job.id
            final_path = qa_folder / 'final.mp4'
            if job.request.prompt_version in {'m6-content-kahani-v1', 'm6-content-illustrated-v1'}:
                from tubeforge.db.repositories import ArtifactRepository
                final = ArtifactRepository(self.jobs._session_factory).get(job.id, JobState.FINAL_RENDERING, 'final')
                if final is None:
                    raise ValueError('Kahani final checkpoint is missing')
                final_path = Path(final.path).resolve()
                try:
                    final_path.relative_to((Path(root) / job.id / 'kahani-renders').resolve())
                except ValueError as error:
                    raise ValueError('Kahani final is outside its staging root') from error
                if not final_path.is_file() or file_checksum(str(final_path)) != final.checksum_sha256:
                    raise ValueError('Kahani final checkpoint changed before QA')
                qa_folder = final_path.parent
            before = file_checksum(str(final_path)) if final_path.is_file() else None
            with subprocess.Popen([sys.executable, str(REPOSITORY_ROOT / ".agents/skills/om-video-quality/qa_check.py"), str(qa_folder), "--json"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as process:
                deadline = time.monotonic() + 120
                while True:
                    try:
                        output, error_output = process.communicate(timeout=5)
                        break
                    except subprocess.TimeoutExpired:
                        if time.monotonic() >= deadline or not guard.check(force=True):
                            process.kill()
                            process.communicate()
                            raise ValueError("QA timed out or worker ownership lost")
                qa = {"exit_code": process.returncode, "output": output[-64000:], "error": error_output[-2000:]}
                after = file_checksum(str(final_path)) if final_path.is_file() else None
                if before != after:
                    qa = {"exit_code": None, "output": "", "error": "final artifact changed during QA"}
                qa['artifact_checksum'] = after if before == after else None
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            qa = {"exit_code": None, "error": str(error), "output": ""}
        if not guard.check(force=True):
            return
        repository.save_qa(job.id, qa, owner=self.worker_id)
        self._record(job.id, "batch_qa_recorded", **qa)

    def _schedule_retry(self, job: PipelineJob) -> PipelineJob:
        attempt = job.attempt_count + 1
        policy_reader = getattr(self.orchestrator, "alignment_retry_policy", None)
        alignment_policy = policy_reader(job) if callable(policy_reader) else None
        immediate, cap, transient_count = alignment_policy if alignment_policy is not None else (False, self._max_attempts(), attempt)
        exhausted = attempt >= cap
        base, longest = self._retry_waits()
        delay = 0 if immediate else min(base * (2 ** (max(1, transient_count) - 1)), longest)
        next_retry=self._now()+timedelta(seconds=delay)
        revision_retry=getattr(self.orchestrator,'retry_clip_revision',None)
        if job.request.clip_revision_id and callable(revision_retry):
            result=revision_retry(job,self.worker_id,self._now(),next_retry,exhausted)
        else:
            result = self.jobs.schedule_retry(job.id, self.worker_id, now=self._now(), next_retry_at=next_retry, exhausted=exhausted)
        _event("job_retry_scheduled", job_id=job.id, attempt=attempt, delay_seconds=delay, exhausted=exhausted)
        self._record(job.id, "job_retry_scheduled", attempt=attempt, delay_seconds=delay, exhausted=exhausted)
        return result

    def _record(self, job_id: str, event_type: str, **details: object) -> None:
        events = getattr(self.orchestrator, "events", None)
        if events is not None:
            events.append(job_id, event_type, **details)

    def _now(self) -> datetime:
        value = self._clock()
        return value if value.tzinfo else value.replace(tzinfo=UTC)


class _ExecutionLease:
    """Renew the job and global leases together without per-poll database writes."""

    def __init__(self, worker_id: str, job_id: str, jobs: JobRepository, heavy_work: HeavyWorkLeaseRepository, config: WorkerConfig, clock: Callable[[], datetime]) -> None:
        self.worker_id, self.job_id, self.jobs, self.heavy_work, self.config, self.clock = worker_id, job_id, jobs, heavy_work, config, clock
        self._last_heartbeat: datetime | None = None

    def acquire(self) -> bool:
        now = self.clock()
        if self._batch_held():
            return False
        if not self.heavy_work.acquire(self.worker_id, now=now, lease_seconds=self.config.lease_seconds):
            return False
        if not self.jobs.heartbeat(self.job_id, self.worker_id, now=now, lease_seconds=self.config.lease_seconds):
            self.heavy_work.release(self.worker_id)
            return False
        self._last_heartbeat = now
        return True

    def _batch_held(self):
        from tubeforge.db.batch_plans import BatchPlanRepository
        from tubeforge.db.batch_automation import BatchAutomationRepository
        sessions = self.jobs._session_factory
        return BatchPlanRepository(sessions).for_job(self.job_id) is not None and BatchAutomationRepository(sessions).hold()

    def check(self, *, force: bool = False) -> bool:
        if self._batch_held():
            return False
        now = self.clock()
        if self._last_heartbeat is None or force or (now - self._last_heartbeat).total_seconds() >= self.config.heartbeat_seconds:
            if not self.jobs.heartbeat(self.job_id, self.worker_id, now=now, lease_seconds=self.config.lease_seconds):
                return False
            if not self.heavy_work.heartbeat(self.worker_id, now=now, lease_seconds=self.config.lease_seconds):
                return False
            self._last_heartbeat = now
            return True
        return self.jobs.owns_lease(self.job_id, self.worker_id, now=now) and self.heavy_work.owns(self.worker_id, now=now)

    def release(self) -> None:
        self.heavy_work.release(self.worker_id)
