"""Multi-select ZIP export of finished clips: exact contents, hashes, safe names, refusals, cleanup."""
from __future__ import annotations

import hashlib
import json
import os
import time
import zipfile
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tubeforge.api import clip_exports
from tubeforge.api.app import SourceClipRequest, _source_clip_request, create_app
from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings
from tubeforge.db.models import Base
from tubeforge.db.repositories import Artifact
from tubeforge.domain.contracts import ContentRequest
from tubeforge.domain.states import JobState

TITLES = ("Why most side projects never ship", "Why most side projects never ship!", "Why most side projects never ship (part two)")


def test_names_are_readable_safe_and_collision_free():
    assert clip_exports.slug("Why most side projects never ship!") == "why-most-side-projects-never-ship"
    assert clip_exports.slug("Ünïcode ✨ title / with ../ slashes") == "unicode-title-with-slashes" and clip_exports.slug("???") == "clip"
    same = [{"index": 1, "title": TITLES[0], "job_id": "a" * 32}, {"index": 1, "title": TITLES[1], "job_id": "a" * 32}]
    names = clip_exports.archive_names(same)
    assert names == ["01-why-most-side-projects-never-ship-aaaaaaaa.mp4", "01-why-most-side-projects-never-ship-aaaaaaaa-2.mp4"]
    assert all("/" not in n and ".." not in n and n.endswith(".mp4") for n in names)


def test_sweep_removes_only_old_files(tmp_path):
    old, fresh = tmp_path / "old.zip", tmp_path / "fresh.zip"
    old.write_bytes(b"x"), fresh.write_bytes(b"y")
    os.utime(old, (time.time() - 7200, time.time() - 7200))
    assert clip_exports.sweep(tmp_path, 1800) == 1 and not old.exists() and fresh.exists()


class World:
    pass


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("exports")
    patch = pytest.MonkeyPatch()
    patch.setenv("TUBEFORGE_CLIP_EXPORT_ROOT", str(tmp / "scratch"))
    settings = Settings(app=AppConfig(name="TubeForge test", environment="test"), database=DatabaseConfig(url=f"sqlite:///{tmp / 'exports.db'}"), auth=AuthConfig(enabled=True))
    settings.pipeline.voice.artifact_root = tmp / "artifacts"
    settings.pipeline.source_clips.enabled = True
    app = create_app(settings)
    Base.metadata.create_all(app.state.database.engine)
    runtime = app.state.runtime
    runtime.auth.create_admin("alice", "correct-horse-battery-staple")
    runtime.auth.create_admin("bob", "correct-horse-battery-staple-2")
    w = World()
    w.app, w.runtime, w.tmp, w.scratch, w.root = app, runtime, tmp, tmp / "scratch", tmp / "artifacts"
    w.make_job = lambda job_id, titles=TITLES: make_job(w, job_id, titles)
    with TestClient(app) as alice, TestClient(app) as bob, TestClient(app) as anonymous:
        for client, name, password in ((alice, "alice", "correct-horse-battery-staple"), (bob, "bob", "correct-horse-battery-staple-2")):
            assert client.post("/login", json={"username": name, "password": password}).status_code == 200
        w.alice, w.bob, w.anonymous = alice, bob, anonymous
        yield w
    patch.undo()


def make_job(w, job_id, titles):
    request = _source_clip_request(SourceClipRequest(source_url="https://www.youtube.com/watch?v=abcdefghijk"))
    w.runtime.jobs.create(job_id, request)
    folder = w.root / job_id
    (folder / "clip-work" / "clips").mkdir(parents=True)
    clips, entries = [], []
    for number, title in enumerate(titles, 1):
        path = folder / "clip-work" / "clips" / f"clip-{number:02d}.mp4"
        data = os.urandom(5000 + number * 311)
        path.write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        name = f"clip_{number:03d}"
        entries.append({"candidate": {"hook_title": title, "duration": 30}, "checksum_sha256": digest, "name": name, "path": str(path)})
        w.runtime.artifacts.save(Artifact(job_id, JobState.CLIP_RENDERING, name, str(path), digest, {}))
        clips.append({"name": name, "path": path, "data": data, "sha": digest})
    manifest = folder / "clip_manifest.json"
    manifest.write_text(json.dumps({"clips": entries}))
    w.runtime.artifacts.save(Artifact(job_id, JobState.CLIP_RENDERING, "clip_manifest", str(manifest), hashlib.sha256(manifest.read_bytes()).hexdigest(), {}))
    return clips


def hdr(client):
    return {"x-csrf-token": client.cookies.get("tubeforge_csrf")}


def post(client, items, **extra):
    return client.post("/api/clip-exports", json={"items": items}, headers=hdr(client), **extra)


def item(job_id, clip):
    return {"job_id": job_id, "artifact": clip["name"], "checksum_sha256": clip["sha"]}


