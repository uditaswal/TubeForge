"""Creator presets: ownership, versions, resolution, freezing, atomic creation and posting copy."""
from __future__ import annotations

import hashlib
import json
import subprocess
import threading
from uuid import uuid4
from argparse import Namespace
from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select

from tubeforge.api.app import create_app
from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings
from tubeforge.db.clip_presets import ClipJobPresetRecord
from tubeforge.db.models import DestinationDeliveryRecord, PipelineJobRecord, PublishingAssetRecord, PublishJobRecord
from tubeforge.db.repositories import Artifact
from tubeforge.domain.states import JobState
from tubeforge.pipeline.clip_presets import PresetError, PresetService, render_template, validate_copy

URL = "https://www.youtube.com/watch?v=abcdefghijk"
PASSWORD = "a-long-test-password"


def _config(path: Path):
    root = Path(__file__).resolve().parents[1]
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "migrations"))
    config.cmd_opts = Namespace(x=[f"database_url=sqlite:///{path}"])
    return config


def _app(tmp_path: Path):
    database = tmp_path / "presets.db"
    command.upgrade(_config(database), "head")
    settings = Settings(app=AppConfig(name="TubeForge test", environment="test"), database=DatabaseConfig(url=f"sqlite:///{database}"), auth=AuthConfig(enabled=True))
    settings.pipeline.source_clips.enabled = True
    settings.pipeline.voice.artifact_root = tmp_path / "artifacts"
    settings.pipeline.claude.enabled = True
    settings.pipeline.claude.socket_path = tmp_path / "claude.sock"
    return create_app(settings)


def _login(app, name="operator") -> TestClient:
    client = TestClient(app)
    app.state.runtime.auth.create_admin(name, PASSWORD)
    assert client.post("/login", json={"username": name, "password": PASSWORD}).status_code == 200
    client.headers["x-csrf-token"] = client.cookies["tubeforge_csrf"]
    return client


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    """One application (migrations and startup are slow); every test signs in as its own user, so presets never collide."""
    from tubeforge.core import runtime_settings
    tmp_path = tmp_path_factory.mktemp("presets")
    patch = pytest.MonkeyPatch()
    patch.setattr(runtime_settings, "_shared", runtime_settings.RuntimeSettings(tmp_path / "runtime-settings.json"))  # never touch the real settings file
    application = _app(tmp_path)
    application.state.test_root = tmp_path
    yield application
    patch.undo()


_users = iter(range(10_000))


@pytest.fixture
def client(app):
    return _login(app, f"user{next(_users)}")


def _job_count(client) -> int:
    return len(client.get("/api/clip-jobs").json()["jobs"])


def _make(client, **body):
    response = client.post("/api/clip-presets", json={"name": "Podcast", "defaults": {"clip_count": 5, "max_duration_seconds": 45, "captions_enabled": False, "guidance": "stories"}, **body})
    assert response.status_code == 201, response.text
    return response.json()


def _job(client, preset=None, **fields):
    body = {"source_url": URL, **fields}
    if preset:
        body.update(preset_id=preset["id"], preset_version=preset["version"])
    response = client.post("/api/clip-jobs", json=body)
    return response


# ---- Stage 1: persistence, ownership, versions -------------------------------------------------------------------------

def test_requires_sign_in_and_csrf(app):
    anonymous = TestClient(app)
    assert anonymous.get("/api/clip-presets").status_code in {401, 403}
    signed_in = _login(app)
    forged = TestClient(app)
    forged.cookies.update(signed_in.cookies)
    assert forged.post("/api/clip-presets", json={"name": "x"}).status_code == 403  # no CSRF header


