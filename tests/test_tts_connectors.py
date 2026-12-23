"""Google Chirp 3 HD and ElevenLabs connectors: request shape, key in the header only, cache hit makes no call, cap refuses before a call,
missing-key message, name lookup, and the two scripts. Every network call is a stand-in; nothing here touches the network or spends anything.
"""
import base64
import io
import json
import os
import subprocess
import sys
import wave
from datetime import UTC, datetime
from pathlib import Path

import pytest

from tubeforge.providers.voice import elevenlabs_tts as el
from tubeforge.providers.voice import google_tts as g

REPO = Path(__file__).resolve().parents[1]
GOOGLE_KEY = "AIzaSyFAKE-google-test-key-0123456789"
ELEVEN_KEY = "sk_fake_elevenlabs_test_key_0123456789abcdef"
NOW = datetime(2026, 12, 5, 10, 0, tzinfo=UTC)


def wav_bytes(seconds=0.25, rate=24000):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1), out.setsampwidth(2), out.setframerate(rate), out.writeframes(b"\x01\x00" * int(seconds * rate))
    return buffer.getvalue()


class Fake:
    """Records every call; ``handler(url, headers, body)`` returns (status, bytes)."""

    def __init__(self, handler):
        self.calls, self.handler = [], handler

    def __call__(self, url, headers, body, timeout):
        self.calls.append({"url": url, "headers": dict(headers), "body": body})
        return self.handler(url, headers, body)


def google_ok(url, headers, body):
    return 200, json.dumps({"audioContent": base64.b64encode(wav_bytes()).decode()}).encode()


def eleven_ok(url, headers, body):
    if url.endswith("/v1/voices"):
        return 200, json.dumps({"voices": [{"voice_id": "OTHERvoice0001", "name": "Other"}, {"voice_id": "VIRAJvoice00042", "name": "Viraj - Energetic, Clear Narrator"}]}).encode()
    if url.endswith("/v1/models"):
        return 200, json.dumps([{"model_id": "eleven_v3", "name": "Eleven v3"},
                                {"model_id": "eleven_v4_model", "name": "Eleven v4", "can_do_text_to_speech": True}]).encode()
    if "/v1/text-to-speech/" in url:
        return 200, b"\x00\x01" * 24000                      # 1 second of 16-bit mono PCM at 24 kHz
    if url.endswith("/v1/user"):
        return 200, json.dumps({"subscription": {"character_count": 120, "character_limit": 10000}}).encode()
    return 404, b'{"detail": "not found"}'


def no_key_anywhere(root: Path, key: str):
    for path in root.rglob("*"):
        if path.is_file():
            assert key.encode() not in path.read_bytes(), f"the key leaked into {path.name}"


# --- Google Chirp 3 HD -------------------------------------------------------------------------------------------------------------------

def test_chirp_request_shape_and_key_only_in_header(tmp_path):
    fake = Fake(google_ok)
    client = g.GoogleTtsClient(tmp_path, api_key=lambda: GOOGLE_KEY, transport=fake, clock=lambda: NOW, cap=lambda: 20_000)
    result = client.synthesize_chirp("नमस्ते दुनिया", lexicon={})
    assert result.cached is False and result.characters == len("नमस्ते दुनिया")
    (call,) = fake.calls
    assert call["url"] == "https://texttospeech.googleapis.com/v1/text:synthesize"
    assert json.loads(call["body"]) == {
        "input": {"text": "नमस्ते दुनिया"},
        "voice": {"languageCode": "hi-IN", "name": "hi-IN-Chirp3-HD-Enceladus"},
        "audioConfig": {"audioEncoding": "LINEAR16", "speakingRate": 1.0},
    }
    assert call["headers"]["x-goog-api-key"] == GOOGLE_KEY
    assert GOOGLE_KEY not in call["url"] and GOOGLE_KEY.encode() not in call["body"]
    assert "vertex" not in call["url"].lower() and "aiplatform" not in call["url"]
    no_key_anywhere(tmp_path, GOOGLE_KEY)
    sidecar = json.loads(next(tmp_path.glob("audio/*.json")).read_text(encoding="utf-8"))
    assert sidecar["voice"] == "hi-IN-Chirp3-HD-Enceladus" and sidecar["characters"] == result.characters


