"""Unit tests for scripts/gcp/longform_job.py and scripts/gcp/client.py."""
from __future__ import annotations

import fcntl
import json
import subprocess
import time
from pathlib import Path

import pytest

from scripts.gcp import client as gcp_client
from scripts.gcp import longform_job as job_mod


def _make_fake_repo(tmp_path: Path) -> tuple[Path, Path]:
    cfg = tmp_path / "config" / "longform-tech" / "demo-ep"
    cfg.mkdir(parents=True)
    (cfg / "spec.json").write_text(
        json.dumps({"slug": "demo-ep", "title": "Demo Ep", "language": "en-US", "music": [{"file": "track.mp3"}]}),
        encoding="utf-8",
    )
    music = tmp_path / "data" / "music" / "operator-supplied" / "track"
    music.mkdir(parents=True)
    (music / "track.mp3").write_bytes(b"mp3")
    art = tmp_path / "data" / "longform-tech" / "demo-ep" / "art"
    art.mkdir(parents=True)
    (art / "hero.png").write_bytes(b"png")
    (tmp_path / "scripts" / "longform_tech").mkdir(parents=True)
    (tmp_path / "scripts" / "longform_tech" / "make.py").write_text("# stub\n", encoding="utf-8")
    (tmp_path / "scripts" / "longform_tech" / "thumbnail.py").write_text("# stub\n", encoding="utf-8")
    (tmp_path / ".env").write_text("GOOGLE_TTS_API_KEY=fake-key-for-test\nEXISTING_VAR=from-dotenv\n", encoding="utf-8")
    return tmp_path, cfg


def test_longform_job_reuses_workdir_passes_art_music_tmpdir_thumbnail_and_gcs(tmp_path, monkeypatch):
    root, cfg = _make_fake_repo(tmp_path)
    monkeypatch.setattr(job_mod, "ROOT", root)
    monkeypatch.setattr(job_mod, "JOBS", root / "data" / "gcp-jobs")
    monkeypatch.setenv("EXISTING_VAR", "from-env")

    job_dir = job_mod.JOBS / ("a" * 32)
    job_dir.mkdir(parents=True)
    seen: list[tuple[list[str], dict[str, str] | None]] = []

    def fake_run(cmd, cwd=None, env=None, stdout=None, stderr=None, check=False):
        seen.append((list(cmd), dict(env) if env else None))
        if any("make.py" in str(c) for c in cmd):
            workdir = Path(cmd[3])
            (workdir / "final.mp4").write_bytes(b"mp4")
            (workdir / "description.txt").write_text("desc", encoding="utf-8")
        elif any("thumbnail.py" in str(c) for c in cmd):
            Path(cmd[3]).write_bytes(b"png")
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(job_mod.subprocess, "run", fake_run)
    rc = job_mod.run(job_dir, cfg, "check,mux", isolated=False, gcs_bucket="my-valid-bucket-123")
    assert rc == 0

    state = json.loads((job_dir / "status.json").read_text(encoding="utf-8"))
    assert state["status"] == "completed"
    assert state["workdir"] == "data/longform-tech/demo-ep"
    assert state["final"] == "data/longform-tech/demo-ep/final.mp4"
    assert state["thumbnail"] == "data/longform-tech/demo-ep/thumbnail.png"
    assert state["gcs_uri"] == f"gs://my-valid-bucket-123/renders/demo-ep/{'a' * 32}"

    make_cmd, make_env = seen[0]
    assert "--art" in make_cmd and str(root / "data/longform-tech/demo-ep/art") in make_cmd
    assert "--music-root" in make_cmd and str(root / "data/music/operator-supplied/track") in make_cmd
    assert make_env is not None
    assert make_env["TMPDIR"] == str(root / "data/tmp")
    assert make_env["GOOGLE_TTS_API_KEY"] == "fake-key-for-test"
    assert make_env["EXISTING_VAR"] == "from-env"
    assert any("thumbnail.py" in str(c) for c, _ in seen)
    assert any("storage" in c and "cp" in c for c, _ in seen)


