"""Queue a Kahani Short whose plan already exists, so the worker renders it and no one imports a finished folder by hand.

The normal path asks the writer (Claude or Codex) for the plan. When the plan was written and checked elsewhere (a researched series
episode, a plan revised by hand) this module creates the same batch short and job and saves, before the worker can claim it, the four checkpoints
the worker would otherwise create itself: the source policy, the source packet, the effective request and the plan receipt. The worker then walks
the unchanged path: script approval (the operator approves the exact script in Generations), render, QA, Day review. No writer call, no approval
given, nothing published. The receipt's provenance says the plan was supplied, not generated.

Before anything is written the plan must pass the writer's craft checks (``providers.content.kahani``), source binding, and, when a cast library has art for
its characters, the cut-out picture checks, so a wrong picture is refused here and not after a ten-minute render.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

from tubeforge.batch_plans import BatchShort
from tubeforge.db.batch_plans import BatchPlanRepository
from tubeforge.db.repositories import Artifact
from tubeforge.domain.contracts import ContentRequest, SourceReference
from tubeforge.domain.states import JobState
from tubeforge.providers.content import kahani
from tubeforge.providers.content.kahani_binding import bind_kahani_output
from tubeforge.rendering.cutout import catalog, choose
from tubeforge.rendering.cutout.qa import ERROR
from tubeforge.rendering.cutout.library import Library
from tubeforge.rendering.cutout.renderer import CutoutRenderer

PROVENANCE = {"generator": "operator_supplied_plan"}


class SuppliedPlanError(ValueError):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


def check(plan_json: dict, sources: list[dict], *, art_root: Path | None = None, voice: str | None = None):
    """(plan, request, library) or raise ``SuppliedPlanError`` listing every problem found."""
    parsed, problems = kahani.validate_output(plan_json, next_part_queued=bool(plan_json.get("part")))
    if parsed is None:
        raise SuppliedPlanError(problems)
    request = ContentRequest(topic=parsed.title[:200], angle=kahani.sentences(parsed.scenes[0].narration)[0], target_duration_seconds=round(parsed.estimated_seconds),
                             language="hi", aspect_ratio="9:16", audience="general", prompt_version="m6-content-kahani-v1", voice_id=voice or parsed.voice,
                             script_owner="claude", sources=tuple(SourceReference(source_id=s["source_id"], url=s["url"], title=s.get("title"), excerpt=s.get("excerpt"))
                                                                  for s in sources))
    try:
        parsed = bind_kahani_output(plan_json, request, verified_sources_required=True, next_part_queued=bool(plan_json.get("part")))
    except ValueError as error:
        raise SuppliedPlanError(problems + [str(error)]) from error
    if problems:
        raise SuppliedPlanError(problems)
    library = choose.library_for(parsed, art_root)
    if library is not None:
        errors = [f for f in CutoutRenderer(library).preflight(parsed) if f.level == ERROR]
        if errors:
            raise SuppliedPlanError([f"scene {f.scene}: {f.message}" if f.scene else f.message for f in errors])
    return parsed, request, library


def submit(runtime, plan_json: dict, sources: list[dict], *, short_id: str, publish_at: datetime, artifact_root: Path, plan_id: str = "kahani",
           record_prefix: str | None = None, art_root: Path | None = None, voice: str | None = None) -> dict:
    plan, request, library = check(plan_json, sources, art_root=art_root, voice=voice)
    first = kahani.sentences(plan.scenes[0].narration)[0]
    repo = BatchPlanRepository(runtime.database.session_factory)
    repo.import_shorts([BatchShort(id=short_id, title=plan.title[:100], concept=first, beats=[{"t": 0, "point": first}], publish_at=publish_at,
                                   profile="kahani", voice_id=request.voice_id)], commit=True, plan_id=plan_id)
    job_id = repo.produce([short_id], lambda short: request)[0]["job_id"]
    stage = JobState.CONTENT_GENERATING
    packet = {"schema_version": "1.0", "retrieval_mode": "operator_supplied", "sources": [s for s in sources]}
    saved = {"kahani_source_policy": {"schema_version": 1, "verified_sources_required": True},
             "source_packet": packet,
             "effective_content_request": request.model_dump(mode="json"),
             "kahani_plan": {"schema_version": 1, "verified_sources_required": True, "plan": plan.model_dump(mode="json"),
                             "provenance": dict(PROVENANCE), "usage": {}}}
    target = artifact_root / job_id
    target.mkdir(parents=True, exist_ok=True)
    for name, value in saved.items():          # policy first: the worker refuses a policy missing after source work began
        path = target / f"{name}.json"
        data = json.dumps(value, sort_keys=True).encode()
        path.write_bytes(data)
        recorded = f"{record_prefix.rstrip('/')}/{job_id}/{name}.json" if record_prefix else str(path)
        runtime.artifacts.save(Artifact(job_id, stage, name, recorded, hashlib.sha256(data).hexdigest(), dict(PROVENANCE)))
    return {"short_id": short_id, "job_id": job_id, "look": "cast-library" if library else "hyperframes", "libraries": [str(item) for item in library or []],
            "art_gaps": catalog.gaps(plan, Library(library)) if library else []}
