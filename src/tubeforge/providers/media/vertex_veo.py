"""Vertex AI Veo 3.1 image-to-video connector with separate credentials, durable budget reservation, and operation reconciliation.

Uses separate environment variables from Google Cloud TTS (Chirp 3 HD) and Gemini TTS so Chirp 3 HD can keep
using GCP Free Trial credits while Veo uses its own paid Vertex AI project/key:

- ``TUBEFORGE_VERTEX_VEO_SA_JSON``: path to Service Account JSON with ``roles/aiplatform.user`` (preferred)
- ``TUBEFORGE_VERTEX_VEO_KEY``: optional separate API key fallback
- ``TUBEFORGE_VERTEX_VEO_PROJECT``: GCP project ID (auto-read from SA JSON ``project_id`` if unset)
- ``TUBEFORGE_VERTEX_VEO_LOCATION``: Vertex region (default ``us-central1``)
- ``TUBEFORGE_VERTEX_VEO_MODEL``: model id (default ``veo-3.1-lite-generate-001``)
- ``TUBEFORGE_VEO_MAX_SECONDS``: shared durable budget cap in billed seconds (default ``320``)
"""
from __future__ import annotations

import base64
import fcntl
import hashlib
import json
import mimetypes
import os
import re
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SA_ENV = "TUBEFORGE_VERTEX_VEO_SA_JSON"
KEY_ENV = "TUBEFORGE_VERTEX_VEO_KEY"
PROJECT_ENV = "TUBEFORGE_VERTEX_VEO_PROJECT"
LOCATION_ENV = "TUBEFORGE_VERTEX_VEO_LOCATION"
MODEL_ENV = "TUBEFORGE_VERTEX_VEO_MODEL"
CAP_ENV = "TUBEFORGE_VEO_MAX_SECONDS"

DEFAULT_LOCATION = "us-central1"
DEFAULT_MODEL = "veo-3.1-lite-generate-001"
DEFAULT_MAX_SECONDS = 320

_SECRET_PATTERNS = (
    re.compile(r"Bearer\s+[A-Za-z0-9._\-+/=]+", re.IGNORECASE),
    re.compile(r"AIza[0-9A-Za-z_\-]{10,}"),
    re.compile(r"ya29\.[0-9A-Za-z._\-]+"),
)

Transport = Callable[[str, dict[str, str], bytes, float], tuple[int, bytes]]


class VertexVeoError(RuntimeError):
    """Safe error message that never exposes credentials."""


class VertexVeoAuthMissing(VertexVeoError):
    pass


class VertexVeoBudgetExceeded(VertexVeoError):
    pass


class VertexVeoUncertainSubmission(VertexVeoError):
    """Raised when a previous submission crashed/timed out before returning an operation ID."""


@dataclass(frozen=True)
class VeoRequest:
    image_path: Path
    prompt: str
    duration_seconds: int = 8
    aspect_ratio: str = "9:16"
    resolution: str = "720p"
    generate_audio: bool = False
    model: str = DEFAULT_MODEL


@dataclass(frozen=True)
class VeoResult:
    mp4_path: Path
    cached: bool
    billed_seconds: int
    cache_key: str


def default_cache_root() -> Path:
    return Path(os.environ.get("TUBEFORGE_VEO_CACHE") or "data/cache/veo")


def default_cap_seconds() -> int:
    raw = (os.environ.get(CAP_ENV) or "").strip()
    if raw:
        try:
            return max(0, int(raw))
        except ValueError:
            pass
    return DEFAULT_MAX_SECONDS


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def veo_cache_key(req: VeoRequest) -> str:
    payload = [
        file_sha256(req.image_path),
        " ".join(req.prompt.strip().split()),
        req.model,
        int(req.duration_seconds),
        req.aspect_ratio,
        req.resolution,
        bool(req.generate_audio),
    ]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False).encode("utf-8")).hexdigest()


def urllib_transport(url: str, headers: dict[str, str], body: bytes, timeout: float) -> tuple[int, bytes]:
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed Vertex AI HTTPS endpoint
            return int(response.status), response.read()
    except urllib.error.HTTPError as error:
        return int(error.code), error.read()
    except OSError as error:
        raise VertexVeoError("Could not reach Vertex AI Veo service. Check network connectivity.") from error


