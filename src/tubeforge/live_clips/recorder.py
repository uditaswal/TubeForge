"""The recorder process (``python -m tubeforge.live_clips.recorder``): its own container, its own leases.

It owns each recording through a fenced lease, keeps ffmpeg writing segments into a bounded rolling buffer, registers
finished segments, and saves captures. Saving a capture (joining and re-encoding) takes the shared heavy-work lease,
so a Short or clip render and a capture never run together; recording is a plain stream copy and never takes it, so it
continues while any render runs.
"""
from __future__ import annotations

import logging
import os
import signal
import subprocess
import threading
import time
from concurrent.futures import Future
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable
from uuid import uuid4

from tubeforge.db.repositories import HeavyWorkLeaseRepository
from tubeforge.live_clips.assembly import AssemblyError, CaptureAssembler
from tubeforge.live_clips.limits import LiveLimits, current_limits
from tubeforge.live_clips.media import read_segment_list, record_command
from tubeforge.live_clips.sources import LiveSourceProvider, SourceError, SourceOffline, YtDlpLiveProvider, providers
from tubeforge.live_clips.store import ACTIVE, Claim, LiveStore

log = logging.getLogger("tubeforge.live_clips")
CAPTURE_TTL = 60
HEAVY_TTL = 120
BACKOFF = (2, 4, 8, 15, 30)


def _die_with_parent() -> None:
    """Linux: ffmpeg gets SIGTERM if this process dies for any reason, so a crashed recorder never leaves a second writer behind."""
    try:
        import ctypes
        ctypes.CDLL("libc.so.6", use_errno=True).prctl(1, signal.SIGTERM)  # PR_SET_PDEATHSIG
    except Exception:  # pragma: no cover - non-Linux
        pass


