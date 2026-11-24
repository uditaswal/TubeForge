"""Real encoded media exercises the source-clip QA profile."""
import hashlib
import os
import subprocess
from pathlib import Path

import pytest

from tubeforge.pipeline import clip_quality


@pytest.fixture(scope="module")
def encoded_clip(tmp_path_factory):
    from tubeforge.clips.media.common import LOUDNORM_FILTER
    path = tmp_path_factory.mktemp("clip-qa") / "final.mp4"
    subprocess.run([
        "ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=navy:s=1080x1920:r=30:d=4",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=4", "-af", LOUDNORM_FILTER,
        "-c:v", "libx264", "-preset", "ultrafast", "-threads", "1", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-shortest", str(path),
    ], check=True, timeout=60)
    return path


def validate(path, **overrides):
    return clip_quality.validate(path, min_seconds=overrides.get("min_seconds", 3),
                                 max_seconds=5, timeout_seconds=60, sync_tolerance_ms=250)


def test_valid_clip_measures_encoded_audio_and_full_decode(encoded_clip):
    report = validate(encoded_clip)
    assert report["passed"], report
    assert report["profile"] == "source-clip-v1"
    assert report["final_checksum_sha256"] == hashlib.sha256(encoded_clip.read_bytes()).hexdigest()
    assert -15 <= report["media"]["loudness"]["input_i"] <= -13
    assert any(item["code"] == "clip_decode" for item in report["findings"])


def test_duration_bound_is_enforced(encoded_clip):
    report = validate(encoded_clip, min_seconds=5)
    assert not report["passed"]
    assert any(item["code"] == "clip_duration" and item["severity"] == "error" for item in report["findings"])


def test_truncated_clip_is_rejected(encoded_clip, tmp_path):
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(encoded_clip.read_bytes()[:100])
    assert not validate(broken)["passed"]


@pytest.mark.parametrize("case", ["dimensions", "no_audio", "quiet"])
def test_wrong_geometry_missing_audio_and_quiet_mix_fail(encoded_clip, tmp_path, case):
    output = tmp_path / (case + ".mp4")
    command = ["ffmpeg", "-v", "error", "-y", "-i", str(encoded_clip)]
    if case == "dimensions":
        command += ["-vf", "scale=540:960", "-c:v", "libx264", "-preset", "ultrafast", "-threads", "1", "-c:a", "copy"]
    elif case == "no_audio":
        command += ["-c:v", "copy", "-an"]
    else:
        command += ["-c:v", "copy", "-af", "volume=0.1", "-c:a", "aac"]
    subprocess.run(command + [str(output)], check=True, timeout=60)
    report = validate(output)
    assert not report["passed"], report
    code = {"dimensions": "clip_geometry", "no_audio": "clip_streams", "quiet": "clip_loudness"}[case]
    assert any(item["code"] == code and item["severity"] == "error" for item in report["findings"])


def test_runtime_overrides_reach_quality_inputs(monkeypatch):
    class Values:
        def value(self, key, default):
            return {"clips.qa_timeout_seconds": 41, "clips.qa_sync_tolerance_ms": 90,
                    "clips.qa_min_seconds": 4}.get(key, default)
    monkeypatch.setattr(clip_quality.runtime_settings, "shared", lambda: Values())
    assert clip_quality.options({"max_clip_seconds": 45}) == {
        "min_seconds": 4, "max_seconds": 45, "timeout_seconds": 41, "sync_tolerance_ms": 90,
    }


def test_worker_replaces_legacy_qa_and_rechecks_changed_settings(encoded_clip, monkeypatch):
    from types import SimpleNamespace
    from tubeforge.pipeline.orchestrator import PipelineOrchestrator
    digest = hashlib.sha256(encoded_clip.read_bytes()).hexdigest()
    docs = {"quality_report": {"passed": True, "final_checksum_sha256": digest},
            "clip_plan": {"max_clip_seconds": 5}}
    pipeline = object.__new__(PipelineOrchestrator)
    pipeline.voice_config = SimpleNamespace(ffmpeg_executable="ffmpeg", ffprobe_executable="ffprobe")
    monkeypatch.setattr(pipeline, "_required_artifact", lambda *args: SimpleNamespace(path=str(encoded_clip), checksum_sha256=digest))
    monkeypatch.setattr(pipeline, "_load_json_artifact", lambda jid, stage, name: docs.get(name))
    monkeypatch.setattr(pipeline, "_reference_package", lambda job: None)
    monkeypatch.setattr(pipeline, "_replace_json", lambda jid, stage, name, value: docs.update({name: value}))
    pipeline.events = SimpleNamespace(append=lambda *args, **kwargs: None)
    overrides = {}
    values = SimpleNamespace(value=lambda key, default: overrides.get(key, default))
    monkeypatch.setattr(clip_quality.runtime_settings, "shared", lambda: values)
    original = clip_quality.validate
    seen = []

    def spy(*args, **kwargs):
        seen.append(kwargs)
        return original(*args, **kwargs)

    monkeypatch.setattr(clip_quality, "validate", spy)
    job = SimpleNamespace(id="clip", request=SimpleNamespace(production_mode="source_clip"))
    pipeline._quality_gate(job)
    assert docs["quality_report"]["profile"] == "source-clip-v1"
    pipeline._quality_gate(job)
    assert len(seen) == 1
    overrides["clips.qa_sync_tolerance_ms"] = 100
    pipeline._quality_gate(job)
    assert len(seen) == 2
    assert seen[-1]["sync_tolerance_ms"] == 100


