"""A source clip needs current explicit review, independent of batch topics."""
import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from tubeforge.core.config import DatabaseConfig
from tubeforge.db.models import Base
from tubeforge.db.session import create_database
from tubeforge.db.repositories import Artifact, ArtifactRepository, ApprovalRepository, JobRepository
from tubeforge.domain.contracts import ContentRequest, SourceReference
from tubeforge.domain.states import ApprovalGate, JobState
from tubeforge.pipeline.youtube_review import reviewed_youtube_disclosure


@pytest.fixture
def reviewed_clip(tmp_path):
    db = create_database(DatabaseConfig(url=f"sqlite:///{tmp_path / 'review.db'}"))
    Base.metadata.create_all(db.engine)
    jobs = JobRepository(db.session_factory)
    jobs.create("clip", ContentRequest(
        topic="Clip", angle="Review", target_duration_seconds=30, language="en",
        audience="general", prompt_version="source-clip-v1", production_mode="source_clip",
        source_url="https://example.com/video",
        sources=(SourceReference(source_id="source", url="https://example.com/video", title="Source"),),
    ))
    jobs.update_state("clip", JobState.FINAL_READY)
    root = tmp_path / "artifacts"
    folder = root / "clip"
    folder.mkdir(parents=True)
    repo = ArtifactRepository(db.session_factory)

    def save(stage, name, content):
        path = folder / (name + (".mp4" if name == "final" else ".json"))
        path.write_bytes(content)
        digest = hashlib.sha256(content).hexdigest()
        repo.save(Artifact("clip", stage, name, str(path), digest, {}))
        return digest

    video = save(JobState.FINAL_RENDERING, "final", b"reviewed video")
    qa = save(JobState.FINAL_READY, "quality_report", json.dumps({
        "profile": "source-clip-v1", "passed": True, "final_checksum_sha256": video,
    }).encode())
    thumb = folder / "publishing"
    thumb.mkdir()
    (thumb / "thumbnail.jpg").write_bytes(b"reviewed jpeg")
    thumb_hash = hashlib.sha256(b"reviewed jpeg").hexdigest()
    (thumb / "thumbnail.json").write_text(json.dumps({"file": "thumbnail.jpg", "sha256": thumb_hash}))
    rights = {"basis": "owned", "evidence": "Original recording owned by operator",
              "attribution": "", "platform_disclosure_required": False}
    evidence = {"version": "clip-review-v1", "job_id": "clip", "final_checksum": video,
                "thumbnail_checksum": thumb_hash, "quality_checksum": qa, "rights": rights}
    identity = hashlib.sha256(json.dumps(evidence, sort_keys=True).encode()).hexdigest()
    record = save(JobState.FINAL_RENDERING, "clip_disclosure_record",
                  json.dumps({"rights": rights, "evidence": evidence, "reviewed_identity": identity}).encode())
    ApprovalRepository(db.session_factory).record(
        "review", "clip", ApprovalGate.CLIP_REVIEW, actor="operator",
        reviewed_identity=identity, audit={"record_sha256": record},
    )
    asset = SimpleNamespace(source_job_id="clip", sha256=video)
    reviews = SimpleNamespace(exports=SimpleNamespace(artifact_root=root))
    return db, asset, reviews, folder, identity


def test_clip_review_does_not_require_batch_topic(reviewed_clip):
    db, asset, reviews, _, identity = reviewed_clip
    with db.session_factory() as session:
        assert reviewed_youtube_disclosure(session, asset, reviews)["reviewed_identity"] == identity


def test_unselected_revision_cannot_reuse_a_valid_clip_review(reviewed_clip):
    from tubeforge.db.models import PipelineJobRecord
    db,asset,reviews,*_=reviewed_clip
    with db.session_factory.begin() as session:
        job=session.get(PipelineJobRecord,'clip')
        request=json.loads(job.request_json)
        request['clip_revision_id']='a'*32
        job.request_json=json.dumps(request)
    with db.session_factory() as session, pytest.raises(ValueError,match='select this revision'):
        reviewed_youtube_disclosure(session,asset,reviews)


