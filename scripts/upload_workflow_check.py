#!/usr/bin/env python
"""Real recording -> interrupted upload -> restart -> render -> saved-word edit -> select, on an isolated stack.

    upload_workflow_check.py <video-with-speech.mp4> <out-dir>

Real: the HTTP upload routes (interruption, resume, repeated chunk, repeated finish), the restart (a second app on the same
database and storage), the leased worker, the clip engine render of the stored file, local Whisper words (faster-whisper),
the editor/revision/selection APIs, QA and FFmpeg. SUBSTITUTED and labelled: the moment selection is a *saved analysis*
(chosen by hand and stored as the engine's checkpoint), and the AI transport raises on any access. After the upload,
every non-loopback network connection raises, so a download would fail loudly. Writes evidence.json.
"""
import hashlib, json, os, socket, subprocess, sys, time
from argparse import Namespace
from pathlib import Path

repo = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(repo / "src"))
video, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(); out.mkdir(parents=True, exist_ok=True)
os.environ["TMPDIR"] = str(out / "tmp"); (out / "tmp").mkdir(exist_ok=True)
os.environ["TUBEFORGE_CLIP_UPLOAD_ROOT"] = str(out / "uploads")
import numpy as np
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from tubeforge.core import runtime_settings
runtime_settings._shared = runtime_settings.RuntimeSettings(out / "rs.json")
from tubeforge.api.app import create_app
from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings, WorkerConfig
from tubeforge.domain.states import JobState
from tubeforge.workers.service import WorkerService

sha = lambda b: hashlib.sha256(b).hexdigest()
evidence = {"source": str(video), "labels": "controlled recording: generated gameplay + real person speech; NOT creator footage; moment selection is a labelled SAVED ANALYSIS"}
database = out / "u.db"
cfg = Config(str(repo / "alembic.ini")); cfg.set_main_option("script_location", str(repo / "migrations")); cfg.cmd_opts = Namespace(x=[f"database_url=sqlite:///{database}"]); command.upgrade(cfg, "head")


def make_app():
    s = Settings(app=AppConfig(name="upload check", environment="test"), database=DatabaseConfig(url=f"sqlite:///{database}"), auth=AuthConfig(enabled=True))
    s.pipeline.source_clips.enabled = True; s.pipeline.voice.artifact_root = out / "artifacts"; s.pipeline.claude.enabled = True; s.pipeline.claude.socket_path = out / "claude.sock"
    return create_app(s)


class NoModel:
    def __getattr__(self, name): raise AssertionError(f"MODEL ACCESS ({name})")
    def __call__(self, *a, **k): raise AssertionError("MODEL CALL")


def login(app):
    c = TestClient(app)
    try: app.state.runtime.auth.create_admin("operator", "a-long-test-password")
    except Exception: pass
    assert c.post("/login", json={"username": "operator", "password": "a-long-test-password"}).status_code == 200
    c.headers["x-csrf-token"] = c.cookies["tubeforge_csrf"]; return c


app = make_app(); app.state.runtime.orchestrator.clip_runner.transport = NoModel(); client = login(app)
# 1) interrupted upload ---------------------------------------------------------------------------------------------------
data = video.read_bytes(); chunk = 2_000_000
start = client.post("/api/clip-uploads", json={"filename": "recording.mp4", "size_bytes": len(data), "chunk_bytes": chunk}); assert start.status_code == 201, start.text
session = start.json(); uid, total, chunk = session["id"], session["total_chunks"], session["chunk_bytes"]
put = lambda i, d=None: client.put(f"/api/clip-uploads/{uid}/parts/{i}", content=(d if d is not None else data[i * chunk:(i + 1) * chunk]), headers={"content-type": "application/octet-stream", "x-chunk-sha256": sha(d if d is not None else data[i * chunk:(i + 1) * chunk])})
for i in (0, 2): assert put(i).status_code == 200
partial = client.get(f"/api/clip-uploads/{uid}").json(); evidence["after_interruption"] = {"received": partial["received_parts"], "state": partial["state"]}
early = client.post(f"/api/clip-uploads/{uid}/finish", json={"clip_count": 2, "max_duration_seconds": 60, "captions_enabled": True}); evidence["early_finish_status"] = early.status_code
assert put(0).json()["duplicate"] is True                                              # a repeated chunk
conflict = put(1, bytes(len(data[chunk:2 * chunk]))); evidence["conflicting_bytes_status"] = conflict.status_code   # same size, different bytes for a missing part is fine; for a stored part it must conflict
for i in range(total):
    if i not in partial["received_parts"]: assert put(i).status_code == 200, i
