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
    category: str
    episode_number: int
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
    youtube_playlist_id: str | None = None
    github_repo_url: str | None = None
    github_code_path: str | None = None
    github_links: list[dict[str, str]] = field(default_factory=list)
    github_lab_url: str | None = None
    github_quiz_url: str | None = None
    thumbnail_ref: str | None = None
    quizzes_raw: dict[str, Any] | None = None
    difficulty: str = "intermediate"
    prerequisites: list[str] = field(default_factory=list)
    related_articles: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    summary: str = ""
    learning_objectives: list[str] = field(default_factory=list)
    publish_at: str = ""
    base_url: str = "https://prototech.co.in"
    repo_root: Path | None = None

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
    """Website lab manifest conforming to ``prototech-content/schemas/lab.schema.json``."""

    lab_id: str
    title: str
    description: str
    component_id: str
    config: dict[str, Any]
    external_url: str
    source_url: str
    article_slug: str
    episode_id: str
    placement_after_section: str
    supported_by_website: bool
    instructions: list[str] = field(default_factory=list)

    def to_manifest_dict(self) -> dict[str, Any]:
        """Serialize strictly to ``schemas/lab.schema.json`` (additionalProperties: false)."""
        base: dict[str, Any] = {
            "schema": 1,
            "id": self.lab_id,
            "title": self.title,
            "description": self.description,
        }
        if self.supported_by_website:
            base["component"] = self.component_id
            base["config"] = self.config
            if self.source_url:
                base["source"] = self.source_url
        else:
            base["externalUrl"] = self.external_url
            if self.source_url and self.source_url != self.external_url:
                base["source"] = self.source_url
        return base

    def to_dict(self) -> dict[str, Any]:
        return self.to_manifest_dict()


@dataclass(frozen=True)
class ComponentRequest:
    """Pending website component development request stored locally in TubeForge's bundle."""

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
    prompt: str
    options: list[str]
    answer: int
    explanation: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.question_id,
            "prompt": self.prompt,
            "options": list(self.options),
            "answer": self.answer,
            "explanation": self.explanation,
        }


@dataclass(frozen=True)
class QuizDefinition:
    """Website quiz manifest conforming to ``prototech-content/schemas/quiz.schema.json``."""

    quiz_id: str
    title: str
    questions: list[QuizQuestion]

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": 1,
            "id": self.quiz_id,
            "title": self.title,
            "questions": [q.to_dict() for q in self.questions],
        }


@dataclass
class ContentBundle:
    """In-memory representation of all generated website files for one episode."""

    slug: str
    episode_id: str
    course_id: str
    contract_status: str
    contract_verified: bool
    contract_fingerprint: str
    article_frontmatter: dict[str, Any]
    article_markdown: str
    labs: list[LabConfig] = field(default_factory=list)
    component_requests: list[ComponentRequest] = field(default_factory=list)
    quiz: QuizDefinition | None = None
    course_manifest: dict[str, Any] = field(default_factory=dict)
    course_episode_entry: dict[str, Any] = field(default_factory=dict)
    youtube_pending: bool = True
    is_authored_article: bool = False
    editorial_overrides: dict[str, Any] = field(default_factory=dict)
    source_paths: dict[str, str] = field(default_factory=dict)
