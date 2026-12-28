"""Authoritative ``prototech-content`` repository contract loader with provisional local fallback.

Validates that a configured ``prototech-content`` checkout supplies real, non-empty authoritative
documentation (``AGENTS.md``, ``CONTENT_PUBLISHING_GUIDE.md``), all four JSON Schema Draft 2020-12
files (``article``, ``course``, ``lab``, ``quiz``) matching our trusted structural baseline (so a
hostile or weakened schema cannot drop constraints while keeping property names), and strictly typed
usable interactive lab components from the approved set.
"""
from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

DRAFT_2020_12_URI = "https://json-schema.org/draft/2020-12/schema"
APPROVED_LAB_COMPONENTS: frozenset[str] = frozenset({"load-balancer", "sorting-visualizer", "binary-search"})

# Exact trusted baseline mirroring prototech-content (3d08458) Draft 2020-12 schemas.
PROVISIONAL_SCHEMAS: dict[str, dict[str, Any]] = {
    "article": {
        "type": "object",
        "properties": {
            "schema": {"const": 1},
            "id": {"type": "string", "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$", "maxLength": 200},
            "slug": {"type": "string", "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$", "maxLength": 200},
            "title": {"type": "string", "minLength": 1, "maxLength": 200},
            "description": {"type": "string", "minLength": 1, "maxLength": 500},
            "status": {"enum": ["draft", "published"]},
            "publishAt": {"type": "string", "format": "date-time", "maxLength": 200},
            "updatedAt": {"type": "string", "format": "date-time", "maxLength": 200},
            "category": {"type": "string", "minLength": 1, "maxLength": 200},
            "tags": {
                "type": "array",
                "items": {"type": "string", "minLength": 1, "maxLength": 200},
                "maxItems": 10,
            },
            "videoId": {"type": "string", "pattern": "^[A-Za-z0-9_-]{11}$", "maxLength": 200},
            "course": {
                "type": "object",
                "properties": {
                    "id": {"type": "string", "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$", "maxLength": 200},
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
                        "label": {"type": "string", "minLength": 1, "maxLength": 200},
                        "url": {
                            "type": "string",
                            "format": "uri",
                            "pattern": "^https://(github\\.com|gist\\.github\\.com)/[^\\\\@\\s]*$",
                            "maxLength": 500,
                        },
                    },
                    "required": ["label", "url"],
                    "additionalProperties": False,
                },
                "maxItems": 10,
            },
            "related": {
                "type": "array",
                "items": {"type": "string", "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$", "maxLength": 200},
                "maxItems": 10,
            },
            "cover": {"type": "string", "minLength": 1, "maxLength": 200},
        },
        "required": ["schema", "id", "slug", "title", "description", "status", "publishAt", "category", "tags"],
        "additionalProperties": False,
        "$schema": DRAFT_2020_12_URI,
    },
    "course": {
        "type": "object",
        "properties": {
            "schema": {"const": 1},
            "id": {"type": "string", "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$", "maxLength": 200},
            "slug": {"type": "string", "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$", "maxLength": 200},
            "title": {"type": "string", "minLength": 1, "maxLength": 200},
            "description": {"type": "string", "minLength": 1, "maxLength": 500},
            "status": {"enum": ["draft", "published"]},
            "playlistId": {"type": "string", "pattern": "^[A-Za-z0-9_-]+$", "maxLength": 200},
            "thumbnail": {"type": "string", "minLength": 1, "maxLength": 200},
            "prerequisites": {
                "type": "array",
                "items": {"type": "string", "minLength": 1, "maxLength": 200},
                "maxItems": 20,
            },
            "difficulty": {"type": "string", "minLength": 1, "maxLength": 200},
            "outcomes": {
                "type": "array",
                "items": {"type": "string", "minLength": 1, "maxLength": 200},
                "maxItems": 20,
            },
            "github": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "label": {"type": "string", "minLength": 1, "maxLength": 200},
                        "url": {
                            "type": "string",
                            "format": "uri",
                            "pattern": "^https://(github\\.com|gist\\.github\\.com)/[^\\\\@\\s]*$",
                            "maxLength": 500,
                        },
                    },
                    "required": ["label", "url"],
                    "additionalProperties": False,
                },
                "maxItems": 10,
            },
            "episodes": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string", "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$", "maxLength": 200},
                        "number": {"type": "integer", "minimum": 1},
                        "title": {"type": "string", "minLength": 1, "maxLength": 200},
                        "videoId": {"type": "string", "pattern": "^[A-Za-z0-9_-]{11}$", "maxLength": 200},
                        "article": {"type": "string", "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$", "maxLength": 200},
                        "github": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "label": {"type": "string", "minLength": 1, "maxLength": 200},
                                    "url": {
                                        "type": "string",
                                        "format": "uri",
                                        "pattern": "^https://(github\\.com|gist\\.github\\.com)/[^\\\\@\\s]*$",
                                        "maxLength": 500,
                                    },
                                },
                                "required": ["label", "url"],
                                "additionalProperties": False,
                            },
                            "maxItems": 10,
                        },
                        "labs": {
                            "type": "array",
                            "items": {"type": "string", "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$", "maxLength": 200},
                            "maxItems": 5,
                        },
                        "quiz": {"type": "string", "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$", "maxLength": 200},
                        "exercise": {"type": "string", "minLength": 1, "maxLength": 2000},
                    },
                    "required": ["id", "number", "title"],
                    "additionalProperties": False,
                },
                "maxItems": 100,
            },
        },
        "required": ["schema", "id", "slug", "title", "description", "status", "prerequisites", "difficulty", "outcomes", "episodes"],
        "additionalProperties": False,
        "$schema": DRAFT_2020_12_URI,
    },
    "lab": {
        "type": "object",
        "properties": {
            "schema": {"const": 1},
            "id": {"type": "string", "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$", "maxLength": 200},
            "title": {"type": "string", "minLength": 1, "maxLength": 200},
            "description": {"type": "string", "minLength": 1, "maxLength": 500},
            "component": {"enum": ["load-balancer", "sorting-visualizer", "binary-search"]},
            "config": {"type": "object"},
            "source": {
                "type": "string",
                "format": "uri",
                "pattern": "^https://(github\\.com|gist\\.github\\.com)/[^\\\\@\\s]*$",
                "maxLength": 500,
            },
            "externalUrl": {
                "type": "string",
                "format": "uri",
                "pattern": "^https://[^\\\\@\\s/]+(/[^\\\\\\s]*)?$",
                "maxLength": 500,
            },
        },
        "required": ["schema", "id", "title", "description"],
        "additionalProperties": False,
        "oneOf": [
            {"required": ["component", "config"], "not": {"required": ["externalUrl"]}},
            {"required": ["externalUrl"], "not": {"anyOf": [{"required": ["component"]}, {"required": ["config"]}]}},
        ],
        "allOf": [
            {
                "if": {"properties": {"component": {"const": "load-balancer"}}, "required": ["component"]},
                "then": {
                    "properties": {
                        "config": {
                            "type": "object",
                            "properties": {
                                "algorithm": {"enum": ["round-robin", "least-connections", "random", "weighted-round-robin", "ip-hash"]},
                                "servers": {
                                    "type": "array",
                                    "items": {
                                        "type": "object",
                                        "properties": {
                                            "name": {"type": "string", "minLength": 1, "maxLength": 200},
                                            "weight": {"type": "integer", "minimum": 1, "maximum": 10},
                                            "latencyMs": {"type": "integer", "minimum": 1, "maximum": 10000},
                                        },
                                        "required": ["name", "weight", "latencyMs"],
                                        "additionalProperties": False,
                                    },
                                    "minItems": 1,
                                    "maxItems": 10,
                                },
                                "requestsPerSecond": {"type": "integer", "minimum": 1, "maximum": 50},
                            },
                            "required": ["algorithm", "servers", "requestsPerSecond"],
                            "additionalProperties": False,
                        }
                    }
                },
            },
            {
                "if": {"properties": {"component": {"const": "sorting-visualizer"}}, "required": ["component"]},
                "then": {
                    "properties": {
                        "config": {
                            "type": "object",
                            "properties": {
                                "algorithm": {"enum": ["bubble", "insertion", "selection", "merge", "quick"]},
                                "values": {
                                    "type": "array",
                                    "items": {"type": "integer", "minimum": 1, "maximum": 999},
                                    "minItems": 2,
                                    "maxItems": 40,
                                },
                            },
                            "required": ["algorithm", "values"],
                            "additionalProperties": False,
                        }
                    }
                },
            },
            {
                "if": {"properties": {"component": {"const": "binary-search"}}, "required": ["component"]},
                "then": {
                    "properties": {
                        "config": {
                            "type": "object",
                            "properties": {
                                "values": {
                                    "type": "array",
                                    "items": {"type": "integer", "minimum": -1000000, "maximum": 1000000},
                                    "minItems": 2,
                                    "maxItems": 64,
                                },
                                "target": {"type": "integer"},
                            },
                            "required": ["values", "target"],
                            "additionalProperties": False,
                        }
                    }
                },
            },
        ],
        "$schema": DRAFT_2020_12_URI,
    },
    "quiz": {
        "type": "object",
        "properties": {
            "schema": {"const": 1},
            "id": {"type": "string", "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$", "maxLength": 200},
            "title": {"type": "string", "minLength": 1, "maxLength": 200},
            "questions": {
                "type": "array",
                "minItems": 1,
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string", "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$", "maxLength": 200},
                        "prompt": {"type": "string", "minLength": 1, "maxLength": 1000},
                        "options": {
                            "type": "array",
                            "items": {"type": "string", "minLength": 1, "maxLength": 200},
                            "minItems": 2,
                            "maxItems": 8,
                            "uniqueItems": True,
                        },
                        "answer": {"type": "integer", "minimum": 0},
                        "explanation": {"type": "string", "minLength": 1, "maxLength": 2000},
                    },
                    "required": ["id", "prompt", "options", "answer", "explanation"],
                    "additionalProperties": False,
                },
                "maxItems": 30,
            },
        },
        "required": ["schema", "id", "title", "questions"],
        "additionalProperties": False,
        "$schema": DRAFT_2020_12_URI,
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
        if not self.verified or component_id not in APPROVED_LAB_COMPONENTS:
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
                cid
                for cid, spec in self.supported_components.items()
                if spec.implemented and self.verified and cid in APPROVED_LAB_COMPONENTS
            ),
            "known_components": sorted(self.supported_components),
            "schemas_loaded": sorted(self.schemas),
            "notes": list(self.notes),
        }


