"""Manual insert: track finished videos that were not made through a job as read-only entries in Generations.

Driven by ``scripts/import_videos.py`` and a small JSON manifest (``docs/importing-videos.md``). A video becomes a *reference-only* job in
the state ``final_ready``: it appears in Generations with its video, cover and contact sheet, and it can be watched, but it cannot be
re-rendered, approved, retried, deleted from the dashboard or published (``reference_only`` is checked by the API and the publisher).

Nothing is invented. Anything the operator did not supply is recorded as not available: ``script.json`` and ``timeline.json`` say
``manual_insert: true`` with a ``not_available`` list, the language is ``und`` (undetermined) unless given, and the audience and angle
say so. The video's own date (file modification time, or the manifest's ``created_at``) is kept as the job's creation date.
"""
from __future__ import annotations

import hashlib
import fcntl
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import delete, select

from tubeforge.db.models import ArtifactRecord, JobEventRecord, PipelineJobRecord
from tubeforge.reference.import_bundle import import_reference

NOT_AVAILABLE_ANGLE = "Manual insert: details not available"
NOT_AVAILABLE_AUDIENCE = "Manual insert (not available)"
UNDETERMINED_LANGUAGE = "und"
MARKER = {"imported_by": "scripts/import_videos.py", "manual_insert": True}


class ImportProblem(ValueError):
    """A manifest entry cannot be imported (the message says why)."""


@dataclass
class Entry:
    path: Path
    title: str
    language: str = UNDETERMINED_LANGUAGE
    description: str | None = None
    notes: str | None = None
    audience: str | None = None
    created_at: datetime | None = None
    script_file: Path | None = None
    timeline_file: Path | None = None
    cover_file: Path | None = None
    extra: dict = field(default_factory=dict)


@dataclass
class Result:
    title: str
    status: str            # imported | already tracked | would import | would skip | failed
    job_id: str | None = None
    detail: str = ""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


# ───────────────────────────── manifest ─────────────────────────────
def load_manifest(path: Path, base: Path | None = None) -> list[Entry]:
    """Read ``{"videos": [{"path": ..., "title": ...}, ...]}``; relative paths are relative to ``base`` (default: the current directory)."""
    base = Path(base or Path.cwd())
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    items = data.get("videos") if isinstance(data, dict) else data
    if not isinstance(items, list) or not items:
        raise ImportProblem('the manifest must be {"videos": [ ... ]} with at least one entry')
    resolve = lambda value: (Path(value) if Path(value).is_absolute() else base / value) if value else None
    entries, seen = [], set()
    for number, item in enumerate(items, 1):
        if not isinstance(item, dict) or not item.get("path") or not str(item.get("title", "")).strip():
            raise ImportProblem(f"entry {number}: 'path' and 'title' are required")
        unknown = set(item) - {"path", "title", "language", "description", "description_file", "notes", "audience", "created_at", "script_file", "timeline_file", "cover_file", "extra"}
        if unknown:
            raise ImportProblem(f"entry {number}: unknown field(s) {sorted(unknown)}")
        source = resolve(item["path"])
        if source in seen:
            raise ImportProblem(f"entry {number}: {item['path']} is listed twice")
        seen.add(source)
        description = item.get("description")
        if item.get("description_file"):
            description = resolve(item["description_file"]).read_text(encoding="utf-8").strip() or None
        created = datetime.fromisoformat(item["created_at"]).astimezone(UTC) if item.get("created_at") else None
        entries.append(Entry(source, str(item["title"]).strip(), item.get("language") or UNDETERMINED_LANGUAGE, description, item.get("notes"),
                             item.get("audience"), created, resolve(item.get("script_file")), resolve(item.get("timeline_file")),
                             resolve(item.get("cover_file")), item.get("extra") or {}))
    return entries


# ───────────────────────────── probing and bundle building ─────────────────────────────
def probe(video: Path, ffprobe: str = "ffprobe") -> dict:
    out = subprocess.run([ffprobe, "-v", "error", "-show_entries", "format=duration:stream=codec_type,codec_name,width,height", "-of", "json", str(video)],
                         capture_output=True, text=True)
    if out.returncode:
        raise ImportProblem(f"{video.name} is not a readable video ({out.stderr.strip()[:120]})")
    data = json.loads(out.stdout)
    streams = {s["codec_type"]: s for s in data.get("streams", []) if s.get("codec_type") in ("video", "audio")}
    if "video" not in streams:
        raise ImportProblem(f"{video.name} has no video stream")
    return {"duration_seconds": round(float(data["format"]["duration"]), 2), "width": streams["video"].get("width"), "height": streams["video"].get("height"),
            "video_codec": streams["video"].get("codec_name"), "audio_codec": (streams.get("audio") or {}).get("codec_name")}