def _fsync_dir(dir_path: Path) -> None:
    fd = os.open(dir_path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


class VeoLedger:
    """File-locked append-only reservation ledger.

    Every generation reserves its seconds *before* submitting to Vertex AI so concurrent callers cannot exceed
    the cap and interrupted operations remain accounted for until reconciled.
    """

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def _read_locked(self, handle) -> int:
        handle.seek(0)
        total = 0
        for line in handle.read().splitlines():
            try:
                row = json.loads(line)
                total += int(row.get("seconds", 0))
            except (ValueError, TypeError):
                continue
        return total

    def total(self) -> int:
        if not self.path.is_file():
            return 0
        with self.path.open("r", encoding="utf-8") as handle:
            fcntl.flock(handle, fcntl.LOCK_SH)
            return self._read_locked(handle)

    def reserve(self, *, seconds: int, cap: int, model: str, key: str, now: datetime) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        created = not self.path.exists()
        with self.path.open("a+", encoding="utf-8") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            used = self._read_locked(handle)
            if used + int(seconds) > int(cap):
                raise VertexVeoBudgetExceeded(
                    f"Vertex Veo budget exceeded: {used}s already reserved/used + {int(seconds)}s needed > {int(cap)}s cap."
                )
            handle.seek(0, os.SEEK_END)
            handle.write(json.dumps({"at": now.isoformat(), "event": "reserve", "seconds": int(seconds), "model": model, "key": key[:16]}) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
            if created or used == 0:
                _fsync_dir(self.path.parent)


class VertexVeoClient:
    def __init__(
        self,
        cache_root: Path | None = None,
        *,
        transport: Transport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        cap_seconds: Callable[[], int] | None = None,
        timeout: float = 120.0,
        poll_interval: float = 5.0,
        max_polls: int = 120,
    ) -> None:
        self.cache_root = Path(cache_root) if cache_root is not None else default_cache_root()
        self.clips_dir = self.cache_root / "clips"
        self.ops_dir = self.cache_root / "operations"
        self.ledger = VeoLedger(self.cache_root / "ledger.jsonl")
        self._transport = transport or urllib_transport
        self._sleep = sleep
        self._clock = clock
        self._cap = cap_seconds or default_cap_seconds
        self.timeout = timeout
        self.poll_interval = poll_interval
        self.max_polls = max_polls

    def _auth(self) -> tuple[dict[str, str], str, str]:
        """Return (headers, project_id, secret_to_redact)."""
        sa_raw = (os.environ.get(SA_ENV) or "").strip()
        project = (os.environ.get(PROJECT_ENV) or "").strip()
        if sa_raw:
            sa_path = Path(sa_raw).expanduser()
            if not sa_path.is_file():
                raise VertexVeoAuthMissing(f"{SA_ENV} points to a missing file.")
            try:
                from google.auth.transport.requests import Request as GoogleAuthRequest
                from google.oauth2 import service_account
                creds = service_account.Credentials.from_service_account_file(
                    str(sa_path), scopes=["https://www.googleapis.com/auth/cloud-platform"],
                )
                creds.refresh(GoogleAuthRequest())
                token = str(creds.token or "").strip()
                if not token:
                    raise VertexVeoError("Vertex Veo service account did not yield a bearer token.")
                project = project or str(getattr(creds, "project_id", "") or "").strip()
                if not project:
                    raise VertexVeoAuthMissing(f"Set {PROJECT_ENV} or use a Service Account JSON with project_id.")
                return {"content-type": "application/json; charset=utf-8", "authorization": f"Bearer {token}"}, project, token
            except VertexVeoError:
                raise
            except Exception as error:
                raise VertexVeoError(f"Could not authenticate Vertex Veo service account: {type(error).__name__}") from error
        api_key = (os.environ.get(KEY_ENV) or "").strip()
        if api_key and project:
            return {"content-type": "application/json; charset=utf-8", "x-goog-api-key": api_key}, project, api_key
        raise VertexVeoAuthMissing(f"Set {SA_ENV} (preferred) or {KEY_ENV} + {PROJECT_ENV} before calling Vertex Veo.")

    def _endpoint_base(self, project: str, model: str) -> str:
        location = (os.environ.get(LOCATION_ENV) or DEFAULT_LOCATION).strip()
        return f"https://{location}-aiplatform.googleapis.com/v1/projects/{project}/locations/{location}/publishers/google/models/{model}"

    @staticmethod
    def _redact(payload: bytes | str, secret: str) -> str:
        """Redact secrets across the ENTIRE message BEFORE truncating so boundary splits cannot leak partials."""
        text = payload.decode("utf-8", errors="replace") if isinstance(payload, bytes) else str(payload)
        if secret:
            text = text.replace(secret, "[REDACTED]")
        for pattern in _SECRET_PATTERNS:
            text = pattern.sub("[REDACTED]", text)
        return text[:300]

    def _op_lock_path(self, key: str) -> Path:
        return self.ops_dir / f"{key}.lock"

    def _op_path(self, key: str) -> Path:
        return self.ops_dir / f"{key}.json"

    def _save_op(self, key: str, record: dict[str, Any]) -> None:
        self.ops_dir.mkdir(parents=True, exist_ok=True)
        path = self._op_path(key)
        tmp = path.with_suffix(".json.part")
        with tmp.open("w", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, indent=1))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
        _fsync_dir(self.ops_dir)

    def _load_op(self, key: str, *, allow_corrupt: bool = False) -> dict[str, Any] | None:
        path = self._op_path(key)
        try:
            try:
                os.lstat(path)
            except FileNotFoundError:
                return None
            raw = path.read_text(encoding="utf-8")
            parsed = json.loads(raw)
            if not isinstance(parsed, dict) or not isinstance(parsed.get("status"), str):
                raise ValueError("operation record missing valid status")
            if parsed["status"] == "pending":
                op_name = parsed.get("operation_name")
                if not isinstance(op_name, str) or not op_name.strip():
                    raise ValueError("pending operation record missing operation_name")
            return parsed
        except (OSError, ValueError) as exc:
            if allow_corrupt:
                return None
            raise VertexVeoUncertainSubmission(
                f"Existing Vertex Veo operation record {path.name} is unreadable or corrupt; "
                "refusing automatic resubmission to prevent double billing. Inspect GCP Console or pass force_resubmit=True."
            ) from exc

    def generate(self, req: VeoRequest, *, force_resubmit: bool = False) -> VeoResult:
        if not req.image_path.is_file():
            raise FileNotFoundError(f"Start image not found: {req.image_path}")
        key = veo_cache_key(req)
        cached_path = self.clips_dir / f"{key}.mp4"
        if cached_path.is_file() and cached_path.stat().st_size > 0:
            return VeoResult(mp4_path=cached_path, cached=True, billed_seconds=0, cache_key=key)

        self.ops_dir.mkdir(parents=True, exist_ok=True)
        with self._op_lock_path(key).open("a+", encoding="utf-8") as lock_handle:
            fcntl.flock(lock_handle, fcntl.LOCK_EX)
            # Re-check cache after acquiring per-key lock so concurrent callers reuse the completed clip.
            if cached_path.is_file() and cached_path.stat().st_size > 0:
                return VeoResult(mp4_path=cached_path, cached=True, billed_seconds=0, cache_key=key)

            headers, project, secret = self._auth()
            base = self._endpoint_base(project, req.model)
            existing_op = self._load_op(key, allow_corrupt=force_resubmit)
            billed_now = 0

            if existing_op and existing_op.get("status") not in ("pending", "failed", "rejected") and not force_resubmit:
                raise VertexVeoUncertainSubmission(
                    f"Previous Vertex Veo submission for {key[:12]} is in state {existing_op.get('status')!r} without a valid cached clip. "
                    "Refusing automatic resubmission to prevent double billing; restore the clip, verify in GCP Console, or pass force_resubmit=True."
                )

            if existing_op and not force_resubmit and existing_op.get("status") == "pending" and existing_op.get("operation_name"):
                # Reconcile an interrupted/timed-out operation instead of submitting a duplicate billed call.
                op_name = str(existing_op["operation_name"])
            else:
                # 1. Reserve budget BEFORE submitting to Vertex AI.
                self.ledger.reserve(
                    seconds=int(req.duration_seconds),
                    cap=int(self._cap()),
                    model=req.model,
                    key=key,
                    now=self._clock(),
                )
                billed_now = int(req.duration_seconds)
                # 2. Persist 'submitting' state BEFORE network I/O so crash/timeout blocks duplicate submission.
                self._save_op(key, {
                    "status": "submitting",
                    "reserved_seconds": int(req.duration_seconds),
                    "model": req.model,
                    "started_at": self._clock().isoformat(),
                })
                mime = mimetypes.guess_type(req.image_path.name)[0] or "image/png"
                image_b64 = base64.b64encode(req.image_path.read_bytes()).decode("ascii")
                start_body = json.dumps({
                    "instances": [{
                        "prompt": req.prompt.strip(),
                        "image": {"bytesBase64Encoded": image_b64, "mimeType": mime},
                    }],
                    "parameters": {
                        "aspectRatio": req.aspect_ratio,
                        "durationSeconds": int(req.duration_seconds),
                        "resolution": req.resolution,
                        "generateAudio": bool(req.generate_audio),
                        "sampleCount": 1,
                    },
                }, ensure_ascii=False).encode("utf-8")

                status, raw = self._transport(f"{base}:predictLongRunning", headers, start_body, self.timeout)
                if status != 200:
                    err_text = self._redact(raw, secret)
                    # Definite client-side rejection (4xx) did not start a remote job; 5xx remains uncertain.
                    if 400 <= status < 500:
                        self._save_op(key, {"status": "rejected", "http_status": status, "error": err_text})
                    raise VertexVeoError(f"Vertex Veo start failed (HTTP {status}): {err_text}")
                op_name = json.loads(raw).get("name")
                if not op_name:
                    raise VertexVeoError("Vertex Veo did not return an operation name.")
                self._save_op(key, {
                    "operation_name": op_name,
                    "status": "pending",
                    "reserved_seconds": int(req.duration_seconds),
                    "model": req.model,
                    "started_at": self._clock().isoformat(),
                })

            poll_body = json.dumps({"operationName": op_name}).encode("utf-8")
            response_data: dict[str, Any] | None = None
            for _ in range(self.max_polls):
                p_status, p_raw = self._transport(f"{base}:fetchPredictOperation", headers, poll_body, self.timeout)
                if p_status != 200:
                    raise VertexVeoError(f"Vertex Veo poll failed (HTTP {p_status}): {self._redact(p_raw, secret)}")
                parsed = json.loads(p_raw)
                if parsed.get("done"):
                    if "error" in parsed:
                        err_msg = self._redact(str(parsed["error"].get("message", "unknown")), secret)
                        self._save_op(key, {"operation_name": op_name, "status": "failed", "error": err_msg})
                        raise VertexVeoError(f"Vertex Veo operation error: {err_msg}")
                    response_data = parsed.get("response") or {}
                    break
                self._sleep(self.poll_interval)
            if response_data is None:
                raise VertexVeoError("Vertex Veo timed out waiting for operation completion (operation saved for reconciliation).")

            videos = response_data.get("videos") or []
            if not videos or not videos[0].get("bytesBase64Encoded"):
                raise VertexVeoError("Vertex Veo completed without inline MP4 bytes (bytesBase64Encoded missing).")
            mp4_bytes = base64.b64decode(videos[0]["bytesBase64Encoded"], validate=True)

            self.clips_dir.mkdir(parents=True, exist_ok=True)
            tmp = cached_path.with_suffix(".mp4.part")
            with tmp.open("wb") as handle:
                handle.write(mp4_bytes)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, cached_path)
            _fsync_dir(self.clips_dir)
            self._save_op(key, {"operation_name": op_name, "status": "completed", "completed_at": self._clock().isoformat()})
            return VeoResult(mp4_path=cached_path, cached=False, billed_seconds=billed_now, cache_key=key)
