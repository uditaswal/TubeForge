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


def clear_cache() -> None:
    with _LOCK:
        _ENGINES.clear()
