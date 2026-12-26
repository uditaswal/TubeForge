"""Optional Google Cloud text-to-speech by API key: a paid external API, off by default.

Two voices share this module and one cache, ledger and cap:
- Gemini TTS (``VoiceConfig``, ``synthesize``): the Kahani narrator, with a speaking-style prompt and ``voice.modelName``.
- Chirp 3 HD (``synthesize_chirp``): default Hindi voice ``hi-IN-Chirp3-HD-Enceladus``, plain text, no prompt or model. Used by the
  connector scripts (``scripts/tts_lines.py``, ``scripts/tts_check.py``).

Rules this module enforces (plan T12, AGENTS.md "no paid API without approval"):
- The key comes from ``GOOGLE_TTS_API_KEY`` and is sent only in the ``x-goog-api-key`` header, never in a URL, a log line, a cache file,
  an artifact or an error message. API key only: no OAuth, no service account.
- Every synthesis is cached by a hash of its request, so a retry or a re-render never bills twice. A cache hit makes no call.
- Every billed call is counted in a ledger; a monthly character cap (a Setting) refuses the call instead of billing. ``KahaniTts`` then
  falls back to the local Kokoro voice for that sentence and records a visible note: never a silent bill.
- The Gemini request shape is the operator-supplied one (LINEAR16, ``input.prompt`` + ``input.text``, ``voice.modelName``). The Chirp shape is
  ``{"input": {"text"}, "voice": {"languageCode", "name"}, "audioConfig": {"audioEncoding": "LINEAR16", "speakingRate": 1.0}}``.
"""
from __future__ import annotations

import base64
import fcntl
import hashlib
import io
import json
import os
import re
import urllib.error
import urllib.request
import wave
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

ENDPOINT = "https://texttospeech.googleapis.com/v1/text:synthesize"
VOICES_ENDPOINT = "https://texttospeech.googleapis.com/v1/voices"      # listing voices is not billed; it is how a key is checked without spending characters
KEY_ENV = "GOOGLE_TTS_API_KEY"
GEMINI_KEY_ENV = "TUBEFORGE_GEMINI_TTS_KEY"
GEMINI_SA_ENV = "TUBEFORGE_GEMINI_TTS_SA_JSON"
GEMINI_PROJECT_ENV = "TUBEFORGE_GEMINI_TTS_PROJECT"
GEMINI_LEGACY_FALLBACK_ENV = "TUBEFORGE_GEMINI_ALLOW_LEGACY_KEY"
VERTEX_KEY_ENV = "TUBEFORGE_VERTEX_VEO_KEY"
VERTEX_PROJECT_ENV = "TUBEFORGE_VERTEX_VEO_PROJECT"
VERTEX_LOCATION_ENV = "TUBEFORGE_VERTEX_VEO_LOCATION"
VERTEX_GEMINI_TTS_MODEL = "gemini-2.5-flash-tts"
DEFAULT_TECH_GEMINI_PROMPT = "Clear, confident software engineering narrator: crisp articulation, steady natural pace, emphasize key technical concepts cleanly."
TERMS_URL = "https://cloud.google.com/terms/service-terms"
PRICING_URL = "https://cloud.google.com/text-to-speech/pricing"
DEFAULT_CAP = 20_000
PREVIEW_TEXT = "नमस्ते, यह आवाज़ का एक छोटा सा नमूना है।"
MAX_TEXT_CHARS = 5_000
CHIRP_VOICE = "hi-IN-Chirp3-HD-Enceladus"     # default Hindi Chirp 3 HD voice (Cloud Text-to-Speech v1 voice name)
CHIRP_LANGUAGE = "hi-IN"
_LANG = re.compile(r"^[a-z]{2,3}-[A-Z]{2}$")
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")


class GoogleTtsError(RuntimeError):
    """A failure that is safe to show: it never contains the key."""


class GoogleTtsKeyMissing(GoogleTtsError):
    pass


class GoogleTtsCapExceeded(GoogleTtsError):
    def __init__(self, used: int, cap: int, needed: int) -> None:
        super().__init__(f"The monthly Google voice limit would be passed: {used} of {cap} characters used, {needed} needed.")
        self.used, self.cap, self.needed = used, cap, needed


# Gemini voices are language models: they decide which words to lean on from the meaning of the sentence, and take their direction as plain language in
# ``input.prompt`` (no per-word markup; the Chirp 3 HD voices do not accept <emphasis> or <prosody> either). This is the direction Kahani uses for a story
# unless the operator has written their own. 300 characters at most. Not yet tried live: the project's Text-to-Speech API is not enabled (see T12).
# The prompt is sent with every sentence and counts toward the character cap and the bill, so it is kept short.
STORYTELLER_PROMPT = "Calm Hindi storyteller: lean on each sentence's key word, let questions rise and statements settle, pause briefly before a reveal."


