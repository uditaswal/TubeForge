"""Least-privilege Git content publisher for ``prototech-content``.

Security and reliability invariants enforced in code:
- Requires the target branch to ALREADY be checked out BEFORE validating the contract or
  destinations (never silently switches branches).
- Binds live validation to exact file bytes (``validate_bundle_dir_with_bytes``) and checks for
  TOCTOU mutations between validation and write.
- Preflights the ENTIRE update in memory before writing any file: branch check, clean index,
  clean planned working-tree files, destination/symlink safety, conflict-checked course merge,
  and Draft 2020-12 schema validation of the final merged course manifest.
- Places course locks outside content folders (``$TMPDIR/tubeforge-course-locks/``) and stages
  atomic course writes via ``.git/`` so ``courses/`` never contains stray files.
- Restores original files and Git index on any write or Git failure.
- Commits strictly approved content files via ``git commit --only -- <planned_files>``.
- Restricts ``GIT_ASKPASS`` for opt-in ``push=True`` to verified ``https://`` remotes (rejecting
  credentialed/non-HTTPS URLs), host-checks prompts, uses a minimal sanitized environment, always
  cleans up the ephemeral helper script, and redacts tokens from diagnostics.
- Never calls Cloudflare builds, deploy hooks, or CI workflows.
"""
from __future__ import annotations

import json
import os
import stat
import subprocess
import tempfile
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import urlparse

from jsonschema import Draft202012Validator, FormatChecker

from tubeforge.website.contract import WebsiteContract, load_contract
from tubeforge.website.courses import atomic_write_json, locked_course_file, merge_course_manifest
from tubeforge.website.exporter import load_bundle_state
from tubeforge.website.validator import SAFE_SLUG_RE, sha256_bytes, validate_bundle_dir_with_bytes


FORBIDDEN_DEST_PREFIXES: tuple[str, ...] = (".github", ".git", "tools", "schemas")
ALLOWED_CONTENT_ROOTS: frozenset[str] = frozenset({"blog", "courses", "labs", "quizzes", "assets"})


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


