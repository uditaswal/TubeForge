"""Automatic per-stage timing, token, image, audio, and GCP VM cost tracker for video scripts.

Every production script (``scripts/longform_tech/make.py``, ``scripts/tech_short/make_short.py``,
``scripts/import_videos.py``) uses ``RunTracker`` automatically so telemetry is always written to:
1. ``<workdir>/telemetry.json`` (atomic overwrite after every stage; survives crashes/resumes)
2. ``tubeforge.db`` (``production_runs`` + ``production_steps``) whenever a local DB is present.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
import json
import os
from pathlib import Path
import time
from typing import Any
import uuid

# Transparent reference unit rates (USD). Marked as estimates in ``cost_basis``.
RATES = {
    "chirp3_per_1m_chars": 30.0,            # Google Cloud TTS Chirp 3 HD ($30 / 1M chars)
    "gemini_tts_in_per_1m_tokens": 0.50,    # Vertex Gemini 2.5 Flash TTS text input ($0.50 / 1M tokens)
    "gemini_tts_out_per_1m_tokens": 10.00,  # Vertex Gemini 2.5 Flash TTS audio output ($10.00 / 1M tokens)
    "image_per_unit": 0.04,                 # Generated illustration (Nano Banana / Codex image estimate)
    "gcp_n2_standard_8_per_hour": 0.388,    # GCP asia-south1 n2-standard-8 on-demand estimate
    "gcp_e2_standard_8_per_hour": 0.268,
}


def estimate_voice_cost(
    *,
    model: str,
    characters: int = 0,
    input_tokens: int = 0,
    output_tokens: int = 0,
) -> tuple[float, str]:
    m = (model or "").lower()
    if "gemini" in m:
        cost = (input_tokens / 1_000_000.0) * RATES["gemini_tts_in_per_1m_tokens"] + (
            output_tokens / 1_000_000.0
        ) * RATES["gemini_tts_out_per_1m_tokens"]
        return round(cost, 6), f"est: ${RATES['gemini_tts_in_per_1m_tokens']}/1M in + ${RATES['gemini_tts_out_per_1m_tokens']}/1M audio out"
    if "chirp" in m:
        cost = (characters / 1_000_000.0) * RATES["chirp3_per_1m_chars"]
        return round(cost, 6), f"est: ${RATES['chirp3_per_1m_chars']}/1M chars"
    return 0.0, "local/free"


def estimate_image_cost(images_count: int, provider: str = "image-generator") -> tuple[float, str]:
    if images_count <= 0:
        return 0.0, "cached/0 images"
    return round(images_count * RATES["image_per_unit"], 6), f"est: ${RATES['image_per_unit']}/img ({provider})"


def estimate_vm_cost(vm_seconds: float, machine_type: str = "n2-standard-8") -> tuple[float, str]:
    if vm_seconds <= 0:
        return 0.0, "local host ($0 cloud VM)"
    rate_hr = RATES["gcp_e2_standard_8_per_hour"] if "e2-standard-8" in machine_type else RATES["gcp_n2_standard_8_per_hour"]
    return round((vm_seconds / 3600.0) * rate_hr, 6), f"est: ${rate_hr:.3f}/hr ({machine_type})"


def detect_host() -> tuple[str, str | None]:
    explicit = os.environ.get("TUBEFORGE_TELEMETRY_HOST", "").strip()
    vm_type = os.environ.get("TUBEFORGE_GCP_MACHINE_TYPE", "").strip() or None
    if explicit:
        return explicit, vm_type
    if Path("/sys/class/dmi/id/product_name").is_file():
        try:
            prod = Path("/sys/class/dmi/id/product_name").read_text(encoding="utf-8", errors="ignore").lower()
            if "google compute engine" in prod:
                return "gcp-vm", vm_type or "n2-standard-8"
        except OSError:
            pass
    return "local", vm_type


def default_db_url(root: Path | None = None) -> str | None:
    if os.environ.get("TUBEFORGE_DATABASE_URL"):
        return os.environ["TUBEFORGE_DATABASE_URL"]
    candidates = []
    if root is not None:
        candidates.append(Path(root) / "data" / "tubeforge.db")
    candidates.append(Path.cwd() / "data" / "tubeforge.db")
    for cand in candidates:
        if cand.is_file():
            return f"sqlite:///{cand.resolve()}"
    return None


@dataclass
class StepMetric:
    stage: str
    provider: str = "local"
    model: str = ""
    status: str = "completed"
    input_tokens: int = 0
    output_tokens: int = 0
    characters: int = 0
    images_count: int = 0
    audio_seconds: float = 0.0
    vm_seconds: float = 0.0
    cache_hits: int = 0
    estimated_cost_usd: float = 0.0
    cost_basis: str = ""
    detail: dict[str, Any] = field(default_factory=dict)


class RunTracker:
    """Tracks one video production run across resumable invocations, persisting JSON + SQLite DB."""

    def __init__(
        self,
        workdir: Path,
        *,
        slug: str,
        title: str,
        pipeline: str,
        db_url: str | None = None,
        root: Path | None = None,
        meta: dict[str, Any] | None = None,
    ) -> None:
        self.workdir = Path(workdir).resolve()
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.json_path = self.workdir / "telemetry.json"
        self.db_url = db_url if db_url is not None else default_db_url(root)
        host, vm_type = detect_host()

        existing = self._load_existing()
        if existing and existing.get("slug") == slug and existing.get("pipeline") == pipeline:
            self.data = existing
            if title:
                self.data["title"] = title
            self.data["status"] = "running"
            if meta:
                self.data.setdefault("meta", {}).update(meta)
        else:
            self.data = {
                "id": uuid.uuid4().hex,
                "slug": slug,
                "title": title,
                "pipeline": pipeline,
                "host": host,
                "vm_machine_type": vm_type,
                "job_id": None,
                "status": "running",
                "started_at": datetime.now(UTC).isoformat(),
                "finished_at": None,
                "meta": dict(meta or {}),
                "steps": [],
            }
        self._flush()

    def _load_existing(self) -> dict[str, Any] | None:
        if not self.json_path.is_file():
            return None
        try:
            raw = json.loads(self.json_path.read_text(encoding="utf-8"))
            return raw if isinstance(raw, dict) and raw.get("id") else None
        except (OSError, ValueError):
            return None

    @contextmanager
    def step(self, stage: str, *, provider: str = "local", model: str = ""):
        metric = StepMetric(stage=stage, provider=provider, model=model)
        started_dt = datetime.now(UTC)
        t0 = time.monotonic()
        try:
            yield metric
        except Exception as exc:
            metric.status = "failed"
            metric.detail["error"] = f"{type(exc).__name__}: {str(exc)[:240]}"
            raise
        finally:
            elapsed = round(time.monotonic() - t0, 3)
            finished_dt = datetime.now(UTC)
            if self.data.get("host") == "gcp-vm" and metric.vm_seconds <= 0:
                metric.vm_seconds = elapsed
                vm_cost, vm_basis = estimate_vm_cost(elapsed, self.data.get("vm_machine_type") or "n2-standard-8")
                if metric.estimated_cost_usd <= 0:
                    metric.estimated_cost_usd = vm_cost
                    metric.cost_basis = vm_basis
                else:
                    metric.estimated_cost_usd = round(metric.estimated_cost_usd + vm_cost, 6)
                    metric.cost_basis = f"{metric.cost_basis} + {vm_basis}".strip(" +")
            entry = {
                "stage": metric.stage,
                "status": metric.status,
                "provider": metric.provider,
                "model": metric.model,
                "started_at": started_dt.isoformat(),
                "finished_at": finished_dt.isoformat(),
                "duration_s": elapsed,
                "input_tokens": int(metric.input_tokens),
                "output_tokens": int(metric.output_tokens),
                "characters": int(metric.characters),
                "images_count": int(metric.images_count),
                "audio_seconds": round(float(metric.audio_seconds), 2),
                "vm_seconds": round(float(metric.vm_seconds), 2),
                "cache_hits": int(metric.cache_hits),
                "estimated_cost_usd": round(float(metric.estimated_cost_usd), 6),
                "cost_basis": metric.cost_basis,
                "detail": metric.detail,
            }
            # Replace prior record for the same stage on resume/re-run so totals stay accurate
            self.data["steps"] = [s for s in self.data.get("steps", []) if s.get("stage") != stage]
            self.data["steps"].append(entry)
            self._recompute_totals()
            self._flush()

    def record_external_step(
        self,
        stage: str,
        *,
        provider: str,
        model: str = "",
        duration_s: float = 0.0,
        images_count: int = 0,
        input_tokens: int = 0,
        output_tokens: int = 0,
        characters: int = 0,
        vm_seconds: float = 0.0,
        estimated_cost_usd: float = 0.0,
        cost_basis: str = "",
        detail: dict[str, Any] | None = None,
    ) -> None:
        now = datetime.now(UTC).isoformat()
        self.data["steps"] = [s for s in self.data.get("steps", []) if s.get("stage") != stage]
        self.data["steps"].append({
            "stage": stage,
            "status": "completed",
            "provider": provider,
            "model": model,
            "started_at": now,
            "finished_at": now,
            "duration_s": round(float(duration_s), 3),
            "input_tokens": int(input_tokens),
            "output_tokens": int(output_tokens),
            "characters": int(characters),
            "images_count": int(images_count),
            "audio_seconds": 0.0,
            "vm_seconds": round(float(vm_seconds), 2),
            "cache_hits": 0,
            "estimated_cost_usd": round(float(estimated_cost_usd), 6),
            "cost_basis": cost_basis,
            "detail": dict(detail or {}),
        })
        self._recompute_totals()
        self._flush()

    def finish(self, status: str = "completed") -> None:
        self.data["status"] = status
        self.data["finished_at"] = datetime.now(UTC).isoformat()
        self._recompute_totals()
        self._flush()

    def _recompute_totals(self) -> None:
        steps = self.data.get("steps", [])
        self.data["total_duration_s"] = round(sum(float(s.get("duration_s", 0.0) or 0.0) for s in steps), 2)
        self.data["total_cost_usd"] = round(sum(float(s.get("estimated_cost_usd", 0.0) or 0.0) for s in steps), 6)
        self.data["total_input_tokens"] = sum(int(s.get("input_tokens", 0) or 0) for s in steps)
        self.data["total_output_tokens"] = sum(int(s.get("output_tokens", 0) or 0) for s in steps)
        self.data["total_characters"] = sum(int(s.get("characters", 0) or 0) for s in steps)
        self.data["total_images"] = sum(int(s.get("images_count", 0) or 0) for s in steps)
        self.data["total_audio_seconds"] = round(max((float(s.get("audio_seconds", 0.0) or 0.0) for s in steps), default=0.0), 2)
        self.data["total_vm_seconds"] = round(sum(float(s.get("vm_seconds", 0.0) or 0.0) for s in steps), 2)

    def _flush(self) -> None:
        tmp = self.json_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, self.json_path)
        self._sync_db()

    def _sync_db(self) -> None:
        if not self.db_url:
            return
        try:
            from tubeforge.core.config import DatabaseConfig
            from tubeforge.db.session import create_database
            from tubeforge.db.telemetry import TelemetryRepository

            db = create_database(DatabaseConfig(url=self.db_url))
            try:
                TelemetryRepository(db.session_factory).upsert_run(self.data)
            finally:
                db.dispose()
        except Exception:
            # Never fail a video render if optional DB telemetry sync is unavailable (e.g., isolated VM)
            return