# The 30 prebuilt Gemini voices. Google's Cloud documentation labels the gender of only some of them (those are the ones given here; the rest are left unlabelled rather than
# guessed), and says nothing here about how any of them sounds in Hindi: audition them with "Play sample" (Settings, Voice: Google). ``AUDITION_FIRST`` is a starting list
# for a storyteller, not a ranking: the labelled male voices (the reference narrator is a deep male voice), two labelled female voices, and the current default.
GEMINI_VOICES: tuple[tuple[str, str | None], ...] = (
    ("Achernar", "female"), ("Achird", "male"), ("Algenib", "male"), ("Algieba", "male"), ("Alnilam", "male"), ("Aoede", "female"), ("Autonoe", "female"),
    ("Callirrhoe", None), ("Charon", None), ("Despina", None), ("Enceladus", None), ("Erinome", None), ("Fenrir", None), ("Gacrux", None), ("Iapetus", None),
    ("Kore", None), ("Laomedeia", None), ("Leda", None), ("Orus", None), ("Pulcherrima", None), ("Puck", None), ("Rasalgethi", None), ("Sadachbia", None),
    ("Sadaltager", None), ("Schedar", None), ("Sulafat", "female"), ("Umbriel", "male"), ("Vindemiatrix", "female"), ("Zephyr", "female"), ("Zubenelgenubi", "male"),
)
AUDITION_FIRST = ("Algenib", "Alnilam", "Algieba", "Umbriel", "Sulafat", "Vindemiatrix", "Schedar")


def voice_options() -> dict:
    """The voice list for the dashboard: every prebuilt voice, the audition-first ones marked, gender only where Google's table gives it."""
    return {"voices": [{"name": name, "gender": gender, "audition_first": name in AUDITION_FIRST} for name, gender in GEMINI_VOICES],
            "note": "Gender is shown only where Google's documentation states it. Nothing here says how a voice sounds in Hindi: play a sample."}


@dataclass(frozen=True)
class VoiceConfig:
    language_code: str = "hi-IN"
    model_name: str = "gemini-3.1-flash-tts-preview"
    voice_name: str = "Schedar"
    prompt: str = "Read aloud in a warm, welcoming tone."
    speaking_rate: float = 1.0

    def validated(self) -> "VoiceConfig":
        if not _LANG.match(self.language_code):
            raise ValueError("Language must look like hi-IN.")
        if not _NAME.match(self.model_name):
            raise ValueError("Model name may use letters, digits, dots, dashes and underscores (up to 80 characters).")
        if not _NAME.match(self.voice_name):
            raise ValueError("Voice name may use letters, digits, dots, dashes and underscores (up to 80 characters).")
        if not 0 < len(self.prompt.strip()) <= 300:
            raise ValueError("The speaking style must be 1 to 300 characters.")
        if not 0.5 <= float(self.speaking_rate) <= 2.0:
            raise ValueError("Speaking rate must be between 0.5 and 2.0.")
        return VoiceConfig(self.language_code, self.model_name, self.voice_name, self.prompt.strip(), round(float(self.speaking_rate), 3))


