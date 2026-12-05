"""Word timing for Devanagari narration: forced alignment with multilingual Whisper, letter-weight estimate as the fallback.

The narration is synthesised line by line, so each line's start and end in the voice track are exact. Inside a line the
approved script words are aligned to the audio with faster-whisper's cross-attention DTW (``find_alignment``), which
follows the text we give it rather than what the model hears, so a mispronounced Hindi word still gets a time. If the
model, its dependencies or the time budget fail, the line gets the letter-weight estimate and the report says why.
The English ``base.en`` path in ``pipeline/alignment.py`` is untouched and stays the default for English Story jobs.
Shared by Kahani Shorts and Docu (long form); the old import path ``tubeforge.rendering.kahani.alignment`` is an alias.

Settings (``/settings``, read when the stage starts): ``kahani.alignment_medium_model``, ``kahani.alignment_threads``,
``kahani.alignment_timeout_seconds``.
"""
from __future__ import annotations

import re
import subprocess
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Protocol

import numpy as np

SAMPLE_RATE = 16_000
SMALL_MODEL = "small"
MEDIUM_MODEL = "medium"
_PAUSE_CHARS = ",;:।—"
_LETTERS = re.compile(r"[^\w]", re.UNICODE)


@dataclass(frozen=True)
class LineSpan:
    """One synthesised line: its text and where it sits in the voice track (seconds)."""
    text: str
    start: float
    end: float
    scene: int = 0


@dataclass(frozen=True)
class AlignedWord:
    word: str
    start: float
    end: float
    scene: int
    source: str  # "whisper" | "estimate"


@dataclass(frozen=True)
class AlignmentResult:
    words: tuple[AlignedWord, ...]
    method: str                      # "whisper-forced" | "estimate" | "mixed"
    model: str | None
    fallback_reasons: tuple[str, ...]
    seconds: float


class LineAligner(Protocol):
    def align(self, audio_16k: np.ndarray, text: str) -> list[tuple[str, float, float]]:
        """Return (word, start, end) in seconds relative to ``audio_16k`` for every whitespace-separated word of ``text``."""


def nfc_words(text: str) -> list[str]:
    return [w for w in unicodedata.normalize("NFC", text).split() if w]


_CLEAN = str.maketrans("", "", ",.;:!?।॥…-–—\"'“”‘’()[] \u200c\u200d")


def regroup_tokens(tokens: list[tuple[str, float, float]], words: list[str]) -> list[tuple[str, float, float]] | None:
    """Put the aligner's tokens back onto the script's words. Whisper splits some words (a hyphenated "जड़ी-बूटी" comes back as two); consecutive tokens are merged
    until their text equals the script word, keeping the first start and the last end. ``None`` when the text cannot be matched this way."""
    def clean(text: str) -> str:
        return unicodedata.normalize("NFC", text).translate(_CLEAN)

    if len(tokens) == len(words):
        return list(tokens)
    out: list[tuple[str, float, float]] = []
    cursor = 0
    for word in words:
        target, joined, end = clean(word), "", cursor
        while end < len(tokens) and len(joined) < len(target):
            joined += clean(tokens[end][0])
            end += 1
        if end == cursor or joined != target:
            return None
        out.append((word, tokens[cursor][1], tokens[end - 1][2]))
        cursor = end
    return out if cursor == len(tokens) else None


def estimate_words(text: str, start: float, end: float, scene: int = 0) -> list[AlignedWord]:
    """Spread ``[start, end]`` over the words by letter weight; a trailing comma/danda adds a short pause weight."""
    words = nfc_words(text)
    if not words or end <= start:
        raise ValueError("estimating word times needs words and a positive duration")
    weights = [max(1, len(_LETTERS.sub("", w))) + (1.5 if w[-1] in _PAUSE_CHARS else 0) for w in words]
    total = sum(weights)
    cursor = start
    out: list[AlignedWord] = []
    for index, (word, weight) in enumerate(zip(words, weights, strict=True)):
        stop = end if index == len(words) - 1 else cursor + (end - start) * weight / total
        out.append(AlignedWord(word, round(cursor, 3), round(stop, 3), scene, "estimate"))
        cursor = stop
    return out


