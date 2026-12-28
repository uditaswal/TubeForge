"""Extra files shown under a generation's "Description & files" panel: description, tags, credits, thumbnail, captions,
chapters, storyboard, research, audio with and without music, template/editing-style notes, and study notes.

Files are attached to an existing job as FINAL_READY artifacts under fixed logical names (no schema change), so the
dashboard serves them through the normal artifact routes. Attaching never touches the final video, approvals or
publication state. Guide: docs/generation-details.md
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from tubeforge.db.repositories import Artifact
from tubeforge.domain.states import JobState

# logical name -> (label, group). Order here is the order in the panel.
KINDS: dict[str, tuple[str, str]] = {
    "description": ("Description", "text"),
    "website_article": ("Companion article (Markdown)", "text"),
    "website_bundle": ("Website content bundle (JSON)", "text"),
    "tags": ("Tags", "text"),
    "credits": ("Credits", "text"),
    "thumbnail": ("Thumbnail", "image"),
    "captions": ("Captions (SRT)", "text"),
    "chapters": ("Timestamps / chapters", "text"),
    "transcript": ("Timed script", "text"),
    "storyboard_ai": ("AI storyboard", "image"),
    "storyboard": ("Contact sheet", "image"),
    "research": ("Research before the video", "text"),
    "notes": ("Study notes (ZIP)", "download"),
    "audio_mix": ("Audio: voice + music", "audio"),
    "audio_voice": ("Audio: voice only (no music)", "audio"),
    "style_notes": ("Template & editing style", "text"),
    "style_frames": ("Style screenshots", "image"),
    "quizzes": ("YouTube quizzes (enter in Studio)", "text"),
    "quizzes_csv": ("YouTube quizzes (spreadsheet, download)", "text"),
    "carousel_captions": ("Carousel: captions per platform", "text"),
    "carousel_preview": ("Carousel: slides", "image"),
}
TEXT_LIMIT = 200_000  # characters of a text file returned inline
TAG_CHARACTER_LIMIT = 500
AUDIO_SUFFIXES = {".mp3", ".m4a", ".aac", ".ogg", ".opus"}


def normalize_tags(raw: str) -> dict[str, str | int]:
    """Format a prefix of the unique tags for copying into YouTube Studio."""
    unique: dict[str, str] = {}
    duplicates = 0
    for item in re.split(r"[,\r\n]", raw):
        tag = item.strip().lstrip("#").strip()
        if not tag:
            continue
        key = tag.lower()
        if key in unique:
            duplicates += 1
        else:
            unique[key] = tag

    tags: list[str] = []
    characters = 0
    for tag in unique.values():
        added = len(tag) + (2 if tags else 0)
        if characters + added > TAG_CHARACTER_LIMIT:
            break
        tags.append(tag)
        characters += added

    count = len(tags)
    omitted = len(unique) - count
    summary = f"{count} {'tag' if count == 1 else 'tags'} · {characters}/{TAG_CHARACTER_LIMIT} characters"
    if omitted:
        summary += f" · {omitted} omitted at the limit"
    if duplicates:
        summary += f" · {duplicates} {'duplicate' if duplicates == 1 else 'duplicates'} removed"
    return {"text": ", ".join(tags), "count": count, "characters": characters, "omitted": omitted, "summary": summary}


@dataclass(frozen=True)
class Attached:
    name: str
    path: str
    action: str  # "attached" | "unchanged" | "replaced" | "would attach"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _place(source: Path, target: Path, *, ffmpeg: str) -> None:
    """Hard-link or copy; audio that a browser may not play well (WAV, FLAC) becomes a 192 kb/s MP3."""
    target.parent.mkdir(parents=True, exist_ok=True)
    pending = target.with_name(target.name + ".pending" + target.suffix)
    pending.unlink(missing_ok=True)
    if target.suffix == ".mp3" and source.suffix.lower() != ".mp3":
        subprocess.run([ffmpeg, "-y", "-v", "error", "-i", str(source), "-vn", "-c:a", "libmp3lame", "-b:a", "192k", str(pending)],
                       check=True, capture_output=True, timeout=1800)
    else:
        try:
            os.link(source, pending)
        except OSError:
            shutil.copy2(source, pending)
    os.replace(pending, target)


def attach(runtime, job_id: str, files: dict[str, Path], artifact_root: Path, *, ffmpeg: str = "ffmpeg",
           dry_run: bool = False, source_note: str = "scripts/attach_generation_files.py") -> list[Attached]:
    """Register each file under its logical name for ``job_id``. Re-running with the same bytes changes nothing."""
    unknown = sorted(set(files) - set(KINDS))
    if unknown:
        raise ValueError(f"unknown file kinds: {', '.join(unknown)} (known: {', '.join(KINDS)})")
    runtime.jobs.get(job_id)  # KeyError for an unknown job
    existing = {item.name: item for item in runtime.artifacts.list_for_job(job_id)}
    results: list[Attached] = []
    for name, source in files.items():
        source = Path(source)
        if not source.is_file():
            raise FileNotFoundError(f"{name}: {source} is not a file")
        if name == "notes":
            if source.suffix.lower() != ".zip":
                raise ValueError("notes: expected a .zip archive")
            try:
                with ZipFile(source):
                    pass
            except BadZipFile as exc:
                raise ValueError("notes: expected a valid ZIP archive") from exc
        group = KINDS[name][1]
        suffix = ".mp3" if group == "audio" and source.suffix.lower() not in AUDIO_SUFFIXES else source.suffix.lower()
        target = artifact_root / job_id / f"{name}{suffix}"
        if dry_run:
            results.append(Attached(name, str(target), "would attach"))
            continue
        old = existing.get(name)
        if old is not None and Path(old.path) == target and target.is_file() and suffix == source.suffix.lower() and old.checksum_sha256 == _sha256(source):
            results.append(Attached(name, str(target), "unchanged"))
            continue
        _place(source, target, ffmpeg=ffmpeg)
        runtime.artifacts.save(Artifact(job_id, JobState.FINAL_READY, name, str(target), _sha256(target),
                                        {"attached_by": source_note, "source_file": str(source.resolve()), "panel_group": group}))
        results.append(Attached(name, str(target), "replaced" if old is not None else "attached"))
        if name == "description":
            runtime.jobs.set_video_description(job_id, target.read_text(encoding="utf-8"))
    return results


def details(runtime, job_id: str, location) -> dict:
    """Everything the panel shows. ``location(path)`` returns {"host_path", "scp"} for a stored file."""
    job = runtime.jobs.get(job_id)
    artifacts = {item.name: item for item in runtime.artifacts.list_for_job(job_id)}
    base = f"/api/jobs/{job_id}/artifacts/"

    def text_of(name: str) -> str | None:
        item = artifacts.get(name)
        if item is None or not Path(item.path).is_file():
            return None
        return Path(item.path).read_text(encoding="utf-8", errors="replace")[:TEXT_LIMIT]

    items = []
    for name in ("final", "preview", *KINDS):
        item = artifacts.get(name)
        if item is None:
            continue
        path = Path(item.path)
        label, group = KINDS.get(name, ("Final video" if name == "final" else "Preview video", "video"))
        entry = {"name": name, "label": label, "group": group, "url": base + name, "download_url": base + name + "?download=1",
                 "available": path.is_file(), "size_bytes": path.stat().st_size if path.is_file() else None, **location(path)}
        if name == "tags" and entry["available"]:
            entry.update(normalize_tags(path.read_text(encoding="utf-8-sig", errors="replace")))
        elif group == "text" and name not in ("description", "credits"):
            entry["text"] = text_of(name)
        items.append(entry)
    description = text_of("description") or runtime.jobs.video_description(job_id) or ""
    return {"job_id": job_id, "title": job.request.topic, "description": description.strip(), "credits": (text_of("credits") or "").strip(),
            "items": items, "missing": [KINDS[name][0] for name in KINDS if name not in artifacts and name not in ("storyboard",)]}
