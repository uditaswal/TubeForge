"""Quality-control, schema, security, and duplicate-ID validator for ProtoTech website bundles."""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from tubeforge.website.article import parse_frontmatter
from tubeforge.website.contract import WebsiteContract
from tubeforge.website.models import ContentBundle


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

_DANGEROUS_EMBED_PATTERNS = (
    re.compile(r"<\s*script\b", re.IGNORECASE),
    re.compile(r"javascript\s*:", re.IGNORECASE),
    re.compile(r"\bon(?:click|load|error|mouseover)\s*=", re.IGNORECASE),
    re.compile(r"^\s*import\s+.+\s+from\s+['\"]", re.MULTILINE),
    re.compile(r"^\s*export\s+(?:default|const|function)\b", re.MULTILINE),
)

_SECRET_PATTERNS = (
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"AIza[0-9A-Za-z\-_]{30,}"),
    re.compile(r"-----BEGIN [A-Z ]+ PRIVATE KEY-----"),
)

_YOUTUBE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_GITHUB_URL_RE = re.compile(r"^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:/.*)?$")
_URL_RE = re.compile(r"^https?://[^\s]+$")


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
            "error_count": len(self.errors),
            "warning_count": len(self.warnings),
            "issues": [i.to_dict() for i in self.issues],
        }


def _check_balanced_code_fences(body: str) -> bool:
    fences = [line for line in body.splitlines() if line.strip().startswith("```")]
    return len(fences) % 2 == 0