def leftovers(w):
    return sorted(p.name for p in w.scratch.iterdir()) if w.scratch.is_dir() else []


def test_two_of_three_similar_clips_export_exactly_those_with_matching_hashes(world):
    w, job = world, "j" + "1" * 31
    clips = w.make_job(job)
    one, two, three = clips
    response = post(w.alice, [item(job, one), item(job, three), item(job, one)])  # a repeated selection is ignored
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["count"] == 2 and body["duplicates_ignored"] == 1 and len(body["files"]) == 2
    download = w.alice.get(body["download_url"])
    assert download.status_code == 200 and download.headers["content-type"] == "application/zip"
    assert body["filename"] in download.headers["content-disposition"]
    with zipfile.ZipFile(BytesIO(download.content)) as archive:
        assert archive.testzip() is None
        names = archive.namelist()
        assert len(names) == 2 and all(n.endswith(".mp4") for n in names)
        assert names == [f["name"] for f in body["files"]] and len(set(names)) == 2
        by_hash = {hashlib.sha256(archive.read(n)).hexdigest() for n in names}
    assert by_hash == {one["sha"], three["sha"]} and two["sha"] not in by_hash
    assert all(f["sha256"] in by_hash for f in body["files"])
    assert any(n.startswith("01-why-most-side-projects-never-ship-") for n in names) and any(n.startswith("03-why-most-side-projects-never-ship-") for n in names)
    # Cleaned up after the download; a second fetch says so.
    assert leftovers(w) == [] and w.alice.get(body["download_url"]).status_code == 410


def test_access_control_and_csrf(world):
    w, job = world, "j" + "2" * 31
    clips = w.make_job(job)
    assert w.anonymous.post("/api/clip-exports", json={"items": [item(job, clips[0])]}).status_code in (401, 403)
    assert w.alice.post("/api/clip-exports", json={"items": [item(job, clips[0])]}).status_code == 403  # no CSRF header
    made = post(w.alice, [item(job, clips[0])]).json()
    assert w.bob.get(made["download_url"]).status_code == 404       # another user cannot fetch it
    assert w.anonymous.get(made["download_url"]).status_code in (401, 403)
    assert w.alice.get(made["download_url"]).status_code == 200
    assert w.alice.get("/api/clip-exports/" + "0" * 32 + "/download").status_code == 410
    assert w.alice.get("/api/clip-exports/not-an-id/download").status_code == 410


def test_changed_missing_and_unauthorized_references_are_refused_with_actionable_errors(world):
    w, job = world, "j" + "3" * 31
    clips = w.make_job(job)
    # Changed after it was selected: the page still holds the old checksum.
    stale = dict(item(job, clips[0]), checksum_sha256="0" * 64)
    refused = post(w.alice, [stale, item(job, clips[1])])
    assert refused.status_code == 409 and "changed after you selected it" in refused.json()["detail"] and "Reload the Clips page" in refused.json()["detail"]
    # The bytes on disk change while the registry still says otherwise: caught while the ZIP is written.
    clips[1]["path"].write_bytes(b"tampered" * 100)
    swapped = post(w.alice, [item(job, clips[0]), item(job, clips[1])])
    assert swapped.status_code == 409 and "changed while the ZIP was being made" in swapped.json()["detail"]
    # Missing file.
    clips[2]["path"].unlink()
    gone = post(w.alice, [item(job, clips[2])])
    assert gone.status_code == 410 and "no longer available" in gone.json()["detail"]
    # Not a clip of the job; unknown job; a Short job; a path outside the artifact folder.
    assert post(w.alice, [dict(item(job, clips[0]), artifact="clip_009")]).status_code == 403
    assert post(w.alice, [dict(item(job, clips[0]), job_id="f" * 32)]).status_code == 404
    short = w.runtime.jobs.create("s" + "4" * 31, ContentRequest(topic="Rain", angle="Explainer", target_duration_seconds=60, language="en", audience="general", prompt_version="test-v1",
                                  sources=({"source_id": "s1", "url": "https://example.com/rain", "title": "Rain"},)))
    assert post(w.alice, [dict(item(job, clips[0]), job_id=short.id)]).status_code == 403
    outside = w.tmp / "outside.mp4"
    outside.write_bytes(b"secret")
    outside_sha = hashlib.sha256(b"secret").hexdigest()
    entry = json.loads((w.root / job / "clip_manifest.json").read_text())
    entry["clips"][0].update(path=str(outside), checksum_sha256=outside_sha)
    (w.root / job / "clip_manifest.json").write_text(json.dumps(entry))
    w.runtime.artifacts.save(Artifact(job, JobState.CLIP_RENDERING, "clip_001", str(outside), outside_sha, {}))
    assert post(w.alice, [{"job_id": job, "artifact": "clip_001", "checksum_sha256": outside_sha}]).status_code == 403
    assert post(w.alice, [{"job_id": job, "artifact": "../x", "checksum_sha256": "0" * 64}]).status_code == 422
    assert post(w.alice, []).status_code == 422
    # Every failure left nothing behind in the scratch folder.
    assert leftovers(w) == []