def test_chirp_cache_hit_makes_no_call_and_is_not_counted(tmp_path):
    fake = Fake(google_ok)
    client = g.GoogleTtsClient(tmp_path, api_key=lambda: GOOGLE_KEY, transport=fake, clock=lambda: NOW, cap=lambda: 20_000)
    first = client.synthesize_chirp("एक पंक्ति")
    total = client.ledger.month_total(NOW)
    second = client.synthesize_chirp("एक पंक्ति")
    assert len(fake.calls) == 1
    assert second.cached is True and second.characters == 0 and second.wav == first.wav
    assert client.ledger.month_total(NOW) == total


def test_chirp_cap_refuses_before_any_call(tmp_path):
    fake = Fake(google_ok)
    client = g.GoogleTtsClient(tmp_path, api_key=lambda: GOOGLE_KEY, transport=fake, clock=lambda: NOW, cap=lambda: 5)
    with pytest.raises(g.GoogleTtsCapExceeded, match="monthly Google voice limit"):
        client.synthesize_chirp("यह वाक्य पाँच अक्षरों से लंबा है")
    assert fake.calls == []


def test_chirp_missing_key_names_the_variable_and_makes_no_call(tmp_path):
    fake = Fake(google_ok)
    client = g.GoogleTtsClient(tmp_path, api_key=lambda: None, transport=fake, clock=lambda: NOW, cap=lambda: 20_000)
    with pytest.raises(g.GoogleTtsKeyMissing, match="GOOGLE_TTS_API_KEY is not set"):
        client.synthesize_chirp("नमस्ते")
    assert fake.calls == []


def test_chirp_rejects_bad_language_and_voice_without_a_call(tmp_path):
    fake = Fake(google_ok)
    client = g.GoogleTtsClient(tmp_path, api_key=lambda: GOOGLE_KEY, transport=fake, clock=lambda: NOW, cap=lambda: 20_000)
    with pytest.raises(g.GoogleTtsError, match="Language"):
        client.synthesize_chirp("नमस्ते", language_code="hindi")
    with pytest.raises(g.GoogleTtsError, match="Voice name"):
        client.synthesize_chirp("नमस्ते", voice="../x")
    assert fake.calls == []


def test_chirp_pronunciation_lexicon_is_sent_and_changes_the_cache_key(tmp_path):
    fake = Fake(google_ok)
    client = g.GoogleTtsClient(tmp_path, api_key=lambda: GOOGLE_KEY, transport=fake, clock=lambda: NOW, cap=lambda: 20_000)
    lex = {"लक्ष्मी": ("laʃmiː", "ipa")}
    client.synthesize_chirp("आज लक्ष्मी आई।", lexicon=lex)
    body = json.loads(fake.calls[0]["body"])
    assert body["input"] == {"text": "आज लक्ष्मी आई।", "custom_pronunciations": {"phrase": "लक्ष्मी", "phonetic_encoding": "PHONETIC_ENCODING_IPA",
                                                                                  "pronunciation": "laʃmiː"}}
    client.synthesize_chirp("आज लक्ष्मी आई।", lexicon={"लक्ष्मी": ("lʌkʃmiː", "x-sampa")})
    assert len(fake.calls) == 2                                   # changed pronunciation: a new key, a new call
    assert json.loads(fake.calls[1]["body"])["input"]["custom_pronunciations"]["phonetic_encoding"] == "PHONETIC_ENCODING_X_SAMPA"
    client.synthesize_chirp("आज लक्ष्मी आई।", lexicon={"लक्ष्मी": ("lʌkʃmiː", "x-sampa")})
    assert len(fake.calls) == 2                                   # same lexicon again: cached
    client.synthesize_chirp("बिना शब्द", lexicon={"लक्ष्मी": ("laʃmiː", "ipa")})
    assert json.loads(fake.calls[2]["body"])["input"] == {"text": "बिना शब्द"}   # no applicable entry: the plain shape
    client.synthesize_chirp("बिना शब्द", lexicon={"कुछ और": ("x", "ipa")})
    assert len(fake.calls) == 3                                   # an entry not in the text does not change its audio or key


