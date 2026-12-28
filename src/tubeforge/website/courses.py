"""Learn course manifest builder and lock-protected, conflict-safe concurrent merger.

Conforms strictly to ``prototech-content/schemas/course.schema.json`` (``additionalProperties: false``,
flat ordered ``episodes`` array, bidirectional ``article <-> course`` references).
Lock files are placed OUTSIDE repository content folders (under ``$TMPDIR/tubeforge-course-locks/``)
so ``prototech-content/courses/`` never contains stray ``.lock`` files.
Distinguishes ``base_mode`` (``omit`` | ``expect_absent`` | ``recorded_base``) so course deletion,
episode deletion, and competing creation of the same episode are detected reliably.
"""
from __future__ import annotations

import copy
import fcntl
import hashlib
import json
import os
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

from tubeforge.website.models import EpisodeSourceBundle, LabConfig, QuizDefinition


class ManifestConflictError(RuntimeError):
    """Raised when concurrent edits conflict on deletion, creation, episode updates, or overrides."""


@dataclass(frozen=True)
class SeriesDefaults:
    course_id: str
    title: str
    description: str
    category: str
    github_repo_url: str
    github_label: str
    difficulty: str
    prerequisites: tuple[str, ...]
    outcomes: tuple[str, ...]


KNOWN_SERIES: dict[str, SeriesDefaults] = {
    "system-design": SeriesDefaults(
        course_id="system-design",
        title="System Design for the AI Era",
        description=(
            "Architecture, scale, distributed reality, and AI-era infrastructure taught from first "
            "principles through the PulsePay companion project."
        ),
        category="System design",
        github_repo_url="https://github.com/uditaswal/pulsepay-sysdesign",
        github_label="PulsePay system design",
        difficulty="intermediate",
        prerequisites=(
            "Comfort reading backend code in Python or JavaScript",
            "Basic familiarity with HTTP requests and relational databases",
        ),
        outcomes=(
            "Reason about latency percentiles, tail amplification, and Little's Law from first principles",
            "Design resilient distributed services with realistic capacity and cloud cost estimates",
        ),
    ),
    "dsa": SeriesDefaults(
        course_id="dsa",
        title="Daily DSA for the AI Era",
        description=(
            "Data structures and algorithms grounded in hardware reality, memory layout, and "
            "production engineering using the CartPulse companion project."
        ),
        category="Data structures and algorithms",
        github_repo_url="https://github.com/uditaswal/cartpulse-dsa",
        github_label="CartPulse DSA",
        difficulty="beginner-to-intermediate",
        prerequisites=(
            "Basic programming syntax in Python, JavaScript, or similar",
            "Loops, functions, and basic debugging",
        ),
        outcomes=("Connect data structures to memory layout, CPU caches, and real latency trade-offs",),
    ),
    "ai-engineering": SeriesDefaults(
        course_id="ai-engineering",
        title="Artificial Intelligence Engineering",
        description="Practical LLM systems, inference mechanics, RAG pipelines, evaluations, and agent reliability.",
        category="Artificial intelligence",
        github_repo_url="",
        github_label="",
        difficulty="intermediate",
        prerequisites=("Python fundamentals", "HTTP APIs and basic linear algebra intuition"),
        outcomes=("Build and evaluate reliable production LLM systems",),
    ),
}


