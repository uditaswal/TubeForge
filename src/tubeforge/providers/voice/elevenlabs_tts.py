"""Optional ElevenLabs text-to-speech by API key: a paid external API, nothing is called unless a script or the app asks for it.

Rules this module enforces (same as ``google_tts``; AGENTS.md "no paid API without approval"):
- The key comes from ``ELEVENLABS_API_KEY`` and is sent only in the ``xi-api-key`` header, never in a URL, a log line, a cache or sidecar file,
  a ledger row or an error message.
- Every synthesis is cached by a content hash of (text, voice, model, language, voice settings). A cache hit makes no call at all, and
  each cached WAV has a JSON sidecar with its metadata (no key).
- Every billed call is counted in a ledger; the monthly character cap (Setting ``elevenlabs_tts.monthly_char_cap``) refuses the call before it is sent.
- The voice and the model are found by name in the account's own lists (``GET /v1/voices``, ``GET /v1/models``): default voice ``Viraj``,
  default model ``Eleven v4``. Nothing is guessed. ``ELEVENLABS_VOICE_ID`` and ``ELEVENLABS_MODEL_ID`` skip the lookup for the default names.
- Output is ``pcm_24000`` (raw 16-bit mono PCM, 24 kHz), wrapped here into a WAV, so no ffmpeg step is needed.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import urllib.error
import urllib.request
import wave
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from tubeforge.providers.voice.google_tts import Ledger

BASE_URL = "https://api.elevenlabs.io"
KEY_ENV = "ELEVENLABS_API_KEY"
VOICE_ID_ENV = "ELEVENLABS_VOICE_ID"          # optional: the id of the default voice, to skip the name lookup
MODEL_ID_ENV = "ELEVENLABS_MODEL_ID"          # optional: the id of the default model, to skip the name lookup
DEFAULT_VOICE_NAME = "Viraj - Energetic, Clear Narrator"
DEFAULT_MODEL_NAME = "Eleven v4"
KNOWN_MODEL_IDS = {"Eleven v4": "eleven_v4"}   # measured 6 Dec: the API accepted eleven_v4 for TTS
DEFAULT_LANGUAGE = "hi"
DEFAULT_CAP = 10_000
OUTPUT_FORMAT = "pcm_24000"
SAMPLE_RATE = 24_000
MAX_TEXT_CHARS = 5_000
_ID = re.compile(r"^[A-Za-z0-9_.-]{4,80}$")       # voice ids are alphanumeric; model ids look like eleven_multilingual_v2


class ElevenLabsError(RuntimeError):
    """A failure that is safe to show: it never contains the key."""


class ElevenLabsKeyMissing(ElevenLabsError):
    pass


class ElevenLabsCapExceeded(ElevenLabsError):
    def __init__(self, used: int, cap: int, needed: int) -> None:
        super().__init__(f"The monthly ElevenLabs limit would be passed: {used} of {cap} characters used, {needed} needed.")
        self.used, self.cap, self.needed = used, cap, needed


Transport = Callable[[str, dict, bytes, float], tuple[int, bytes]]


def _transport(url: str, headers: dict, body: bytes, timeout: float) -> tuple[int, bytes]:
    """POST ``body``, or GET when there is no body."""
    request = urllib.request.Request(url, data=body or None, headers=headers, method="POST" if body else "GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed https endpoint (BASE_URL)
            return response.status, response.read(25_000_000)
    except urllib.error.HTTPError as error:
        return error.code, error.read(200_000)
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise ElevenLabsError("Could not reach ElevenLabs. Check the network and try again.") from error


@dataclass(frozen=True)
class Synthesis:
    wav: bytes
    cached: bool
    characters: int


def pcm_to_wav(pcm: bytes, rate: int = SAMPLE_RATE) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1), out.setsampwidth(2), out.setframerate(rate), out.writeframes(pcm)
    return buffer.getvalue()


def default_cap() -> int:
    from tubeforge.core import runtime_settings

    return int(runtime_settings.shared().value("elevenlabs_tts.monthly_char_cap", DEFAULT_CAP))


def default_root() -> Path:
    return Path(os.environ.get("TUBEFORGE_ELEVENLABS_TTS_ROOT", "data/cache/elevenlabs_tts"))


class ElevenLabsClient:
    def __init__(self, root: Path, *, api_key: Callable[[], str | None] | None = None, transport: Transport | None = None,
                 clock: Callable[[], datetime] | None = None, cap: Callable[[], int] | None = None, base_url: str = BASE_URL,
                 timeout: float = 60.0) -> None:
        self.root = Path(root)
        self._key = api_key or (lambda: os.environ.get(KEY_ENV))
        self._transport = transport or _transport
        self._clock = clock or (lambda: datetime.now(UTC))
        self._cap = cap or default_cap
        self.base_url = base_url          # only tests point this elsewhere; it is not an operator setting
        self.timeout = timeout
        self.cache_dir = self.root / "audio"
        self.ledger = Ledger(self.root / "ledger.jsonl")
        self._resolved: dict[tuple[str, str], str] = {}

    @property
    def key_is_set(self) -> bool:
        return bool((self._key() or "").strip())

    def usage(self) -> dict:
        now = self._clock()
        used, cap = self.ledger.month_total(now), int(self._cap())
        return {"month_characters": used, "monthly_cap": cap, "remaining": max(cap - used, 0)}

    # --- connection checks (not billed, not counted) -------------------------------------------------------------------------------------

    def user_quota(self) -> dict:
        """The account's character quota from ``GET /v1/user``. Never the key."""
        data = self._json("/v1/user", self._secret())
        sub = data.get("subscription") if isinstance(data, dict) else None
        try:
            used, limit = int(sub["character_count"]), int(sub["character_limit"])
        except (TypeError, KeyError, ValueError) as error:
            raise ElevenLabsError("ElevenLabs answered the account in a form this check cannot read.") from error
        return {"used": used, "limit": limit, "remaining": max(limit - used, 0)}

    def list_voices(self) -> list[dict]:
        data = self._json("/v1/voices", self._secret())
        try:
            return [{"voice_id": str(v["voice_id"]), "name": str(v["name"])} for v in data["voices"]]
        except (TypeError, KeyError) as error:
            raise ElevenLabsError("ElevenLabs answered the voice list in a form this check cannot read.") from error

    def list_models(self) -> list[dict]:
        data = self._json("/v1/models", self._secret())
        rows = data if isinstance(data, list) else (data.get("models", []) if isinstance(data, dict) else [])
        try:
            return [{"model_id": str(m["model_id"]), "name": str(m["name"]), "tts": m.get("can_do_text_to_speech")} for m in rows]
        except (TypeError, KeyError) as error:
            raise ElevenLabsError("ElevenLabs answered the model list in a form this check cannot read.") from error

    def resolve_voice(self, name: str = DEFAULT_VOICE_NAME, *, use_env: bool = True) -> str:
        """The voice id for a voice name in this account. ``ELEVENLABS_VOICE_ID`` is used only for the default voice name (``use_env=False`` looks up by name anyway)."""
        env_id = (os.environ.get(VOICE_ID_ENV) or "").strip() if use_env and name == DEFAULT_VOICE_NAME else ""
        if env_id:
            return _checked_id(env_id, VOICE_ID_ENV)
        return self._lookup(("voice", name), name, self.list_voices(), "voice", VOICE_ID_ENV)

    def resolve_model(self, name: str = DEFAULT_MODEL_NAME, *, use_env: bool = True) -> str:
        env_id = (os.environ.get(MODEL_ID_ENV) or "").strip() if use_env and name == DEFAULT_MODEL_NAME else ""
        if env_id:
            return _checked_id(env_id, MODEL_ID_ENV)
        if name == DEFAULT_MODEL_NAME:
            try:
                models = [m for m in self.list_models() if m["tts"] is not False]
                return self._lookup(("model", name), name, models, "model", MODEL_ID_ENV)
            except ElevenLabsError:      # a key without models_read cannot list models; the measured id of "Eleven v4" is used
                return KNOWN_MODEL_IDS[DEFAULT_MODEL_NAME]
        models = [m for m in self.list_models() if m["tts"] is not False]
        return self._lookup(("model", name), name, models, "model", MODEL_ID_ENV)

    def _lookup(self, memo: tuple[str, str], name: str, rows: list[dict], what: str, env_name: str) -> str:
        if memo in self._resolved:
            return self._resolved[memo]
        wanted = name.strip().casefold()
        id_field = "voice_id" if what == "voice" else "model_id"
        matches = [r for r in rows if r["name"].strip().casefold() == wanted]
        if not matches and what == "voice":      # a unique "Name - description" voice may be asked for by its first name
            matches = [r for r in rows if r["name"].strip().casefold().split(" - ")[0] == wanted]
        if not matches:
            raise ElevenLabsError(f"No {what} named {name!r} in this ElevenLabs account. Add it to the account or set {env_name}.")
        if len(matches) > 1:
            raise ElevenLabsError(f"More than one {what} is named {name!r} in this account. Set {env_name} to the id you want.")
        self._resolved[memo] = _checked_id(str(matches[0][id_field]), f"the {what} {name!r}")
        return self._resolved[memo]

    # --- synthesis -----------------------------------------------------------------------------------------------------------------

    def cache_key(self, text: str, *, voice_name: str = DEFAULT_VOICE_NAME, model_name: str = DEFAULT_MODEL_NAME,
                  language_code: str = DEFAULT_LANGUAGE, stability: float = 0.5, similarity_boost: float = 0.75) -> str:
        """The cache key for a request. Ids from the environment are used when set, so a cache hit needs no lookup call."""
        voice_ref = ["id", os.environ.get(VOICE_ID_ENV, "").strip()] if voice_name == DEFAULT_VOICE_NAME and os.environ.get(VOICE_ID_ENV, "").strip() \
            else ["name", voice_name]
        model_ref = ["id", os.environ.get(MODEL_ID_ENV, "").strip()] if model_name == DEFAULT_MODEL_NAME and os.environ.get(MODEL_ID_ENV, "").strip() \
            else ["name", model_name]
        return hashlib.sha256(json.dumps(["elevenlabs-v1", text, voice_ref, model_ref, language_code, round(stability, 3), round(similarity_boost, 3),
                                          OUTPUT_FORMAT], ensure_ascii=False).encode("utf-8")).hexdigest()

    def synthesize(self, text: str, *, voice_name: str = DEFAULT_VOICE_NAME, model_name: str = DEFAULT_MODEL_NAME,
                   language_code: str = DEFAULT_LANGUAGE, stability: float = 0.5, similarity_boost: float = 0.75) -> Synthesis:
        text = text.strip()
        if not text:
            raise ElevenLabsError("There is no text to speak.")
        if len(text) > MAX_TEXT_CHARS:
            raise ElevenLabsError(f"ElevenLabs takes at most {MAX_TEXT_CHARS} characters at once in this connector.")
        if not re.match(r"^[a-z]{2,3}(-[A-Za-z]{2})?$", language_code):
            raise ElevenLabsError("Language must be a short code such as hi.")
        if not 0.0 <= stability <= 1.0 or not 0.0 <= similarity_boost <= 1.0:
            raise ElevenLabsError("Voice stability and similarity must be between 0 and 1.")
        key = self.cache_key(text, voice_name=voice_name, model_name=model_name, language_code=language_code,
                             stability=stability, similarity_boost=similarity_boost)
        path = self.cache_dir / f"{key}.wav"
        if path.is_file():
            return Synthesis(path.read_bytes(), True, 0)            # a cache hit makes no call and is not counted
        secret = self._secret()
        needed = len(text)
        now = self._clock()
        used, cap = self.ledger.month_total(now), int(self._cap())
        if used + needed > cap:
            raise ElevenLabsCapExceeded(used, cap, needed)          # refused before it is sent
        voice_id = self.resolve_voice(voice_name)
        model_id = self.resolve_model(model_name)
        body = json.dumps({
            "text": text, "model_id": model_id, "language_code": language_code,
            "voice_settings": {"stability": stability, "similarity_boost": similarity_boost},
        }, ensure_ascii=False).encode("utf-8")
        status, payload = self._transport(f"{self.base_url}/v1/text-to-speech/{voice_id}?output_format={OUTPUT_FORMAT}",
                                          self._headers(secret, json_body=True), body, self.timeout)
        if status != 200:
            raise ElevenLabsError(self._failure(status, payload, secret))
        if not payload or len(payload) % 2:
            raise ElevenLabsError("ElevenLabs answered without usable audio.")
        wav = pcm_to_wav(payload)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(wav)
        tmp.replace(path)
        sidecar = {"provider": "elevenlabs", "voice_name": voice_name, "voice_id": voice_id, "model_name": model_name, "model_id": model_id,
                   "language": language_code, "stability": stability, "similarity_boost": similarity_boost, "output_format": OUTPUT_FORMAT,
                   "characters": needed, "seconds": round(len(payload) / 2 / SAMPLE_RATE, 2), "created": now.isoformat(timespec="seconds")}
        self.cache_dir.joinpath(f"{key}.json").write_text(json.dumps(sidecar, ensure_ascii=False, indent=1), encoding="utf-8")
        self.ledger.add(needed, now)
        return Synthesis(wav, False, needed)

    def check(self) -> dict:
        """Quota, the default voice and the default model, all free. Raises ``ElevenLabsError`` with the plain reason."""
        quota = self.user_quota()
        voice_id = self.resolve_voice(use_env=False)
        model_id = self.resolve_model(use_env=False)
        return {"ok": True, "quota": quota, "voice": {"name": DEFAULT_VOICE_NAME, "voice_id": voice_id},
                "model": {"name": DEFAULT_MODEL_NAME, "model_id": model_id}}

    # --- plumbing ------------------------------------------------------------------------------------------------------------------

    def _secret(self) -> str:
        secret = (self._key() or "").strip()
        if not secret:
            raise ElevenLabsKeyMissing("ELEVENLABS_API_KEY is not set, so the ElevenLabs voice cannot be used.")
        return secret

    @staticmethod
    def _headers(secret: str, *, json_body: bool = False) -> dict:
        headers = {"xi-api-key": secret, "accept": "*/*"}
        if json_body:
            headers["content-type"] = "application/json; charset=utf-8"
        return headers

    def _json(self, path: str, secret: str):
        status, payload = self._transport(f"{self.base_url}{path}", self._headers(secret), b"", self.timeout)
        if status != 200:
            raise ElevenLabsError(self._failure(status, payload, secret))
        try:
            return json.loads(payload)
        except ValueError as error:
            raise ElevenLabsError("ElevenLabs answered in a form this check cannot read.") from error

    @staticmethod
    def _failure(status: int, payload: bytes, secret: str) -> str:
        reason = ""
        try:
            detail = json.loads(payload).get("detail", "")
            if isinstance(detail, dict):
                detail = detail.get("message") or detail.get("status") or ""
            reason = str(detail)[:200]
        except (ValueError, AttributeError):
            pass
        reason = reason.replace(secret, "[key]")
        hint = {401: "The key was refused, or the account has no characters left.", 403: "The key is not allowed to do this (check its permissions).",
                404: "The voice or model was not found.", 422: "The request was rejected (check the voice, model, language and output format).",
                429: "ElevenLabs is rate-limiting this key; try again later."}.get(status, "")
        return f"ElevenLabs failed (HTTP {status}). {hint} {reason}".strip()


def _checked_id(value: str, source: str) -> str:
    if not _ID.match(value):
        raise ElevenLabsError(f"The id from {source} does not look like an ElevenLabs id.")
    return value