def test_limits_concurrency_and_expiry_cleanup(world, monkeypatch):
    w, job = world, "j" + "5" * 31
    clips = w.make_job(job)
    base = clip_exports.Limits

    class Tight(base):
        def __init__(self):
            super().__init__()
            self.max_clips = 2

    monkeypatch.setattr(clip_exports, "Limits", Tight)
    assert post(w.alice, [item(job, c) for c in clips]).status_code == 422
    class Small(base):
        def __init__(self):
            super().__init__()
            self.max_bytes = 6000

    monkeypatch.setattr(clip_exports, "Limits", Small)
    assert post(w.alice, [item(job, clips[0]), item(job, clips[1])]).status_code == 413

    class Busy(base):
        def __init__(self):
            super().__init__()
            self.max_concurrent = 0

    monkeypatch.setattr(clip_exports, "Limits", Busy)
    assert post(w.alice, [item(job, clips[0])]).status_code == 429
    monkeypatch.setattr(clip_exports, "Limits", base)
    stale = w.scratch / ("a" * 32 + ".zip")
    stale.write_bytes(b"left over")
    os.utime(stale, (time.time() - 99999, time.time() - 99999))
    assert post(w.alice, [item(job, clips[0])]).status_code == 201 and not stale.exists()  # the next export swept it
    w.alice.get(post(w.alice, [item(job, clips[1])]).json()["download_url"])
    for leftover in w.scratch.iterdir():
        leftover.unlink()


def test_clips_page_has_the_selection_controls_and_settings_are_listed(world):
    w = world
    page = w.alice.get("/clips").text
    for needle in ("exportBar", "Download selected", "clipExportDecorate", "/api/clip-exports", "if(window.clipExportDecorate)"):
        assert needle in page
    keys = {entry["key"] for entry in w.alice.get("/api/runtime-settings").json()["settings"]}
    assert {"clip_exports.max_clips", "clip_exports.max_mb", "clip_exports.max_concurrent", "clip_exports.keep_minutes", "clip_exports.min_free_gb"} <= keys


def add_revision(w, job, clip, rid, state="ready"):
    from datetime import UTC, datetime
    from tubeforge.db.models import ClipRevisionRecord
    now = datetime.now(UTC)
    data = os.urandom(7000)
    folder = w.root / rid
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "revision.mp4"
    path.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    with w.runtime.database.session_factory.begin() as db:
        db.add(ClipRevisionRecord(id=rid, job_id=job, clip_id="cid-" + clip["name"], clip_name=clip["name"], base_checksum="b" * 64, request_key=hashlib.sha256(rid.encode()).hexdigest(),
                                  edit_json="{}", source_identity_checksum="s" * 64, actor="u", state=state, created_at=now, updated_at=now))
    name = "clip_revision_" + rid
    w.runtime.artifacts.save(Artifact(rid, JobState.CLIP_RENDERING, name, str(path), digest, {}))
    return {"job_id": job, "artifact": name, "checksum_sha256": digest}, data


def test_a_selected_revision_exports_its_own_bytes_beside_an_original_with_distinct_safe_names(world):
    w, job = world, "j" + "8" * 31
    one, two, three = w.make_job(job)
    rid = "ab" * 16
    revision, revision_bytes = add_revision(w, job, two, rid)
    response = post(w.alice, [item(job, one), revision])
    assert response.status_code == 201, response.text
    body = response.json()
    assert [f["kind"] for f in body["files"]] == ["original", "revision"] and f"revision-{rid[:8]}" in body["files"][1]["name"]
    with zipfile.ZipFile(BytesIO(w.alice.get(body["download_url"]).content)) as archive:
        contents = {n: archive.read(n) for n in archive.namelist()}
    assert sorted(hashlib.sha256(v).hexdigest() for v in contents.values()) == sorted([one["sha"], hashlib.sha256(revision_bytes).hexdigest()])
    assert two["sha"] not in {hashlib.sha256(v).hexdigest() for v in contents.values()} and len(set(contents)) == 2      # the original of clip two was not silently exported


def test_revision_exports_refuse_changed_unfinished_and_foreign_references(world):
    w, job, other = world, "j" + "9" * 31, "j" + "a" * 31
    clips, others = w.make_job(job), w.make_job(other)
    revision, _ = add_revision(w, job, clips[1], "cd" * 16)
    assert post(w.alice, [{**revision, "checksum_sha256": "0" * 64}]).status_code == 409                       # changed since it was selected
    pending, _ = add_revision(w, job, clips[0], "ef" * 16, state="pending")
    assert post(w.alice, [pending]).status_code == 403                                                        # not a finished revision
    assert post(w.alice, [{**revision, "job_id": other}]).status_code == 403                                  # another job's revision id
    assert leftovers(w) == []