def decode_16k(path: Path, *, ffmpeg: str = "ffmpeg") -> np.ndarray:
    result = subprocess.run([ffmpeg, "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "f32le", "-"],
                            capture_output=True, check=False, timeout=180)
    if result.returncode or not result.stdout:
        raise RuntimeError(f"could not decode {path.name}")
    return np.frombuffer(result.stdout, dtype=np.float32).copy()


class WhisperLineAligner:
    """Forced alignment of known Hindi text to a short audio clip (<= 30 s) with faster-whisper."""

    def __init__(self, model: str = SMALL_MODEL, *, threads: int = 2, language: str = "hi", model_factory: Callable | None = None) -> None:
        from faster_whisper import WhisperModel
        from faster_whisper.tokenizer import Tokenizer

        factory = model_factory or WhisperModel
        self.model_name = model
        self.model = factory(model, device="cpu", compute_type="int8", cpu_threads=threads)
        self.tokenizer = Tokenizer(self.model.hf_tokenizer, self.model.model.is_multilingual, task="transcribe", language=language)

    def align(self, audio_16k: np.ndarray, text: str) -> list[tuple[str, float, float]]:
        from faster_whisper.audio import pad_or_trim

        if not 0 < len(audio_16k) <= 30 * SAMPLE_RATE:
            raise ValueError("a line must be 0-30 seconds")
        features = self.model.feature_extractor(audio_16k)
        frames = min(features.shape[-1] - 1, round(len(audio_16k) / 160))
        if frames < 1:
            raise ValueError("empty audio for a line")
        encoded = self.model.encode(pad_or_trim(features[:, :frames]))
        measured = self.model.find_alignment(self.tokenizer, [self.tokenizer.encode(text)], encoded, [frames])[0]
        return [(w["word"].strip(), float(w["start"]), float(w["end"])) for w in measured if any(c.isalnum() for c in w["word"])]


def configured_options() -> tuple[str, int, int]:
    """(model name, threads, time budget in seconds) from Settings, read now so the next Short uses the operator's values."""
    from tubeforge.core import runtime_settings

    store = runtime_settings.shared()
    medium = bool(store.value("kahani.alignment_medium_model", False))
    threads = int(store.value("kahani.alignment_threads", 2))
    budget = int(store.value("kahani.alignment_timeout_seconds", 600))
    return (MEDIUM_MODEL if medium else SMALL_MODEL), threads, budget


def align_lines(
    voice_wav: Path | None,
    lines: list[LineSpan],
    *,
    aligner: LineAligner | None = None,
    audio_16k: np.ndarray | None = None,
    budget_seconds: float = 600.0,
    cancelled: Callable[[], bool] = lambda: False,
    model_name: str | None = None,
    log: Callable[[str], None] = lambda message: None,
) -> AlignmentResult:
    """Align every line; any line that cannot be aligned gets the estimate and a reason. Never raises for model trouble."""
    started = time.monotonic()
    reasons: list[str] = []
    out: list[AlignedWord] = []
    if aligner is not None and audio_16k is None:
        try:
            audio_16k = decode_16k(voice_wav) if voice_wav is not None else None
        except Exception as error:  # noqa: BLE001 - alignment trouble must never fail the job
            reasons.append(f"decode_failed: {error}")
            log(reasons[-1])
    for number, line in enumerate(lines):
        if cancelled():
            from tubeforge.rendering.shorts.encode import RenderCancelled
            raise RenderCancelled("Kahani alignment cancelled")
        words = nfc_words(line.text)
        reason: str | None = None
        measured: list[tuple[str, float, float]] = []
        if aligner is None or audio_16k is None:
            reason = reasons[0] if reasons else "no_aligner"
        elif time.monotonic() - started > budget_seconds:
            reason = "time_budget_exceeded"
        else:
            low, high = max(0.0, line.start - 0.05), line.end + 0.05
            clip = audio_16k[round(low * SAMPLE_RATE):round(high * SAMPLE_RATE)]
            try:
                measured = aligner.align(clip, line.text)
                if len(measured) != len(words):
                    measured = regroup_tokens(measured, words) or measured          # a split hyphenated word is one script word
                if len(measured) != len(words):
                    reason = f"word_count_mismatch: {len(measured)} aligned for {len(words)} script words"
                elif any(end <= begin for _, begin, end in measured) or any(b[1] < a[1] - 1e-3 for a, b in zip(measured, measured[1:])):
                    reason = "non_monotonic_or_zero_length_words"
            except Exception as error:  # noqa: BLE001
                reason = f"aligner_error: {type(error).__name__}: {error}"
        if reason is None:
            offset = max(0.0, line.start - 0.05)
            fixed: list[AlignedWord] = []
            cursor = line.start
            for word, (_, begin, end) in zip(words, measured, strict=True):
                begin_s = min(max(offset + begin, cursor), line.end)
                end_s = min(max(offset + end, begin_s + 0.02), line.end)
                fixed.append(AlignedWord(word, round(begin_s, 3), round(end_s, 3), line.scene, "whisper"))
                cursor = end_s
            out.extend(fixed)
        else:
            reasons.append(f"line {number}: {reason}")
            log(reasons[-1])
            out.extend(estimate_words(line.text, line.start, line.end, line.scene))
    sources = {w.source for w in out}
    method = "whisper-forced" if sources == {"whisper"} else "estimate" if sources == {"estimate"} else "mixed"
    return AlignmentResult(tuple(out), method, model_name if "whisper" in sources else None, tuple(reasons), round(time.monotonic() - started, 2))


def align_local_lines(voice_wav: Path | None, lines: list[LineSpan], *,
                      model_dir: Path | None = None, cache_root: Path = Path("data/benchmark/models"),
                      audio_16k: np.ndarray | None = None, cancelled: Callable[[], bool] = lambda: False) -> AlignmentResult:
    """Use an installed multilingual snapshot only. Reuse the normal per-line timing and fallback."""
    import logging

    log = logging.getLogger(__name__).warning
    model, threads, budget = configured_options()
    if model_dir is None:
        snapshots = cache_root / f"models--Systran--faster-whisper-{model}" / "snapshots"
        model_dir = next((p.parent for p in sorted(snapshots.glob("*/model.bin"), reverse=True)), None)
    aligner = None
    if model_dir is not None and (model_dir / "model.bin").is_file():
        try:
            aligner = WhisperLineAligner(str(model_dir.resolve()), threads=threads)
        except (ImportError, OSError, ValueError, RuntimeError) as error:
            log("Local caption aligner unavailable: %s", error)
    return align_lines(voice_wav, lines, audio_16k=audio_16k, aligner=aligner, budget_seconds=budget,
                       model_name=model, log=log, cancelled=cancelled)