def test_chirp_refuses_bracket_notes_and_two_pronunciations_per_line(tmp_path):
    fake = Fake(google_ok)
    client = g.GoogleTtsClient(tmp_path, api_key=lambda: GOOGLE_KEY, transport=fake, clock=lambda: NOW, cap=lambda: 20_000)
    with pytest.raises(g.GoogleTtsError, match="bracket notes"):
        client.synthesize_chirp("[whisper] नमस्ते", lexicon={})
    with pytest.raises(g.GoogleTtsError, match="2 pronunciation entries"):
        client.synthesize_chirp("अ ब", lexicon={"अ": ("a", "ipa"), "ब": ("b", "ipa")})
    assert fake.calls == []


def test_pronunciation_file_is_read_and_malformed_files_are_refused(tmp_path):
    good = tmp_path / "p.json"
    good.write_text(json.dumps({"entries": {"राम": "ɾaːm", "सीता": {"pronunciation": "siːtaː", "encoding": "X-SAMPA"}}}, ensure_ascii=False), encoding="utf-8")
    assert g.load_lexicon(good) == {"राम": ("ɾaːm", "ipa"), "सीता": ("siːtaː", "x-sampa")}
    assert g.load_lexicon(tmp_path / "missing.json") == {}
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"entries": {"राम": {"pronunciation": "x", "encoding": "arpabet"}}}), encoding="utf-8")
    with pytest.raises(g.GoogleTtsError, match="encoding ipa or x-sampa"):
        g.load_lexicon(bad)
    bad.write_text("not json", encoding="utf-8")
    with pytest.raises(g.GoogleTtsError, match="not valid JSON"):
        g.load_lexicon(bad)


def test_chirp_cache_key_never_equals_a_gemini_key():
    config = g.VoiceConfig()
    assert g.chirp_cache_key("नमस्ते", g.CHIRP_VOICE, "hi-IN", 1.0) != g.cache_key("नमस्ते", config)


def test_real_urllib_transport_sends_the_google_key_only_in_the_header(tmp_path, monkeypatch):
    seen = {}

    class Response:
        status = 200

        def read(self, _n=None):
            return json.dumps({"audioContent": base64.b64encode(wav_bytes()).decode()}).encode()

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def fake_urlopen(request, timeout=None):
        seen["url"], seen["method"], seen["key"] = request.full_url, request.get_method(), request.get_header("X-goog-api-key")
        seen["body"] = request.data
        return Response()

    monkeypatch.setattr(g.urllib.request, "urlopen", fake_urlopen)
    client = g.GoogleTtsClient(tmp_path, api_key=lambda: GOOGLE_KEY, clock=lambda: NOW, cap=lambda: 20_000)
    client.synthesize_chirp("नमस्ते")
    assert seen["method"] == "POST" and seen["key"] == GOOGLE_KEY
    assert GOOGLE_KEY not in seen["url"] and GOOGLE_KEY.encode() not in seen["body"]


def test_gemini_path_keeps_its_request_shape(tmp_path):
    fake = Fake(google_ok)
    client = g.GoogleTtsClient(tmp_path, api_key=lambda: GOOGLE_KEY, transport=fake, clock=lambda: NOW, cap=lambda: 20_000)
    client.synthesize("नमस्ते", g.VoiceConfig())
    body = json.loads(fake.calls[0]["body"])
    assert body["voice"]["modelName"] == "gemini-3.1-flash-tts-preview" and body["input"]["prompt"] == g.VoiceConfig().prompt
    assert body["audioConfig"]["audioEncoding"] == "LINEAR16" and fake.calls[0]["headers"]["x-goog-api-key"] == GOOGLE_KEY