class ConfigStore:
    """The operator's chosen voice, kept in one small JSON file (no secrets)."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def load(self) -> VoiceConfig:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            return VoiceConfig(**{k: raw[k] for k in asdict(VoiceConfig()) if k in raw}).validated()
        except (OSError, ValueError, TypeError):
            return VoiceConfig()

    def save(self, config: VoiceConfig, actor: str) -> VoiceConfig:
        config = config.validated()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({**asdict(config), "changed_by": actor, "changed_at": datetime.now(UTC).isoformat()}, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)
        return config


def cache_key(text: str, config: VoiceConfig) -> str:
    return hashlib.sha256(json.dumps([text, config.language_code, config.model_name, config.voice_name, config.prompt, config.speaking_rate],
                                     ensure_ascii=False).encode("utf-8")).hexdigest()


def chirp_cache_key(text: str, voice: str, language_code: str, speaking_rate: float, applied: list | tuple = ()) -> str:
    """A key that can never equal a Gemini key: the first field names the request family. ``applied`` is the lexicon entries that
    change this text (``applicable_pronunciations``), so editing an entry that does not occur in the line keeps its cache."""
    return hashlib.sha256(json.dumps(["chirp3-hd", text, language_code, voice, round(float(speaking_rate), 3),
                                      [list(entry) for entry in applied]], ensure_ascii=False).encode("utf-8")).hexdigest()


# --- Chirp 3 HD pronunciation lexicon -------------------------------------------------------------------------------------------------------
# Google's Chirp 3 HD page (docs.cloud.google.com/text-to-speech/docs/chirp3-hd) says it supports custom pronunciations as IPA or X-SAMPA
# for words in the input text, given as ``input.custom_pronunciations`` with ``phrase``, ``phonetic_encoding`` and ``pronunciation``, and that
# bracket tags are not pronunciation markup (only ``[pause ...]`` works, and only in the ``markup`` field). It does not say how several
# pronunciations combine in one request, and the page's example shows one object, so a line with more than one applicable entry is refused.
# SSML is not used: it is documented for synchronous requests only and is not needed for word-level pronunciation.
PRONUNCIATIONS_PATH = Path(__file__).resolve().parents[4] / "config" / "pronunciations.json"
_ENCODINGS = {"ipa": "PHONETIC_ENCODING_IPA", "x-sampa": "PHONETIC_ENCODING_X_SAMPA"}
_BRACKETS = re.compile(r"[\[\]]")


def pronunciations_path() -> Path:
    return Path(os.environ.get("TUBEFORGE_PRONUNCIATIONS", str(PRONUNCIATIONS_PATH)))


def load_lexicon(path: Path | None = None) -> dict[str, tuple[str, str]]:
    """``{"phrase": "pronunciation"}`` or ``{"phrase": {"pronunciation": ..., "encoding": "ipa" | "x-sampa"}}`` -> {phrase: (pronunciation, encoding)}.
    A missing file is an empty lexicon. A malformed file is refused, never silently ignored."""
    path = path or pronunciations_path()
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8")).get("entries", {})
    except (ValueError, AttributeError) as error:
        raise GoogleTtsError(f"{path.name} is not valid JSON with an \"entries\" object.") from error
    lexicon: dict[str, tuple[str, str]] = {}
    for phrase, value in raw.items():
        if isinstance(value, str):
            pron, encoding = value, "ipa"
        elif isinstance(value, dict):
            pron, encoding = value.get("pronunciation", ""), str(value.get("encoding", "ipa")).lower()
        else:
            raise GoogleTtsError(f"Pronunciation for {phrase!r} must be a string or an object.")
        if not phrase.strip() or len(phrase) > 100 or not pron.strip() or len(pron) > 200 or encoding not in _ENCODINGS:
            raise GoogleTtsError(f"Pronunciation entry {phrase!r} needs a phrase (up to 100 characters), a pronunciation (up to 200) and encoding ipa or x-sampa.")
        lexicon[phrase] = (pron.strip(), encoding)
    return lexicon


def applicable_pronunciations(text: str, lexicon: dict[str, tuple[str, str]]) -> list[tuple[str, str, str]]:
    return sorted((phrase, pron, enc) for phrase, (pron, enc) in lexicon.items() if phrase in text)


class Ledger:
    """Append-only count of billed characters, one JSON line per billed call (no text, no key)."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def add(self, characters: int, now: datetime) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            stream.write(json.dumps({"at": now.isoformat(), "chars": int(characters)}) + "\n")

    def total(self, *, since: datetime) -> int:
        total = 0
        try:
            for line in self.path.read_text(encoding="utf-8").splitlines():
                try:
                    row = json.loads(line)
                    if datetime.fromisoformat(row["at"]) >= since:
                        total += int(row["chars"])
                except (ValueError, KeyError, TypeError):
                    continue
        except OSError:
            return 0
        return total

    def month_total(self, now: datetime) -> int:
        return self.total(since=now.replace(day=1, hour=0, minute=0, second=0, microsecond=0))

    def day_total(self, now: datetime) -> int:
        return self.total(since=now.replace(hour=0, minute=0, second=0, microsecond=0))


Transport = Callable[[str, dict, bytes, float], tuple[int, bytes]]


def urllib_transport(url: str, headers: dict, body: bytes, timeout: float) -> tuple[int, bytes]:
    """POST ``body``, or GET when there is no body (voice listing)."""
    request = urllib.request.Request(url, data=body or None, headers=headers, method="POST" if body else "GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed https endpoint, see ``GoogleTtsClient.endpoint``
            return response.status, response.read(25_000_000)
    except urllib.error.HTTPError as error:
        return error.code, error.read(200_000)
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise GoogleTtsError("Could not reach the Google voice service. Check the network and try again.") from error


@dataclass(frozen=True)
class Synthesis:
    wav: bytes
    cached: bool
    characters: int
    input_tokens: int = 0
    output_tokens: int = 0
    audio_seconds: float = 0.0
    provider_model: str = ""


def _pcm_to_wav(pcm_bytes: bytes, sample_rate: int = 24000, channels: int = 1, sample_width: int = 2) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as out:
        out.setnchannels(channels)
        out.setsampwidth(sample_width)
        out.setframerate(sample_rate)
        out.writeframes(pcm_bytes)
    return buf.getvalue()


def vertex_gemini_cache_key(text: str, voice: str, language_code: str, model: str, style_prompt: str) -> str:
    blob = json.dumps(["vertex-gemini-tts", model, voice, language_code, style_prompt, text], ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:32]


def decode_wav(wav: bytes) -> tuple[np.ndarray, int]:
    """LINEAR16 reply to mono float32 samples and the sample rate."""
    try:
        with wave.open(io.BytesIO(wav), "rb") as source:
            rate, width, channels = source.getframerate(), source.getsampwidth(), source.getnchannels()
            frames = source.readframes(source.getnframes())
    except (wave.Error, EOFError) as error:
        raise GoogleTtsError("Google returned audio that is not a WAV file.") from error
    if width != 2:
        raise GoogleTtsError("Google returned audio that is not 16-bit.")
    samples = np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1)
    return samples, int(rate)


