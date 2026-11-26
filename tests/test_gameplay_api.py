"""Gameplay-layout API: validation, auth, retained-source helpers, admission and worker inputs (isolated app, no model)."""
import hashlib
import json
import subprocess
from argparse import Namespace
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from tubeforge.api.app import create_app
from tubeforge.core import runtime_settings
from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings
from tubeforge.db.repositories import Artifact
from tubeforge.domain.states import JobState

VIDEO = "gpapitest001"
CAM = {"x": 0.72, "y": 0.04, "w": 0.26, "h": 0.30}


class NoModel:
    def __getattr__(self, name):
        raise AssertionError(f"model access: {name}")

    def __call__(self, *a, **k):
        raise AssertionError("model call")


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    out = tmp_path_factory.mktemp("gpapi")
    patch = pytest.MonkeyPatch()
    patch.setattr(runtime_settings, "_shared", runtime_settings.RuntimeSettings(out / "rs.json"))
    root = Path(__file__).resolve().parents[1]
    cfg = Config(str(root / "alembic.ini")); cfg.set_main_option("script_location", str(root / "migrations")); cfg.cmd_opts = Namespace(x=[f"database_url=sqlite:///{out / 'a.db'}"])
    command.upgrade(cfg, "head")
    settings = Settings(app=AppConfig(name="t", environment="test"), database=DatabaseConfig(url=f"sqlite:///{out / 'a.db'}"), auth=AuthConfig(enabled=True))
    settings.pipeline.source_clips.enabled = True
    settings.pipeline.voice.artifact_root = out / "artifacts"
    settings.pipeline.claude.enabled = True
    settings.pipeline.claude.socket_path = out / "c.sock"
    app = create_app(settings)
    app.state.runtime.orchestrator.clip_runner.transport = NoModel()
    app.state.runtime.auth.create_admin("operator", "a-long-test-password")
    client = TestClient(app)
    assert client.post("/login", json={"username": "operator", "password": "a-long-test-password"}).status_code == 200
    client.headers["x-csrf-token"] = client.cookies["tubeforge_csrf"]
    runtime, artifact_root = app.state.runtime, Path(settings.pipeline.voice.artifact_root)
    job_id = client.post("/api/clip-jobs", json={"source_url": f"https://www.youtube.com/watch?v={VIDEO}", "clip_count": 1}).json()["id"]
    folder = artifact_root / job_id; folder.mkdir(parents=True, exist_ok=True)

    def save(stage, name, path):
        runtime.artifacts.save(Artifact(job_id, stage, name, str(path), hashlib.sha256(Path(path).read_bytes()).hexdigest(), {}))
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()

    meta = folder / "m.json"; meta.write_text(json.dumps({"id": VIDEO, "url": f"https://www.youtube.com/watch?v={VIDEO}", "title": "t", "duration_seconds": 200.0})); save(JobState.SOURCE_INSPECTING, "source_metadata", meta)
    plan = folder / "p.json"; plan.write_text(json.dumps({"source_window": [0, 120]})); save(JobState.SOURCE_ACQUIRING, "clip_plan", plan)
    clip = folder / "clip_001.mp4"; clip.write_bytes(b"original clip bytes"); digest = save(JobState.CLIP_RENDERING, "clip_001", clip)
    manifest = folder / "man.json"; manifest.write_text(json.dumps({"clips": [{"name": "clip_001", "path": str(clip), "checksum_sha256": digest, "candidate": {"start_time": "00:10", "end_time": "00:30"}}]})); save(JobState.CLIP_RENDERING, "clip_manifest", manifest)
    final = folder / "final.mp4"; final.write_bytes(b"original final bytes"); save(JobState.FINAL_RENDERING, "final", final)
    runtime.jobs.update_state(job_id, JobState.PUBLICATION_APPROVAL_REQUIRED)
    yield app, client, job_id, artifact_root, final
    patch.undo()


def editor(client, job_id):
    return client.post(f"/api/clip-jobs/{job_id}/clips/clip_001/editor", json={}).json()


def body(editor_state, **edit):
    return {"expected_base_checksum": editor_state["base_checksum"], "base_revision_id": editor_state["base_revision_id"],
            "edit": {"ranges": [{"start_us": 10_000_000, "end_us": 30_000_000}], "hook_title": "", "captions": True, "caption_template": "default", **edit}}


def test_helpers_require_sign_in(env):
    app, _, job_id, *_ = env
    anonymous = TestClient(app)
    assert anonymous.get(f"/api/clip-jobs/{job_id}/clips/clip_001/source-frame?t_us=1000000").status_code in {401, 403}
    assert anonymous.post(f"/api/clip-jobs/{job_id}/clips/clip_001/camera-detection", json={"ranges_us": [[0, 5_000_000]]}).status_code in {401, 403}


