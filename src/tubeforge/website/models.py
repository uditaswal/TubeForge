"""Structured data models for the ProtoTech website content exporter."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class SourceRef:
    title: str
    url: str
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"title": self.title, "url": self.url}
        if self.note:
            data["note"] = self.note
        return data


@dataclass(frozen=True)
class ChapterRef:
    chapter_id: str
    title: str
    start_seconds: float | None = None
    timestamp: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.chapter_id,
            "title": self.title,
            "start_seconds": self.start_seconds,
            "timestamp": self.timestamp,
        }


@dataclass
class EpisodeSourceBundle:
    """Normalized inputs collected from an existing TubeForge long-form video project."""

    slug: str
    episode_id: str
    title: str
    language: str
    series_id: str
    series_title: str
    episode_number: int | None
    module_id: str
    module_title: str
    config_dir: Path
    work_dir: Path | None
    spec: dict[str, Any]
    script_text: str = ""
    beats: list[dict[str, Any]] = field(default_factory=list)
    research_md: str = ""
    sources: list[SourceRef] = field(default_factory=list)
    chapters: list[ChapterRef] = field(default_factory=list)
    proofs_py: str = ""
    description_txt: str = ""
    article_override_md: str | None = None
    youtube_video_id: str | None = None
    youtube_url: str | None = None
    youtube_playlist_url: str | None = None
    github_repo_url: str | None = None
    github_code_path: str | None = None
    github_notes_url: str | None = None
    github_lab_url: str | None = None
    github_quiz_url: str | None = None
    thumbnail_ref: str | None = None
    quizzes_raw: dict[str, Any] | None = None
    difficulty: str = "intermediate"
    prerequisites: list[str] = field(default_factory=list)
    related_previous: list[str] = field(default_factory=list)
    related_next: list[str] = field(default_factory=list)
    related_articles: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    summary: str = ""
    learning_objectives: list[str] = field(default_factory=list)
    base_url: str = "https://prototech.co.in"

    @property
    def article_url(self) -> str:
        override = str(self.spec.get("website", {}).get("article_url") or "").strip()
        if override:
            return override
        return f"{self.base_url.rstrip('/')}/articles/{self.slug}"

    @property
    def course_url(self) -> str:
        return f"{self.base_url.rstrip('/')}/learn/{self.series_id}"


@dataclass(frozen=True)
class LabConfig:
    lab_id: str
    title: str
    learning_objective: str
    instructions: list[str]
    component_id: str
    config: dict[str, Any]
    github_lab_url: str
    article_slug: str
    episode_id: str
    placement_after_section: str
    supported_by_website: bool
    contract_status: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "lab_id": self.lab_id,
            "title": self.title,
            "learning_objective": self.learning_objective,
            "instructions": list(self.instructions),
            "component_id": self.component_id,
            "config": self.config,
            "github_lab_url": self.github_lab_url,
            "article_slug": self.article_slug,
            "episode_id": self.episode_id,
            "placement_after_section": self.placement_after_section,
            "supported_by_website": self.supported_by_website,
            "contract_status": self.contract_status,
        }


@dataclass(frozen=True)
class ComponentRequest:
    request_id: str
    component_id: str
    title: str
    domain: str
    educational_objective: str
    required_inputs: list[dict[str, Any]]
    controls: list[str]
    algorithm_spec: str
    expected_outputs: list[str]
    fallback_github_url: str
    requested_by_episode: str
    article_slug: str
    status: str = "pending_development"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class QuizQuestion:
    question_id: str
    question_type: str
    prompt: str
    options: list[str]
    correct_indices: list[int]
    explanation: str
    concept_tag: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.question_id,
            "type": self.question_type,
            "prompt": self.prompt,
            "options": list(self.options),
            "correct_indices": list(self.correct_indices),
            "explanation": self.explanation,
            "concept_tag": self.concept_tag,
        }


@dataclass(frozen=True)
class QuizDefinition:
    quiz_id: str
    episode_id: str
    article_slug: str
    title: str
    language: str
    questions: list[QuizQuestion]
    passing_score: int = 70
    external_exercises: list[dict[str, str]] = field(default_factory=list)
    github_quiz_url: str = ""
    contract_status: str = "provisional_unverified"

    def to_dict(self) -> dict[str, Any]:
        return {
            "quiz_id": self.quiz_id,
            "episode_id": self.episode_id,
            "article_slug": self.article_slug,
            "title": self.title,
            "language": self.language,
            "passing_score": self.passing_score,
            "questions": [q.to_dict() for q in self.questions],
            "external_exercises": list(self.external_exercises),
            "github_quiz_url": self.github_quiz_url,
            "contract_status": self.contract_status,
        }


@dataclass
class ContentBundle:
    """In-memory representation of all generated website files for one episode."""

    slug: str
    episode_id: str
    course_id: str
    contract_status: str
    contract_verified: bool
    article_frontmatter: dict[str, Any]
    article_markdown: str
    labs: list[LabConfig] = field(default_factory=list)
    component_requests: list[ComponentRequest] = field(default_factory=list)
    quiz: QuizDefinition | None = None
    course_manifest: dict[str, Any] = field(default_factory=dict)
    course_episode_entry: dict[str, Any] = field(default_factory=dict)
    youtube_pending: bool = True
    editorial_overrides: list[str] = field(default_factory=list)
    source_paths: dict[str, str] = field(default_factory=dict)
