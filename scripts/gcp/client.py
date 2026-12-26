#!/usr/bin/env python3
"""Submit, inspect, download, import, and manage GCP long-form render VM jobs over IAP SSH."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
_REMOTE_ROOT_RE = re.compile(r"^/[A-Za-z0-9_./-]+$")
_JOB_ID_RE = re.compile(r"^[0-9a-f]{32}$")


def _gcloud_bin() -> str:
    local = Path.home() / ".local" / "bin" / "gcloud"
    if local.is_file():
        return str(local)
    return "gcloud"


def _validate_remote_root(value: str) -> str:
    if not _REMOTE_ROOT_RE.fullmatch(value) or ".." in value.split("/"):
        raise ValueError("remote-root must be an absolute path without spaces or parent traversal")
    return value.rstrip("/")


def _validate_job_id(value: str) -> str:
    if not _JOB_ID_RE.fullmatch(value):
        raise ValueError("job ID must be 32 lowercase hexadecimal characters")
    return value


def _import_downloaded_bundle(final_mp4: Path, sidecar_dir: Path, config_rel: str, tubeforge_dir: Path) -> None:
    """Import the downloaded MP4 + thumbnail + description + timeline into local Generations DB."""
    spec_path = ROOT / config_rel / "spec.json"
    spec = json.loads(spec_path.read_text(encoding="utf-8")) if spec_path.is_file() else {}
    entry: dict[str, object] = {
        "path": str(final_mp4.resolve()),
        "title": spec.get("title") or final_mp4.stem,
        "language": (spec.get("language") or "en").split("-")[0],
        "notes": f"Rendered on GCP VM and imported via scripts/gcp/client.py ({config_rel}).",
    }
    for key, filename in (("description_file", "description.txt"), ("cover_file", "thumbnail.png"), ("timeline_file", "timeline.json")):
        candidate = sidecar_dir / filename
        if candidate.is_file():
            entry[key] = str(candidate.resolve())

    db_path = tubeforge_dir / "data" / "tubeforge.db"
    with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8", delete=False) as mf:
        json.dump([entry], mf, indent=2)
        manifest_path = Path(mf.name)
    try:
        env = os.environ.copy()
        env["PYTHONPATH"] = f"{ROOT}:{ROOT / 'src'}"
        # Run with cwd=tubeforge_dir and repo-relative --artifact-root data/artifacts
        # so the Docker web container (/app/data/artifacts/...) resolves stored paths.
        subprocess.run(
            [sys.executable, str(ROOT / "scripts/import_videos.py"), str(manifest_path),
             "--db", f"sqlite:///{db_path.resolve()}",
             "--artifact-root", "data/artifacts",
             "--base", str(final_mp4.parent.resolve())],
            cwd=tubeforge_dir, env=env, check=True,
        )
    finally:
        manifest_path.unlink(missing_ok=True)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--project", default=os.environ.get("TUBEFORGE_GCP_PROJECT", ""))
    p.add_argument("--zone", default=os.environ.get("TUBEFORGE_GCP_ZONE", "asia-south1-a"))
    p.add_argument("--instance", default=os.environ.get("TUBEFORGE_GCP_INSTANCE", "tubeforge-gpu"))
    p.add_argument("--remote-root", default=os.environ.get("TUBEFORGE_GCP_REMOTE_ROOT", ""),
                   help="absolute path to the VM checkout (no spaces)")
    p.add_argument("--gcs-bucket", default=os.environ.get("TUBEFORGE_GCP_BUCKET", ""),
                   help="default GCS bucket for render artifact backup")
    sub = p.add_subparsers(dest="action", required=True)

    sub.add_parser("vm-status", help="show VM state and machine type")
    sub.add_parser("start", help="start the GCP render VM")
    sub.add_parser("stop", help="stop the GCP render VM to stop compute billing")

    sync = sub.add_parser("sync-assets", help="copy a local config folder (and its art/ PNGs if present) to the VM")
    sync.add_argument("config", help="repository-relative config/longform-tech/<name>")

    submit = sub.add_parser("submit", help="start a background long-form render on the VM")
    submit.add_argument("config")
    submit.add_argument("--stages", required=True)
    submit.add_argument("--isolated", action="store_true")

    st = sub.add_parser("status", help="check job status JSON (detects crashed PIDs)")
    st.add_argument("job_id")

    lg = sub.add_parser("logs", help="tail render.log for a job")
    lg.add_argument("job_id")
    lg.add_argument("--lines", type=int, default=40)

    cn = sub.add_parser("cancel", help="terminate a running job on the VM")
    cn.add_argument("job_id")

    dl = sub.add_parser("download", help="download finished bundle (or single MP4) from the VM")
    dl.add_argument("job_id")
    dl.add_argument("destination", type=Path)
    dl.add_argument("--wait", action="store_true", help="poll until completed or failed")
    dl.add_argument("--poll-seconds", type=int, default=20)
    dl.add_argument("--stop-after-job", action="store_true",
                    help="stop the GCP VM after download (and optional import) succeeds")
    dl.add_argument("--import-into", type=Path, default=None,
                    help="local TubeForge checkout/dev directory (containing data/tubeforge.db) to import into Generations")
    return p


def main(argv: list[str] | None = None) -> int:
    p = build_parser()
    args = p.parse_args(argv)
    if not args.project:
        p.error("--project (or TUBEFORGE_GCP_PROJECT) is required")

    gcloud = _gcloud_bin()
    base = [gcloud, "compute"]
    zone_flags = ["--project", args.project, "--zone", args.zone]
    iap_flags = [*zone_flags, "--tunnel-through-iap"]

    try:
        if args.action == "vm-status":
            out = subprocess.check_output(
                base + ["instances", "describe", args.instance, *zone_flags,
                        "--format=value(status,machineType.basename(),zone.basename())"],
                text=True,
            ).strip()
            print(out)
            return 0
        if args.action == "start":
            subprocess.run(base + ["instances", "start", args.instance, *zone_flags], check=True)
            return 0
        if args.action == "stop":
            subprocess.run(base + ["instances", "stop", args.instance, *zone_flags], check=True)
            return 0

        if not args.remote_root:
            p.error("--remote-root (or TUBEFORGE_GCP_REMOTE_ROOT) is required for job commands")
        remote_root = _validate_remote_root(args.remote_root)
        python = f"{remote_root}/.venv/bin/python"
        helper = f"{remote_root}/scripts/gcp/longform_job.py"

        def remote(*parts: str) -> str:
            command = shlex.join([python, helper, *parts])
            return subprocess.check_output(base + ["ssh", args.instance, *iap_flags, "--command", command], text=True).strip()

        if args.action == "sync-assets":
            cfg = (ROOT / args.config).resolve()
            base_cfg = (ROOT / "config" / "longform-tech").resolve()
            if not cfg.is_relative_to(base_cfg) or not (cfg / "spec.json").is_file():
                raise ValueError("config must be a local config/longform-tech/<name> directory containing spec.json")
            slug = cfg.name
            remote_cfg = f"{remote_root}/config/longform-tech/{slug}"
            remote_art = f"{remote_root}/data/longform-tech/{slug}/art"
            subprocess.run(
                base + ["ssh", args.instance, *iap_flags, "--command",
                        f"mkdir -p {shlex.quote(remote_cfg)} {shlex.quote(remote_art)}"],
                check=True,
            )
            subprocess.run(
                base + ["scp", "--recurse", *iap_flags, str(cfg), f"{args.instance}:{remote_root}/config/longform-tech/"],
                check=True,
            )
            local_art = ROOT / "data" / "longform-tech" / slug / "art"
            if local_art.is_dir() and any(local_art.iterdir()):
                subprocess.run(
                    base + ["scp", "--recurse", *iap_flags, str(local_art), f"{args.instance}:{remote_root}/data/longform-tech/{slug}/"],
                    check=True,
                )
            print(f"Synced {args.config} (and art if present) to {args.instance}:{remote_root}")
            return 0

        if args.action == "submit":
            parts = ["submit", args.config, "--stages", args.stages]
            if args.isolated:
                parts.append("--isolated")
            if args.gcs_bucket:
                parts += ["--gcs-bucket", args.gcs_bucket]
            print(remote(*parts))
            return 0

        job_id = _validate_job_id(args.job_id)
        if args.action == "status":
            print(remote("status", job_id))
            return 0
        if args.action == "logs":
            print(remote("logs", job_id, "--lines", str(args.lines)))
            return 0
        if args.action == "cancel":
            print(remote("cancel", job_id))
            return 0

        # download
        while True:
            state = json.loads(remote("status", job_id))
            if state["status"] in ("failed", "completed", "crashed", "cancelled"):
                break
            if not args.wait:
                raise RuntimeError(f"job is {state['status']}; retry or use --wait")
            time.sleep(max(1, args.poll_seconds))
        if state["status"] != "completed" or not state.get("final"):
            raise RuntimeError(f"job did not produce a final MP4: {state}")

        dest: Path = args.destination
        single_mp4 = dest.suffix.lower() == ".mp4"
        if single_mp4:
            dest.parent.mkdir(parents=True, exist_ok=True)
            source = f"{args.instance}:{remote_root}/{state['final']}"
            subprocess.run(base + ["scp", *iap_flags, source, str(dest)], check=True)
            print(f"Downloaded to {dest}")
            final_mp4 = dest
            # Sidecars get their own folder so the import never picks up unrelated files beside the MP4.
            sidecar_dir = dest.with_name(f"{dest.stem}_files")
            if args.import_into is not None:
                sidecar_dir.mkdir(exist_ok=True)
                for key in ("thumbnail", "description", "timeline"):
                    rel = state.get(key)
                    if rel:
                        src = f"{args.instance}:{remote_root}/{rel}"
                        subprocess.run(base + ["scp", *iap_flags, src, str(sidecar_dir / Path(rel).name)], check=True)
        else:
            dest.mkdir(parents=True, exist_ok=True)
            for key in ("final", "thumbnail", "description", "timeline", "qa"):
                rel = state.get(key)
                if not rel:
                    continue
                src = f"{args.instance}:{remote_root}/{rel}"
                subprocess.run(base + ["scp", *iap_flags, src, str(dest / Path(rel).name)], check=True)
            print(f"Downloaded bundle to {dest}")
            final_mp4 = dest / Path(state["final"]).name
            sidecar_dir = dest

        if args.import_into is not None:
            _import_downloaded_bundle(final_mp4, sidecar_dir, state.get("config", ""), args.import_into)
            print(f"Imported into {args.import_into}")

        if state.get("gcs_error"):
            print(f"warning: the render succeeded but the bucket backup failed: {state['gcs_error']}", file=sys.stderr)

        if args.stop_after_job:
            subprocess.run(base + ["instances", "stop", args.instance, *zone_flags], check=True)
            print(f"Stopped VM {args.instance} after successful download.")
        return 0
    except (OSError, subprocess.CalledProcessError, ValueError, KeyError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