def _run(command: list[str]) -> None:
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode:
        raise ImportProblem(f"ffmpeg failed: {result.stderr.strip()[-200:]}")


def build_bundle(entry: Entry, folder: Path, *, ffmpeg: str = "ffmpeg", ffprobe: str = "ffprobe") -> dict:
    """Make a reference bundle for a single video file in ``folder``; returns the probe of the video."""
    info = probe(entry.path, ffprobe)
    seconds = max(info["duration_seconds"], 1.0)
    final = folder / "final.mp4"
    try:
        os.link(entry.path, final)   # no second copy of a large file when both are on one disk
    except OSError:
        shutil.copyfile(entry.path, final)
    if entry.cover_file is not None:
        if not entry.cover_file.is_file():
            raise ImportProblem(f"cover_file not found: {entry.cover_file}")
        _run([ffmpeg, "-y", "-v", "error", "-i", str(entry.cover_file), "-frames:v", "1", "-q:v", "3", str(folder / "cover.jpg")])
    else:
        _run([ffmpeg, "-y", "-v", "error", "-ss", f"{min(max(seconds * 0.1, 1.0), seconds - 0.1):.2f}", "-i", str(final), "-frames:v", "1", "-q:v", "3", str(folder / "cover.jpg")])
    try:
        _run([ffmpeg, "-y", "-v", "error", "-skip_frame", "nokey", "-i", str(final), "-vf", f"fps=12/{seconds:.3f},scale='min(240,iw)':-2,tile=6x2", "-frames:v", "1",
              "-q:v", "4", str(folder / "storyboard.jpg")])
    except ImportProblem:
        pass
    if not (folder / "storyboard.jpg").is_file():   # very short or keyframe-poor videos: sample normally
        _run([ffmpeg, "-y", "-v", "error", "-i", str(final), "-vf", f"fps=12/{seconds:.3f},scale='min(240,iw)':-2,tile=6x2", "-frames:v", "1", "-q:v", "4", str(folder / "storyboard.jpg")])
    missing = ["script", "narration text", "scene plan", "sources"] if not entry.script_file else []
    script = json.loads(entry.script_file.read_text(encoding="utf-8")) if entry.script_file else {
        "manual_insert": True, "title": entry.title, "source_file": str(entry.path), "description": entry.description, "not_available": missing}
    if not isinstance(script, dict):
        raise ImportProblem("script_file must contain a JSON object")
    timeline = json.loads(entry.timeline_file.read_text(encoding="utf-8")) if entry.timeline_file else {
        "manual_insert": True, **info, "not_available": ["scene timings", "word timings"]}
    if not isinstance(timeline, dict):
        raise ImportProblem("timeline_file must contain a JSON object")
    (folder / "script.json").write_text(json.dumps(script, ensure_ascii=False, indent=1), encoding="utf-8")
    (folder / "timeline.json").write_text(json.dumps(timeline, ensure_ascii=False, indent=1), encoding="utf-8")
    (folder / "SHA256SUMS").write_text("".join(f"{sha256_file(folder / name)}  {name}\n" for name in ("final.mp4", "cover.jpg")), encoding="utf-8")
    return info


def _is_bundle(path: Path) -> bool:
    return path.is_dir() and all((path / name).is_file() for name in ("final.mp4", "cover.jpg", "SHA256SUMS", "script.json", "timeline.json", "storyboard.jpg"))


# ───────────────────────────── the database ─────────────────────────────
def find_tracked(runtime, sha256: str) -> str | None:
    """The job that already holds a final video with this exact content, if any."""
    with runtime.database.session_factory() as session:
        rows = session.execute(select(ArtifactRecord.job_id, ArtifactRecord.path).where(ArtifactRecord.name == "final", ArtifactRecord.checksum_sha256 == sha256)).all()
    for job_id, path in rows:
        file = Path(path)
        if file.is_file() and sha256_file(file) == sha256:
            return job_id
    return None


def sqlite_path(database_url: str) -> Path | None:
    prefix = "sqlite:///"
    return Path(database_url[len(prefix):]) if database_url.startswith(prefix) else None


def backup_database(database_url: str, target_folder: Path | None = None) -> Path | None:
    """A consistent copy of a SQLite database next to it (sqlite3's backup API, safe while the dashboard is running)."""
    source = sqlite_path(database_url)
    if source is None or not source.is_file():
        return None
    destination = (target_folder or source.parent) / f"{source.name}.bak-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}"
    with sqlite3.connect(f"file:{source}?mode=ro", uri=True) as old, sqlite3.connect(destination) as new:
        old.backup(new)
    return destination


