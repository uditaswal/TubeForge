"""Least-privilege Git content publisher for ``prototech-content``.

Security and reliability invariants enforced in code:
- Re-validates the exact on-disk bundle files and SHA-256 hashes against the CURRENT verified
  contract before any dry-run approval or Git write (never trusts saved validation reports).
- Rejects unrelated staged changes in the Git index, symlink escapes, path traversal, and
  forbidden destinations (``.github/``, ``tools/``, ``schemas/``, ``.git/``).
- Commits strictly the approved content files via ``git commit --only -- <files>``.
- Uses file-locked, atomic, conflict-checked course manifest merging.
- Uses an ephemeral ``0700`` ``GIT_ASKPASS`` helper (with ``-c credential.helper=`` and
  ``GIT_CONFIG_NOSYSTEM=1``) when ``push=True``, reading ONLY from ``TUBEFORGE_PROTOTECH_CONTENT_TOKEN``
  and redacting any secret from diagnostics.
- Never calls Cloudflare builds, deploy hooks, or CI workflows.
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import tempfile
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterator

from tubeforge.website.contract import WebsiteContract, load_contract
from tubeforge.website.courses import merge_and_write_course_file
from tubeforge.website.exporter import load_bundle_state
from tubeforge.website.validator import validate_bundle_dir


FORBIDDEN_DEST_PREFIXES: tuple[str, ...] = (".github", ".git", "tools", "schemas")
ALLOWED_CONTENT_ROOTS: frozenset[str] = frozenset({"blog", "courses", "labs", "quizzes", "assets"})


class PublishBlockedError(RuntimeError):
    """Raised when safety, contract, integrity, index, approval, or validation gates block publishing."""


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


def _plan_target_files(bundle_dir: Path, bundle_meta: dict[str, Any], contract: WebsiteContract) -> list[tuple[Path, str]]:
    """Map validated local bundle files to authoritative ``prototech-content`` paths.

    Note: pending ``component-requests/`` stay in TubeForge's local bundle and are NOT copied into
    ``prototech-content`` content folders (which only accept ``blog/``, ``courses/``, ``labs/``,
    ``quizzes/``, and ``assets/``).
    """
    slug = str(bundle_meta["slug"])
    course_id = str(bundle_meta["course_id"])
    mapping: list[tuple[Path, str]] = [
        (bundle_dir / "article.md", contract.paths.article_relpath(slug)),
    ]
    for lab_id in bundle_meta.get("lab_ids") or []:
        mapping.append((bundle_dir / "labs" / f"{lab_id}.json", f"{contract.paths.labs_dir.rstrip('/')}/{lab_id}.json"))
    quiz_id = bundle_meta.get("quiz_id")
    if quiz_id:
        mapping.append((bundle_dir / "quizzes" / f"{quiz_id}.json", f"{contract.paths.quizzes_dir.rstrip('/')}/{quiz_id}.json"))
    mapping.append((bundle_dir / "courses" / f"{course_id}.json", f"{contract.paths.courses_dir.rstrip('/')}/{course_id}.json"))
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
    # Check every existing ancestor and the target path itself for symlinks before resolving
    cursor = repo_resolved
    for part in parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise PublishBlockedError(f"Symlink escape rejected at '{cursor.relative_to(repo_resolved)}'.")

    dest_resolved = (repo_resolved / rel_path).resolve()
    if not dest_resolved.is_relative_to(repo_resolved):
        raise PublishBlockedError(f"Destination escapes repository root: {rel_dest!r}")
    return dest_resolved


def _evaluate_gates(
    bundle_dir: Path,
    policy: PublishPolicy,
    contract: WebsiteContract,
    *,
    approved_by: str | None,
    allow_draft: bool,
) -> tuple[dict[str, Any], list[str]]:
    state = load_bundle_state(bundle_dir)
    meta = state["bundle"]
    reasons: list[str] = []

    # Live read-only integrity + schema validation against the CURRENT contract (never trust saved ok)
    live_report = validate_bundle_dir(
        bundle_dir,
        contract,
        require_youtube_id=not allow_draft,
        verify_hashes=True,
        verify_contract_match=contract.verified,
    )
    if not live_report.ok:
        summary = "; ".join(f"{e.code}: {e.message}" for e in live_report.errors[:4])
        reasons.append(f"Live bundle validation failed ({len(live_report.errors)} error(s)): {summary}")

    if not policy.publishing_enabled:
        reasons.append("Website publishing is disabled (website.publishing_enabled=false).")

    if not contract.verified:
        detail = ", ".join((*contract.missing_files, *contract.invalid_files)) or "repo_path"
        reasons.append(f"prototech-content contract is unverified ({contract.status}): {detail}.")

    if not allow_draft and meta.get("youtube_pending"):
        reasons.append("YouTube videoId is still pending; refusing to publish non-draft content without real video link.")

    if policy.require_approval and not (approved_by and approved_by.strip()):
        reasons.append("Manual operator approval is required before publishing (pass approved_by).")

    # Verify every planned source exists right now (never silently skip missing files)
    for src, rel_dest in _plan_target_files(bundle_dir, meta, contract):
        if src.is_symlink() or not src.is_file():
            reasons.append(f"Planned source artifact missing or symlinked: {src.name} -> {rel_dest}")

    return state, reasons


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
    contract = load_contract(active_policy.repo_path or None)
    state, reasons = _evaluate_gates(
        bundle_dir,
        active_policy,
        contract,
        approved_by=approved_by,
        allow_draft=allow_draft or active_policy.publish_mode == "draft",
    )
    meta = state["bundle"]
    planned = [dest for _, dest in _plan_target_files(bundle_dir, meta, contract)]
    commit_msg = f"content({meta['course_id']}): publish {meta['slug']}"
    return PublishResult(
        dry_run=True,
        published=False,
        pushed=False,
        slug=meta["slug"],
        episode_id=meta["episode_id"],
        target_branch=active_policy.target_branch,
        commit_message=commit_msg,
        revision_sha=None,
        planned_files=planned,
        blocked_reasons=reasons,
        contract_status=contract.status,
    )


def _git(repo: Path, *args: str, env: dict[str, str] | None = None) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    )
    return proc.stdout.strip()


@contextmanager
def _least_privilege_git_env(token_env_var: str) -> Iterator[dict[str, str]]:
    """Create an isolated GIT_ASKPASS helper reading ONLY from ``token_env_var`` (no URL/file leaks)."""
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
        # Read username/token exclusively from environment at runtime; never write token bytes to disk!
        script = (
            "#!/bin/sh\n"
            "case \"$1\" in\n"
            "  *Username*|*username*) printf '%s\\n' 'x-access-token' ;;\n"
            f"  *) printf '%s\\n' \"${{{token_env_var}}}\" ;;\n"
            "esac\n"
        )
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(script)
        os.chmod(script_path, stat.S_IRUSR | stat.S_IXUSR)
        env = {
            **os.environ,
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_ASKPASS": str(script_path),
            "GCM_INTERACTIVE": "never",
        }
        yield env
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


def publish_bundle(
    bundle_dir: Path,
    *,
    policy: PublishPolicy | None = None,
    approved_by: str | None = None,
    allow_draft: bool = False,
    push: bool = False,
    base_course_manifest: dict[str, Any] | None = None,
    expected_course_sha256: str | None = None,
) -> PublishResult:
    """Commit a live-validated content bundle into a verified local ``prototech-content`` checkout."""
    bundle_dir = Path(os.path.abspath(str(bundle_dir)))
    active_policy = policy or PublishPolicy.from_runtime_settings()
    contract = load_contract(active_policy.repo_path or None)
    state, reasons = _evaluate_gates(
        bundle_dir,
        active_policy,
        contract,
        approved_by=approved_by,
        allow_draft=allow_draft or active_policy.publish_mode == "draft",
    )
    meta = state["bundle"]
    if reasons:
        raise PublishBlockedError("; ".join(reasons))

    assert contract.repo_path is not None
    repo = contract.repo_path
    if not (repo / ".git").exists():
        raise PublishBlockedError(f"prototech-content path is not a Git repository: {repo}")

    # Blocker 3 guard: reject ANY pre-existing staged files in the target repo index before touching anything
    pre_staged = [line for line in _git(repo, "diff", "--cached", "--name-only").splitlines() if line.strip()]
    if pre_staged:
        raise PublishBlockedError(
            f"Refusing to publish while unrelated staged changes exist in repository index: {', '.join(pre_staged)}"
        )

    planned_pairs = _plan_target_files(bundle_dir, meta, contract)
    validated_targets: list[tuple[Path, str, Path]] = []
    for src, rel_dest in planned_pairs:
        if src.is_symlink() or not src.is_file():
            raise PublishBlockedError(f"Missing or symlinked source file: {src}")
        dest = _validate_safe_destination(repo, rel_dest)
        validated_targets.append((src, rel_dest, dest))

    attempts = int(state["publish_state"].get("attempts") or 0) + 1
    commit_msg = f"content({meta['course_id']}): publish {meta['slug']}"
    planned_rel: list[str] = []

    try:
        current_branch = _git(repo, "rev-parse", "--abbrev-ref", "HEAD")
        if current_branch != active_policy.target_branch:
            _git(repo, "checkout", active_policy.target_branch)

        patch = json.loads((bundle_dir / "course-manifest-patch.json").read_text(encoding="utf-8"))
        incoming_course = json.loads((bundle_dir / "courses" / f"{meta['course_id']}.json").read_text(encoding="utf-8"))
        course_target_rel = f"{contract.paths.courses_dir.rstrip('/')}/{meta['course_id']}.json"

        for src, rel_dest, dest in validated_targets:
            dest.parent.mkdir(parents=True, exist_ok=True)
            if rel_dest == course_target_rel:
                merge_and_write_course_file(
                    dest,
                    incoming_course,
                    episode_entry=patch["episode"],
                    base_manifest=base_course_manifest,
                    expected_base_sha256=expected_course_sha256,
                )
            else:
                shutil.copy2(src, dest)
            planned_rel.append(rel_dest)

        _git(repo, "add", "--", *planned_rel)
        staged = [line for line in _git(repo, "diff", "--cached", "--name-only").splitlines() if line.strip()]
        unexpected = sorted(set(staged) - set(planned_rel))
        if unexpected:
            raise PublishBlockedError(f"Unexpected files staged in index: {', '.join(unexpected)}")
        if staged:
            _git(repo, "commit", "--only", "-m", commit_msg, "--", *planned_rel)
        rev = _git(repo, "rev-parse", "HEAD")

        pushed = False
        if push:
            with _least_privilege_git_env(active_policy.token_env_var) as env:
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
        raise


def retry_publish(
    bundle_dir: Path,
    *,
    policy: PublishPolicy | None = None,
    approved_by: str | None = None,
    allow_draft: bool = False,
    push: bool = False,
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
    )