def test_chirp_english_spaces_common_tech_abbreviations_without_touching_words_or_hindi(tmp_path):
    from tubeforge.media.speech_text import prepare_chirp_english

    # Common letter-by-letter tech abbreviations are spaced; word-pronounced acronyms and lowercase words stay untouched
    raw = "The AI agent reviewed our DSA code, SQL query, API, CPU, GPU, LLM, and CI/CD PR while keeping JSON, RAM, REST, RAG, DOM, and id clean."
    spaced = prepare_chirp_english(raw)
    assert spaced == "The A I agent reviewed our D S A code, S Q L query, A P I, C P U, G P U, L L M, and C I/C D P R while keeping JSON, RAM, REST, RAG, DOM, and id clean."
    assert prepare_chirp_english(spaced) == spaced  # idempotent
    assert prepare_chirp_english("Check K8S and gRPC or RPC", extra_abbreviations=["GRPC"]) == "Check K8S and gRPC or R P C"

    # GoogleTtsClient.synthesize_chirp applies it automatically for English and accounts for spoken char length
    fake = Fake(google_ok)
    client = g.GoogleTtsClient(tmp_path, api_key=lambda: GOOGLE_KEY, transport=fake, clock=lambda: NOW, cap=lambda: 20_000)
    res_en = client.synthesize_chirp("AI and DSA via API", voice="en-US-Chirp3-HD-Charon", language_code="en-US", lexicon={})
    sent_en = json.loads(fake.calls[0]["body"])["input"]["text"]
    assert sent_en == "A I and D S A via A P I"
    assert res_en.characters == len(sent_en)

    # Explicit opt-out sends raw text (distinct cache key)
    res_raw = client.synthesize_chirp("AI and DSA via API", voice="en-US-Chirp3-HD-Charon", language_code="en-US", lexicon={}, normalize_tech_abbreviations=False)
    assert res_raw.cached is False
    assert json.loads(fake.calls[1]["body"])["input"]["text"] == "AI and DSA via API"

    # Hindi (hi-IN) is never rewritten
    client.synthesize_chirp("नमस्ते AI दुनिया", language_code="hi-IN", lexicon={})
    assert json.loads(fake.calls[2]["body"])["input"]["text"] == "नमस्ते AI दुनिया"


# --- ElevenLabs --------------------------------------------------------------------------------------------------------------------------

@pytest.fixture
def no_env_ids(monkeypatch):
    monkeypatch.delenv(el.VOICE_ID_ENV, raising=False)
    monkeypatch.delenv(el.MODEL_ID_ENV, raising=False)


def test_elevenlabs_resolves_names_and_sends_the_key_only_in_the_header(tmp_path, no_env_ids):
    fake = Fake(eleven_ok)
    client = el.ElevenLabsClient(tmp_path, api_key=lambda: ELEVEN_KEY, transport=fake, clock=lambda: NOW, cap=lambda: 10_000)
    result = client.synthesize("नमस्ते दुनिया")
    assert result.cached is False and result.characters == len("नमस्ते दुनिया")
    urls = [c["url"] for c in fake.calls]
    assert urls[0].endswith("/v1/voices") and urls[1].endswith("/v1/models")
    post = fake.calls[2]
    assert post["url"] == "https://api.elevenlabs.io/v1/text-to-speech/VIRAJvoice00042?output_format=pcm_24000"
    body = json.loads(post["body"])
    assert body == {"text": "नमस्ते दुनिया", "model_id": "eleven_v4_model", "language_code": "hi",
                    "voice_settings": {"stability": 0.5, "similarity_boost": 0.75}}
    for call in fake.calls:
        assert call["headers"]["xi-api-key"] == ELEVEN_KEY
        assert ELEVEN_KEY not in call["url"] and ELEVEN_KEY.encode() not in call["body"]
        assert all(ELEVEN_KEY not in v for k, v in call["headers"].items() if k != "xi-api-key")
    no_key_anywhere(tmp_path, ELEVEN_KEY)
    with wave.open(io.BytesIO(result.wav)) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, 24000)
    sidecar = json.loads(next(tmp_path.glob("audio/*.json")).read_text(encoding="utf-8"))
    assert sidecar["voice_id"] == "VIRAJvoice00042" and sidecar["model_id"] == "eleven_v4_model"