def _collect_existing_ids(
    search_roots: list[Path],
    *,
    current_episode_id: str,
) -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    """Return existing (slugs, lab_ids, quiz_ids) mapped to their owning episode_id."""
    slugs: dict[str, str] = {}
    labs: dict[str, str] = {}
    quizzes: dict[str, str] = {}

    for root in search_roots:
        if not root.is_dir():
            continue
        for bundle_json in root.glob("*/bundle.json"):
            try:
                data = json.loads(bundle_json.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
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


def validate_bundle(
    bundle: ContentBundle,
    contract: WebsiteContract,
    *,
    require_youtube_id: bool = False,
    existing_export_roots: list[Path] | None = None,
) -> ValidationReport:
    """Run all 13 quality, schema, security, link, and duplicate checks on a content bundle."""
    issues: list[ValidationIssue] = []

    def err(code: str, msg: str, loc: str = "") -> None:
        issues.append(ValidationIssue(code=code, severity="error", message=msg, location=loc))

    def warn(code: str, msg: str, loc: str = "") -> None:
        issues.append(ValidationIssue(code=code, severity="warning", message=msg, location=loc))

    fm, body = parse_frontmatter(bundle.article_markdown)
    if not fm:
        err("schema.frontmatter_missing", "Article Markdown is missing YAML frontmatter.", "article.md")

    # 1. Required schema fields
    for field_name in contract.required_article_fields:
        if field_name not in fm or fm.get(field_name) in (None, ""):
            err("schema.missing_field", f"Missing required article frontmatter field '{field_name}'.", "article.md")

    if fm.get("slug") != bundle.slug:
        err("schema.slug_mismatch", "Frontmatter slug does not match bundle slug.", "article.md")
    if fm.get("episode_id") != bundle.episode_id:
        err("schema.episode_mismatch", "Frontmatter episode_id does not match bundle episode_id.", "article.md")

    # 2. Sources & technical accuracy hygiene
    sources = fm.get("sources") or []
    if not sources:
        warn("sources.empty", "No verified sources recorded in article frontmatter.", "article.md")
    for idx, src in enumerate(sources):
        url = str(src.get("url") or "") if isinstance(src, dict) else ""
        if not _URL_RE.match(url):
            err("sources.invalid_url", f"Source #{idx + 1} has an invalid URL: {url!r}.", "article.md")

    # 3. Code fences & placeholder strings
    if not _check_balanced_code_fences(body):
        err("markdown.unbalanced_code_fence", "Unbalanced fenced code blocks (```) in article Markdown.", "article.md")

    serialized_all = bundle.article_markdown + "\n" + json.dumps(
        {
            "labs": [lab.to_dict() for lab in bundle.labs],
            "requests": [req.to_dict() for req in bundle.component_requests],
            "quiz": bundle.quiz.to_dict() if bundle.quiz else None,
            "course": bundle.course_manifest,
        },
        ensure_ascii=False,
    )
    for token in _FORBIDDEN_PLACEHOLDERS:
        if token in serialized_all:
            err("content.placeholder", f"Unresolved placeholder found: '{token}'.", "bundle")

    # 4. Secrets leak check
    for pat in _SECRET_PATTERNS:
        if pat.search(serialized_all):
            err("security.secret_detected", "Potential secret or private key pattern detected in generated content.", "bundle")

    # 5. No executable JS / HTML / MDX injection
    for pat in _DANGEROUS_EMBED_PATTERNS:
        if pat.search(body):
            err("security.forbidden_embed", f"Disallowed executable JS/HTML/MDX syntax matched: {pat.pattern}", "article.md")

    # 6. YouTube metadata honesty
    yt = fm.get("youtube") if isinstance(fm.get("youtube"), dict) else {}
    vid = yt.get("video_id")
    yt_url = yt.get("url")
    if vid:
        if not _YOUTUBE_ID_RE.match(str(vid)):
            err("youtube.invalid_video_id", f"Invalid YouTube video_id format: {vid!r}.", "article.md")
        if yt_url and str(vid) not in str(yt_url):
            err("youtube.url_mismatch", "YouTube URL does not contain the declared video_id.", "article.md")
    elif require_youtube_id:
        err("youtube.missing_video_id", "Real YouTube video_id is required before non-draft publishing.", "article.md")
    else:
        warn("youtube.pending", "YouTube video_id is pending upload; bundle remains a local draft.", "article.md")

    # 7. GitHub link validation
    gh = fm.get("github") if isinstance(fm.get("github"), dict) else {}
    repo_url = gh.get("repo_url")
    if repo_url and not _GITHUB_URL_RE.match(str(repo_url)):
        err("github.invalid_repo_url", f"Invalid GitHub repository URL: {repo_url!r}.", "article.md")

    # 8. Markdown structure, independent depth & anti-filler
    words = body.split()
    if len(words) < 120:
        err("markdown.too_short", f"Article body is too thin ({len(words)} words) to stand alone.", "article.md")
    if "## " not in body:
        err("markdown.missing_headings", "Article must include structured level-2 (##) sections.", "article.md")
    if "@code {" in body or "@arch {" in body or "[pause" in body:
        err("markdown.raw_script_leak", "Raw video script markers (@code/@arch/[pause]) leaked into the article.", "article.md")
    lower_body = body.lower()
    for phrase in _CLICHE_FILLER:
        if phrase in lower_body:
            warn("editorial.cliche_phrase", f"Cliché filler phrase detected: '{phrase}'.", "article.md")

    # 9. Asset paths (no leaked local host paths in markdown image links)
    for match in re.finditer(r"!\[[^\]]*\]\(([^)]+)\)", body):
        img_ref = match.group(1).strip()
        if img_ref.startswith("/home/") or img_ref.startswith("file://") or ".." in img_ref:
            err("assets.invalid_path", f"Disallowed local or traversal asset path in Markdown: {img_ref!r}.", "article.md")

    # 10. Lab configs & component availability
    req_by_component = {req.component_id: req for req in bundle.component_requests}
    seen_lab_ids: set[str] = set()
    for lab in bundle.labs:
        if lab.lab_id in seen_lab_ids:
            err("labs.duplicate_id", f"Duplicate lab_id '{lab.lab_id}' inside bundle.", f"labs/{lab.lab_id}.json")
        seen_lab_ids.add(lab.lab_id)
        if not lab.learning_objective or not lab.instructions:
            err("labs.incomplete", f"Lab '{lab.lab_id}' is missing learning_objective or instructions.", f"labs/{lab.lab_id}.json")
        if lab.supported_by_website:
            spec = contract.component_spec(lab.component_id)
            if spec:
                for key in spec.required_config_keys:
                    if key not in lab.config:
                        err("labs.missing_config_key", f"Lab '{lab.lab_id}' missing required config key '{key}'.", f"labs/{lab.lab_id}.json")
        else:
            if not lab.github_lab_url:
                err("labs.missing_github_fallback", f"Unsupported lab '{lab.lab_id}' must link to its GitHub lab fallback.", f"labs/{lab.lab_id}.json")
            if lab.component_id not in req_by_component:
                err("labs.missing_component_request", f"Unsupported component '{lab.component_id}' is missing a structured ComponentRequest.", f"labs/{lab.lab_id}.json")
            else:
                warn(
                    "labs.component_pending",
                    f"Component '{lab.component_id}' is not yet in the verified website registry; fallback GitHub link + pending ComponentRequest generated.",
                    f"component-requests/{req_by_component[lab.component_id].request_id}.json",
                )

    # 11. Quiz validation
    if bundle.quiz:
        seen_qids: set[str] = set()
        for q in bundle.quiz.questions:
            if q.question_id in seen_qids:
                err("quiz.duplicate_question_id", f"Duplicate question id '{q.question_id}'.", "quizzes")
            seen_qids.add(q.question_id)
            if q.question_type not in contract.allowed_question_types:
                err("quiz.invalid_type", f"Unsupported quiz question type '{q.question_type}'.", q.question_id)
            if not q.prompt or len(q.options) < 2:
                err("quiz.incomplete_question", f"Question '{q.question_id}' needs a prompt and at least 2 options.", q.question_id)
            if not q.correct_indices or any(i < 0 or i >= len(q.options) for i in q.correct_indices):
                err("quiz.invalid_answer_index", f"Question '{q.question_id}' has out-of-range correct_indices.", q.question_id)
            if not q.explanation or len(q.explanation) < 10:
                err("quiz.missing_explanation", f"Question '{q.question_id}' requires an accurate explanation.", q.question_id)

    # 12. Course manifest validation (and no duplicated article content)
    cm = bundle.course_manifest
    if not cm.get("course_id") or not cm.get("title"):
        err("course.incomplete_manifest", "Course manifest is missing course_id or title.", "courses")
    found_in_course = False
    for mod in cm.get("modules") or []:
        for ep in mod.get("episodes") or []:
            if "article_markdown" in ep or "body" in ep or "lesson_notes" in ep:
                err("course.duplicated_content", "Learn course manifest must not duplicate full article or lesson notes.", "courses")
            if ep.get("episode_id") == bundle.episode_id:
                found_in_course = True
                if (ep.get("article") or {}).get("slug") != bundle.slug:
                    err("course.slug_mismatch", "Course episode entry slug does not match bundle slug.", "courses")
    if not found_in_course:
        err("course.episode_missing", f"Episode '{bundle.episode_id}' is missing from course manifest '{bundle.course_id}'.", "courses")

    # 13. Duplicate ID checks across existing local export directories
    if existing_export_roots:
        ex_slugs, ex_labs, ex_quizzes = _collect_existing_ids(existing_export_roots, current_episode_id=bundle.episode_id)
        if bundle.slug in ex_slugs:
            err("duplicate.slug", f"Slug '{bundle.slug}' is already used by episode '{ex_slugs[bundle.slug]}'.", "bundle")
        for lab in bundle.labs:
            if lab.lab_id in ex_labs:
                err("duplicate.lab_id", f"Lab ID '{lab.lab_id}' is already used by episode '{ex_labs[lab.lab_id]}'.", "labs")
        if bundle.quiz and bundle.quiz.quiz_id in ex_quizzes:
            err("duplicate.quiz_id", f"Quiz ID '{bundle.quiz.quiz_id}' is already used by episode '{ex_quizzes[bundle.quiz.quiz_id]}'.", "quizzes")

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
        issues=issues,
    )
