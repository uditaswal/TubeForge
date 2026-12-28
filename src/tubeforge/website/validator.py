"""Strict schema, security, TOCTOU integrity, and read-only bundle validator for ``prototech-content``.

Validates:
- Full JSON Schema Draft 2020-12 conformance for article frontmatter, labs, quizzes, and courses.
- Identifier and symlink validation BEFORE opening any derived path (blocks traversal, symlinked
  roots/ancestors/files, mismatched internal IDs, stale contract fingerprints, and inconsistent
  course-manifest-patch digests).
- Malformed JSON/YAML/UTF-8 handled cleanly as ValidationIssues (never unhandled crashes).
- Zero raw HTML (single-line or multiline tags/comments, iframe/srcdoc, script), zero MDX imports
  (including side-effect imports) or multiline expressions, zero SVG images, max 20 directives,
  and zero active/unsafe JSON strings — while preserving ``::lab``, ``::quiz``, ``::youtube``,
  Mermaid, fenced code, and LaTeX math.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator, FormatChecker

from tubeforge.website.contract import WebsiteContract
from tubeforge.website.courses import manifest_digest
from tubeforge.website.models import ContentBundle


SAFE_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MAX_DIRECTIVES_PER_ARTICLE = 20

_FORBIDDEN_PLACEHOLDERS = (
    "GITHUB_NOTES_LINK_TO_ADD",
    "VIDEO_ID_HERE",
    "TODO_LINK",
    "TBD_URL",
    "example.com/placeholder",
)

_CLICHE_FILLER = (
    "in today's fast-paced world",
    "in today's digital landscape",
    "let's dive right in",
    "buckle up",
    "game-changer",
    "unlock the power of",
)

_SECRET_PATTERNS = (
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"AIza[0-9A-Za-z\-_]{30,}"),
    re.compile(r"-----BEGIN [A-Z ]+ PRIVATE KEY-----"),
)

_DANGEROUS_STRING_PATTERNS = (
    re.compile(r"<\s*(?:script|iframe|object|embed|foreignObject)\b", re.IGNORECASE),
    re.compile(r"\bsrcdoc\s*=", re.IGNORECASE),
    re.compile(r"(?:javascript|vbscript)\s*:", re.IGNORECASE),
    re.compile(r"data\s*:\s*text/html", re.IGNORECASE),
    re.compile(r"[\s\"']on[a-z]+\s*=", re.IGNORECASE),
)

# Match single-line AND multiline opening/closing HTML tags and HTML comments
_RAW_HTML_TAG_RE = re.compile(r"<(?:!--|/?[A-Za-z][A-Za-z0-9:-]*(?:\s[^<>]*)?/?>|/?[A-Za-z][A-Za-z0-9:-]*\s*$)")
_MDX_IMPORT_EXPORT_RE = re.compile(
    r"^\s*(?:import\s+(?:['\"][^'\"]+['\"]|.+?\s+from\s+['\"][^'\"]+['\"])|export\s+(?:default|const|let|var|function|class|\{)\b)",
    re.MULTILINE,
)
_LEAF_DIRECTIVE_RE = re.compile(r"^::([a-zA-Z0-9_-]+)\{([^}]*)\}\s*$")
_ANY_DIRECTIVE_LINE_RE = re.compile(r"^:{2,3}[a-zA-Z0-9_-]+")
_MDX_EXPR_RE = re.compile(r"\{[^{}\n]*\}")
_MD_LINK_RE = re.compile(r"(?<!\!)\[[^\]]+\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
_MD_IMG_RE = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")
_ALLOWED_IMAGE_EXT_RE = re.compile(r"\.(?:png|jpe?g|webp|gif)$", re.IGNORECASE)
_YOUTUBE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_ALLOWED_LINK_RE = re.compile(r"^(?:https://|mailto:|#|/(?!/))", re.IGNORECASE)


@dataclass(frozen=True)
class ValidationIssue:
    code: str
    severity: str  # "error" | "warning"
    message: str
    location: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ValidationReport:
    ok: bool
    publishable: bool
    review_queue: bool
    contract_status: str
    contract_verified: bool
    contract_fingerprint: str = ""
    issues: list[ValidationIssue] = field(default_factory=list)

    @property
    def errors(self) -> list[ValidationIssue]:
        return [i for i in self.issues if i.severity == "error"]

    @property
    def warnings(self) -> list[ValidationIssue]:
        return [i for i in self.issues if i.severity == "warning"]

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "publishable": self.publishable,
            "review_queue": self.review_queue,
            "contract_status": self.contract_status,
            "contract_verified": self.contract_verified,
            "contract_fingerprint": self.contract_fingerprint,
            "error_count": len(self.errors),
            "warning_count": len(self.warnings),
            "issues": [i.to_dict() for i in self.issues],
        }


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_parse_frontmatter(markdown: str) -> tuple[dict[str, Any] | None, str, str | None]:
    """Parse YAML frontmatter without raising uncaught YAML errors."""
    if not markdown.startswith("---\n"):
        return None, markdown, "Article Markdown is missing YAML frontmatter."
    end = markdown.find("\n---\n", 4)
    if end == -1:
        return None, markdown, "Unterminated YAML frontmatter block."
    raw_yaml = markdown[4:end]
    body = markdown[end + 5 :]
    try:
        loaded = yaml.safe_load(raw_yaml)
    except yaml.YAMLError as exc:
        return None, body, f"Malformed YAML frontmatter: {exc}"
    if not isinstance(loaded, dict):
        return None, body, "YAML frontmatter must be a mapping."
    return loaded, body, None


def _check_balanced_code_fences(body: str) -> bool:
    fences = [line for line in body.splitlines() if line.strip().startswith("```")]
    return len(fences) % 2 == 0


def _validate_against_schema(
    kind: str,
    instance: Any,
    schema: dict[str, Any] | None,
    location: str,
    err,
) -> None:
    if not schema:
        err(f"schema.{kind}_missing", f"No JSON Schema loaded for '{kind}'.", location)
        return
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    for error in sorted(validator.iter_errors(instance), key=lambda e: list(e.absolute_path)):
        path = ".".join(str(p) for p in error.absolute_path) or "(root)"
        err(f"schema.{kind}", f"{path}: {error.message}", location)


def _walk_json_strings(obj: Any, path: str = "") -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    if isinstance(obj, str):
        found.append((path or "(root)", obj))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            found.extend(_walk_json_strings(v, f"{path}.{k}" if path else str(k)))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            found.extend(_walk_json_strings(item, f"{path}[{idx}]"))
    return found


def _scan_markdown_body(body: str, err) -> list[tuple[str, str]]:
    """Scan Markdown outside fenced code & math for raw HTML, multiline MDX, bad links, and directives."""
    directives: list[tuple[str, str]] = []
    in_fence = False
    in_math_block = False
    in_html_comment = False
    in_multiline_tag = False
    brace_depth = 0

    for lineno, line in enumerate(body.splitlines(), start=1):
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if stripped == "$$":
            in_math_block = not in_math_block
            continue
        if in_math_block:
            continue

        # Handle ongoing multiline HTML comment or multiline tag
        if in_html_comment:
            if "-->" in line:
                in_html_comment = False
            continue
        if in_multiline_tag:
            for pat in _DANGEROUS_STRING_PATTERNS:
                if pat.search(line):
                    err("security.forbidden_embed", f"Line {lineno}: disallowed active HTML attribute/content.", "article.md")
            if ">" in line:
                in_multiline_tag = False
            continue

        # Check directive lines first (legitimate ::lab / ::quiz / ::youtube)
        if _ANY_DIRECTIVE_LINE_RE.match(stripped):
            m = _LEAF_DIRECTIVE_RE.match(stripped)
            if not m:
                err("markdown.invalid_directive", f"Line {lineno}: invalid directive syntax: {stripped}", "article.md")
                continue
            name, raw_attrs = m.group(1), m.group(2).strip()
            attr_m = re.fullmatch(r'id="([^"]+)"', raw_attrs)
            if name not in {"lab", "quiz", "youtube"} or not attr_m:
                err("markdown.unsupported_directive", f"Line {lineno}: unsupported directive '{stripped}'", "article.md")
                continue
            directives.append((name, attr_m.group(1)))
            continue

        if _MDX_IMPORT_EXPORT_RE.match(line):
            err("security.mdx_import_export", f"Line {lineno}: MDX import/export statements are disallowed.", "article.md")

        # Strip inline code and inline/display math before HTML & MDX checks
        prose = re.sub(r"`[^`]+`", "", line)
        prose = re.sub(r"\$\$[^$]+\$\$", "", prose)
        prose = re.sub(r"\$[^$\n]+\$", "", prose)

        if "<!--" in prose:
            err("security.raw_html", f"Line {lineno}: raw HTML comments are disallowed in prototech-content.", "article.md")
            if "-->" not in prose:
                in_html_comment = True

        if _RAW_HTML_TAG_RE.search(prose):
            err("security.raw_html", f"Line {lineno}: raw HTML is disallowed in prototech-content.", "article.md")
            # Detect unclosed opening tag spanning multiple lines (e.g. <iframe\n srcdoc="...">)
            if re.search(r"<[A-Za-z][A-Za-z0-9:-]*(?:\s[^<>]*)?$", prose):
                in_multiline_tag = True

        for pat in _DANGEROUS_STRING_PATTERNS:
            if pat.search(prose):
                err("security.forbidden_embed", f"Line {lineno}: disallowed executable/HTML pattern.", "article.md")

        # Single-line AND multiline MDX curly-brace expression detection
        if _MDX_EXPR_RE.search(prose):
            err("security.mdx_expression", f"Line {lineno}: curly-brace MDX expression disallowed outside code/math/directives.", "article.md")
        else:
            opens = prose.count("{")
            closes = prose.count("}")
            if brace_depth > 0 or opens > 0:
                if opens > 0 and brace_depth == 0:
                    err("security.mdx_expression", f"Line {lineno}: multiline MDX expression disallowed outside code/math/directives.", "article.md")
                brace_depth = max(0, brace_depth + opens - closes)

        for lm in _MD_LINK_RE.finditer(prose):
            url = lm.group(1).strip()
            if not _ALLOWED_LINK_RE.match(url):
                err("links.invalid_scheme", f"Line {lineno}: external links must use https://, mailto:, /path, or #anchor ({url!r}).", "article.md")

        for im in _MD_IMG_RE.finditer(prose):
            img_ref = im.group(1).strip()
            if img_ref.startswith(("/", "http://", "https://", "file://")) or ".." in img_ref or "\\" in img_ref:
                err("assets.invalid_path", f"Line {lineno}: images must be repository-relative safe paths ({img_ref!r}).", "article.md")
            elif not _ALLOWED_IMAGE_EXT_RE.search(img_ref):
                err("assets.unsupported_image_type", f"Line {lineno}: only PNG, JPEG, WebP, or GIF images are accepted (SVG disallowed): {img_ref!r}.", "article.md")

    if len(directives) > MAX_DIRECTIVES_PER_ARTICLE:
        err("markdown.too_many_directives", f"Article has {len(directives)} directives; maximum allowed is {MAX_DIRECTIVES_PER_ARTICLE}.", "article.md")
    return directives


def _collect_existing_ids(
    search_roots: list[Path],
    *,
    current_episode_id: str,
    current_bundle_dir: Path | None = None,
) -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    slugs: dict[str, str] = {}
    labs: dict[str, str] = {}
    quizzes: dict[str, str] = {}
    cur_resolved = current_bundle_dir.resolve() if current_bundle_dir else None
    for root in search_roots:
        if not root.is_dir():
            continue
        for bundle_json in root.glob("*/bundle.json"):
            if bundle_json.is_symlink() or bundle_json.parent.is_symlink():
                continue
            if cur_resolved is not None and bundle_json.parent.resolve() == cur_resolved:
                continue
            try:
                data = json.loads(bundle_json.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                continue
            if not isinstance(data, dict):
                continue
            ep = str(data.get("episode_id") or "")
            if not ep or ep == current_episode_id:
                continue
            slug = str(data.get("slug") or "")
            if slug:
                slugs[slug] = ep
            for lid in data.get("lab_ids") or []:
                labs[str(lid)] = ep
            if data.get("quiz_id"):
                quizzes[str(data["quiz_id"])] = ep
    return slugs, labs, quizzes


def _validate_core(
    *,
    slug: str,
    episode_id: str,
    course_id: str,
    article_markdown: str,
    lab_manifests: list[dict[str, Any]],
    component_requests: list[dict[str, Any]],
    quiz_manifest: dict[str, Any] | None,
    course_manifest: dict[str, Any],
    contract: WebsiteContract,
    require_youtube_id: bool = False,
    existing_export_roots: list[Path] | None = None,
    current_bundle_dir: Path | None = None,
    is_authored_article: bool = True,
) -> ValidationReport:
    issues: list[ValidationIssue] = []

    def err(code: str, msg: str, loc: str = "") -> None:
        issues.append(ValidationIssue(code=code, severity="error", message=msg, location=loc))

    def warn(code: str, msg: str, loc: str = "") -> None:
        issues.append(ValidationIssue(code=code, severity="warning", message=msg, location=loc))

    fm, body, fm_err = _safe_parse_frontmatter(article_markdown)
    if fm_err or fm is None:
        err("schema.malformed_frontmatter", fm_err or "Invalid frontmatter.", "article.md")
        fm = {}
    else:
        _validate_against_schema("article", fm, contract.schemas.get("article"), "article.md", err)
        if fm.get("slug") != slug or fm.get("id") != slug:
            err("schema.slug_mismatch", "Frontmatter id/slug must match bundle slug.", "article.md")

    # Security scan on frontmatter & all JSON manifests
    json_payloads: list[tuple[str, Any]] = [
        ("article.md (frontmatter)", fm),
        ("courses", course_manifest),
        *[(f"labs/{m.get('id', idx)}.json", m) for idx, m in enumerate(lab_manifests)],
        *[(f"component-requests/{r.get('request_id', idx)}.json", r) for idx, r in enumerate(component_requests)],
    ]
    if quiz_manifest is not None:
        json_payloads.append((f"quizzes/{quiz_manifest.get('id', 'quiz')}.json", quiz_manifest))

    for loc, payload in json_payloads:
        for field_path, val in _walk_json_strings(payload):
            for pat in _DANGEROUS_STRING_PATTERNS:
                if pat.search(val):
                    err("security.forbidden_json_content", f"Disallowed active/HTML content at {field_path}.", loc)
            for pat in _SECRET_PATTERNS:
                if pat.search(val):
                    err("security.secret_detected", f"Potential secret or private key at {field_path}.", loc)
            for token in _FORBIDDEN_PLACEHOLDERS:
                if token in val:
                    err("content.placeholder", f"Unresolved placeholder '{token}' at {field_path}.", loc)

    for pat in _SECRET_PATTERNS:
        if pat.search(article_markdown):
            err("security.secret_detected", "Potential secret or private key pattern detected in article.", "article.md")
    for token in _FORBIDDEN_PLACEHOLDERS:
        if token in article_markdown:
            err("content.placeholder", f"Unresolved placeholder '{token}' found in article.", "article.md")

    # Markdown structural + security scan
    if not _check_balanced_code_fences(body):
        err("markdown.unbalanced_code_fence", "Unbalanced fenced code blocks (```) in article Markdown.", "article.md")

    directives = _scan_markdown_body(body, err)

    words = body.split()
    min_words = 120 if is_authored_article else 160
    if len(words) < min_words:
        err("markdown.too_short", f"Article body is too thin ({len(words)} words; minimum {min_words}) to stand alone.", "article.md")
    if "## " not in body:
        err("markdown.missing_headings", "Article must include structured level-2 (##) sections.", "article.md")
    if "@code {" in body or "@arch {" in body or "[pause" in body:
        err("markdown.raw_script_leak", "Raw video script markers (@code/@arch/[pause]) leaked into the article.", "article.md")
    if not is_authored_article:
        warn("editorial.synthesized_draft", "Article body was auto-synthesized without an authored article.md; review before publishing.", "article.md")

    lower_body = body.lower()
    for phrase in _CLICHE_FILLER:
        if phrase in lower_body:
            warn("editorial.cliche_phrase", f"Cliché filler phrase detected: '{phrase}'.", "article.md")

    # YouTube honesty check
    vid = fm.get("videoId")
    if vid:
        if not _YOUTUBE_ID_RE.match(str(vid)):
            err("youtube.invalid_video_id", f"Invalid YouTube videoId format: {vid!r}.", "article.md")
    elif require_youtube_id:
        err("youtube.missing_video_id", "Real 11-char YouTube videoId is required before non-draft publishing.", "article.md")
    else:
        warn("youtube.pending", "YouTube videoId is pending upload; bundle remains a local draft.", "article.md")

    # Lab manifests schema + component verification
    lab_ids: set[str] = set()
    req_by_comp = {str(r.get("component_id") or ""): r for r in component_requests}
    for lab in lab_manifests:
        lid = str(lab.get("id") or "")
        loc = f"labs/{lid or 'unknown'}.json"
        if lid in lab_ids:
            err("labs.duplicate_id", f"Duplicate lab id '{lid}' inside bundle.", loc)
        lab_ids.add(lid)
        _validate_against_schema("lab", lab, contract.schemas.get("lab"), loc, err)

        comp = lab.get("component")
        if comp:
            if not contract.is_component_supported(str(comp)):
                err("labs.unsupported_component", f"Lab '{lid}' uses unsupported component '{comp}' (use externalUrl until supported).", loc)
            cfg = lab.get("config") if isinstance(lab.get("config"), dict) else {}
            if comp == "binary-search" and isinstance(cfg.get("values"), list):
                vals = cfg["values"]
                if any(vals[i] < vals[i - 1] for i in range(1, len(vals))):
                    err("labs.unsorted_binary_search", "binary-search values must be sorted ascending.", loc)
            if comp == "load-balancer" and isinstance(cfg.get("servers"), list):
                names = [s.get("name") for s in cfg["servers"] if isinstance(s, dict)]
                if len(set(names)) != len(names):
                    err("labs.duplicate_server_names", "load-balancer server names must be unique.", loc)
        else:
            if not lab.get("externalUrl"):
                err("labs.missing_external_url", f"Lab '{lid}' without a supported component must provide externalUrl.", loc)
            else:
                warn("labs.external_fallback", f"Lab '{lid}' uses externalUrl fallback pending native website component.", loc)

    for comp_id, req in req_by_comp.items():
        warn(
            "labs.component_pending",
            f"Pending component request '{req.get('request_id')}' ({comp_id}) kept local for website development.",
            f"component-requests/{req.get('request_id')}.json",
        )

    # Quiz manifest schema + answer bounds
    quiz_id: str | None = None
    if quiz_manifest is not None:
        quiz_id = str(quiz_manifest.get("id") or "")
        qloc = f"quizzes/{quiz_id or 'quiz'}.json"
        _validate_against_schema("quiz", quiz_manifest, contract.schemas.get("quiz"), qloc, err)
        seen_qids: set[str] = set()
        for q in quiz_manifest.get("questions") or []:
            if not isinstance(q, dict):
                continue
            qid = str(q.get("id") or "")
            if qid in seen_qids:
                err("quiz.duplicate_question_id", f"Duplicate question id '{qid}'.", qloc)
            seen_qids.add(qid)
            opts = q.get("options") if isinstance(q.get("options"), list) else []
            ans = q.get("answer")
            if not isinstance(ans, int) or isinstance(ans, bool) or ans < 0 or ans >= len(opts):
                err("quiz.invalid_answer_index", f"Question '{qid}' answer index {ans!r} is out of range.", qloc)
            if len(str(q.get("explanation") or "").strip()) < 10:
                err("quiz.missing_explanation", f"Question '{qid}' requires an accurate explanation.", qloc)

    # Directive target verification
    for kind, target_id in directives:
        if kind == "lab" and target_id not in lab_ids:
            err("directives.unknown_lab", f"Article references unknown lab id '{target_id}'.", "article.md")
        elif kind == "quiz" and target_id != quiz_id:
            err("directives.unknown_quiz", f"Article references unknown quiz id '{target_id}'.", "article.md")
        elif kind == "youtube" and not _YOUTUBE_ID_RE.match(target_id):
            err("directives.invalid_youtube", f"Invalid ::youtube id '{target_id}'.", "article.md")

    # Course manifest schema + bidirectional article <-> course reference check
    _validate_against_schema("course", course_manifest, contract.schemas.get("course"), f"courses/{course_id}.json", err)
    episodes = course_manifest.get("episodes") if isinstance(course_manifest.get("episodes"), list) else []
    ep_numbers: set[int] = set()
    ep_ids: set[str] = set()
    matched_ep: dict[str, Any] | None = None
    for ep in episodes:
        if not isinstance(ep, dict):
            continue
        if "article_markdown" in ep or "body" in ep or "lesson_notes" in ep:
            err("course.duplicated_content", "Course manifest must not duplicate article or lesson notes.", f"courses/{course_id}.json")
        eid = str(ep.get("id") or "")
        num = ep.get("number")
        if eid in ep_ids:
            err("course.duplicate_episode_id", f"Duplicate episode id '{eid}' in course.", f"courses/{course_id}.json")
        ep_ids.add(eid)
        if isinstance(num, int):
            if num in ep_numbers:
                err("course.duplicate_episode_number", f"Duplicate episode number {num} in course.", f"courses/{course_id}.json")
            ep_numbers.add(num)
        if eid == episode_id:
            matched_ep = ep

    if matched_ep is None:
        err("course.episode_missing", f"Episode '{episode_id}' is missing from course '{course_id}'.", f"courses/{course_id}.json")
    else:
        if matched_ep.get("article") != slug:
            err("course.article_mismatch", f"Course episode '{episode_id}' does not point to article '{slug}'.", f"courses/{course_id}.json")
        art_course = fm.get("course") if isinstance(fm.get("course"), dict) else None
        if not art_course or art_course.get("id") != course_manifest.get("id") or art_course.get("episode") != matched_ep.get("number"):
            err("course.bidirectional_mismatch", "Article frontmatter course.{id,episode} must match course manifest episode.", "article.md")

    # Duplicate ID checks across sibling exported bundles
    if existing_export_roots:
        ex_slugs, ex_labs, ex_quizzes = _collect_existing_ids(
            existing_export_roots,
            current_episode_id=episode_id,
            current_bundle_dir=current_bundle_dir,
        )
        if slug in ex_slugs:
            err("duplicate.slug", f"Slug '{slug}' is already used by episode '{ex_slugs[slug]}'.", "bundle")
        for lid in lab_ids:
            if lid in ex_labs:
                err("duplicate.lab_id", f"Lab ID '{lid}' is already used by episode '{ex_labs[lid]}'.", "labs")
        if quiz_id and quiz_id in ex_quizzes:
            err("duplicate.quiz_id", f"Quiz ID '{quiz_id}' is already used by episode '{ex_quizzes[quiz_id]}'.", "quizzes")

    if not contract.verified:
        warn("contract.unverified", "prototech-content repository contract is provisional/unverified; remote publish stays disabled.", "contract")

    ok = not any(i.severity == "error" for i in issues)
    publishable = ok and contract.verified and (bool(vid) or not require_youtube_id)
    return ValidationReport(
        ok=ok,
        publishable=publishable,
        review_queue=not ok,
        contract_status=contract.status,
        contract_verified=contract.verified,
        contract_fingerprint=contract.fingerprint,
        issues=issues,
    )


def validate_bundle(
    bundle: ContentBundle,
    contract: WebsiteContract,
    *,
    require_youtube_id: bool = False,
    existing_export_roots: list[Path] | None = None,
    current_bundle_dir: Path | None = None,
) -> ValidationReport:
    """Validate an in-memory ``ContentBundle`` against ``contract``."""
    return _validate_core(
        slug=bundle.slug,
        episode_id=bundle.episode_id,
        course_id=bundle.course_id,
        article_markdown=bundle.article_markdown,
        lab_manifests=[lab.to_manifest_dict() for lab in bundle.labs],
        component_requests=[req.to_dict() for req in bundle.component_requests],
        quiz_manifest=bundle.quiz.to_dict() if bundle.quiz else None,
        course_manifest=bundle.course_manifest,
        contract=contract,
        require_youtube_id=require_youtube_id,
        existing_export_roots=existing_export_roots,
        current_bundle_dir=current_bundle_dir,
        is_authored_article=bundle.is_authored_article,
    )


def _is_valid_identifier(value: Any) -> bool:
    return isinstance(value, str) and bool(SAFE_SLUG_RE.fullmatch(value)) and len(value) <= 200


def _has_symlink_component(root: Path, rel: str) -> bool:
    cursor = root
    for part in Path(rel).parts:
        cursor = cursor / part
        if cursor.is_symlink():
            return True
    return False


def validate_bundle_dir_with_bytes(
    bundle_dir: Path,
    contract: WebsiteContract,
    *,
    require_youtube_id: bool = False,
    verify_hashes: bool = True,
    verify_contract_match: bool = False,
) -> tuple[ValidationReport, dict[str, bytes]]:
    """Read-only validation returning ``(report, approved_bytes)`` bound to exact read bytes.

    Validates bundle root symlinks and every metadata identifier BEFORE opening any derived path.
    Handles malformed JSON/YAML/UTF-8 as clean ``ValidationIssue`` errors. Never mutates disk.
    """
    issues: list[ValidationIssue] = []
    approved_bytes: dict[str, bytes] = {}

    def err(code: str, msg: str, loc: str = "") -> None:
        issues.append(ValidationIssue(code=code, severity="error", message=msg, location=loc))

    def fail_report() -> tuple[ValidationReport, dict[str, bytes]]:
        return (
            ValidationReport(
                ok=False,
                publishable=False,
                review_queue=True,
                contract_status=contract.status,
                contract_verified=contract.verified,
                contract_fingerprint=contract.fingerprint,
                issues=issues,
            ),
            {},
        )

    raw_dir = Path(os.path.abspath(str(bundle_dir)))
    if raw_dir.is_symlink() or not raw_dir.is_dir():
        err("integrity.symlink_or_missing_root", f"Bundle directory is missing or a symlink: {bundle_dir}", "bundle")
        return fail_report()
    # Reject symlinked bundle_dir parent (e.g. export_root symlink escape) only if bundle itself is a symlink;
    # note tubeforge-dev/data itself is a project symlink to ../Youtube_Video_Producer/data, so check
    # bundle_dir itself and every child path beneath bundle_dir strictly for symlinks.
    bundle_root = raw_dir.resolve()

    meta_path = bundle_root / "bundle.json"
    if meta_path.is_symlink() or not meta_path.is_file():
        err("integrity.missing_bundle_json", "bundle.json is missing or a symlink.", "bundle.json")
        return fail_report()

    try:
        meta_raw = meta_path.read_bytes()
        meta = json.loads(meta_raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        err("integrity.malformed_json", f"bundle.json is malformed: {exc}", "bundle.json")
        return fail_report()
    if not isinstance(meta, dict):
        err("integrity.malformed_json", "bundle.json root must be a JSON object.", "bundle.json")
        return fail_report()

    slug = meta.get("slug")
    episode_id = meta.get("episode_id")
    course_id = meta.get("course_id")
    lab_ids_raw = meta.get("lab_ids") if isinstance(meta.get("lab_ids"), list) else []
    req_ids_raw = meta.get("component_request_ids") if isinstance(meta.get("component_request_ids"), list) else []
    quiz_id_raw = meta.get("quiz_id")

    # Validate ALL identifiers BEFORE opening any derived path!
    if not _is_valid_identifier(slug):
        err("integrity.invalid_identifier", f"Invalid slug identifier in bundle.json: {slug!r}", "bundle.json")
    if not _is_valid_identifier(episode_id):
        err("integrity.invalid_identifier", f"Invalid episode_id identifier in bundle.json: {episode_id!r}", "bundle.json")
    if not _is_valid_identifier(course_id):
        err("integrity.invalid_identifier", f"Invalid course_id identifier in bundle.json: {course_id!r}", "bundle.json")
    for lid in lab_ids_raw:
        if not _is_valid_identifier(lid):
            err("integrity.invalid_identifier", f"Invalid lab_id in bundle.json: {lid!r}", "bundle.json")
    for rid in req_ids_raw:
        if not _is_valid_identifier(rid):
            err("integrity.invalid_identifier", f"Invalid component_request_id in bundle.json: {rid!r}", "bundle.json")
    if quiz_id_raw is not None and not _is_valid_identifier(quiz_id_raw):
        err("integrity.invalid_identifier", f"Invalid quiz_id in bundle.json: {quiz_id_raw!r}", "bundle.json")

    if issues:
        return fail_report()

    assert isinstance(slug, str) and isinstance(episode_id, str) and isinstance(course_id, str)
    recorded_hashes: dict[str, str] = meta.get("file_hashes") if isinstance(meta.get("file_hashes"), dict) else {}

    if verify_contract_match:
        if not contract.verified:
            err("contract.unverified", "Contract must be verified before publishing.", "contract")
        elif meta.get("contract_fingerprint") != contract.fingerprint:
            err(
                "integrity.stale_contract",
                "Bundle was exported against a different or provisional contract; re-export against the current verified contract.",
                "bundle.json",
            )

    required_rels: list[str] = ["article.md", f"courses/{course_id}.json", "course-manifest-patch.json"]
    for lid in lab_ids_raw:
        required_rels.append(f"labs/{lid}.json")
    for rid in req_ids_raw:
        required_rels.append(f"component-requests/{rid}.json")
    if quiz_id_raw:
        required_rels.append(f"quizzes/{quiz_id_raw}.json")

    # Read exact bytes once, rejecting symlinks, path escapes, missing files, and hash mismatches
    for rel in required_rels:
        if _has_symlink_component(bundle_root, rel):
            err("integrity.symlink", f"Bundle file or parent directory must not be a symlink: {rel}", rel)
            continue
        fpath = (bundle_root / rel).resolve()
        if not fpath.is_relative_to(bundle_root):
            err("integrity.path_escape", f"Derived path escapes bundle root: {rel}", rel)
            continue
        if not fpath.is_file():
            err("integrity.missing_file", f"Expected bundle file is missing: {rel}", rel)
            continue
        try:
            raw_bytes = fpath.read_bytes()
        except OSError as exc:
            err("integrity.unreadable_file", f"Unable to read '{rel}': {exc}", rel)
            continue
        if verify_hashes:
            expected = recorded_hashes.get(rel)
            if not expected:
                err("integrity.missing_hash", f"No recorded SHA-256 hash for '{rel}' in bundle.json.", "bundle.json")
            elif sha256_bytes(raw_bytes) != expected:
                err("integrity.hash_mismatch", f"File '{rel}' was modified after export (SHA-256 mismatch).", rel)
        approved_bytes[rel] = raw_bytes

    if issues:
        return fail_report()

    # Decode & parse strictly from approved_bytes (no second disk read!)
    def _parse_json_bytes(rel: str) -> dict[str, Any] | None:
        try:
            parsed = json.loads(approved_bytes[rel].decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            err("integrity.malformed_json", f"Malformed JSON in '{rel}': {exc}", rel)
            return None
        if not isinstance(parsed, dict):
            err("integrity.malformed_json", f"Root of '{rel}' must be a JSON object.", rel)
            return None
        return parsed

    try:
        article_md = approved_bytes["article.md"].decode("utf-8")
    except UnicodeDecodeError as exc:
        err("integrity.malformed_utf8", f"article.md is not valid UTF-8: {exc}", "article.md")
        return fail_report()

    lab_manifests: list[dict[str, Any]] = []
    for lid in lab_ids_raw:
        rel = f"labs/{lid}.json"
        obj = _parse_json_bytes(rel)
        if obj is not None:
            if obj.get("id") != lid:
                err("integrity.id_mismatch", f"Lab file '{rel}' declares mismatched id {obj.get('id')!r}.", rel)
            lab_manifests.append(obj)

    comp_requests: list[dict[str, Any]] = []
    for rid in req_ids_raw:
        rel = f"component-requests/{rid}.json"
        obj = _parse_json_bytes(rel)
        if obj is not None:
            if obj.get("request_id") != rid:
                err("integrity.id_mismatch", f"ComponentRequest '{rel}' declares mismatched request_id {obj.get('request_id')!r}.", rel)
            comp_requests.append(obj)

    quiz_manifest: dict[str, Any] | None = None
    if quiz_id_raw:
        rel = f"quizzes/{quiz_id_raw}.json"
        quiz_manifest = _parse_json_bytes(rel)
        if quiz_manifest is not None and quiz_manifest.get("id") != quiz_id_raw:
            err("integrity.id_mismatch", f"Quiz file '{rel}' declares mismatched id {quiz_manifest.get('id')!r}.", rel)

    course_rel = f"courses/{course_id}.json"
    course_manifest = _parse_json_bytes(course_rel)
    patch = _parse_json_bytes("course-manifest-patch.json")

    if issues or course_manifest is None or patch is None:
        return fail_report()

    if course_manifest.get("id") != course_id or course_manifest.get("slug") != course_id:
        err("integrity.id_mismatch", f"Course file '{course_rel}' declares mismatched id/slug.", course_rel)

    # Verify course-manifest-patch matches exact episode AND digest of courses/<course_id>.json
    course_ep = next((ep for ep in (course_manifest.get("episodes") or []) if isinstance(ep, dict) and ep.get("id") == episode_id), None)
    if patch.get("course_id") != course_id or patch.get("episode") != course_ep:
        err("integrity.patch_mismatch", "course-manifest-patch.json does not match the validated course manifest episode.", "course-manifest-patch.json")
    if patch.get("base_course_sha256") != manifest_digest(course_manifest):
        err("integrity.patch_digest_mismatch", "course-manifest-patch.json base_course_sha256 does not match courses/<course_id>.json.", "course-manifest-patch.json")

    core = _validate_core(
        slug=slug,
        episode_id=episode_id,
        course_id=course_id,
        article_markdown=article_md,
        lab_manifests=lab_manifests,
        component_requests=comp_requests,
        quiz_manifest=quiz_manifest,
        course_manifest=course_manifest,
        contract=contract,
        require_youtube_id=require_youtube_id,
        existing_export_roots=[bundle_root.parent],
        current_bundle_dir=bundle_root,
        is_authored_article=bool(meta.get("is_authored_article", True)),
    )
    combined_issues = issues + core.issues
    ok = not any(i.severity == "error" for i in combined_issues)
    report = ValidationReport(
        ok=ok,
        publishable=ok and core.publishable,
        review_queue=not ok,
        contract_status=contract.status,
        contract_verified=contract.verified,
        contract_fingerprint=contract.fingerprint,
        issues=combined_issues,
    )
    return report, (approved_bytes if ok else {})


def validate_bundle_dir(
    bundle_dir: Path,
    contract: WebsiteContract,
    *,
    require_youtube_id: bool = False,
    verify_hashes: bool = True,
    verify_contract_match: bool = False,
) -> ValidationReport:
    """Read-only validation of an exported bundle directory on disk."""
    report, _ = validate_bundle_dir_with_bytes(
        bundle_dir,
        contract,
        require_youtube_id=require_youtube_id,
        verify_hashes=verify_hashes,
        verify_contract_match=verify_contract_match,
    )
    return report