def test_longform_job_blocks_concurrent_render_on_same_workdir(tmp_path, monkeypatch):
    root, cfg = _make_fake_repo(tmp_path)
    monkeypatch.setattr(job_mod, "ROOT", root)
    monkeypatch.setattr(job_mod, "JOBS", root / "data" / "gcp-jobs")
    workdir = root / "data" / "longform-tech" / "demo-ep"
    workdir.mkdir(parents=True, exist_ok=True)

    lock_fd = (workdir / ".gcp-job.lock").open("w", encoding="utf-8")
    fcntl.flock(lock_fd.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        job_dir = job_mod.JOBS / ("b" * 32)
        job_dir.mkdir(parents=True)
        rc = job_mod.run(job_dir, cfg, "check")
        assert rc == 1
        state = json.loads((job_dir / "status.json").read_text(encoding="utf-8"))
        assert state["status"] == "failed" and "already active" in state["error"]
    finally:
        fcntl.flock(lock_fd.fileno(), fcntl.LOCK_UN)
        lock_fd.close()


def test_read_status_marks_dead_pid_as_crashed(tmp_path, monkeypatch):
    job_dir = tmp_path / ("c" * 32)
    job_dir.mkdir()
    job_mod.save(job_dir / "status.json", {
        "id": "c" * 32,
        "status": "running",
        "pid": 999_999_999,
        "submitted_at": time.time() - 60,
    })
    monkeypatch.setattr(job_mod, "pid_alive", lambda pid: False)
    state = job_mod.read_status(job_dir)
    assert state["status"] == "crashed"
    assert "no longer running" in state["error"]


def test_validate_bucket_and_config_reject_traversal(tmp_path, monkeypatch):
    root, _ = _make_fake_repo(tmp_path)
    monkeypatch.setattr(job_mod, "ROOT", root)
    assert job_mod.validate_bucket("gs://tubeforge-bucket-01/") == "tubeforge-bucket-01"
    with pytest.raises(ValueError, match="invalid GCS bucket"):
        job_mod.validate_bucket("BAD_BUCKET/../../etc")
    with pytest.raises(ValueError, match="config must be"):
        job_mod.config_path("../outside")


def test_client_download_stop_after_job_only_stops_on_success(tmp_path, monkeypatch):
    job_id = "d" * 32
    calls: list[list[str]] = []

    def fake_check_output(cmd, text=True):
        calls.append(list(cmd))
        return json.dumps({
            "id": job_id,
            "status": "completed",
            "config": "config/longform-tech/demo-ep",
            "final": "data/longform-tech/demo-ep/final.mp4",
            "thumbnail": "data/longform-tech/demo-ep/thumbnail.png",
        })

    def fake_run(cmd, check=False, **kwargs):
        calls.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(gcp_client.subprocess, "check_output", fake_check_output)
    monkeypatch.setattr(gcp_client.subprocess, "run", fake_run)

    dest = tmp_path / "bundle"
    rc = gcp_client.main([
        "--project", "proj-1", "--zone", "asia-south1-a", "--instance", "vm-1",
        "--remote-root", "/home/u/tubeforge",
        "download", job_id, str(dest), "--stop-after-job",
    ])
    assert rc == 0
    scp_calls = [c for c in calls if "scp" in c]
    stop_calls = [c for c in calls if "instances" in c and "stop" in c]
    assert len(scp_calls) == 2
    assert len(stop_calls) == 1

    # Now simulate a failed job: VM MUST NOT be stopped
    calls.clear()
    monkeypatch.setattr(
        gcp_client.subprocess, "check_output",
        lambda cmd, text=True: json.dumps({"id": job_id, "status": "failed", "error": "boom"}),
    )
    rc2 = gcp_client.main([
        "--project", "proj-1", "--zone", "asia-south1-a", "--instance", "vm-1",
        "--remote-root", "/home/u/tubeforge",
        "download", job_id, str(dest), "--stop-after-job",
    ])
    assert rc2 == 1
    assert not any("instances" in c and "stop" in c for c in calls)


def test_longform_job_check_only_does_not_fail_when_gcs_bucket_set(tmp_path, monkeypatch):
    root, cfg = _make_fake_repo(tmp_path)
    monkeypatch.setattr(job_mod, "ROOT", root)
    monkeypatch.setattr(job_mod, "JOBS", root / "data" / "gcp-jobs")
    job_dir = job_mod.JOBS / ("e" * 32)
    job_dir.mkdir(parents=True)
    monkeypatch.setattr(job_mod.subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0))
    rc = job_mod.run(job_dir, cfg, "check", gcs_bucket="my-valid-bucket-123")
    assert rc == 0
    state = json.loads((job_dir / "status.json").read_text(encoding="utf-8"))
    assert state["status"] == "completed" and state["gcs_uri"] is None


