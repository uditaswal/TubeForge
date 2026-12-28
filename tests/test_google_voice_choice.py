"""Google voice as a choice: the connector (free key check, voice list), the per-video source and voice, and the worker really using it."""
import json
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer

import numpy as np
import pytest
from fastapi.testclient import TestClient

from tests.test_google_tts import KEY, app, fake  # noqa: F401  (fixtures: a signed-in Settings app and a local stand-in for Google)
from tubeforge.api.app import DASHBOARD_HTML, create_app
from tubeforge.batch_plans import BatchShort, parse_batch
from tubeforge.core import runtime_settings as rs
from tubeforge.core.config import AppConfig, DatabaseConfig, Settings
from tubeforge.domain.contracts import ContentRequest, SourceReference, generation_request_content, generation_request_key_payload
from tubeforge.providers.voice import google_tts as g
from tubeforge.scheduling.batch_requests import build_kahani_request


@pytest.fixture(autouse=True)
def _local_fallback_on(monkeypatch):
    """These tests describe the fallback path; the default (off) is tested on its own."""
    monkeypatch.setattr(g, "local_fallback_allowed", lambda: True)


SOURCE = SourceReference(source_id="s1", url="https://example.org/a", title="A", excerpt="x")


def request(**extra):
    return ContentRequest(topic="Kahani", angle="a", target_duration_seconds=50, audience="general", language="hi", prompt_version="m6-content-kahani-v1", sources=(SOURCE,), **extra)


def kokoro(text, voice):
    return np.zeros(100, np.float32), 24000


def listing(status=200, voices=None):
    voices = [{"name": "hi-IN-Neural2-A", "ssmlGender": "FEMALE", "naturalSampleRateHertz": 24000}, {"name": "hi-IN-Neural2-B", "ssmlGender": "MALE"}] if voices is None else voices
    seen = []

    def transport(url, headers, body, timeout):
        seen.append({"url": url, "headers": headers, "body": body})
        return status, json.dumps({"voices": voices} if status == 200 else {"error": {"message": f"denied {headers.get('x-goog-api-key')}"}}).encode()
    transport.seen = seen
    return transport


# --- the voice list ------------------------------------------------------------------------------------------------------

def test_the_voice_list_has_thirty_unique_voices_with_gender_only_where_google_documents_it():
    names = [name for name, _ in g.GEMINI_VOICES]
    assert len(names) == 30 and len(set(names)) == 30
    genders = dict(g.GEMINI_VOICES)
    assert genders["Algenib"] == "male" and genders["Sulafat"] == "female" and genders["Charon"] is None and genders["Schedar"] is None   # unlabelled stays unlabelled
    assert all(name in names for name in g.AUDITION_FIRST) and "Schedar" in g.AUDITION_FIRST                                          # the saved default is on the list to audition
    options = g.voice_options()
    assert len(options["voices"]) == 30 and any(v["audition_first"] for v in options["voices"]) and "Nothing here says how a voice sounds" in options["note"]


# --- the connector: a free key check -------------------------------------------------------------------------------------

def test_checking_the_key_lists_voices_and_costs_nothing(tmp_path):
    transport = listing()
    client = g.GoogleTtsClient(tmp_path / "g", api_key=lambda: KEY, transport=transport, clock=lambda: datetime(2026, 12, 4, tzinfo=UTC), cap=lambda: 1000)
    result = client.check("hi-IN")
    assert result == {"ok": True, "language": "hi-IN", "voices": 2, "sample": ["hi-IN-Neural2-A", "hi-IN-Neural2-B"]}
    call = transport.seen[0]
    assert call["url"] == g.VOICES_ENDPOINT + "?languageCode=hi-IN" and call["body"] == b"" and call["headers"] == {"x-goog-api-key": KEY}   # a GET with the key in the header only
    assert client.usage()["month_characters"] == 0 and not (tmp_path / "g" / "ledger.jsonl").exists()                                       # nothing counted, nothing billed
    assert client.list_voices()[1] == {"name": "hi-IN-Neural2-B", "gender": "male", "rate": None}