def _seconds(wav: bytes) -> float:
    with wave.open(io.BytesIO(wav), "rb") as source:
        return round(source.getnframes() / source.getframerate(), 2)


class GoogleTtsClient:
    def __init__(self, root: Path, *, api_key: Callable[[], str | None] | None = None, transport: Transport | None = None,
                 clock: Callable[[], datetime] | None = None, cap: Callable[[], int] | None = None, endpoint: str = ENDPOINT,
                 timeout: float = 60.0) -> None:
        self.root = Path(root)
        self._explicit_api_key = api_key is not None
        self._key = api_key or (lambda: os.environ.get(KEY_ENV))
        self._transport = transport or urllib_transport
        self._clock = clock or (lambda: datetime.now(UTC))
        self._cap = cap or default_cap
        self.endpoint = endpoint          # only tests point this elsewhere; it is not an operator setting
        self.timeout = timeout
        self.cache_dir = self.root / "audio"
        self.ledger = Ledger(self.root / "ledger.jsonl")

    @property
    def key_is_set(self) -> bool:
        return bool((self._key() or "").strip())

    @property
    def gemini_key_is_set(self) -> bool:
        sa_raw = (os.environ.get(GEMINI_SA_ENV) or "").strip()
        if sa_raw and Path(sa_raw).expanduser().is_file():
            return True
        if (os.environ.get(GEMINI_KEY_ENV) or "").strip():
            return True
        if self._explicit_api_key or (os.environ.get(GEMINI_LEGACY_FALLBACK_ENV) or "").strip() == "1":
            return self.key_is_set
        return False

    def usage(self) -> dict:
        now = self._clock()
        used, cap = self.ledger.month_total(now), int(self._cap())
        return {"month_characters": used, "day_characters": self.ledger.day_total(now), "monthly_cap": cap, "remaining": max(cap - used, 0)}

    def synthesize(self, text: str, config: VoiceConfig) -> Synthesis:
        text = text.strip()
        config = config.validated()
        self._check_text(text)
        key = cache_key(text, config)
        cached = self._cached(key)
        if cached is not None:
            return cached                                           # a cache hit never calls Google and is never counted
        headers, secret_to_redact = self._gemini_auth_headers()
        needed = len(text) + len(config.prompt)
        now = self._check_cap(needed)
        body = json.dumps({
            "audioConfig": {"audioEncoding": "LINEAR16", "pitch": 0, "speakingRate": config.speaking_rate},
            "input": {"prompt": config.prompt, "text": text},
            "voice": {"languageCode": config.language_code, "modelName": config.model_name, "name": config.voice_name},
        }, ensure_ascii=False).encode("utf-8")
        wav = self._post_audio_headers(body, headers, secret_to_redact)
        return self._store(key, wav, needed, now)

    def synthesize_chirp(self, text: str, voice: str = CHIRP_VOICE, language_code: str = CHIRP_LANGUAGE, speaking_rate: float = 1.0,
                         lexicon: dict[str, tuple[str, str]] | None = None,
                         *, normalize_tech_abbreviations: bool = True) -> Synthesis:
        """One Chirp 3 HD line. Same key, cache, cap and ledger as ``synthesize``; billed per character of the spoken text sent to Google.

        For English (``en-*``), common uppercase tech abbreviations (``AI`` -> ``A I``, ``DSA`` -> ``D S A``, etc.)
        are spaced automatically via ``speech_text.prepare_chirp_english`` so scripts and captions stay clean.
        Pronunciations come from the lexicon (default ``config/pronunciations.json``), never from bracket notes in the text;
        phrases explicitly present in the lexicon are not spaced so custom pronunciations still match."""
        text = text.strip()
        if _BRACKETS.search(text):
            raise GoogleTtsError("Chirp 3 HD does not read bracket notes such as [whisper]; put the pronunciation in config/pronunciations.json instead.")
        if not _LANG.match(language_code):
            raise GoogleTtsError("Language must look like hi-IN.")
        if not _NAME.match(voice):
            raise GoogleTtsError("Voice name may use letters, digits, dots, dashes and underscores (up to 80 characters).")
        if not 0.5 <= float(speaking_rate) <= 2.0:
            raise GoogleTtsError("Speaking rate must be between 0.5 and 2.0.")
        lexicon = load_lexicon() if lexicon is None else lexicon
        if normalize_tech_abbreviations and language_code.split("-")[0].casefold() == "en":
            from tubeforge.media.speech_text import prepare_chirp_english
            spoken = prepare_chirp_english(text, exclude=lexicon.keys())
        else:
            spoken = text
        self._check_text(spoken)
        rate = round(float(speaking_rate), 3)
        applied = applicable_pronunciations(spoken, lexicon)
        if len(applied) > 1:
            raise GoogleTtsError(f"This line has {len(applied)} pronunciation entries ({', '.join(p for p, _, _ in applied)}); Chirp 3 HD takes one per "
                                 "request in the documented shape, so keep one of them in a line.")
        key = chirp_cache_key(spoken, voice, language_code, rate, applied)
        cached = self._cached(key)
        if cached is not None:
            return cached
        secret = self._secret()
        needed = len(spoken)
        now = self._check_cap(needed)
        request_input: dict = {"text": spoken}
        if applied:
            phrase, pron, enc = applied[0]
            request_input["custom_pronunciations"] = {"phrase": phrase, "phonetic_encoding": _ENCODINGS[enc], "pronunciation": pron}
        body = json.dumps({
            "input": request_input,
            "voice": {"languageCode": language_code, "name": voice},
            "audioConfig": {"audioEncoding": "LINEAR16", "speakingRate": rate},
        }, ensure_ascii=False).encode("utf-8")
        wav = self._post_audio(body, secret)
        meta = {"provider": "google-cloud-tts", "api": "text:synthesize v1", "model": "chirp3-hd", "voice": voice, "language": language_code,
                "speaking_rate": rate, "characters": needed, "seconds": _seconds(wav),
                "pronunciations": [{"phrase": p, "encoding": e, "pronunciation": pr} for p, pr, e in applied]}
        return self._store(key, wav, needed, now, meta)

    def synthesize_vertex_gemini(
        self,
        text: str,
        *,
        voice: str = "Charon",
        language_code: str = "en-US",
        model: str = VERTEX_GEMINI_TTS_MODEL,
        style_prompt: str = DEFAULT_TECH_GEMINI_PROMPT,
        normalize_tech_abbreviations: bool = True,
    ) -> Synthesis:
        """Synthesize speech via Vertex AI regional Gemini TTS (``TUBEFORGE_VERTEX_VEO_KEY``).

        Cached by request hash; returns 24 kHz mono LINEAR16 WAV plus exact ``usageMetadata`` token counts.
        """
        import time as _time

        text = text.strip()
        if _BRACKETS.search(text):
            raise GoogleTtsError("Gemini TTS text should not contain bracket markup.")
        if not _LANG.match(language_code):
            raise GoogleTtsError("Language must look like en-US or hi-IN.")
        # Accept either bare Gemini voice name ("Charon") or Chirp-style name ("en-US-Chirp3-HD-Charon")
        voice_name = voice.split("-Chirp3-HD-")[-1].strip()
        if not _NAME.match(voice_name):
            raise GoogleTtsError("Voice name is invalid.")
        if not _NAME.match(model):
            raise GoogleTtsError("Model name is invalid.")
        if normalize_tech_abbreviations and language_code.split("-")[0].casefold() == "en":
            from tubeforge.media.speech_text import prepare_chirp_english
            spoken = prepare_chirp_english(text)
        else:
            spoken = text
        self._check_text(spoken)
        prompt_text = (style_prompt or "").strip()[:300]
        key = vertex_gemini_cache_key(spoken, voice_name, language_code, model, prompt_text)
        cached = self._cached(key)
        if cached is not None:
            return cached

        api_key = (os.environ.get(VERTEX_KEY_ENV) or "").strip()
        project = (os.environ.get(VERTEX_PROJECT_ENV) or "").strip()
        location = (os.environ.get(VERTEX_LOCATION_ENV) or "us-central1").strip()
        if not api_key or not project:
            raise GoogleTtsKeyMissing(f"Vertex Gemini TTS requires {VERTEX_KEY_ENV} and {VERTEX_PROJECT_ENV}.")
        needed = len(spoken)
        now = self._check_cap(needed)

        url = f"https://{location}-aiplatform.googleapis.com/v1/projects/{project}/locations/{location}/publishers/google/models/{model}:generateContent"
        user_msg = f"{prompt_text}\n\nSpeak the following text verbatim without adding or skipping words:\n{spoken}" if prompt_text else spoken
        body = json.dumps({
            "contents": [{"role": "user", "parts": [{"text": user_msg}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice_name}}},
            },
        }, ensure_ascii=False).encode("utf-8")
        headers = {"content-type": "application/json; charset=utf-8", "x-goog-api-key": api_key}

        last_err: tuple[int, bytes] | None = None
        payload_bytes = b""
        for attempt in range(3):
            status, payload_bytes = self._transport(url, headers, body, max(self.timeout, 90.0))
            if status == 200:
                last_err = None
                break
            last_err = (status, payload_bytes)
            if status in (429, 500, 502, 503, 504) and attempt < 2:
                _time.sleep(1.5 * (attempt + 1))
                continue
            break
        if last_err is not None:
            raise GoogleTtsError(self._failure(last_err[0], last_err[1], api_key))

        try:
            doc = json.loads(payload_bytes)
            part = doc["candidates"][0]["content"]["parts"][0]["inlineData"]
            raw = base64.b64decode(part["data"], validate=True)
            mime = str(part.get("mimeType") or "")
        except (ValueError, KeyError, IndexError, TypeError) as error:
            raise GoogleTtsError("Vertex Gemini TTS answered without usable audio.") from error

        if raw[:4] == b"RIFF":
            wav = raw
        else:
            rate_match = re.search(r"rate=(\d+)", mime)
            rate = int(rate_match.group(1)) if rate_match else 24000
            wav = _pcm_to_wav(raw, sample_rate=rate)
        decode_wav(wav)

        usage = doc.get("usageMetadata") or {}
        in_tok = int(usage.get("promptTokenCount") or 0)
        out_tok = int(usage.get("candidatesTokenCount") or 0)
        secs = _seconds(wav)
        meta = {
            "provider": "vertex-gemini-tts",
            "api": "aiplatform generateContent",
            "model": model,
            "voice": voice_name,
            "language": language_code,
            "characters": needed,
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "seconds": secs,
        }
        return self._store(key, wav, needed, now, meta, input_tokens=in_tok, output_tokens=out_tok, audio_seconds=secs, provider_model=model)

    @staticmethod
    def _check_text(text: str) -> None:
        if not text:
            raise GoogleTtsError("There is no text to speak.")
        if len(text) > MAX_TEXT_CHARS:
            raise GoogleTtsError(f"Google voice takes at most {MAX_TEXT_CHARS} characters at once.")

    def _cached(self, key: str) -> Synthesis | None:
        path = self.cache_dir / f"{key}.wav"
        if not path.is_file():
            return None
        wav = path.read_bytes()
        secs = _seconds(wav)
        model = ""
        sidecar = self.cache_dir / f"{key}.json"
        if sidecar.is_file():
            try:
                model = str(json.loads(sidecar.read_text(encoding="utf-8")).get("model") or "")
            except (OSError, ValueError):
                pass
        return Synthesis(wav, True, 0, 0, 0, secs, model)

    def _secret(self) -> str:
        secret = (self._key() or "").strip()
        if not secret:
            raise GoogleTtsKeyMissing("GOOGLE_TTS_API_KEY is not set, so the Google voice cannot be used.")
        return secret

    def _check_cap(self, needed: int) -> datetime:
        now = self._clock()
        used, cap = self.ledger.month_total(now), int(self._cap())
        if used + needed > cap:
            raise GoogleTtsCapExceeded(used, cap, needed)           # never a silent bill
        return now

    def _gemini_auth_headers(self) -> tuple[dict[str, str], str]:
        """Separate auth for Gemini TTS so Chirp 3 HD stays on GOOGLE_TTS_API_KEY (GCP trial credits)."""
        sa_path_raw = (os.environ.get(GEMINI_SA_ENV) or "").strip()
        if sa_path_raw:
            sa_path = Path(sa_path_raw).expanduser()
            if not sa_path.is_file():
                raise GoogleTtsKeyMissing(f"{GEMINI_SA_ENV} points to a missing file.")
            try:
                from google.auth.transport.requests import Request as GoogleAuthRequest
                from google.oauth2 import service_account
                creds = service_account.Credentials.from_service_account_file(
                    str(sa_path), scopes=["https://www.googleapis.com/auth/cloud-platform"],
                )
                creds.refresh(GoogleAuthRequest())
                token = str(creds.token or "").strip()
                if not token:
                    raise GoogleTtsError("Service account did not yield a bearer token.")
                project = (os.environ.get(GEMINI_PROJECT_ENV) or getattr(creds, "project_id", "") or "").strip()
                headers = {"content-type": "application/json; charset=utf-8", "authorization": f"Bearer {token}"}
                if project:
                    headers["x-goog-user-project"] = project
                return headers, token
            except GoogleTtsError:
                raise
            except Exception as error:
                raise GoogleTtsError(f"Could not mint Vertex OAuth token for Gemini TTS: {type(error).__name__}") from error
        gemini_key = (os.environ.get(GEMINI_KEY_ENV) or "").strip()
        if gemini_key:
            return {"content-type": "application/json; charset=utf-8", "x-goog-api-key": gemini_key}, gemini_key
        if self._explicit_api_key or (os.environ.get(GEMINI_LEGACY_FALLBACK_ENV) or "").strip() == "1":
            secret = self._secret()
            return {"content-type": "application/json; charset=utf-8", "x-goog-api-key": secret}, secret
        raise GoogleTtsKeyMissing(
            f"Gemini TTS requires {GEMINI_SA_ENV} or {GEMINI_KEY_ENV} (kept separate from {KEY_ENV} for Chirp 3 HD). "
            f"Set {GEMINI_LEGACY_FALLBACK_ENV}=1 only if you explicitly want Gemini TTS to reuse {KEY_ENV}."
        )

    def _post_audio_headers(self, body: bytes, headers: dict[str, str], secret_to_redact: str) -> bytes:
        status, payload = self._transport(self.endpoint, headers, body, self.timeout)
        if status != 200:
            raise GoogleTtsError(self._failure(status, payload, secret_to_redact))
        try:
            wav = base64.b64decode(json.loads(payload)["audioContent"], validate=True)
        except (ValueError, KeyError, TypeError) as error:
            raise GoogleTtsError("Google answered without usable audio.") from error
        decode_wav(wav)                                              # refuse anything that is not 16-bit WAV before caching it
        return wav

    def _post_audio(self, body: bytes, secret: str) -> bytes:
        return self._post_audio_headers(body, {"content-type": "application/json; charset=utf-8", "x-goog-api-key": secret}, secret)

    def _store(
        self,
        key: str,
        wav: bytes,
        needed: int,
        now: datetime,
        meta: dict | None = None,
        *,
        input_tokens: int = 0,
        output_tokens: int = 0,
        audio_seconds: float | None = None,
        provider_model: str = "",
    ) -> Synthesis:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        path = self.cache_dir / f"{key}.wav"
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(wav)
        tmp.replace(path)
        secs = _seconds(wav) if audio_seconds is None else audio_seconds
        model = provider_model or (str(meta.get("model") or "") if meta else "")
        if meta is not None:                                         # sidecar: metadata only, never the key
            sidecar = self.cache_dir / f"{key}.json"
            sidecar.write_text(json.dumps({**meta, "created": now.isoformat(timespec="seconds")}, ensure_ascii=False, indent=1), encoding="utf-8")
        self.ledger.add(needed, now)
        return Synthesis(wav, False, needed, input_tokens, output_tokens, secs, model)

    def list_voices(self, language_code: str = "hi-IN") -> list[dict]:
        """The voices Google reports for a language. Not billed and not counted: this is how a key is checked without spending characters."""
        if not _LANG.match(language_code):
            raise GoogleTtsError("Language must look like hi-IN.")
        secret = (self._key() or "").strip()
        if not secret:
            raise GoogleTtsKeyMissing("GOOGLE_TTS_API_KEY is not set, so the Google voice cannot be used.")
        status, payload = self._transport(f"{VOICES_ENDPOINT}?languageCode={language_code}", {"x-goog-api-key": secret}, b"", self.timeout)
        if status != 200:
            raise GoogleTtsError(self._failure(status, payload, secret))
        try:
            voices = json.loads(payload).get("voices", [])
            return [{"name": str(v["name"]), "gender": str(v.get("ssmlGender", "")).lower() or None, "rate": v.get("naturalSampleRateHertz")} for v in voices]
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            raise GoogleTtsError("Google answered the voice list in a form this page cannot read.") from error

    def check(self, language_code: str = "hi-IN") -> dict:
        """Does the key work for this service? ``{"ok": True, "voices": n}``; raises ``GoogleTtsError`` with the plain reason when it does not."""
        voices = self.list_voices(language_code)
        return {"ok": True, "language": language_code, "voices": len(voices), "sample": [v["name"] for v in voices[:5]]}

    @staticmethod
    def _failure(status: int, payload: bytes, secret: str) -> str:
        reason = ""
        try:
            reason = str(json.loads(payload).get("error", {}).get("message", ""))[:200]
        except (ValueError, AttributeError):
            pass
        reason = reason.replace(secret, "[key]")
        hint = {400: "Check the model, voice and language.", 401: "The key was refused.", 403: "The key is not allowed to use this service (is the Text-to-Speech API enabled for it?).",
                404: "That model or voice was not found.", 429: "Google is rate-limiting this key; try again later."}.get(status, "")
        return f"Google voice failed (HTTP {status}). {hint} {reason}".strip()