@pytest.mark.parametrize("changed", ["final.mp4", "quality_report.json", "clip_disclosure_record.json", "publishing/thumbnail.jpg"])
def test_clip_gate_rejects_changed_review_evidence(reviewed_clip, changed):
    db, asset, reviews, folder, _ = reviewed_clip
    (folder / changed).write_bytes(b"changed")
    with db.session_factory() as session, pytest.raises(ValueError):
        reviewed_youtube_disclosure(session, asset, reviews)


def test_clip_gate_requires_an_explicit_approval(reviewed_clip):
    from sqlalchemy import delete
    from tubeforge.db.models import ApprovalRecord
    db, asset, reviews, _, _ = reviewed_clip
    with db.session_factory.begin() as session:
        session.execute(delete(ApprovalRecord))
    with db.session_factory() as session, pytest.raises(ValueError, match="explicit clip"):
        reviewed_youtube_disclosure(session, asset, reviews)


def test_clip_gate_rejects_legacy_placeholder_qa(reviewed_clip):
    db, asset, reviews, folder, _ = reviewed_clip
    path = folder / "quality_report.json"
    path.write_text(json.dumps({"passed": True, "final_checksum_sha256": asset.sha256}))
    ArtifactRepository(db.session_factory).save(Artifact(
        "clip", JobState.FINAL_READY, "quality_report", str(path),
        hashlib.sha256(path.read_bytes()).hexdigest(), {},
    ))
    with db.session_factory() as session, pytest.raises(ValueError, match="source-clip-v1"):
        reviewed_youtube_disclosure(session, asset, reviews)


def test_review_service_persists_atomic_decision_and_rejects_stale_preview(reviewed_clip, monkeypatch):
    from tubeforge.pipeline.clip_review import ClipReviewService, ClipRights
    db, asset, reviews, _, _ = reviewed_clip
    service = ClipReviewService(db.session_factory, reviews.exports.artifact_root)
    rights = ClipRights(basis="licensed", evidence="Written permission from owner",
                       attribution="Credit the recording owner", platform_disclosure_required=True)
    preview = service.preview("clip", rights)
    with pytest.raises(ValueError, match="changed"):
        service.approve("clip", rights, "0" * 64, "operator")
    def fail_record(*args, **kwargs):
        raise ValueError("injected approval storage failure")
    with monkeypatch.context() as patch:
        patch.setattr(ApprovalRepository, "record", fail_record)
        with pytest.raises(ValueError, match="storage failure"):
            service.approve("clip", rights, preview["reviewed_identity"], "operator")
    with db.session_factory() as session:
        assert reviewed_youtube_disclosure(session, asset, reviews)["reviewed_identity"] == reviewed_clip[-1]
    result = service.approve("clip", rights, preview["reviewed_identity"], "operator")
    assert service.approve("clip", rights, preview["reviewed_identity"], "operator") == result
    with db.session_factory() as session:
        checked = reviewed_youtube_disclosure(session, asset, reviews)
        assert checked["contains_synthetic_media"] is True
        assert checked["reviewed_identity"] == preview["reviewed_identity"]