def test_elevenlabs_cache_hit_makes_no_call(tmp_path, no_env_ids):
    fake = Fake(eleven_ok)
    client = el.ElevenLabsClient(tmp_path, api_key=lambda: ELEVEN_KEY, transport=fake, clock=lambda: NOW, cap=lambda: 10_000)
    first = client.synthesize("एक पंक्ति")
    calls = len(fake.calls)
    second = client.synthesize("एक पंक्ति")
    assert len(fake.calls) == calls
    assert second.cached is True and second.characters == 0 and second.wav == first.wav
    assert client.ledger.month_total(NOW) == len("एक पंक्ति")


def test_elevenlabs_cap_refuses_before_any_call(tmp_path, no_env_ids):
    fake = Fake(eleven_ok)
    client = el.ElevenLabsClient(tmp_path, api_key=lambda: ELEVEN_KEY, transport=fake, clock=lambda: NOW, cap=lambda: 3)
    with pytest.raises(el.ElevenLabsCapExceeded, match="monthly ElevenLabs limit"):
        client.synthesize("नमस्ते दुनिया")
    assert fake.calls == []


def test_elevenlabs_missing_key_names_the_variable_and_makes_no_call(tmp_path, no_env_ids):
    fake = Fake(eleven_ok)
    client = el.ElevenLabsClient(tmp_path, api_key=lambda: None, transport=fake, clock=lambda: NOW, cap=lambda: 10_000)
    with pytest.raises(el.ElevenLabsKeyMissing, match="ELEVENLABS_API_KEY is not set"):
        client.synthesize("नमस्ते")
    with pytest.raises(el.ElevenLabsKeyMissing, match="ELEVENLABS_API_KEY"):
        client.check()
    assert fake.calls == []


def test_elevenlabs_unknown_voice_or_model_is_a_plain_error(tmp_path, no_env_ids):
    fake = Fake(eleven_ok)
    client = el.ElevenLabsClient(tmp_path, api_key=lambda: ELEVEN_KEY, transport=fake, clock=lambda: NOW, cap=lambda: 10_000)
    with pytest.raises(el.ElevenLabsError, match="No voice named 'Nobody'"):
        client.resolve_voice("Nobody")
    with pytest.raises(el.ElevenLabsError, match="No model named 'Eleven v9'"):
        client.resolve_model("Eleven v9")


def test_elevenlabs_env_ids_skip_the_lookup_for_the_default_names(tmp_path, monkeypatch):
    monkeypatch.setenv(el.VOICE_ID_ENV, "ENVvoice000123")
    monkeypatch.setenv(el.MODEL_ID_ENV, "eleven_env_model")
    fake = Fake(eleven_ok)
    client = el.ElevenLabsClient(tmp_path, api_key=lambda: ELEVEN_KEY, transport=fake, clock=lambda: NOW, cap=lambda: 10_000)
    client.synthesize("नमस्ते")
    assert [c["url"].split("?")[0].rsplit("/", 1)[-1] for c in fake.calls] == ["ENVvoice000123"]
    assert json.loads(fake.calls[0]["body"])["model_id"] == "eleven_env_model"


