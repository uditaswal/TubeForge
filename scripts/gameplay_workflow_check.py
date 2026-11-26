#!/usr/bin/env python
"""Isolated end-to-end check of the gameplay layout on a retained source (not part of the test suite).

    gameplay_workflow_check.py <composite.mp4> <out-dir> [camera|none]

Everything runs in <out-dir> (own SQLite DB, artifact root, source cache): the real API, the real leased worker, the
real clip engine (source restore, render, QA) and real FFmpeg. Only two things are substituted, both read-only inputs:
the source "download" returns <composite.mp4> and the saved words come from a local faster-whisper pass over its
audio. The AI transport raises on ANY access, so a model call anywhere fails loudly. Writes evidence.json.
"""
import hashlib, json, os, sys, time
from argparse import Namespace
from pathlib import Path

root_repo = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root_repo / "src"))
composite, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
out.mkdir(parents=True, exist_ok=True)
os.environ["TMPDIR"] = str(out / "tmp"); (out / "tmp").mkdir(exist_ok=True)

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from tubeforge.core import runtime_settings
runtime_settings._shared = runtime_settings.RuntimeSettings(out / "runtime-settings.json")
from tubeforge.api.app import create_app
from tubeforge.clips import revision_source
from tubeforge.clips.youtube_source import build_time_map, save_time_map
from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings, WorkerConfig
from tubeforge.db.repositories import Artifact
from tubeforge.domain.states import JobState
from tubeforge.workers.service import WorkerService

import subprocess

def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def sh(*args, **kw): return subprocess.run([str(a) for a in args], check=True, **kw)

evidence = {"source": str(composite), "labels": "controlled composite: generated gameplay + real person crop; NOT creator footage"}
OFFSET = 100.0                      # the source "video" is the middle of a longer one: source seconds 100..140
VIDEO_ID = "gpcheck00001"
database = out / "check.db"
cfg = Config(str(root_repo / "alembic.ini")); cfg.set_main_option("script_location", str(root_repo / "migrations")); cfg.cmd_opts = Namespace(x=[f"database_url=sqlite:///{database}"])
command.upgrade(cfg, "head")
settings = Settings(app=AppConfig(name="gameplay check", environment="test"), database=DatabaseConfig(url=f"sqlite:///{database}"), auth=AuthConfig(enabled=True))
settings.pipeline.source_clips.enabled = True
settings.pipeline.voice.artifact_root = out / "artifacts"
settings.pipeline.claude.enabled = True
settings.pipeline.claude.socket_path = out / "claude.sock"
app = create_app(settings)
runtime = app.state.runtime
root = Path(settings.pipeline.voice.artifact_root); root.mkdir(parents=True, exist_ok=True)

class NoModel:
    def __getattr__(self, name): raise AssertionError(f"MODEL ACCESS ({name}) during a saved-clip edit")
    def __call__(self, *a, **k): raise AssertionError("MODEL CALL during a saved-clip edit")
runtime.orchestrator.clip_runner.transport = NoModel()