def test_crud_duplicate_and_archive(client):
    preset = _make(client)
    assert preset["version"] == 1 and preset["defaults"]["captions_enabled"] is False
    listed = client.get("/api/clip-presets").json()["presets"]
    assert [item["id"] for item in listed] == [preset["id"]]
    duplicate = client.post(f"/api/clip-presets/{preset['id']}/duplicate").json()
    assert duplicate["id"] != preset["id"] and duplicate["name"] == "Podcast copy" and duplicate["defaults"] == preset["defaults"]
    edited = client.patch(f"/api/clip-presets/{preset['id']}", json={"expected_version": 1, "name": "Podcasts", "defaults": {"clip_count": 2}}).json()
    assert edited["version"] == 2 and edited["defaults"] == {"clip_count": 2}
    archived = client.post(f"/api/clip-presets/{preset['id']}/archive", json={"expected_version": 2}).json()
    assert archived["archived"] is True and archived["version"] == 3
    assert [item["id"] for item in client.get("/api/clip-presets").json()["presets"]] == [duplicate["id"]]
    assert len(client.get("/api/clip-presets?include_archived=true").json()["presets"]) == 2
    assert client.patch(f"/api/clip-presets/{preset['id']}", json={"expected_version": 3, "name": "again"}).status_code == 409


def test_other_owner_cannot_see_edit_archive_or_apply(app, client):
    preset = _make(client)
    other = _login(app, f"other{next(_users)}")
    assert other.get(f"/api/clip-presets/{preset['id']}").status_code == 404
    assert other.patch(f"/api/clip-presets/{preset['id']}", json={"expected_version": 1, "name": "mine"}).status_code == 404
    assert other.post(f"/api/clip-presets/{preset['id']}/archive", json={"expected_version": 1}).status_code == 404
    assert other.post(f"/api/clip-presets/{preset['id']}/duplicate").status_code == 404
    assert other.get("/api/clip-presets").json()["presets"] == []
    assert _job(other, preset).status_code == 404


def test_concurrent_edits_one_wins_the_other_gets_a_clear_conflict(client):
    preset = _make(client)
    results = []

    def edit(name):
        results.append(client.patch(f"/api/clip-presets/{preset['id']}", json={"expected_version": 1, "name": name}))
    threads = [threading.Thread(target=edit, args=(name,)) for name in ("A", "B")]
    [thread.start() for thread in threads]
    [thread.join() for thread in threads]
    assert sorted(response.status_code for response in results) == [200, 409]
    loser = next(response for response in results if response.status_code == 409)
    assert "changed since you opened it" in loser.json()["detail"]
    assert client.get(f"/api/clip-presets/{preset['id']}").json()["version"] == 2


@pytest.mark.parametrize("defaults,fragment", [
    ({"clip_count": 0}, "Clip count"), ({"clip_count": True}, "Clip count"), ({"max_duration_seconds": 5}, "Longest clip"),
    ({"captions_enabled": "yes"}, "Captions"), ({"source_url": URL}, "Not a supported preset choice"), ({"rights_approved": True}, "Not a supported"),
    ({"guidance": "x" * 1001}, "Guidance"),
])
def test_validation_refuses_instead_of_ignoring(client, defaults, fragment):
    response = client.post("/api/clip-presets", json={"name": "bad", "defaults": defaults})
    assert response.status_code == 422 and fragment in response.json()["detail"]


def test_duration_above_the_settings_cap_is_refused_at_save_and_apply(app, client):
    from tubeforge.core import runtime_settings
    preset = _make(client)  # 45 s is fine under the default cap
    runtime_settings.shared().update("clips.max_clip_seconds", 30, "test", app.state.settings)
    try:
        _cap_checks(client, preset)
    finally:
        runtime_settings.shared().reset("clips.max_clip_seconds", "test", app.state.settings)


def _cap_checks(client, preset):
    refused = client.post("/api/clip-presets", json={"name": "long", "defaults": {"max_duration_seconds": 600}})
    assert refused.status_code == 422 and "Settings caps clips at 30" in refused.json()["detail"]
    applied = _job(client, preset)  # the saved 45 s now exceeds the cap: refused, not silently clamped
    assert applied.status_code == 422 and "Settings caps clips at 30" in applied.json()["detail"]
    assert _job(client, preset, max_duration_seconds=20).status_code == 201  # an explicit in-range run value is accepted