def test_audio_only_sources_say_so_and_gameplay_without_camera_stays_available(env):
    _, client, job_id, *_ = env
    editor(client, job_id)
    frame = client.get(f"/api/clip-jobs/{job_id}/clips/clip_001/source-frame?t_us=15000000")
    assert frame.status_code == 409 and "not stored on this machine" in frame.json()["detail"] and "without a camera still works" in frame.json()["detail"]
    detect = client.post(f"/api/clip-jobs/{job_id}/clips/clip_001/camera-detection", json={"ranges_us": [[10_000_000, 30_000_000]]})
    assert detect.status_code == 409


def test_retained_source_gives_a_frame_and_a_truthful_no_camera_result(env):
    app, client, job_id, root, _ = env
    cache = root.parent / "cache" / "clips-source" / VIDEO
    cache.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=10:d=12", "-pix_fmt", "yuv420p", str(cache / "full.mp4")], check=True)
    (cache / "manifest.json").write_text(json.dumps({"full": "full.mp4"}))
    frame = client.get(f"/api/clip-jobs/{job_id}/clips/clip_001/source-frame?t_us=3000000")
    assert frame.status_code == 200 and frame.headers["content-type"] == "image/jpeg" and frame.content[:2] == b"\xff\xd8"
    assert (frame.headers["x-source-width"], frame.headers["x-source-height"]) == ("640", "360")
    result = client.post(f"/api/clip-jobs/{job_id}/clips/clip_001/camera-detection", json={"ranges_us": [[1_000_000, 11_000_000]]}).json()
    assert result["outcome"] in {"no_camera", "unavailable"} and result["camera"] is None and result["reasons"]
    assert client.post(f"/api/clip-jobs/{job_id}/clips/clip_001/camera-detection", json={"ranges_us": [[0, 700_000_000]]}).status_code == 422


@pytest.mark.parametrize("spec,status", [
    ({"camera": {"x": 0.9, "y": 0, "w": 0.3, "h": 0.3}}, 422), ({"camera": {"x": 0, "y": 0, "w": 0, "h": 0.3}}, 422),
    ({"camera": {"x": -0.2, "y": 0, "w": 0.3, "h": 0.3}}, 422), ({"camera": {"x": "a", "y": 0, "w": 0.3, "h": 0.3}}, 422),
    ({"unknown": 1}, 422), (None, 422),
])
def test_bad_specs_are_rejected_server_side_before_anything_is_stored(env, spec, status):
    _, client, job_id, *_ = env
    state = editor(client, job_id)
    edit = {"framing": "gameplay", **({"framing_spec": spec} if spec is not None else {})}
    assert client.post(f"/api/clip-jobs/{job_id}/clips/clip_001/revisions", json=body(state, **edit)).status_code == status


def test_reaction_and_spec_on_other_framings_are_refused(env):
    _, client, job_id, *_ = env
    state = editor(client, job_id)
    assert client.post(f"/api/clip-jobs/{job_id}/clips/clip_001/revisions", json=body(state, framing="reaction")).status_code == 422
    assert client.post(f"/api/clip-jobs/{job_id}/clips/clip_001/revisions", json=body(state, framing="center", framing_spec={})).status_code == 422


def test_stale_base_is_rejected_then_accepted_spec_is_stored_and_repeat_is_idempotent(env):
    app, client, job_id, root, final = env
    state = editor(client, job_id)
    stale = body(state, framing="gameplay", framing_spec={"camera": CAM}); stale["expected_base_checksum"] = "0" * 64
    assert client.post(f"/api/clip-jobs/{job_id}/clips/clip_001/revisions", json=stale).status_code == 409
    first = client.post(f"/api/clip-jobs/{job_id}/clips/clip_001/revisions", json=body(state, framing="gameplay", framing_spec={"camera": CAM, "hide_camera_in_gameplay": False}))
    assert first.status_code == 201, first.text
    again = client.post(f"/api/clip-jobs/{job_id}/clips/clip_001/revisions", json=body(state, framing="gameplay", framing_spec={"camera": CAM, "hide_camera_in_gameplay": False}))
    assert again.json()["id"] == first.json()["id"]
    request = app.state.runtime.jobs.get(first.json()["id"]).request
    assert request.clip_revision_id == first.json()["id"]
    from tubeforge.pipeline.clip_edits import ClipEditService
    stored = ClipEditService(app.state.runtime.database.session_factory, root).validate_for_execution(first.json()["id"])["edit"]
    assert stored["framing"] == "gameplay" and stored["framing_spec"]["camera"] == CAM and stored["framing_spec"]["hide_camera_in_gameplay"] is False
    assert final.read_bytes() == b"original final bytes"          # nothing selected, nothing rewritten; NoModel never raised


def test_editor_script_exposes_only_executable_controls():
    from tubeforge.api.clip_editor_ui import EDITOR_SCRIPT
    for needle in ("Gameplay with camera view", "Look for a camera", "Use the proposed crop", "Accept this layout", "Reset crop", "ArrowLeft", "source-frame", "camera-detection", "Accept the gameplay crop first"):
        assert needle in EDITOR_SCRIPT
    assert "reaction" not in EDITOR_SCRIPT.lower().split("framing=field")[1][:400]
