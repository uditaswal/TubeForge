"""One local Kokoro engine per model file pair, shared by every pipeline that speaks sentence by sentence.

Kahani, Docu and the Story voice provider each loaded their own ``kokoro_onnx.Kokoro``. On a 4 GB host a second copy of
the model costs about 300 MB, so engines are cached by model and voices path (and reloaded if the implementation changes).
"""
from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path

import numpy as np

Tts = Callable[[str, str], tuple[np.ndarray, int]]   # (sentence, voice id) -> (mono float samples, sample rate)

_ENGINES: dict[tuple[str, str], tuple[type, object, object]] = {}
_LOCK = threading.Lock()


def _file_identity(*paths: Path) -> tuple:
    identity = []
    for path in paths:
        try:
            stat = Path(path).stat()
            identity.append((stat.st_size, stat.st_mtime_ns))
        except OSError:
            identity.append(None)
    return tuple(identity)


def engine(model_path: Path, voices_path: Path, *, identity: object = None):
    """The cached ``kokoro_onnx.Kokoro`` for these files (imported lazily; tests may replace the module).

    ``identity`` says which model bytes the caller expects (the Story provider passes content digests); by default it is
    the files' size and modification time, so replacing a model on disk loads it again instead of reusing the old one.
    """
    from kokoro_onnx import Kokoro

    key = (str(Path(model_path)), str(Path(voices_path)))
    expected = identity if identity is not None else _file_identity(model_path, voices_path)
    with _LOCK:
        cached = _ENGINES.get(key)
        # a replaced implementation (tests, upgrades) or changed model bytes get a fresh engine; only one per path is kept
        if cached is None or cached[0] is not Kokoro or cached[2] != expected:
            cached = _ENGINES[key] = (Kokoro, Kokoro(str(model_path), str(voices_path)), expected)
    return cached[1]


def language_for(voice: str) -> str:
    """Kokoro language from the voice id prefix: ``h*`` Hindi, ``b*`` British English, everything else US English."""
    prefix = voice[:2]
    if prefix in ("hf", "hm"):
        return "hi"
    if voice.startswith("b"):
        return "en-gb"
    return "en-us"


def kokoro_tts(model_path: Path, voices_path: Path, *, speed: float = 1.0, lang: str | None = None,
               hindi_pronunciation: bool = False) -> Tts:
    """A sentence synthesiser. ``lang`` fixes the language; ``None`` derives it from each voice id."""
    loaded = engine(model_path, voices_path)

    def speak(text: str, voice: str) -> tuple[np.ndarray, int]:
        language = lang or language_for(voice)
        if hindi_pronunciation and language == "hi":
            from tubeforge.media import hindi_pronunciation as hindi
            return hindi.synthesize(loaded, text, voice, speed)
        samples, rate = loaded.create(text, voice=voice, speed=speed, lang=language)
        return np.asarray(samples, dtype=np.float32), int(rate)

    return speak


def chirp_tts(client, *, language_code: str = "hi-IN", speaking_rate: float = 1.0, lexicon=None) -> Tts:
    """A sentence synthesiser on Google Chirp 3 HD (Cloud Text-to-Speech). ``client`` is a ``GoogleTtsClient``: it owns the key, the
    content-hash cache (a repeated line is free), the monthly character cap and the billing ledger. The voice id is the Chirp voice name."""
    from tubeforge.providers.voice import google_tts

    def speak(text: str, voice: str) -> tuple[np.ndarray, int]:
        result = client.synthesize_chirp(text, voice=voice, language_code=language_code, speaking_rate=speaking_rate, lexicon=lexicon)
        samples, rate = google_tts.decode_wav(result.wav)
        return np.asarray(samples, dtype=np.float32), int(rate)

    return speak


def chirp_uncached(client, texts, voice: str, *, language_code: str = "hi-IN", speaking_rate: float = 1.0, lexicon=None) -> tuple[int, int, list[str]]:
    """(lines, uncached characters that would be billed, lines whose pronunciation entries Chirp cannot take) for ``texts``, without calling Google."""
    from tubeforge.providers.voice import google_tts as g

    lexicon = g.load_lexicon() if lexicon is None else lexicon
    pending, bad = {}, []
    for text in texts:
        applied = g.applicable_pronunciations(text, lexicon)
        if len(applied) > 1:
            bad.append(text)
            continue
        key = g.chirp_cache_key(text, voice, language_code, round(float(speaking_rate), 3), applied)
        if not (client.cache_dir / f"{key}.wav").is_file():
            pending[key] = len(text)
    return len(list(texts)), sum(pending.values()), bad


def clear_cache() -> None:
    with _LOCK:
        _ENGINES.clear()