def manifest_digest(manifest: dict[str, Any]) -> str:
    canonical = json.dumps(manifest, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _external_lock_path(course_path: Path) -> Path:
    lock_root = Path(os.environ.get("TMPDIR") or tempfile.gettempdir()) / "tubeforge-course-locks"
    lock_root.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(os.path.abspath(str(course_path)).encode("utf-8")).hexdigest()
    return lock_root / f"{key}.lock"


@contextmanager
def locked_course_file(course_path: Path) -> Iterator[None]:
    """Acquire an exclusive advisory lock outside content folders around read -> merge -> write."""
    lock_path = _external_lock_path(course_path)
    with lock_path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def atomic_write_json(path: Path, data: dict[str, Any], *, staging_dir: Path | None = None) -> None:
    """Atomically write JSON without leaving temporary files behind on error."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_parent = staging_dir if (staging_dir and staging_dir.is_dir()) else path.parent
    fd, tmp_str = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(tmp_parent))
    tmp_path = Path(tmp_str)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        os.replace(tmp_path, path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def build_course_episode_entry(
    source: EpisodeSourceBundle,
    labs: list[LabConfig],
    quiz: QuizDefinition | None,
) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "id": source.episode_id,
        "number": source.episode_number,
        "title": source.title[:200],
        "article": source.slug,
    }
    if source.youtube_video_id:
        entry["videoId"] = source.youtube_video_id
    if source.github_links:
        entry["github"] = [dict(link) for link in source.github_links[:10]]
    if labs:
        entry["labs"] = [lab.lab_id for lab in labs[:5]]
    if quiz:
        entry["quiz"] = quiz.quiz_id
    website_cfg = source.spec.get("website", {})
    if isinstance(website_cfg, dict) and str(website_cfg.get("exercise") or "").strip():
        entry["exercise"] = str(website_cfg["exercise"]).strip()[:2000]
    return entry


def build_initial_course_manifest(
    source: EpisodeSourceBundle,
    episode_entry: dict[str, Any],
) -> dict[str, Any]:
    defaults = KNOWN_SERIES.get(source.series_id)
    website_cfg = source.spec.get("website", {})
    course_cfg = website_cfg.get("course", {}) if isinstance(website_cfg.get("course"), dict) else {}

    title = str(course_cfg.get("title") or (defaults.title if defaults else source.series_title)).strip()[:200]
    description = str(
        course_cfg.get("description") or (defaults.description if defaults else source.summary or title)
    ).strip()[:500]
    difficulty = str(
        course_cfg.get("difficulty") or source.difficulty or (defaults.difficulty if defaults else "intermediate")
    ).strip()[:200]
    prerequisites = [
        str(x).strip()[:200]
        for x in (course_cfg.get("prerequisites") or source.prerequisites or (list(defaults.prerequisites) if defaults else []))
        if str(x).strip()
    ][:20]
    outcomes = [
        str(x).strip()[:200]
        for x in (course_cfg.get("outcomes") or (list(defaults.outcomes) if defaults else (source.learning_objectives[:4] or [title])))
        if str(x).strip()
    ][:20]

    manifest: dict[str, Any] = {
        "schema": 1,
        "id": source.series_id,
        "slug": source.series_id,
        "title": title,
        "description": description,
        "status": str(course_cfg.get("status") or "draft"),
        "prerequisites": prerequisites,
        "difficulty": difficulty,
        "outcomes": outcomes,
        "episodes": [episode_entry],
    }

    if source.youtube_playlist_id:
        manifest["playlistId"] = source.youtube_playlist_id
    elif course_cfg.get("playlistId"):
        manifest["playlistId"] = str(course_cfg["playlistId"]).strip()

    if course_cfg.get("thumbnail"):
        manifest["thumbnail"] = str(course_cfg["thumbnail"]).strip()

    gh_items: list[dict[str, str]] = []
    if isinstance(course_cfg.get("github"), list):
        for g in course_cfg["github"]:
            if isinstance(g, dict) and g.get("label") and g.get("url"):
                gh_items.append({"label": str(g["label"]).strip()[:200], "url": str(g["url"]).strip()[:500]})
    elif source.github_repo_url:
        label = defaults.github_label if defaults and defaults.github_label else "Companion repository"
        gh_items.append({"label": label, "url": source.github_repo_url})
    if gh_items:
        manifest["github"] = gh_items[:10]

    return manifest


def _merge_episode_fields(
    existing: dict[str, Any],
    incoming: dict[str, Any],
    *,
    overridden_fields: set[str],
    base_episode: dict[str, Any] | None = None,
) -> dict[str, Any]:
    merged = copy.deepcopy(existing)
    for key, value in incoming.items():
        if key in overridden_fields:
            if base_episode is not None and base_episode.get(key) != existing.get(key) and value != existing.get(key):
                raise ManifestConflictError(
                    f"Conflicting editorial override on episode '{incoming['id']}' field '{key}'."
                )
            continue
        merged[key] = copy.deepcopy(value)
    for opt in ("videoId", "github", "labs", "quiz", "exercise"):
        if opt not in incoming and opt not in overridden_fields and opt in merged:
            if opt == "videoId":
                continue
            merged.pop(opt, None)
    return merged


def merge_course_manifest(
    existing: dict[str, Any] | None,
    incoming_manifest: dict[str, Any],
    *,
    episode_entry: dict[str, Any],
    overrides: dict[str, Any] | None = None,
    base_manifest: dict[str, Any] | None = None,
    base_episode: dict[str, Any] | None = None,
    expected_base_sha256: str | None = None,
    base_mode: str = "omit",  # "omit" | "expect_absent" | "recorded_base"
) -> dict[str, Any]:
    """Safely merge one episode into an existing ``prototech-content`` course manifest.

    ``base_mode`` distinguishes:
    - ``"omit"``: no concurrency base guard supplied (auto-upgrades to ``"recorded_base"`` when
      ``expected_base_sha256`` is passed explicitly).
    - ``"expect_absent"``: course manifest did not exist at export time; rejects competing creation
      of the same episode while allowing distinct additions to a concurrently created course.
    - ``"recorded_base"``: course manifest existed at ``expected_base_sha256``; detects course
      deletion, episode deletion, competing creation, and concurrent edits to the same episode,
      while preserving distinct additions and editorial overrides.
    """
    eff_mode = base_mode
    if eff_mode == "omit" and expected_base_sha256 is not None:
        eff_mode = "recorded_base"

    resolved_base_ep = base_episode
    if resolved_base_ep is None and base_manifest:
        resolved_base_ep = next(
            (ep for ep in (base_manifest.get("episodes") or []) if isinstance(ep, dict) and ep.get("id") == episode_entry["id"]),
            None,
        )

    if not existing:
        if eff_mode == "recorded_base":
            raise ManifestConflictError(
                f"Course manifest '{incoming_manifest.get('id')}' was deleted concurrently (expected base {expected_base_sha256})."
            )
        return copy.deepcopy(incoming_manifest)

    if str(existing.get("id")) != str(incoming_manifest.get("id")):
        raise ManifestConflictError(
            f"Course ID mismatch: existing '{existing.get('id')}' vs incoming '{incoming_manifest.get('id')}'."
        )

    existing_sha = manifest_digest(existing)
    episodes: list[dict[str, Any]] = [ep for ep in (existing.get("episodes") or []) if isinstance(ep, dict)]
    existing_ep = next((ep for ep in episodes if ep.get("id") == episode_entry["id"]), None)

    if eff_mode == "expect_absent":
        # Course was created concurrently while we expected it absent.
        if existing_ep is not None and manifest_digest(existing_ep) != manifest_digest(episode_entry):
            raise ManifestConflictError(
                f"Competing creation conflict on episode '{episode_entry['id']}' in course '{existing.get('id')}'."
            )
    elif eff_mode == "recorded_base":
        concurrent_change = bool(expected_base_sha256 and existing_sha != expected_base_sha256)
        if concurrent_change:
            if resolved_base_ep is not None and existing_ep is None:
                raise ManifestConflictError(
                    f"Episode '{episode_entry['id']}' was deleted concurrently in course '{existing.get('id')}'."
                )
            if resolved_base_ep is None and existing_ep is not None:
                if manifest_digest(existing_ep) != manifest_digest(episode_entry):
                    raise ManifestConflictError(
                        f"Competing creation conflict on episode '{episode_entry['id']}' in course '{existing.get('id')}'."
                    )
            elif resolved_base_ep is not None and existing_ep is not None:
                if manifest_digest(existing_ep) != manifest_digest(resolved_base_ep):
                    raise ManifestConflictError(
                        f"Concurrent update conflict on episode '{episode_entry['id']}' in course '{existing.get('id')}': "
                        "re-read latest manifest and re-merge."
                    )

    overrides_map = overrides or {}
    course_overrides = set(overrides_map.get("course_fields") or [])
    ep_overrides_map = overrides_map.get("episodes") or {}
    ep_overrides = set(ep_overrides_map.get(episode_entry["id"]) or [])

    merged = copy.deepcopy(existing)
    for field_name in ("title", "description", "playlistId", "thumbnail", "github", "difficulty", "prerequisites", "outcomes"):
        if field_name in course_overrides:
            continue
        incoming_val = incoming_manifest.get(field_name)
        if incoming_val not in (None, "", []):
            if field_name == "github" and isinstance(existing.get("github"), list):
                seen_urls = {g.get("url") for g in existing["github"] if isinstance(g, dict)}
                combined = list(existing["github"])
                for item in incoming_val:
                    if item.get("url") not in seen_urls:
                        combined.append(copy.deepcopy(item))
                        seen_urls.add(item.get("url"))
                merged["github"] = combined[:10]
            else:
                merged[field_name] = copy.deepcopy(incoming_val)

    for ep in episodes:
        if ep.get("number") == episode_entry["number"] and ep.get("id") != episode_entry["id"]:
            raise ManifestConflictError(
                f"Episode number {episode_entry['number']} is already assigned to '{ep.get('id')}' in course '{merged['id']}'."
            )

    if existing_ep is not None:
        updated_ep = _merge_episode_fields(
            existing_ep,
            episode_entry,
            overridden_fields=ep_overrides,
            base_episode=resolved_base_ep,
        )
        episodes = [updated_ep if ep.get("id") == episode_entry["id"] else ep for ep in episodes]
    else:
        episodes.append(copy.deepcopy(episode_entry))

    episodes.sort(key=lambda ep: (int(ep.get("number") or 0), str(ep.get("id") or "")))
    merged["episodes"] = episodes
    return merged


def seed_and_merge_course_file(
    course_path: Path,
    incoming_manifest: dict[str, Any],
    *,
    episode_entry: dict[str, Any],
    seed_from_path: Path | None = None,
    overrides_path: Path | None = None,
    base_manifest: dict[str, Any] | None = None,
    base_episode: dict[str, Any] | None = None,
    expected_base_sha256: str | None = None,
    base_mode: str = "omit",
    staging_dir: Path | None = None,
) -> tuple[dict[str, Any], str | None, dict[str, Any] | None]:
    """Lock-protected seed -> read -> merge -> atomic write for a shared course manifest JSON."""
    with locked_course_file(course_path):
        if not course_path.is_file() and seed_from_path and seed_from_path.is_file() and not seed_from_path.is_symlink():
            seeded = json.loads(seed_from_path.read_text(encoding="utf-8"))
            atomic_write_json(course_path, seeded, staging_dir=staging_dir)

        existing = json.loads(course_path.read_text(encoding="utf-8")) if course_path.is_file() else None
        pre_sha = manifest_digest(existing) if existing is not None else None
        pre_ep = (
            copy.deepcopy(
                next(
                    (ep for ep in (existing.get("episodes") or []) if isinstance(ep, dict) and ep.get("id") == episode_entry["id"]),
                    None,
                )
            )
            if existing is not None
            else None
        )
        overrides = None
        if overrides_path and overrides_path.is_file() and not overrides_path.is_symlink():
            overrides = json.loads(overrides_path.read_text(encoding="utf-8"))
        merged = merge_course_manifest(
            existing,
            incoming_manifest,
            episode_entry=episode_entry,
            overrides=overrides,
            base_manifest=base_manifest,
            base_episode=base_episode,
            expected_base_sha256=expected_base_sha256,
            base_mode=base_mode,
        )
        atomic_write_json(course_path, merged, staging_dir=staging_dir)
        return merged, pre_sha, pre_ep


def merge_and_write_course_file(
    course_path: Path,
    incoming_manifest: dict[str, Any],
    *,
    episode_entry: dict[str, Any],
    overrides_path: Path | None = None,
    base_manifest: dict[str, Any] | None = None,
    base_episode: dict[str, Any] | None = None,
    expected_base_sha256: str | None = None,
    base_mode: str = "omit",
    staging_dir: Path | None = None,
) -> dict[str, Any]:
    merged, _, _ = seed_and_merge_course_file(
        course_path,
        incoming_manifest,
        episode_entry=episode_entry,
        overrides_path=overrides_path,
        base_manifest=base_manifest,
        base_episode=base_episode,
        expected_base_sha256=expected_base_sha256,
        base_mode=base_mode,
        staging_dir=staging_dir,
    )
    return merged
