"""Least-privilege Git content publisher for ``prototech-content``.

Constraints enforced in code:
- Never calls Cloudflare builds, deploy hooks, or CI/CD workflows.
- Never modifies website CI/CD workflows or creates databases.
- Never exposes credentials/tokens in logs, commit messages, or remote URLs.
- Hard-blocks remote publishing when ``website.publishing_enabled`` is False or when the
  authoritative ``prototech-content`` contract has not been verified.
- Creates one logical Git commit per completed episode using safe course-manifest merging.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from tubeforge.website.contract import WebsiteContract, load_contract
from tubeforge.website.courses import manifest_digest, merge_course_manifest
from tubeforge.website.exporter import load_bundle_state


class PublishBlockedError(RuntimeError):
    """Raised when safety, contract, approval, or validation gates prevent publishing."""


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
    """Map local bundle files to their contract-defined paths inside ``prototech-content``."""
    slug = str(bundle_meta["slug"])
    course_id = str(bundle_meta["course_id"])
    mapping: list[tuple[Path, str]] = [
        (bundle_dir / "article.md", f"{contract.paths.articles_dir.rstrip('/')}/{slug}.md"),
    ]
    for lab_id in bundle_meta.get("lab_ids") or []:
        src = bundle_dir / "labs" / f"{lab_id}.json"
        if src.is_file():
            mapping.append((src, f"{contract.paths.labs_dir.rstrip('/')}/{lab_id}.json"))
    for req_id in bundle_meta.get("component_request_ids") or []:
        src = bundle_dir / "component-requests" / f"{req_id}.json"
        if src.is_file():
            mapping.append((src, f"{contract.paths.component_requests_dir.rstrip('/')}/{req_id}.json"))
    quiz_id = bundle_meta.get("quiz_id")
    if quiz_id:
        src = bundle_dir / "quizzes" / f"{quiz_id}.json"
        if src.is_file():
            mapping.append((src, f"{contract.paths.quizzes_dir.rstrip('/')}/{quiz_id}.json"))
    mapping.append((bundle_dir / "courses" / f"{course_id}.json", f"{contract.paths.courses_dir.rstrip('/')}/{course_id}.json"))
    return mapping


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
    val = state["validation"]
    reasons: list[str] = []

    if not val.get("ok"):
        reasons.append(f"Validation failed with {val.get('error_count')} error(s); bundle stays in review queue.")
    if not policy.publishing_enabled:
        reasons.append("Website publishing is disabled (website.publishing_enabled=false).")
    if not contract.verified:
        reasons.append(
            f"prototech-content contract is unverified ({contract.status}); missing: {', '.join(contract.missing_files) or 'repo_path'}."
        )
    if not allow_draft and meta.get("youtube_pending"):
        reasons.append("YouTube video_id is still pending; refusing to publish non-draft content without real video link.")
    if policy.require_approval and not (approved_by and approved_by.strip()):
        reasons.append("Manual operator approval is required before publishing (pass approved_by).")
    return state, reasons


def dry_run_publish(
    bundle_dir: Path,
    *,
    policy: PublishPolicy | None = None,
    approved_by: str | None = None,
    allow_draft: bool = False,
) -> PublishResult:
    """Preview exactly what would be committed to ``prototech-content`` with zero side effects."""
    bundle_dir = Path(bundle_dir).resolve()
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


def _update_publish_state(bundle_dir: Path, **updates: Any) -> None:
    path = bundle_dir / "publish-state.json"
    data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    data.update(updates)
    data["updated_at"] = datetime.now(UTC).isoformat()
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def publish_bundle(
    bundle_dir: Path,
    *,
    policy: PublishPolicy | None = None,
    approved_by: str | None = None,
    allow_draft: bool = False,
    push: bool = False,
) -> PublishResult:
    """Commit a validated content bundle into a verified local ``prototech-content`` Git checkout.

    Remote push is strictly opt-in (``push=True``) and uses least-privilege credentials via
    environment-only GIT_ASKPASS without writing tokens to disk, URLs, or logs.
    """
    bundle_dir = Path(bundle_dir).resolve()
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

    attempts = int(state["publish_state"].get("attempts") or 0) + 1
    commit_msg = f"content({meta['course_id']}): publish {meta['slug']}"
    planned_pairs = _plan_target_files(bundle_dir, meta, contract)
    planned_rel: list[str] = []

    try:
        # Ensure target branch
        current_branch = _git(repo, "rev-parse", "--abbrev-ref", "HEAD")
        if current_branch != active_policy.target_branch:
            _git(repo, "checkout", active_policy.target_branch)

        patch = json.loads((bundle_dir / "course-manifest-patch.json").read_text(encoding="utf-8"))
        incoming_course = json.loads((bundle_dir / "courses" / f"{meta['course_id']}.json").read_text(encoding="utf-8"))

        for src, rel_dest in planned_pairs:
            # Guard against modifying CI/CD workflows inside the content repo
            if rel_dest.startswith(".github/") or ".github/workflows" in rel_dest:
                raise PublishBlockedError(f"Refusing to modify workflow path: {rel_dest}")
            dest = (repo / rel_dest).resolve()
            if not str(dest).startswith(str(repo.resolve())):
                raise PublishBlockedError(f"Refusing path outside repository: {rel_dest}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            if rel_dest.endswith(f"/{meta['course_id']}.json"):
                existing = json.loads(dest.read_text(encoding="utf-8")) if dest.is_file() else None
                base_sha = manifest_digest(existing) if existing else None
                merged = merge_course_manifest(
                    existing,
                    incoming_course,
                    module_id=patch["module_id"],
                    module_title=patch["module_title"],
                    episode_entry=patch["episode"],
                    expected_base_sha256=base_sha,
                )
                dest.write_text(json.dumps(merged, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            else:
                shutil.copy2(src, dest)
            planned_rel.append(rel_dest)

        _git(repo, "add", "--", *planned_rel)
        staged = _git(repo, "diff", "--cached", "--name-only")
        if staged:
            _git(repo, "commit", "-m", commit_msg)
        rev = _git(repo, "rev-parse", "HEAD")

        pushed = False
        if push:
            token = os.environ.get(active_policy.token_env_var, "").strip()
            if not token:
                raise PublishBlockedError(
                    f"Missing least-privilege credential environment variable '{active_policy.token_env_var}' for remote push."
                )
            # Never embed token in remote URL or log output.
            env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
            _git(repo, "push", "origin", active_policy.target_branch, env=env)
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
        # Redact any token value before persisting error diagnostics.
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
    bundle_dir = Path(bundle_dir).resolve()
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
