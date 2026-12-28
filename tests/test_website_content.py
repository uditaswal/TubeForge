"""Scoped unit tests for the ProtoTech website content exporter, validator, course merger and publisher."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from tubeforge.website.article import MANUAL_END, MANUAL_START, parse_frontmatter
from tubeforge.website.contract import load_contract
from tubeforge.website.courses import ManifestConflictError, manifest_digest, merge_course_manifest
from tubeforge.website.exporter import (
    attach_youtube_metadata,
    backfill_candidates,
    discover_longform_episode,
    export_bundle,
    preview_bundle,
)
from tubeforge.website.publisher import PublishBlockedError, PublishPolicy, dry_run_publish, publish_bundle, retry_publish
from tubeforge.website.validator import validate_bundle


def _make_sample_episode(tmp_path: Path, slug: str = "sd-ep03-latency") -> tuple[Path, Path]:
    cfg = tmp_path / "config" / slug
    cfg.mkdir(parents=True)
    work = tmp_path / "work" / slug
    work.mkdir(parents=True)

    spec = {
        "slug": slug,
        "title": "System Design for the AI Era — Ep 03: Latency, the Slow Tail and Capacity",
        "language": "en-US",
        "script": "script.lf",
        "youtube": {
            "summary": "Why green average latency dashboards hide slow user requests, and how fan-out and Little's Law shape capacity.",
            "learn": [
                "P50 vs P99 latency percentiles",
                "Tail amplification across 100 downstream calls",
                "Little's Law and connection-pool ceilings",
            ],
            "tags": ["system design", "p99 latency", "littles law"],
        },
        "description_extra": "Sources:\nTail at Scale: https://research.google/pubs/the-tail-at-scale/",
    }
    (cfg / "spec.json").write_text(json.dumps(spec, indent=2), encoding="utf-8")
    (cfg / "research.md").write_text(
        "# Sources\n- Dean & Barroso, The Tail at Scale: https://research.google/pubs/the-tail-at-scale/\n"
        "- Little's Law: https://en.wikipedia.org/wiki/Little%27s_law\n",
        encoding="utf-8",
    )
    (cfg / "script.lf").write_text(
        "## c00 | The average that lied\n"
        '@title {"h":"The average hides the tail"}\n'
        "Ninety-eight requests finish in 100 ms while two take 5 seconds.\n\n"
        "## c01 | One slow helper slows everyone\n"
        '@code {"title":"tail_calc.py","lang":"python","code":"p_slow = 1 - (0.99 ** 100)\\nprint(round(p_slow * 100, 1))"}\n'
        "One hundred independent calls each slow one percent of the time give sixty-three percent slow pages.\n\n"
        "## c02 | Little's Law and retry storms\n"
        '@bullets {"h":"Guardrails","items":["Deadlines","Jittered backoff","Bounded pools"]}\n'
        "Two hundred requests per second taking two seconds means four hundred in flight.\n",
        encoding="utf-8",
    )
    (cfg / "quizzes.json").write_text(
        json.dumps(
            {
                "title": "Latency & Capacity Quiz",
                "quizzes": [
                    {
                        "question": "100 independent calls each slow 1% of the time: how often is the page slow?",
                        "options": ["1%", "10%", "63%", "100%"],
                        "answer_index": 2,
                        "explanation": "1 - 0.99^100 is roughly 0.634, so about 63% of pages hit a slow backend call.",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (work / "chapters.txt").write_text(
        "0:00 The average that lied\n2:00 One slow helper slows everyone\n5:00 Little's Law and retry storms\n",
        encoding="utf-8",
    )
    return cfg, work


def _make_verified_content_repo(tmp_path: Path, *, supported_components: list[dict] | None = None) -> Path:
    repo = tmp_path / "prototech-content"
    repo.mkdir(parents=True)
    subprocess.run(["git", "-C", str(repo), "init", "-b", "main"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test Operator"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.com"], check=True, capture_output=True)
    (repo / "AGENTS.md").write_text("# Authoritative prototech-content agent rules\n", encoding="utf-8")
    (repo / "CONTENT_PUBLISHING_GUIDE.md").write_text("# Publishing Guide\n", encoding="utf-8")
    (repo / "schemas").mkdir()
    (repo / "schemas" / "article.schema.json").write_text(
        json.dumps({"required": ["id", "slug", "title", "description", "language", "status", "episode_id", "course_id", "youtube", "github"]}),
        encoding="utf-8",
    )
    (repo / "schemas" / "lab-components.json").write_text(
        json.dumps(
            {
                "components": supported_components
                if supported_components is not None
                else [
                    {
                        "component_id": "tail-latency-fanout-sim",
                        "domain": "system-design",
                        "title": "Tail Latency Fan-Out Simulator",
                        "implemented": True,
                        "required_config_keys": ["fanout_calls", "slow_call_probability_pct"],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "chore: init contract"], check=True, capture_output=True)
    return repo


def test_provisional_contract_generates_valid_local_bundle_and_blocks_remote_publish(tmp_path: Path):
    cfg, work = _make_sample_episode(tmp_path)
    export_root = tmp_path / "exports"

    source = discover_longform_episode(cfg, work)
    result = export_bundle(source, export_root)

    assert result.validation.ok is True
    assert result.validation.contract_verified is False
    assert result.publish_state["status"] == "pending_youtube_id"
    assert (result.bundle_dir / "article.md").is_file()
    assert len(result.bundle.labs) == 2
    # Both lab components are unsupported under provisional contract -> structured component requests created
    assert len(result.bundle.component_requests) == 2
    assert result.bundle.quiz is not None and len(result.bundle.quiz.questions) == 1

    preview = preview_bundle(result.bundle_dir)
    assert preview["slug"] == "sd-ep03-latency"
    assert preview["validation_ok"] is True

    dry = dry_run_publish(result.bundle_dir, policy=PublishPolicy(publishing_enabled=False))
    assert dry.dry_run is True
    assert any("disabled" in r for r in dry.blocked_reasons)
    assert any("unverified" in r for r in dry.blocked_reasons)

    with pytest.raises(PublishBlockedError):
        publish_bundle(result.bundle_dir, policy=PublishPolicy(publishing_enabled=True), approved_by="operator")


def test_idempotent_reexport_preserves_manual_edits_and_attaches_youtube_id(tmp_path: Path):
    cfg, work = _make_sample_episode(tmp_path)
    export_root = tmp_path / "exports"

    source = discover_longform_episode(cfg, work)
    first = export_bundle(source, export_root)
    article_path = first.bundle_dir / "article.md"

    # Operator adds a manual editorial note block and marks title as an editorial override
    original = article_path.read_text(encoding="utf-8")
    fm, body = parse_frontmatter(original)
    fm["title"] = "Custom Hand-Edited Title"
    fm["editorial_overrides"] = ["title"]
    body_with_manual = body + f"\n{MANUAL_START}\n## Operator Field Note\nMeasured at 42 ms p99 in staging.\n{MANUAL_END}\n"
    import yaml

    article_path.write_text(f"---\n{yaml.safe_dump(fm, sort_keys=False).strip()}\n---\n\n{body_with_manual}", encoding="utf-8")

    # Attach real YouTube ID without regenerating video
    updated = attach_youtube_metadata(first.bundle_dir, video_id="dQw4w9WgXcQ")
    new_text = (updated.bundle_dir / "article.md").read_text(encoding="utf-8")
    new_fm, new_body = parse_frontmatter(new_text)

    assert new_fm["title"] == "Custom Hand-Edited Title"
    assert new_fm["youtube"]["video_id"] == "dQw4w9WgXcQ"
    assert new_fm["youtube"]["pending"] is False
    assert "Measured at 42 ms p99 in staging." in new_body


def test_validator_rejects_js_injection_placeholders_and_broken_quiz(tmp_path: Path):
    cfg, work = _make_sample_episode(tmp_path)
    export_root = tmp_path / "exports"
    source = discover_longform_episode(cfg, work)
    res = export_bundle(source, export_root)
    bundle = res.bundle

    bundle.article_markdown += "\n<script>alert(1)</script>\nGITHUB_NOTES_LINK_TO_ADD\n"
    assert bundle.quiz is not None
    # Corrupt quiz answer index via a copy
    bad_q = bundle.quiz.questions[0]
    from tubeforge.website.models import QuizDefinition, QuizQuestion

    bundle.quiz = QuizDefinition(
        quiz_id=bundle.quiz.quiz_id,
        episode_id=bundle.quiz.episode_id,
        article_slug=bundle.quiz.article_slug,
        title=bundle.quiz.title,
        language=bundle.quiz.language,
        questions=[
            QuizQuestion(
                question_id=bad_q.question_id,
                question_type=bad_q.question_type,
                prompt=bad_q.prompt,
                options=bad_q.options,
                correct_indices=[99],
                explanation="",
            )
        ],
    )
    report = validate_bundle(bundle, load_contract(None), require_youtube_id=True)
    codes = {i.code for i in report.errors}
    assert report.ok is False
    assert report.review_queue is True
    assert "security.forbidden_embed" in codes
    assert "content.placeholder" in codes
    assert "youtube.missing_video_id" in codes
    assert "quiz.invalid_answer_index" in codes
    assert "quiz.missing_explanation" in codes


def test_course_manifest_safe_merge_preserves_other_episodes_and_detects_conflicts():
    existing = {
        "schema_version": 1,
        "course_id": "system-design-ai-era",
        "title": "System Design for the AI Era (Curated)",
        "editorial_overrides": ["title"],
        "modules": [
            {
                "module_id": "module-01-networking-scaling",
                "title": "Module 1",
                "order": 1,
                "episodes": [
                    {"episode_id": "system-design-ai-era:sd-ep01", "order": 1, "title": "Ep 01", "editorial_overrides": []},
                    {"episode_id": "system-design-ai-era:sd-ep02", "order": 2, "title": "Ep 02", "editorial_overrides": []},
                ],
            }
        ],
    }
    incoming = {
        "schema_version": 1,
        "course_id": "system-design-ai-era",
        "title": "Auto Title",
        "modules": [{"module_id": "module-01-networking-scaling", "title": "Module 1", "order": 1, "episodes": []}],
    }
    ep3 = {"episode_id": "system-design-ai-era:sd-ep03-latency", "order": 3, "title": "Ep 03", "editorial_overrides": []}
    merged = merge_course_manifest(
        existing,
        incoming,
        module_id="module-01-networking-scaling",
        module_title="Module 1",
        episode_entry=ep3,
    )
    assert merged["title"] == "System Design for the AI Era (Curated)"
    ids = [ep["episode_id"] for ep in merged["modules"][0]["episodes"]]
    assert ids == ["system-design-ai-era:sd-ep01", "system-design-ai-era:sd-ep02", "system-design-ai-era:sd-ep03-latency"]

    # Concurrent modification on the same episode triggers ManifestConflictError
    stale_base = json.loads(json.dumps(merged))
    stale_sha = manifest_digest(stale_base)
    merged["modules"][0]["episodes"][2]["title"] = "Edited concurrently by another agent"
    with pytest.raises(ManifestConflictError):
        merge_course_manifest(
            merged,
            incoming,
            module_id="module-01-networking-scaling",
            module_title="Module 1",
            episode_entry={**ep3, "title": "My Update"},
            base_manifest=stale_base,
            expected_base_sha256=stale_sha,
        )


def test_verified_contract_commits_one_logical_commit_and_handles_retry(tmp_path: Path):
    repo = _make_verified_content_repo(tmp_path)
    cfg, work = _make_sample_episode(tmp_path)
    export_root = tmp_path / "exports"

    contract = load_contract(repo)
    assert contract.verified is True
    assert contract.is_component_supported("tail-latency-fanout-sim") is True
    assert contract.is_component_supported("littles-law-queue-sim") is False

    source = discover_longform_episode(cfg, work, youtube_video_id="AbCdEf12345")
    res = export_bundle(source, export_root, contract=contract)
    assert res.validation.ok is True
    assert res.validation.publishable is True
    # One lab is supported, one lab emits a pending ComponentRequest
    assert len(res.bundle.component_requests) == 1
    assert res.bundle.component_requests[0].component_id == "littles-law-queue-sim"

    policy = PublishPolicy(
        publishing_enabled=True,
        repo_path=str(repo),
        target_branch="main",
        publish_mode="auto",
        require_approval=True,
        max_retries=2,
    )
    pub = publish_bundle(res.bundle_dir, policy=policy, approved_by="operator", push=False)
    assert pub.published is True
    assert pub.pushed is False
    assert pub.revision_sha is not None
    assert (repo / "content/articles/sd-ep03-latency.md").is_file()
    assert (repo / "content/courses/system-design-ai-era.json").is_file()
    assert (repo / "content/component-requests/req-littles-law-queue-sim.json").is_file()

    # Verify retry limit enforcement
    state_path = res.bundle_dir / "publish-state.json"
    st = json.loads(state_path.read_text(encoding="utf-8"))
    st["attempts"] = 2
    state_path.write_text(json.dumps(st), encoding="utf-8")
    with pytest.raises(PublishBlockedError, match="Retry limit reached"):
        retry_publish(res.bundle_dir, policy=policy, approved_by="operator")


def test_backfill_candidates_skips_demo_projects(tmp_path: Path):
    _make_sample_episode(tmp_path, slug="sd-ep03-latency")
    _make_sample_episode(tmp_path, slug="demo-blackboard")
    cands = backfill_candidates(tmp_path / "config", tmp_path / "work")
    assert [c["slug"] for c in cands] == ["sd-ep03-latency"]