def test_a_bad_key_or_missing_key_says_why_and_never_shows_the_key(tmp_path):
    none = g.GoogleTtsClient(tmp_path / "g", api_key=lambda: None, transport=listing())
    with pytest.raises(g.GoogleTtsKeyMissing, match="GOOGLE_TTS_API_KEY is not set"):
        none.check()
    refused = g.GoogleTtsClient(tmp_path / "g", api_key=lambda: KEY, transport=listing(status=403))
    with pytest.raises(g.GoogleTtsError) as error:
        refused.check()
    assert "HTTP 403" in str(error.value) and "Text-to-Speech API enabled" in str(error.value) and KEY not in str(error.value) and "[key]" in str(error.value)
    with pytest.raises(g.GoogleTtsError, match="hi-IN"):
        refused.list_voices("not a language")
    weird = g.GoogleTtsClient(tmp_path / "g", api_key=lambda: KEY, transport=lambda *a: (200, b"{not json"))
    with pytest.raises(Exception):
        weird.check()


def test_the_real_http_transport_sends_a_get_when_there_is_no_body():
    seen = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            seen["method"], seen["path"], seen["key"] = "GET", self.path, self.headers.get("x-goog-api-key")
            body = json.dumps({"voices": [{"name": "hi-IN-Wavenet-A", "ssmlGender": "FEMALE"}]}).encode()
            self.send_response(200)
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass
    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        status, payload = g.urllib_transport(f"http://127.0.0.1:{server.server_port}/v1/voices?languageCode=hi-IN", {"x-goog-api-key": KEY}, b"", 5)
    finally:
        server.shutdown()
        server.server_close()
    assert status == 200 and json.loads(payload)["voices"][0]["name"] == "hi-IN-Wavenet-A" and seen == {"method": "GET", "path": "/v1/voices?languageCode=hi-IN", "key": KEY}


# --- choosing the narrator for a video -----------------------------------------------------------------------------------

def store_with(tmp_path, **config):
    store = g.ConfigStore(tmp_path / "google-tts.json")
    store.save(g.VoiceConfig(**config), "test")
    return store


def test_a_video_picks_local_google_or_follows_settings(tmp_path, monkeypatch):
    for name in (g.GEMINI_SA_ENV, g.GEMINI_KEY_ENV, g.GEMINI_LEGACY_FALLBACK_ENV):
        monkeypatch.delenv(name, raising=False)                                              # Gemini has its own credential; start from none
    settings_store = rs.RuntimeSettings(tmp_path / "runtime-settings.json")
    monkeypatch.setattr(rs, "_shared", settings_store)
    keyed = g.GoogleTtsClient(tmp_path / "g", api_key=lambda: KEY, transport=listing())
    unkeyed = g.GoogleTtsClient(tmp_path / "g", api_key=lambda: None, transport=listing())
    store = store_with(tmp_path, voice_name="Schedar")
    assert g.kahani_voice(kokoro, None, None, client=keyed, store=store) is kokoro                      # nothing chosen, Settings off: the free local voice
    assert g.kahani_voice(kokoro, "local", "Charon", client=keyed, store=store) is kokoro               # an explicit local choice ignores the voice name
    chosen = g.kahani_voice(kokoro, "google", "Charon", client=keyed, store=store)
    assert isinstance(chosen, g.KahaniTts) and chosen.config.voice_name == "Charon" and chosen.fallback is kokoro
    assert g.kahani_voice(kokoro, "google", None, client=keyed, store=store).config.voice_name == "Schedar"   # no voice named: the one saved in Settings
    with pytest.raises(g.GoogleTtsKeyMissing, match="asks for the Google Gemini voice"):                       # asked for outright, no key: say so instead of sounding like Kokoro
        g.kahani_voice(kokoro, "google", None, client=unkeyed, store=store)
    from tubeforge.core.config import AuthConfig
    cfg = Settings(app=AppConfig(name="t", environment="test"), database=DatabaseConfig(url=f"sqlite:///{tmp_path / 's.db'}"), auth=AuthConfig(enabled=True))
    settings_store.update("google_tts.enabled", True, "test", cfg)
    assert isinstance(g.kahani_voice(kokoro, None, None, client=keyed, store=store), g.KahaniTts)     # Settings on: Google is the default
    default = g.kahani_voice(kokoro, None, None, client=unkeyed, store=store)
    assert isinstance(default, g.KahaniTts)                                                              # a Settings-wide default falls back per sentence, with a note
    default("वाक्य।", "hf_beta")
    assert default.fallback_sentences == 1 and "GOOGLE_TTS_API_KEY is not set" in default.notes[0]
    assert g.kahani_voice(kokoro, "local", None, client=keyed, store=store) is kokoro                    # and a video can still choose the free voice


