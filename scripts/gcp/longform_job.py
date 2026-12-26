#!/usr/bin/env python3
"""Run the existing long-form renderer in the background on a GCP render VM.

Supports resumable per-slug workspaces (automatically reusing pre-copied artwork,
voice caches, alignment, and rendered segments), per-workspace flock locking,
crash/stale-PID detection, automatic thumbnail generation, and optional GCS
artifact backup via the VM's service account.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import signal
import shutil
import subprocess
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[2]
JOBS = ROOT / "data" / "gcp-jobs"
STAGES = {"check", "art", "voice", "align", "frames", "audio", "mux", "describe", "quizzes"}
_BUCKET_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,61}[a-z0-9]$")
BUNDLE_FILES = ("final.mp4", "thumbnail.png", "description.txt", "timeline.json", "qa.json", "audio-report.json")


def save(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def config_path(value: str) -> Path:
    base = (ROOT / "config" / "longform-tech").resolve()
    path = (ROOT / value).resolve()
    if not path.is_relative_to(base) or not (path / "spec.json").is_file():
        raise ValueError("config must be a long-form config directory containing spec.json")
    return path


def job_path(job_id: str) -> Path:
    if uuid.UUID(job_id).hex != job_id:
        raise ValueError("invalid job ID")
    return JOBS / job_id


def validate_bucket(bucket: str) -> str:
    cleaned = bucket.removeprefix("gs://").strip("/")
    if not _BUCKET_RE.fullmatch(cleaned):
        raise ValueError(f"invalid GCS bucket name: {bucket!r}")
    return cleaned


def load_dotenv(path: Path, env: dict[str, str]) -> None:
    """Load KEY=VALUE pairs from .env into env without overwriting existing vars or printing secrets."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in env:
            env[key] = val


def find_music_root(spec_path: Path, root: Path) -> Path | None:
    """Locate the directory containing the spec's first declared music track, if present."""
    try:
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    tracks = spec.get("music") or []
    first_file = tracks[0].get("file") if tracks and isinstance(tracks[0], dict) else None
    music_dir = root / "data" / "music"
    if first_file and music_dir.is_dir():
        for match in music_dir.rglob(first_file):
            if match.is_file():
                return match.parent
    if music_dir.is_dir():
        return music_dir
    return None


def resolve_workdir(config: Path, job: Path, *, isolated: bool) -> Path:
    if isolated:
        return job / "output"
    return ROOT / "data" / "longform-tech" / config.name


def pid_alive(pid: int | None) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def read_status(job: Path) -> dict:
    status_file = job / "status.json"
    state = json.loads(status_file.read_text(encoding="utf-8"))
    if state.get("status") in ("starting", "running"):
        pid = state.get("pid")
        # Give a freshly submitted process a brief grace window before flagging missing PID
        age = time.time() - float(state.get("submitted_at", 0))
        if pid is not None and not pid_alive(pid):
            state["status"] = "crashed"
            state["error"] = f"worker process (pid {pid}) is no longer running"
            save(status_file, state)
        elif pid is None and age > 30:
            state["status"] = "crashed"
            state["error"] = "worker never recorded a PID within 30s"
            save(status_file, state)
    return state


def sync_to_gcs(workdir: Path, slug: str, job_id: str, bucket: str, log) -> str:
    bucket = validate_bucket(bucket)
    prefix = f"gs://{bucket}/renders/{slug}/{job_id}"
    gcloud = shutil.which("gcloud") or "/usr/bin/gcloud"
    uploaded = []
    for name in BUNDLE_FILES:
        src = workdir / name
        if src.is_file():
            cmd = [gcloud, "storage", "cp", str(src), f"{prefix}/{name}"]
            res = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, check=False)
            if res.returncode != 0:
                raise RuntimeError(f"GCS upload failed for {name} (exit {res.returncode})")
            uploaded.append(name)
    if not uploaded:
        raise RuntimeError(f"no bundle artifacts found in {workdir} to upload to {prefix}")
    return prefix


