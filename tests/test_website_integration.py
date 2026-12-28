"""Scoped integration tests for ProtoTech website settings, description compatibility, Generations UI, and CLI."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

from tubeforge.api.app import DASHBOARD_HTML, create_app
from tubeforge.core import runtime_settings
from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings
from tubeforge.db.models import Base
from tubeforge.db.repositories import ArtifactRepository, JobRepository
from tubeforge.db.session import create_database
from tubeforge.pipeline import longform_tech as lf
from tubeforge.pipeline import longform_verify as verify
from tubeforge.reference import generation_extras as gx
from tubeforge.reference import manual_import as mi
from tubeforge.website.publisher import PublishPolicy


def test_runtime_settings_website_overrides_reach_publish_policy(tmp_path: Path, monkeypatch):
    store = runtime_settings.RuntimeSettings(tmp_path / "runtime-settings.json")
    monkeypatch.setattr(runtime_settings, "_shared", store)
    cfg = Settings(
        app=AppConfig(name="TubeForge test", environment="test"),
        database=DatabaseConfig(url=f"sqlite:///{tmp_path / 'settings.sqlite'}"),
    )

    store.update("website.publishing_enabled", True, "operator", cfg)
    store.update("website.target_branch", "content-staging", "operator", cfg)
    store.update("website.publish_mode", "auto", "operator", cfg)
    store.update("website.require_approval", False, "operator", cfg)
    store.update("website.max_retries", 5, "operator", cfg)

    policy = PublishPolicy.from_runtime_settings()
    assert policy.publishing_enabled is True
    assert policy.target_branch == "content-staging"
    assert policy.publish_mode == "auto"
    assert policy.require_approval is False
    assert policy.max_retries == 5


def test_longform_description_preserves_legacy_with_youtube_links_and_uses_blog_route_for_website():
    timeline = {"total": 900.0, "chapters": [{"t": 0.0, "title": "Intro"}, {"t": 120.0, "title": "Tail latency"}]}

    legacy_spec = {
        "youtube": {
            "summary": "Legacy summary.",
            "learn": ["Item 1"],
            "links": [{"promise": "repo", "url": "https://github.com/uditaswal/pulsepay-sysdesign/tree/main/ep-02"}],
            "hashtags": ["#Tech"],
        },
        "description_extra": "Code: https://github.com/uditaswal/pulsepay-sysdesign/tree/main/ep-02",
    }
    legacy_desc = lf.description(legacy_spec, timeline)
    assert "Resources\n" not in legacy_desc
    assert "Chapters\n0:00 Intro\n2:00 Tail latency" in legacy_desc
    assert verify.check_publish([], legacy_spec, legacy_desc) == []

    linked_spec = {
        "youtube": {"summary": "Latency deep dive.", "learn": ["P99"], "hashtags": ["#SystemDesign"]},
        "website": {
            "article_label": "Companion article",
            "article_url": "https://prototech.co.in/blog/sd-ep03-latency/",
            "github_label": "Companion GitHub folder (Ep 03 — Python labs forthcoming)",
            "github_url": "https://github.com/uditaswal/pulsepay-sysdesign/tree/main/ep-03",
        },
    }
    linked_desc = lf.description(linked_spec, timeline)
    assert "Resources\n" in linked_desc
    assert linked_desc.count("https://prototech.co.in/blog/sd-ep03-latency/") == 1
    assert linked_desc.count("https://github.com/uditaswal/pulsepay-sysdesign/tree/main/ep-03") == 1
    assert "Companion GitHub folder (Ep 03 — Python labs forthcoming)" in linked_desc


def test_make_py_keeps_website_stage_opt_in_and_fails_on_invalid_website_bundle(tmp_path: Path, monkeypatch):
    from scripts.longform_tech import make as make_mod

    assert "website" not in make_mod.ALL
    assert "describe" in make_mod.ALL

    # Strictly isolate DB telemetry (in-memory) and website.export_dir (under tmp_path)
    monkeypatch.setenv("TUBEFORGE_DATABASE_URL", "sqlite:///:memory:")
    isolated_export_dir = tmp_path / "website-out"
    store = runtime_settings.RuntimeSettings(tmp_path / "rt.json")
    cfg_settings = Settings(
        app=AppConfig(name="TubeForge test", environment="test"),
        database=DatabaseConfig(url="sqlite:///:memory:"),
    )
    store.update("website.export_dir", str(isolated_export_dir), "operator", cfg_settings)
    monkeypatch.setattr(runtime_settings, "_shared", store)

    # Verify opt-in --stages website propagates validation failure with nonzero exit code
    slug = "isolated-bad-ep-m4"
    shared_default_dir = make_mod.ROOT / "data" / "website-content"
    before_shared = sorted(p.name for p in shared_default_dir.iterdir()) if shared_default_dir.is_dir() else []

    cfg = tmp_path / slug
    cfg.mkdir()
    work = tmp_path / "bad-work"
    (cfg / "spec.json").write_text(
        json.dumps({"slug": slug, "title": "Bad", "script": "script.lf", "youtube": {"summary": "Thin"}}),
        encoding="utf-8",
    )
    (cfg / "script.lf").write_text('## c00 | Intro\n@title {"h":"Hi"}\nShort line.\n', encoding="utf-8")
    (cfg / "proofs.py").write_text('from tubeforge.pipeline.longform_verify import proof\n@proof("all")\ndef ok(s): s.illustrative("x")\n', encoding="utf-8")
    (cfg / "article.md").write_text("## Too short\nOnly ten words here.\n", encoding="utf-8")

    monkeypatch.setattr(make_mod, "requires_proofs", lambda _folder: False)
    monkeypatch.setattr("sys.argv", ["make.py", str(cfg), str(work), "--stages", "website"])
    rc = make_mod.main()
    assert rc == 1
    assert (work / "gate-website.txt").is_file()
    assert (isolated_export_dir / slug / "bundle.json").is_file()
    assert not (shared_default_dir / slug).exists()
    after_shared = sorted(p.name for p in shared_default_dir.iterdir()) if shared_default_dir.is_dir() else []
    assert after_shared == before_shared


def test_generations_details_exposes_companion_article_and_bundle_and_ui_json_download(tmp_path: Path):
    from types import SimpleNamespace

    db_url = f"sqlite:///{tmp_path / 'db.sqlite'}"
    database = create_database(DatabaseConfig(url=db_url))
    Base.metadata.create_all(database.engine)
    runtime = SimpleNamespace(
        database=database,
        jobs=JobRepository(database.session_factory),
        artifacts=ArtifactRepository(database.session_factory),
    )
    video = tmp_path / "ep03.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-f", "lavfi", "-i", "testsrc=s=160x90:d=5:r=10",
            "-f", "lavfi", "-i", "sine=d=5",
            "-shortest", "-pix_fmt", "yuv420p", str(video),
        ],
        check=True,
    )
    (result,) = mi.import_entries(runtime, [mi.Entry(video, "SD Ep 03")], tmp_path / "artifacts")
    job_id = result.job_id
    assert job_id

    article = tmp_path / "article.md"
    article.write_text("---\nschema: 1\nid: sd-ep03-latency\n---\n\n## Latency, the Slow Tail and Capacity\n\nBody text.\n", encoding="utf-8")
    bundle = tmp_path / "bundle.json"
    bundle.write_text(json.dumps({"slug": "sd-ep03-latency", "article_url": "https://prototech.co.in/blog/sd-ep03-latency/"}), encoding="utf-8")

    attached = gx.attach(runtime, job_id, {"website_article": article, "website_bundle": bundle}, tmp_path / "artifacts")
    assert [a.action for a in attached] == ["attached", "attached"]

    assert "j.artifacts.includes('website_bundle')" in DASHBOARD_HTML
    assert "text.dataset.documentExt='json'" in DASHBOARD_HTML

    settings = Settings(
        app=AppConfig(name="TubeForge test", environment="test"),
        auth=AuthConfig(enabled=True),
        database=DatabaseConfig(url=db_url),
    )
    settings.pipeline.voice.artifact_root = tmp_path / "artifacts"
    with TestClient(create_app(settings)) as client:
        client.app.state.runtime.auth.create_admin("operator", "correct-horse-battery-staple")
        assert client.post("/login", json={"username": "operator", "password": "correct-horse-battery-staple"}).status_code == 200
        resp = client.get(f"/api/jobs/{job_id}/details")
        assert resp.status_code == 200
        data = resp.json()
        art_item = next(i for i in data["items"] if i["name"] == "website_article")
        assert art_item["label"] == "Companion article (Markdown)"
        assert art_item["group"] == "text"
        assert "Latency, the Slow Tail and Capacity" in art_item["text"]
        assert client.get(art_item["download_url"]).text == article.read_text(encoding="utf-8")
        assert "Companion article (Markdown)" not in data["missing"]
    database.dispose()


def test_website_content_cli_generate_readonly_validate_preview_dry_run_and_blocked_publish(tmp_path: Path, capsys):
    from scripts.website_content_cli import main as cli_main
    from tests.test_website_content import _make_sample_episode

    cfg, work = _make_sample_episode(tmp_path, with_authored_article=True)
    export_dir = tmp_path / "website-out"

    rc = cli_main(["--export-dir", str(export_dir), "generate", "--config", str(cfg), "--work", str(work)])
    assert rc == 0
    gen_out = json.loads(capsys.readouterr().out)
    assert gen_out["validation"]["ok"] is True
    assert gen_out["article_url"] == "https://prototech.co.in/blog/sd-ep03-latency/"

    before = {
        p.relative_to(export_dir).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns)
        for p in sorted(export_dir.rglob("*"))
        if p.is_file()
    }
    rc = cli_main(["--export-dir", str(export_dir), "validate", "sd-ep03-latency"])
    assert rc == 0
    val_out = json.loads(capsys.readouterr().out)
    assert val_out["ok"] is True
    after = {
        p.relative_to(export_dir).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns)
        for p in sorted(export_dir.rglob("*"))
        if p.is_file()
    }
    assert before == after

    rc = cli_main(["--export-dir", str(export_dir), "preview", "sd-ep03-latency"])
    assert rc == 0
    prev_out = json.loads(capsys.readouterr().out)
    assert prev_out["slug"] == "sd-ep03-latency"

    rc = cli_main(["--export-dir", str(export_dir), "dry-run", "sd-ep03-latency"])
    assert rc == 0
    dry_out = json.loads(capsys.readouterr().out)
    assert dry_out["dry_run"] is True
    assert dry_out["blocked_reasons"]

    rc = cli_main(["--export-dir", str(export_dir), "publish", "sd-ep03-latency", "--approved-by", "operator"])
    assert rc == 2
    pub_out = json.loads(capsys.readouterr().out)
    assert pub_out["blocked"] is True