class RecordingSession:
    """One recording this process owns: the ffmpeg run, its segment list, and the reconnect state."""

    def __init__(self, claim: Claim, recorder: "Recorder") -> None:
        self.claim, self.rec = claim, recorder
        self.process: subprocess.Popen | None = None
        self.run, self.registered, self.attempt, self.retry_at = 0, 0, 0, 0.0
        self.list_path: Path | None = None
        self.exited_at: float | None = None
        self.lost = False
        self.offline_since: float | None = None
        self.expires_at: float | None = None
        self.refresh_at: float | None = None
        self.resolution: Future | None = None

    # -- helpers --------------------------------------------------------------------------------------------
    @property
    def store(self) -> LiveStore:
        return self.rec.store

    def fenced(self, **values: Any) -> bool:
        ok = self.store.fenced(self.claim, self.rec.id, **values)
        if not ok:
            self.lost = True
        return ok

    def stop_process(self, grace: float = 8.0) -> None:
        process = self.process
        if process is None or process.poll() is not None:
            return
        try:
            if process.stdin:
                process.stdin.write(b"q")
                process.stdin.flush()
        except OSError:
            pass
        try:
            process.wait(timeout=grace)
        except subprocess.TimeoutExpired:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

    # -- one supervision step -------------------------------------------------------------------------------
    def step(self, limits: LiveLimits) -> bool:
        """Returns False when this session is finished (stopped, failed, or the lease was lost)."""
        snap = self.store.snapshot(self.claim.recording_id)
        if snap is None or self.lost:
            self.stop_process(1)
            return False
        if not self.store.renew(self.claim, self.rec.id, limits.lease_seconds):
            log.warning("recording %s: lease lost, stopping ffmpeg", snap["id"])
            self.lost = True
            self.stop_process(1)
            return False
        self.collect(snap)
        if snap["stop_requested"]:
            self.stop_process()
            self.collect(self.store.snapshot(self.claim.recording_id) or snap, final=True)
            self.fenced(state="stopped", stopped_at=self.store.now(), lease_expires_at=self.store.now())
            return False
        if self.process is not None and self.process.poll() is None:
            if self.refresh_at and time.time() >= self.refresh_at:
                # the stream's signed link is about to stop working: finish this run cleanly and open a fresh link
                log.info("recording %s: stream link expires soon, refreshing it", snap["id"])
                self.stop_process()
                self.collect(self.store.snapshot(self.claim.recording_id) or snap, final=True)
                self.process, self.expires_at, self.refresh_at, self.retry_at, self.attempt = None, None, None, 0.0, 0
                self.fenced(state="reconnecting", error="Refreshing the stream link before it expires.")
                return True
            if snap["state"] != "recording":
                self.fenced(state="recording", error=None)
            self.offline_since = None
            self.store.prune(self.claim, self.rec.id, limits)
            return True
        if self.process is not None:  # it ended on its own: the stream dropped or finished
            return self.on_exit(snap, limits)
        return self.start(snap, limits)

    def start(self, snap: dict[str, Any], limits: LiveLimits) -> bool:
        if time.time() < self.retry_at:
            return True
        provider = self.rec.provider_for(snap["source_ref"])
        try:
            if provider is None:
                raise SourceError("no provider can open this source")
            if isinstance(provider, YtDlpLiveProvider):
                if self.resolution is None:
                    # A network extractor can outlast the recording lease. Keep supervision,
                    # stop requests and every other recording moving while it runs.
                    future = self.resolution = Future()
                    def resolve() -> None:
                        if not future.set_running_or_notify_cancel():
                            return
                        try:
                            future.set_result(provider.resolve(snap["source_ref"]))
                        except Exception as error:
                            future.set_exception(error)
                    threading.Thread(target=resolve, name="live-source-resolver", daemon=True).start()
                    return True
                if not self.resolution.done():
                    return True
                future, self.resolution = self.resolution, None
                handle = future.result()
            else:
                handle = provider.resolve(snap["source_ref"])
        except SourceOffline:
            self.offline_since = self.offline_since or time.time()
            gone = time.time() - self.offline_since
            if gone >= limits.offline_stop_seconds:     # it did not come back: the stream has ended
                self.fenced(state="stopped", error=f"The stream ended (offline for {int(gone // 60)} min).", stopped_at=self.store.now(), lease_expires_at=self.store.now())
                return False
            self.fenced(state="reconnecting", error=f"The creator is offline; waiting for the stream ({int(gone)} s so far).")
            self.retry_at = time.time() + min(BACKOFF[min(self.attempt, len(BACKOFF) - 1)], 5)
            self.attempt += 1
            return True
        except SourceError as error:
            return self.failed_attempt(snap, str(error), limits)
        # Recheck ownership after resolution before launching an external writer.
        if self.rec.stop.is_set() or not self.store.renew(self.claim, self.rec.id, limits.lease_seconds):
            self.lost = True
            return False
        current = self.store.snapshot(snap["id"])
        if current is None or current["stop_requested"]:
            return True
        directory = self.store.recording_dir(snap["id"])
        directory.mkdir(parents=True, exist_ok=True)
        self.run = len(list(directory.glob("list-*.csv"))) + 1
        base = snap["media_end"]
        gap = 0.0
        if snap["run_wall_start"] is not None and snap["next_seq"] > 0:
            gap = max(0.0, time.time() - (snap["run_wall_start"] + (snap["media_end"] - snap["run_media_base"])))
        gaps = snap["gaps"] + ([{"at": round(base, 2), "seconds": round(gap, 1)}] if gap > 1.0 else [])
        command = record_command(self.rec.ffmpeg, handle, directory, segment_seconds=snap["segment_seconds"], start_number=snap["next_seq"], run=self.run)
        self.list_path = directory / f"list-{self.run:03d}.csv"
        self.registered = 0
        try:
            self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, preexec_fn=_die_with_parent)
        except OSError as error:
            return self.failed_attempt(snap, f"ffmpeg could not start: {error}", limits)
        import json
        self.expires_at, self.offline_since = handle.expires_at, None
        # refresh a little before the link lapses: 20 s early, but never more than a quarter of its life (a short link must not make it restart nonstop)
        self.refresh_at = handle.expires_at - min(20.0, max(2.0, 0.25 * (handle.expires_at - time.time()))) if handle.expires_at else None
        self.fenced(state="recording", error=None, run_wall_start=time.time(), run_media_base=base, gaps_json=json.dumps(gaps))
        log.info("recording %s: run %d started (segment base %d, media base %.1f)", snap["id"], self.run, snap["next_seq"], base)
        return True

    def failed_attempt(self, snap: dict[str, Any], message: str, limits: LiveLimits) -> bool:
        self.attempt += 1
        if self.attempt > limits.reconnect_attempts:
            self.fenced(state="failed", error=f"Gave up after {self.attempt - 1} attempts: {message}", stopped_at=self.store.now(), lease_expires_at=self.store.now())
            return False
        self.fenced(state="reconnecting", error=f"Attempt {self.attempt} failed: {message}", reconnects=snap["reconnects"] + 1)
        self.retry_at = time.time() + BACKOFF[min(self.attempt - 1, len(BACKOFF) - 1)]
        return True

    def on_exit(self, snap: dict[str, Any], limits: LiveLimits) -> bool:
        code = self.process.returncode if self.process else None
        self.collect(self.store.snapshot(self.claim.recording_id) or snap, final=True)
        self.process = None
        log.info("recording %s: ffmpeg exited with %s after %d segment(s)", snap["id"], code, self.registered)
        fresh = self.store.snapshot(self.claim.recording_id) or snap
        if self.registered == 0:  # it never produced anything: a failed attempt, backed off and counted
            return self.failed_attempt(fresh, "The stream could not be read (ffmpeg exited without recording).", limits)
        self.attempt, self.retry_at = 0, 0.0   # it recorded, then dropped: try to reconnect right away
        self.fenced(state="reconnecting", error="The stream dropped; reconnecting.", reconnects=fresh["reconnects"] + 1)
        return True

    def collect(self, snap: dict[str, Any], final: bool = False) -> None:
        """Register every segment ffmpeg has finished writing."""
        if self.list_path is None:
            return
        rows = read_segment_list(self.list_path)
        directory = self.store.recording_dir(snap["id"])
        for index in range(self.registered, len(rows)):
            name, start, end = rows[index]
            path = directory / name
            if not path.is_file():
                continue
            seq = int(name.split("-")[1].split(".")[0])
            ok = self.store.register_segment(self.claim, self.rec.id, seq=seq, filename=name, start_offset=snap["run_media_base"] + start,
                                             duration=max(end - start, 0.0), size_bytes=path.stat().st_size)
            if not ok:
                self.lost = True
                return
            self.registered = index + 1