def default_cap() -> int:
    from tubeforge.core import runtime_settings

    return int(runtime_settings.shared().value("google_tts.monthly_char_cap", DEFAULT_CAP))


def local_fallback_allowed() -> bool:
    """Setting ``voice.local_fallback`` (default off): may a Google failure fall back to the local Kokoro voice?"""
    from tubeforge.core import runtime_settings

    return bool(runtime_settings.shared().value("voice.local_fallback", False))


def google_enabled() -> bool:
    from tubeforge.core import runtime_settings

    return bool(runtime_settings.shared().value("google_tts.enabled", False))


def default_root() -> Path:
    return Path(os.environ.get("TUBEFORGE_GOOGLE_TTS_ROOT", "data/cache/google_tts"))


def default_config_path() -> Path:
    return Path(os.environ.get("TUBEFORGE_GOOGLE_TTS_CONFIG", "data/config/google-tts.json"))


class KahaniTts:
    """The ``tts(text, voice) -> (samples, rate)`` callable the kahani producer takes: Google first, Kokoro when Google cannot be used.

    A sentence that falls back is listed in ``notes`` with the plain reason, so the render report and the review can show it.
    """

    def __init__(self, client: GoogleTtsClient, config: VoiceConfig, fallback: Callable[[str, str], tuple[np.ndarray, int]]) -> None:
        if config.prompt.strip() == VoiceConfig().prompt:          # the generic default: a story gets the storyteller direction; a prompt the operator wrote is kept
            config = replace(config, prompt=STORYTELLER_PROMPT)
        self.client, self.config, self.fallback = client, config.validated(), fallback
        self.notes: list[str] = []
        self.google_sentences = 0
        self.fallback_sentences = 0
        self._disabled: str | None = None

    def __call__(self, text: str, voice: str) -> tuple[np.ndarray, int]:
        if self._disabled is None:
            try:
                result = self.client.synthesize(text, self.config)
                self.google_sentences += 1
                return decode_wav(result.wav)
            except GoogleTtsCapExceeded as error:
                self._disabled = f"{error} Kokoro is used from here on."
            except GoogleTtsKeyMissing as error:
                self._disabled = f"{error} Kokoro is used instead."
            except GoogleTtsError as error:
                self._disabled = f"{error} Kokoro is used from here on."
            self.notes.append(self._disabled)
            if not local_fallback_allowed():
                raise GoogleTtsError(self._disabled.replace(" Kokoro is used from here on.", "").replace(" Kokoro is used instead.", "")
                                     + " The local fallback voice is off in Settings (\"Fall back to the local Kokoro voice when Google fails\"), so this render stops.")
        elif not local_fallback_allowed():
            raise GoogleTtsError(f"{self._disabled} The local fallback voice is off in Settings, so this render stops.")
        self.fallback_sentences += 1
        return self.fallback(text, voice)

    def license_entries(self, kokoro_license: dict) -> list[dict]:
        """Describe every provider actually used, including a partial fallback."""
        entries = [self.license_entry()] if self.google_sentences else []
        if self.fallback_sentences:
            entries.append({**kokoro_license, "fallback_sentences": self.fallback_sentences, "notes": list(self.notes)})
        return entries

    def summary(self) -> dict:
        """What Google actually did for this video, for the audio provenance."""
        return {"source": "google" if self.google_sentences else "local", "voice": self.config.voice_name, "model": self.config.model_name,
                "prompt": self.config.prompt, "google_sentences": self.google_sentences, "fallback_sentences": self.fallback_sentences, "notes": list(self.notes)}

    def license_entry(self) -> dict:
        used = self.google_sentences > 0
        return {
            "asset": "voice", "provider": "google-cloud-tts" if used else "kokoro", "model": self.config.model_name if used else "kokoro-v1.0",
            "voice_id": self.config.voice_name if used else None, "language": self.config.language_code, "terms": TERMS_URL, "pricing": PRICING_URL,
            "google_sentences": self.google_sentences, "fallback_sentences": self.fallback_sentences, "notes": list(self.notes),
            "note": "Synthetic narration; Google Cloud Text-to-Speech is a paid service used under Google's terms. Disclose it as synthetic.",
        }