def test_what_google_did_is_summarised_for_the_audio_provenance(tmp_path):
    tts = g.KahaniTts(g.GoogleTtsClient(tmp_path / "g", api_key=lambda: None, transport=listing()), g.VoiceConfig(voice_name="Charon"), kokoro)
    tts("वाक्य।", "hf_beta")
    summary = tts.summary()
    assert summary["source"] == "local" and summary["voice"] == "Charon" and summary["fallback_sentences"] == 1 and summary["google_sentences"] == 0
    assert KEY not in json.dumps(summary) and summary["prompt"] == g.STORYTELLER_PROMPT


def test_the_choice_is_recorded_in_a_produced_shorts_audio_provenance(tmp_path):
    import shutil
    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg is required")
    from tests.test_kahani_pipeline import FIXTURE, SOURCES, fake_tts, small_stub
    from tubeforge.pipeline import kahani_short
    from tubeforge.rendering.kahani.schema import KahaniPlan

    class Recording:
        google_sentences = 0
        def __call__(self, text, voice):
            return fake_tts(text, voice)
        def summary(self):
            return {"source": "local", "voice": "Charon", "fallback_sentences": 3, "google_sentences": 0, "notes": ["x"]}
    plan = KahaniPlan.model_validate(json.loads(FIXTURE.read_text(encoding="utf-8")))
    out = kahani_short.produce(plan, tmp_path / "v", sources=SOURCES, tts=Recording(), renderer=small_stub, width=270, height=480)
    assert json.loads(out.audio_provenance.read_text())["voice"]["voice"] == "Charon"


# --- the request and every way of starting a video ---------------------------------------------------------------------

def test_unset_voice_choices_are_invisible_to_writers_and_cache_keys():
    plain, chosen = request(), request(voice_source="google", google_voice="Charon")
    assert "voice_source" not in plain.model_dump() and "google_voice" not in plain.model_dump_json()
    assert chosen.model_dump(mode="json")["voice_source"] == "google" and chosen.model_dump(mode="json")["google_voice"] == "Charon"
    assert ContentRequest.model_validate_json(chosen.model_dump_json()).google_voice == "Charon"
    for item in (plain, chosen):
        sent = generation_request_content(item).model_dump(mode="json")
        assert "voice_source" not in sent and "google_voice" not in sent and "voice_source" not in generation_request_key_payload(item)
    assert generation_request_key_payload(plain) == generation_request_key_payload(chosen)
    for bad in ({"voice_source": "cloud"}, {"google_voice": "not a voice!"}, {"google_voice": "../../etc"}):
        with pytest.raises(ValueError):
            request(**bad)


BATCH_MD = """# Batch

## Short one
```yaml
id: one
title: One
concept: A story
profile: kahani
{lines}
```
"""


def test_a_batch_markdown_short_chooses_the_narrator(tmp_path):
    settings = Settings(app=AppConfig(name="test", environment="test"), database=DatabaseConfig(url=f"sqlite:///{tmp_path / 'test.db'}"),
                        pipeline={"video_generation": {"default_preset": "shorts", "presets": {"shorts": {"aspect_ratio": "9:16", "duration_seconds": 60}}}})
    short = parse_batch(BATCH_MD.format(lines="voice_source: google\ngoogle_voice: Algenib")).shorts[0]
    assert (short.voice_source, short.google_voice) == ("google", "Algenib")
    built = build_kahani_request(short, settings)
    assert (built.voice_source, built.google_voice) == ("google", "Algenib")
    assert build_kahani_request(parse_batch(BATCH_MD.format(lines="")).shorts[0], settings).voice_source is None
    assert "voice_source" not in BatchShort(id="x", title="X", concept="Y").model_dump(mode="json")             # existing shorts keep their identity


