"""Unit & API tests for Vertex Gemini TTS (TUBEFORGE_VERTEX_VEO_KEY) and automatic production telemetry."""
from __future__ import annotations

import base64
import json
from pathlib import Path

from fastapi.testclient import TestClient

from tubeforge.api.app import create_app
from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings
from tubeforge.db.models import Base
from tubeforge.db.session import create_database
from tubeforge.db.telemetry import TelemetryRepository, sync_telemetry_file_to_db
from tubeforge.pipeline import telemetry as tel
from tubeforge.providers.voice import google_tts as gtts


def test_vertex_gemini_tts_wraps_pcm_tracks_tokens_and_caches(tmp_path, monkeypatch):
    monkeypatch.setenv("TUBEFORGE_VERTEX_VEO_KEY", "test-vertex-secret-key-123")
    monkeypatch.setenv("TUBEFORGE_VERTEX_VEO_PROJECT", "demo-proj")
    monkeypatch.setenv("TUBEFORGE_VERTEX_VEO_LOCATION", "us-central1")

    calls = []
    pcm = b"\x00\x01" * 2400  # 0.1s of 16-bit mono PCM @ 24 kHz

    def fake_transport(url, headers, body, timeout):
        calls.append((url, headers, json.loads(body.decode("utf-8"))))
        resp = {
            "candidates": [{
                "content": {
                    "parts": [{"inlineData": {"mimeType": "audio/L16;codec=pcm;rate=24000", "data": base64.b64encode(pcm).decode()}}]
                }
            }],
            "usageMetadata": {"promptTokenCount": 14, "candidatesTokenCount": 82, "totalTokenCount": 96},
        }
        return 200, json.dumps(resp).encode("utf-8")

    client = gtts.GoogleTtsClient(tmp_path, transport=fake_transport, cap=lambda: 100_000)
    r1 = client.synthesize_vertex_gemini("Check FP32 and AI RAM usage.", voice="en-US-Chirp3-HD-Charon", language_code="en-US")
    assert not r1.cached
    assert r1.wav[:4] == b"RIFF"
    assert r1.input_tokens == 14 and r1.output_tokens == 82
    assert r1.audio_seconds == 0.1
    assert r1.provider_model == "gemini-2.5-flash-tts"
    assert len(calls) == 1
    assert "us-central1-aiplatform.googleapis.com" in calls[0][0]
    assert calls[0][1]["x-goog-api-key"] == "test-vertex-secret-key-123"
    # Verify English tech abbreviation spacing happened on AI
    sent_text = calls[0][2]["contents"][0]["parts"][0]["text"]
    assert "A I" in sent_text
    assert calls[0][2]["generationConfig"]["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"] == "Charon"

    # Second identical call hits cache (zero transport calls, zero billed tokens)
    r2 = client.synthesize_vertex_gemini("Check FP32 and AI RAM usage.", voice="Charon", language_code="en-US")
    assert r2.cached
    assert r2.input_tokens == 0 and r2.output_tokens == 0
    assert len(calls) == 1


def test_run_tracker_persists_json_db_and_telemetry_api(tmp_path):
    db_path = tmp_path / "tubeforge.db"
    db_url = f"sqlite:///{db_path}"
    db = create_database(DatabaseConfig(url=db_url))
    Base.metadata.create_all(db.engine)

    work = tmp_path / "work"
    tracker = tel.RunTracker(work, slug="dsa-day03", title="DSA Day 3: Bits", pipeline="longform-tech", db_url=db_url)
    with tracker.step("voice", provider="vertex-gemini-tts", model="gemini-2.5-flash-tts") as st:
        st.input_tokens = 12_000
        st.output_tokens = 50_000
        st.audio_seconds = 1920.0
        st.estimated_cost_usd, st.cost_basis = tel.estimate_voice_cost(
            model="gemini-2.5-flash-tts", input_tokens=st.input_tokens, output_tokens=st.output_tokens,
        )
    tracker.record_external_step(
        "art",
        provider="image-generator",
        model="nano-banana",
        duration_s=18.5,
        images_count=4,
        estimated_cost_usd=0.16,
        cost_basis="est: $0.04/img",
    )
    tracker.finish("completed")

    assert (work / "telemetry.json").is_file()
    linked = sync_telemetry_file_to_db(work / "telemetry.json", db.session_factory, job_id="job-abc-123")
    assert linked == tracker.data["id"]

    repo = TelemetryRepository(db.session_factory)
    summary = repo.summary()
    assert summary["total_runs"] == 1
    assert summary["total_images"] == 4
    assert summary["total_input_tokens"] == 12_000
    assert summary["total_output_tokens"] == 50_000
    assert summary["total_cost_usd"] > 0.60

    run = repo.get_run(tracker.data["id"])
    assert run is not None and run["job_id"] == "job-abc-123"
    assert len(run["steps"]) == 2
    db.dispose()

    # Also test live FastAPI /telemetry page and /api/telemetry/* routes
    settings = Settings(app=AppConfig(name="TubeForge telemetry test", environment="test"), database=DatabaseConfig(url=db_url), auth=AuthConfig(enabled=False))
    app = create_app(settings=settings)
    client = TestClient(app)
    r_html = client.get("/telemetry")
    assert r_html.status_code == 200 and "Production Costs &amp; Timing" in r_html.text
    r_sum = client.get("/api/telemetry/summary")
    assert r_sum.status_code == 200 and r_sum.json()["total_runs"] == 1
    r_runs = client.get("/api/telemetry/runs?pipeline=longform-tech")
    assert r_runs.status_code == 200 and len(r_runs.json()["runs"]) == 1
    r_one = client.get(f"/api/telemetry/runs/{tracker.data['id']}")
    assert r_one.status_code == 200 and r_one.json()["slug"] == "dsa-day03"