def test_signed_in_clip_review_api_uses_session_actor(reviewed_clip):
    from fastapi.testclient import TestClient
    from tubeforge.api.app import create_app
    from tubeforge.core.config import Settings, AppConfig, AuthConfig
    from tubeforge.db.models import ApprovalRecord
    from sqlalchemy import select
    db, _, reviews, _, _ = reviewed_clip
    settings = Settings(app=AppConfig(name="Review test", environment="test"),
                        database=DatabaseConfig(url=str(db.engine.url)), auth=AuthConfig(enabled=True))
    settings.pipeline.voice.artifact_root = reviews.exports.artifact_root
    app = create_app(settings)
    rights = {"basis": "licensed", "evidence": "Written source permission", "attribution": "",
              "platform_disclosure_required": True}
    with TestClient(app) as client:
        assert client.post("/api/clip-jobs/clip/review/preview", json={"rights": rights}).status_code in {401, 403}
        app.state.runtime.auth.create_admin("operator", "correct-horse-battery-staple")
        assert client.post("/login", json={"username": "operator", "password": "correct-horse-battery-staple"}).status_code == 200
        client.headers["x-csrf-token"] = client.cookies["tubeforge_csrf"]
        preview = client.post("/api/clip-jobs/clip/review/preview", json={"rights": rights})
        assert preview.status_code == 200, preview.text
        identity = preview.json()["reviewed_identity"]
        approved = client.post("/api/clip-jobs/clip/review/approve", json={"rights": rights, "reviewed_identity": identity})
        assert approved.status_code == 200, approved.text
        assert client.get("/clips").status_code == 200
        with db.session_factory() as session:
            row = session.scalar(select(ApprovalRecord).where(ApprovalRecord.reviewed_identity == identity))
            login = app.state.runtime.auth.session(client.cookies["tubeforge_session"])
            assert row.actor == login.user_id


@pytest.mark.skipif(os.environ.get("TUBEFORGE_CLIP_REVIEW_BROWSER") != "1", reason="opt-in Chromium smoke")
def test_clip_review_browser_preserves_open_form(reviewed_clip, tmp_path):
    import socket
    import threading
    import time
    import subprocess
    import uvicorn
    from playwright.sync_api import sync_playwright
    from tubeforge.api.app import create_app
    from tubeforge.core.config import Settings, AppConfig, AuthConfig

    db, _, reviews, folder, _ = reviewed_clip
    video = folder / "final.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                    "color=c=navy:s=64x112:r=10:d=1", "-c:v", "libx264", "-threads", "1", str(video)], check=True)
    digest = hashlib.sha256(video.read_bytes()).hexdigest()
    repo = ArtifactRepository(db.session_factory)
    repo.save(Artifact("clip", JobState.FINAL_RENDERING, "final", str(video), digest, {}))
    qa = folder / "quality_report.json"
    qa.write_text(json.dumps({"profile": "source-clip-v1", "passed": True, "final_checksum_sha256": digest}))
    repo.save(Artifact("clip", JobState.FINAL_READY, "quality_report", str(qa),
                       hashlib.sha256(qa.read_bytes()).hexdigest(), {}))
    thumbnail = folder / "publishing" / "thumbnail.jpg"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-frames:v", "1",
                    "-threads", "1", str(thumbnail)], check=True)
    (thumbnail.parent / "thumbnail.json").write_text(json.dumps({
        "file": thumbnail.name, "sha256": hashlib.sha256(thumbnail.read_bytes()).hexdigest()}))
    # A finished clip can reach Clips review before anyone opens Publishing.
    (thumbnail.parent / "thumbnail.json").unlink()
    metadata = folder / "metadata.json"
    metadata.write_text(json.dumps({"title": "Clip", "description": "Source clip", "tags": []}))
    repo.save(Artifact("clip", JobState.PUBLICATION_PREPARING, "metadata", str(metadata),
                       hashlib.sha256(metadata.read_bytes()).hexdigest(), {}))
    settings = Settings(app=AppConfig(name="Browser", environment="test"),
                        database=DatabaseConfig(url=str(db.engine.url)), auth=AuthConfig(enabled=True))
    settings.pipeline.voice.artifact_root = reviews.exports.artifact_root
    app = create_app(settings)
    app.state.runtime.auth.create_admin("reviewer", "test-only-review-password")
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not server.started and time.monotonic() < deadline:
        time.sleep(.05)
    assert server.started
    evidence = Path("artifacts/review/clip-rights-browser")
    evidence.mkdir(parents=True, exist_ok=True)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path="/usr/bin/chromium", headless=True,
                                         args=["--no-sandbox", "--disable-dev-shm-usage"])
            for width in [1440, 768, 390]:
                context = browser.new_context(viewport={"width": width, "height": 1000})
                base = "http://127.0.0.1:" + str(listener.getsockname()[1])
                assert context.request.post(base + "/login", data={
                    "username": "reviewer", "password": "test-only-review-password"}).ok
                page = context.new_page()
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(base + "/clips")
                details = page.locator(".clip-review")
                details.locator("summary").click()
                page.wait_for_function("document.querySelector('.clip-review img').naturalWidth > 0")
                details.get_by_label("Rights to the source").select_option("owned")
                details.get_by_label("Ownership or permission evidence").fill("My original recording")
                details.get_by_label("Does this clip", exact=False).select_option("no")
                page.wait_for_timeout(5500)
                assert details.get_by_label("Ownership or permission evidence").input_value() == "My original recording"
                details.get_by_role("button", name="Check review evidence").click()
                page.get_by_text("Evidence is current.", exact=False).wait_for()
                details.get_by_role("button", name="Approve this video", exact=False).click()
                page.get_by_text("Approval saved for this exact", exact=False).wait_for()
                assert not page.evaluate("document.documentElement.scrollWidth > innerWidth")
                assert not errors, errors
                page.screenshot(path=str(evidence / (str(width) + ".png")), full_page=True)
                context.close()
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def test_legacy_clip_publish_rechecks_rights_before_provider_calls(reviewed_clip, monkeypatch):
    from tubeforge.pipeline.orchestrator import PipelineOrchestrator
    from tubeforge.core.config import YouTubePublishingConfig
    from tubeforge.core.errors import ProviderValidationError
    db, _, reviews, folder, _ = reviewed_clip
    pipeline = object.__new__(PipelineOrchestrator)
    pipeline.artifact_root = reviews.exports.artifact_root
    pipeline.artifacts = ArtifactRepository(db.session_factory)
    pipeline.youtube_config = YouTubePublishingConfig(
        enabled=True, dry_run=False, client_secret_path=folder / "unused-client",
        token_storage_path=folder / "unused-token", expected_channel_id="expected",
    )
    pipeline.publisher = object()  # Any attempt to reach the provider would fail differently.
    final_hash = hashlib.sha256((folder / "final.mp4").read_bytes()).hexdigest()
    monkeypatch.setattr(pipeline, "_ensure_ownership", lambda **kwargs: None)
    monkeypatch.setattr(pipeline, "_required_json", lambda *args: {
        "final_video": {"checksum_sha256": final_hash}, "thumbnail": {"checksum_sha256": "wrong"},
    })
    job = SimpleNamespace(id="clip", request=SimpleNamespace(production_mode="source_clip"))
    with pytest.raises(ProviderValidationError, match="thumbnail differs"):
        pipeline._publish_checkpoint(job, None)
    (folder / "clip_disclosure_record.json").write_text("{}")
    with pytest.raises(ProviderValidationError, match="review evidence changed"):
        pipeline._publish_checkpoint(job, None)


