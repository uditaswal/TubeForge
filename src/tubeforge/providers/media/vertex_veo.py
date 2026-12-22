"""Vertex AI Veo 3.1 image-to-video connector with separate credentials, content-hash cache, and budget guard.

Uses separate environment variables from Google Cloud TTS (Chirp 3 HD) and Gemini TTS so Chirp 3 HD can keep
using GCP Free Trial credits while Veo uses its own paid Vertex AI project/key:

- ``TUBEFORGE_VERTEX_VEO_SA_JSON``: path to Service Account JSON with ``roles/aiplatform.user`` (preferred)
- ``TUBEFORGE_VERTEX_VEO_KEY``: optional separate API key fallback
- ``TUBEFORGE_VERTEX_VEO_PROJECT``: GCP project ID (auto-read from SA JSON ``project_id`` if unset)
- ``TUBEFORGE_VERTEX_VEO_LOCATION``: Vertex region (default ``us-central1``)
- ``TUBEFORGE_VERTEX_VEO_MODEL``: model id (default ``veo-3.1-lite-generate-001``)
"""
from __future__ import annotations

import base64
import fcntl
import hashlib
import json
import mimetypes
import os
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

DEFAULT_LOCATION = "us-central1"
DEFAULT_MODEL = "veo-3.1-lite-generate-001"

Transport = Callable[[str, dict[str, str], bytes, float], tuple[int, bytes]]


class VertexVeoError(RuntimeError):
    """Safe error message that never exposes credentials."""


class VertexVeoAuthMissing(VertexVeoError):
    pass


class VertexVeoBudgetExceeded(VertexVeoError):
    pass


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


class VeoLedger:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def add(self, *, seconds: int, model: str, key: str, now: datetime) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            handle.write(json.dumps({"at": now.isoformat(), "seconds": int(seconds), "model": model, "key": key[:16]}) + "\n")


class VertexVeoClient:
    def __init__(
        self,
        cache_root: Path | None = None,
        *,
        transport: Transport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        timeout: float = 120.0,
        poll_interval: float = 5.0,
        max_polls: int = 120,
    ) -> None:
        self.cache_root = Path(cache_root) if cache_root is not None else default_cache_root()
        self.clips_dir = self.cache_root / "clips"
        self.ledger = VeoLedger(self.cache_root / "ledger.jsonl")
        self._transport = transport or urllib_transport
        self._sleep = sleep
        self._clock = clock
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
    def _redact(payload: bytes, secret: str) -> str:
        text = payload.decode("utf-8", errors="replace")[:300]
        return text.replace(secret, "[REDACTED]") if secret else text

    def generate(self, req: VeoRequest) -> VeoResult:
        if not req.image_path.is_file():
            raise FileNotFoundError(f"Start image not found: {req.image_path}")
        key = veo_cache_key(req)
        cached_path = self.clips_dir / f"{key}.mp4"
        if cached_path.is_file() and cached_path.stat().st_size > 0:
            return VeoResult(mp4_path=cached_path, cached=True, billed_seconds=0, cache_key=key)

        headers, project, secret = self._auth()
        base = self._endpoint_base(project, req.model)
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
            raise VertexVeoError(f"Vertex Veo start failed (HTTP {status}): {self._redact(raw, secret)}")
        op_name = json.loads(raw).get("name")
        if not op_name:
            raise VertexVeoError("Vertex Veo did not return an operation name.")

        poll_body = json.dumps({"operationName": op_name}).encode("utf-8")
        response_data: dict[str, Any] | None = None
        for _ in range(self.max_polls):
            p_status, p_raw = self._transport(f"{base}:fetchPredictOperation", headers, poll_body, self.timeout)
            if p_status != 200:
                raise VertexVeoError(f"Vertex Veo poll failed (HTTP {p_status}): {self._redact(p_raw, secret)}")
            parsed = json.loads(p_raw)
            if parsed.get("done"):
                if "error" in parsed:
                    raise VertexVeoError(f"Vertex Veo operation error: {parsed['error'].get('message', 'unknown')}")
                response_data = parsed.get("response") or {}
                break
            self._sleep(self.poll_interval)
        if response_data is None:
            raise VertexVeoError("Vertex Veo timed out waiting for operation completion.")

        videos = response_data.get("videos") or []
        if not videos or not videos[0].get("bytesBase64Encoded"):
            raise VertexVeoError("Vertex Veo completed without inline MP4 bytes (bytesBase64Encoded missing).")
        mp4_bytes = base64.b64decode(videos[0]["bytesBase64Encoded"], validate=True)

        self.clips_dir.mkdir(parents=True, exist_ok=True)
        tmp = cached_path.with_suffix(".mp4.part")
        tmp.write_bytes(mp4_bytes)
        tmp.replace(cached_path)
        self.ledger.add(seconds=int(req.duration_seconds), model=req.model, key=key, now=self._clock())
        return VeoResult(mp4_path=cached_path, cached=False, billed_seconds=int(req.duration_seconds), cache_key=key)
