"""Register a finished kahani Short folder as a Day review item (unapproved), without the worker.

The worker job kind that would produce such a Short automatically does not exist yet (T10); this importer is the manual path:
it creates the batch topic and job, copies the files Day review reads next to each other, records the real ``qa_check.py`` result
for the exact final bytes, and leaves the job at ``final_ready``. It approves nothing and publishes nothing.

Run it against the operator's live database only when the operator says so, and with the worker idle: for a moment the new job
exists before it is moved to ``final_ready``.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from tubeforge.batch_plans import BatchShort
from tubeforge.db.batch_plans import BatchPlanRepository
from tubeforge.db.models import TopicRecord
from tubeforge.db.repositories import Artifact
from tubeforge.domain.contracts import ContentRequest, SourceReference
from tubeforge.domain.states import JobState

REQUIRED = ("final.mp4", "content_package.json", "thumbnail.jpg", "reference/mix/audio-provenance.json")
QA_SCRIPT = Path(__file__).resolve().parents[3] / ".agents" / "skills" / "om-video-quality" / "qa_check.py"


class ImportError_(ValueError):
    pass


def run_qa(folder: Path) -> tuple[int, str]:
    result = subprocess.run([sys.executable, str(QA_SCRIPT), str(folder)], capture_output=True, text=True, check=False, timeout=300)
    return result.returncode, (result.stdout + result.stderr)[-4000:]


def import_for_review(runtime, folder: Path, *, short_id: str, publish_at: datetime, artifact_root: Path, plan_id: str = "kahani",
                      qa: Callable[[Path], tuple[int, str]] = run_qa, record_prefix: str | None = None) -> dict:
    """``record_prefix``: the path prefix to store in the database when the reader sees the files elsewhere than this process does
    (the live containers see ``data/artifacts/<job>/...``; the host copy goes under ``artifact_root``)."""
    missing = [name for name in REQUIRED if not (folder / name).is_file()]
    if missing:
        raise ImportError_(f"the folder is missing {missing}")
    package = json.loads((folder / "content_package.json").read_text(encoding="utf-8"))
    plan = package["kahani_plan"]
    sources = tuple(SourceReference(source_id=s["source_id"], url=s["url"], title=s["title"], excerpt=s["excerpt"]) for s in package["request"]["sources"])
    first_sentence = plan["scenes"][0]["narration"].split("?")[0].strip() + "?"
    repo = BatchPlanRepository(runtime.database.session_factory)
    repo.import_shorts([BatchShort(id=short_id, title=plan["title"][:100], concept=first_sentence, beats=[{"t": 0, "point": first_sentence}],
                                   publish_at=publish_at)], commit=True, plan_id=plan_id)
    request = ContentRequest(topic=plan["title"][:200], angle=first_sentence, target_duration_seconds=50, language="hi", aspect_ratio="9:16",
                             audience="general", prompt_version="m6-content-kahani-v1", voice_id=plan.get("voice", "hf_beta"), script_owner="claude", sources=sources)
    job_id = repo.produce([short_id], lambda short: request)[0]["job_id"]
    runtime.jobs.update_state(job_id, JobState.FINAL_READY)
    target = artifact_root / job_id
    target.mkdir(parents=True, exist_ok=True)
    for name in REQUIRED + ("quality_report.json", "timeline.json", "captions.html"):
        source = folder / name
        if source.is_file():
            (target / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target / name)
    saved = {}
    for name, stage, filename in [("final", JobState.FINAL_RENDERING, "final.mp4"), ("content_package", JobState.CONTENT_GENERATING, "content_package.json"),
                                  ("thumbnail", JobState.FINAL_RENDERING, "thumbnail.jpg")]:
        path = target / filename
        checksum = hashlib.sha256(path.read_bytes()).hexdigest()
        recorded = f"{record_prefix.rstrip('/')}/{job_id}/{filename}" if record_prefix else str(path)
        runtime.artifacts.save(Artifact(job_id, stage, name, recorded, checksum, {}))
        saved[name] = checksum
    code, output = qa(target)
    with runtime.database.session_factory.begin() as session:
        row = session.get(TopicRecord, f"batch-{short_id}")
        options = json.loads(row.options_json)
        options["batch_qa"] = {"exit_code": code, "output": output, "artifact_checksum": saved["final"]}
        row.options_json = json.dumps(options)
    return {"short_id": short_id, "job_id": job_id, "qa_exit_code": code, "final_sha256": saved["final"], "artifact_dir": str(target)}