# --- saved source: retained cache entry, time-mapped restore, saved words ------------------------------------------------------
cache = out / "cache" / "clips-source" / VIDEO_ID; cache.mkdir(parents=True, exist_ok=True)
retained = cache / "full.mp4"; retained.unlink(missing_ok=True)
# the retained full source is indexed by SOURCE time: pad the composite with OFFSET seconds of black in front of it
sh("ffmpeg", "-v", "error", "-y", "-i", composite, "-vf", f"tpad=start_duration={OFFSET}:color=black", "-af", f"adelay={int(OFFSET*1000)}|{int(OFFSET*1000)}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-g", "30", "-pix_fmt", "yuv420p", "-c:a", "aac", retained)
(cache / "manifest.json").write_text(json.dumps({"full": "full.mp4"}))
restored_source = out / "restore-source.mp4"; restored_source.unlink(missing_ok=True); os.link(composite, restored_source)
save_time_map(restored_source, build_time_map([(OFFSET, OFFSET + 40.0)]))
revision_source.materialize_clip_source = lambda *a, **k: restored_source
from faster_whisper import WhisperModel
audio = out / "speech.wav"; sh("ffmpeg", "-v", "error", "-y", "-i", composite, "-vn", "-ac", "1", "-ar", "16000", audio)
import wave, numpy as np
with wave.open(str(audio)) as handle: samples = np.frombuffer(handle.readframes(handle.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
segments, _ = WhisperModel("base.en", device="cpu", compute_type="int8").transcribe(samples, word_timestamps=True)
words = [{"text": w.word.strip(), "start": round((w.start + OFFSET) * 1000), "end": round((w.end + OFFSET) * 1000)} for s in segments for w in s.words]
evidence["saved_words"] = len(words)
type(runtime.orchestrator.clip_runner).revision_transcript = lambda self, work, params, source_id: {"version": 2, "words": words, "utterances": []}

# --- the source job as the clips pipeline leaves it ---------------------------------------------------------------------------
client = TestClient(app)
runtime.auth.create_admin("gameplay", "a-long-test-password")
assert client.post("/login", json={"username": "gameplay", "password": "a-long-test-password"}).status_code == 200
client.headers["x-csrf-token"] = client.cookies["tubeforge_csrf"]
created = client.post("/api/clip-jobs", json={"source_url": f"https://www.youtube.com/watch?v={VIDEO_ID}", "clip_count": 2}).json()
job_id = created["id"]; folder = root / job_id; folder.mkdir(parents=True, exist_ok=True)
def save(stage, name, path):
    runtime.artifacts.save(Artifact(job_id, stage, name, str(path), sha(path), {})); return sha(path)
meta = folder / "source_metadata.json"; meta.write_text(json.dumps({"id": VIDEO_ID, "url": f"https://www.youtube.com/watch?v={VIDEO_ID}", "title": "Gameplay check", "duration_seconds": 1000.0}))
save(JobState.SOURCE_INSPECTING, "source_metadata", meta)
params = runtime.orchestrator._clip_params(runtime.jobs.get(job_id)); params["source_window"] = [OFFSET - 5, OFFSET + 45]; params["source_trimmed"] = False
plan = folder / "clip_plan.json"; plan.write_text(json.dumps(params)); save(JobState.SOURCE_ACQUIRING, "clip_plan", plan)
entries = []
for index, (a, b) in enumerate([(104.0, 126.0), (112.0, 136.0)], start=1):
    name = f"clip_{index:03d}"; clip = folder / f"{name}.mp4"
    sh("ffmpeg", "-v", "error", "-y", "-ss", str(a - OFFSET), "-t", str(b - a), "-i", composite, "-vf", "crop=ih*9/16:ih,scale=1080:1920", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac", clip)
    digest = save(JobState.CLIP_RENDERING, name, clip)
    entries.append({"name": name, "path": str(clip), "checksum_sha256": digest, "candidate": {"start_time": f"{a:.3f}", "end_time": f"{b:.3f}", "hook_title": f"Original clip {index}"}})
manifest = folder / "clip_manifest.json"; manifest.write_text(json.dumps({"clips": entries})); save(JobState.CLIP_RENDERING, "clip_manifest", manifest)
final = folder / "final.mp4"; final.write_bytes(Path(entries[0]["path"]).read_bytes()); save(JobState.FINAL_RENDERING, "final", final)
runtime.jobs.update_state(job_id, JobState.PUBLICATION_APPROVAL_REQUIRED)
hashes_before = {"final": sha(final), "clip_001": entries[0]["checksum_sha256"], "clip_002": entries[1]["checksum_sha256"]}
evidence["original_hashes"] = hashes_before

worker = WorkerService("gp-worker", runtime.jobs, runtime.orchestrator, WorkerConfig(lease_seconds=300, heartbeat_seconds=1, retry_base_seconds=1, retry_max_seconds=2))
base = f"/api/clip-jobs/{job_id}/clips"

def drain(label, interrupt=None):
    started = time.time(); states = []
    while True:
        try:
            result = worker.run_once(interrupt_after=interrupt) if interrupt else worker.run_once()
        except Exception as error:
            states.append(type(error).__name__); evidence.setdefault("interruptions", []).append({label: type(error).__name__})
            interrupt = None; continue
        if result is None: break
        states.append(result.state.value)
    return {"states": states, "seconds": round(time.time() - started, 1)}

def render(name, spec, label, interrupt_once=False):
    editor = client.post(f"{base}/{name}/editor", json={}).json()
    ranges = editor["initial_edit"]["ranges"] if editor.get("initial_edit") else [{"start_us": a, "end_us": b} for a, b in editor["anchor_ranges_us"]]
    body = {"expected_base_checksum": editor["base_checksum"], "base_revision_id": editor["base_revision_id"],
            "edit": {"ranges": ranges, "hook_title": "Clutch round", "captions": True, "caption_template": "default", "framing": "gameplay", "framing_spec": spec,
                     **({"caption_language": "english", "caption_source_language": "en"} if os.environ.get("CAPTION_EN") and label == "revision_clip_one" else {})}}
    reply = client.post(f"{base}/{name}/revisions", json=body)
    assert reply.status_code == 201, reply.text
    rid = reply.json()["id"]
    repeat = client.post(f"{base}/{name}/revisions", json=body)
    evidence.setdefault(label, {})["repeat_admission"] = {"status": repeat.status_code, "same_id": repeat.json().get("id") == rid}
    run = drain(label, interrupt=JobState.CLIP_RENDERING if interrupt_once else None)
    if interrupt_once:
        run["resumed"] = drain(label + "-resume")
    status = client.get(f"{base}/{name}/revisions").json()
    revision = next(r for r in status["revisions"] if r["id"] == rid)
    artifact = runtime.artifacts.get(rid, JobState.CLIP_RENDERING, "clip_revision_" + rid)
    evidence[label].update(revision_id=rid, run=run, state=revision["state"], job_state=revision["job_state"], checksum=revision["checksum_sha256"], video=artifact.path if artifact else None, spec=spec)
    return rid, revision, status, editor

# --- 1) clip two: detect on the retained source, accept the proposal, render ----------------------------------------------------
t0 = time.time()
frame = client.get(f"{base}/clip_002/source-frame", params={"t_us": int(124 * 1e6)})
evidence["source_frame"] = {"status": frame.status_code, "bytes": len(frame.content), "size": [frame.headers.get("x-source-width"), frame.headers.get("x-source-height")]}
(out / "source-frame.jpg").write_bytes(frame.content)
client.post(f"{base}/clip_002/editor", json={})
detection = client.post(f"{base}/clip_002/camera-detection", json={"ranges_us": [[int(112 * 1e6), int(136 * 1e6)]]})
evidence["detection_clip_two"] = {"status": detection.status_code, "seconds": round(time.time() - t0, 1), **detection.json()}
proposal = detection.json().get("camera")
mode = sys.argv[3] if len(sys.argv) > 3 else "camera"
spec = {"camera": proposal, "hide_camera_in_gameplay": True} if (proposal and mode == "camera") else {"hide_camera_in_gameplay": True}
rid2, rev2, status2, editor2 = render("clip_002", spec, "revision_clip_two")
# --- 2) selection through the existing explicit path; thumbnail + approval are the source job's own steps -----------------------------
selected = client.post(f"{base}/clip_002/revisions/{rid2}/select", json={"expected_base_checksum": status2["base_checksum"], "base_revision_id": status2["base_revision_id"], "expected_selection_id": status2.get("selection_id"), "expected_revision_checksum": rev2["checksum_sha256"]})
evidence["selection_clip_two"] = {"status": selected.status_code, **(selected.json() if selected.status_code < 500 else {})}
evidence["after_selection_drain"] = drain("selection")
src_after = runtime.jobs.get(job_id)
evidence["source_state_after_selection"] = src_after.state.value
evidence["approval_required_again"] = src_after.state.value in {"publication_approval_required", "final_ready", "publication_preparing"}
# --- 3) clip one: no-camera layout, interrupted once and resumed ---------------------------------------------------------------
rid1, rev1, status1, _ = render("clip_001", {"hide_camera_in_gameplay": True}, "revision_clip_one", interrupt_once=True)
evidence["sibling_and_original_hashes_after"] = {"final_registered_now": sha(runtime.artifacts.get(job_id, JobState.FINAL_RENDERING, "final").path), "clip_001": sha(entries[0]["path"]), "clip_002": sha(entries[1]["path"]), "original_final_file": sha(final) if final.exists() else None}
(out / "evidence.json").write_text(json.dumps(evidence, indent=2, default=str))
print(json.dumps({k: v for k, v in evidence.items() if k not in {"detection_clip_two"}}, indent=2, default=str)[:6000])
print("detection:", evidence["detection_clip_two"]["outcome"], evidence["detection_clip_two"]["camera"], evidence["detection_clip_two"]["confidence"])