def test_elevenlabs_real_urllib_transport_sends_the_key_only_in_xi_header(tmp_path, monkeypatch, no_env_ids):
    seen = []

    class Response:
        def __init__(self, status, data):
            self.status, self._data = status, data

        def read(self, _n=None):
            return self._data

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def fake_urlopen(request, timeout=None):
        seen.append({"url": request.full_url, "method": request.get_method(), "key": request.get_header("Xi-api-key"), "body": request.data})
        status, data = eleven_ok(request.full_url, {}, request.data or b"")
        return Response(status, data)

    monkeypatch.setattr(el.urllib.request, "urlopen", fake_urlopen)
    client = el.ElevenLabsClient(tmp_path, api_key=lambda: ELEVEN_KEY, clock=lambda: NOW, cap=lambda: 10_000)
    client.check()
    assert {s["method"] for s in seen} == {"GET"} and all(s["key"] == ELEVEN_KEY for s in seen)
    assert all(ELEVEN_KEY not in s["url"] for s in seen)


def test_elevenlabs_check_reports_quota_voice_and_model(tmp_path, no_env_ids):
    client = el.ElevenLabsClient(tmp_path, api_key=lambda: ELEVEN_KEY, transport=Fake(eleven_ok), clock=lambda: NOW, cap=lambda: 10_000)
    report = client.check()
    assert report["quota"] == {"used": 120, "limit": 10000, "remaining": 9880}
    assert report["voice"] == {"name": "Viraj - Energetic, Clear Narrator", "voice_id": "VIRAJvoice00042"}
    assert report["model"] == {"name": "Eleven v4", "model_id": "eleven_v4_model"}


# --- scripts -----------------------------------------------------------------------------------------------------------------------------

def _clean_env(tmp_path, **extra):
    env = {k: v for k, v in os.environ.items() if k not in (g.KEY_ENV, el.KEY_ENV, el.VOICE_ID_ENV, el.MODEL_ID_ENV)}
    env.update({"TUBEFORGE_GOOGLE_TTS_ROOT": str(tmp_path / "google"), "TUBEFORGE_ELEVENLABS_TTS_ROOT": str(tmp_path / "eleven")})
    env.update(extra)
    return env


def test_tts_check_names_the_missing_keys_and_does_not_crash(tmp_path):
    result = subprocess.run([sys.executable, str(REPO / "scripts/tts_check.py")], env=_clean_env(tmp_path), capture_output=True, text=True,
                            timeout=120, cwd=REPO)
    assert result.returncode == 1
    assert "GOOGLE_TTS_API_KEY is not set" in result.stdout and "ELEVENLABS_API_KEY is not set" in result.stdout
    assert "Traceback" not in result.stdout + result.stderr


def test_tts_lines_serves_a_cached_chirp_line_without_a_key(tmp_path):
    script = tmp_path / "script.json"
    script.write_text(json.dumps({"lines": ["पहली पंक्ति।"]}, ensure_ascii=False), encoding="utf-8")
    cache = tmp_path / "google" / "audio"
    cache.mkdir(parents=True)
    key = g.chirp_cache_key("पहली पंक्ति।", g.CHIRP_VOICE, "hi-IN", 1.0)
    (cache / f"{key}.wav").write_bytes(wav_bytes())
    out = tmp_path / "out"
    result = subprocess.run([sys.executable, str(REPO / "scripts/tts_lines.py"), "--provider", "google", "--script", str(script), "--out", str(out),
                             "--lines", "1"], env=_clean_env(tmp_path), capture_output=True, text=True, timeout=120, cwd=REPO)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "from cache (no call)" in result.stdout
    meta = json.loads((out / "line1.json").read_text(encoding="utf-8"))
    assert meta["from_cache"] is True and meta["voice"] == "hi-IN-Chirp3-HD-Enceladus" and (out / "line1.wav").is_file()