def import_entries(runtime, entries: list[Entry], artifact_root: Path, *, dry_run: bool = False, ffmpeg: str = "ffmpeg", ffprobe: str = "ffprobe",
                   log=lambda message: None) -> list[Result]:
    """Import each entry as a read-only job. Already tracked videos (same final-video bytes) are skipped, so a re-run is safe."""
    results: list[Result] = []
    root = Path(artifact_root)
    def process() -> None:
        for entry in entries:
            try:
                results.append(_import_one(runtime, entry, root, dry_run, ffmpeg, ffprobe, log))
            except (ImportProblem, ValueError, OSError, json.JSONDecodeError) as error:
                results.append(Result(entry.title, "failed", detail=str(error)))
    if dry_run:
        process()
    else:
        root.mkdir(parents=True, exist_ok=True)
        # Serialize checksum lookup and import across dashboard and CLI processes.
        with (root / ".manual-import.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                process()
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)
    return results


def _import_one(runtime, entry: Entry, artifact_root: Path, dry_run: bool, ffmpeg: str, ffprobe: str, log) -> Result:
    path = entry.path
    if not path.exists():
        raise ImportProblem(f"{path} does not exist")
    if path.is_symlink():
        raise ImportProblem(f"{path} is a symbolic link; give the real file")
    video = path / "final.mp4" if path.is_dir() else path
    if path.is_dir() and not _is_bundle(path):
        raise ImportProblem(f"{path} is a folder but not a complete reference bundle (final.mp4, cover.jpg, storyboard.jpg, script.json, timeline.json, SHA256SUMS)")
    digest = sha256_file(video)
    expected = entry.extra.get("expected_sha256")
    if expected and digest != expected:
        raise ImportProblem("video does not match the recorded publishing checksum")
    tracked = find_tracked(runtime, digest)
    if tracked:
        return Result(entry.title, "already tracked", tracked, "a final video with identical content is already in Generations")
    created = entry.created_at or datetime.fromtimestamp(video.stat().st_mtime, UTC)
    if dry_run:
        return Result(entry.title, "would import", detail=f"{video.stat().st_size / 1e6:.0f} MB, made {created:%Y-%m-%d %H:%M} UTC")
    with tempfile.TemporaryDirectory(prefix="manual-import-", dir=artifact_root if artifact_root.is_dir() else None) as scratch:
        if path.is_dir():
            folder, info = path, probe(video, ffprobe)
        else:
            folder = Path(scratch) / "bundle"
            folder.mkdir()
            log(f"  building cover, contact sheet and records for {path.name} ...")
            info = build_bundle(entry, folder, ffmpeg=ffmpeg, ffprobe=ffprobe)
        if sha256_file(folder / "final.mp4") != digest:
            raise ImportProblem("video changed during import")
        job_id = import_reference(runtime, folder, entry.title, artifact_root, language=entry.language, duration_seconds=max(30.0, info["duration_seconds"]),
                                  angle=entry.notes or NOT_AVAILABLE_ANGLE, audience=entry.audience or NOT_AVAILABLE_AUDIENCE, description=entry.description,
                                  created_at=created, provenance={**MARKER, "source_file": str(path), **entry.extra})
    return Result(entry.title, "imported", job_id, f"{info['duration_seconds']:.0f} s, {info['width']}x{info['height']}")


def remove_imported(runtime, job_id: str, artifact_root: Path) -> str:
    """Delete a read-only job and its files (the dashboard cannot). Refuses anything that is not a reference-only job. Returns a summary."""
    root = Path(artifact_root).resolve()
    folder = (root / job_id).resolve()
    if folder.parent != root:
        raise ImportProblem("the job id does not name a folder directly inside the artifact root")
    with runtime.database.session_factory.begin() as session:
        record = session.get(PipelineJobRecord, job_id)
        if record is None:
            raise ImportProblem(f"no job {job_id}")
        if not record.reference_only:
            raise ImportProblem(f"job {job_id} is not a read-only reference; only those can be removed here")
        artifacts = session.execute(delete(ArtifactRecord).where(ArtifactRecord.job_id == job_id)).rowcount
        events = session.execute(delete(JobEventRecord).where(JobEventRecord.job_id == job_id)).rowcount
        session.delete(record)
    shutil.rmtree(folder, ignore_errors=True)
    return f"removed job {job_id}: {artifacts} artifact record(s), {events} event(s), folder deleted"
