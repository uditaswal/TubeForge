"""Live clipping through the signed-in API: auth, ownership, start/stop, idempotent captures, panel and settings."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tubeforge.api.app import create_app
from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings
from tubeforge.db.models import Base


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("live-api")
    patch = pytest.MonkeyPatch()
    patch.setenv("TUBEFORGE_LIVE_ROOT", str(tmp / "live"))
    patch.setenv("TUBEFORGE_CLIP_UPLOAD_ROOT", str(tmp / "uploads"))
    patch.delenv("TUBEFORGE_LIVE_FIXTURES", raising=False)
    settings = Settings(app=AppConfig(name="TubeForge test", environment="test"), database=DatabaseConfig(url=f"sqlite:///{tmp / 'api.db'}"), auth=AuthConfig(enabled=True))
    settings.pipeline.voice.artifact_root = tmp / "artifacts"
    settings.pipeline.source_clips.enabled = True
    app = create_app(settings)
    Base.metadata.create_all(app.state.database.engine)
    app.state.runtime.auth.create_admin("alice", "correct-horse-battery-staple")
    app.state.runtime.auth.create_admin("bob", "correct-horse-battery-staple-2")
    with TestClient(app) as alice, TestClient(app) as bob, TestClient(app) as anonymous:
        for client, name, password in ((alice, "alice", "correct-horse-battery-staple"), (bob, "bob", "correct-horse-battery-staple-2")):
            assert client.post("/login", json={"username": name, "password": password}).status_code == 200
        yield app, alice, bob, anonymous
    patch.undo()


def hdr(client):
    return {"x-csrf-token": client.cookies.get("tubeforge_csrf")}


def test_start_stop_dedupe_ownership_and_validation(world):
    app, alice, bob, anonymous = world
    url = {"source": "https://live.example.com/stream/master.m3u8", "title": "Friday stream"}
    assert anonymous.post("/api/live/recordings", json=url, headers={"x-csrf-token": "x"}).status_code in (401, 403)
    assert alice.post("/api/live/recordings", json=url).status_code == 403                       # no CSRF header
    assert alice.post("/api/live/recordings", json={"source": "fixture:main"}, headers=hdr(alice)).status_code == 422   # fixtures are off on a normal stack
    assert alice.post("/api/live/recordings", json={"source": "http://127.0.0.1/stream.m3u8"}, headers=hdr(alice)).status_code == 422
    started = alice.post("/api/live/recordings", json=url, headers=hdr(alice))
    assert started.status_code == 201, started.text
    body = started.json()
    assert body["state"] == "requested" and body["title"] == "Friday stream" and body["recorder_online"] is False and body["deduplicated"] is False
    again = alice.post("/api/live/recordings", json=url, headers=hdr(alice)).json()
    assert again["id"] == body["id"] and again["deduplicated"] is True                           # a repeated start is the same recording
    # one recording at the default limit
    assert alice.post("/api/live/recordings", json={"source": "https://live.example.com/other.m3u8"}, headers=hdr(alice)).status_code == 409
    # another user sees and changes nothing
    assert bob.get("/api/live/status").json()["recordings"] == []
    assert bob.post(f"/api/live/recordings/{body['id']}/stop", headers=hdr(bob)).status_code == 404
    assert bob.post(f"/api/live/recordings/{body['id']}/captures", json={"seconds": 10, "request_id": "abcdefgh1234"}, headers=hdr(bob)).status_code == 404
    status = alice.get("/api/live/status").json()
    assert status["recorder_online"] is False and [r["id"] for r in status["recordings"]] == [body["id"]]
    # nothing is recorded yet: saving a moment says so instead of pretending
    nothing = alice.post(f"/api/live/recordings/{body['id']}/captures", json={"seconds": 10, "request_id": "abcdefgh1234"}, headers=hdr(alice))
    assert nothing.status_code == 409 and "Nothing has been recorded" in nothing.json()["detail"]
    assert alice.post(f"/api/live/recordings/{body['id']}/captures", json={"seconds": 1, "request_id": "abcdefgh1234"}, headers=hdr(alice)).status_code == 422
    assert alice.post(f"/api/live/recordings/{body['id']}/captures", json={"seconds": 10, "request_id": "x"}, headers=hdr(alice)).status_code == 422
    stopped = alice.post(f"/api/live/recordings/{body['id']}/stop", headers=hdr(alice))
    assert stopped.status_code == 200 and stopped.json()["stop_requested"] is True


def test_saving_a_moment_is_idempotent_and_never_publishes(world):
    app, alice, bob, anonymous = world
    from tubeforge.live_clips.limits import live_root
    store = app.state.live_store
    stopped_id = alice.get("/api/live/status").json()["recordings"][0]["id"]
    claim = store.claim_recordings("recorder-test", 30)[0]                                       # act as the recorder
    for seq in range(5):
        (store.recording_dir(stopped_id) / f"seg-{seq:06d}.ts").write_bytes(b"x" * 100)
        assert store.register_segment(claim, "recorder-test", seq=seq, filename=f"seg-{seq:06d}.ts", start_offset=seq * 4.0, duration=4.0, size_bytes=100)
    store.fenced(claim, "recorder-test", state="stopped", stopped_at=store.now())
    first = alice.post(f"/api/live/recordings/{stopped_id}/captures", json={"seconds": 12, "request_id": "request-aaaa-1111"}, headers=hdr(alice))
    assert first.status_code == 201, first.text
    capture = first.json()
    assert capture["state"] == "queued" and capture["trigger"] == "manual" and capture["seconds"] == 12.0 and capture["deduplicated"] is False
    retry = alice.post(f"/api/live/recordings/{stopped_id}/captures", json={"seconds": 12, "request_id": "request-aaaa-1111"}, headers=hdr(alice)).json()
    twice = alice.post(f"/api/live/recordings/{stopped_id}/captures", json={"seconds": 12, "request_id": "request-bbbb-2222"}, headers=hdr(alice)).json()
    assert retry["id"] == twice["id"] == capture["id"] and retry["deduplicated"] and twice["deduplicated"]
    assert len(alice.get("/api/live/status").json()["captures"]) == 1
    assert bob.get(f"/api/live/captures/{capture['id']}").status_code == 404
    assert alice.get(f"/api/live/captures/{capture['id']}").json()["job_id"] is None             # saving a moment creates no job until the recorder saves it
    assert alice.delete(f"/api/live/captures/{capture['id']}", headers=hdr(alice)).json()["state"] == "cancelled"
    assert alice.delete(f"/api/live/captures/{capture['id']}", headers=hdr(alice)).json()["state"] == "cancelled"
    # nothing about a capture touches approvals or publishing
    assert not [j for j in alice.get("/api/jobs").json() if j["state"].startswith("publication")]


def test_panel_and_settings_are_exposed(world):
    app, alice, bob, anonymous = world
    page = alice.get("/clips").text
    for needle in ("Live clipping", "livePanel", "/api/live/status", "Save moment", "does not approve or publish anything"):
        assert needle in page
    keys = {item["key"] for item in alice.get("/api/runtime-settings").json()["settings"]}
    assert {"live_clips.buffer_minutes", "live_clips.max_buffer_gb", "live_clips.segment_seconds", "live_clips.max_capture_seconds", "live_clips.max_recordings",
            "live_clips.retention_minutes", "live_clips.min_free_gb", "live_clips.reconnect_attempts", "live_clips.captions"} <= keys


def test_youtube_recording_and_creator_are_registered_without_resolving_network(world):
    app, alice, bob, anonymous = world
    ref = "https://www.youtube.com/live/jQd02qY0i1I"
    response = alice.post("/api/live/recordings", json={"source": ref}, headers=hdr(alice))
    assert response.status_code == 201, response.text
    assert response.json()["provider"] == "youtube"
    creator = alice.post("/api/live/creators", json={"name": "YouTube live", "channel": ref}, headers=hdr(alice))
    assert creator.status_code == 201, creator.text
    assert creator.json()["platform"] == "youtube" and creator.json()["monitoring"] is False
    assert alice.post(f"/api/live/recordings/{response.json()['id']}/stop", headers=hdr(alice)).status_code == 200