def test_tts_lines_serves_a_cached_elevenlabs_line_without_a_key(tmp_path):
    script = tmp_path / "script.json"
    script.write_text(json.dumps({"lines": ["दूसरी पंक्ति।"]}, ensure_ascii=False), encoding="utf-8")
    client = el.ElevenLabsClient(tmp_path / "eleven")
    cache = tmp_path / "eleven" / "audio"
    cache.mkdir(parents=True)
    (cache / f"{client.cache_key('दूसरी पंक्ति।')}.wav").write_bytes(wav_bytes())
    out = tmp_path / "out"
    result = subprocess.run([sys.executable, str(REPO / "scripts/tts_lines.py"), "--provider", "elevenlabs", "--script", str(script), "--out", str(out)],
                            env=_clean_env(tmp_path), capture_output=True, text=True, timeout=120, cwd=REPO)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "from cache (no call)" in result.stdout
    assert json.loads((out / "line1.json").read_text(encoding="utf-8"))["voice"] == "Viraj - Energetic, Clear Narrator"


def test_prepare_chirp_english_preserves_urls_paths_and_punctuation_edges():
    from tubeforge.media.speech_text import prepare_chirp_english

    # URLs and file paths must not be corrupted by spacing
    assert prepare_chirp_english("See https://example.com/API/AI/ID?URL=1 for API docs") == (
        "See https://example.com/API/AI/ID?URL=1 for A P I docs"
    )
    assert prepare_chirp_english("Open docs/API/SQL_GUIDE.md for SQL") == (
        "Open docs/API/SQL_GUIDE.md for S Q L"
    )
    # Punctuation, possessives, hyphens, and underscores
    assert prepare_chirp_english("AI's AI-powered HTTP/2 UTF-8 API_KEY") == (
        "A I's A I-powered H T T P/2 U T F-8 API_KEY"
    )
    # Explicit exclude keeps custom lexicon terms intact
    assert prepare_chirp_english("API and AI", exclude={"API"}) == "API and A I"


def test_chirp_english_expansion_overflow_locale_lexicon_and_cache_sharing(tmp_path):
    fake = Fake(google_ok)
    client = g.GoogleTtsClient(tmp_path, api_key=lambda: GOOGLE_KEY, transport=fake, clock=lambda: NOW, cap=lambda: 50_000)

    # Expansion pushing past MAX_TEXT_CHARS must fail BEFORE transport or ledger write
    with pytest.raises(g.GoogleTtsError, match="characters"):
        client.synthesize_chirp("AI " * 1700, voice="en-US-Chirp3-HD-Charon", language_code="en-US", lexicon={})
    assert fake.calls == []
    assert client.ledger.month_total(NOW) == 0

    # en-GB and en-IN normalize; fr-FR does not
    client.synthesize_chirp("AI uses SQL", voice="en-GB-Chirp3-HD-Charon", language_code="en-GB", lexicon={})
    client.synthesize_chirp("AI uses SQL", voice="en-IN-Chirp3-HD-Charon", language_code="en-IN", lexicon={})
    client.synthesize_chirp("AI uses SQL", voice="fr-FR-Chirp3-HD-Charon", language_code="fr-FR", lexicon={})
    sent = [json.loads(c["body"])["input"]["text"] for c in fake.calls]
    assert sent == ["A I uses S Q L", "A I uses S Q L", "AI uses SQL"]

    # Lexicon entry for "API" is excluded from spacing so custom_pronunciations still matches
    client.synthesize_chirp("Call API with AI", voice="en-US-Chirp3-HD-Charon", language_code="en-US",
                            lexicon={"API": ("ay-pee-eye", "ipa")})
    body = json.loads(fake.calls[-1]["body"])["input"]
    assert body["text"] == "Call API with A I"
    assert body["custom_pronunciations"]["phrase"] == "API"

    # Cache sharing between "AI" (normalize=True) and "A I" (normalize=False)
    calls_before = len(fake.calls)
    first = client.synthesize_chirp("AI", voice="en-US-Chirp3-HD-Charon", language_code="en-US", lexicon={})
    second = client.synthesize_chirp("A I", voice="en-US-Chirp3-HD-Charon", language_code="en-US", lexicon={},
                                     normalize_tech_abbreviations=False)
    assert len(fake.calls) == calls_before + 1
    assert first.cached is False and second.cached is True and second.wav == first.wav
