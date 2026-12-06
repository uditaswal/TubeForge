import json
import shutil
import subprocess
from pathlib import Path

import pytest

from tubeforge.db.models import Base
from tubeforge.reference import manual_import as mi
from tubeforge.reference.manual_import import Entry

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg required")


@pytest.fixture
def env(tmp_path):
    from types import SimpleNamespace
    from tubeforge.core.config import DatabaseConfig
    from tubeforge.db.repositories import ArtifactRepository, JobRepository
    from tubeforge.db.session import create_database

    database = create_database(DatabaseConfig(url=f"sqlite:///{tmp_path / 'db.sqlite'}"))
    Base.metadata.create_all(database.engine)
    runtime = SimpleNamespace(database=database, jobs=JobRepository(database.session_factory), artifacts=ArtifactRepository(database.session_factory))
    video = tmp_path / "clip.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=160x284:d=30:r=10", "-f", "lavfi", "-i", "sine=d=30", "-shortest",
                    "-pix_fmt", "yuv420p", str(video)], check=True)
    yield runtime, video, tmp_path / "artifacts", tmp_path
    database.dispose()


def test_single_video_becomes_read_only_job_with_not_available_markers(env):
    runtime, video, root, _ = env
    result, = mi.import_entries(runtime, [Entry(video, "My Reel", description="hello")], root)
    assert result.status == "imported"
    job = runtime.jobs.get(result.job_id)
    assert job.reference_only and job.request.language == "und" and "not available" in job.request.audience.lower()
    names = {a.name for a in runtime.artifacts.list_for_job(result.job_id)}
    assert {"final", "cover", "storyboard", "reference_script", "reference_timeline"} <= names
    folder = root / result.job_id
    assert json.loads((folder / "script.json").read_text())["manual_insert"] is True
    assert (folder / "final.mp4").read_bytes() == video.read_bytes()


@pytest.mark.parametrize("absolute_root", [False, True])
def test_import_stores_repo_relative_artifact_paths(env, monkeypatch, absolute_root):
    runtime, video, _, tmp = env
    monkeypatch.chdir(tmp)
    root = Path("data/artifacts")
    result, = mi.import_entries(runtime, [Entry(video, "My Reel")], root.resolve() if absolute_root else root)
    assert result.status == "imported"
    artifacts = runtime.artifacts.list_for_job(result.job_id)
    names = {"final": "final.mp4", "cover": "cover.jpg", "storyboard": "storyboard.jpg", "reference_script": "script.json",
             "reference_timeline": "timeline.json", "checksums": "SHA256SUMS"}
    assert {a.name for a in artifacts} == names.keys()
    for artifact in artifacts:
        path = Path(artifact.path)
        assert not path.is_absolute()
        assert path == root / result.job_id / names[artifact.name]
        assert path.is_file()


def test_rerun_skips_and_dry_run_changes_nothing(env):
    runtime, video, root, _ = env
    assert mi.import_entries(runtime, [Entry(video, "A")], root, dry_run=True)[0].status == "would import"
    assert runtime.jobs.list_recent() == []
    first = mi.import_entries(runtime, [Entry(video, "A")], root)[0]
    again = mi.import_entries(runtime, [Entry(video, "A")], root)[0]
    assert again.status == "already tracked" and again.job_id == first.job_id and len(runtime.jobs.list_recent()) == 1


def test_missing_and_bad_files_fail_without_side_effects(env):
    runtime, video, root, tmp = env
    bad = tmp / "bad.mp4"
    bad.write_bytes(b"not a video")
    results = mi.import_entries(runtime, [Entry(tmp / "nope.mp4", "x"), Entry(bad, "y")], root)
    assert [r.status for r in results] == ["failed", "failed"] and runtime.jobs.list_recent() == []


def test_manifest_validation(tmp_path):
    path = tmp_path / "m.json"
    path.write_text(json.dumps({"videos": [{"path": "a.mp4"}]}))
    with pytest.raises(mi.ImportProblem, match="required"):
        mi.load_manifest(path)
    path.write_text(json.dumps({"videos": [{"path": "a.mp4", "title": "T", "bogus": 1}]}))
    with pytest.raises(mi.ImportProblem, match="unknown"):
        mi.load_manifest(path)


def test_remove_deletes_only_reference_jobs(env):
    runtime, video, root, _ = env
    job_id = mi.import_entries(runtime, [Entry(video, "A")], root)[0].job_id
    mi.remove_imported(runtime, job_id, root)
    assert runtime.jobs.list_recent() == [] and not (root / job_id).exists()
    with pytest.raises(mi.ImportProblem):
        mi.remove_imported(runtime, "../etc", root)
