"""Least-privilege Git content publisher for ``prototech-content``.

Security and reliability invariants enforced in code:
- Serializes all Git inspection, contract loading, preflight, writes, commits, and rollback
  under a checkout-wide external lock (``$TMPDIR/tubeforge-repo-locks/``), using a strict
  outer-repo -> inner-course lock hierarchy with zero ``.lock`` files inside content folders.
- Requires the target branch to ALREADY be checked out BEFORE validating the contract or
  destinations (never silently switches branches).
- Binds every destination, metadata field, and written file strictly to the single validated
  snapshot (``validate_bundle_dir_with_snapshot``) without reopening ``bundle.json`` or
  ``validation-report.json``, stops immediately on failed validation before touching sidecar
  state, and verifies TOCTOU parity (including ``bundle.json``) right before writing.
- Preflights the ENTIRE update in memory before writing any file: branch check, clean index,
  clean planned working-tree files, destination/symlink safety, push-destination verification
  (pinned to trusted ``approved_remote_repo``, checking effective push URLs and rejecting URL
  rewrites/multiple push URLs), conflict-checked course merge, Draft 2020-12 schema validation
  of the final merged course manifest, and final-repository cross-reference validation.
- Restores original files and Git index on any write or commit failure while keeping a
  successful commit intact if a subsequent optional push fails.
- Commits strictly approved content files via ``git commit --only -- <planned_files>``.
- Restricts ``GIT_ASKPASS`` for opt-in ``push=True`` to a constant shell script (no untrusted
  interpolation) matching exact HTTPS authority prompts, under a minimal sanitized environment
  with ``credential.helper=`` disabled, guaranteed cleanup, and token/URL redaction.
- Never calls Cloudflare builds, deploy hooks, or CI workflows.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import stat
import subprocess
import tempfile
from contextlib import contextmanager, nullcontext
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import urlparse

from jsonschema import Draft202012Validator, FormatChecker

from tubeforge.website.article import parse_frontmatter
from tubeforge.website.contract import WebsiteContract, load_contract
from tubeforge.website.courses import atomic_write_json, locked_course_file, manifest_digest, merge_course_manifest
from tubeforge.website.validator import (
    SAFE_SLUG_RE,
    ValidatedBundleSnapshot,
    sha256_bytes,
    validate_bundle_dir_with_snapshot,
)


FORBIDDEN_DEST_PREFIXES: tuple[str, ...] = (".github", ".git", "tools", "schemas")
ALLOWED_CONTENT_ROOTS: frozenset[str] = frozenset({"blog", "courses", "labs", "quizzes", "assets"})
DEFAULT_APPROVED_REMOTE_REPO: str = "github.com/uditaswal/prototech-content"
_APPROVED_REPO_RE = re.compile(r"^[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")

# Constant shell helper: zero interpolation of untrusted strings or secrets into shell source.
_ASKPASS_SCRIPT = (
    "#!/bin/sh\n"
    "PROMPT=\"$1\"\n"
    "HOST=\"${TUBEFORGE_ASKPASS_HOST:-}\"\n"
    "REPO=\"${TUBEFORGE_ASKPASS_REPO_PATH:-}\"\n"
    "if [ -z \"$HOST\" ] || [ -z \"$REPO\" ] || [ -z \"${TUBEFORGE_ASKPASS_TOKEN:-}\" ]; then\n"
    "  exit 1\n"
    "fi\n"
    "CLEAN=\"$PROMPT\"\n"
    "while [ \"${CLEAN% }\" != \"$CLEAN\" ]; do\n"
    "  CLEAN=\"${CLEAN% }\"\n"
    "done\n"
    "case \"$CLEAN\" in\n"
    "  \"Username for 'https://${HOST}':\"|\\\n"
    "  \"Username for 'https://${HOST}/${REPO}':\"|\\\n"
    "  \"Username for 'https://${HOST}/${REPO}.git':\")\n"
    "    printf '%s\\n' 'x-access-token'\n"
    "    ;;\n"
    "  \"Password for 'https://x-access-token@${HOST}':\"|\\\n"
    "  \"Password for 'https://${HOST}':\"|\\\n"
    "  \"Password for 'https://x-access-token@${HOST}/${REPO}':\"|\\\n"
    "  \"Password for 'https://x-access-token@${HOST}/${REPO}.git':\"|\\\n"
    "  \"Password for 'https://${HOST}/${REPO}':\"|\\\n"
    "  \"Password for 'https://${HOST}/${REPO}.git':\")\n"
    "    printf '%s\\n' \"$TUBEFORGE_ASKPASS_TOKEN\"\n"
    "    ;;\n"
    "  *)\n"
    "    exit 1\n"
    "    ;;\n"
    "esac\n"
)


class PublishBlockedError(RuntimeError):
    """Raised when safety, contract, branch, integrity, index, approval, or validation gates block publishing."""


@dataclass(frozen=True)
class PublishPolicy:
    publishing_enabled: bool = False
    repo_path: str = ""
    target_branch: str = "main"
    publish_mode: str = "draft"  # "draft" | "auto"
    require_approval: bool = True
    max_retries: int = 3
    token_env_var: str = "TUBEFORGE_PROTOTECH_CONTENT_TOKEN"
    approved_remote_repo: str = DEFAULT_APPROVED_REMOTE_REPO

    @classmethod
    def from_runtime_settings(cls) -> "PublishPolicy":
        from tubeforge.core import runtime_settings

        shared = runtime_settings.shared()
        return cls(
            publishing_enabled=bool(shared.value("website.publishing_enabled", False)),
            repo_path=str(shared.value("website.repo_path", "") or "").strip(),
            target_branch=str(shared.value("website.target_branch", "main") or "main").strip(),
            publish_mode=str(shared.value("website.publish_mode", "draft") or "draft").strip().lower(),
            require_approval=bool(shared.value("website.require_approval", True)),
            max_retries=int(shared.value("website.max_retries", 3)),
        )


@dataclass(frozen=True)
class PublishResult:
    dry_run: bool
    published: bool
    pushed: bool
    slug: str
    episode_id: str
    target_branch: str
    commit_message: str
    revision_sha: str | None
    planned_files: list[str]
    blocked_reasons: list[str]
    contract_status: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _repo_lock_path(repo_root: Path) -> Path:
    tmp_base = Path(os.environ.get("TMPDIR") or tempfile.gettempdir()) / "tubeforge-repo-locks"
    tmp_base.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(str(repo_root.resolve()).encode("utf-8")).hexdigest()[:24]
    return tmp_base / f"repo-{digest}.lock"


@contextmanager
def locked_repo(repo_root: Path) -> Iterator[None]:
    """Acquire an exclusive checkout-wide lock outside the repository tree."""
    lock_file = _repo_lock_path(repo_root)
    with open(lock_file, "a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _safe_sidecar_path(path: Path, trusted_root: Path) -> Path:
    """Reject symlinks and path escapes beneath ``trusted_root`` while tolerating symlinks above it."""
    root_resolved = trusted_root.resolve()
    try:
        rel = path.relative_to(trusted_root)
    except ValueError:
        try:
            rel = path.relative_to(root_resolved)
        except ValueError as exc:
            raise PublishBlockedError(f"Sidecar path escapes trusted root: {path.name}") from exc
    if not rel.parts or any(part in {"", ".", ".."} for part in rel.parts):
        raise PublishBlockedError(f"Unsafe sidecar path rejected: {path.name}")
    cursor = root_resolved
    for part in rel.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise PublishBlockedError(f"Symlink sidecar rejected: {rel.as_posix()}")
    resolved = cursor.resolve()
    if not resolved.is_relative_to(root_resolved):
        raise PublishBlockedError(f"Sidecar path escapes trusted root: {rel.as_posix()}")
    return resolved


def _safe_read_sidecar_json(path: Path, trusted_root: Path) -> dict[str, Any]:
    resolved = _safe_sidecar_path(path, trusted_root)
    if not resolved.exists():
        return {}
    if not resolved.is_file():
        raise PublishBlockedError(f"Sidecar path is not a regular file: {path.name}")
    try:
        data = json.loads(resolved.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PublishBlockedError(f"Malformed sidecar JSON '{path.name}': {exc}") from exc
    if not isinstance(data, dict):
        raise PublishBlockedError(f"Sidecar JSON '{path.name}' must be an object.")
    return data


def _plan_target_files(bundle_dir: Path, bundle_meta: dict[str, Any], contract: WebsiteContract) -> list[tuple[str, Path, str]]:
    """Return ``[(bundle_rel, source_path, repo_dest_rel), ...]`` strictly from validated snapshot metadata.

    Pending ``component-requests/`` stay local in TubeForge and are NEVER copied into
    ``prototech-content``.
    """
    slug = str(bundle_meta.get("slug") or "")
    course_id = str(bundle_meta.get("course_id") or "")
    if not SAFE_SLUG_RE.fullmatch(slug) or not SAFE_SLUG_RE.fullmatch(course_id):
        raise PublishBlockedError(f"Invalid slug/course_id in bundle metadata: {slug!r}, {course_id!r}")
    mapping: list[tuple[str, Path, str]] = [
        ("article.md", bundle_dir / "article.md", contract.paths.article_relpath(slug)),
    ]
    for lab_id in bundle_meta.get("lab_ids") or []:
        if not SAFE_SLUG_RE.fullmatch(str(lab_id)):
            raise PublishBlockedError(f"Invalid lab_id in bundle metadata: {lab_id!r}")
        rel = f"labs/{lab_id}.json"
        mapping.append((rel, bundle_dir / rel, f"{contract.paths.labs_dir.rstrip('/')}/{lab_id}.json"))
    quiz_id = bundle_meta.get("quiz_id")
    if quiz_id:
        if not SAFE_SLUG_RE.fullmatch(str(quiz_id)):
            raise PublishBlockedError(f"Invalid quiz_id in bundle metadata: {quiz_id!r}")
        rel = f"quizzes/{quiz_id}.json"
        mapping.append((rel, bundle_dir / rel, f"{contract.paths.quizzes_dir.rstrip('/')}/{quiz_id}.json"))
    course_rel = f"courses/{course_id}.json"
    mapping.append((course_rel, bundle_dir / course_rel, f"{contract.paths.courses_dir.rstrip('/')}/{course_id}.json"))
    return mapping


def _validate_safe_destination(repo_root: Path, rel_dest: str) -> Path:
    """Reject path traversal, symlink escapes, non-content folders, and forbidden destinations."""
    if not rel_dest or rel_dest.startswith("/") or "\\" in rel_dest:
        raise PublishBlockedError(f"Unsafe destination path: {rel_dest!r}")
    rel_path = Path(rel_dest)
    parts = rel_path.parts
    if not parts or any(part in {"", ".", ".."} for part in parts):
        raise PublishBlockedError(f"Path traversal rejected: {rel_dest!r}")
    top = parts[0]
    if top in FORBIDDEN_DEST_PREFIXES or top not in ALLOWED_CONTENT_ROOTS:
        raise PublishBlockedError(f"Forbidden destination folder '{top}' in path '{rel_dest}'.")

    repo_resolved = repo_root.resolve()
    cursor = repo_resolved
    for part in parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise PublishBlockedError(f"Symlink escape rejected at '{cursor.relative_to(repo_resolved)}'.")

    dest_resolved = (repo_resolved / rel_path).resolve()
    if not dest_resolved.is_relative_to(repo_resolved):
        raise PublishBlockedError(f"Destination escapes repository root: {rel_dest!r}")
    return dest_resolved


def _sanitized_git_env(tmp_dir: Path, extra: dict[str, str] | None = None) -> dict[str, str]:
    env: dict[str, str] = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(tmp_dir),
        "TMPDIR": str(tmp_dir),
        "LANG": os.environ.get("LANG", "C.UTF-8"),
        "LC_ALL": os.environ.get("LC_ALL", "C.UTF-8"),
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GCM_INTERACTIVE": "never",
    }
    if extra:
        env.update(extra)
    return env


def _git(repo: Path, *args: str, env: dict[str, str] | None = None) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    )
    return proc.stdout.strip()


def _parse_approved_repo(spec: str) -> tuple[str, str]:
    cleaned = (spec or "").strip().rstrip("/")
    if cleaned.endswith(".git"):
        cleaned = cleaned[:-4]
    if not _APPROVED_REPO_RE.fullmatch(cleaned) or ".." in cleaned.split("/"):
        raise PublishBlockedError("Invalid approved_remote_repo configuration.")
    host, owner, repo = cleaned.split("/", 2)
    return host.lower(), f"{owner}/{repo}"


def _validate_approved_https_repo(
    remote_url: str,
    approved_remote_repo: str = DEFAULT_APPROVED_REMOTE_REPO,
) -> tuple[str, str]:
    """Require an HTTPS URL matching ``approved_remote_repo`` with no userinfo, port, query, or fragment.

    Never echoes the raw URL in error messages so embedded credentials cannot leak into diagnostics.
    """
    approved_host, approved_path = _parse_approved_repo(approved_remote_repo)
    raw = (remote_url or "").strip()
    if not raw or any(ch.isspace() for ch in raw):
        raise PublishBlockedError("Push destination rejected: remote URL is empty or malformed.")
    parsed = urlparse(raw)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or "@" in parsed.netloc
    ):
        raise PublishBlockedError("Push destination rejected: remote URL must be HTTPS with no embedded credentials.")
    if parsed.port is not None or parsed.query or parsed.fragment:
        raise PublishBlockedError(
            f"Push destination rejected: remote URL does not match approved repository '{approved_host}/{approved_path}'."
        )
    host = parsed.hostname.lower()
    norm_path = parsed.path.lstrip("/").rstrip("/")
    if norm_path.endswith(".git"):
        norm_path = norm_path[:-4]
    parts = norm_path.split("/")
    if len(parts) != 2 or any(not p or p in {".", ".."} for p in parts):
        raise PublishBlockedError(
            f"Push destination rejected: remote URL does not match approved repository '{approved_host}/{approved_path}'."
        )
    if host != approved_host or norm_path.lower() != approved_path.lower():
        raise PublishBlockedError(
            f"Push destination rejected: remote URL does not match approved repository '{approved_host}/{approved_path}'."
        )
    return approved_host, approved_path


def _validate_https_remote_host(
    remote_url: str,
    approved_remote_repo: str = DEFAULT_APPROVED_REMOTE_REPO,
) -> str:
    host, _ = _validate_approved_https_repo(remote_url, approved_remote_repo)
    return host


def _verify_push_destination(repo: Path, approved_remote_repo: str) -> tuple[str, str]:
    """Verify the effective push destination under the same sanitized Git env used for pushing."""
    approved_host, approved_path = _parse_approved_repo(approved_remote_repo)
    tmp_dir = Path(os.environ.get("TMPDIR") or tempfile.gettempdir())
    tmp_dir.mkdir(parents=True, exist_ok=True)
    env = _sanitized_git_env(tmp_dir)

    rewrite_proc = subprocess.run(
        ["git", "-C", str(repo), "-c", "credential.helper=", "config", "--local", "--get-regexp", r"^url\..*\.(push)?insteadof$"],
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )
    if rewrite_proc.returncode == 0 and rewrite_proc.stdout.strip():
        raise PublishBlockedError(
            "Push destination rejected: local Git URL rewrite rules (insteadOf/pushInsteadOf) are not permitted."
        )
    if rewrite_proc.returncode not in (0, 1):
        raise PublishBlockedError("Push destination rejected: unable to inspect local Git URL configuration.")

    url_proc = subprocess.run(
        ["git", "-C", str(repo), "-c", "credential.helper=", "remote", "get-url", "--push", "--all", "origin"],
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )
    if url_proc.returncode != 0:
        raise PublishBlockedError("Push destination rejected: unable to resolve push URL for remote 'origin'.")

    push_urls = [line.strip() for line in url_proc.stdout.splitlines() if line.strip()]
    if not push_urls:
        raise PublishBlockedError("Push destination rejected: remote 'origin' has no configured push URL.")
    if len(push_urls) > 1:
        raise PublishBlockedError("Push destination rejected: remote 'origin' has multiple push URLs.")

    return _validate_approved_https_repo(push_urls[0], f"{approved_host}/{approved_path}")


@contextmanager
def _least_privilege_git_env(token_env_var: str, approved_host: str, approved_path: str) -> Iterator[dict[str, str]]:
    """Create a constant authority-restricted GIT_ASKPASS helper with a minimal sanitized environment."""
    token = os.environ.get(token_env_var, "").strip()
    if not token:
        raise PublishBlockedError(
            f"Missing least-privilege credential environment variable '{token_env_var}' for remote push."
        )
    tmp_dir = Path(os.environ.get("TMPDIR") or tempfile.gettempdir())
    tmp_dir.mkdir(parents=True, exist_ok=True)
    fd, script_path_str = tempfile.mkstemp(prefix="tf-askpass-", suffix=".sh", dir=str(tmp_dir))
    script_path = Path(script_path_str)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(_ASKPASS_SCRIPT)
        os.chmod(script_path, stat.S_IRUSR | stat.S_IXUSR)
        minimal_env = _sanitized_git_env(
            tmp_dir,
            extra={
                "GIT_ASKPASS": str(script_path),
                "TUBEFORGE_ASKPASS_HOST": approved_host,
                "TUBEFORGE_ASKPASS_REPO_PATH": approved_path,
                "TUBEFORGE_ASKPASS_TOKEN": token,
            },
        )
        yield minimal_env
    finally:
        script_path.unlink(missing_ok=True)


def _check_target_branch_checked_out(repo_path: str, target_branch: str) -> list[str]:
    """Require the intended branch to ALREADY be checked out before validating contract/destinations."""
    if not repo_path:
        return []
    repo = Path(repo_path).expanduser()
    if repo.is_symlink() or not repo.is_dir():
        return [f"Configured prototech-content repo path is missing or a symlink: {repo}"]
    if not (repo / ".git").exists():
        return [f"prototech-content path is not a Git repository: {repo}"]
    try:
        current_branch = _git(repo.resolve(), "rev-parse", "--abbrev-ref", "HEAD")
    except subprocess.CalledProcessError as exc:
        return [f"Unable to determine checked-out Git branch: {exc.stderr or exc}"]
    if current_branch != target_branch:
        return [f"Repository is on branch '{current_branch}', expected '{target_branch}'; switch branches explicitly before publishing."]
    return []


def _evaluate_gates(
    bundle_dir: Path,
    policy: PublishPolicy,
    *,
    approved_by: str | None,
    allow_draft: bool,
) -> tuple[ValidatedBundleSnapshot | None, WebsiteContract, list[str]]:
    """Run branch check, contract load, and live validation returning a single bound snapshot.

    Stops on failed validation without reopening ``bundle.json``, ``validation-report.json``,
    or ``publish-state.json``.
    """
    reasons: list[str] = []

    # Step 1: Check target branch BEFORE loading contract or validating destinations!
    reasons.extend(_check_target_branch_checked_out(policy.repo_path, policy.target_branch))

    contract = load_contract(policy.repo_path or None)
    live_report, snapshot = validate_bundle_dir_with_snapshot(
        bundle_dir,
        contract,
        require_youtube_id=not allow_draft,
        verify_hashes=True,
        verify_contract_match=contract.verified,
    )
    if not live_report.ok or snapshot is None:
        summary = "; ".join(f"{e.code}: {e.message}" for e in live_report.errors[:4])
        reasons.append(f"Live bundle validation failed ({len(live_report.errors)} error(s)): {summary}")
        if not policy.publishing_enabled:
            reasons.append("Website publishing is disabled (website.publishing_enabled=false).")
        if not contract.verified:
            detail = ", ".join((*contract.missing_files, *contract.invalid_files)) or "repo_path"
            reasons.append(f"prototech-content contract is unverified ({contract.status}): {detail}.")
        return None, contract, reasons

    meta = snapshot.meta

    if not policy.publishing_enabled:
        reasons.append("Website publishing is disabled (website.publishing_enabled=false).")

    if not contract.verified:
        detail = ", ".join((*contract.missing_files, *contract.invalid_files)) or "repo_path"
        reasons.append(f"prototech-content contract is unverified ({contract.status}): {detail}.")

    if not allow_draft and meta.get("youtube_pending"):
        reasons.append("YouTube videoId is still pending; refusing to publish non-draft content without real video link.")

    if policy.require_approval and not (approved_by and approved_by.strip()):
        reasons.append("Manual operator approval is required before publishing (pass approved_by).")

    try:
        planned = _plan_target_files(snapshot.bundle_root, meta, contract)
    except PublishBlockedError as exc:
        reasons.append(str(exc))
        planned = []

    for required_key in ("bundle.json", "course-manifest-patch.json"):
        if required_key not in snapshot.approved_bytes:
            reasons.append(f"Validated snapshot missing bound payload '{required_key}'.")

    for rel, src, rel_dest in planned:
        if src.is_symlink() or not src.is_file():
            reasons.append(f"Planned source artifact missing or symlinked: {rel} -> {rel_dest}")
        elif rel not in snapshot.approved_bytes:
            reasons.append(f"Planned source artifact was not bound during validation: {rel}")

    if snapshot.course_patch.get("course_id") != meta.get("course_id") or snapshot.course_patch.get("base_course_sha256") != manifest_digest(snapshot.course_manifest):
        reasons.append("Validated snapshot course patch does not match validated course manifest.")

    return snapshot, contract, reasons


def dry_run_publish(
    bundle_dir: Path,
    *,
    policy: PublishPolicy | None = None,
    approved_by: str | None = None,
    allow_draft: bool = False,
) -> PublishResult:
    """Preview exactly what would be committed to ``prototech-content`` with zero side effects."""
    bundle_dir = Path(os.path.abspath(str(bundle_dir)))
    active_policy = policy or PublishPolicy.from_runtime_settings()
    snapshot, contract, reasons = _evaluate_gates(
        bundle_dir,
        active_policy,
        approved_by=approved_by,
        allow_draft=allow_draft or active_policy.publish_mode == "draft",
    )
    if snapshot is None:
        return PublishResult(
            dry_run=True,
            published=False,
            pushed=False,
            slug=bundle_dir.name,
            episode_id="",
            target_branch=active_policy.target_branch,
            commit_message="",
            revision_sha=None,
            planned_files=[],
            blocked_reasons=reasons,
            contract_status=contract.status,
        )
    meta = snapshot.meta
    try:
        planned = [dest for _, _, dest in _plan_target_files(snapshot.bundle_root, meta, contract)]
    except PublishBlockedError:
        planned = []
    commit_msg = f"content({meta.get('course_id', 'unknown')}): publish {meta.get('slug', 'unknown')}"
    return PublishResult(
        dry_run=True,
        published=False,
        pushed=False,
        slug=str(meta.get("slug") or ""),
        episode_id=str(meta.get("episode_id") or ""),
        target_branch=active_policy.target_branch,
        commit_message=commit_msg,
        revision_sha=None,
        planned_files=planned,
        blocked_reasons=reasons,
        contract_status=contract.status,
    )


def _update_publish_state(bundle_root: Path, **updates: Any) -> None:
    path = _safe_sidecar_path(bundle_root / "publish-state.json", bundle_root)
    data = _safe_read_sidecar_json(path, bundle_root) if path.exists() else {}
    data.update(updates)
    data["updated_at"] = datetime.now(UTC).isoformat()
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _validate_merged_course_schema(merged_course: dict[str, Any], contract: WebsiteContract) -> None:
    schema = contract.schemas.get("course")
    if not schema:
        raise PublishBlockedError("Course JSON Schema missing from verified contract.")
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    errors = sorted(validator.iter_errors(merged_course), key=lambda e: list(e.absolute_path))
    if errors:
        first = errors[0]
        path = ".".join(str(p) for p in first.absolute_path) or "(root)"
        raise PublishBlockedError(f"Final merged course manifest failed schema validation at {path}: {first.message}")


def _validate_final_repo_references(
    repo: Path,
    contract: WebsiteContract,
    merged_course: dict[str, Any],
    snapshot: ValidatedBundleSnapshot,
    planned_rel: list[str],
) -> None:
    """Verify all course episode and article references exist in the proposed final repository tree."""
    blog_dir_name = contract.paths.blog_dir.strip("/")
    labs_dir_name = contract.paths.labs_dir.strip("/")
    quizzes_dir_name = contract.paths.quizzes_dir.strip("/")

    existing_articles: dict[str, dict[str, Any]] = {}
    blog_root = repo / blog_dir_name
    if blog_root.is_dir() and not blog_root.is_symlink():
        for entry in sorted(blog_root.iterdir()):
            if entry.is_symlink():
                continue
            if entry.is_dir():
                idx = entry / "index.md"
                if idx.is_file() and not idx.is_symlink():
                    try:
                        fm, _ = parse_frontmatter(idx.read_text(encoding="utf-8"))
                    except (OSError, UnicodeDecodeError):
                        fm = {}
                    existing_articles[entry.name] = fm
            elif entry.is_file() and entry.suffix == ".md":
                try:
                    fm, _ = parse_frontmatter(entry.read_text(encoding="utf-8"))
                except (OSError, UnicodeDecodeError):
                    fm = {}
                existing_articles[entry.stem] = fm

    # Overlay the incoming validated article
    existing_articles[str(snapshot.meta["slug"])] = dict(snapshot.article_frontmatter)

    proposed_labs: set[str] = set()
    labs_root = repo / labs_dir_name
    if labs_root.is_dir() and not labs_root.is_symlink():
        for entry in labs_root.glob("*.json"):
            if entry.is_file() and not entry.is_symlink():
                proposed_labs.add(entry.stem)
    for rel in planned_rel:
        if rel.startswith(f"{labs_dir_name}/") and rel.endswith(".json"):
            proposed_labs.add(Path(rel).stem)

    proposed_quizzes: set[str] = set()
    quizzes_root = repo / quizzes_dir_name
    if quizzes_root.is_dir() and not quizzes_root.is_symlink():
        for entry in quizzes_root.glob("*.json"):
            if entry.is_file() and not entry.is_symlink():
                proposed_quizzes.add(entry.stem)
    for rel in planned_rel:
        if rel.startswith(f"{quizzes_dir_name}/") and rel.endswith(".json"):
            proposed_quizzes.add(Path(rel).stem)

    course_id = str(merged_course.get("id") or "")
    for ep in merged_course.get("episodes") or []:
        if not isinstance(ep, dict):
            continue
        art_slug = ep.get("article")
        if art_slug:
            if art_slug not in existing_articles:
                raise PublishBlockedError(
                    f"Unresolved course episode article reference '{art_slug}' in course '{course_id}'."
                )
            art_fm = existing_articles[art_slug]
            art_course = art_fm.get("course") if isinstance(art_fm.get("course"), dict) else None
            if art_course and (art_course.get("id") != course_id or art_course.get("episode") != ep.get("number")):
                raise PublishBlockedError(
                    f"Course episode '{ep.get('id')}' points to article '{art_slug}' whose frontmatter course metadata disagrees."
                )
        for lid in ep.get("labs") or []:
            if lid not in proposed_labs:
                raise PublishBlockedError(
                    f"Unresolved course episode lab reference '{lid}' in course '{course_id}'."
                )
        qid = ep.get("quiz")
        if qid and qid not in proposed_quizzes:
            raise PublishBlockedError(
                f"Unresolved course episode quiz reference '{qid}' in course '{course_id}'."
            )

    for rel_slug in snapshot.article_frontmatter.get("related") or []:
        if rel_slug not in existing_articles:
            raise PublishBlockedError(
                f"Unresolved related article reference '{rel_slug}' in article '{snapshot.meta['slug']}'."
            )


def publish_bundle(
    bundle_dir: Path,
    *,
    policy: PublishPolicy | None = None,
    approved_by: str | None = None,
    allow_draft: bool = False,
    push: bool = False,
    base_course_manifest: dict[str, Any] | None = None,
    expected_course_sha256: str | None = None,
    base_mode: str | None = None,
    course_overrides: dict[str, Any] | None = None,
    enforce_retry_limit: bool = False,
) -> PublishResult:
    """Preflight, atomically write, and commit a validated content bundle into ``prototech-content``."""
    bundle_dir = Path(os.path.abspath(str(bundle_dir)))
    active_policy = policy or PublishPolicy.from_runtime_settings()

    repo_lock_cm: Any = nullcontext()
    if active_policy.repo_path:
        repo_candidate = Path(active_policy.repo_path).expanduser()
        if not repo_candidate.is_symlink() and repo_candidate.is_dir():
            repo_lock_cm = locked_repo(repo_candidate.resolve())

    with repo_lock_cm:
        snapshot, contract, reasons = _evaluate_gates(
            bundle_dir,
            active_policy,
            approved_by=approved_by,
            allow_draft=allow_draft or active_policy.publish_mode == "draft",
        )
        if reasons or snapshot is None:
            raise PublishBlockedError("; ".join(reasons) or "Live bundle validation failed.")

        meta = snapshot.meta
        bundle_root = snapshot.bundle_root
        approved_bytes = snapshot.approved_bytes

        # Safe sidecar state read ONLY AFTER validation succeeds (rejects symlinked sidecars before Git writes).
        publish_state = _safe_read_sidecar_json(bundle_root / "publish-state.json", bundle_root)
        prev_attempts = int(publish_state.get("attempts") or 0)
        if enforce_retry_limit and prev_attempts >= active_policy.max_retries:
            raise PublishBlockedError(
                f"Retry limit reached ({prev_attempts}/{active_policy.max_retries}) for '{bundle_dir.name}'."
            )

        assert contract.repo_path is not None
        repo = contract.repo_path.resolve()
        git_dir = repo / ".git"
        if not git_dir.exists():
            raise PublishBlockedError(f"prototech-content path is not a Git repository: {repo}")

        # Preflight 1: Reject pre-existing staged changes in the repository index
        pre_staged = [line for line in _git(repo, "diff", "--cached", "--name-only").splitlines() if line.strip()]
        if pre_staged:
            raise PublishBlockedError(
                f"Refusing to publish while unrelated staged changes exist in repository index: {', '.join(pre_staged)}"
            )

        # Preflight 2: Validate every destination path & symlink safety BEFORE any write
        planned_pairs = _plan_target_files(bundle_root, meta, contract)
        validated_targets: list[tuple[str, Path, str, Path]] = []
        planned_rel: list[str] = []
        for bundle_rel, src, rel_dest in planned_pairs:
            dest = _validate_safe_destination(repo, rel_dest)
            validated_targets.append((bundle_rel, src, rel_dest, dest))
            planned_rel.append(rel_dest)

        # Preflight 3: Reject dirty working-tree modifications on any planned destination file
        dirty = [line for line in _git(repo, "status", "--porcelain", "--", *planned_rel).splitlines() if line.strip()]
        if dirty:
            raise PublishBlockedError(
                f"Refusing to overwrite dirty working-tree files in target repository: {', '.join(dirty)}"
            )

        # Preflight 4: Verify effective push destination upfront under sanitized Git env BEFORE writes or credentials
        approved_push_host = ""
        approved_push_path = ""
        if push:
            approved_push_host, approved_push_path = _verify_push_destination(repo, active_policy.approved_remote_repo)

        # Preflight 5: TOCTOU check — verify bundle.json, course patch, and every planned file still match bound bytes
        toctou_rels = ["bundle.json", "course-manifest-patch.json", *(rel for rel, _, _, _ in validated_targets)]
        for bundle_rel in toctou_rels:
            src = bundle_root / bundle_rel
            if src.is_symlink() or not src.is_file():
                raise PublishBlockedError(f"integrity.toctou_missing: Source file disappeared or became a symlink before publish: {bundle_rel}")
            current_bytes = src.read_bytes()
            if sha256_bytes(current_bytes) != sha256_bytes(approved_bytes[bundle_rel]):
                raise PublishBlockedError(
                    f"integrity.toctou_changed: File '{bundle_rel}' changed between validation and publish."
                )

        patch = snapshot.course_patch
        incoming_course = snapshot.course_manifest
        course_target_rel = f"{contract.paths.courses_dir.rstrip('/')}/{meta['course_id']}.json"
        course_dest = next(dest for _, _, rel_dest, dest in validated_targets if rel_dest == course_target_rel)

        # Carry genuine pre-merge base mode/hash/episode from explicit caller args OR validated patch
        eff_expected_sha = expected_course_sha256 if expected_course_sha256 is not None else patch.get("repo_base_sha256")
        eff_base_ep = None if base_course_manifest is not None else patch.get("repo_base_episode")
        if base_mode is not None:
            eff_base_mode = base_mode
        elif expected_course_sha256 is not None or base_course_manifest is not None:
            eff_base_mode = "recorded_base"
        elif patch.get("repo_base_mode") in {"omit", "expect_absent", "recorded_base"}:
            eff_base_mode = str(patch["repo_base_mode"])
        elif eff_expected_sha is not None:
            eff_base_mode = "recorded_base"
        else:
            eff_base_mode = "omit"

        eff_overrides = course_overrides
        if eff_overrides is None:
            sidecar_path = bundle_root.parent / "_courses" / f"{meta['course_id']}.overrides.json"
            if sidecar_path.is_symlink() or sidecar_path.parent.is_symlink() or sidecar_path.exists():
                eff_overrides = _safe_read_sidecar_json(sidecar_path, bundle_root.parent)

        attempts = prev_attempts + 1
        commit_msg = f"content({meta['course_id']}): publish {meta['slug']}"
        backups: dict[Path, bytes | None] = {}
        created_dirs: list[Path] = []

        try:
            # Strict lock hierarchy: outer locked_repo(repo) -> inner locked_course_file(course_dest)
            with locked_course_file(course_dest):
                # Preflight 6: Compute and schema-validate the FINAL merged course in memory BEFORE any repo write!
                existing_repo_course = (
                    json.loads(course_dest.read_text(encoding="utf-8")) if course_dest.is_file() else None
                )
                merged_course = merge_course_manifest(
                    existing_repo_course,
                    incoming_course,
                    episode_entry=patch["episode"],
                    overrides=eff_overrides,
                    base_manifest=base_course_manifest,
                    base_episode=eff_base_ep,
                    expected_base_sha256=eff_expected_sha,
                    base_mode=eff_base_mode,
                )
                _validate_merged_course_schema(merged_course, contract)

                # Preflight 7: Validate every reference against the proposed final repository tree BEFORE any write!
                _validate_final_repo_references(repo, contract, merged_course, snapshot, planned_rel)

                # Snapshot originals for complete rollback on failure
                for _, _, _, dest in validated_targets:
                    backups[dest] = dest.read_bytes() if dest.is_file() else None
                    if not dest.parent.exists():
                        created_dirs.append(dest.parent)

                # Write validated bytes atomically (staging temp files inside .git/ so content dirs stay clean!)
                git_staging = git_dir if git_dir.is_dir() else None
                for bundle_rel, _, rel_dest, dest in validated_targets:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    if rel_dest == course_target_rel:
                        atomic_write_json(dest, merged_course, staging_dir=git_staging)
                    else:
                        fd, tmp_str = tempfile.mkstemp(
                            prefix=".tf-content-",
                            suffix=".tmp",
                            dir=str(git_staging or dest.parent),
                        )
                        tmp_path = Path(tmp_str)
                        try:
                            with os.fdopen(fd, "wb") as handle:
                                handle.write(approved_bytes[bundle_rel])
                            os.replace(tmp_path, dest)
                        except Exception:
                            tmp_path.unlink(missing_ok=True)
                            raise

                _git(repo, "add", "--", *planned_rel)
                staged = [line for line in _git(repo, "diff", "--cached", "--name-only").splitlines() if line.strip()]
                unexpected = sorted(set(staged) - set(planned_rel))
                if unexpected:
                    raise PublishBlockedError(f"Unexpected files staged in index: {', '.join(unexpected)}")
                if staged:
                    _git(repo, "commit", "--only", "-m", commit_msg, "--", *planned_rel)
                rev = _git(repo, "rev-parse", "HEAD")
                # Commit succeeded cleanly; do not roll back committed files if an optional push later fails.
                backups.clear()
                created_dirs.clear()

            pushed = False
            if push:
                with _least_privilege_git_env(active_policy.token_env_var, approved_push_host, approved_push_path) as env:
                    _git(repo, "-c", "credential.helper=", "push", "origin", active_policy.target_branch, env=env)
                pushed = True

            _update_publish_state(
                bundle_root,
                status="published",
                attempts=attempts,
                last_error=None,
                last_revision_sha=rev,
                published_at=datetime.now(UTC).isoformat(),
                approved_by=approved_by,
            )
            return PublishResult(
                dry_run=False,
                published=True,
                pushed=pushed,
                slug=meta["slug"],
                episode_id=meta["episode_id"],
                target_branch=active_policy.target_branch,
                commit_message=commit_msg,
                revision_sha=rev,
                planned_files=planned_rel,
                blocked_reasons=[],
                contract_status=contract.status,
            )
        except Exception as exc:
            # Roll back working-tree files & index cleanly INSIDE locked_repo if we touched anything
            if backups:
                try:
                    _git(repo, "reset", "HEAD", "--", *planned_rel)
                except Exception:
                    pass
                for dest, orig_bytes in backups.items():
                    if orig_bytes is None:
                        dest.unlink(missing_ok=True)
                    else:
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        dest.write_bytes(orig_bytes)
                for d in reversed(created_dirs):
                    try:
                        d.rmdir()
                    except OSError:
                        pass

            msg = str(exc)
            token_val = os.environ.get(active_policy.token_env_var, "")
            if token_val:
                msg = msg.replace(token_val, "[REDACTED]")
            _update_publish_state(
                bundle_root,
                status="failed_retryable",
                attempts=attempts,
                last_error=msg,
            )
            if token_val and token_val in str(exc):
                raise type(exc)(msg) from None
            raise


def retry_publish(
    bundle_dir: Path,
    *,
    policy: PublishPolicy | None = None,
    approved_by: str | None = None,
    allow_draft: bool = False,
    push: bool = False,
    base_course_manifest: dict[str, Any] | None = None,
    expected_course_sha256: str | None = None,
    base_mode: str | None = None,
    course_overrides: dict[str, Any] | None = None,
) -> PublishResult:
    """Retry a previously failed publish without regenerating the video or article."""
    return publish_bundle(
        bundle_dir,
        policy=policy,
        approved_by=approved_by,
        allow_draft=allow_draft,
        push=push,
        base_course_manifest=base_course_manifest,
        expected_course_sha256=expected_course_sha256,
        base_mode=base_mode,
        course_overrides=course_overrides,
        enforce_retry_limit=True,
    )
