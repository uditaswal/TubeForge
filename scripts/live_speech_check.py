#!/usr/bin/env python
"""Real local speech trigger on real spoken audio (not a stand-in). Not part of the test suite.

    live_speech_check.py <video-with-speech> <offset-seconds> <out-dir> [seconds]

The speech is a stretch of a locally cached interview (real people, not a scripted fixture). It is cut into 2-second
MPEG-TS segments exactly as the recorder stores them, then the real AnalysisWorker + FasterWhisperTranscriber (an
already-installed local model, nothing downloaded) look for a phrase chosen from what was actually said. The phrase time is
checked against an independent second transcription of a short window around it.
"""
import json, os, subprocess, sys, time
from pathlib import Path
repo = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(repo / "src"))
src, offset, out = sys.argv[1], sys.argv[2], Path(sys.argv[3]).resolve()
seconds = int(sys.argv[4]) if len(sys.argv) > 4 else 70
out.mkdir(parents=True, exist_ok=True); os.environ["TMPDIR"] = str(out); os.environ["TUBEFORGE_LIVE_FIXTURES"] = str(out)
import numpy as np
from tubeforge.core.config import DatabaseConfig
from tubeforge.db.models import Base
from tubeforge.db.session import create_database
from tubeforge.live_clips import analysis as A
from tubeforge.live_clips.creators import CreatorStore
from tubeforge.live_clips.limits import LiveLimits
from tubeforge.live_clips.store import LiveStore

LIMITS = LiveLimits(buffer_seconds=600, max_buffer_bytes=10**9, segment_seconds=2, max_capture_seconds=60, max_recordings=2, retention_seconds=3600, min_free_bytes=0,
                    reconnect_attempts=3, moment_before_seconds=6, moment_after_seconds=4, auto_min_gap_seconds=30, auto_max_per_hour=3,
                    analysis_backlog_seconds=600, analysis_budget_seconds=40, phrase_window_seconds=20, phrase_max_minutes_per_hour=60)
A.current_limits = lambda: LIMITS
import tubeforge.live_clips.store as S; S.current_limits = lambda: LIMITS
evidence = {"note": "real interview speech, local faster-whisper; segments cut like the recorder's", "source_offset": float(offset), "seconds": seconds}
database = create_database(DatabaseConfig(url=f"sqlite:///{out / 'speech.db'}")); Base.metadata.create_all(database.engine)
store = LiveStore(database.session_factory, out / "live", clock=lambda: 3_000_000.0)
transcriber = A.FasterWhisperTranscriber()
ok, why = transcriber.available(); evidence["transcriber"] = {"available": ok, "reason": why, "installed_models": [n for n, _ in A.installed_whisper_models()]}
assert ok, why
# 1) ground truth: transcribe the whole stretch once, pick a distinctive phrase and when it was said
wav = out / "speech.wav"
subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", offset, "-t", str(seconds), "-i", src, "-vn", "-ac", "1", "-ar", "16000", str(wav)], check=True)
samples = A.decode_audio("ffmpeg", wav)
t0 = time.time(); words = transcriber.transcribe(samples, 0.0); evidence["whole_pass_seconds"] = round(time.time() - t0, 1)
evidence["words"] = len(words)
candidates = [w for w in words if len(w.text.strip(" .,!?")) >= 7 and 10 <= w.start <= seconds - 25]
assert candidates, "no distinctive word found"
target = candidates[len(candidates) // 2]; phrase = target.text.strip(" .,!?'\"-").lower()
evidence["phrase"], evidence["phrase_time_whole_pass"] = phrase, round(target.start, 2)
# 2) the recorder's view: 2 s TS segments with a video stream
seg_dir = store.recording_dir("0" * 32); seg_dir.mkdir(parents=True, exist_ok=True)
subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", offset, "-t", str(seconds), "-i", src, "-vf", "scale=320:180", "-c:v", "libx264", "-preset", "veryfast", "-g", "50", "-c:a", "aac",
                "-f", "segment", "-segment_time", "2", "-segment_format", "mpegts", "-reset_timestamps", "1", str(out / "seg-%06d.ts")], check=True)
creators = CreatorStore(database.session_factory, store)
creator = creators.create("u1", "Speech check", "fixture:speech", prefs={"auto": {"phrases": {"enabled": True, "list": [phrase]}}})
view = store.create_recording("u1", "fixture:speech", "fixture", "Speech check", creator_id=creator["id"], origin="monitor", limits=LIMITS)
rid = view["id"]; directory = store.recording_dir(rid); directory.mkdir(parents=True, exist_ok=True)
claim = store.claim_recordings("r", 30)[0]
files = sorted(out.glob("seg-*.ts"))
for seq, f in enumerate(files):
    f.rename(directory / f"seg-{seq:06d}.ts")
    assert store.register_segment(claim, "r", seq=seq, filename=f"seg-{seq:06d}.ts", start_offset=seq * 2.0, duration=2.0, size_bytes=(directory / f"seg-{seq:06d}.ts").stat().st_size)
store.fenced(claim, "r", state="recording", run_wall_start=store.clock() - len(files) * 2.0, run_media_base=0.0)
worker = A.AnalysisWorker(store, transcriber=transcriber)
t0 = time.time(); ticks = 0
while ticks < 80:
    worker.tick(); ticks += 1
    rec = store.get("u1", rid)
    if rec["analysis"].get("counts", {}).get("stored", {}).get("captured") or (ticks > 3 and rec["analysis"]["lag_seconds"] == 0 and store.trigger_counts(rid)):
        pass
    with database.session_factory() as db:
        from tubeforge.db.live_clips import LiveRecordingRecord
        if db.get(LiveRecordingRecord, rid).analyzed_seq >= len(files) - 1:
            worker.tick(); break
evidence["analysis_seconds"], evidence["ticks"] = round(time.time() - t0, 1), ticks
evidence["triggers_while_recording"] = store.trigger_counts(rid)          # the post-roll hold keeps late moments pending while the stream is live
store.fenced(claim, "r", state="stopped")                                  # the stream ends: pending moments are settled and the last audio is flushed
for _ in range(6):
    worker.tick()
evidence["triggers"] = store.trigger_counts(rid)
caps = store.list_captures("u1", rid)
evidence["captures"] = [{k: c[k] for k in ("trigger", "reason", "start_offset", "end_offset", "state")} for c in caps]
evidence["status"] = store.get("u1", rid)["analysis"]
# 3) independent check: a fresh transcription of a window around the claimed time must contain the phrase near that time
if caps:
    a = max(0.0, caps[0]["start_offset"]); window = samples[int(a * 16000): int((caps[0]["end_offset"]) * 16000)]
    again = transcriber.transcribe(window, a)
    hits = [w for w in again if w.text.strip(" .,!?'\"-").lower() == phrase]
    evidence["independent_check"] = {"phrase_in_captured_interval": bool(hits), "times": [round(w.start, 2) for w in hits]}
(out / "evidence.json").write_text(json.dumps(evidence, indent=2, default=str)); print(json.dumps(evidence, indent=2, default=str)[:3500])
