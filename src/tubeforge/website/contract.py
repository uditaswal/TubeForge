"""Authoritative ``prototech-content`` repository contract loader with provisional local fallback.

Validates that a configured ``prototech-content`` checkout supplies real, non-empty authoritative
documentation (``AGENTS.md``, ``CONTENT_PUBLISHING_GUIDE.md``), all four JSON Schema Draft 2020-12
files (``article``, ``course``, ``lab``, ``quiz``), and at least one declared interactive lab
component (either in ``schemas/lab.schema.json`` ``properties.component.enum`` or in a non-empty
component registry JSON). Missing, empty, or structurally invalid contract files keep
``verified=False`` so remote publishing stays hard-blocked.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator


# Provisional built-in schemas mirroring prototech-content v1 so offline local bundles are
# schema-compatible while contract.verified stays strictly False until a real checkout is verified.
PROVISIONAL_SCHEMAS: dict[str, dict[str, Any]] = {
    "article": {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "properties": {
            "schema": {"const": 1},
            "id": {"type": "string", "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$"},
            "slug": {"type": "string", "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$"},
            "title": {"type": "string", "minLength": 1},
            "description": {"type": "string", "minLength": 1},
            "status": {"enum": ["draft", "published"]},
            "publishAt": {"type": "string", "format": "date-time"},
            "updatedAt": {"type": "string", "format": "date-time"},
            "category": {"type": "string", "minLength": 1},
            "tags": {"type": "array", "items": {"type": "string", "minLength": 1}},
            "videoId": {"type": "string", "pattern": "^[A-Za-z0-9_-]{11}$"},
            "course": {
                "type": "object",
                "properties": {
                    "id": {"type": "string", "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$"},
                    "episode": {"type": "integer", "minimum": 1},
                },
                "required": ["id", "episode"],
                "additionalProperties": False,
            },
            "github": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "label": {"type": "string", "minLength": 1},
                        "url": {"type": "string", "format": "uri", "pattern": "^https://"},
                    },
                    "required": ["label", "url"],
                    "additionalProperties": False,
                },
            },
            "related": {"type": "array", "items": {"type": "string", "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$"}},
            "cover": {"type": "string", "minLength": 1},
        },
        "required": ["schema", "id", "slug", "title", "description", "status", "publishAt", "category", "tags"],
        "additionalProperties": False,
    },
    "course": {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "properties": {
            "schema": {"const": 1},
            "id": {"type": "string", "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$"},
            "slug": {"type": "string", "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$"},
            "title": {"type": "string", "minLength": 1},
            "description": {"type": "string", "minLength": 1},
            "status": {"enum": ["draft", "published"]},
            "playlistId": {"type": "string", "pattern": "^[A-Za-z0-9_-]+$"},
            "thumbnail": {"type": "string", "minLength": 1},
            "prerequisites": {"type": "array", "items": {"type": "string", "minLength": 1}},
            "difficulty": {"type": "string", "minLength": 1},
            "outcomes": {"type": "array", "items": {"type": "string", "minLength": 1}},
            "github": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "label": {"type": "string", "minLength": 1},
                        "url": {"type": "string", "format": "uri", "pattern": "^https://"},
                    },
                    "required": ["label", "url"],
                    "additionalProperties": False,
                },
            },
            "episodes": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string", "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$"},
                        "number": {"type": "integer", "minimum": 1},
                        "title": {"type": "string", "minLength": 1},
                        "videoId": {"type": "string", "pattern": "^[A-Za-z0-9_-]{11}$"},
                        "article": {"type": "string", "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$"},
                        "github": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "label": {"type": "string", "minLength": 1},
                                    "url": {"type": "string", "format": "uri", "pattern": "^https://"},
                                },
                                "required": ["label", "url"],
                                "additionalProperties": False,
                            },
                        },
                        "labs": {"type": "array", "items": {"type": "string", "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$"}},
                        "quiz": {"type": "string", "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$"},
                        "exercise": {"type": "string", "minLength": 1},
                    },
                    "required": ["id", "number", "title"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["schema", "id", "slug", "title", "description", "status", "prerequisites", "difficulty", "outcomes", "episodes"],
        "additionalProperties": False,
    },
    "lab": {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "properties": {
            "schema": {"const": 1},
            "id": {"type": "string", "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$"},
            "title": {"type": "string", "minLength": 1},
            "description": {"type": "string", "minLength": 1},
            "component": {"enum": ["load-balancer", "sorting-visualizer", "binary-search"]},
            "config": {"type": "object"},
            "source": {"type": "string", "format": "uri", "pattern": "^https://"},
            "externalUrl": {"type": "string", "format": "uri", "pattern": "^https://"},
        },
        "required": ["schema", "id", "title", "description"],
        "additionalProperties": False,
        "oneOf": [
            {"required": ["component", "config"], "not": {"required": ["externalUrl"]}},
            {"required": ["externalUrl"], "not": {"anyOf": [{"required": ["component"]}, {"required": ["config"]}]}},
        ],
    },
    "quiz": {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "properties": {
            "schema": {"const": 1},
            "id": {"type": "string", "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$"},
            "title": {"type": "string", "minLength": 1},
            "questions": {
                "type": "array",
                "minItems": 1,
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string", "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$"},
                        "prompt": {"type": "string", "minLength": 1},
                        "options": {"type": "array", "items": {"type": "string", "minLength": 1}, "minItems": 2},
                        "answer": {"type": "integer", "minimum": 0},
                        "explanation": {"type": "string", "minLength": 1},
                    },
                    "required": ["id", "prompt", "options", "answer", "explanation"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["schema", "id", "title", "questions"],
        "additionalProperties": False,
    },
}

REQUIRED_SCHEMA_KINDS: tuple[str, ...] = ("article", "course", "lab", "quiz")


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
    blog_dir: str = "blog"
    courses_dir: str = "courses"
    labs_dir: str = "labs"
    quizzes_dir: str = "quizzes"
    assets_dir: str = "assets"

    def article_relpath(self, slug: str) -> str:
        return f"{self.blog_dir.rstrip('/')}/{slug}/index.md"

    def to_dict(self) -> dict[str, str]:
        return {
            "blog_dir": self.blog_dir,
            "courses_dir": self.courses_dir,
            "labs_dir": self.labs_dir,
            "quizzes_dir": self.quizzes_dir,
            "assets_dir": self.assets_dir,
        }


@dataclass(frozen=True)
class WebsiteContract:
    """Loaded contract for ``prototech-content``."""

    verified: bool
    status: str  # "verified" | "provisional_unverified"
    repo_path: Path | None
    fingerprint: str
    discovered_files: dict[str, str] = field(default_factory=dict)
    missing_files: tuple[str, ...] = ()
    invalid_files: tuple[str, ...] = ()
    paths: ContractPaths = field(default_factory=ContractPaths)
    supported_components: dict[str, ComponentSpec] = field(default_factory=dict)
    schemas: dict[str, dict[str, Any]] = field(default_factory=dict)
    notes: tuple[str, ...] = ()

    def is_component_supported(self, component_id: str) -> bool:
        if not self.verified:
            return False
        spec = self.supported_components.get(component_id)
        return bool(spec and spec.implemented)

    def component_spec(self, component_id: str) -> ComponentSpec | None:
        return self.supported_components.get(component_id)

    def to_summary(self) -> dict[str, Any]:
        return {
            "verified": self.verified,
            "status": self.status,
            "repo_path": str(self.repo_path) if self.repo_path else None,
            "fingerprint": self.fingerprint,
            "discovered_files": dict(self.discovered_files),
            "missing_files": list(self.missing_files),
            "invalid_files": list(self.invalid_files),
            "paths": self.paths.to_dict(),
            "supported_components": sorted(
                cid for cid, spec in self.supported_components.items() if spec.implemented and self.verified
            ),
            "known_components": sorted(self.supported_components),
            "schemas_loaded": sorted(self.schemas),
            "notes": list(self.notes),
        }


def _find_first(root: Path, candidates: tuple[str, ...]) -> Path | None:
    for rel in candidates:
        path = root / rel
        if path.is_file() and not path.is_symlink():
            return path
    return None


def _is_nonempty_text(path: Path, min_chars: int = 20) -> bool:
    try:
        return len(path.read_text(encoding="utf-8").strip()) >= min_chars
    except OSError:
        return False


def _validate_schema_object(kind: str, raw: Any) -> str | None:
    """Ensure a loaded schema is a real, non-empty Draft 2020-12 object schema."""
    if not isinstance(raw, dict):
        return f"schema_{kind}: JSON root must be an object"
    props = raw.get("properties")
    req = raw.get("required")
    if not isinstance(props, dict) or not props:
        return f"schema_{kind}: schema must declare non-empty 'properties'"
    if not isinstance(req, list) or not req:
        return f"schema_{kind}: schema must declare non-empty 'required'"
    try:
        Draft202012Validator.check_schema(raw)
    except Exception as exc:
        return f"schema_{kind}: invalid JSON Schema ({exc})"
    return None


def _extract_components_from_lab_schema(lab_schema: dict[str, Any]) -> dict[str, ComponentSpec]:
    """Read supported components and required config keys from ``schemas/lab.schema.json``."""
    parsed: dict[str, ComponentSpec] = {}
    comp_prop = (lab_schema.get("properties") or {}).get("component") or {}
    enum_vals = comp_prop.get("enum") if isinstance(comp_prop, dict) else None
    if not isinstance(enum_vals, list):
        return parsed

    req_by_comp: dict[str, tuple[str, ...]] = {}
    for rule in lab_schema.get("allOf") or []:
        if not isinstance(rule, dict):
            continue
        cond_comp = (((rule.get("if") or {}).get("properties") or {}).get("component") or {}).get("const")
        then_cfg = (((rule.get("then") or {}).get("properties") or {}).get("config") or {})
        if isinstance(cond_comp, str) and isinstance(then_cfg, dict):
            req = tuple(str(k) for k in then_cfg.get("required") or [] if str(k).strip())
            req_by_comp[cond_comp] = req

    for cid in enum_vals:
        if isinstance(cid, str) and cid.strip():
            clean = cid.strip()
            parsed[clean] = ComponentSpec(
                component_id=clean,
                domain="general",
                title=clean,
                implemented=True,
                required_config_keys=req_by_comp.get(clean, ()),
                provisional=False,
            )
    return parsed


def _parse_components_registry(raw: Any) -> dict[str, ComponentSpec]:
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
            provisional=False,
        )
    return parsed


def _contract_fingerprint(status: str, payloads: dict[str, str]) -> str:
    h = hashlib.sha256()
    h.update(status.encode("utf-8"))
    for key in sorted(payloads):
        h.update(b"\0")
        h.update(key.encode("utf-8"))
        h.update(b"\0")
        h.update(payloads[key].encode("utf-8"))
    return h.hexdigest()


def _provisional_contract(
    *,
    repo_path: Path | None,
    discovered: dict[str, str] | None = None,
    missing: tuple[str, ...] = (),
    invalid: tuple[str, ...] = (),
    notes: tuple[str, ...] = (),
) -> WebsiteContract:
    fp_payload = {k: json.dumps(v, sort_keys=True) for k, v in PROVISIONAL_SCHEMAS.items()}
    return WebsiteContract(
        verified=False,
        status="provisional_unverified",
        repo_path=repo_path,
        fingerprint=_contract_fingerprint("provisional_unverified", fp_payload),
        discovered_files=discovered or {},
        missing_files=missing,
        invalid_files=invalid,
        paths=ContractPaths(),
        supported_components={},
        schemas=dict(PROVISIONAL_SCHEMAS),
        notes=notes,
    )


def load_contract(repo_path: Path | str | None = None) -> WebsiteContract:
    """Inspect a local ``prototech-content`` checkout for complete, valid contract files.

    Returns ``verified=True`` ONLY when ALL of the following hold:
    - Non-empty ``AGENTS.md`` and ``CONTENT_PUBLISHING_GUIDE.md`` exist.
    - All four schemas (``article``, ``course``, ``lab``, ``quiz``) exist and are valid, non-empty
      Draft 2020-12 JSON Schema objects with ``properties`` and ``required``.
    - At least one interactive lab component is declared in ``schemas/lab.schema.json``
      (``properties.component.enum``) or in a non-empty component registry JSON.
    """
    if not repo_path:
        return _provisional_contract(
            repo_path=None,
            missing=("AGENTS.md", "CONTENT_PUBLISHING_GUIDE.md", "schemas/article.schema.json",
                     "schemas/course.schema.json", "schemas/lab.schema.json", "schemas/quiz.schema.json",
                     "lab-component-registry"),
            notes=(
                "prototech-content repository path is not configured; using provisional local contract.",
                "Remote publishing is disabled until a local prototech-content checkout is verified.",
            ),
        )

    root = Path(repo_path).expanduser().resolve()
    if not root.is_dir():
        return _provisional_contract(
            repo_path=root,
            missing=("repo_directory", "AGENTS.md", "CONTENT_PUBLISHING_GUIDE.md"),
            notes=(f"Configured prototech-content path does not exist yet: {root}",),
        )

    discovered: dict[str, str] = {}
    missing: list[str] = []
    invalid: list[str] = []
    fp_payload: dict[str, str] = {}

    agents_md = _find_first(root, ("AGENTS.md", "docs/AGENTS.md"))
    if not agents_md:
        missing.append("AGENTS.md")
    elif not _is_nonempty_text(agents_md):
        invalid.append("AGENTS.md: file is empty or too short")
    else:
        rel = str(agents_md.relative_to(root))
        discovered["agents_md"] = rel
        fp_payload[rel] = agents_md.read_text(encoding="utf-8")

    guide_md = _find_first(root, ("CONTENT_PUBLISHING_GUIDE.md", "docs/CONTENT_PUBLISHING_GUIDE.md"))
    if not guide_md:
        missing.append("CONTENT_PUBLISHING_GUIDE.md")
    elif not _is_nonempty_text(guide_md):
        invalid.append("CONTENT_PUBLISHING_GUIDE.md: file is empty or too short")
    else:
        rel = str(guide_md.relative_to(root))
        discovered["publishing_guide"] = rel
        fp_payload[rel] = guide_md.read_text(encoding="utf-8")

    schemas: dict[str, dict[str, Any]] = {}
    for kind in REQUIRED_SCHEMA_KINDS:
        found = _find_first(root, (f"schemas/{kind}.schema.json", f"contracts/{kind}.schema.json"))
        if not found:
            missing.append(f"schemas/{kind}.schema.json")
            continue
        rel = str(found.relative_to(root))
        try:
            text = found.read_text(encoding="utf-8")
            raw = json.loads(text)
        except (OSError, json.JSONDecodeError) as exc:
            invalid.append(f"{rel}: unreadable JSON ({exc})")
            continue
        err = _validate_schema_object(kind, raw)
        if err:
            invalid.append(err)
            continue
        discovered[f"schema_{kind}"] = rel
        schemas[kind] = raw
        fp_payload[rel] = text

    components: dict[str, ComponentSpec] = {}
    if "lab" in schemas:
        components.update(_extract_components_from_lab_schema(schemas["lab"]))

    registry_file = _find_first(
        root,
        ("schemas/lab-components.json", "schemas/components.json", "registry/lab-components.json", "labs/components.json"),
    )
    if registry_file:
        rel = str(registry_file.relative_to(root))
        try:
            text = registry_file.read_text(encoding="utf-8")
            parsed_reg = _parse_components_registry(json.loads(text))
        except (OSError, json.JSONDecodeError) as exc:
            invalid.append(f"{rel}: unreadable JSON ({exc})")
            parsed_reg = {}
        if parsed_reg:
            discovered["lab_component_registry"] = rel
            components.update(parsed_reg)
            fp_payload[rel] = text
        elif not components:
            invalid.append(f"{rel}: component registry is empty")

    if not components:
        missing.append("lab-component-registry")

    validator_script = _find_first(root, ("tools/validate.mjs",))
    if validator_script:
        discovered["validator_script"] = str(validator_script.relative_to(root))

    if missing or invalid:
        reasons = []
        if missing:
            reasons.append(f"missing: {', '.join(missing)}")
        if invalid:
            reasons.append(f"invalid: {'; '.join(invalid)}")
        return _provisional_contract(
            repo_path=root,
            discovered=discovered,
            missing=tuple(missing),
            invalid=tuple(invalid),
            notes=(
                f"Incomplete or invalid prototech-content contract at {root} ({' | '.join(reasons)}).",
                "Remote publishing stays blocked until all authoritative contract files are valid.",
            ),
        )

    return WebsiteContract(
        verified=True,
        status="verified",
        repo_path=root,
        fingerprint=_contract_fingerprint("verified", fp_payload),
        discovered_files=discovered,
        missing_files=(),
        invalid_files=(),
        paths=ContractPaths(),
        supported_components=components,
        schemas=schemas,
        notes=("Authoritative prototech-content contract verified (docs, 4 Draft 2020-12 schemas, component registry).",),
    )