def test_duplicate_active_name_refused_but_archived_name_is_free(client):
    preset = _make(client)
    assert client.post("/api/clip-presets", json={"name": "podcast"}).status_code == 409
    client.post(f"/api/clip-presets/{preset['id']}/archive", json={"expected_version": 1})
    assert client.post("/api/clip-presets", json={"name": "podcast"}).status_code == 201


# ---- Stage 2: resolution and freezing ------------------------------------------------------------------------------------

def test_explicit_false_zero_and_empty_override_the_preset(client):
    preset = _make(client)
    plain = _job(client, preset).json()
    snapshot = plain["preset"]
    assert snapshot["inputs"] == {"clip_count": 5, "max_duration_seconds": 45, "captions_enabled": False, "guidance": "stories"}
    assert set(snapshot["provenance"].values()) == {"preset"}
    on = _job(client, preset, captions_enabled=True, guidance="").json()["preset"]
    assert on["inputs"]["captions_enabled"] is True and on["provenance"]["captions_enabled"] == "run"
    assert on["inputs"]["guidance"] is None and on["provenance"]["guidance"] == "run"
    assert on["inputs"]["clip_count"] == 5 and on["provenance"]["clip_count"] == "preset"
    none = _job(client).json()["preset"]
    assert none["preset"] is None and none["inputs"] == {"clip_count": 3, "max_duration_seconds": 60, "captions_enabled": True, "guidance": None}


def test_preset_that_sets_captions_off_is_not_overridden_by_omission(client):
    preset = _make(client)
    job = _job(client, preset).json()
    request = client.app.state.runtime.jobs.get(job["id"]).request
    assert request.captions_enabled is False and request.clip_count == 5 and request.notes == ("stories",)


def test_two_jobs_survive_preset_edit_archive_and_reopen(app, client):
    preset = _make(client)
    first = _job(client, preset).json()
    second = _job(client, preset, clip_count=1).json()
    before = {item["id"]: client.get(f"/api/clip-jobs/{item['id']}/preset").json() for item in (first, second)}
    client.patch(f"/api/clip-presets/{preset['id']}", json={"expected_version": 1, "name": "Renamed", "defaults": {"clip_count": 9}})
    client.post(f"/api/clip-presets/{preset['id']}/archive", json={"expected_version": 2})
    engine = create_engine(f"sqlite:///{app.state.test_root / 'presets.db'}")  # reopen the database as a fresh process would
    from sqlalchemy.orm import Session
    with Session(engine) as session:
        rows = {row.job_id: json.loads(row.snapshot_json) for row in session.scalars(select(ClipJobPresetRecord))}
        requests = {row.id: json.loads(row.request_json) for row in session.scalars(select(PipelineJobRecord))}
    for job_id, snapshot in before.items():
        assert rows[job_id] == snapshot
    assert before[first["id"]]["inputs"]["clip_count"] == 5 and before[first["id"]]["preset"]["name"] == "Podcast"
    assert requests[first["id"]]["clip_count"] == 5 and requests[second["id"]]["clip_count"] == 1
    assert _job(client, preset).status_code == 409  # archived presets cannot start new work


def test_stale_version_is_refused_not_silently_applied(client):
    preset = _make(client)
    before = _job_count(client)
    client.patch(f"/api/clip-presets/{preset['id']}", json={"expected_version": 1, "name": "Newer"})
    response = _job(client, preset)
    assert response.status_code == 409 and "changed to version 2" in response.json()["detail"]
    assert _job_count(client) == before


def test_limits_stay_authoritative_and_errors_are_shown(client):
    before = _job_count(client)
    assert _job(client, max_duration_seconds=5).status_code == 422
    assert _job(client, clip_count=99).status_code == 422
    assert _job_count(client) == before


