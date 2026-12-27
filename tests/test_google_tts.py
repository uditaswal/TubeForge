"""Optional Google voice (T12): request shape, header auth, cache, monthly cap, Kokoro fallback, and the key never leaking.

A real local HTTP server stands in for Google. No test touches the network or spends anything.
"""
import base64
import io
import json
import logging
import threading
import wave
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer

import numpy as np
import pytest
from fastapi.testclient import TestClient

from tubeforge.api.app import create_app
from tubeforge.core import runtime_settings
from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings
from tubeforge.db.models import Base
from tubeforge.db.session import create_database
from tubeforge.providers.voice import google_tts as g


@pytest.fixture(autouse=True)
def _local_fallback_on(monkeypatch):
    """These tests describe the fallback path; the default (off) is tested on its own."""
    monkeypatch.setattr(g, "local_fallback_allowed", lambda: True)


KEY = "AIzaSyFAKE-test-key-0123456789abcdef"


def wav_bytes(seconds=0.4, rate=24000):
    t = np.arange(int(seconds * rate)) / rate
    pcm = (0.3 * np.sin(2 * np.pi * 220 * t) * 32767).astype("<i2")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1), out.setsampwidth(2), out.setframerate(rate), out.writeframes(pcm.tobytes())
    return buffer.getvalue()