def kahani_voice(fallback: Callable[[str, str], tuple[np.ndarray, int]], voice_source: str | None, google_voice: str | None, *,
                 client: GoogleTtsClient | None = None, store: ConfigStore | None = None):
    """The narrator callable for one Kahani Short.

    ``voice_source`` is this video's choice: ``"local"`` (the free Kokoro voice), ``"google"``, or ``None`` to follow Settings ("Use the Google voice for kahani Shorts").
    ``google_voice`` names one of the Gemini voices for this video; ``None`` uses the voice saved in Settings. A video that asks for Google outright while no key is set fails
    here with the reason, rather than quietly sounding like Kokoro; a Settings-wide default falls back to Kokoro per sentence with a visible note instead.
    """
    use_google = voice_source == "google" or (voice_source is None and google_enabled())
    if not use_google:
        return fallback
    client = client or GoogleTtsClient(default_root())
    if voice_source == "google" and not client.gemini_key_is_set:
        raise GoogleTtsKeyMissing(
            f"This video asks for the Google Gemini voice, but neither {GEMINI_SA_ENV} nor {GEMINI_KEY_ENV} is set "
            f"(Chirp 3 HD stays on {KEY_ENV}). Configure a Gemini credential, set {GEMINI_LEGACY_FALLBACK_ENV}=1, or choose the local voice."
        )
    config = (store or ConfigStore(default_config_path())).load()
    if google_voice:
        config = replace(config, voice_name=google_voice)
    return KahaniTts(client, config, fallback)