class Recorder:
    def __init__(self, store: LiveStore, assembler: CaptureAssembler, heavy: HeavyWorkLeaseRepository, *, ffmpeg: str = "ffmpeg",
                 tick: float = 2.0, recorder_id: str | None = None, provider_list: list[LiveSourceProvider] | None = None,
                 monitor: Any = None, analysis: Any = None) -> None:
        self.store, self.assembler, self.heavy, self.ffmpeg, self.tick = store, assembler, heavy, ffmpeg, tick
        self.id = recorder_id or f"recorder-{uuid4().hex[:12]}"
        self.started_at = datetime.now(UTC)
        self.sessions: dict[str, RecordingSession] = {}
        self.stop = threading.Event()
        self._providers = provider_list
        self.monitor, self.analysis = monitor, analysis
        self.capture_thread: threading.Thread | None = None

    def provider_for(self, ref: str) -> LiveSourceProvider | None:
        return next((p for p in (self._providers or providers()) if p.can_handle(ref)), None)

    # -- capture worker (its own thread: recording supervision never waits for it) -----------------------
    def capture_worker(self) -> None:
        owner = f"live-capture:{self.id}"
        while not self.stop.is_set():
            try:
                self.process_one_capture(owner)
            except Exception:  # noqa: BLE001 - keep the worker alive; the capture's own state records the failure
                log.exception("capture worker error")
            self.stop.wait(self.tick)

    def process_one_capture(self, owner: str) -> bool:
        if not self.store.has_claimable_capture():
            return False
        now = self.store.now()
        # The shared heavy-work lease first: a render in progress keeps the capture queued (and its segments pinned).
        from tubeforge.live_clips.limits import current_limits
        from tubeforge.live_clips.store import LiveBusy
        try:  # a locked database is retried for a bounded time; if it stays busy the capture simply stays queued for the next pass
            if not self.store.retrying(lambda: self.heavy.acquire(owner, now=now, lease_seconds=HEAVY_TTL), current_limits().db_retry_seconds):
                return False
        except LiveBusy:
            log.warning("the database stayed busy; the queued capture will be tried again on the next pass")
            return False
        try:
            capture = self.store.claim_capture(owner, CAPTURE_TTL)
            if capture is None:
                return False
            recording = self.store.snapshot(capture["recording_id"]) or {"title": "Live recording"}

            def beat() -> bool:
                return self.heavy.heartbeat(owner, now=self.store.now(), lease_seconds=HEAVY_TTL) and self.store.renew_capture(capture["id"], owner, CAPTURE_TTL)

            try:
                from tubeforge.core import runtime_settings
                captions = bool(runtime_settings.shared().value("live_clips.captions", False))
                result = self.assembler.assemble(capture, recording, beat, captions=captions)
                self.store.finish_capture(capture["id"], owner, state="job_created", upload_id=result["upload_id"], job_id=result["job_id"])
                log.info("capture %s saved: job %s", capture["id"], result["job_id"])
            except AssemblyError as error:
                self.store.finish_capture(capture["id"], owner, state="failed", error=str(error))
                log.warning("capture %s failed: %s", capture["id"], error)
            except Exception as error:  # noqa: BLE001 - retried (bounded by attempts) after a crash or a transient fault
                self.store.requeue_capture(capture["id"], owner, f"{type(error).__name__}: {error}"[:300])
                log.exception("capture %s will be retried", capture["id"])
            return True
        finally:
            self.heavy.release(owner)

    def side_worker(self, name: str, work: Callable[[], Any]) -> None:
        """Monitoring and analysis run on their own threads so that a slow platform or a busy analysis never delays the
        recorder's lease renewals or segment registration."""
        while not self.stop.is_set():
            try:
                work()
            except Exception:  # noqa: BLE001
                log.exception("%s error", name)
            self.stop.wait(self.tick)

    # -- main loop --------------------------------------------------------------------------------------------
    def tick_once(self) -> None:
        limits = current_limits()
        self.store.heartbeat(self.id, self.started_at, f"{len(self.sessions)} recording(s)")
        for claim in self.store.claim_recordings(self.id, limits.lease_seconds):
            if claim.recording_id in self.sessions:
                self.sessions[claim.recording_id].claim = claim
            else:
                self.sessions[claim.recording_id] = RecordingSession(claim, self)
                log.info("claimed recording %s (fence %d)", claim.recording_id, claim.fence)
        for recording_id in list(self.sessions):
            session = self.sessions[recording_id]
            try:
                alive = session.step(limits)
            except Exception:  # noqa: BLE001
                log.exception("recording %s: supervision error", recording_id)
                alive = True
            if not alive:
                session.stop_process(1)
                self.sessions.pop(recording_id, None)
        self.store.promote_waiting()
        self.store.retention_purge(limits)

    def run(self) -> None:
        self.capture_thread = threading.Thread(target=self.capture_worker, name="capture-worker", daemon=True)
        self.capture_thread.start()
        for name, part, call in (("monitor", self.monitor, "tick"), ("analysis", self.analysis, "tick")):
            if part is not None:
                threading.Thread(target=self.side_worker, args=(name, getattr(part, call)), name=name, daemon=True).start()
        log.info("recorder %s started", self.id)
        while not self.stop.is_set():
            try:
                self.tick_once()
            except Exception:  # noqa: BLE001 - a locked or briefly unavailable database must not end the recorder; the next tick retries
                log.exception("recorder tick failed; continuing")
            self.stop.wait(self.tick)
        self.shutdown()

    def shutdown(self) -> None:
        """Stop writing but leave active recordings active, with their leases released, so the next recorder resumes them."""
        for session in list(self.sessions.values()):
            session.stop_process(3)
            session.collect(self.store.snapshot(session.claim.recording_id) or {"id": session.claim.recording_id, "run_media_base": 0.0}, final=True)
            self.store.release(session.claim, self.id)
        self.sessions.clear()