def _find_first(root: Path, candidates: tuple[str, ...]) -> Path | None:
    root_resolved = root.resolve()
    for rel in candidates:
        cursor = root_resolved
        symlinked = False
        for part in Path(rel).parts:
            cursor = cursor / part
            if cursor.is_symlink():
                symlinked = True
                break
        if symlinked:
            continue
        if cursor.is_file() and cursor.resolve().is_relative_to(root_resolved):
            return cursor
    return None


def _is_nonempty_text(path: Path, min_chars: int = 20) -> bool:
    try:
        return len(path.read_text(encoding="utf-8").strip()) >= min_chars
    except (OSError, UnicodeDecodeError):
        return False


def _canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=True, separators=(",", ":"))


def _validate_schema_object(kind: str, raw: Any) -> str | None:
    """Validate Draft 2020-12 dialect AND exact structural parity against the trusted baseline.

    Prevents a hostile or tampered content checkout from weakening required fields, limits,
    GitHub host regexes, quiz uniqueness, or lab component rules.
    """
    if not isinstance(raw, dict):
        return f"schema_{kind}: JSON root must be an object"
    if raw.get("$schema") != DRAFT_2020_12_URI:
        return f"schema_{kind}: unsupported $schema dialect {raw.get('$schema')!r} (expected {DRAFT_2020_12_URI})"
    if raw.get("type") != "object" or raw.get("additionalProperties") is not False:
        return f"schema_{kind}: schema must be a closed object (additionalProperties=false)"
    try:
        Draft202012Validator.check_schema(raw)
    except Exception as exc:
        return f"schema_{kind}: invalid JSON Schema ({exc})"

    baseline = PROVISIONAL_SCHEMAS[kind]
    if kind != "lab":
        if _canonical_json(raw) != _canonical_json(baseline):
            return f"schema_{kind}: schema does not match trusted prototech-content structural baseline"
        return None

    # For lab.schema.json, enforce exact baseline parity on everything; allow component.enum to be a
    # non-empty subset of APPROVED_LAB_COMPONENTS (strictly strings, no unapproved IDs).
    comp_prop = (raw.get("properties") or {}).get("component")
    if not isinstance(comp_prop, dict) or not isinstance(comp_prop.get("enum"), list):
        return "schema_lab: properties.component.enum must be a list"
    enum_vals = comp_prop["enum"]
    if not all(isinstance(c, str) and c in APPROVED_LAB_COMPONENTS for c in enum_vals):
        return f"schema_lab: component enum contains unapproved or non-string component IDs: {enum_vals!r}"
    if len(set(enum_vals)) != len(enum_vals):
        return "schema_lab: duplicate component IDs in properties.component.enum"

    normalized_raw = copy.deepcopy(raw)
    normalized_raw["properties"]["component"]["enum"] = list(baseline["properties"]["component"]["enum"])
    if _canonical_json(normalized_raw) != _canonical_json(baseline):
        return "schema_lab: lab schema constraints/rules do not match trusted prototech-content baseline"
    return None