conflict2 = put(0, bytes(len(data[:chunk]))); evidence["conflicting_stored_part_status"] = conflict2.status_code
opts = {"clip_count": 2, "max_duration_seconds": 60, "captions_enabled": True}
first = client.post(f"/api/clip-uploads/{uid}/finish", json=opts); second = client.post(f"/api/clip-uploads/{uid}/finish", json=opts)
assert first.status_code == 200 and second.status_code == 200 and first.json()["job_id"] == second.json()["job_id"], (first.text, second.text)
job_id = first.json()["job_id"]; stored = out / "uploads" / "sources" / f"{uid}.mp4"
evidence["upload"] = {"upload_id": uid, "job_id": job_id, "sha256": first.json()["sha256"], "bytes_equal": sha(stored.read_bytes()) == sha(data), "jobs_for_upload": len([j for j in app.state.runtime.jobs.list_recent(limit=50) if str(j.request.source_url).endswith(uid)])}
# 2) restart: a brand-new app and worker on the same database and storage ---------------------------------------------------------
del client, app
app = make_app(); runtime = app.state.runtime; runtime.orchestrator.clip_runner.transport = NoModel(); client = login(app)
evidence["after_restart_status"] = client.get(f"/api/clip-uploads/{uid}").json()["state"]
real_connect = socket.socket.connect
def guarded(self, address):
    if self.family == socket.AF_UNIX or (isinstance(address, tuple) and str(address[0]) in {"127.0.0.1", "::1", "localhost"}): return real_connect(self, address)
    raise AssertionError(f"NETWORK ACCESS to {address}")
