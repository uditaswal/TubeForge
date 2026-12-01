"""The one speech path: prepared text in, trimmed clips at one sample rate out.

Every narrated pipeline (Story, Kahani, Docu) turns words into voice here. A pipeline decides *what* is said and *where* each line is
placed (scene gaps, captions, word timing); this module decides *how* text becomes audio: preparation (``speech_text``), chunking to
the length Kokoro is best at, one shared engine (``media.voice``), silence trimming and band-limited resampling.

``Speaker.say`` returns one ``Clip`` per chunk. A clip keeps its text, so a caller that needs line spans for word timing uses the
chunk text as the line. Chunks never cross a ``say`` call, so a scene boundary is always a chunk boundary.

Settings (``/settings``, read when a Speaker is made): ``speech.chunk_chars``.
"""
from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from tubeforge.media import speech_text
from tubeforge.media.voice import Tts

LINE_GAP_S = 0.30        # silence between lines of one scene (Kahani, Docu); Story joins its own groups
MIN_CLIP_S = 0.20        # a voice that returns less than this produced no speech
TRIM_THRESHOLD = 0.012
TRIM_LEAD_S = 0.02
TRIM_TAIL_S = 0.05

Resample = Callable[[np.ndarray, int, int], np.ndarray]


class SpeechError(ValueError):
    pass


@dataclass(frozen=True)
class Clip:
    text: str                # the prepared text that was spoken
    samples: np.ndarray      # mono float32 at ``Speaker.rate``
    seconds: float


def trim(samples: np.ndarray, rate: int, *, threshold: float = TRIM_THRESHOLD, lead: float = TRIM_LEAD_S, tail: float = TRIM_TAIL_S) -> np.ndarray:
    """Cut leading and trailing silence, keeping ``lead`` and ``tail`` seconds so the word edges are not clipped."""
    voiced = np.where(np.abs(samples) > threshold)[0]
    if not len(voiced):
        return samples
    return samples[max(voiced[0] - int(lead * rate), 0): voiced[-1] + int(tail * rate)]


def compress_pauses(audio, sr, max_pause, threshold=.004, frame_seconds=.01):
    """Shorten every internal silence longer than ``max_pause`` to exactly that length."""
    frame = max(1, round(frame_seconds * sr))
    count = len(audio) // frame
    if count == 0:
        return audio
    quiet = np.abs(audio[:count * frame]).reshape(count, frame).max(axis=1) < threshold
    keep, limit, index = [], max(1, round(max_pause / frame_seconds)), 0
    while index < count:
        end = index
        while end < count and quiet[end] == quiet[index]:
            end += 1
        if quiet[index] and end - index > limit and index > 0 and end < count:
            half = limit // 2
            keep.append((index * frame, (index + half) * frame))
            keep.append(((end - (limit - half)) * frame, end * frame))
        else:
            keep.append((index * frame, end * frame))
        index = end
    keep.append((count * frame, len(audio)))
    return np.concatenate([audio[start:stop] for start, stop in keep])


def configured_chunk_chars() -> int:
    from tubeforge.core import runtime_settings

    return int(runtime_settings.shared().value("speech.chunk_chars", speech_text.DEFAULT_CHUNK_CHARS))


class Speaker:
    def __init__(self, tts: Tts, *, rate: int, resample: Resample, lang: str = "en", chunk_chars: int | None = None,
                 lexicon: dict[str, str] | None = None, cancelled: Callable[[], bool] = lambda: False,
                 cancel_error: Callable[[str], Exception] | None = None, max_pause: float | None = None) -> None:
        self.tts, self.rate, self.resample, self.lang = tts, rate, resample, lang
        self.chunk_chars = chunk_chars if chunk_chars is not None else configured_chunk_chars()
        self.lexicon, self.cancelled, self.cancel_error = lexicon or {}, cancelled, cancel_error
        self.max_pause = max_pause   # seconds; None keeps the voice's own pauses, a value shortens every internal silence longer than it
        self.seconds = 0.0

    def say(self, text: str, voice: str, *, prepare: bool = True) -> list[Clip]:
        """Speak ``text`` as one clip per chunk. ``prepare=False`` when the caller already made the spoken form (Story)."""
        spoken = speech_text.prepare(text, self.lang, lexicon=self.lexicon) if prepare else " ".join(text.split())
        clips: list[Clip] = []
        for chunk in speech_text.chunks(spoken, self.chunk_chars):
            if self.cancelled():
                raise (self.cancel_error("cancelled during voice synthesis") if self.cancel_error else SpeechError("cancelled during voice synthesis"))
            started = time.monotonic()
            samples, rate = self.tts(chunk, voice)
            samples = np.asarray(samples, dtype=np.float32)
            if not np.isfinite(samples).all():
                raise SpeechError(f"the voice returned non-finite audio for {chunk[:30]!r}")
            samples = self.resample(samples, rate, self.rate) if rate != self.rate else samples
            if not len(samples) or float(np.max(np.abs(samples))) <= TRIM_THRESHOLD:
                raise SpeechError(f"the voice returned almost no audio (silence) for {chunk[:30]!r}")
            samples = trim(samples, self.rate)
            if self.max_pause is not None:
                samples = compress_pauses(samples, self.rate, self.max_pause)
            if len(samples) < int(MIN_CLIP_S * self.rate):
                raise SpeechError(f"the voice returned almost no audio for {chunk[:30]!r}")
            self.seconds += time.monotonic() - started
            clips.append(Clip(chunk, samples, len(samples) / self.rate))
        return clips

    def say_joined(self, text: str, voice: str, *, gap: float = LINE_GAP_S, prepare: bool = True) -> np.ndarray:
        """One continuous clip: the chunks joined by ``gap`` seconds of silence."""
        pause = np.zeros(round(gap * self.rate), dtype=np.float32)
        parts: list[np.ndarray] = []
        for clip in self.say(text, voice, prepare=prepare):
            parts += [clip.samples, pause]
        return np.concatenate(parts[:-1]) if parts else np.zeros(0, dtype=np.float32)


def speak_plain(text: str, speak: Callable[..., tuple], *, chunk_chars: int | None = None, gap: float = 0.12) -> tuple[np.ndarray, int, object, str | None]:
    """Story's path: ``speak(text, tight=bool) -> (samples, rate, outcome, note)`` for text that is already in spoken form.

    Text within the chunk limit is one call, exactly as before; longer text (Kokoro rushes past about 400 characters) is split at
    sentence ends, spoken piece by piece and joined with ``gap`` seconds of silence. Returns ``(samples, rate, outcome, note)``.
    """
    pieces = speech_text.chunks(text, chunk_chars if chunk_chars is not None else configured_chunk_chars())
    if len(pieces) <= 1:
        return speak(text)
    parts = [speak(piece, tight=True) for piece in pieces]
    rate = parts[0][1]
    pause = np.zeros(round(gap * rate), dtype=np.float32)
    audio = np.concatenate([chunk for samples, *_ in parts for chunk in (samples, pause)][:-1])
    return audio, rate, parts[0][2], next((note for *_, note in parts if note), None)