def _extract_components_from_lab_schema(lab_schema: dict[str, Any]) -> dict[str, ComponentSpec]:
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
        then_cfg = ((rule.get("then") or {}).get("properties") or {}).get("config") or {}
        if isinstance(cond_comp, str) and isinstance(then_cfg, dict):
            req = tuple(str(k) for k in then_cfg.get("required") or [] if isinstance(k, str) and k.strip())
            req_by_comp[cond_comp] = req

    for cid in enum_vals:
        if isinstance(cid, str) and cid in APPROVED_LAB_COMPONENTS:
            parsed[cid] = ComponentSpec(
                component_id=cid,
                domain="general",
                title=cid,
                implemented=True,
                required_config_keys=req_by_comp.get(cid, ()),
                provisional=False,
            )
    return parsed


def _parse_components_registry(raw: Any) -> tuple[dict[str, ComponentSpec], list[str]]:
    """Strictly type-check a component registry JSON (rejecting non-bool ``implemented`` & unapproved IDs)."""
    errors: list[str] = []
    if isinstance(raw, dict):
        items = raw.get("components")
        if not isinstance(items, list):
            return {}, ["component registry 'components' must be a JSON array"]
    elif isinstance(raw, list):
        items = raw
    else:
        return {}, ["component registry root must be a JSON object or array"]

    parsed: dict[str, ComponentSpec] = {}
    for idx, entry in enumerate(items):
        if not isinstance(entry, dict):
            errors.append(f"component registry entry #{idx} must be a JSON object")
            continue
        raw_id = entry.get("component_id") if "component_id" in entry else entry.get("id")
        if not isinstance(raw_id, str) or not raw_id.strip():
            errors.append(f"component registry entry #{idx} has invalid component_id")
            continue
        cid = raw_id.strip()
        impl = entry.get("implemented", True)
        if type(impl) is not bool:
            errors.append(f"component registry entry '{cid}' field 'implemented' must be boolean, got {type(impl).__name__}")
            continue
        if impl and cid not in APPROVED_LAB_COMPONENTS:
            errors.append(f"component registry entry '{cid}' is not an approved website component")
            continue
        raw_req = entry.get("required_config_keys", [])
        if not isinstance(raw_req, list) or not all(isinstance(k, str) and k.strip() for k in raw_req):
            errors.append(f"component registry entry '{cid}' has invalid required_config_keys")
            continue
        domain = entry.get("domain", "general")
        title = entry.get("title", cid)
        if not isinstance(domain, str) or not isinstance(title, str):
            errors.append(f"component registry entry '{cid}' domain/title must be strings")
            continue
        parsed[cid] = ComponentSpec(
            component_id=cid,
            domain=domain,
            title=title,
            implemented=impl,
            required_config_keys=tuple(k.strip() for k in raw_req),
            provisional=False,
        )
    return parsed, errors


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
    """Inspect a local ``prototech-content`` checkout strictly as untrusted data.

    Returns ``verified=True`` ONLY when ALL of the following hold:
    - Non-empty ``AGENTS.md`` and ``CONTENT_PUBLISHING_GUIDE.md`` exist (no symlinks).
    - All four Draft 2020-12 schemas match the trusted ``prototech-content`` structural baseline.
    - Any optional component registry passes strict type checks (boolean ``implemented``, approved IDs).
    - At least one approved, usable (``implemented=True``) interactive lab component is declared.
    """
    if not repo_path:
        return _provisional_contract(
            repo_path=None,
            missing=(
                "AGENTS.md",
                "CONTENT_PUBLISHING_GUIDE.md",
                "schemas/article.schema.json",
                "schemas/course.schema.json",
                "schemas/lab.schema.json",
                "schemas/quiz.schema.json",
                "lab-component-registry",
            ),
            notes=(
                "prototech-content repository path is not configured; using provisional local contract.",
                "Remote publishing is disabled until a local prototech-content checkout is verified.",
            ),
        )

    raw_root = Path(repo_path).expanduser()
    if raw_root.is_symlink() or not raw_root.is_dir():
        return _provisional_contract(
            repo_path=raw_root,
            missing=("repo_directory", "AGENTS.md", "CONTENT_PUBLISHING_GUIDE.md"),
            notes=(f"Configured prototech-content path is missing or a symlink: {raw_root}",),
        )
    root = raw_root.resolve()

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
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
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
            parsed_reg, reg_errors = _parse_components_registry(json.loads(text))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            invalid.append(f"{rel}: unreadable JSON ({exc})")
            parsed_reg, reg_errors = {}, []
        for reg_err in reg_errors:
            invalid.append(f"{rel}: {reg_err}")
        if not reg_errors:
            if parsed_reg:
                discovered["lab_component_registry"] = rel
                components.update(parsed_reg)
                fp_payload[rel] = text
                if not any(c.implemented and c.component_id in APPROVED_LAB_COMPONENTS for c in components.values()):
                    invalid.append(f"{rel}: component registry has no usable approved (implemented=true) components")
            elif not components:
                invalid.append(f"{rel}: component registry is empty")

    usable_components = [
        cid for cid, spec in components.items() if spec.implemented and cid in APPROVED_LAB_COMPONENTS
    ]
    if not usable_components:
        if not any("component registry" in msg for msg in invalid):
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
                f"Incomplete or incompatible prototech-content contract at {root} ({' | '.join(reasons)}).",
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
        notes=("Authoritative prototech-content contract verified (docs, 4 Draft 2020-12 baseline schemas, approved components).",),
    )
