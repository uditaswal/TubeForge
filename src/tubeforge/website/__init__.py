"""ProtoTech website companion content exporter, validator and least-privilege Git publisher.

Turns an existing TubeForge educational tech video's artifacts (research, script, proofs, chapters,
quizzes, companion GitHub repo) into a validated local website content bundle containing:
- Companion Markdown article with structured frontmatter and editorial-override preservation
- Validated interactive lab JSON configurations (plus structured component requests when a needed
  component is not yet supported by the website)
- Validated website quiz JSON (preserving original GitHub exercises untouched)
- Safe, idempotent Learn course manifest updates with conflict detection

Remote publishing to ``prototech-content`` is disabled by default and hard-blocked until the
authoritative ``prototech-content`` repository contract is loaded and verified.
"""
from __future__ import annotations

from tubeforge.website.contract import ComponentSpec, WebsiteContract, load_contract
from tubeforge.website.courses import ManifestConflictError, merge_course_manifest
from tubeforge.website.exporter import (
    ExportResult,
    attach_youtube_metadata,
    backfill_candidates,
    discover_longform_episode,
    export_bundle,
    load_bundle_state,
    preview_bundle,
    stage_release_files,
)
from tubeforge.website.publisher import PublishBlockedError, PublishResult, dry_run_publish, publish_bundle, retry_publish
from tubeforge.website.validator import ValidationIssue, ValidationReport, validate_bundle, validate_bundle_dir

__all__ = [
    "ComponentSpec",
    "ExportResult",
    "ManifestConflictError",
    "PublishBlockedError",
    "PublishResult",
    "ValidationIssue",
    "ValidationReport",
    "WebsiteContract",
    "attach_youtube_metadata",
    "backfill_candidates",
    "discover_longform_episode",
    "dry_run_publish",
    "export_bundle",
    "load_bundle_state",
    "load_contract",
    "merge_course_manifest",
    "preview_bundle",
    "publish_bundle",
    "retry_publish",
    "stage_release_files",
    "validate_bundle",
    "validate_bundle_dir",
]