def test_the_studio_form_offers_source_and_voice_and_the_api_stores_them(tmp_path):
    for text in ('name="voice_source"', "My default (Settings)", "Local voice (free)", "Google voice (paid, needs the key)", 'name="google_voice"', "Audition first", "All voices"):
        assert text in DASHBOARD_HTML
    assert DASHBOARD_HTML.count('<option value="Charon">Charon</option>') == 1 and '<option value="Algenib">Algenib (male)</option>' in DASHBOARD_HTML
    assert 'name="google_voice" disabled' in DASHBOARD_HTML                                                      # off until Google is the chosen source
    from tests.test_api_workflow import _migrate
    from tubeforge.core.config import VideoPresetConfig
    database = tmp_path / "studio.db"
    _migrate(database)
    settings = Settings(app=AppConfig(name="test", environment="test"), database=DatabaseConfig(url=f"sqlite:///{database}"))
    settings.pipeline.video_generation.presets["shorts"] = VideoPresetConfig(duration_seconds=45, minimum_duration_seconds=30, maximum_duration_seconds=120, aspect_ratio="9:16")
    with TestClient(create_app(settings)) as client:
        page = client.get("/").text
        assert "voice_source:d.get('voice_source')||null" in page and "google_voice:d.get('voice_source')==='google'" in page
        body = {"title": "Sanjeevani", "notes": ["Hanuman and the mountain"], "preset": "shorts", "duration_seconds": 45}
        default = client.post("/api/videos", json=body)
        google = client.post("/api/videos", json={**body, "title": "Two", "voice_source": "google", "google_voice": "Charon"})
        local = client.post("/api/videos", json={**body, "title": "Three", "voice_source": "local"})
        bad = client.post("/api/videos", json={**body, "title": "Four", "voice_source": "cloud"})
        bad_voice = client.post("/api/videos", json={**body, "title": "Five", "voice_source": "google", "google_voice": "bad voice!"})
        assert default.status_code == google.status_code == local.status_code == 201 and bad.status_code == bad_voice.status_code == 422
        jobs = client.app.state.runtime.jobs
        assert jobs.get(default.json()["id"]).request.voice_source is None
        assert (jobs.get(google.json()["id"]).request.voice_source, jobs.get(google.json()["id"]).request.google_voice) == ("google", "Charon")
        assert jobs.get(local.json()["id"]).request.voice_source == "local"


# --- the Settings page ---------------------------------------------------------------------------------------------------

def test_settings_lists_the_voices_and_checks_the_key_for_free(app, monkeypatch):
    voices = app.get("/api/google-tts/voices").json()
    assert len(voices["voices"]) == 30 and voices["voices"][2]["name"] == "Algenib" and voices["voices"][2]["gender"] == "male"
    page = app.get("/settings").text
    assert 'id="gVoices"' in page and '<option value="Charon">Charon</option>' in page and "Check key (free)" in page and "Audition these first" in page and "Algenib, Alnilam" in page
    refused = app.post("/api/google-tts/check", json={})
    assert refused.status_code == 409 and "GOOGLE_TTS_API_KEY is not set" in refused.json()["detail"]
    monkeypatch.setenv("GOOGLE_TTS_API_KEY", KEY)
    transport = listing()
    monkeypatch.setattr(g, "urllib_transport", transport)
    ok = app.post("/api/google-tts/check", json={"language_code": "hi-IN"})
    assert ok.status_code == 200 and ok.json()["voices"] == 2 and transport.seen[0]["url"].endswith("languageCode=hi-IN")
    assert KEY not in ok.text and app.get("/api/google-tts").json()["usage"]["month_characters"] == 0
    monkeypatch.setattr(g, "urllib_transport", listing(status=403))
    denied = app.post("/api/google-tts/check", json={})
    assert denied.status_code == 502 and "Text-to-Speech API enabled" in denied.json()["detail"] and KEY not in denied.text
    assert app.post("/api/google-tts/check", json={"language_code": "nope"}).status_code == 422