def collect_artifacts(workdir: Path) -> dict[str, str | None]:
    def rel(name: str) -> str | None:
        p = workdir / name
        return str(p.relative_to(ROOT)) if p.is_file() else None

    return {
        "final": rel("final.mp4"),
        "thumbnail": rel("thumbnail.png"),
        "description": rel("description.txt"),
        "timeline": rel("timeline.json"),
        "qa": rel("qa.json"),
    }


def run(job: Path, config: Path, stages: str, *, isolated: bool = False, gcs_bucket: str = "") -> int:
    status = job / "status.json"
    workdir = resolve_workdir(config, job, isolated=isolated)
    workdir.mkdir(parents=True, exist_ok=True)
    lock_path = workdir / ".gcp-job.lock"
    lock_fd = lock_path.open("w", encoding="utf-8")
    try:
        fcntl.flock(lock_fd.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock_fd.close()
        state = {
            "id": job.name,
            "status": "failed",
            "config": str(config.relative_to(ROOT)),
            "workdir": str(workdir.relative_to(ROOT)),
            "stages": stages,
            "error": f"another render is already active in {workdir.relative_to(ROOT)}",
            "finished_at": time.time(),
        }
        save(status, state)
        return 1

    state = {
        "id": job.name,
        "status": "running",
        "pid": os.getpid(),
        "config": str(config.relative_to(ROOT)),
        "workdir": str(workdir.relative_to(ROOT)),
        "stages": stages,
        "isolated": isolated,
        "started_at": time.time(),
    }
    save(status, state)

    env = os.environ.copy()
    load_dotenv(ROOT / ".env", env)
    env["PYTHONPATH"] = f"{ROOT}:{ROOT / 'src'}"
    tmp_dir = ROOT / "data" / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    env["TMPDIR"] = str(tmp_dir)

    cmd = [sys.executable, str(ROOT / "scripts/longform_tech/make.py"), str(config),
           str(workdir), "--stages", stages]
    art_dir = workdir / "art"
    if art_dir.is_dir():
        cmd += ["--art", str(art_dir)]
    music_root = find_music_root(config / "spec.json", ROOT)
    if music_root is not None:
        cmd += ["--music-root", str(music_root)]

    stage_list = stages.split(",")
    try:
        with (job / "render.log").open("a", encoding="utf-8") as log:
            log.write(f"[gcp-job] workdir={workdir} art={art_dir if art_dir.is_dir() else 'none'} music={music_root}\n")
            log.flush()
            result = subprocess.run(cmd, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, check=False)
            final = workdir / "final.mp4"
            ok = result.returncode == 0 and ("mux" not in stage_list or final.is_file())
            if ok and "mux" in stage_list:
                thumb_script = ROOT / "scripts/longform_tech/thumbnail.py"
                if thumb_script.is_file():
                    t_res = subprocess.run(
                        [sys.executable, str(thumb_script), str(config), str(workdir / "thumbnail.png")],
                        cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, check=False,
                    )
                    if t_res.returncode != 0:
                        log.write(f"[gcp-job] warning: thumbnail.py exited {t_res.returncode}\n")
            gcs_uri = gcs_error = None
            if ok and gcs_bucket and "mux" in stage_list:
                # A failed backup must not turn a finished render into a failed job.
                try:
                    gcs_uri = sync_to_gcs(workdir, config.name, job.name, gcs_bucket, log)
                except (OSError, RuntimeError, ValueError) as exc:
                    gcs_error = str(exc)
                    log.write(f"[gcp-job] warning: backup failed: {gcs_error}\n")
        state.update(
            status="completed" if ok else "failed",
            exit_code=result.returncode,
            finished_at=time.time(),
            gcs_uri=gcs_uri,
            gcs_error=gcs_error,
            **collect_artifacts(workdir),
        )
        if result.returncode == 0 and not ok:
            state["error"] = "mux requested but final.mp4 was not produced"
    except Exception as exc:
        state.update(status="failed", error=str(exc), finished_at=time.time())
    finally:
        try:
            fcntl.flock(lock_fd.fileno(), fcntl.LOCK_UN)
        finally:
            lock_fd.close()
    save(status, state)
    return 0 if state["status"] == "completed" else 1


def cancel_job(job: Path) -> dict:
    state = read_status(job)
    pid = state.get("pid")
    if state.get("status") not in ("starting", "running"):
        return state
    if pid_alive(pid):
        try:
            os.killpg(os.getpgid(pid), signal.SIGTERM)
        except OSError:
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass
    state.update(status="cancelled", finished_at=time.time())
    save(job / "status.json", state)
    return state


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    submit = subs.add_parser("submit")
    submit.add_argument("config", help="repository-relative config/longform-tech/<name>")
    submit.add_argument("--stages", required=True, help="comma-separated renderer stages; voice can incur charges")
    submit.add_argument("--isolated", action="store_true", help="render into fresh data/gcp-jobs/<id>/output instead of reusing data/longform-tech/<slug>")
    submit.add_argument("--gcs-bucket", default="", help="optional GCS bucket name to upload finished bundle artifacts")

    status = subs.add_parser("status")
    status.add_argument("job_id")

    logs = subs.add_parser("logs")
    logs.add_argument("job_id")
    logs.add_argument("--lines", type=int, default=40)

    cancel = subs.add_parser("cancel")
    cancel.add_argument("job_id")

    internal = subs.add_parser("_run")
    internal.add_argument("job_id")
    internal.add_argument("config")
    internal.add_argument("stages")
    internal.add_argument("--isolated", action="store_true")
    internal.add_argument("--gcs-bucket", default="")

    args = parser.parse_args()
    try:
        if args.command == "status":
            print(json.dumps(read_status(job_path(args.job_id)), indent=2))
            return 0
        if args.command == "logs":
            log_file = job_path(args.job_id) / "render.log"
            if not log_file.is_file():
                return 0
            tail = log_file.read_text(encoding="utf-8", errors="replace").splitlines()[-max(1, args.lines):]
            print("\n".join(tail))
            return 0
        if args.command == "cancel":
            print(json.dumps(cancel_job(job_path(args.job_id)), indent=2))
            return 0
        config = config_path(args.config)
        stages = args.stages.split(",")
        if not stages or any(stage not in STAGES for stage in stages) or len(stages) != len(set(stages)):
            raise ValueError("stages must be a comma-separated list of distinct supported stages")
        bucket = validate_bucket(args.gcs_bucket) if args.gcs_bucket else ""
        if args.command == "_run":
            return run(job_path(args.job_id), config, args.stages, isolated=args.isolated, gcs_bucket=bucket)
        job = job_path(uuid.uuid4().hex)
        job.mkdir(parents=True, exist_ok=False)
        workdir = resolve_workdir(config, job, isolated=args.isolated)
        save(job / "status.json", {
            "id": job.name,
            "status": "starting",
            "config": args.config,
            "workdir": str(workdir.relative_to(ROOT)),
            "stages": args.stages,
            "isolated": args.isolated,
            "submitted_at": time.time(),
        })
        cmd = [sys.executable, str(Path(__file__).resolve()), "_run", job.name,
               str(config.relative_to(ROOT)), args.stages]
        if args.isolated:
            cmd.append("--isolated")
        if bucket:
            cmd += ["--gcs-bucket", bucket]
        try:
            with (job / "launcher.log").open("a", encoding="utf-8") as log:
                subprocess.Popen(cmd, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                 start_new_session=True, close_fds=True)
        except OSError as exc:
            save(job / "status.json", {"id": job.name, "status": "failed", "error": str(exc)})
            raise
        print(job.name)
        return 0
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