def test_missing_file_and_cancellation_are_explicit(encoded_clip, tmp_path):
    from tubeforge.rendering.loudness import LoudnessCancelled
    assert not validate(tmp_path / "missing.mp4")["passed"]
    with pytest.raises(LoudnessCancelled):
        clip_quality.validate(encoded_clip, min_seconds=3, max_seconds=5,
                              timeout_seconds=60, sync_tolerance_ms=250, cancelled=lambda: True)


@pytest.mark.parametrize("case", ["sync", "peak"])
def test_sync_drift_and_excessive_true_peak_fail(encoded_clip, tmp_path, case):
    output = tmp_path / (case + ".mp4")
    if case == "sync":
        command = ["ffmpeg", "-v", "error", "-y", "-i", str(encoded_clip), "-itsoffset", "0.5",
                   "-i", str(encoded_clip), "-map", "0:v:0", "-map", "1:a:0", "-c", "copy", str(output)]
    else:
        command = ["ffmpeg", "-v", "error", "-y", "-i", str(encoded_clip), "-c:v", "copy",
                   "-af", "volume=8", "-c:a", "aac", str(output)]
    subprocess.run(command, check=True, timeout=60)
    report = validate(output)
    code = "clip_sync" if case == "sync" else "clip_true_peak"
    assert not report["passed"], report
    assert any(item["code"] == code and item["severity"] == "error" for item in report["findings"])


def test_registered_settings_can_be_saved_and_reach_qa(monkeypatch, tmp_path):
    from tubeforge.core.runtime_settings import RuntimeSettings
    from tubeforge.core.config import Settings, AppConfig, DatabaseConfig
    settings = Settings(app=AppConfig(name="QA settings", environment="test"),
                        database=DatabaseConfig(url="sqlite:///" + str(tmp_path / "unused.db")))
    store = RuntimeSettings(tmp_path / "settings.json")
    store.update("clips.qa_min_seconds", 4, "operator", settings)
    store.update("clips.qa_timeout_seconds", 60, "operator", settings)
    store.update("clips.qa_sync_tolerance_ms", 100, "operator", settings)
    monkeypatch.setattr(clip_quality.runtime_settings, "shared", lambda: store)
    assert clip_quality.options({"max_clip_seconds": 45}) == {
        "min_seconds": 4, "max_seconds": 45, "timeout_seconds": 60, "sync_tolerance_ms": 100,
    }


@pytest.mark.skipif(os.environ.get("TUBEFORGE_CLIP_QA_BROWSER") != "1", reason="opt-in Chromium smoke")
def test_quality_settings_are_editable_in_signed_in_browser(tmp_path, monkeypatch):
    import socket
    import threading
    import time
    import uvicorn
    from playwright.sync_api import sync_playwright
    from tubeforge.api.app import create_app
    from tubeforge.core import runtime_settings
    from tubeforge.core.config import Settings, AppConfig, AuthConfig, DatabaseConfig
    from tubeforge.db.models import Base
    store = runtime_settings.RuntimeSettings(tmp_path / "runtime.json")
    monkeypatch.setattr(runtime_settings, "_shared", store)
    settings = Settings(app=AppConfig(name="Clip QA settings", environment="test"),
                        database=DatabaseConfig(url="sqlite:///" + str(tmp_path / "settings.db")),
                        auth=AuthConfig(enabled=True))
    app = create_app(settings)
    Base.metadata.create_all(app.state.database.engine)
    app.state.runtime.auth.create_admin("reviewer", "test-only-qa-settings-password")
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not server.started and time.monotonic() < deadline:
        time.sleep(.05)
    assert server.started
    evidence = Path("artifacts/review/clip-qa/settings-browser")
    evidence.mkdir(parents=True, exist_ok=True)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path="/usr/bin/chromium", headless=True,
                                         args=["--no-sandbox", "--disable-dev-shm-usage"])
            for index, width in enumerate([390, 768, 1440]):
                context = browser.new_context(viewport={"width": width, "height": 1000})
                base = "http://127.0.0.1:" + str(listener.getsockname()[1])
                assert context.request.post(base + "/login", data={
                    "username": "reviewer", "password": "test-only-qa-settings-password"}).ok
                page = context.new_page()
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(base + "/settings")
                row = page.locator('.setting[data-key="clips.qa_timeout_seconds"]')
                row.locator("input").fill(str(60 + index * 10))
                row.get_by_role("button", name="Save", exact=True).click()
                row.get_by_text("Changed from default", exact=True).wait_for()
                assert clip_quality.options({"max_clip_seconds": 60})["timeout_seconds"] == 60 + index * 10
                row.scroll_into_view_if_needed()
                assert not page.evaluate("document.documentElement.scrollWidth > innerWidth")
                assert not errors, errors
                page.screenshot(path=str(evidence / (str(width) + ".png")))
                context.close()
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10)