socket.socket.connect = guarded
worker = WorkerService("upload-worker", runtime.jobs, runtime.orchestrator, WorkerConfig(lease_seconds=300, heartbeat_seconds=1, retry_base_seconds=1, retry_max_seconds=2))
# 3) real local transcription of the stored upload (saved words) and a labelled saved analysis -------------------------------------------
from faster_whisper import WhisperModel
import wave
wav = out / "speech.wav"; subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(stored), "-vn", "-ac", "1", "-ar", "16000", str(wav)], check=True)
with wave.open(str(wav)) as h: samples = np.frombuffer(h.readframes(h.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
t0 = time.time(); segs, _ = WhisperModel("base.en", device="cpu", compute_type="int8", local_files_only=True).transcribe(samples, word_timestamps=True)
words = [{"text": w.word.strip(), "start": round(w.start * 1000), "end": round(w.end * 1000)} for s in segs for w in s.words]; evidence["words"], evidence["whisper_seconds"] = len(words), round(time.time() - t0, 1)
transcript = {"version": 2, "words": words, "utterances": []}
stored.with_suffix(".transcript_cache.json").write_text(json.dumps(transcript))
try: worker.run_once(interrupt_after=JobState.SOURCE_ANALYZING)
except Exception as error: evidence["interrupted_for_saved_analysis"] = type(error).__name__
runner = runtime.orchestrator
job = runtime.jobs.get(job_id); work = runner._artifact_path(job_id, "clip-work"); params = runner._required_json(job_id, JobState.SOURCE_ACQUIRING, "clip_plan")
engine = runner.clip_runner._engine(work, params); request = runner.clip_runner.request(work, params); _, input_key = engine._keys(request)
segments = [{"start_time": "4.0", "end_time": "20.0", "hook_title": "First moment"}, {"start_time": "22.0", "end_time": "38.0", "hook_title": "Second moment"}]
engine.store.save_checkpoint(input_key, {"clip_analysis": {"video_path": str(stored), "segments": segments, "summary": "saved analysis (labelled)", "key_topics": []}, "transcript_data": transcript})
evidence["saved_analysis"] = "hand-chosen moments stored as the engine checkpoint; no selection call"
t0 = time.time(); states = []
while True:
    result = worker.run_once()
    if result is None: break
    states.append(result.state.value)
evidence["original_render"] = {"states": states, "seconds": round(time.time() - t0, 1), "job_state": runtime.jobs.get(job_id).state.value}
manifest = json.loads(Path(runtime.artifacts.get(job_id, JobState.CLIP_RENDERING, "clip_manifest").path).read_text())["clips"]
hashes = {c["name"]: c["checksum_sha256"] for c in manifest}; evidence["original_hashes"] = hashes
final = runtime.artifacts.get(job_id, JobState.FINAL_RENDERING, "final"); evidence["original_final_sha256"] = final.checksum_sha256 if final else None
thumb = lambda: (lambda a: a.checksum_sha256 if a else None)(runtime.artifacts.get(job_id, JobState.PUBLICATION_PREPARING, "thumbnail"))
evidence["thumbnail_before"] = thumb()
# 4) saved-word edit of clip two through the public editor, rendered by the worker ----------------------------------------------------
base = f"/api/clip-jobs/{job_id}/clips"
editor = client.post(f"{base}/clip_002/editor", json={}).json()
words_reply = client.get(f"{base}/clip_002/words", params={"start_us": editor["anchor_ranges_us"][0][0], "end_us": editor["anchor_ranges_us"][0][1]}).json()["words"]
evidence["editor_words"] = len(words_reply)
chosen = words_reply[1]["start_us"] if len(words_reply) > 2 else editor["anchor_ranges_us"][0][0] + 1_000_000
edit = {"ranges": [{"start_us": chosen, "end_us": editor["anchor_ranges_us"][0][1]}], "hook_title": "Trimmed by saved words", "captions": True, "caption_template": "default", "framing": "auto"}
reply = client.post(f"{base}/clip_002/revisions", json={"expected_base_checksum": editor["base_checksum"], "base_revision_id": editor["base_revision_id"], "edit": edit}); assert reply.status_code == 201, reply.text
rid = reply.json()["id"]
t0 = time.time(); states = []
while True:
    result = worker.run_once()
    if result is None: break
    states.append(result.state.value)
status = client.get(f"{base}/clip_002/revisions").json(); rev = next(r for r in status["revisions"] if r["id"] == rid)
art = runtime.artifacts.get(rid, JobState.CLIP_RENDERING, "clip_revision_" + rid)
evidence["revision"] = {"id": rid, "states": states, "seconds": round(time.time() - t0, 1), "state": rev["state"], "checksum": rev["checksum_sha256"], "video": art.path if art else None, "failure": rev.get("failure_message")}
assert rev["state"] == "ready", evidence["revision"]
sel = client.post(f"{base}/clip_002/revisions/{rid}/select", json={"expected_base_checksum": status["base_checksum"], "base_revision_id": status["base_revision_id"], "expected_selection_id": status.get("selection_id"), "expected_revision_checksum": rev["checksum_sha256"]})
evidence["selection"] = {"status": sel.status_code, **(sel.json() if sel.status_code < 500 else {})}
states = []
while True:
    result = worker.run_once()
    if result is None: break
    states.append(result.state.value)
evidence["after_selection"] = {"states": states, "source_job_state": runtime.jobs.get(job_id).state.value, "thumbnail_after": thumb(), "thumbnail_changed": thumb() != evidence["thumbnail_before"]}
manifest2 = json.loads(Path(runtime.artifacts.get(job_id, JobState.CLIP_RENDERING, "clip_manifest").path).read_text())["clips"]
evidence["sibling_clip_unchanged"] = {c["name"]: c["checksum_sha256"] == hashes[c["name"]] for c in manifest2}
evidence["original_clip_two_file_unchanged"] = sha(Path(next(c["path"] for c in manifest if c["name"] == "clip_002")).read_bytes()) == hashes["clip_002"]
evidence["network_and_model"] = "no non-loopback connection and no model access occurred (either would have raised)"
(out / "evidence.json").write_text(json.dumps(evidence, indent=2, default=str)); print(json.dumps(evidence, indent=2, default=str)[:5000])
