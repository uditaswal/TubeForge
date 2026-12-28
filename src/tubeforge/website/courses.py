"""Learn course manifest builder and conflict-safe concurrent merger.

Learn is a structured course overview connecting existing YouTube videos, companion articles,
GitHub project folders, study notes, interactive labs, and quizzes. Full articles and lesson
notes are never duplicated into the Learn course manifest.
"""
from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass
from typing import Any

from tubeforge.website.models import EpisodeSourceBundle, LabConfig, QuizDefinition


class ManifestConflictError(RuntimeError):
    """Raised when concurrent edits conflict on manually overridden fields of the same episode."""


@dataclass(frozen=True)
class SeriesDefaults:
    course_id: str
    title: str
    description: str
    github_repo_url: str
    difficulty: str
    prerequisites: tuple[str, ...]
    default_module_id: str
    default_module_title: str


KNOWN_SERIES: dict[str, SeriesDefaults] = {
    "system-design-ai-era": SeriesDefaults(
        course_id="system-design-ai-era",
        title="System Design for the AI Era",
        description=(
            "Architecture, scale, distributed reality, and AI-era infrastructure taught from first "
            "principles through the PulsePay companion project."
        ),
        github_repo_url="https://github.com/uditaswal/pulsepay-sysdesign",
        difficulty="intermediate",
        prerequisites=(
            "Comfort reading backend code in Python or JavaScript",
            "Basic familiarity with HTTP requests and relational databases",
        ),
        default_module_id="module-01-networking-scaling",
        default_module_title="Module 1: Networking, Scaling & Traffic Control",
    ),
    "dsa-ai-era": SeriesDefaults(
        course_id="dsa-ai-era",
        title="Daily DSA for the AI Era",
        description=(
            "Data structures and algorithms grounded in hardware reality, memory layout, and "
            "production engineering using the CartPulse companion project."
        ),
        github_repo_url="https://github.com/uditaswal/cartpulse-dsa",
        difficulty="beginner-to-intermediate",
        prerequisites=(
            "Basic programming syntax in Python, JavaScript, or similar",
            "Loops, functions, and basic debugging",
        ),
        default_module_id="module-01-foundations",
        default_module_title="Module 1: Foundations & Memory",
    ),
    "ai-engineering": SeriesDefaults(
        course_id="ai-engineering",
        title="Artificial Intelligence Engineering",
        description="Practical LLM systems, inference mechanics, RAG pipelines, evaluations, and agent reliability.",
        github_repo_url="",
        difficulty="intermediate",
        prerequisites=("Python fundamentals", "HTTP APIs and basic linear algebra intuition"),
        default_module_id="module-01-foundations",
        default_module_title="Module 1: Foundations",
    ),
}