def test_job_creation_failure_leaves_no_job_and_no_snapshot(app, client, monkeypatch):
    preset = _make(client)
    service = PresetService(app.state.runtime.database.session_factory)
    failed_id = uuid4().hex
    from tubeforge.db.clip_presets import ClipPresetRecord
    with app.state.runtime.database.session_factory() as session:
        owner = session.get(ClipPresetRecord, preset["id"]).owner_user_id

    def explode(*args, **kwargs):
        raise RuntimeError("disk full")
    monkeypatch.setattr(service, "_record_application", explode)
    with pytest.raises(RuntimeError):
        service.create_job(owner, app.state.runtime.jobs, failed_id, preset["id"], 1, {}, lambda inputs: __import__("tubeforge.api.app", fromlist=["x"])._source_clip_request(
            __import__("tubeforge.api.app", fromlist=["x"]).SourceClipRequest(source_url=URL, **inputs)))
    with app.state.runtime.database.session_factory() as session:
        assert session.get(PipelineJobRecord, failed_id) is None
        assert session.get(ClipJobPresetRecord, failed_id) is None


# ---- Stage 3: posting copy ---------------------------------------------------------------------------------------------------

def test_template_renderer_is_limited_to_the_allowlist():
    assert render_template("{clip_title} — {clip_duration}s", {"clip_title": "Hi", "clip_duration": "42"}, 100) == "Hi — 42s"
    for text in ("{__class__}", "{clip_title.__class__}", "{0}", "{{clip_title}}", "{clip_title"):
        with pytest.raises(PresetError):
            validate_copy({"title": text}, templates=True)


def test_copy_preview_endpoint_and_bad_variable(client):
    good = client.post("/api/clip-presets/copy-preview", json={"copy": {"title": "{clip_title} #shorts", "tags": ["a", "#b", "a"]}}).json()
    assert good["title"] == "The moment the argument lands #shorts" and good["tags"] == ["a", "b"]
    bad = client.post("/api/clip-presets/copy-preview", json={"copy": {"title": "{secret}"}})
    assert bad.status_code == 422 and "not available" in bad.json()["detail"]


def _ready_clip(app, client, preset=None, title="Hook one"):
    """A finished, approved-for-publishing clip child job with a real 1-second video, as the Clips approve flow leaves it."""
    runtime = app.state.runtime
    parent = _job(client, preset).json()["id"]
    child_request = runtime.jobs.get(parent).request.model_copy(update={"clip_of": f"{parent}:clip_001:{'a' * 64}", "clip_count": 1, "topic": title})
    child = runtime.jobs.create(uuid4().hex, child_request)
    folder = Path(app.state.settings.pipeline.voice.artifact_root) / child.id
    folder.mkdir(parents=True)
    video = folder / "final.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=144x256:d=1:r=10", "-pix_fmt", "yuv420p", str(video)], check=True)
    metadata = folder / "metadata.json"
    metadata.write_text(json.dumps({"title": title, "description": "Generated description", "tags": ["gen"]}))
    for stage, name, path in ((JobState.FINAL_RENDERING, "final", video), (JobState.PUBLICATION_PREPARING, "metadata", metadata)):
        runtime.artifacts.save(Artifact(child.id, stage, name, str(path), hashlib.sha256(path.read_bytes()).hexdigest(), {}))
    runtime.jobs.update_state(child.id, JobState.FINAL_READY)
    return child.id, parent, video