# --- the worker and the producer really use it ---------------------------------------------------------------------------

def make_producer(tmp_path, monkeypatch, *, key):
    """A Kahani producer with every heavy part replaced, recording what ``produce`` is handed."""
    from contextlib import nullcontext
    from pathlib import Path
    from types import SimpleNamespace
    from tubeforge.pipeline import kahani_local, kahani_short
    seen = {}
    producer = kahani_local.KahaniLocalProducer(SimpleNamespace(model_path=tmp_path / "k.onnx", voices_path=tmp_path / "v.bin", kahani_hindi_pronunciation=False), SimpleNamespace(alignment_model_path=None), ffmpeg="ffmpeg")
    producer.preflight = lambda: (Path("model"), 2, 600, "hyperframes", "/node")
    monkeypatch.setattr(kahani_short, "kokoro_hindi_tts", lambda model, voices, speed=None, hindi_pronunciation=False: (seen.__setitem__("speed", speed), kokoro)[1])
    monkeypatch.setattr(kahani_local.alignment, "WhisperLineAligner", lambda *a, **k: object())
    monkeypatch.setattr(kahani_local.hyperframes_renderer, "HyperFramesRenderer", lambda **k: object())
    monkeypatch.setattr(kahani_local, "browser_environment", lambda: nullcontext({}))
    monkeypatch.setattr(kahani_short, "produce", lambda plan, folder, **options: seen.update(options))
    monkeypatch.setattr(g, "default_root", lambda: tmp_path / "g")
    monkeypatch.setattr(g, "default_config_path", lambda: tmp_path / "google-tts.json")
    if key:
        monkeypatch.setenv("GOOGLE_TTS_API_KEY", KEY)
        monkeypatch.setenv(g.GEMINI_KEY_ENV, KEY)
    else:
        for name in ("GOOGLE_TTS_API_KEY", g.GEMINI_SA_ENV, g.GEMINI_KEY_ENV, g.GEMINI_LEGACY_FALLBACK_ENV):
            monkeypatch.delenv(name, raising=False)
    return producer, seen


def test_the_producer_builds_the_narrator_the_video_asked_for(tmp_path, monkeypatch):
    from pathlib import Path
    store = rs.RuntimeSettings(tmp_path / "runtime-settings.json")
    monkeypatch.setattr(rs, "_shared", store)
    producer, seen = make_producer(tmp_path, monkeypatch, key=True)
    run = lambda **options: producer(None, [], Path(tmp_path / "out"), lambda: False, **options)
    run()
    assert seen["tts"] is kokoro and seen["speed"] == 1.2                                  # nothing chosen: free local voice, at the reel delivery's pace
    run(voice_source="google", google_voice="Charon", audio_delivery="standard")
    assert isinstance(seen["tts"], g.KahaniTts) and seen["tts"].config.voice_name == "Charon" and seen["tts"].fallback is kokoro and seen["speed"] == 1.08
    run(voice_source="local", google_voice="Charon")
    assert seen["tts"] is kokoro


def test_a_video_that_asks_for_google_without_a_key_fails_with_the_reason(tmp_path, monkeypatch):
    from pathlib import Path
    from tubeforge.core.errors import ProviderValidationError
    monkeypatch.setattr(rs, "_shared", rs.RuntimeSettings(tmp_path / "runtime-settings.json"))
    producer, seen = make_producer(tmp_path, monkeypatch, key=False)
    with pytest.raises(ProviderValidationError, match="TUBEFORGE_GEMINI_TTS_KEY"):
        producer(None, [], Path(tmp_path / "out"), lambda: False, voice_source="google")
    assert "tts" not in seen                                                                # stopped before any rendering began
    producer(None, [], Path(tmp_path / "out"), lambda: False)                              # not asked for: the free voice, no failure
    assert seen["tts"] is kokoro
