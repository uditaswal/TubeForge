"""Authoritative ``prototech-content`` repository contract loader with provisional local fallback.

When ``prototech-content`` is cloned locally, this module reads its authoritative documentation,
schemas and interactive lab component registry so TubeForge never invents incompatible schemas.
When the repository is not yet available, it returns a clearly marked provisional contract and
forces remote publishing to stay blocked until compatibility is verified.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


PROVISIONAL_QUESTION_TYPES: tuple[str, ...] = (
    "single_choice",
    "multiple_choice",
    "true_false",
    "code_output",
    "scenario_audit",
)


@dataclass(frozen=True)
class ComponentSpec:
    component_id: str
    domain: str
    title: str
    implemented: bool = False
    required_config_keys: tuple[str, ...] = ()
    provisional: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "component_id": self.component_id,
            "domain": self.domain,
            "title": self.title,
            "implemented": self.implemented,
            "required_config_keys": list(self.required_config_keys),
            "provisional": self.provisional,
        }


@dataclass(frozen=True)
class ContractPaths:
    articles_dir: str = "content/articles"
    courses_dir: str = "content/courses"
    labs_dir: str = "content/labs"
    quizzes_dir: str = "content/quizzes"
    component_requests_dir: str = "content/component-requests"
    assets_dir: str = "content/assets"

    def to_dict(self) -> dict[str, str]:
        return {
            "articles_dir": self.articles_dir,
            "courses_dir": self.courses_dir,
            "labs_dir": self.labs_dir,
            "quizzes_dir": self.quizzes_dir,
            "component_requests_dir": self.component_requests_dir,
            "assets_dir": self.assets_dir,
        }


@dataclass(frozen=True)
class WebsiteContract:
    """Loaded contract for ``prototech-content``."""

    verified: bool
    status: str  # "verified" | "provisional_unverified"
    repo_path: Path | None
    discovered_files: dict[str, str] = field(default_factory=dict)
    missing_files: tuple[str, ...] = ()
    paths: ContractPaths = field(default_factory=ContractPaths)
    supported_components: dict[str, ComponentSpec] = field(default_factory=dict)
    allowed_question_types: tuple[str, ...] = PROVISIONAL_QUESTION_TYPES
    required_article_fields: tuple[str, ...] = (
        "id",
        "slug",
        "title",
        "description",
        "language",
        "status",
        "episode_id",
        "course_id",
        "youtube",
        "github",
    )
    schemas: dict[str, dict[str, Any]] = field(default_factory=dict)
    notes: tuple[str, ...] = ()

    def is_component_supported(self, component_id: str) -> bool:
        spec = self.supported_components.get(component_id)
        return bool(spec and spec.implemented)

    def component_spec(self, component_id: str) -> ComponentSpec | None:
        return self.supported_components.get(component_id)

    def to_summary(self) -> dict[str, Any]:
        return {
            "verified": self.verified,
            "status": self.status,
            "repo_path": str(self.repo_path) if self.repo_path else None,
            "discovered_files": dict(self.discovered_files),
            "missing_files": list(self.missing_files),
            "paths": self.paths.to_dict(),
            "supported_components": sorted(
                cid for cid, spec in self.supported_components.items() if spec.implemented
            ),
            "known_components": sorted(self.supported_components),
            "allowed_question_types": list(self.allowed_question_types),
            "notes": list(self.notes),
        }


def _find_first(root: Path, candidates: tuple[str, ...]) -> Path | None:
    for rel in candidates:
        path = root / rel
        if path.is_file():
            return path
    return None


def _parse_components_registry(raw: Any, *, provisional: bool) -> dict[str, ComponentSpec]:
    items = raw.get("components", []) if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
    parsed: dict[str, ComponentSpec] = {}
    for entry in items:
        if not isinstance(entry, dict):
            continue
        cid = str(entry.get("component_id") or entry.get("id") or "").strip()
        if not cid:
            continue
        req = tuple(str(k) for k in entry.get("required_config_keys", []) if str(k).strip())
        parsed[cid] = ComponentSpec(
            component_id=cid,
            domain=str(entry.get("domain") or "general"),
            title=str(entry.get("title") or cid),
            implemented=bool(entry.get("implemented", True)),
            required_config_keys=req,
            provisional=provisional,
        )
    return parsed


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_contract(repo_path: Path | str | None = None) -> WebsiteContract:
    """Inspect ``prototech-content`` for authoritative contract files, or fall back to a provisional contract.

    A contract is marked ``verified=True`` only when ``repo_path`` exists and supplies at least:
    - ``AGENTS.md``
    - ``CONTENT_PUBLISHING_GUIDE.md``
    - a supported lab component registry JSON
    - at least one content schema JSON (article, lab, quiz, or course)
    """
    if not repo_path:
        return WebsiteContract(
            verified=False,
            status="provisional_unverified",
            repo_path=None,
            missing_files=("AGENTS.md", "CONTENT_PUBLISHING_GUIDE.md", "lab-component-registry", "schemas"),
            notes=(
                "prototech-content repository path is not configured; using provisional local contract.",
                "Remote publishing is disabled until prototech-content contract files are loaded and verified.",
            ),
        )

    root = Path(repo_path).expanduser().resolve()
    if not root.is_dir():
        return WebsiteContract(
            verified=False,
            status="provisional_unverified",
            repo_path=root,
            missing_files=("repo_directory", "AGENTS.md", "CONTENT_PUBLISHING_GUIDE.md"),
            notes=(f"Configured prototech-content path does not exist yet: {root}",),
        )

    discovered: dict[str, str] = {}
    missing: list[str] = []

    agents_md = _find_first(root, ("AGENTS.md", "docs/AGENTS.md"))
    if agents_md:
        discovered["agents_md"] = str(agents_md.relative_to(root))
    else:
        missing.append("AGENTS.md")

    guide_md = _find_first(root, ("CONTENT_PUBLISHING_GUIDE.md", "docs/CONTENT_PUBLISHING_GUIDE.md"))
    if guide_md:
        discovered["publishing_guide"] = str(guide_md.relative_to(root))
    else:
        missing.append("CONTENT_PUBLISHING_GUIDE.md")

    registry_file = _find_first(
        root,
        (
            "schemas/lab-components.json",
            "schemas/components.json",
            "registry/lab-components.json",
            "labs/components.json",
            "content/labs/components.json",
        ),
    )
    components: dict[str, ComponentSpec] = {}
    if registry_file:
        discovered["lab_component_registry"] = str(registry_file.relative_to(root))
        components = _parse_components_registry(_load_json(registry_file), provisional=False)
    else:
        missing.append("lab-component-registry")

    schema_candidates = {
        "article": ("schemas/article.schema.json", "contracts/article.schema.json", "content/schemas/article.schema.json"),
        "lab": ("schemas/lab.schema.json", "contracts/lab.schema.json", "content/schemas/lab.schema.json"),
        "quiz": ("schemas/quiz.schema.json", "contracts/quiz.schema.json", "content/schemas/quiz.schema.json"),
        "course": ("schemas/course.schema.json", "contracts/course.schema.json", "content/schemas/course.schema.json"),
    }
    schemas: dict[str, dict[str, Any]] = {}
    for name, cands in schema_candidates.items():
        found = _find_first(root, cands)
        if found:
            discovered[f"schema_{name}"] = str(found.relative_to(root))
            raw = _load_json(found)
            if isinstance(raw, dict):
                schemas[name] = raw
    if not schemas:
        missing.append("schemas")

    paths_cfg = ContractPaths()
    contract_meta = _find_first(root, ("contract.json", "schemas/contract.json", "content/contract.json"))
    allowed_qtypes = PROVISIONAL_QUESTION_TYPES
    required_article_fields: tuple[str, ...] = (
        "id",
        "slug",
        "title",
        "description",
        "language",
        "status",
        "episode_id",
        "course_id",
        "youtube",
        "github",
    )
    if contract_meta:
        discovered["contract_meta"] = str(contract_meta.relative_to(root))
        meta = _load_json(contract_meta)
        if isinstance(meta, dict):
            p = meta.get("paths", {})
            if isinstance(p, dict):
                paths_cfg = ContractPaths(
                    articles_dir=str(p.get("articles_dir", paths_cfg.articles_dir)),
                    courses_dir=str(p.get("courses_dir", paths_cfg.courses_dir)),
                    labs_dir=str(p.get("labs_dir", paths_cfg.labs_dir)),
                    quizzes_dir=str(p.get("quizzes_dir", paths_cfg.quizzes_dir)),
                    component_requests_dir=str(p.get("component_requests_dir", paths_cfg.component_requests_dir)),
                    assets_dir=str(p.get("assets_dir", paths_cfg.assets_dir)),
                )
            if isinstance(meta.get("allowed_question_types"), list) and meta["allowed_question_types"]:
                allowed_qtypes = tuple(str(x) for x in meta["allowed_question_types"])
            if isinstance(meta.get("required_article_fields"), list) and meta["required_article_fields"]:
                required_article_fields = tuple(str(x) for x in meta["required_article_fields"])
    if "article" in schemas and isinstance(schemas["article"].get("required"), list):
        required_article_fields = tuple(str(x) for x in schemas["article"]["required"])

    verified = not missing
    notes = (
        ("Authoritative prototech-content contract verified.",)
        if verified
        else (
            f"Incomplete prototech-content contract at {root}; missing: {', '.join(missing)}.",
            "Remote publishing stays blocked until all authoritative contract files exist.",
        )
    )
    return WebsiteContract(
        verified=verified,
        status="verified" if verified else "provisional_unverified",
        repo_path=root,
        discovered_files=discovered,
        missing_files=tuple(missing),
        paths=paths_cfg,
        supported_components=components,
        allowed_question_types=allowed_qtypes,
        required_article_fields=required_article_fields,
        schemas=schemas,
        notes=notes,
    )
