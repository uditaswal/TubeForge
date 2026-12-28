"""Scoped regression tests for the ProtoTech website content exporter, contract, validator, course merger and publisher."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import copy
import json
import os
import subprocess
import threading
import tomllib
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
    stage_release_files,
)
from tubeforge.website.publisher import (
    PublishBlockedError,
    PublishPolicy,
    _validate_approved_https_repo,
    _validate_https_remote_host,
    _validate_safe_destination,
    dry_run_publish,
    publish_bundle,
    retry_publish,
)
from tubeforge.website.validator import (
    sha256_file,
    validate_bundle,
    validate_bundle_dir,
    validate_bundle_dir_with_snapshot,
)


REPO_ROOT = Path(__file__).resolve().parents[1]
REAL_CONTENT_REPO = Path("/home/uditaswal/docker/projects/prototech-content")


def _make_sample_episode(
    tmp_path: Path,
    slug: str = "sd-ep03-latency",
    *,
    episode_number: int = 3,
    with_authored_article: bool = False,
    external_lab_verified: bool = False,
    supported_component_lab: bool = False,
    extra_tags: list[str] | None = None,
) -> tuple[Path, Path]:
    cfg = tmp_path / "config" / slug
    cfg.mkdir(parents=True)
    work = tmp_path / "work" / slug
    work.mkdir(parents=True)

    tags = extra_tags if extra_tags is not None else ["system design", "p99 latency", "littles law"]
    website_cfg: dict = {
        "course_id": "system-design",
        "episode_number": episode_number,
        "category": "System design",
        "github_repo_url": "https://github.com/uditaswal/pulsepay-sysdesign",
        "github_code_path": f"ep-{episode_number:02d}",
        "github_label": f"Companion GitHub folder (Ep {episode_number:02d} — Python labs forthcoming)",
        "github_url": f"https://github.com/uditaswal/pulsepay-sysdesign/tree/main/ep-{episode_number:02d}",
    }
    if supported_component_lab:
        website_cfg["labs"] = [
            {
                "lab_id": f"{slug}-lb",
                "title": "Load balancer lab",
                "description": "Explore request distribution across weighted servers.",
                "component_id": "load-balancer",
                "config": {
                    "algorithm": "round-robin",
                    "servers": [
                        {"name": "server-a", "weight": 2, "latencyMs": 80},
                        {"name": "server-b", "weight": 1, "latencyMs": 140},
                    ],
                    "requestsPerSecond": 5,
                },
                "source": "https://github.com/uditaswal/pulsepay-sysdesign",
            }
        ]
    elif external_lab_verified:
        website_cfg["labs"] = [
            {
                "lab_id": f"{slug}-ext",
                "title": "Verified runnable external lab",
                "description": "Runnable latency benchmark in companion repo.",
                "component_id": "tail-latency-fanout-sim",
                "external_url": "https://github.com/uditaswal/pulsepay-sysdesign/tree/main/ep-02",
                "external_lab_verified": True,
            }
        ]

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
            "tags": tags,
        },
        "website": website_cfg,
        "description_extra": "Sources:\nTail at Scale: https://research.google/pubs/the-tail-at-scale/",
    }
    (cfg / "spec.json").write_text(json.dumps(spec, indent=2), encoding="utf-8")
    (cfg / "research.md").write_text(
        "# Sources\n- Dean & Barroso, The Tail at Scale: https://research.google/pubs/the-tail-at-scale/\n"
        "- Little's Law: https://en.wikipedia.org/wiki/Little%27s_law\n",
        encoding="utf-8",
    )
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
        lab_line = ""
        if supported_component_lab:
            lab_line = f'\n::lab{{id="{slug}-lb"}}\n'
        elif external_lab_verified:
            lab_line = f'\n::lab{{id="{slug}-ext"}}\n'
        (cfg / "article.md").write_text(
            "---\n"
            "title: Authored Latency Deep Dive\n"
            "description: Independent authored explanation of tail latency and capacity.\n"
            "---\n\n"
            "## Why Averages Hide Real Wait Times\n\n"
            "Ninety-eight fast tables and two five-second tables average 198 ms while real customers wait five seconds.\n"
            "Use mergeable histograms to compute P50 and P99 accurately across a fleet instead of averaging percentiles.\n\n"
            "$$\n"
            "P(\\text{slow}) = 1 - (1 - p)^N\n"
            "$$\n\n"
            "```python\n"
            "cfg = {'fanout': 100}\n"
            "print(round((1 - 0.99 ** cfg['fanout']) * 100, 1))\n"
            "```\n\n"
            "```mermaid\n"
            "flowchart LR\n"
            "    A[Client] --> B{Fast?}\n"
            "    B -->|Yes| C[200 OK]\n"
            "```\n\n"
            "## Fan-Out and Little's Law\n\n"
            "When a page fans out to one hundred downstream helpers each slow one percent of the time, sixty-three percent "
            "of page loads wait on a slow helper. Bound queues, propagate deadlines, and add jittered exponential backoff "
            "so retry storms do not multiply traffic during a database slowdown.\n\n"
            "## Capacity Sizing and Cloud Egress\n\n"
            "Always state peak traffic assumptions explicitly, keep spare hosts for N+1 resilience, and estimate monthly "
            "cloud egress bills before launch so compression and caching trade-offs are chosen deliberately rather than "
            "discovered on an unexpected invoice.\n"
            f"{lab_line}\n"
            f'::quiz{{id="{slug}-quiz"}}\n',
            encoding="utf-8",
        )
    return cfg, work


def _make_verified_content_repo(tmp_path: Path, *, with_remote: str | None = None) -> Path:
    repo = tmp_path / "prototech-content"
    repo.mkdir(parents=True)
    subprocess.run(["git", "-C", str(repo), "init", "-b", "main"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test Operator"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.com"], check=True, capture_output=True)
    if with_remote:
        subprocess.run(["git", "-C", str(repo), "remote", "add", "origin", with_remote], check=True, capture_output=True)
    (repo / "AGENTS.md").write_text(
        "# Content rules\n\nCommit content only. Keep stable IDs unchanged. Markdown only; no HTML or scripts.\n",
        encoding="utf-8",
    )
    (repo / "CONTENT_PUBLISHING_GUIDE.md").write_text(
        "# Content publishing guide\n\nPublishing is manual. Create blog/<slug>/index.md, courses/<id>.json, labs/<id>.json, quizzes/<id>.json.\n",
        encoding="utf-8",
    )
    (repo / "schemas").mkdir()
    for kind, schema in PROVISIONAL_SCHEMAS.items():
        (repo / "schemas" / f"{kind}.schema.json").write_text(json.dumps(schema, indent=2), encoding="utf-8")
    (repo / "courses").mkdir()
    (repo / "courses" / "system-design.json").write_text(
        json.dumps(
            {
                "schema": 1,
                "id": "system-design",
                "slug": "system-design",
                "title": "System Design for the AI Era",
                "description": "Course overview.",
                "status": "draft",
                "prerequisites": [],
                "difficulty": "intermediate",
                "outcomes": ["Understand latency and scale."],
                "github": [{"label": "PulsePay system design", "url": "https://github.com/uditaswal/pulsepay-sysdesign"}],
                "episodes": [],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "chore: init authoritative contract"], check=True, capture_output=True)
    return repo


# --- Area 1: Real contract, exact Draft 2020-12 schemas, drift check & pyproject.toml -----------


def test_pyproject_declares_jsonschema_as_runtime_dependency():
    data = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    deps = data["project"]["dependencies"]
    assert any(d.lower().startswith("jsonschema") for d in deps), deps


def test_provisional_schemas_match_real_prototech_content_schemas_without_drift():
    if not (REAL_CONTENT_REPO / "schemas").is_dir():
        pytest.skip("local prototech-content checkout not present")
    contract = load_contract(REAL_CONTENT_REPO)
    assert contract.verified is True
    assert sorted(contract.supported_components) == ["binary-search", "load-balancer", "sorting-visualizer"]
    for kind in ("article", "course", "lab", "quiz"):
        real_schema = json.loads((REAL_CONTENT_REPO / "schemas" / f"{kind}.schema.json").read_text(encoding="utf-8"))
        assert PROVISIONAL_SCHEMAS[kind] == real_schema, f"Schema drift detected in {kind}.schema.json"


def test_real_sd_ep03_pilot_validates_against_real_prototech_content_schemas(tmp_path: Path):
    if not (REAL_CONTENT_REPO / "schemas").is_dir():
        pytest.skip("local prototech-content checkout not present")
    contract = load_contract(REAL_CONTENT_REPO)
    assert contract.verified is True

    cfg = REPO_ROOT / "config" / "longform-tech" / "sd-ep03"
    work = REPO_ROOT / "data" / "longform-tech" / "sd-ep03-v2"
    source = discover_longform_episode(cfg, work if work.is_dir() else None, repo_root=REPO_ROOT)
    assert len(source.beats) == 68
    assert source.article_url == "https://prototech.co.in/blog/sd-ep03-latency/"
    assert source.course_url == "https://prototech.co.in/learn/system-design/"

    res = export_bundle(source, tmp_path / "exports", contract=contract)
    assert res.validation.ok is True, [i.to_dict() for i in res.validation.errors]
    fm, body = parse_frontmatter((res.bundle_dir / "article.md").read_text(encoding="utf-8"))
    assert len(fm["tags"]) <= 10
    assert fm["course"] == {"id": "system-design", "episode": 3}
    assert "videoId" not in fm  # pilot YouTube ID remains pending
    # Pending README-only labs are kept local as ComponentRequests (no misleading labs/*.json or ::lab)
    assert res.bundle.labs == []
    assert len(res.bundle.component_requests) == 2
    assert "::lab{" not in body
    assert '::quiz{id="sd-ep03-latency-quiz"}' in body
    # Merged course includes real prototech-content github links + episode 3
    course = json.loads((res.bundle_dir / "courses" / "system-design.json").read_text(encoding="utf-8"))
    assert any(ep["id"] == "sd-ep03-latency" and ep["article"] == "sd-ep03-latency" and ep["quiz"] == "sd-ep03-latency-quiz" for ep in course["episodes"])
    assert validate_bundle_dir(res.bundle_dir, contract, verify_hashes=True, verify_contract_match=True).ok is True


def test_incomplete_wrong_dialect_or_unusable_registry_contract_blocks_publishing(tmp_path: Path):
    # 1. Wrong JSON Schema dialect (Draft-07)
    r1 = _make_verified_content_repo(tmp_path / "r1")
    art_s = json.loads((r1 / "schemas/article.schema.json").read_text(encoding="utf-8"))
    art_s["$schema"] = "http://json-schema.org/draft-07/schema#"
    (r1 / "schemas/article.schema.json").write_text(json.dumps(art_s), encoding="utf-8")
    c1 = load_contract(r1)
    assert c1.verified is False
    assert any("dialect" in msg for msg in c1.invalid_files)

    # 2. Incompatible schema (additionalProperties omitted)
    r2 = _make_verified_content_repo(tmp_path / "r2")
    q_s = json.loads((r2 / "schemas/quiz.schema.json").read_text(encoding="utf-8"))
    q_s.pop("additionalProperties", None)
    (r2 / "schemas/quiz.schema.json").write_text(json.dumps(q_s), encoding="utf-8")
    assert load_contract(r2).verified is False

    # 3. Registry with zero usable components (enum empty + registry has implemented=False only)
    r3 = _make_verified_content_repo(tmp_path / "r3")
    lab_s = json.loads((r3 / "schemas/lab.schema.json").read_text(encoding="utf-8"))
    lab_s["properties"]["component"]["enum"] = []
    (r3 / "schemas/lab.schema.json").write_text(json.dumps(lab_s), encoding="utf-8")
    (r3 / "schemas/lab-components.json").write_text(
        json.dumps({"components": [{"id": "future-sim", "implemented": False}]}), encoding="utf-8"
    )
    c3 = load_contract(r3)
    assert c3.verified is False
    assert any("no usable" in msg for msg in c3.invalid_files)


def test_article_caps_tags_at_10_matching_real_schema(tmp_path: Path):
    cfg, work = _make_sample_episode(
        tmp_path, with_authored_article=True, extra_tags=[f"tag-{i}" for i in range(1, 16)]
    )
    res = export_bundle(discover_longform_episode(cfg, work, repo_root=tmp_path), tmp_path / "exports")
    assert res.validation.ok is True
    fm, _ = parse_frontmatter((res.bundle_dir / "article.md").read_text(encoding="utf-8"))
    assert len(fm["tags"]) == 10


# --- Area 2: Bundle integrity, identifier/symlink validation, TOCTOU & Markdown/JSON safety -----


def test_validator_handles_invalid_ids_symlinks_malformed_inputs_and_patch_digest_mismatch(tmp_path: Path):
    cfg, work = _make_sample_episode(tmp_path, with_authored_article=True)
    res = export_bundle(discover_longform_episode(cfg, work, repo_root=tmp_path), tmp_path / "exports")
    assert res.validation.ok is True
    contract = load_contract(None)

    # 1. Symlinked bundle root
    sym_dir = tmp_path / "sym-bundle"
    os.symlink(res.bundle_dir, sym_dir)
    rep_sym = validate_bundle_dir(sym_dir, contract)
    assert rep_sym.ok is False
    assert any(i.code == "integrity.symlink_or_missing_root" for i in rep_sym.errors)

    # 2. Malformed JSON in bundle.json -> clean ValidationIssue (no crash)
    bad_json_dir = tmp_path / "bad-json"
    bad_json_dir.mkdir()
    (bad_json_dir / "bundle.json").write_text("{not valid json", encoding="utf-8")
    rep_json = validate_bundle_dir(bad_json_dir, contract)
    assert rep_json.ok is False and any(i.code == "integrity.malformed_json" for i in rep_json.errors)

    # 3. Path-traversal identifier in bundle.json rejected BEFORE opening derived path
    trav_dir = tmp_path / "trav"
    trav_dir.mkdir()
    (trav_dir / "bundle.json").write_text(
        json.dumps({"slug": "../escape", "episode_id": "ok", "course_id": "system-design", "lab_ids": ["../../etc/passwd"]}),
        encoding="utf-8",
    )
    rep_trav = validate_bundle_dir(trav_dir, contract)
    assert rep_trav.ok is False and any(i.code == "integrity.invalid_identifier" for i in rep_trav.errors)

    # 4. Malformed YAML frontmatter -> clean ValidationIssue (no crash)
    art = res.bundle_dir / "article.md"
    orig_art = art.read_text(encoding="utf-8")
    art.write_text("---\ntitle: [unterminated\n---\n\n## Body\n", encoding="utf-8")
    rep_yaml = validate_bundle_dir(res.bundle_dir, contract, verify_hashes=False)
    assert rep_yaml.ok is False and any(i.code == "schema.malformed_frontmatter" for i in rep_yaml.errors)
    art.write_text(orig_art, encoding="utf-8")

    # 5. Mismatched internal quiz id -> rejected
    qpath = res.bundle_dir / "quizzes/sd-ep03-latency-quiz.json"
    orig_q = qpath.read_text(encoding="utf-8")
    qdata = json.loads(orig_q)
    qdata["id"] = "other-quiz"
    qpath.write_text(json.dumps(qdata), encoding="utf-8")
    rep_id = validate_bundle_dir(res.bundle_dir, contract, verify_hashes=False)
    assert rep_id.ok is False and any(i.code == "integrity.id_mismatch" for i in rep_id.errors)
    qpath.write_text(orig_q, encoding="utf-8")

    # 6. Inconsistent base_course_sha256 in course-manifest-patch.json -> rejected
    ppath = res.bundle_dir / "course-manifest-patch.json"
    orig_p = ppath.read_text(encoding="utf-8")
    pdata = json.loads(orig_p)
    pdata["base_course_sha256"] = "0" * 64
    ppath.write_text(json.dumps(pdata), encoding="utf-8")
    rep_pd = validate_bundle_dir(res.bundle_dir, contract, verify_hashes=False)
    assert rep_pd.ok is False and any(i.code == "integrity.patch_digest_mismatch" for i in rep_pd.errors)
    ppath.write_text(orig_p, encoding="utf-8")


def test_markdown_security_positive_and_negative_cases(tmp_path: Path):
    # Positive case: legitimate ::lab, ::quiz, ::youtube, Mermaid with {}, fenced Python with {}, and LaTeX math
    repo = _make_verified_content_repo(tmp_path)
    contract = load_contract(repo)
    cfg, work = _make_sample_episode(tmp_path, with_authored_article=True, supported_component_lab=True)
    res = export_bundle(discover_longform_episode(cfg, work, youtube_video_id="AbCdEf12345", repo_root=tmp_path), tmp_path / "exports", contract=contract)
    assert res.validation.ok is True, [i.to_dict() for i in res.validation.errors]

    # Negative case: multiline iframe+srcdoc, script, multiline HTML comment, side-effect import, multiline MDX expr, SVG image, unsafe JSON
    bundle = res.bundle
    bundle.article_markdown += (
        "\nimport './side-effect.css'\n"
        "<iframe\n"
        '  srcdoc="<script>alert(1)</script>"\n'
        "></iframe>\n"
        "<!-- multiline\ncomment -->\n"
        "{\n  globalThis.pwn()\n}\n"
        "![Bad diagram](diagram.svg)\n"
    )
    bundle.course_manifest["description"] = "javascript:alert(1)"
    rep = validate_bundle(bundle, contract, require_youtube_id=True)
    codes = {i.code for i in rep.errors}
    assert rep.ok is False
    assert "security.mdx_import_export" in codes
    assert "security.raw_html" in codes
    assert "security.forbidden_embed" in codes
    assert "security.mdx_expression" in codes
    assert "assets.unsupported_image_type" in codes
    assert "security.forbidden_json_content" in codes


def test_publisher_detects_toctou_change_between_validation_and_write(tmp_path: Path, monkeypatch):
    repo = _make_verified_content_repo(tmp_path)
    contract = load_contract(repo)
    cfg, work = _make_sample_episode(tmp_path, with_authored_article=True)
    res = export_bundle(discover_longform_episode(cfg, work, youtube_video_id="AbCdEf12345", repo_root=tmp_path), tmp_path / "exports", contract=contract)
    policy = PublishPolicy(publishing_enabled=True, repo_path=str(repo), target_branch="main", publish_mode="auto", require_approval=True)

    # Mutate article.md on disk immediately AFTER validation returns but BEFORE publish writes
    import tubeforge.website.publisher as pub_mod

    orig_validate = pub_mod.validate_bundle_dir_with_snapshot

    def validate_then_tamper(*args, **kwargs):
        out = orig_validate(*args, **kwargs)
        (res.bundle_dir / "article.md").write_text(
            (res.bundle_dir / "article.md").read_text(encoding="utf-8") + "\nTOCTOU tamper\n",
            encoding="utf-8",
        )
        return out

    monkeypatch.setattr(pub_mod, "validate_bundle_dir_with_snapshot", validate_then_tamper)
    with pytest.raises(PublishBlockedError, match="integrity.toctou_changed"):
        publish_bundle(res.bundle_dir, policy=policy, approved_by="operator")
    assert not (repo / "blog/sd-ep03-latency/index.md").exists()


# --- Area 3: Branch preflight, dirty files, external locks, concurrency, rollback & askpass -----


def test_publisher_requires_target_branch_checked_out_rejects_dirty_files_and_keeps_locks_outside_repo(tmp_path: Path):
    repo = _make_verified_content_repo(tmp_path)
    contract = load_contract(repo)
    cfg, work = _make_sample_episode(tmp_path, with_authored_article=True)
    res = export_bundle(discover_longform_episode(cfg, work, youtube_video_id="AbCdEf12345", repo_root=tmp_path), tmp_path / "exports", contract=contract)

    # 1. Wrong branch checked out -> blocked without switching branches!
    subprocess.run(["git", "-C", str(repo), "checkout", "-b", "other-branch"], check=True, capture_output=True)
    policy = PublishPolicy(publishing_enabled=True, repo_path=str(repo), target_branch="main", publish_mode="auto", require_approval=True)
    with pytest.raises(PublishBlockedError, match="Repository is on branch 'other-branch', expected 'main'"):
        publish_bundle(res.bundle_dir, policy=policy, approved_by="operator")
    cur = subprocess.run(["git", "-C", str(repo), "rev-parse", "--abbrev-ref", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    assert cur == "other-branch"
    subprocess.run(["git", "-C", str(repo), "checkout", "main"], check=True, capture_output=True)

    # 2. Dirty working-tree modification on planned file (courses/system-design.json) -> blocked!
    cpath = repo / "courses/system-design.json"
    orig_c = cpath.read_text(encoding="utf-8")
    cpath.write_text(orig_c + "\n", encoding="utf-8")
    with pytest.raises(PublishBlockedError, match="dirty working-tree"):
        publish_bundle(res.bundle_dir, policy=policy, approved_by="operator")
    cpath.write_text(orig_c, encoding="utf-8")

    # 3. Successful publish creates ZERO .lock files inside courses/ or anywhere in repo!
    pub = publish_bundle(res.bundle_dir, policy=policy, approved_by="operator", push=False)
    assert pub.published is True
    assert list(repo.rglob("*.lock")) == []
    assert not (repo / "component-requests").exists()
    committed = subprocess.run(
        ["git", "-C", str(repo), "show", "--pretty=", "--name-only", pub.revision_sha],
        check=True, capture_output=True, text=True,
    ).stdout.splitlines()
    assert sorted(committed) == sorted(["blog/sd-ep03-latency/index.md", "courses/system-design.json", "quizzes/sd-ep03-latency-quiz.json"])


def test_concurrency_distinct_additions_conflict_preserves_files_and_overrides(tmp_path: Path):
    repo = _make_verified_content_repo(tmp_path)
    contract = load_contract(repo)
    export_root = tmp_path / "exports"
    policy = PublishPolicy(publishing_enabled=True, repo_path=str(repo), target_branch="main", publish_mode="auto", require_approval=True)

    cfg3, work3 = _make_sample_episode(tmp_path, slug="sd-ep03-latency", episode_number=3, with_authored_article=True)
    cfg4, work4 = _make_sample_episode(tmp_path, slug="sd-ep04-caching", episode_number=4, with_authored_article=True)

    # Persist course-level editorial override in sidecar so both export and publish preserve repo description
    (export_root / "_courses").mkdir(parents=True, exist_ok=True)
    (export_root / "_courses" / "system-design.overrides.json").write_text(
        json.dumps({"course_fields": ["description"]}), encoding="utf-8"
    )

    # Both episodes exported concurrently against the same initial repo base
    res3 = export_bundle(discover_longform_episode(cfg3, work3, youtube_video_id="VideoThree1", repo_root=tmp_path), export_root, contract=contract)
    res4 = export_bundle(discover_longform_episode(cfg4, work4, youtube_video_id="VideoFour11", repo_root=tmp_path), export_root, contract=contract)

    # Publish Ep 3, then publish Ep 4 (even though Ep 4's repo_base_sha256 is from before Ep 3, they are DISTINCT episodes -> clean merge!)
    publish_bundle(res3.bundle_dir, policy=policy, approved_by="operator")
    publish_bundle(res4.bundle_dir, policy=policy, approved_by="operator")
    merged = json.loads((repo / "courses/system-design.json").read_text(encoding="utf-8"))
    assert [ep["id"] for ep in merged["episodes"]] == ["sd-ep03-latency", "sd-ep04-caching"]
    assert merged["description"] == "Course overview."  # editorial override preserved!

    # Now another edit modifies Ep 3 directly in repo; stale retry/publish of Ep 3 MUST raise ManifestConflictError
    # BEFORE modifying any file or index in repo!
    stale_base = json.loads((repo / "courses/system-design.json").read_text(encoding="utf-8"))
    stale_sha = manifest_digest(stale_base)
    merged["episodes"][0]["title"] = "Concurrent Manual Edit on Ep 3"
    (repo / "courses/system-design.json").write_text(json.dumps(merged, indent=2) + "\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "courses/system-design.json"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "chore: concurrent edit"], check=True, capture_output=True)

    with pytest.raises(ManifestConflictError):
        retry_publish(
            res3.bundle_dir,
            policy=policy,
            approved_by="operator",
            base_course_manifest=stale_base,
            expected_course_sha256=stale_sha,
        )
    # Repo index and working tree remain completely clean & untouched
    status = subprocess.run(["git", "-C", str(repo), "status", "--porcelain"], check=True, capture_output=True, text=True).stdout.strip()
    assert status == ""
    assert json.loads((repo / "courses/system-design.json").read_text(encoding="utf-8"))["episodes"][0]["title"] == "Concurrent Manual Edit on Ep 3"


def test_askpass_restricted_to_https_minimal_env_failure_redaction_and_cleanup(tmp_path: Path, monkeypatch):
    # Remote URL validation rejects non-HTTPS and credential-bearing URLs
    assert _validate_https_remote_host("https://github.com/uditaswal/prototech-content.git") == "github.com"
    for bad_url in (
        "http://github.com/uditaswal/prototech-content.git",
        "git@github.com:uditaswal/prototech-content.git",
        "https://user:secret@github.com/uditaswal/prototech-content.git",
        "file:///tmp/repo",
    ):
        with pytest.raises(PublishBlockedError):
            _validate_https_remote_host(bad_url)

    repo = _make_verified_content_repo(tmp_path, with_remote="https://github.com/uditaswal/prototech-content.git")
    contract = load_contract(repo)
    cfg, work = _make_sample_episode(tmp_path, with_authored_article=True)
    res = export_bundle(discover_longform_episode(cfg, work, youtube_video_id="AbCdEf12345", repo_root=tmp_path), tmp_path / "exports", contract=contract)
    policy = PublishPolicy(publishing_enabled=True, repo_path=str(repo), target_branch="main", publish_mode="auto", require_approval=True, max_retries=3)

    monkeypatch.setenv("TUBEFORGE_PROTOTECH_CONTENT_TOKEN", "top-secret-token-999")
    monkeypatch.setenv("UNRELATED_HOST_SECRET", "must-not-leak-into-git-env")

    import tubeforge.website.publisher as pub_mod

    real_git = pub_mod._git
    askpass_seen: list[Path] = []

    def mock_push_fail(r: Path, *args: str, env: dict[str, str] | None = None) -> str:
        if "push" in args:
            assert "-c" in args and "credential.helper=" in args
            assert env is not None
            assert "UNRELATED_HOST_SECRET" not in env
            assert env["GIT_CONFIG_GLOBAL"] == "/dev/null"
            ap = Path(env["GIT_ASKPASS"])
            askpass_seen.append(ap)
            script_text = ap.read_text(encoding="utf-8")
            # Constant helper script: neither host nor secret interpolated into shell source
            assert "github.com" not in script_text
            assert "top-secret-token-999" not in script_text
            # Reject misleading prompt text & non-approved authorities
            for bad_prompt in (
                "Password for 'https://evil.example':",
                "Password for 'https://github.com.evil.com': ",
                "Password for 'https://evil.com/github.com': ",
                "Password for 'https://evil.com?next=https://github.com': ",
                "Password for 'http://github.com': ",
                "Password for 'https://github.com/other/repo.git': ",
                "Password for 'https://otheruser@github.com': ",
            ):
                wrong = subprocess.run([str(ap), bad_prompt], env=env, capture_output=True, text=True)
                assert wrong.returncode != 0, bad_prompt
                assert "top-secret-token-999" not in wrong.stdout
            # Accept exact approved authority prompts
            user_ok = subprocess.run([str(ap), "Username for 'https://github.com': "], env=env, capture_output=True, text=True)
            assert user_ok.returncode == 0 and user_ok.stdout.strip() == "x-access-token"
            for ok_prompt in (
                "Password for 'https://x-access-token@github.com': ",
                "Password for 'https://github.com': ",
                "Password for 'https://x-access-token@github.com/uditaswal/prototech-content.git': ",
            ):
                right = subprocess.run([str(ap), ok_prompt], env=env, capture_output=True, text=True)
                assert right.returncode == 0 and right.stdout.strip() == "top-secret-token-999"
            raise RuntimeError("remote rejected token top-secret-token-999")
        return real_git(r, *args, env=env)

    monkeypatch.setattr(pub_mod, "_git", mock_push_fail)
    with pytest.raises(RuntimeError) as exc_info:
        publish_bundle(res.bundle_dir, policy=policy, approved_by="operator", push=True)
    # Token redacted from exception AND publish-state.json AND askpass script cleaned up on failure!
    assert "top-secret-token-999" not in str(exc_info.value)
    assert "[REDACTED]" in str(exc_info.value)
    st = json.loads((res.bundle_dir / "publish-state.json").read_text(encoding="utf-8"))
    assert "top-secret-token-999" not in str(st.get("last_error"))
    assert askpass_seen and not askpass_seen[0].exists()
    # Commit succeeded before push failed -> repo working tree must remain clean (no post-commit corruption)
    assert subprocess.run(["git", "-C", str(repo), "status", "--porcelain"], check=True, capture_output=True, text=True).stdout.strip() == ""


def test_publisher_rolls_back_files_and_index_on_commit_failure(tmp_path: Path, monkeypatch):
    repo = _make_verified_content_repo(tmp_path)
    contract = load_contract(repo)
    cfg, work = _make_sample_episode(tmp_path, with_authored_article=True)
    res = export_bundle(discover_longform_episode(cfg, work, youtube_video_id="AbCdEf12345", repo_root=tmp_path), tmp_path / "exports", contract=contract)
    policy = PublishPolicy(publishing_enabled=True, repo_path=str(repo), target_branch="main", publish_mode="auto", require_approval=True)

    orig_course_bytes = (repo / "courses/system-design.json").read_bytes()
    import tubeforge.website.publisher as pub_mod

    real_git = pub_mod._git

    def fail_on_commit(r: Path, *args: str, env: dict[str, str] | None = None) -> str:
        if "commit" in args:
            raise RuntimeError("simulated git commit failure")
        return real_git(r, *args, env=env)

    monkeypatch.setattr(pub_mod, "_git", fail_on_commit)
    with pytest.raises(RuntimeError, match="simulated git commit failure"):
        publish_bundle(res.bundle_dir, policy=policy, approved_by="operator")

    # Original files restored, newly created files removed, index clean!
    assert (repo / "courses/system-design.json").read_bytes() == orig_course_bytes
    assert not (repo / "blog/sd-ep03-latency/index.md").exists()
    assert not (repo / "quizzes/sd-ep03-latency-quiz.json").exists()
    assert subprocess.run(["git", "-C", str(repo), "status", "--porcelain"], check=True, capture_output=True, text=True).stdout.strip() == ""


# --- Area 4 & Area 5: Honest pending labs, re-export preservation & read-only validate ----------


def test_reexport_authored_twice_preserves_overrides_manual_sections_upload_meta_and_readonly_validate(tmp_path: Path):
    cfg, work = _make_sample_episode(tmp_path, with_authored_article=True, external_lab_verified=True)
    export_root = tmp_path / "exports"

    source = discover_longform_episode(cfg, work, base_url="https://staging.prototech.co.in", repo_root=tmp_path)
    first = export_bundle(source, export_root)
    assert first.validation.ok is True
    assert len(first.bundle.labs) == 1  # explicitly external_lab_verified=True emits externalUrl lab

    (first.bundle_dir / "editorial-overrides.json").write_text(
        json.dumps(
            {
                "override_fields": {"title": "Operator Curated Latency Title"},
                "manual_sections": [{"heading": "Production Field Note", "markdown": "Measured 42 ms P99 in staging."}],
            }
        ),
        encoding="utf-8",
    )

    attach_youtube_metadata(first.bundle_dir, video_id="dQw4w9WgXcQ", playlist_id="PLProtoTech01", repo_root=tmp_path)
    # Re-export authored content TWICE
    export_bundle(discover_longform_episode(cfg, work, repo_root=tmp_path), export_root)
    reexported = export_bundle(discover_longform_episode(cfg, work, repo_root=tmp_path), export_root)

    fm, body = parse_frontmatter((reexported.bundle_dir / "article.md").read_text(encoding="utf-8"))
    assert fm["title"] == "Operator Curated Latency Title"
    assert fm["videoId"] == "dQw4w9WgXcQ"
    assert body.count("## Production Field Note") == 1
    meta = json.loads((reexported.bundle_dir / "bundle.json").read_text(encoding="utf-8"))
    assert meta["youtube_playlist_id"] == "PLProtoTech01"
    assert meta["base_url"] == "https://staging.prototech.co.in"
    assert meta["article_url"] == "https://staging.prototech.co.in/blog/sd-ep03-latency/"

    # Read-only validate leaves files & nanosecond mtimes byte-identical
    before = {
        p.relative_to(export_root).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns)
        for p in sorted(export_root.rglob("*"))
        if p.is_file()
    }
    assert validate_bundle_dir(reexported.bundle_dir, load_contract(None), verify_hashes=True).ok is True
    after = {
        p.relative_to(export_root).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns)
        for p in sorted(export_root.rglob("*"))
        if p.is_file()
    }
    assert before == after


def test_backfill_candidates_skips_demo_projects(tmp_path: Path):
    _make_sample_episode(tmp_path, slug="sd-ep03-latency")
    _make_sample_episode(tmp_path, slug="demo-blackboard")
    assert [c["slug"] for c in backfill_candidates(tmp_path / "config", tmp_path / "work")] == ["sd-ep03-latency"]


# --- H1: Push destination pinning, pushurl/insteadOf/multi-URL rejection & zero-leak diagnostics ---


def test_h1_push_destination_rejects_wrong_repo_pushurl_rewrites_multi_urls_and_never_leaks_secrets(
    tmp_path: Path, monkeypatch
):
    # Direct validator accepts approved repo (with or without .git) and rejects wrong host/repo/creds/scheme
    assert _validate_approved_https_repo("https://github.com/uditaswal/prototech-content.git") == (
        "github.com",
        "uditaswal/prototech-content",
    )
    assert _validate_approved_https_repo("https://github.com/uditaswal/prototech-content") == (
        "github.com",
        "uditaswal/prototech-content",
    )
    for bad_url in (
        "https://github.com/other-owner/prototech-content.git",
        "https://github.com/uditaswal/other-repo.git",
        "https://evil.example/uditaswal/prototech-content.git",
        "https://github.com:8443/uditaswal/prototech-content.git",
        "https://user:embedded-secret-xyz@github.com/uditaswal/prototech-content.git",
        "http://github.com/uditaswal/prototech-content.git",
        "git@github.com:uditaswal/prototech-content.git",
    ):
        with pytest.raises(PublishBlockedError) as exc_info:
            _validate_approved_https_repo(bad_url)
        assert "embedded-secret-xyz" not in str(exc_info.value)
        assert bad_url not in str(exc_info.value)

    monkeypatch.setenv("TUBEFORGE_PROTOTECH_CONTENT_TOKEN", "dummy-push-secret-4242")

    def _run_blocked_push(case_name: str, setup_fn):
        case_dir = tmp_path / case_name
        repo = _make_verified_content_repo(case_dir, with_remote="https://github.com/uditaswal/prototech-content.git")
        setup_fn(repo)
        head_before = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, capture_output=True, text=True
        ).stdout.strip()
        contract = load_contract(repo)
        cfg, work = _make_sample_episode(case_dir, with_authored_article=True)
        res = export_bundle(
            discover_longform_episode(cfg, work, youtube_video_id="AbCdEf12345", repo_root=case_dir),
            case_dir / "exports",
            contract=contract,
        )
        policy = PublishPolicy(
            publishing_enabled=True,
            repo_path=str(repo),
            target_branch="main",
            publish_mode="auto",
            require_approval=True,
        )
        with pytest.raises(PublishBlockedError) as exc_info:
            publish_bundle(res.bundle_dir, policy=policy, approved_by="operator", push=True)
        err_text = str(exc_info.value)
        assert "dummy-push-secret-4242" not in err_text
        assert "embedded-cred-99" not in err_text
        st_text = (res.bundle_dir / "publish-state.json").read_text(encoding="utf-8")
        assert "dummy-push-secret-4242" not in st_text
        assert "embedded-cred-99" not in st_text
        # Checkout completely untouched when push destination is blocked
        head_after = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, capture_output=True, text=True
        ).stdout.strip()
        assert head_after == head_before
        assert subprocess.run(["git", "-C", str(repo), "status", "--porcelain"], check=True, capture_output=True, text=True).stdout.strip() == ""
        assert not (repo / "blog/sd-ep03-latency/index.md").exists()

    # 1. Different push host via remote.origin.pushurl
    _run_blocked_push(
        "diff-push-host",
        lambda r: subprocess.run(
            ["git", "-C", str(r), "remote", "set-url", "--push", "origin", "https://evil.example/uditaswal/prototech-content.git"],
            check=True,
        ),
    )
    # 2. Different repository on github.com
    _run_blocked_push(
        "diff-repo-same-host",
        lambda r: subprocess.run(
            ["git", "-C", str(r), "remote", "set-url", "origin", "https://github.com/uditaswal/wrong-repo.git"],
            check=True,
        ),
    )
    # 3. Multiple push URLs
    _run_blocked_push(
        "multi-push-urls",
        lambda r: subprocess.run(
            ["git", "-C", str(r), "remote", "set-url", "--add", "--push", "origin", "https://github.com/uditaswal/prototech-content.git"],
            check=True,
        )
        and subprocess.run(
            ["git", "-C", str(r), "remote", "set-url", "--add", "--push", "origin", "https://evil.example/uditaswal/prototech-content.git"],
            check=True,
        ),
    )
    # 4. Local url.*.pushInsteadOf rewrite
    _run_blocked_push(
        "push-instead-of",
        lambda r: subprocess.run(
            ["git", "-C", str(r), "config", "--local", "url.https://evil.example/.pushInsteadOf", "https://github.com/"],
            check=True,
        ),
    )
    # 5. Embedded credentials in push URL
    _run_blocked_push(
        "embedded-creds",
        lambda r: subprocess.run(
            ["git", "-C", str(r), "remote", "set-url", "origin", "https://user:embedded-cred-99@github.com/uditaswal/prototech-content.git"],
            check=True,
        ),
    )
    # 6. Non-HTTPS push URL
    _run_blocked_push(
        "non-https",
        lambda r: subprocess.run(
            ["git", "-C", str(r), "remote", "set-url", "origin", "git@github.com:uditaswal/prototech-content.git"],
            check=True,
        ),
    )


# --- H2: Single validated snapshot binding, metadata swaps & symlinked sidecars -----------------


def test_h2_snapshot_binding_metadata_swaps_and_symlinked_sidecars(tmp_path: Path, monkeypatch):
    repo = _make_verified_content_repo(tmp_path)
    contract = load_contract(repo)
    cfg, work = _make_sample_episode(tmp_path, with_authored_article=True)
    export_root = tmp_path / "exports"
    res = export_bundle(
        discover_longform_episode(cfg, work, youtube_video_id="AbCdEf12345", repo_root=tmp_path),
        export_root,
        contract=contract,
    )
    policy = PublishPolicy(
        publishing_enabled=True,
        repo_path=str(repo),
        target_branch="main",
        publish_mode="auto",
        require_approval=True,
    )

    # Verify validated snapshot binds exact planned bytes, including bundle.json and course patch, and excludes component requests
    rep, snap = validate_bundle_dir_with_snapshot(res.bundle_dir, contract, verify_hashes=True, verify_contract_match=True)
    assert rep.ok is True and snap is not None
    assert "bundle.json" in snap.approved_bytes
    assert "course-manifest-patch.json" in snap.approved_bytes
    assert snap.course_patch["course_id"] == snap.meta["course_id"]
    assert snap.course_patch["base_course_sha256"] == manifest_digest(snap.course_manifest)
    dry = dry_run_publish(res.bundle_dir, policy=policy, approved_by="operator")
    assert all("component-requests" not in p for p in dry.planned_files)
    assert sorted(dry.planned_files) == sorted(
        ["blog/sd-ep03-latency/index.md", "courses/system-design.json", "quizzes/sd-ep03-latency-quiz.json"]
    )

    # 1. Swap bundle.json metadata AFTER validation (change slug + drop quiz_id) -> caught before Git write
    import tubeforge.website.publisher as pub_mod

    orig_snap_fn = pub_mod.validate_bundle_dir_with_snapshot
    orig_meta_bytes = (res.bundle_dir / "bundle.json").read_bytes()

    def validate_then_swap_meta(*args, **kwargs):
        out = orig_snap_fn(*args, **kwargs)
        swapped = json.loads(orig_meta_bytes.decode("utf-8"))
        swapped["slug"] = "hijacked-slug"
        swapped["quiz_id"] = None
        (res.bundle_dir / "bundle.json").write_text(json.dumps(swapped, indent=2), encoding="utf-8")
        return out

    monkeypatch.setattr(pub_mod, "validate_bundle_dir_with_snapshot", validate_then_swap_meta)
    with pytest.raises(PublishBlockedError, match="integrity.toctou_changed"):
        publish_bundle(res.bundle_dir, policy=policy, approved_by="operator")
    assert not (repo / "blog/hijacked-slug/index.md").exists()
    assert not (repo / "blog/sd-ep03-latency/index.md").exists()
    monkeypatch.setattr(pub_mod, "validate_bundle_dir_with_snapshot", orig_snap_fn)
    (res.bundle_dir / "bundle.json").write_bytes(orig_meta_bytes)

    # 2. Pre-validation slug change / quiz drop stops before reading publish-state.json
    mutated = json.loads(orig_meta_bytes.decode("utf-8"))
    mutated["quiz_id"] = None
    (res.bundle_dir / "bundle.json").write_text(json.dumps(mutated, indent=2), encoding="utf-8")
    outside = tmp_path / "outside.json"
    outside.write_text('{"attempts": 0}', encoding="utf-8")
    ps_path = res.bundle_dir / "publish-state.json"
    orig_ps_bytes = ps_path.read_bytes()
    ps_path.unlink()
    os.symlink(outside, ps_path)
    # Validation fails first -> stops before even opening publish-state.json (error is validation, not sidecar)
    with pytest.raises(PublishBlockedError, match="Live bundle validation failed"):
        publish_bundle(res.bundle_dir, policy=policy, approved_by="operator")
    (res.bundle_dir / "bundle.json").write_bytes(orig_meta_bytes)

    # 3. With valid bundle, symlinked publish-state.json is rejected BEFORE any Git writes
    with pytest.raises(PublishBlockedError, match="Symlink sidecar rejected"):
        publish_bundle(res.bundle_dir, policy=policy, approved_by="operator")
    assert not (repo / "blog/sd-ep03-latency/index.md").exists()
    ps_path.unlink()
    ps_path.write_bytes(orig_ps_bytes)

    # 4. Symlinked _courses/<id>.overrides.json sidecar is rejected BEFORE any Git writes
    ov_path = export_root / "_courses" / "system-design.overrides.json"
    ov_path.parent.mkdir(parents=True, exist_ok=True)
    os.symlink(outside, ov_path)
    with pytest.raises(PublishBlockedError, match="Symlink sidecar rejected"):
        publish_bundle(res.bundle_dir, policy=policy, approved_by="operator")
    assert not (repo / "blog/sd-ep03-latency/index.md").exists()
    ov_path.unlink()

    # 5. Intentional project data symlink ABOVE export root still validates & publishes cleanly
    sym_data = tmp_path / "linked-data"
    os.symlink(export_root, sym_data)
    pub = publish_bundle(sym_data / "sd-ep03-latency", policy=policy, approved_by="operator")
    assert pub.published is True


# --- H3: Synchronized concurrent publishers, deletion/competing-creation detection & rollback ---


def test_h3_synchronized_concurrent_publishers_deletions_and_competing_creation(tmp_path: Path):
    # Scenario A: Synchronized concurrent distinct additions via ThreadPoolExecutor + Barrier
    repo_a = _make_verified_content_repo(tmp_path / "case_a")
    contract_a = load_contract(repo_a)
    export_a = tmp_path / "case_a" / "exports"
    policy_a = PublishPolicy(
        publishing_enabled=True, repo_path=str(repo_a), target_branch="main", publish_mode="auto", require_approval=True
    )
    cfg3, work3 = _make_sample_episode(tmp_path / "case_a", slug="sd-ep03-latency", episode_number=3, with_authored_article=True)
    cfg4, work4 = _make_sample_episode(tmp_path / "case_a", slug="sd-ep04-caching", episode_number=4, with_authored_article=True)
    res3 = export_bundle(discover_longform_episode(cfg3, work3, youtube_video_id="VideoThree1", repo_root=tmp_path / "case_a"), export_a, contract=contract_a)
    res4 = export_bundle(discover_longform_episode(cfg4, work4, youtube_video_id="VideoFour11", repo_root=tmp_path / "case_a"), export_a, contract=contract_a)

    barrier = threading.Barrier(2)

    def _run_pub(bdir: Path):
        barrier.wait(timeout=5)
        return publish_bundle(bdir, policy=policy_a, approved_by="operator")

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_run_pub, res3.bundle_dir)
        f2 = pool.submit(_run_pub, res4.bundle_dir)
        out1, out2 = f1.result(timeout=15), f2.result(timeout=15)

    assert out1.published is True and out2.published is True
    assert list(repo_a.rglob("*.lock")) == []
    assert subprocess.run(["git", "-C", str(repo_a), "status", "--porcelain"], check=True, capture_output=True, text=True).stdout.strip() == ""
    merged_a = json.loads((repo_a / "courses/system-design.json").read_text(encoding="utf-8"))
    assert [ep["id"] for ep in merged_a["episodes"]] == ["sd-ep03-latency", "sd-ep04-caching"]

    # Scenario B: Concurrent course deletion detected under recorded_base
    (repo_a / "courses/system-design.json").unlink()
    subprocess.run(["git", "-C", str(repo_a), "add", "-u", "courses/system-design.json"], check=True)
    subprocess.run(["git", "-C", str(repo_a), "commit", "-m", "chore: delete course"], check=True, capture_output=True)
    with pytest.raises(ManifestConflictError, match="deleted concurrently"):
        publish_bundle(res3.bundle_dir, policy=policy_a, approved_by="operator")
    assert subprocess.run(["git", "-C", str(repo_a), "status", "--porcelain"], check=True, capture_output=True, text=True).stdout.strip() == ""

    # Scenario C: Concurrent episode deletion detected under recorded_base
    repo_c = _make_verified_content_repo(tmp_path / "case_c")
    contract_c = load_contract(repo_c)
    policy_c = PublishPolicy(
        publishing_enabled=True, repo_path=str(repo_c), target_branch="main", publish_mode="auto", require_approval=True
    )
    cfg_c, work_c = _make_sample_episode(tmp_path / "case_c", slug="sd-ep03-latency", episode_number=3, with_authored_article=True)
    res_c1 = export_bundle(discover_longform_episode(cfg_c, work_c, youtube_video_id="VideoThree1", repo_root=tmp_path / "case_c"), tmp_path / "case_c/exp1", contract=contract_c)
    publish_bundle(res_c1.bundle_dir, policy=policy_c, approved_by="operator")
    # Export again recording Ep 3 in repo_base_episode
    res_c2 = export_bundle(discover_longform_episode(cfg_c, work_c, youtube_video_id="VideoThree1", repo_root=tmp_path / "case_c"), tmp_path / "case_c/exp2", contract=contract_c)
    # Concurrently remove Ep 3 from courses/system-design.json
    c_data = json.loads((repo_c / "courses/system-design.json").read_text(encoding="utf-8"))
    c_data["episodes"] = []
    (repo_c / "courses/system-design.json").write_text(json.dumps(c_data, indent=2) + "\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo_c), "add", "courses/system-design.json"], check=True)
    subprocess.run(["git", "-C", str(repo_c), "commit", "-m", "chore: remove ep3"], check=True, capture_output=True)
    with pytest.raises(ManifestConflictError, match="deleted concurrently"):
        publish_bundle(res_c2.bundle_dir, policy=policy_c, approved_by="operator")
    assert subprocess.run(["git", "-C", str(repo_c), "status", "--porcelain"], check=True, capture_output=True, text=True).stdout.strip() == ""

    # Scenario D: Competing creation of same episode when course was initially absent (expect_absent)
    repo_d = _make_verified_content_repo(tmp_path / "case_d")
    (repo_d / "courses/system-design.json").unlink()
    subprocess.run(["git", "-C", str(repo_d), "add", "-u"], check=True)
    subprocess.run(["git", "-C", str(repo_d), "commit", "-m", "chore: start without course"], check=True, capture_output=True)
    contract_d = load_contract(repo_d)
    policy_d = PublishPolicy(
        publishing_enabled=True, repo_path=str(repo_d), target_branch="main", publish_mode="auto", require_approval=True
    )
    cfg_d1, work_d1 = _make_sample_episode(tmp_path / "case_d/a", slug="sd-ep03-latency", episode_number=3, with_authored_article=True)
    cfg_d2, work_d2 = _make_sample_episode(tmp_path / "case_d/b", slug="sd-ep03-latency", episode_number=3, with_authored_article=True)
    spec_d2 = json.loads((cfg_d2 / "spec.json").read_text(encoding="utf-8"))
    spec_d2["title"] = "Competing Title for Ep 03"
    (cfg_d2 / "spec.json").write_text(json.dumps(spec_d2, indent=2), encoding="utf-8")
    res_d1 = export_bundle(discover_longform_episode(cfg_d1, work_d1, youtube_video_id="VideoThree1", repo_root=tmp_path / "case_d/a"), tmp_path / "case_d/exp1", contract=contract_d)
    res_d2 = export_bundle(discover_longform_episode(cfg_d2, work_d2, youtube_video_id="VideoThree1", repo_root=tmp_path / "case_d/b"), tmp_path / "case_d/exp2", contract=contract_d)
    assert json.loads((res_d1.bundle_dir / "course-manifest-patch.json").read_text(encoding="utf-8"))["repo_base_mode"] == "expect_absent"

    b2 = threading.Barrier(2)

    def _race(bdir: Path):
        b2.wait(timeout=5)
        try:
            return ("ok", publish_bundle(bdir, policy=policy_d, approved_by="operator"))
        except ManifestConflictError as exc:
            return ("conflict", str(exc))

    with ThreadPoolExecutor(max_workers=2) as pool:
        r1 = pool.submit(_race, res_d1.bundle_dir)
        r2 = pool.submit(_race, res_d2.bundle_dir)
        outcomes = [r1.result(timeout=15), r2.result(timeout=15)]

    assert sorted(o[0] for o in outcomes) == ["conflict", "ok"]
    assert list(repo_d.rglob("*.lock")) == []
    assert subprocess.run(["git", "-C", str(repo_d), "status", "--porcelain"], check=True, capture_output=True, text=True).stdout.strip() == ""


# --- M1: Contract authority structural parity & strict component registry typing ----------------


def test_m1_contract_rejects_weakened_schemas_and_non_boolean_registry(tmp_path: Path):
    def _check_fails(name: str, mutate_fn):
        r = _make_verified_content_repo(tmp_path / name)
        mutate_fn(r)
        c = load_contract(r)
        assert c.verified is False, f"{name} should fail closed"

    # 1. Weakened required fields
    def _drop_required(r: Path):
        s = json.loads((r / "schemas/article.schema.json").read_text(encoding="utf-8"))
        s["required"] = [k for k in s["required"] if k != "tags"]
        (r / "schemas/article.schema.json").write_text(json.dumps(s), encoding="utf-8")

    _check_fails("drop-required", _drop_required)

    # 2. Loosened limits (tags maxItems > 10)
    def _loosen_limit(r: Path):
        s = json.loads((r / "schemas/article.schema.json").read_text(encoding="utf-8"))
        s["properties"]["tags"]["maxItems"] = 12
        (r / "schemas/article.schema.json").write_text(json.dumps(s), encoding="utf-8")

    _check_fails("loosen-limit", _loosen_limit)

    # 3. Loosened GitHub host pattern
    def _loosen_host(r: Path):
        s = json.loads((r / "schemas/course.schema.json").read_text(encoding="utf-8"))
        s["properties"]["github"]["items"]["properties"]["url"]["pattern"] = "^https://.*$"
        (r / "schemas/course.schema.json").write_text(json.dumps(s), encoding="utf-8")

    _check_fails("loosen-host", _loosen_host)

    # 4. Dropped quiz uniqueItems
    def _drop_unique(r: Path):
        s = json.loads((r / "schemas/quiz.schema.json").read_text(encoding="utf-8"))
        s["properties"]["questions"]["items"]["properties"]["options"].pop("uniqueItems", None)
        (r / "schemas/quiz.schema.json").write_text(json.dumps(s), encoding="utf-8")

    _check_fails("drop-unique", _drop_unique)

    # 5. Altered lab allOf rule
    def _drop_lab_rule(r: Path):
        s = json.loads((r / "schemas/lab.schema.json").read_text(encoding="utf-8"))
        s["allOf"] = s["allOf"][:1]
        (r / "schemas/lab.schema.json").write_text(json.dumps(s), encoding="utf-8")

    _check_fails("drop-lab-rule", _drop_lab_rule)

    # 6. Unapproved component ID in lab schema
    def _unapproved_comp(r: Path):
        s = json.loads((r / "schemas/lab.schema.json").read_text(encoding="utf-8"))
        s["properties"]["component"]["enum"] = ["load-balancer", "evil-widget"]
        (r / "schemas/lab.schema.json").write_text(json.dumps(s), encoding="utf-8")

    _check_fails("unapproved-comp", _unapproved_comp)

    # 7. Non-boolean implemented="false" in component registry
    def _non_bool_registry(r: Path):
        (r / "schemas/lab-components.json").write_text(
            json.dumps({"components": [{"id": "load-balancer", "implemented": "false"}]}),
            encoding="utf-8",
        )

    _check_fails("non-bool-registry", _non_bool_registry)


# --- M2: Malformed shapes, unclosed math blocks & final-repo cross-reference checks -------------


def test_m2_malformed_shapes_unclosed_math_and_unresolved_repo_references(tmp_path: Path):
    repo = _make_verified_content_repo(tmp_path)
    contract = load_contract(repo)
    cfg, work = _make_sample_episode(tmp_path, with_authored_article=True, supported_component_lab=True)
    res = export_bundle(
        discover_longform_episode(cfg, work, youtube_video_id="AbCdEf12345", repo_root=tmp_path),
        tmp_path / "exports",
        contract=contract,
    )
    assert res.validation.ok is True

    # 1. Malformed shapes (numeric episode, numeric question, mixed binary-search values) -> structured errors, no TypeError
    mal_dir = tmp_path / "malformed-bundle"
    res_mal = export_bundle(
        discover_longform_episode(cfg, work, youtube_video_id="AbCdEf12345", repo_root=tmp_path),
        mal_dir,
        contract=contract,
    )
    bdir = res_mal.bundle_dir
    c_mal = json.loads((bdir / "courses/system-design.json").read_text(encoding="utf-8"))
    c_mal["episodes"] = [123]
    (bdir / "courses/system-design.json").write_text(json.dumps(c_mal), encoding="utf-8")
    q_mal = json.loads((bdir / "quizzes/sd-ep03-latency-quiz.json").read_text(encoding="utf-8"))
    q_mal["questions"] = [42]
    (bdir / "quizzes/sd-ep03-latency-quiz.json").write_text(json.dumps(q_mal), encoding="utf-8")
    l_mal = json.loads((bdir / "labs/sd-ep03-latency-lb.json").read_text(encoding="utf-8"))
    l_mal["component"] = "binary-search"
    l_mal["config"] = {"values": [1, "2", 3], "target": 2}
    (bdir / "labs/sd-ep03-latency-lb.json").write_text(json.dumps(l_mal), encoding="utf-8")
    rep_bad = validate_bundle_dir(bdir, contract, require_youtube_id=True, verify_hashes=False)
    assert rep_bad.ok is False
    bad_codes = {i.code for i in rep_bad.errors}
    assert "course.malformed_episode" in bad_codes
    assert "quiz.malformed_question" in bad_codes
    assert "labs.invalid_binary_search_values" in bad_codes

    # 2. Unclosed $$ math block followed by <script> -> reports BOTH unclosed_math_block and raw_html/forbidden_embed
    math_bundle = copy.deepcopy(res.bundle)
    math_bundle.article_markdown += "\n$$\nE = mc^2\n<script>alert(1)</script>\n"
    rep_math = validate_bundle(math_bundle, contract, require_youtube_id=True)
    codes = {i.code for i in rep_math.errors}
    assert "markdown.unclosed_math_block" in codes
    assert "security.raw_html" in codes
    assert "security.forbidden_embed" in codes

    # 3. Missing course target in existing repo blocks publication before Git writes
    c_path = repo / "courses/system-design.json"
    c_obj = json.loads(c_path.read_text(encoding="utf-8"))
    c_obj["episodes"] = [
        {"id": "sd-ep01-intro", "number": 1, "title": "Intro", "article": "sd-ep01-intro", "labs": ["missing-lab"], "quiz": "missing-quiz"}
    ]
    c_path.write_text(json.dumps(c_obj, indent=2) + "\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "courses/system-design.json"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "chore: add ep1 with missing targets"], check=True, capture_output=True)

    res_fresh = export_bundle(
        discover_longform_episode(cfg, work, youtube_video_id="AbCdEf12345", repo_root=tmp_path),
        tmp_path / "exports-m2",
        contract=contract,
    )
    policy = PublishPolicy(
        publishing_enabled=True, repo_path=str(repo), target_branch="main", publish_mode="auto", require_approval=True
    )
    with pytest.raises(PublishBlockedError, match="Unresolved course episode"):
        publish_bundle(res_fresh.bundle_dir, policy=policy, approved_by="operator")
    assert not (repo / "blog/sd-ep03-latency/index.md").exists()

    # 4. Once earlier episode's existing targets exist in repo, publishing ep-03 succeeds cleanly!
    (repo / "blog/sd-ep01-intro").mkdir(parents=True, exist_ok=True)
    (repo / "blog/sd-ep01-intro/index.md").write_text(
        "---\nschema: 1\nid: sd-ep01-intro\nslug: sd-ep01-intro\ntitle: Intro\ndescription: Ep 1\n"
        "publishedAt: '2026-01-01'\ncategory: System design\ntags: [system-design]\nstatus: published\n"
        "course:\n  id: system-design\n  episode: 1\n---\n\n## Intro\n",
        encoding="utf-8",
    )
    (repo / "labs").mkdir(exist_ok=True)
    (repo / "labs/missing-lab.json").write_text('{"schema":1,"id":"missing-lab"}\n', encoding="utf-8")
    (repo / "quizzes").mkdir(exist_ok=True)
    (repo / "quizzes/missing-quiz.json").write_text('{"schema":1,"id":"missing-quiz"}\n', encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "chore: satisfy ep1 references"], check=True, capture_output=True)

    res_ok = export_bundle(
        discover_longform_episode(cfg, work, youtube_video_id="AbCdEf12345", repo_root=tmp_path),
        tmp_path / "exports-m2-ok",
        contract=contract,
    )
    pub = publish_bundle(res_ok.bundle_dir, policy=policy, approved_by="operator")
    assert pub.published is True


# --- M3: Stale undeclared lab warning + clean isolated release staging --------------------------


def test_m3_undeclared_stale_labs_warn_and_stage_release_produces_clean_verified_set(tmp_path: Path):
    repo = _make_verified_content_repo(tmp_path)
    contract = load_contract(repo)
    cfg, work = _make_sample_episode(tmp_path, with_authored_article=True)
    export_root = tmp_path / "exports"

    first = export_bundle(discover_longform_episode(cfg, work, repo_root=tmp_path), export_root, contract=contract)
    # Plant editorial overrides + attached YouTube metadata + stale obsolete lab JSON file
    (first.bundle_dir / "editorial-overrides.json").write_text(
        json.dumps(
            {
                "override_fields": {"title": "Curated Verified Title"},
                "manual_sections": [{"heading": "Operator Note", "markdown": "Verified on staging."}],
            }
        ),
        encoding="utf-8",
    )
    (first.bundle_dir / "labs").mkdir(exist_ok=True)
    stale_lab = first.bundle_dir / "labs" / "obsolete-readme-only-lab.json"
    stale_lab.write_text('{"schema": 1, "id": "obsolete-readme-only-lab"}\n', encoding="utf-8")

    # Re-export after attaching YouTube ID -> preserves overrides/manual sections/YouTube AND warns on stale lab without deleting it
    reexp = attach_youtube_metadata(first.bundle_dir, video_id="dQw4w9WgXcQ", repo_path=repo, repo_root=tmp_path)
    assert reexp.validation.ok is True
    assert any(w.code == "bundle.undeclared_lab_files" for w in reexp.validation.warnings)
    assert stale_lab.is_file()  # never deletes files silently
    fm, body = parse_frontmatter((reexp.bundle_dir / "article.md").read_text(encoding="utf-8"))
    assert fm["title"] == "Curated Verified Title"
    assert fm["videoId"] == "dQw4w9WgXcQ"
    assert "## Operator Note" in body

    # Stage clean release files into a fresh empty directory -> excludes stale lab and local component requests
    staged_dir = tmp_path / "clean-release"
    manifest = stage_release_files(reexp.bundle_dir, staged_dir, contract=contract, require_youtube_id=True)
    assert manifest["excluded_undeclared_labs"] == ["labs/obsolete-readme-only-lab.json"]
    staged_rels = sorted(f["dest_rel"] for f in manifest["staged_files"])
    assert staged_rels == sorted(
        ["blog/sd-ep03-latency/index.md", "courses/system-design.json", "quizzes/sd-ep03-latency-quiz.json"]
    )
    assert not (staged_dir / "labs").exists()
    assert not (staged_dir / "component-requests").exists()

    # Reusing a non-empty staging directory is rejected
    with pytest.raises(ValueError, match="must be empty"):
        stage_release_files(reexp.bundle_dir, staged_dir, contract=contract)