def test_post_copy_chain_generated_then_preset_then_override_without_touching_media(app, client, monkeypatch):
    preset = _make(client, copy={"title": "{clip_title} | Podcast", "tags": ["podcast", "clips"]})
    child, parent, video = _ready_clip(app, client, preset)
    state = client.get(f"/api/clip-jobs/{child}/post-copy").json()
    assert state["title"] == "Hook one | Podcast" and state["sources"] == {"title": "preset", "description": "generated", "tags": "preset"}
    assert state["tags"] == ["podcast", "clips"] and state["description"] == "Generated description"
    thumb = video.parent / "publishing" / "thumbnail-test.jpg"
    thumb.parent.mkdir(exist_ok=True)
    thumb.write_bytes(b"\xff\xd8thumbnail-bytes")
    before = {"video": hashlib.sha256(video.read_bytes()).hexdigest(), "thumb": hashlib.sha256(thumb.read_bytes()).hexdigest()}
    events_before = len(app.state.runtime.events.list_for_job(child))
    ffmpeg_calls = []
    real = subprocess.run
    monkeypatch.setattr(subprocess, "run", lambda argv, *a, **k: (ffmpeg_calls.append(argv[0]) if "ffmpeg" in str(argv[0]) and "ffprobe" not in str(argv[0]) else None, real(argv, *a, **k))[1])
    edited = client.put(f"/api/clip-jobs/{child}/post-copy", json={"expected_version": 0, "title": "My own title", "tags": ["x"]})
    assert edited.status_code == 200, edited.text
    body = edited.json()
    assert body["title"] == "My own title" and body["sources"]["title"] == "override" and body["sources"]["description"] == "generated" and body["override_version"] == 1
    assert ffmpeg_calls == [] and before == {"video": hashlib.sha256(video.read_bytes()).hexdigest(), "thumb": hashlib.sha256(thumb.read_bytes()).hexdigest()}
    assert [event.event_type for event in app.state.runtime.events.list_for_job(child)][events_before:] == ["clip_post_copy_edited"]
    # the frozen preset template is unaffected by later preset edits
    client.patch(f"/api/clip-presets/{preset['id']}", json={"expected_version": 1, "copy": {"title": "changed"}})
    assert client.put(f"/api/clip-jobs/{child}/post-copy", json={"expected_version": 1, "fields": ["title"]}).json()["title"] == "Hook one | Podcast"
    # stale expected_version
    assert client.put(f"/api/clip-jobs/{child}/post-copy", json={"expected_version": 1, "title": "late"}).status_code == 409


def test_publishing_suggestion_uses_the_effective_copy_and_never_a_model(app, client):
    preset = _make(client, copy={"title": "{clip_title} | Podcast"})
    child, _, _ = _ready_clip(app, client, preset)
    suggestion = client.get(f"/api/publishing/jobs/{child}/suggestion")
    assert suggestion.status_code == 200, suggestion.text
    body = suggestion.json()
    assert body["title"] == "Hook one | Podcast" and body["copy_sources"]["title"] == "preset" and body["title_options"][0] == body["title"] and "Hook one" in body["title_options"]
    client.put(f"/api/clip-jobs/{child}/post-copy", json={"expected_version": 0, "title": "Edited"})
    again = client.get(f"/api/publishing/jobs/{child}/suggestion").json()
    assert again["title"] == "Edited" and again["copy_identity"] != body["copy_identity"] and again["override_version"] == 1
    assert again["thumbnail"]["url"] == body["thumbnail"]["url"]  # same composed thumbnail; the wording change did not re-render it


def test_prepared_draft_snapshot_is_never_edited_but_reports_stale(app, client):
    child, _, video = _ready_clip(app, client)
    asset_id, post_id, delivery_id = uuid4().hex, uuid4().hex, uuid4().hex
    now = datetime.now(UTC)
    snapshot = {"title": "Hook one", "caption": "Generated description", "tags": ["gen"], "thumbnail_sha256": "t" * 64}
    with app.state.runtime.database.session_factory.begin() as session:
        session.add(PublishingAssetRecord(id=asset_id, sha256=uuid4().hex * 2, staged_path=str(video), source_job_id=child, size_bytes=1, duration_seconds=1.0, width=144, height=256, state="reserved", created_at=now))
        session.add(PublishJobRecord(id=post_id, asset_id=asset_id, source="manual", edition=0, state="draft", metadata_json="{}", created_at=now, updated_at=now))
        session.add(DestinationDeliveryRecord(id=delivery_id, publish_job_id=post_id, asset_id=asset_id, account_id="acct", platform="youtube", external_account_id="ext", edition=0, state="draft",
                                              required=True, metadata_json=json.dumps(snapshot, sort_keys=True), attempt_count=0, created_at=now, updated_at=now))
    fresh = client.get(f"/api/clip-jobs/{child}/post-copy").json()
    assert fresh["drafts"][0]["matches_current_copy"] is True
    client.put(f"/api/clip-jobs/{child}/post-copy", json={"expected_version": 0, "title": "New title"})
    stale = client.get(f"/api/clip-jobs/{child}/post-copy").json()
    assert stale["drafts"][0]["matches_current_copy"] is False
    with app.state.runtime.database.session_factory() as session:
        assert json.loads(session.get(DestinationDeliveryRecord, delivery_id).metadata_json) == snapshot


