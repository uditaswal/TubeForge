#!/usr/bin/env python3
"""ProtoTech website companion content CLI.

Supports local generation, strictly read-only validation, preview, dry-run publishing,
verified local commit publishing, retry, YouTube metadata attachment, and explicit
historical backfill without modifying existing video stages or companion GitHub repos.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from tubeforge.core import runtime_settings  # noqa: E402
from tubeforge.website.contract import load_contract  # noqa: E402
from tubeforge.website.exporter import (  # noqa: E402
    attach_youtube_metadata,
    backfill_candidates,
    discover_longform_episode,
    export_bundle,
    preview_bundle,
    stage_release_files,
)
from tubeforge.website.publisher import (  # noqa: E402
    PublishBlockedError,
    PublishPolicy,
    dry_run_publish,
    publish_bundle,
    retry_publish,
)
from tubeforge.website.validator import validate_bundle_dir  # noqa: E402


def _default_export_dir() -> Path:
    val = str(runtime_settings.shared().value("website.export_dir", "data/website-content"))
    path = Path(val)
    return path if path.is_absolute() else ROOT / path


def _default_repo_path() -> str | None:
    val = str(runtime_settings.shared().value("website.repo_path", "") or "").strip()
    return val or None


def _default_base_url() -> str:
    return str(runtime_settings.shared().value("website.base_url", "https://prototech.co.in"))


def _resolve_bundle_dir(slug_or_path: str, export_dir: Path) -> Path:
    candidate = Path(slug_or_path)
    if candidate.is_dir() and (candidate / "bundle.json").is_file():
        return Path(os.path.abspath(str(candidate)))
    return Path(os.path.abspath(str(export_dir / slug_or_path)))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="website_content_cli.py", description=__doc__)
    parser.add_argument("--export-dir", type=Path, default=None, help="Override local website content export directory")
    parser.add_argument("--repo-path", default=None, help="Override local prototech-content repository path")
    sub = parser.add_subparsers(dest="command", required=True)

    for cmd_name in ("generate", "export"):
        gen = sub.add_parser(cmd_name, help="Generate and validate a local ProtoTech website content bundle")
        gen.add_argument("--config", type=Path, required=True, help="Path to config/longform-tech/<episode>")
        gen.add_argument("--work", type=Path, default=None, help="Path to data/longform-tech/<episode>")
        gen.add_argument("--article-file", type=Path, default=None, help="Authored Markdown companion article file")
        gen.add_argument("--youtube-id", default=None, help="Real uploaded YouTube video ID (omit if not yet uploaded)")
        gen.add_argument("--playlist-id", default=None, help="YouTube playlist ID")
        gen.add_argument("--base-url", default=None, help="Override canonical website base URL")

    val = sub.add_parser("validate", help="Read-only validation of an exported local website content bundle")
    val.add_argument("bundle", help="Bundle slug or directory path")
    val.add_argument("--require-youtube-id", action="store_true")

    prev = sub.add_parser("preview", help="Preview a pending local website content bundle")
    prev.add_argument("bundle", help="Bundle slug or directory path")

    dry = sub.add_parser("dry-run", help="Simulate publishing a bundle to prototech-content without writing")
    dry.add_argument("bundle", help="Bundle slug or directory path")
    dry.add_argument("--approved-by", default=None)
    dry.add_argument("--allow-draft", action="store_true")

    pub = sub.add_parser("publish", help="Commit a validated bundle to a verified prototech-content repo")
    pub.add_argument("bundle", help="Bundle slug or directory path")
    pub.add_argument("--approved-by", default=None)
    pub.add_argument("--allow-draft", action="store_true")
    pub.add_argument("--expected-course-sha256", default=None, help="Optional expected SHA-256 of target repo course manifest")
    pub.add_argument("--push", action="store_true", help="Push to remote origin (disabled by default)")

    ret = sub.add_parser("retry", help="Retry a previously failed website publish without regenerating the video")
    ret.add_argument("bundle", help="Bundle slug or directory path")
    ret.add_argument("--approved-by", default=None)
    ret.add_argument("--allow-draft", action="store_true")
    ret.add_argument("--expected-course-sha256", default=None, help="Optional expected SHA-256 of target repo course manifest")
    ret.add_argument("--push", action="store_true")

    yt = sub.add_parser("attach-youtube", help="Attach a real YouTube video ID to an exported bundle and re-validate")
    yt.add_argument("bundle", help="Bundle slug or directory path")
    yt.add_argument("--video-id", required=True)
    yt.add_argument("--playlist-id", default=None)

    bf = sub.add_parser("backfill", help="List or explicitly export existing tech episodes locally (never auto-publishes)")
    bf.add_argument("--config-root", type=Path, default=ROOT / "config" / "longform-tech")
    bf.add_argument("--work-root", type=Path, default=ROOT / "data" / "longform-tech")
    bf.add_argument("--slugs", nargs="*", default=None, help="Explicitly export only these episode folder names/slugs")

    stg = sub.add_parser("stage-release", help="Copy only validated, declared release files into a fresh empty directory")
    stg.add_argument("bundle", help="Bundle slug or directory path")
    stg.add_argument("--out", type=Path, required=True, help="Empty output directory for clean manual release files")
    stg.add_argument("--require-youtube-id", action="store_true")

    sub.add_parser("contract", help="Inspect prototech-content contract discovery and verification status")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    export_dir = Path(os.path.abspath(str(args.export_dir or _default_export_dir())))
    repo_path = args.repo_path if args.repo_path is not None else _default_repo_path()

    if args.command == "contract":
        contract = load_contract(repo_path)
        print(json.dumps(contract.to_summary(), indent=2))
        return 0

    if args.command in ("generate", "export"):
        source = discover_longform_episode(
            args.config,
            args.work,
            youtube_video_id=args.youtube_id,
            youtube_playlist_id=args.playlist_id,
            article_file=args.article_file,
            base_url=args.base_url or _default_base_url(),
            repo_root=ROOT,
        )
        res = export_bundle(source, export_dir, repo_path=repo_path)
        print(
            json.dumps(
                {
                    "bundle_dir": str(res.bundle_dir),
                    "slug": res.bundle.slug,
                    "episode_id": res.bundle.episode_id,
                    "article_url": source.article_url,
                    "validation": res.validation.to_dict(),
                    "publish_state": res.publish_state,
                    "written_files": res.written_files,
                },
                indent=2,
            )
        )
        return 0 if res.validation.ok else 1

    if args.command == "validate":
        bundle_dir = _resolve_bundle_dir(args.bundle, export_dir)
        contract = load_contract(repo_path)
        report = validate_bundle_dir(
            bundle_dir,
            contract,
            require_youtube_id=args.require_youtube_id,
            verify_hashes=True,
            verify_contract_match=contract.verified,
        )
        print(json.dumps(report.to_dict(), indent=2))
        return 0 if report.ok else 1

    if args.command == "preview":
        bundle_dir = _resolve_bundle_dir(args.bundle, export_dir)
        print(json.dumps(preview_bundle(bundle_dir), indent=2))
        return 0

    if args.command in ("dry-run", "publish", "retry"):
        bundle_dir = _resolve_bundle_dir(args.bundle, export_dir)
        policy = PublishPolicy.from_runtime_settings()
        if repo_path:
            policy = PublishPolicy(
                publishing_enabled=policy.publishing_enabled,
                repo_path=repo_path,
                target_branch=policy.target_branch,
                publish_mode=policy.publish_mode,
                require_approval=policy.require_approval,
                max_retries=policy.max_retries,
            )
        if args.command == "dry-run":
            out = dry_run_publish(bundle_dir, policy=policy, approved_by=args.approved_by, allow_draft=args.allow_draft)
            print(json.dumps(out.to_dict(), indent=2))
            return 0
        try:
            if args.command == "publish":
                out = publish_bundle(
                    bundle_dir,
                    policy=policy,
                    approved_by=args.approved_by,
                    allow_draft=args.allow_draft,
                    push=args.push,
                    expected_course_sha256=args.expected_course_sha256,
                )
            else:
                out = retry_publish(
                    bundle_dir,
                    policy=policy,
                    approved_by=args.approved_by,
                    allow_draft=args.allow_draft,
                    push=args.push,
                    expected_course_sha256=args.expected_course_sha256,
                )
            print(json.dumps(out.to_dict(), indent=2))
            return 0
        except PublishBlockedError as exc:
            print(json.dumps({"blocked": True, "reason": str(exc)}, indent=2))
            return 2

    if args.command == "attach-youtube":
        bundle_dir = _resolve_bundle_dir(args.bundle, export_dir)
        res = attach_youtube_metadata(
            bundle_dir,
            video_id=args.video_id,
            playlist_id=args.playlist_id,
            repo_path=repo_path,
            repo_root=ROOT,
        )
        print(json.dumps({"bundle_dir": str(res.bundle_dir), "validation": res.validation.to_dict(), "publish_state": res.publish_state}, indent=2))
        return 0 if res.validation.ok else 1

    if args.command == "stage-release":
        bundle_dir = _resolve_bundle_dir(args.bundle, export_dir)
        try:
            manifest = stage_release_files(
                bundle_dir,
                args.out,
                repo_path=repo_path,
                require_youtube_id=args.require_youtube_id,
            )
            print(json.dumps(manifest, indent=2))
            return 0
        except ValueError as exc:
            print(json.dumps({"blocked": True, "reason": str(exc)}, indent=2))
            return 2

    if args.command == "backfill":
        candidates = backfill_candidates(args.config_root, args.work_root)
        if not args.slugs:
            print(json.dumps({"mode": "list_only", "count": len(candidates), "candidates": candidates}, indent=2))
            return 0
        wanted = set(args.slugs)
        exported = []
        for cand in candidates:
            if cand["folder"] in wanted or cand["slug"] in wanted:
                src = discover_longform_episode(
                    Path(cand["config_dir"]),
                    Path(cand["work_dir"]) if cand["work_dir"] else None,
                    base_url=_default_base_url(),
                    repo_root=ROOT,
                )
                res = export_bundle(src, export_dir, repo_path=repo_path)
                exported.append({"slug": res.bundle.slug, "ok": res.validation.ok, "status": res.publish_state["status"], "bundle_dir": str(res.bundle_dir)})
        print(json.dumps({"mode": "local_export_only", "exported": exported}, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