def manifest_digest(manifest: dict[str, Any]) -> str:
    canonical = json.dumps(manifest, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_course_episode_entry(
    source: EpisodeSourceBundle,
    labs: list[LabConfig],
    quiz: QuizDefinition | None,
) -> dict[str, Any]:
    """Build one normalized episode reference entry for a Learn course manifest."""
    external_lab_urls = sorted({lab.github_lab_url for lab in labs if lab.github_lab_url})
    if not external_lab_urls and source.github_lab_url:
        external_lab_urls = [source.github_lab_url]
    return {
        "episode_id": source.episode_id,
        "episode_number": source.episode_number,
        "order": source.episode_number if source.episode_number is not None else 0,
        "title": source.title,
        "status": "ready" if source.youtube_video_id else "draft",
        "youtube": {
            "video_id": source.youtube_video_id,
            "url": source.youtube_url,
            "pending": not bool(source.youtube_video_id),
        },
        "article": {
            "id": source.slug,
            "slug": source.slug,
            "url": source.article_url,
        },
        "github": {
            "repo_url": source.github_repo_url,
            "code_path": source.github_code_path,
            "study_notes_url": source.github_notes_url,
        },
        "lab_ids": [lab.lab_id for lab in labs],
        "external_lab_urls": external_lab_urls,
        "quiz_id": quiz.quiz_id if quiz else None,
        "external_quiz_url": source.github_quiz_url,
        "editorial_overrides": [],
    }


def build_initial_course_manifest(
    source: EpisodeSourceBundle,
    episode_entry: dict[str, Any],
    *,
    contract_status: str,
) -> dict[str, Any]:
    """Create a Learn course manifest skeleton reusing canonical series metadata."""
    defaults = KNOWN_SERIES.get(source.series_id)
    website_cfg = source.spec.get("website", {})
    course_cfg = website_cfg.get("course", {}) if isinstance(website_cfg.get("course"), dict) else {}

    title = str(course_cfg.get("title") or (defaults.title if defaults else source.series_title)).strip()
    description = str(
        course_cfg.get("description") or (defaults.description if defaults else source.summary)
    ).strip()
    github_repo = str(
        course_cfg.get("github_repo_url")
        or source.github_repo_url
        or (defaults.github_repo_url if defaults else "")
    ).strip()
    difficulty = str(
        course_cfg.get("difficulty") or source.difficulty or (defaults.difficulty if defaults else "intermediate")
    ).strip()
    prerequisites = list(
        course_cfg.get("prerequisites")
        or source.prerequisites
        or (list(defaults.prerequisites) if defaults else [])
    )

    return {
        "schema_version": 1,
        "contract_status": contract_status,
        "course_id": source.series_id,
        "title": title,
        "description": description,
        "playlist_url": source.youtube_playlist_url or course_cfg.get("playlist_url") or None,
        "thumbnail_ref": course_cfg.get("thumbnail_ref") or source.thumbnail_ref,
        "github_repo_url": github_repo or None,
        "difficulty": difficulty,
        "prerequisites": prerequisites,
        "editorial_overrides": [],
        "modules": [
            {
                "module_id": source.module_id,
                "title": source.module_title,
                "order": int(course_cfg.get("module_order") or 1),
                "episodes": [episode_entry],
            }
        ],
    }


def _merge_episode_fields(
    existing: dict[str, Any],
    incoming: dict[str, Any],
    *,
    base_episode: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Update generated fields while preserving any fields listed in ``editorial_overrides``."""
    merged = copy.deepcopy(existing)
    overrides = set(existing.get("editorial_overrides") or [])
    for key, value in incoming.items():
        if key == "editorial_overrides":
            continue
        if key in overrides:
            # If the concurrent base also had a different manual value, surface a real conflict.
            if base_episode is not None and base_episode.get(key) != existing.get(key) and value != existing.get(key):
                raise ManifestConflictError(
                    f"Conflicting editorial override on episode '{incoming['episode_id']}' field '{key}'."
                )
            continue
        merged[key] = copy.deepcopy(value)
    merged["editorial_overrides"] = sorted(overrides)
    return merged


def merge_course_manifest(
    existing: dict[str, Any] | None,
    incoming_manifest: dict[str, Any],
    *,
    module_id: str,
    module_title: str,
    episode_entry: dict[str, Any],
    base_manifest: dict[str, Any] | None = None,
    expected_base_sha256: str | None = None,
) -> dict[str, Any]:
    """Safely merge one episode into an existing Learn course manifest.

    - Reuses the existing course manifest and never duplicates episodes by ``episode_id``.
    - Preserves other modules and episodes added concurrently by other agents.
    - Preserves course-level and episode-level fields listed under ``editorial_overrides``.
    - Detects concurrent conflicts if ``expected_base_sha256`` disagrees on a manually overridden field
      or if two agents modified the exact same episode simultaneously without a matching base.
    """
    if not existing:
        return copy.deepcopy(incoming_manifest)

    if str(existing.get("course_id")) != str(incoming_manifest.get("course_id")):
        raise ManifestConflictError(
            f"Course ID mismatch: existing '{existing.get('course_id')}' vs incoming '{incoming_manifest.get('course_id')}'."
        )

    existing_sha = manifest_digest(existing)
    concurrent_change = bool(expected_base_sha256 and existing_sha != expected_base_sha256)

    merged = copy.deepcopy(existing)
    course_overrides = set(existing.get("editorial_overrides") or [])
    for field_name in ("title", "description", "playlist_url", "thumbnail_ref", "github_repo_url", "difficulty", "prerequisites", "contract_status"):
        if field_name in course_overrides:
            continue
        incoming_val = incoming_manifest.get(field_name)
        if incoming_val not in (None, "", []):
            merged[field_name] = copy.deepcopy(incoming_val)

    modules: list[dict[str, Any]] = merged.setdefault("modules", [])
    target_mod: dict[str, Any] | None = None
    existing_ep: dict[str, Any] | None = None
    existing_ep_mod: dict[str, Any] | None = None

    for mod in modules:
        if mod.get("module_id") == module_id:
            target_mod = mod
        for ep in mod.get("episodes", []):
            if ep.get("episode_id") == episode_entry["episode_id"]:
                existing_ep = ep
                existing_ep_mod = mod

    base_ep: dict[str, Any] | None = None
    if base_manifest:
        for mod in base_manifest.get("modules", []):
            for ep in mod.get("episodes", []):
                if ep.get("episode_id") == episode_entry["episode_id"]:
                    base_ep = ep

    if concurrent_change and existing_ep is not None:
        if base_ep is None or manifest_digest(existing_ep) != manifest_digest(base_ep):
            raise ManifestConflictError(
                f"Concurrent update conflict on episode '{episode_entry['episode_id']}' in course '{merged['course_id']}': "
                "re-read latest manifest and re-merge."
            )

    if target_mod is None:
        order = len(modules) + 1
        for inc_mod in incoming_manifest.get("modules", []):
            if inc_mod.get("module_id") == module_id and inc_mod.get("order") is not None:
                order = int(inc_mod["order"])
        target_mod = {
            "module_id": module_id,
            "title": module_title,
            "order": order,
            "episodes": [],
        }
        modules.append(target_mod)

    if existing_ep is not None and existing_ep_mod is not None:
        updated_ep = _merge_episode_fields(existing_ep, episode_entry, base_episode=base_ep)
        existing_ep_mod["episodes"] = [
            ep for ep in existing_ep_mod.get("episodes", []) if ep.get("episode_id") != episode_entry["episode_id"]
        ]
        target_mod.setdefault("episodes", []).append(updated_ep)
    else:
        target_mod.setdefault("episodes", []).append(copy.deepcopy(episode_entry))

    target_mod["episodes"].sort(key=lambda ep: (int(ep.get("order") or 0), str(ep.get("episode_id") or "")))
    modules.sort(key=lambda mod: (int(mod.get("order") or 0), str(mod.get("module_id") or "")))
    return merged
