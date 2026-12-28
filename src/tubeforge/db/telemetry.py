"""Database repository for production run & per-step timing/token/cost telemetry."""
from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
import json
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import OperationalError

from tubeforge.db.models import ProductionRunRecord, ProductionStepRecord


def _parse_dt(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    return dt.astimezone(UTC) if dt.tzinfo else dt.replace(tzinfo=UTC)


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return (dt if dt.tzinfo else dt.replace(tzinfo=UTC)).isoformat()


FREE_LOCAL_STAGES = frozenset({"align", "audio", "bundle", "check", "describe", "frames", "mux", "thumbs"})

def _topic(request_json: str | None) -> str | None:
    try:
        return json.loads(request_json or "{}").get("topic")
    except (ValueError, AttributeError):
        return None


def _saved_costs(path: str) -> list[float]:
    """Every ``total_cost_usd`` written in one saved job file; an unreadable file has no recorded cost."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    found: list[float] = []

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            cost = value.get("total_cost_usd")
            if isinstance(cost, (int, float)):
                found.append(float(cost))
                return
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(data)
    return found


class TelemetryRepository:
    """Persist and query per-video production runs and per-stage cost/duration metrics."""

    def __init__(self, session_factory) -> None:
        self._session_factory = session_factory

    def upsert_run(self, payload: dict[str, Any]) -> str:
        """Idempotently upsert one run and replace its step rows from a telemetry dict."""
        run_id = str(payload["id"])
        steps = list(payload.get("steps") or [])
        total_duration = round(sum(float(s.get("duration_s", 0.0) or 0.0) for s in steps), 3)
        if float(payload.get("total_duration_s", 0.0) or 0.0) > total_duration:
            total_duration = round(float(payload["total_duration_s"]), 3)
        total_cost = round(sum(float(s.get("estimated_cost_usd", 0.0) or 0.0) for s in steps), 6)
        total_in = sum(int(s.get("input_tokens", 0) or 0) for s in steps)
        total_out = sum(int(s.get("output_tokens", 0) or 0) for s in steps)
        total_chars = sum(int(s.get("characters", 0) or 0) for s in steps)
        total_imgs = sum(int(s.get("images_count", 0) or 0) for s in steps)
        total_audio = round(max((float(s.get("audio_seconds", 0.0) or 0.0) for s in steps), default=0.0), 2)
        total_vm = round(sum(float(s.get("vm_seconds", 0.0) or 0.0) for s in steps), 2)

        with self._session_factory() as session:
            row = session.get(ProductionRunRecord, run_id)
            if row is None:
                row = ProductionRunRecord(
                    id=run_id,
                    slug=str(payload.get("slug") or "unknown"),
                    title=str(payload.get("title") or payload.get("slug") or ""),
                    pipeline=str(payload.get("pipeline") or "longform-tech"),
                    host=str(payload.get("host") or "local"),
                    vm_machine_type=payload.get("vm_machine_type") or None,
                    job_id=payload.get("job_id") or None,
                    status=str(payload.get("status") or "running"),
                    started_at=_parse_dt(payload.get("started_at")) or datetime.now(UTC),
                    finished_at=_parse_dt(payload.get("finished_at")),
                    total_duration_s=total_duration,
                    total_cost_usd=total_cost,
                    total_input_tokens=total_in,
                    total_output_tokens=total_out,
                    total_characters=total_chars,
                    total_images=total_imgs,
                    total_audio_seconds=total_audio,
                    total_vm_seconds=total_vm,
                    meta_json=json.dumps(payload.get("meta") or {}, ensure_ascii=False),
                )
                session.add(row)
            else:
                row.slug = str(payload.get("slug") or row.slug)
                row.title = str(payload.get("title") or row.title)
                row.pipeline = str(payload.get("pipeline") or row.pipeline)
                row.host = str(payload.get("host") or row.host)
                if payload.get("vm_machine_type"):
                    row.vm_machine_type = str(payload["vm_machine_type"])
                if payload.get("job_id"):
                    row.job_id = str(payload["job_id"])
                row.status = str(payload.get("status") or row.status)
                if payload.get("finished_at"):
                    row.finished_at = _parse_dt(payload["finished_at"])
                row.total_duration_s = total_duration
                row.total_cost_usd = total_cost
                row.total_input_tokens = total_in
                row.total_output_tokens = total_out
                row.total_characters = total_chars
                row.total_images = total_imgs
                row.total_audio_seconds = total_audio
                row.total_vm_seconds = total_vm
                if payload.get("meta"):
                    row.meta_json = json.dumps(payload["meta"], ensure_ascii=False)

            session.execute(delete(ProductionStepRecord).where(ProductionStepRecord.run_id == run_id))
            for step in steps:
                session.add(
                    ProductionStepRecord(
                        run_id=run_id,
                        stage=str(step.get("stage") or "unknown"),
                        status=str(step.get("status") or "completed"),
                        provider=str(step.get("provider") or "local"),
                        model=str(step.get("model") or ""),
                        started_at=_parse_dt(step.get("started_at")) or datetime.now(UTC),
                        finished_at=_parse_dt(step.get("finished_at")),
                        duration_s=round(float(step.get("duration_s", 0.0) or 0.0), 3),
                        input_tokens=int(step.get("input_tokens", 0) or 0),
                        output_tokens=int(step.get("output_tokens", 0) or 0),
                        characters=int(step.get("characters", 0) or 0),
                        images_count=int(step.get("images_count", 0) or 0),
                        audio_seconds=round(float(step.get("audio_seconds", 0.0) or 0.0), 2),
                        vm_seconds=round(float(step.get("vm_seconds", 0.0) or 0.0), 2),
                        cache_hits=int(step.get("cache_hits", 0) or 0),
                        estimated_cost_usd=round(float(step.get("estimated_cost_usd", 0.0) or 0.0), 6),
                        cost_basis=str(step.get("cost_basis") or ""),
                        detail_json=json.dumps(step.get("detail") or {}, ensure_ascii=False),
                    )
                )
            session.commit()
        return run_id

    def link_job(self, run_id: str, job_id: str) -> bool:
        with self._session_factory() as session:
            row = session.get(ProductionRunRecord, run_id)
            if row is None:
                return False
            row.job_id = job_id
            session.commit()
            return True

    def list_runs(
        self,
        *,
        pipeline: str = "",
        host: str = "",
        slug: str = "",
        limit: int | None = 100,
        start: date | None = None,
        end: date | None = None,
    ) -> list[dict[str, Any]]:
        try:
            with self._session_factory() as session:
                stamp = func.coalesce(ProductionRunRecord.finished_at, ProductionRunRecord.started_at)
                stmt = select(ProductionRunRecord).order_by(stamp.desc(), ProductionRunRecord.id.desc())
                if start:
                    stmt = stmt.where(stamp >= datetime.combine(start, time.min, UTC))
                if end:
                    stmt = stmt.where(stamp < datetime.combine(end + timedelta(days=1), time.min, UTC))
                if limit is not None:
                    stmt = stmt.limit(max(1, min(limit, 500)))
                if pipeline:
                    stmt = stmt.where(ProductionRunRecord.pipeline == pipeline)
                if host:
                    stmt = stmt.where(ProductionRunRecord.host == host)
                if slug:
                    stmt = stmt.where(ProductionRunRecord.slug.ilike(f"%{slug}%"))
                runs = session.scalars(stmt).all()
                run_ids = [r.id for r in runs]
                steps_by_run: dict[str, list[dict[str, Any]]] = {rid: [] for rid in run_ids}
                if run_ids:
                    step_stmt = (
                        select(ProductionStepRecord)
                        .where(ProductionStepRecord.run_id.in_(run_ids))
                        .order_by(ProductionStepRecord.started_at.asc(), ProductionStepRecord.id.asc())
                    )
                    for st in session.scalars(step_stmt).all():
                        steps_by_run[st.run_id].append(self._serialize_step(st))
                return [self._serialize_run(r, steps_by_run.get(r.id, [])) for r in runs]
        except OperationalError:
            return []

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        try:
            with self._session_factory() as session:
                row = session.get(ProductionRunRecord, run_id)
                if row is None:
                    return None
                steps = session.scalars(
                    select(ProductionStepRecord)
                    .where(ProductionStepRecord.run_id == run_id)
                    .order_by(ProductionStepRecord.started_at.asc(), ProductionStepRecord.id.asc())
                ).all()
                return self._serialize_run(row, [self._serialize_step(s) for s in steps])
        except OperationalError:
            return None

    def library_videos(self, *, start: date | None = None, end: date | None = None) -> dict[str, Any]:
        """Finished videos saved in Generations, tracked or not, dated by when the final file was first saved (UTC).

        Cost is only what was recorded: the production run when there is one, else the writer cost saved in the
        job's own files. Anything else stays ``None``; nothing is estimated here.
        """
        with self._session_factory() as session:
            finals = session.execute(text(
                "SELECT job_id, min(created_at) FROM artifacts WHERE name = 'final' AND lower(path) LIKE '%.mp4' "
                "GROUP BY job_id")).all()
            picked = [(job, str(created)[:10]) for job, created in finals
                      if (start is None or str(created)[:10] >= start.isoformat())
                      and (end is None or str(created)[:10] <= end.isoformat())]
            wanted = {job for job, _ in picked}
            titles = {job: _topic(raw) for job, raw in session.execute(text("SELECT id, request_json FROM pipeline_jobs"))
                      if job in wanted}
            runs: dict[str, list] = {}
            for job, cost in session.execute(text("SELECT job_id, total_cost_usd FROM production_runs")):
                if job in wanted:
                    runs.setdefault(job, []).append(cost)
            files: dict[str, set[str]] = {}
            for job, path in session.execute(text(
                    "SELECT job_id, path FROM artifacts WHERE name IN "
                    "('content_generation_evidence', 'source_research', 'kahani_plan')")):
                if job in wanted:
                    files.setdefault(job, set()).add(path)
        videos, days = [], {}
        for job, day in sorted(picked, key=lambda item: item[1], reverse=True):
            days[day] = days.get(day, 0) + 1
            cost, basis = None, None
            if job in runs and all(value is not None for value in runs[job]):
                cost, basis = sum(runs[job]), "production run"
            else:
                found = [value for path in files.get(job, ()) for value in _saved_costs(path)]
                if found:
                    cost, basis = sum(found), "writer calls only"
            videos.append({"job_id": job, "date": day, "title": titles.get(job) or job[:8],
                           "cost_usd": None if cost is None else round(cost, 4), "basis": basis})
        known = [v["cost_usd"] for v in videos if v["cost_usd"] is not None]
        return {"total": len(videos), "daily": [{"date": k, "count": v} for k, v in sorted(days.items())],
                "videos": videos, "costed": len(known), "recorded_cost_usd": round(sum(known), 4) if known else None}

    def summary(self, *, start: date | None = None, end: date | None = None,
                pipeline: str = "", host: str = "", slug: str = "") -> dict[str, Any]:
        runs = self.list_runs(limit=None, start=start, end=end, pipeline=pipeline, host=host, slug=slug)
        completed = [r for r in runs if r["status"] == "completed" and r["finished_at"]]
        days: dict[str, int] = {}
        for run in completed:
            day = _parse_dt(run["finished_at"]).astimezone(UTC).date().isoformat()
            days[day] = days.get(day, 0) + 1
        if start and end:
            day = start
            while day <= end:
                days.setdefault(day.isoformat(), 0)
                day += timedelta(days=1)
        known_cost = sum(r["known_cost_usd"] for r in runs)
        unknown_runs = sum(not r["cost_complete"] for r in runs)
        by_stage: dict[str, dict[str, Any]] = {}
        by_provider: dict[str, dict[str, Any]] = {}
        for run in runs:
            for s in run["steps"]:
                st = by_stage.setdefault(s["stage"], {"stage": s["stage"], "count": 0, "duration_s": 0.0, "cost_usd": 0.0})
                st["cost_incomplete"] = st.get("cost_incomplete", False) or s["estimated_cost_usd"] is None
                st["count"] += 1
                st["duration_s"] = round(st["duration_s"] + s["duration_s"], 2)
                st["cost_usd"] = round(st["cost_usd"] + (s["estimated_cost_usd"] or 0), 6)

                prov_key = f"{s['provider']}:{s['model']}" if s["model"] else s["provider"]
                pr = by_provider.setdefault(
                    prov_key,
                    {"provider": s["provider"], "model": s["model"], "calls": 0, "cost_usd": 0.0,
                     "input_tokens": 0, "output_tokens": 0, "characters": 0, "images": 0, "vm_seconds": 0.0},
                )
                pr["cost_incomplete"] = pr.get("cost_incomplete", False) or s["estimated_cost_usd"] is None
                pr["calls"] += 1
                pr["cost_usd"] = round(pr["cost_usd"] + (s["estimated_cost_usd"] or 0), 6)
                pr["input_tokens"] += s["input_tokens"]
                pr["output_tokens"] += s["output_tokens"]
                pr["characters"] += s["characters"]
                pr["images"] += s["images_count"]
                pr["vm_seconds"] = round(pr["vm_seconds"] + s["vm_seconds"], 2)

        return {
            "total_runs": len(runs),
            "completed_runs": len(completed),
            "daily_videos": [{"date": day, "count": count} for day, count in sorted(days.items())],
            "total_cost_usd": round(known_cost, 4) if runs and not unknown_runs else None,
            "known_cost_usd": round(known_cost, 4) if any(r["cost_recorded"] for r in runs) else None,
            "unknown_cost_runs": unknown_runs,
            "cost_per_video_usd": (round(sum(r["known_cost_usd"] for r in completed) / len(completed), 4)
                                   if completed and all(r["cost_complete"] for r in completed) else None),
            "time_per_video_s": (round(sum(r["total_duration_s"] for r in completed) / len(completed), 1)
                                 if completed else None),
            "total_duration_s": round(sum(r["total_duration_s"] for r in runs), 1),
            "total_input_tokens": sum(r["total_input_tokens"] for r in runs),
            "total_output_tokens": sum(r["total_output_tokens"] for r in runs),
            "total_characters": sum(r["total_characters"] for r in runs),
            "total_images": sum(r["total_images"] for r in runs),
            "total_audio_seconds": round(sum(r["total_audio_seconds"] for r in runs), 1),
            "total_vm_seconds": round(sum(r["total_vm_seconds"] for r in runs), 1),
            "by_stage": sorted(by_stage.values(), key=lambda x: -x["duration_s"]),
            "by_provider": sorted(by_provider.values(), key=lambda x: -x["cost_usd"]),
        }

    @staticmethod
    def _serialize_step(s: ProductionStepRecord) -> dict[str, Any]:
        return {
            "id": s.id,
            "stage": s.stage,
            "status": s.status,
            "provider": s.provider,
            "model": s.model,
            "started_at": _iso(s.started_at),
            "finished_at": _iso(s.finished_at),
            "duration_s": round(float(s.duration_s or 0.0), 3),
            "input_tokens": int(s.input_tokens or 0),
            "output_tokens": int(s.output_tokens or 0),
            "characters": int(s.characters or 0),
            "images_count": int(s.images_count or 0),
            "audio_seconds": round(float(s.audio_seconds or 0.0), 2),
            "vm_seconds": round(float(s.vm_seconds or 0.0), 2),
            "cache_hits": int(s.cache_hits or 0),
            "estimated_cost_usd": (round(float(s.estimated_cost_usd or 0.0), 6)
                                   if s.cost_basis or s.estimated_cost_usd or (s.provider == "local" and s.stage in FREE_LOCAL_STAGES) else None),
            "cost_basis": s.cost_basis or "",
            "detail": json.loads(s.detail_json or "{}"),
        }

    @staticmethod
    def _serialize_run(r: ProductionRunRecord, steps: list[dict[str, Any]]) -> dict[str, Any]:
        known = [s["estimated_cost_usd"] for s in steps if s["estimated_cost_usd"] is not None]
        complete = bool(steps) and len(known) == len(steps)
        return {
            "id": r.id,
            "slug": r.slug,
            "title": r.title,
            "pipeline": r.pipeline,
            "host": r.host,
            "vm_machine_type": r.vm_machine_type,
            "job_id": r.job_id,
            "status": r.status,
            "started_at": _iso(r.started_at),
            "finished_at": _iso(r.finished_at),
            "total_duration_s": round(float(r.total_duration_s or 0.0), 2),
            "total_cost_usd": round(sum(known), 6) if complete else None,
            "known_cost_usd": round(sum(known), 6),
            "cost_recorded": bool(known),
            "cost_complete": complete,
            "total_input_tokens": int(r.total_input_tokens or 0),
            "total_output_tokens": int(r.total_output_tokens or 0),
            "total_characters": int(r.total_characters or 0),
            "total_images": int(r.total_images or 0),
            "total_audio_seconds": round(float(r.total_audio_seconds or 0.0), 2),
            "total_vm_seconds": round(float(r.total_vm_seconds or 0.0), 2),
            "meta": json.loads(r.meta_json or "{}"),
            "steps": steps,
        }


def sync_telemetry_file_to_db(telemetry_path: Path, session_factory, *, job_id: str | None = None) -> str | None:
    """Import or update a ``telemetry.json`` file into the DB, optionally linking ``job_id``."""
    if not telemetry_path.is_file():
        return None
    try:
        payload = json.loads(telemetry_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(payload, dict) or not payload.get("id"):
        return None
    if job_id:
        payload["job_id"] = job_id
    repo = TelemetryRepository(session_factory)
    try:
        return repo.upsert_run(payload)
    except OperationalError:
        return None