def test_longform_job_backup_failure_keeps_render_completed(tmp_path, monkeypatch):
    root, cfg = _make_fake_repo(tmp_path)
    monkeypatch.setattr(job_mod, "ROOT", root)
    monkeypatch.setattr(job_mod, "JOBS", root / "data" / "gcp-jobs")
    job_dir = job_mod.JOBS / ("f" * 32)
    job_dir.mkdir(parents=True)

    def fake_run(cmd, **kwargs):
        if any("make.py" in str(c) for c in cmd):
            (Path(cmd[3]) / "final.mp4").write_bytes(b"mp4")
        return subprocess.CompletedProcess(cmd, 1 if "storage" in cmd else 0)

    monkeypatch.setattr(job_mod.subprocess, "run", fake_run)
    assert job_mod.run(job_dir, cfg, "mux", gcs_bucket="my-valid-bucket-123") == 0
    state = json.loads((job_dir / "status.json").read_text(encoding="utf-8"))
    assert state["status"] == "completed"
    assert state["final"] == "data/longform-tech/demo-ep/final.mp4"
    assert state["gcs_uri"] is None and "upload failed" in state["gcs_error"]


def test_client_import_uses_chosen_mp4_name_and_own_sidecar_folder(tmp_path, monkeypatch):
    state = {
        "status": "completed",
        "config": "config/longform-tech/demo-ep",
        "final": "data/longform-tech/demo-ep/final.mp4",
        "description": "data/longform-tech/demo-ep/description.txt",
    }
    (tmp_path / "thumbnail.png").write_bytes(b"unrelated")
    imported: list[dict] = []

    def fake_run(cmd, check=False, **kwargs):
        if "scp" in cmd:
            Path(cmd[-1]).write_bytes(b"data")
        elif any("import_videos.py" in str(c) for c in cmd):
            imported.extend(json.loads(Path(cmd[2]).read_text(encoding="utf-8")))
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(gcp_client.subprocess, "check_output", lambda cmd, text=True: json.dumps(state))
    monkeypatch.setattr(gcp_client.subprocess, "run", fake_run)
    dest = tmp_path / "myvideo.mp4"
    tf_dir = tmp_path / "tf"
    tf_dir.mkdir()
    assert gcp_client.main([
        "--project", "proj-1", "--remote-root", "/home/u/tubeforge",
        "download", "d" * 32, str(dest), "--import-into", str(tf_dir),
    ]) == 0
    assert imported[0]["path"] == str(dest)
    assert imported[0]["description_file"] == str(tmp_path / "myvideo_files" / "description.txt")
    assert "cover_file" not in imported[0]


def test_client_import_uses_docker_safe_relative_artifact_root(tmp_path, monkeypatch):
    state = {
        "status": "completed",
        "config": "config/longform-tech/demo-ep",
        "final": "data/longform-tech/demo-ep/final.mp4",
    }
    import_calls: list[tuple[list[str], Path | None]] = []

    def fake_run(cmd, check=False, cwd=None, **kwargs):
        if "scp" in cmd:
            Path(cmd[-1]).write_bytes(b"mp4")
        elif any("import_videos.py" in str(c) for c in cmd):
            import_calls.append((list(cmd), Path(cwd) if cwd else None))
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(gcp_client.subprocess, "check_output", lambda cmd, text=True: json.dumps(state))
    monkeypatch.setattr(gcp_client.subprocess, "run", fake_run)
    tf_dir = tmp_path / "tubeforge-dev"
    tf_dir.mkdir()
    assert gcp_client.main([
        "--project", "proj-1", "--remote-root", "/home/u/tubeforge",
        "download", "d" * 32, str(tmp_path / "bundle"), "--import-into", str(tf_dir),
    ]) == 0
    assert len(import_calls) == 1
    cmd, cwd = import_calls[0]
    assert cwd == tf_dir
    idx = cmd.index("--artifact-root")
    assert cmd[idx + 1] == "data/artifacts"


def test_wan_generate_cli_defaults_and_terraform_dual_profiles():
    from scripts.gcp import wan_generate

    args = wan_generate.parse_args(["--image", "start.png", "--prompt", "camera push in", "--out", "clip.mp4", "--local-only"])
    assert args.width == 704 and args.height == 1280 and args.frames == 121 and args.local_only is True

    tf_dir = Path(__file__).resolve().parents[1] / "deploy" / "gcp" / "terraform"
    for name in ("main.tf", "variables.tf", "vm_cpu.tf", "vm_gpu.tf", "startup.sh", "startup-gpu.sh", "terraform.tfvars.gpu.example"):
        assert (tf_dir / name).is_file(), f"Missing {name}"
    vars_text = (tf_dir / "variables.tf").read_text(encoding="utf-8")
    for var_name in ("enable_cpu_vm", "enable_gpu_vm", "gpu_zone", "gpu_provisioning_model", "gpu_max_run_seconds"):
        assert f'variable "{var_name}"' in vars_text