def test_override_is_refused_for_other_owners_clip(app, client):
    child, _, _ = _ready_clip(app, client)
    client.put(f"/api/clip-jobs/{child}/post-copy", json={"expected_version": 0, "title": "Mine"})
    other = _login(app, f"other{next(_users)}")
    assert other.put(f"/api/clip-jobs/{child}/post-copy", json={"expected_version": 1, "title": "Theirs"}).status_code == 404


# ---- pages and migration -----------------------------------------------------------------------------------------------------

def test_pages_render_and_picker_is_on_the_clips_form(client):
    page = client.get("/clips").text
    assert 'id="presetSelect"' in page and "presetPicker.attach" in page and "/clip-presets" in page
    manager = client.get("/clip-presets").text
    assert "Clip presets" in manager and 'id="presetForm"' in manager and "{clip_title}" in manager


def test_migration_0040_upgrades_and_downgrades(tmp_path):
    database = tmp_path / "m.db"
    config = _config(database)
    command.upgrade(config, "20261124_0039")
    command.upgrade(config, "20261125_0040")
    tables = set(inspect(create_engine(f"sqlite:///{database}")).get_table_names())
    assert {"clip_presets", "clip_job_presets", "clip_post_copy"} <= tables
    command.downgrade(config, "20261124_0039")
    tables = set(inspect(create_engine(f"sqlite:///{database}")).get_table_names())
    assert not ({"clip_presets", "clip_job_presets", "clip_post_copy"} & tables)
    command.upgrade(config, "head")


def test_editor_defaults_are_frozen_separately_from_run_request(app, client):
    choices = {'caption_template': 'minimal', 'caption_language': 'romanized',
               'caption_source_language': 'hi', 'framing': 'gameplay'}
    response = client.post('/api/clip-presets', json={'name': 'Hindi gaming', 'defaults': choices})
    assert response.status_code == 201, response.text
    preset = response.json()
    first = _job(client, preset).json()
    frozen = first['preset']
    assert frozen['editor_defaults'] == choices
    assert not (set(choices) & set(frozen['inputs']))
    second = _job(client, preset, captions_enabled=False).json()['preset']
    assert second['inputs']['captions_enabled'] is False
    assert second['editor_defaults']['caption_language'] == 'original'
    assert 'caption_source_language' not in second['editor_defaults']
    assert client.patch('/api/clip-presets/' + preset['id'], json={
        'expected_version': 1, 'defaults': {'caption_template': 'neon'}}).status_code == 200
    assert client.post('/api/clip-presets/' + preset['id'] + '/archive', json={'expected_version': 2}).status_code == 200
    reopened = PresetService(app.state.runtime.database.session_factory).snapshot(first['id'])
    assert reopened == frozen


@pytest.mark.parametrize('defaults', [
    {'caption_template': 'made-up'}, {'caption_language': 'romanized'},
    {'caption_language': 'original', 'caption_source_language': 'hi'},
    {'caption_language': 'romanized', 'caption_source_language': 'en'},
    {'caption_language': 'english', 'caption_source_language': 'ar', 'captions_enabled': False},
    {'framing': 'made-up'},
])
def test_inconsistent_editor_defaults_are_refused(client, defaults):
    assert client.post('/api/clip-presets', json={'name': 'Bad editor', 'defaults': defaults}).status_code == 422
