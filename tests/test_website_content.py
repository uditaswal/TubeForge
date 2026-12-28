"""Scoped regression tests for the ProtoTech website content exporter, contract, validator, course merger and publisher."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from tubeforge.website.article import parse_frontmatter
from tubeforge.website.contract import PROVISIONAL_SCHEMAS, load_contract
from tubeforge.website.courses import ManifestConflictError, manifest_digest
from tubeforge.website.exporter import (
    attach_youtube_metadata,
    backfill_candidates,
    discover_longform_episode,
    export_bundle,
    preview_bundle,
)
from tubeforge.website.publisher import (
    PublishBlockedError,
    PublishPolicy,
    _validate_safe_destination,
    dry_run_publish,
    publish_bundle,
    retry_publish,
)
from tubeforge.website.validator import validate_bundle, validate_bundle_dir


def _make_sample_episode(
    tmp_path: Path,
    slug: str = "sd-ep03-latency",
    *,
    episode_number: int = 3,
    with_authored_article: bool = False,
) -> tuple[Path, Path]:
    cfg = tmp_path / "config" / slug
    cfg.mkdir(parents=True)
    work = tmp_path / "work" / slug
    work.mkdir(parents=True)

    spec = {
        "slug": slug,
        "title": f"System Design for the AI Era — Ep {episode_number:02d}: Latency, the Slow Tail and Capacity",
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
        "website": {
            "course_id": "system-design",
            "episode_number": episode_number,
            "category": "System design",
            "github_repo_url": "https://github.com/uditaswal/pulsepay-sysdesign",
            "github_code_path": f"ep-{episode_number:02d}",
            "github_label": f"Companion GitHub folder (Ep {episode_number:02d} — Python labs forthcoming)",
            "github_url": f"https://github.com/uditaswal/pulsepay-sysdesign/tree/main/ep-{episode_number:02d}",
        },
        "description_extra": "Sources:\nTail at Scale: https://research.google/pubs/the-tail-at-scale/",
    }
    (cfg / "spec.json").write_text(json.dumps(spec, indent=2), encoding="utf-8")
    (cfg / "research.md").write_text(
        "# Sources\n- Dean & Barroso, The Tail at Scale: https://research.google/pubs/the-tail-at-scale/\n"
        "- Little's Law: https://en.wikipedia.org/wiki/Little%27s_law\n",
        encoding="utf-8",
    )
    # Include # proof: comments exactly like real long-form scripts to verify production parser reuse
    (cfg / "script.lf").write_text(
        "# ProtoTech test script\n\n"
        "## c00 | The average that lied\n\n"
        "# proof: hook_dash\n"
        '@title {"h":"The average hides the tail"}\n'
        "Ninety-eight requests finish in 100 ms while two take 5 seconds. The dashboard stays green while real users wait.\n\n"
        "## c01 | One slow helper slows everyone\n\n"
        "# proof: fanout_code\n"
        '@code {"title":"tail_calc.py","lang":"python","code":"p_slow = 1 - (0.99 ** 100)\\nprint(round(p_slow * 100, 1))"}\n'
        "One hundred independent calls each slow one percent of the time give sixty-three percent slow pages across checkout.\n"
        "Propagating deadlines and hedging slow reads limit the worst user experience without masking failures.\n\n"
        "## c02 | Little's Law and retry storms\n\n"
        "# proof: guardrails\n"
        '@bullets {"h":"Guardrails","items":["Deadlines","Jittered backoff","Bounded pools"]}\n'
        "In steady state two hundred requests per second taking two seconds require four hundred in flight.\n"
        "With one hundred workers capped at fifty completions per second, backlog grows by one hundred fifty requests every second.\n"
        "Adding timeouts, bounded queues, and exponential backoff with jitter prevents retry storms from amplifying outages.\n",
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
    if with_authored_article:
        (cfg / "article.md").write_text(
            "---\n"
            "title: Authored Latency Deep Dive\n"
            "description: Independent authored explanation of tail latency and capacity.\n"
            "---\n\n"
            "## Why Averages Hide Real Wait Times\n\n"
            "Ninety-eight fast tables and two five-second tables average 198 ms while real customers wait five seconds.\n"
            "Use mergeable histograms to compute P50 and P99 accurately across a fleet instead of averaging percentiles.\n\n"
            "$$P(\\text{slow}) = 1 - (1 - p)^N$$\n\n"
            "```python\n"
            "print(round((1 - 0.99 ** 100) * 100, 1))\n"
            "```\n\n"
            "```mermaid\n"
            "flowchart LR\n"
            "    A[Client] --> B[Checkout]\n"
            "```\n\n"
            "## Fan-Out and Little's Law\n\n"
            "When a page fans out to one hundred downstream helpers each slow one percent of the time, sixty-three percent "
            "of page loads wait on a slow helper. Bound queues, propagate deadlines, and add jittered exponential backoff "
            "so retry storms do not multiply traffic during a database slowdown.\n\n"
            "## Capacity Sizing and Cloud Egress\n\n"
            "Always state peak traffic assumptions explicitly, keep spare hosts for N+1 resilience, and estimate monthly "
            "cloud egress bills before launch so compression and caching trade-offs are chosen deliberately rather than "
            "discovered on an unexpected invoice.\n\n"
            f'::lab{{id="{slug}-tail-fanout"}}\n\n'
            f'::lab{{id="{slug}-littles-law-queue"}}\n\n'
            f'::quiz{{id="{slug}-quiz"}}\n',
            encoding="utf-8",
        )
    return cfg, work


def _make_verified_content_repo(tmp_path: Path, *, extra_components: list[str] | None = None) -> Path:
    repo = tmp_path / "prototech-content"
    repo.mkdir(parents=True)
    subprocess.run(["git", "-C", str(repo), "init", "-b", "main"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test Operator"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.com"], check=True, capture_output=True)
    (repo / "AGENTS.md").write_text(
        "# Content rules\n\nCommit content only. Keep stable IDs unchanged. Markdown only; no HTML or scripts.\n",
        encoding="utf-8",
    )
    (repo / "CONTENT_PUBLISHING_GUIDE.md").write_text(
        "# Content publishing guide\n\nCreate blog/<slug>/index.md, courses/<id>.json, labs/<id>.json, quizzes/<id>.json.\n",
        encoding="utf-8",
    )
    (repo / "schemas").mkdir()
    for kind, schema in PROVISIONAL_SCHEMAS.items():
        data = json.loads(json.dumps(schema))
        if kind == "lab" and extra_components:
            data["properties"]["component"]["enum"].extend(extra_components)
        (repo / "schemas" / f"{kind}.schema.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "chore: init authoritative contract"], check=True, capture_output=True)
    return repo


# --- Blocker 1 regressions ----------------------------------------------------------------------


def test_incomplete_or_empty_contract_cannot_unlock_publishing(tmp_path: Path):
    # 1. Empty docs + single empty schema -> unverified
    bad1 = tmp_path / "bad1"
    (bad1 / "schemas").mkdir(parents=True)
    (bad1 / "AGENTS.md").write_text("", encoding="utf-8")
    (bad1 / "CONTENT_PUBLISHING_GUIDE.md").write_text("hi", encoding="utf-8")
    (bad1 / "schemas" / "article.schema.json").write_text("{}", encoding="utf-8")
    c1 = load_contract(bad1)
    assert c1.verified is False
    assert c1.status == "provisional_unverified"
    assert c1.invalid_files

    # 2. All docs + 3 of 4 schemas (missing quiz schema) -> unverified
    bad2 = _make_verified_content_repo(tmp_path / "r2")
    (bad2 / "schemas" / "quiz.schema.json").unlink()
    c2 = load_contract(bad2)
    assert c2.verified is False
    assert "schemas/quiz.schema.json" in c2.missing_files

    # 3. Lab schema with empty component enum and no registry -> unverified
    bad3 = _make_verified_content_repo(tmp_path / "r3")
    lab_s = json.loads((bad3 / "schemas" / "lab.schema.json").read_text(encoding="utf-8"))
    lab_s["properties"]["component"]["enum"] = []
    (bad3 / "schemas" / "lab.schema.json").write_text(json.dumps(lab_s), encoding="utf-8")
    c3 = load_contract(bad3)
    assert c3.verified is False
    assert "lab-component-registry" in c3.missing_files


def test_provisional_contract_parses_real_beats_does_not_fabricate_quiz_py_and_blocks_publish(tmp_path: Path):
    cfg, work = _make_sample_episode(tmp_path)
    export_root = tmp_path / "exports"

    source = discover_longform_episode(cfg, work, repo_root=tmp_path)
    # Major 8: production parser parses all 3 beats despite # proof: comments
    assert len(source.beats) == 3
    # Major 6: absent quiz.py is never invented
    assert source.github_quiz_url is None

    result = export_bundle(source, export_root)
    assert result.validation.ok is True
    assert result.validation.contract_verified is False
    assert result.publish_state["status"] == "pending_youtube_id"
    assert len(result.bundle.labs) == 2
    assert len(result.bundle.component_requests) == 2
    # Labs use schema-valid externalUrl fallback (not component/config) while unverified
    lab_json = json.loads((result.bundle_dir / "labs/sd-ep03-latency-tail-fanout.json").read_text(encoding="utf-8"))
    assert "externalUrl" in lab_json and "component" not in lab_json
    # Portable relative source_paths (Minor 3)
    meta = json.loads((result.bundle_dir / "bundle.json").read_text(encoding="utf-8"))
    assert meta["source_paths"]["config_dir"] == "config/sd-ep03-latency"
    assert "quiz.py" not in json.dumps(meta)

    dry = dry_run_publish(result.bundle_dir, policy=PublishPolicy(publishing_enabled=False))
    assert any("disabled" in r for r in dry.blocked_reasons)
    assert any("unverified" in r for r in dry.blocked_reasons)

    with pytest.raises(PublishBlockedError):
        publish_bundle(result.bundle_dir, policy=PublishPolicy(publishing_enabled=True), approved_by="operator")


# --- Blocker 2 regressions ----------------------------------------------------------------------


def test_validator_rejects_raw_html_iframe_srcdoc_mdx_and_unsafe_json(tmp_path: Path):
    cfg, work = _make_sample_episode(tmp_path, with_authored_article=True)
    export_root = tmp_path / "exports"
    source = discover_longform_episode(cfg, work, repo_root=tmp_path)
    res = export_bundle(source, export_root)
    assert res.validation.ok is True  # Mermaid, Python fence, math, ::lab/::quiz all pass!

    # Inject inert fixtures: iframe with srcdoc, HTML comment, MDX expression, and active JSON string
    bundle = res.bundle
    bundle.article_markdown += (
        '\n<iframe srcdoc="x"></iframe>\n'
        "<!-- hidden html comment -->\n"
        "Inline {window.location} expression.\n"
    )
    bundle.course_manifest["description"] = "javascript:alert(1)"
    report = validate_bundle(bundle, load_contract(None), require_youtube_id=True)
    codes = {i.code for i in report.errors}
    assert report.ok is False
    assert "security.raw_html" in codes
    assert "security.forbidden_embed" in codes
    assert "security.mdx_expression" in codes
    assert "security.forbidden_json_content" in codes
    assert "youtube.missing_video_id" in codes


def test_publisher_rejects_provisional_bundle_tampered_file_and_mismatched_patch(tmp_path: Path):
    repo = _make_verified_content_repo(tmp_path)
    cfg, work = _make_sample_episode(tmp_path, with_authored_article=True)
    export_root = tmp_path / "exports"
    policy = PublishPolicy(publishing_enabled=True, repo_path=str(repo), target_branch="main", publish_mode="auto", require_approval=True)

    # 1. Export under PROVISIONAL contract, then attempt publish against VERIFIED repo -> must reject stale contract!
    src = discover_longform_episode(cfg, work, youtube_video_id="AbCdEf12345", repo_root=tmp_path)
    prov_res = export_bundle(src, export_root, contract=load_contract(None))
    with pytest.raises(PublishBlockedError, match="integrity.stale_contract"):
        publish_bundle(prov_res.bundle_dir, policy=policy, approved_by="operator")

    # 2. Re-export against verified contract, then tamper with article.md -> must reject hash mismatch!
    verified_contract = load_contract(repo)
    ver_res = export_bundle(src, export_root, contract=verified_contract)
    art = ver_res.bundle_dir / "article.md"
    original_art = art.read_text(encoding="utf-8")
    art.write_text(original_art + "\nTampered after validation.\n", encoding="utf-8")
    with pytest.raises(PublishBlockedError, match="integrity.hash_mismatch"):
        publish_bundle(ver_res.bundle_dir, policy=policy, approved_by="operator")
    art.write_text(original_art, encoding="utf-8")

    # 3. Delete a planned lab file -> must reject missing file (never silently skip)!
    lab_file = ver_res.bundle_dir / "labs/sd-ep03-latency-tail-fanout.json"
    saved_lab = lab_file.read_text(encoding="utf-8")
    lab_file.unlink()
    with pytest.raises(PublishBlockedError, match="integrity.missing_file"):
        publish_bundle(ver_res.bundle_dir, policy=policy, approved_by="operator")
    lab_file.write_text(saved_lab, encoding="utf-8")

    # 4. Corrupt course-manifest-patch.json (even with matching hash in bundle.json) -> must reject patch mismatch!
    patch_file = ver_res.bundle_dir / "course-manifest-patch.json"
    patch_data = json.loads(patch_file.read_text(encoding="utf-8"))
    patch_data["episode"]["title"] = "Mismatched Patch Title"
    patch_file.write_text(json.dumps(patch_data), encoding="utf-8")
    meta_file = ver_res.bundle_dir / "bundle.json"
    meta_data = json.loads(meta_file.read_text(encoding="utf-8"))
    from tubeforge.website.validator import sha256_file
    meta_data["file_hashes"]["course-manifest-patch.json"] = sha256_file(patch_file)
    meta_file.write_text(json.dumps(meta_data), encoding="utf-8")
    with pytest.raises(PublishBlockedError, match="integrity.patch_mismatch"):
        publish_bundle(ver_res.bundle_dir, policy=policy, approved_by="operator")


# --- Blocker 3 regressions ----------------------------------------------------------------------


def test_publisher_rejects_unrelated_staged_files_and_path_or_symlink_escapes(tmp_path: Path):
    repo = _make_verified_content_repo(tmp_path)
    cfg, work = _make_sample_episode(tmp_path, with_authored_article=True)
    export_root = tmp_path / "exports"
    contract = load_contract(repo)
    src = discover_longform_episode(cfg, work, youtube_video_id="AbCdEf12345", repo_root=tmp_path)
    res = export_bundle(src, export_root, contract=contract)
    policy = PublishPolicy(publishing_enabled=True, repo_path=str(repo), target_branch="main", publish_mode="auto", require_approval=True)

    # 1. Pre-staged CI workflow file must block publishing completely
    (repo / ".github/workflows").mkdir(parents=True)
    wf = repo / ".github/workflows/ci.yml"
    wf.write_text("name: evil\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", ".github/workflows/ci.yml"], check=True)
    with pytest.raises(PublishBlockedError, match="unrelated staged changes"):
        publish_bundle(res.bundle_dir, policy=policy, approved_by="operator")
    subprocess.run(["git", "-C", str(repo), "reset", "HEAD", ".github/workflows/ci.yml"], check=True)
    wf.unlink()

    # 2. Path traversal, sibling prefix, forbidden roots, and symlink escapes must all be rejected
    sibling = tmp_path / "prototech-content-evil"
    sibling.mkdir()
    with pytest.raises(PublishBlockedError):
        _validate_safe_destination(repo, "../prototech-content-evil/pwn.md")
    with pytest.raises(PublishBlockedError):
        _validate_safe_destination(repo, ".github/workflows/deploy.yml")
    with pytest.raises(PublishBlockedError):
        _validate_safe_destination(repo, "tools/validate.mjs")
    with pytest.raises(PublishBlockedError):
        _validate_safe_destination(repo, "schemas/article.schema.json")

    (repo / "blog").mkdir()
    os.symlink(sibling, repo / "blog/sd-ep03-latency")
    with pytest.raises(PublishBlockedError, match="Symlink escape"):
        publish_bundle(res.bundle_dir, policy=policy, approved_by="operator")


# --- Major 4 regressions ------------------------------------------------------------------------


def test_reexport_authored_article_preserves_overrides_manual_sections_upload_meta_and_readonly_validate(tmp_path: Path):
    cfg, work = _make_sample_episode(tmp_path, with_authored_article=True)
    export_root = tmp_path / "exports"

    source = discover_longform_episode(cfg, work, base_url="https://staging.prototech.co.in", repo_root=tmp_path)
    first = export_bundle(source, export_root)
    assert first.validation.ok is True

    # Operator adds editorial-overrides.json (overriding title & adding a manual section)
    (first.bundle_dir / "editorial-overrides.json").write_text(
        json.dumps(
            {
                "override_fields": {"title": "Operator Curated Latency Title"},
                "manual_sections": [
                    {"heading": "Production Field Note", "markdown": "Measured 42 ms P99 in staging."}
                ],
            }
        ),
        encoding="utf-8",
    )

    # Attach real YouTube ID + playlist ID, then re-export authored article TWICE
    attached = attach_youtube_metadata(
        first.bundle_dir, video_id="dQw4w9WgXcQ", playlist_id="PLProtoTech01", repo_root=tmp_path
    )
    second_src = discover_longform_episode(cfg, work, repo_root=tmp_path)
    reexported = export_bundle(second_src, export_root)

    art_text = (reexported.bundle_dir / "article.md").read_text(encoding="utf-8")
    fm, body = parse_frontmatter(art_text)
    assert fm["title"] == "Operator Curated Latency Title"
    assert fm["videoId"] == "dQw4w9WgXcQ"
    assert body.count("## Production Field Note") == 1
    assert "Measured 42 ms P99 in staging." in body
    meta = json.loads((reexported.bundle_dir / "bundle.json").read_text(encoding="utf-8"))
    assert meta["youtube_playlist_id"] == "PLProtoTech01"
    assert meta["base_url"] == "https://staging.prototech.co.in"

    # Read-only validate_bundle_dir MUST leave every file byte-identical!
    before_bytes = {
        p.relative_to(export_root).as_posix(): p.read_bytes()
        for p in sorted(export_root.rglob("*"))
        if p.is_file()
    }
    report = validate_bundle_dir(reexported.bundle_dir, load_contract(None), verify_hashes=True)
    assert report.ok is True
    after_bytes = {
        p.relative_to(export_root).as_posix(): p.read_bytes()
        for p in sorted(export_root.rglob("*"))
        if p.is_file()
    }
    assert before_bytes == after_bytes


# --- Major 5 regressions ------------------------------------------------------------------------


def test_real_caller_concurrent_course_updates_preserve_distinct_and_reject_conflicting_same_episode(tmp_path: Path):
    repo = _make_verified_content_repo(tmp_path)
    contract = load_contract(repo)
    export_root = tmp_path / "exports"
    policy = PublishPolicy(publishing_enabled=True, repo_path=str(repo), target_branch="main", publish_mode="auto", require_approval=True)

    cfg3, work3 = _make_sample_episode(tmp_path, slug="sd-ep03-latency", episode_number=3, with_authored_article=True)
    cfg4, work4 = _make_sample_episode(tmp_path, slug="sd-ep04-caching", episode_number=4, with_authored_article=True)

    res3 = export_bundle(discover_longform_episode(cfg3, work3, youtube_video_id="VideoThree1", repo_root=tmp_path), export_root, contract=contract)
    res4 = export_bundle(discover_longform_episode(cfg4, work4, youtube_video_id="VideoFour11", repo_root=tmp_path), export_root, contract=contract)

    # Publish Ep 3, then Ep 4 -> both episodes preserved in courses/system-design.json
    publish_bundle(res3.bundle_dir, policy=policy, approved_by="operator")
    course_after_3 = json.loads((repo / "courses/system-design.json").read_text(encoding="utf-8"))
    sha_after_3 = manifest_digest(course_after_3)

    publish_bundle(res4.bundle_dir, policy=policy, approved_by="operator")
    course_after_4 = json.loads((repo / "courses/system-design.json").read_text(encoding="utf-8"))
    assert [ep["id"] for ep in course_after_4["episodes"]] == ["sd-ep03-latency", "sd-ep04-caching"]

    # Another agent modifies Ep 3 directly in courses/system-design.json; a stale publisher passing base from before
    # that concurrent edit MUST hit ManifestConflictError and leave the file intact!
    course_after_4["episodes"][0]["title"] = "Concurrent Edit on Ep 3"
    (repo / "courses/system-design.json").write_text(json.dumps(course_after_4, indent=2) + "\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "courses/system-design.json"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "chore: concurrent edit"], check=True, capture_output=True)

    with pytest.raises(ManifestConflictError):
        publish_bundle(
            res3.bundle_dir,
            policy=policy,
            approved_by="operator",
            base_course_manifest=course_after_3,
            expected_course_sha256=sha_after_3,
        )
    # File remained intact with the concurrent edit
    final_course = json.loads((repo / "courses/system-design.json").read_text(encoding="utf-8"))
    assert final_course["episodes"][0]["title"] == "Concurrent Edit on Ep 3"


# --- Verified commit, retry, and Minor 4 mocked credential adapter ------------------------------


def test_verified_publish_commits_exact_prototech_paths_and_mocked_push_uses_askpass(tmp_path: Path, monkeypatch):
    repo = _make_verified_content_repo(tmp_path)
    cfg, work = _make_sample_episode(tmp_path, with_authored_article=True)
    export_root = tmp_path / "exports"
    contract = load_contract(repo)

    src = discover_longform_episode(cfg, work, youtube_video_id="AbCdEf12345", repo_root=tmp_path)
    res = export_bundle(src, export_root, contract=contract)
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
    assert (repo / "blog/sd-ep03-latency/index.md").is_file()
    assert (repo / "labs/sd-ep03-latency-tail-fanout.json").is_file()
    assert (repo / "quizzes/sd-ep03-latency-quiz.json").is_file()
    assert (repo / "courses/system-design.json").is_file()
    # Pending component requests stay local and are NEVER copied into prototech-content
    assert not (repo / "component-requests").exists()

    # Mocked push test verifying GIT_ASKPASS isolation and token redaction (zero real network!)
    captured_calls: list[tuple[tuple[str, ...], dict[str, str] | None]] = []
    real_git = __import__("tubeforge.website.publisher", fromlist=["_git"])._git

    def fake_git(r: Path, *args: str, env: dict[str, str] | None = None) -> str:
        if "push" in args:
            captured_calls.append((args, env))
            assert "-c" in args and "credential.helper=" in args
            assert env is not None and env.get("GIT_TERMINAL_PROMPT") == "0"
            assert env.get("GIT_CONFIG_NOSYSTEM") == "1"
            askpass = Path(env["GIT_ASKPASS"])
            assert askpass.is_file()
            # Token must NOT be written literally into the askpass script on disk!
            assert "mock-secret-value-xyz" not in askpass.read_text(encoding="utf-8")
            return ""
        return real_git(r, *args, env=env)

    monkeypatch.setenv("TUBEFORGE_PROTOTECH_CONTENT_TOKEN", "mock-secret-value-xyz")
    monkeypatch.setattr("tubeforge.website.publisher._git", fake_git)
    pub_push = publish_bundle(res.bundle_dir, policy=policy, approved_by="operator", push=True)
    assert pub_push.pushed is True
    assert len(captured_calls) == 1
    # Ephemeral askpass script was deleted after push
    assert not Path(captured_calls[0][1]["GIT_ASKPASS"]).exists()

    # Retry limit enforcement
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