@pytest.mark.parametrize("synthetic", [True, False])
def test_legacy_publish_uses_reviewed_pair_and_disclosure(reviewed_clip, monkeypatch, synthetic):
    from tubeforge.pipeline.orchestrator import PipelineOrchestrator
    from tubeforge.pipeline.clip_review import ClipRights, ClipReviewService
    from tubeforge.core.config import YouTubePublishingConfig
    from tubeforge.providers.fake import FakeYouTubePublisher
    from tubeforge.db.repositories import PublicationRepository
    db, asset, reviews, folder, _ = reviewed_clip
    service = ClipReviewService(db.session_factory, reviews.exports.artifact_root)
    rights = ClipRights(basis="owned", evidence="My recording", attribution="",
                       platform_disclosure_required=synthetic)
    preview = service.preview("clip", rights)
    service.approve("clip", rights, preview["reviewed_identity"], "operator")
    pipeline = object.__new__(PipelineOrchestrator)
    pipeline.artifact_root = reviews.exports.artifact_root
    pipeline.artifacts = ArtifactRepository(db.session_factory)
    pipeline.youtube_config = YouTubePublishingConfig(
        enabled=True, dry_run=False, client_secret_path=folder / "unused-client",
        token_storage_path=folder / "unused-token", expected_channel_id="fake-channel",
    )
    pipeline.publisher = FakeYouTubePublisher()
    pipeline.approvals = SimpleNamespace(approved=lambda *args, **kwargs: SimpleNamespace(id="publish"))
    pipeline.publications = PublicationRepository(db.session_factory)
    captured = []
    original = pipeline.publisher.create_or_resume_video

    def capture(request, **kwargs):
        captured.append(request)
        return original(request, **kwargs)

    monkeypatch.setattr(pipeline.publisher, "create_or_resume_video", capture)
    monkeypatch.setattr(pipeline, "_ensure_ownership", lambda **kwargs: None)
    monkeypatch.setattr(pipeline, "_transition", lambda *args, **kwargs: None)
    package = {
        "publication_identity": "approved-package",
        "provenance": {"clip_review_record_sha256": pipeline.artifacts.get(
            "clip", JobState.FINAL_RENDERING, "clip_disclosure_record").checksum_sha256},
        "final_video": {"checksum_sha256": asset.sha256, "path": str(folder / "final.mp4")},
        "thumbnail": {"checksum_sha256": preview["evidence"]["thumbnail_checksum"],
                      "path": str(folder / "publishing" / "thumbnail.jpg")},
        "metadata": {"title": "Clip", "description": "Reviewed", "tags": []},
    }
    monkeypatch.setattr(pipeline, "_required_json", lambda *args: package)
    job = SimpleNamespace(id="clip", state=JobState.PUBLICATION_READY,
                          request=SimpleNamespace(production_mode="source_clip"))
    pipeline._publish_checkpoint(job, None)
    assert len(captured) == 1
    assert captured[0].contains_synthetic_media is synthetic
    assert pipeline.publisher.thumbnail_calls == 1