def main() -> None:  # pragma: no cover - process entry point
    from tubeforge.core.config import load_settings
    from tubeforge.core.app_logging import configure_logging
    from tubeforge.db.repositories import JobEventRepository, JobRepository
    from tubeforge.db.session import create_database
    from tubeforge.live_clips.jobs import make_job_creator
    from tubeforge.live_clips.limits import live_root

    settings = load_settings(validate_providers=False)   # the recorder never speaks, so the text-to-speech model is not checked
    try:
        configure_logging("recorder")
    except Exception:  # noqa: BLE001
        logging.basicConfig(level=logging.INFO)
    database = create_database(settings.database)
    store = LiveStore(database.session_factory, live_root())
    create_job = make_job_creator(JobRepository(database.session_factory), JobEventRepository(database.session_factory), database.session_factory, settings)
    ffmpeg, ffprobe = str(settings.pipeline.voice.ffmpeg_executable), str(settings.pipeline.voice.ffprobe_executable)
    assembler = CaptureAssembler(store, database.session_factory, create_job, ffmpeg=ffmpeg, ffprobe=ffprobe)
    from tubeforge.live_clips.analysis import AnalysisWorker, FasterWhisperTranscriber, ToneTranscriber
    from tubeforge.live_clips.creators import CreatorStore, Monitor

    heavy = HeavyWorkLeaseRepository(database.session_factory)
    # The tone "transcriber" is a controlled stand-in for tests; it is only ever offered next to controlled fixture sources.
    transcriber = ToneTranscriber() if os.environ.get("TUBEFORGE_LIVE_FIXTURES") and os.environ.get("TUBEFORGE_LIVE_TONE_TRANSCRIBER") else FasterWhisperTranscriber()
    recorder = Recorder(store, assembler, heavy, ffmpeg=ffmpeg, tick=float(os.environ.get("TUBEFORGE_LIVE_TICK_SECONDS", "2")),
                        monitor=Monitor(CreatorStore(database.session_factory, store), store), analysis=AnalysisWorker(store, ffmpeg, heavy=heavy, transcriber=transcriber))
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: recorder.stop.set())
    recorder.run()


if __name__ == "__main__":  # pragma: no cover
    main()
