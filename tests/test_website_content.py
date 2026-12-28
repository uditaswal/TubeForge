"""Scoped regression tests for the ProtoTech website content exporter, contract, validator, course merger and publisher."""
from __future__ import annotations

import json
import os
import subprocess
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
)
from tubeforge.website.publisher import (
    PublishBlockedError,
    PublishPolicy,
    _validate_https_remote_host,
    _validate_safe_destination,
    dry_run_publish,
    publish_bundle,
    retry_publish,
)
from tubeforge.website.validator import sha256_file, validate_bundle, validate_bundle_dir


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

    orig_validate = pub_mod.validate_bundle_dir_with_bytes

    def validate_then_tamper(*args, **kwargs):
        out = orig_validate(*args, **kwargs)
        (res.bundle_dir / "article.md").write_text(
            (res.bundle_dir / "article.md").read_text(encoding="utf-8") + "\nTOCTOU tamper\n",
            encoding="utf-8",
        )
        return out

    monkeypatch.setattr(pub_mod, "validate_bundle_dir_with_bytes", validate_then_tamper)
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
            assert "github.com" in script_text
            assert "top-secret-token-999" not in script_text
            # Verify askpass rejects prompts for a different host and succeeds for github.com
            wrong = subprocess.run([str(ap), "Password for 'https://evil.example':"], env=env, capture_output=True, text=True)
            assert wrong.returncode != 0 and "top-secret-token-999" not in wrong.stdout
            right = subprocess.run([str(ap), "Password for 'https://github.com':"], env=env, capture_output=True, text=True)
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