@pytest.mark.parametrize("change_thumbnail", [False, True])
def test_account_draft_and_submit_use_real_clip_review_gate(reviewed_clip, change_thumbnail):
    from datetime import UTC, datetime
    from tubeforge.db.models import PublishingAssetRecord, SocialAccountRecord
    from tubeforge.pipeline.manual_publish import ManualPublishService
    db, asset, reviews, folder, _ = reviewed_clip
    now = datetime.now(UTC)
    with db.session_factory.begin() as session:
        session.add(PublishingAssetRecord(
            id="asset", sha256=asset.sha256, staged_path=str(folder / "final.mp4"),
            source_job_id="clip", size_bytes=14, duration_seconds=30, width=1080,
            height=1920, state="ready", created_at=now,
        ))
        session.add(SocialAccountRecord(
            id="yt", platform="youtube", display_name="Test", external_account_id="channel",
            auth_type="oauth", credential_ciphertext="test-only", scopes_json="[]",
            token_expires_at=None, status="connected", capabilities_json='["upload_video"]',
            is_default=False, disabled=False, last_validated_at=now, created_at=now, updated_at=now,
        ))
    service = ManualPublishService(db.session_factory, review_repository=reviews)
    metadata = {"title": "Reviewed clip", "caption": "Source", "visibility": "private",
                "thumbnail_sha256": hashlib.sha256((folder / "publishing" / "thumbnail.jpg").read_bytes()).hexdigest()}
    with pytest.raises(ValueError, match="thumbnail"):
        service.create_draft("asset", {"yt": {**metadata, "thumbnail_sha256": "0" * 64}})
    post = service.create_draft("asset", {"yt": metadata})
    identity = service.review_identity(post.id)
    if change_thumbnail:
        (folder / "publishing" / "thumbnail.jpg").write_bytes(b"changed after drafting")
        with pytest.raises(ValueError, match="thumbnail"):
            service.submit(post.id, reviewed_identity=identity, actor="operator", supported_platforms={"youtube"})
    else:
        result = service.submit(post.id, reviewed_identity=identity, actor="operator", supported_platforms={"youtube"})
        assert result.state == "queued"