def _plan_target_files(bundle_dir: Path, bundle_meta: dict[str, Any], contract: WebsiteContract) -> list[tuple[str, Path, str]]:
    """Return ``[(bundle_rel, source_path, repo_dest_rel), ...]`` for validated content files.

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


def _git(repo: Path, *args: str, env: dict[str, str] | None = None) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    )
    return proc.stdout.strip()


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
) -> tuple[dict[str, Any], WebsiteContract, dict[str, bytes], list[str]]:
    reasons: list[str] = []

    # Step 1: Check target branch BEFORE loading contract or validating destinations!
    branch_errors = _check_target_branch_checked_out(policy.repo_path, policy.target_branch)
    reasons.extend(branch_errors)

    contract = load_contract(policy.repo_path or None)
    live_report, approved_bytes = validate_bundle_dir_with_bytes(
        bundle_dir,
        contract,
        require_youtube_id=not allow_draft,
        verify_hashes=True,
        verify_contract_match=contract.verified,
    )
    if not live_report.ok:
        summary = "; ".join(f"{e.code}: {e.message}" for e in live_report.errors[:4])
        reasons.append(f"Live bundle validation failed ({len(live_report.errors)} error(s)): {summary}")

    try:
        state = load_bundle_state(bundle_dir)
    except Exception as exc:
        reasons.append(f"Unable to load bundle state cleanly: {exc}")
        state = {"bundle": {}, "validation": live_report.to_dict(), "publish_state": {}}
    meta = state["bundle"]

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
        planned = _plan_target_files(bundle_dir, meta, contract)
    except PublishBlockedError as exc:
        reasons.append(str(exc))
        planned = []

    for rel, src, rel_dest in planned:
        if src.is_symlink() or not src.is_file():
            reasons.append(f"Planned source artifact missing or symlinked: {rel} -> {rel_dest}")
        elif live_report.ok and rel not in approved_bytes:
            reasons.append(f"Planned source artifact was not bound during validation: {rel}")

    return state, contract, approved_bytes, reasons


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
    state, contract, _, reasons = _evaluate_gates(
        bundle_dir,
        active_policy,
        approved_by=approved_by,
        allow_draft=allow_draft or active_policy.publish_mode == "draft",
    )
    meta = state["bundle"]
    try:
        planned = [dest for _, _, dest in _plan_target_files(bundle_dir, meta, contract)]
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


def _validate_https_remote_host(remote_url: str) -> str:
    """Require an HTTPS remote with no embedded userinfo and return its normalized host."""
    parsed = urlparse(remote_url.strip())
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or "@" in parsed.netloc:
        raise PublishBlockedError(
            f"Refusing remote push to non-HTTPS or credential-bearing remote URL: {remote_url!r}"
        )
    return parsed.hostname.lower()


@contextmanager
def _least_privilege_git_env(token_env_var: str, expected_host: str) -> Iterator[dict[str, str]]:
    """Create a host-restricted ephemeral GIT_ASKPASS helper with a minimal sanitized environment."""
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
        # Restrict credential response to the intended HTTPS host; read token only from env at runtime.
        script = (
            "#!/bin/sh\n"
            "PROMPT=\"$1\"\n"
            "case \"$PROMPT\" in\n"
            f"  *\"{expected_host}\"*) ;;\n"
            "  *) exit 1 ;;\n"
            "esac\n"
            "case \"$PROMPT\" in\n"
            "  *Username*|*username*) printf '%s\\n' 'x-access-token' ;;\n"
            f"  *Password*|*password*) printf '%s\\n' \"${{{token_env_var}}}\" ;;\n"
            "  *) exit 1 ;;\n"
            "esac\n"
        )
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(script)
        os.chmod(script_path, stat.S_IRUSR | stat.S_IXUSR)
        # Minimal sanitized environment (do not leak unrelated parent env vars or secrets)
        minimal_env: dict[str, str] = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(tmp_dir),
            "TMPDIR": str(tmp_dir),
            "LANG": os.environ.get("LANG", "C.UTF-8"),
            "LC_ALL": os.environ.get("LC_ALL", "C.UTF-8"),
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_ASKPASS": str(script_path),
            "GCM_INTERACTIVE": "never",
            token_env_var: token,
        }
        yield minimal_env
    finally:
        script_path.unlink(missing_ok=True)


def _update_publish_state(bundle_dir: Path, **updates: Any) -> None:
    path = bundle_dir / "publish-state.json"
    data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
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


def publish_bundle(
    bundle_dir: Path,
    *,
    policy: PublishPolicy | None = None,
    approved_by: str | None = None,
    allow_draft: bool = False,
    push: bool = False,
    base_course_manifest: dict[str, Any] | None = None,
    expected_course_sha256: str | None = None,
    course_overrides: dict[str, Any] | None = None,
) -> PublishResult:
    """Preflight, atomically write, and commit a validated content bundle into ``prototech-content``."""
    bundle_dir = Path(os.path.abspath(str(bundle_dir)))
    active_policy = policy or PublishPolicy.from_runtime_settings()
    state, contract, approved_bytes, reasons = _evaluate_gates(
        bundle_dir,
        active_policy,
        approved_by=approved_by,
        allow_draft=allow_draft or active_policy.publish_mode == "draft",
    )
    meta = state["bundle"]
    if reasons:
        raise PublishBlockedError("; ".join(reasons))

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
    planned_pairs = _plan_target_files(bundle_dir, meta, contract)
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

    # Preflight 4: Verify remote URL upfront if push=True before writing anything
    expected_push_host = ""
    if push:
        remote_url = _git(repo, "remote", "get-url", "origin")
        expected_push_host = _validate_https_remote_host(remote_url)

    # Preflight 5: TOCTOU check — verify on-disk files STILL match exact validated bytes right now
    for bundle_rel, src, _, _ in validated_targets:
        if src.is_symlink() or not src.is_file():
            raise PublishBlockedError(f"integrity.toctou_missing: Source file disappeared before publish: {bundle_rel}")
        current_bytes = src.read_bytes()
        if sha256_bytes(current_bytes) != sha256_bytes(approved_bytes[bundle_rel]):
            raise PublishBlockedError(
                f"integrity.toctou_changed: File '{bundle_rel}' changed between validation and publish."
            )

    patch = json.loads(approved_bytes["course-manifest-patch.json"].decode("utf-8"))
    course_rel_in_bundle = f"courses/{meta['course_id']}.json"
    incoming_course = json.loads(approved_bytes[course_rel_in_bundle].decode("utf-8"))
    course_target_rel = f"{contract.paths.courses_dir.rstrip('/')}/{meta['course_id']}.json"
    course_dest = next(dest for _, _, rel_dest, dest in validated_targets if rel_dest == course_target_rel)

    # Carry genuine pre-merge base hash/episode from explicit caller args OR patch metadata
    eff_expected_sha = expected_course_sha256 if expected_course_sha256 is not None else patch.get("repo_base_sha256")
    eff_base_ep = None if base_course_manifest is not None else patch.get("repo_base_episode")
    eff_overrides = course_overrides
    if eff_overrides is None:
        sidecar = bundle_dir.parent / "_courses" / f"{meta['course_id']}.overrides.json"
        if sidecar.is_file() and not sidecar.is_symlink():
            eff_overrides = json.loads(sidecar.read_text(encoding="utf-8"))

    attempts = int(state["publish_state"].get("attempts") or 0) + 1
    commit_msg = f"content({meta['course_id']}): publish {meta['slug']}"
    backups: dict[Path, bytes | None] = {}
    created_dirs: list[Path] = []

    try:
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
            )
            _validate_merged_course_schema(merged_course, contract)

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
            with _least_privilege_git_env(active_policy.token_env_var, expected_push_host) as env:
                _git(repo, "-c", "credential.helper=", "push", "origin", active_policy.target_branch, env=env)
            pushed = True

        _update_publish_state(
            bundle_dir,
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
        # Roll back working-tree files & index cleanly if we touched anything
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
            bundle_dir,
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
    course_overrides: dict[str, Any] | None = None,
) -> PublishResult:
    """Retry a previously failed publish without regenerating the video or article."""
    bundle_dir = Path(os.path.abspath(str(bundle_dir)))
    active_policy = policy or PublishPolicy.from_runtime_settings()
    state = load_bundle_state(bundle_dir)["publish_state"]
    attempts = int(state.get("attempts") or 0)
    if attempts >= active_policy.max_retries:
        raise PublishBlockedError(
            f"Retry limit reached ({attempts}/{active_policy.max_retries}) for '{bundle_dir.name}'."
        )
    return publish_bundle(
        bundle_dir,
        policy=active_policy,
        approved_by=approved_by,
        allow_draft=allow_draft,
        push=push,
        base_course_manifest=base_course_manifest,
        expected_course_sha256=expected_course_sha256,
        course_overrides=course_overrides,
    )