class Fake:
    """A tiny Google: records every request; ``status`` and ``echo_key`` steer its answers."""

    def __init__(self):
        self.requests, self.status, self.echo_key = [], 200, False
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                body = self.rfile.read(int(self.headers.get("content-length", 0)))
                outer.requests.append({"path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}, "body": json.loads(body)})
                if outer.status != 200:
                    message = "API key not valid: " + (self.headers.get("x-goog-api-key", "") if outer.echo_key else "")
                    payload = json.dumps({"error": {"message": message}}).encode()
                else:
                    payload = json.dumps({"audioContent": base64.b64encode(wav_bytes()).decode()}).encode()
                self.send_response(outer.status)
                self.send_header("content-type", "application/json")
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1/text:synthesize"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def fake():
    server = Fake()
    yield server
    server.close()


def client(tmp_path, fake, *, cap=1000, key=KEY, now=None):
    return g.GoogleTtsClient(tmp_path / "g", api_key=lambda: key, endpoint=fake.url, cap=lambda: cap, clock=lambda: now or datetime(2026, 11, 29, 12, tzinfo=UTC))


def test_request_has_the_operators_exact_shape_and_the_key_only_in_the_header(tmp_path, fake):
    result = client(tmp_path, fake).synthesize("नमस्ते दुनिया", g.VoiceConfig())
    request = fake.requests[0]
    assert request["body"] == {
        "audioConfig": {"audioEncoding": "LINEAR16", "pitch": 0, "speakingRate": 1.0},
        "input": {"prompt": "Read aloud in a warm, welcoming tone.", "text": "नमस्ते दुनिया"},
        "voice": {"languageCode": "hi-IN", "modelName": "gemini-3.1-flash-tts-preview", "name": "Schedar"},
    }
    assert request["headers"]["x-goog-api-key"] == KEY
    assert KEY not in request["path"] and "key=" not in request["path"] and KEY not in json.dumps(request["body"])
    samples, rate = g.decode_wav(result.wav)
    assert rate == 24000 and samples.dtype == np.float32 and len(samples) == 9600 and result.cached is False


def test_a_repeat_is_served_from_cache_with_no_call_and_no_charge_and_a_changed_voice_calls_again(tmp_path, fake):
    c = client(tmp_path, fake)
    first = c.synthesize("एक वाक्य।", g.VoiceConfig())
    again = c.synthesize("एक वाक्य।", g.VoiceConfig())
    assert len(fake.requests) == 1 and again.cached is True and again.characters == 0 and again.wav == first.wav
    assert c.usage()["month_characters"] == first.characters == len("एक वाक्य।") + len(g.VoiceConfig().prompt)
    c.synthesize("एक वाक्य।", g.VoiceConfig(voice_name="Puck"))
    assert len(fake.requests) == 2                                               # a different voice is a different sample


def test_the_monthly_cap_refuses_the_call_before_any_request(tmp_path, fake):
    c = client(tmp_path, fake, cap=70)
    c.synthesize("छोटा।", g.VoiceConfig())                                       # 5 + 38 characters: inside the cap
    with pytest.raises(g.GoogleTtsCapExceeded) as error:
        c.synthesize("यह दूसरा और थोड़ा लंबा वाक्य है।", g.VoiceConfig())
    assert len(fake.requests) == 1 and error.value.cap == 70 and "limit" in str(error.value)
    assert KEY not in str(error.value)
    # a new month starts again from zero
    later = client(tmp_path, fake, cap=70, now=datetime(2026, 12, 2, tzinfo=UTC))
    later.synthesize("यह दूसरा और थोड़ा लंबा वाक्य है।", g.VoiceConfig())
    assert len(fake.requests) == 2


def test_kahani_tts_falls_back_to_kokoro_with_a_visible_note_and_never_bills_past_the_cap(tmp_path, fake):
    kokoro_calls = []

    def kokoro(text, voice):
        kokoro_calls.append((text, voice))
        return np.zeros(2400, dtype=np.float32), 24000

    tts = g.KahaniTts(client(tmp_path, fake, cap=60), g.VoiceConfig(prompt="Read aloud calmly."), kokoro)
    tts("छोटा।", "hf_beta")                                                      # Google
    tts("यह एक ऐसा वाक्य है जो सीमा पार करा देगा।", "hf_beta")                    # refused, Kokoro
    tts("और एक।", "hf_beta")                                                     # Kokoro again, without asking Google
    assert len(fake.requests) == 1 and len(kokoro_calls) == 2
    assert tts.google_sentences == 1 and tts.fallback_sentences == 2 and len(tts.notes) == 1 and "Kokoro" in tts.notes[0] and "limit" in tts.notes[0]
    licence = tts.license_entry()
    assert licence["provider"] == "google-cloud-tts" and licence["model"] == "gemini-3.1-flash-tts-preview" and licence["voice_id"] == "Schedar"
    assert licence["terms"] == g.TERMS_URL and licence["fallback_sentences"] == 2 and licence["notes"] == tts.notes
    entries = tts.license_entries({"asset": "voice", "provider": "kokoro", "voice_id": "hf_beta"})
    assert [entry["provider"] for entry in entries] == ["google-cloud-tts", "kokoro"]
    assert entries[1]["voice_id"] == "hf_beta" and entries[1]["fallback_sentences"] == 2


def test_a_missing_key_means_kokoro_and_a_plain_note(tmp_path, fake):
    tts = g.KahaniTts(client(tmp_path, fake, key=None), g.VoiceConfig(), lambda text, voice: (np.zeros(10, dtype=np.float32), 24000))
    tts("वाक्य।", "hf_beta")
    assert fake.requests == [] and "GOOGLE_TTS_API_KEY is not set" in tts.notes[0] and tts.license_entry()["provider"] == "kokoro"
    entries = tts.license_entries({"asset": "voice", "provider": "kokoro", "voice_id": "hf_beta"})
    assert len(entries) == 1 and entries[0]["voice_id"] == "hf_beta" and entries[0]["notes"] == tts.notes


def test_the_key_never_appears_in_errors_logs_files_or_provenance(tmp_path, fake, caplog):
    fake.status, fake.echo_key = 403, True                                        # Google echoes the key back in its error message
    c = client(tmp_path, fake)
    caplog.set_level(logging.DEBUG)
    with pytest.raises(g.GoogleTtsError) as error:
        c.synthesize("वाक्य।", g.VoiceConfig())
    assert KEY not in str(error.value) and "[key]" in str(error.value) and "HTTP 403" in str(error.value)
    fake.status = 200
    tts = g.KahaniTts(c, g.VoiceConfig(), lambda t, v: (np.zeros(10, dtype=np.float32), 24000))
    tts("वाक्य।", "hf_beta")
    everything = [caplog.text, json.dumps(tts.license_entry(), ensure_ascii=False)]
    everything += [p.read_text(errors="ignore") for p in (tmp_path / "g").rglob("*") if p.is_file() and p.suffix in {".jsonl", ".json"}]
    assert not any(KEY in blob for blob in everything)
    assert not any(KEY.encode() in p.read_bytes() for p in (tmp_path / "g").rglob("*") if p.is_file())


def test_bad_replies_are_refused_and_not_cached(tmp_path, fake):
    fake.status = 429
    c = client(tmp_path, fake)
    with pytest.raises(g.GoogleTtsError, match="rate-limiting"):
        c.synthesize("वाक्य।", g.VoiceConfig())
    assert not list((tmp_path / "g").rglob("*.wav")) and c.usage()["month_characters"] == 0   # a failed call is not billed or cached
    with pytest.raises(g.GoogleTtsError):
        g.decode_wav(b"not a wav")


def test_voice_config_is_validated_and_saved_without_secrets(tmp_path):
    store = g.ConfigStore(tmp_path / "google-tts.json")
    assert store.load() == g.VoiceConfig()
    saved = store.save(g.VoiceConfig(language_code="hi-IN", model_name="m1", voice_name="Puck", prompt="  calm  ", speaking_rate=1.25), "operator")
    assert saved.prompt == "calm" and store.load().voice_name == "Puck"
    raw = json.loads((tmp_path / "google-tts.json").read_text(encoding="utf-8"))
    assert raw["changed_by"] == "operator" and not any("key" in name.lower() for name in raw)
    for bad in (g.VoiceConfig(language_code="hindi"), g.VoiceConfig(model_name="a b"), g.VoiceConfig(voice_name=""), g.VoiceConfig(prompt=""), g.VoiceConfig(speaking_rate=3)):
        with pytest.raises(ValueError):
            store.save(bad, "operator")


def test_settings_overrides_reach_the_cap_and_the_switch(tmp_path, monkeypatch, fake):
    settings = Settings(app=AppConfig(name="t", environment="test"), database=DatabaseConfig(url=f"sqlite:///{tmp_path / 's.db'}"))
    store = runtime_settings.RuntimeSettings(tmp_path / "runtime-settings.json")
    monkeypatch.setattr(runtime_settings, "shared", lambda: store)
    assert g.google_enabled() is False and g.default_cap() == g.DEFAULT_CAP
    store.update("google_tts.enabled", True, "test", settings)
    store.update("google_tts.monthly_char_cap", 50, "test", settings)
    assert g.google_enabled() is True and g.default_cap() == 50
    c = g.GoogleTtsClient(tmp_path / "g", api_key=lambda: KEY, endpoint=fake.url)           # no explicit cap: the Setting decides
    c.synthesize("वाक्य।", g.VoiceConfig())                                                  # 6 + 38 = 44 characters, inside the limit of 50
    with pytest.raises(g.GoogleTtsCapExceeded):
        c.synthesize("दूसरा वाक्य।", g.VoiceConfig())                                        # 44 used + 49 needed passes 50
    store.update("google_tts.monthly_char_cap", 200, "test", settings)                    # raising the Setting lets the next call through
    c.synthesize("दूसरा वाक्य।", g.VoiceConfig())
    assert len(fake.requests) == 2
    for key in ("google_tts.enabled", "google_tts.monthly_char_cap"):
        definition = runtime_settings.BY_KEY[key]
        assert definition.help and definition.group.startswith("Google voice")
    with pytest.raises(runtime_settings.SettingError):
        store.update("google_tts.monthly_char_cap", -1, "test", settings)


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("TUBEFORGE_GOOGLE_TTS_ROOT", str(tmp_path / "gcache"))
    monkeypatch.setenv("TUBEFORGE_GOOGLE_TTS_CONFIG", str(tmp_path / "gconfig.json"))
    monkeypatch.delenv("GOOGLE_TTS_API_KEY", raising=False)
    settings = Settings(app=AppConfig(name="test", environment="test"), database=DatabaseConfig(url=f"sqlite:///{tmp_path / 'a.db'}"), auth=AuthConfig(enabled=True))
    db = create_database(settings.database)
    Base.metadata.create_all(db.engine)
    with TestClient(create_app(settings)) as http:
        http.app.state.runtime.auth.create_admin("operator", "correct-horse-battery-staple")
        assert http.get("/api/google-tts").status_code == 401                       # signed out: refused like every settings route
        http.post("/login", json={"username": "operator", "password": "correct-horse-battery-staple"})
        http.headers["x-csrf-token"] = http.cookies["tubeforge_csrf"]
        yield http
    db.dispose()


def test_routes_status_config_and_preview_without_a_key(app, tmp_path, monkeypatch):
    monkeypatch.setattr(runtime_settings, "_shared", runtime_settings.RuntimeSettings(tmp_path / "isolated-settings.json"))   # not the live data/config file
    for name in (g.GEMINI_SA_ENV, g.GEMINI_KEY_ENV, g.GEMINI_LEGACY_FALLBACK_ENV):
        monkeypatch.delenv(name, raising=False)
    status = app.get("/api/google-tts").json()
    assert status["key"] == "not set" and status["enabled"] is False and status["config"]["voice_name"] == "Schedar" and status["usage"]["month_characters"] == 0
    assert app.put("/api/google-tts/config", json={"language_code": "x", "model_name": "m", "voice_name": "v", "prompt": "p", "speaking_rate": 1}).status_code == 422
    ok = app.put("/api/google-tts/config", json={"language_code": "hi-IN", "model_name": "m1", "voice_name": "Puck", "prompt": "Calm.", "speaking_rate": 1.1})
    assert ok.status_code == 200 and ok.json()["config"]["voice_name"] == "Puck"
    refused = app.post("/api/google-tts/preview")
    assert refused.status_code == 409 and "Gemini TTS requires TUBEFORGE_GEMINI_TTS_SA_JSON" in refused.json()["detail"]
    page = app.get("/settings").text
    assert "Voice: Google (preview)" in page and "Play sample" in page and "Save voice" in page
    env = app.get("/api/runtime-settings/reference").json()["environment"]
    assert any("GOOGLE_TTS_API_KEY" in row["names"] and "Never shown" in row["effect"] for row in env)           # listed as a secret, no value


def test_preview_returns_audio_then_the_cached_sample_and_the_cap_answers_429_and_the_key_never_leaves(app, monkeypatch):
    calls = []

    def transport(url, headers, body, timeout):
        calls.append((url, headers))
        return 200, json.dumps({"audioContent": base64.b64encode(wav_bytes()).decode()}).encode()

    monkeypatch.setattr(g, "urllib_transport", transport)
    monkeypatch.setenv("GOOGLE_TTS_API_KEY", KEY)
    monkeypatch.delenv(g.GEMINI_SA_ENV, raising=False)
    monkeypatch.setenv(g.GEMINI_KEY_ENV, KEY)
    first = app.post("/api/google-tts/preview")
    assert first.status_code == 200 and first.headers["content-type"] == "audio/wav" and first.headers["x-google-cached"] == "0" and int(first.headers["x-google-characters"]) > 0
    assert calls[0][0] == g.ENDPOINT and calls[0][1]["x-goog-api-key"] == KEY
    again = app.post("/api/google-tts/preview")
    assert again.headers["x-google-cached"] == "1" and len(calls) == 1
    assert app.get("/api/google-tts").json()["key"] == "set"
    app.put("/api/google-tts/config", json={"language_code": "hi-IN", "model_name": "m2", "voice_name": "Puck", "prompt": "Calm.", "speaking_rate": 1})
    monkeypatch.setattr(g, "default_cap", lambda: 5)
    capped = app.post("/api/google-tts/preview")
    assert capped.status_code == 429 and "limit" in capped.json()["detail"] and len(calls) == 1
    blobs = [app.get(path).text for path in ("/api/google-tts", "/api/runtime-settings", "/api/runtime-settings/reference", "/settings")] + [capped.text]
    assert not any(KEY in blob for blob in blobs)


def test_with_local_fallback_off_a_google_failure_stops_the_render_instead_of_using_kokoro(tmp_path, fake, monkeypatch):
    monkeypatch.setattr(g, "local_fallback_allowed", lambda: False)
    calls = []
    tts = g.KahaniTts(client(tmp_path, fake, cap=60), g.VoiceConfig(prompt="Read aloud calmly."), lambda t, v: calls.append(t) or (np.zeros(10, dtype=np.float32), 24000))
    tts("छोटा।", "hf_beta")
    with pytest.raises(g.GoogleTtsError, match="local fallback voice is off"):
        tts("यह एक ऐसा वाक्य है जो सीमा पार करा देगा।", "hf_beta")
    with pytest.raises(g.GoogleTtsError, match="local fallback voice is off"):
        tts("और एक।", "hf_beta")
    assert calls == [] and tts.fallback_sentences == 0


def test_local_fallback_setting_defaults_off_and_is_read_from_settings(tmp_path, monkeypatch):
    from tubeforge.core import runtime_settings
    monkeypatch.undo()
    store = runtime_settings.RuntimeSettings(tmp_path / "rs.json")
    monkeypatch.setattr(runtime_settings, "_shared", store)
    assert runtime_settings.BY_KEY["voice.local_fallback"].default(None) is False
    assert g.local_fallback_allowed() is False
    store._write({"values": {"voice.local_fallback": True}, "meta": {}, "audit": []})
    assert g.local_fallback_allowed() is True
