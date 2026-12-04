"""Word-level stress for the local narrator, with a measurement that shows whether it happened.

Why: a flat read puts equal weight on every word. A storyteller leans on the word that carries the point ("पूरा पर्वत", the question word) with a
small rise in pitch and a little more weight. Google's Gemini voices do this by themselves because the model understands the sentence; the local
voice (Kokoro) has no such control, and no per-word markup, so this stage adds the same cue after synthesis and alignment.

What it does: picks at most two words per sentence (a question word first, then the writer's highlight words, the same ones the captions show in gold),
only where the word timing is precise (Whisper-aligned), then gives each word a pitch ACCENT: the pitch rises to a peak about a third of the way through the word and
falls back by its end (FFmpeg's rubberband, formants preserved, its pitch changed over time inside one pass), with about 2 dB more level, blended in with 12 ms crossfades.
A rise and fall is how stress sounds in speech (neural voices such as Gemini learn it from the meaning of the sentence); a flat step up sounds artificial. Nothing moves in time, so captions, scene timings and the mix stay exactly aligned.
``measure`` reports each word's pitch and level before and after, so the effect is a number and not a claim.
"""
from __future__ import annotations

import subprocess
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass

import numpy as np

QUESTION_WORDS = frozenset({"क्यों", "कैसे", "क्या", "कौन", "कब", "कहाँ", "कहां", "किसने", "कितने", "किसे", "कैसा", "कैसी", "किसलिए"})
SENTENCE_END = ("।", "?", "!", ".", "॥", "…")
STRIP = ",.;:!?।॥…-–—\"'“”‘’()[]"
KEY_SEMITONES, QUESTION_SEMITONES = 1.4, 2.0
KEY_GAIN_DB, QUESTION_GAIN_DB = 2.0, 2.5
PAD_S, FADE_S = 0.04, 0.012
ACCENT_PEAK_AT = 0.32         # the pitch peaks this far into the word
ACCENT_STEPS = 14             # pitch changes per word (the contour is a smooth staircase of this many steps)


@dataclass(frozen=True)
class Target:
    index: int
    word: str
    start: float
    end: float
    kind: str            # "question" or "key"
    semitones: float
    gain_db: float

    def as_dict(self) -> dict:
        return asdict(self)


def _core(word: str) -> str:
    return word.strip(STRIP)


def pick_targets(words: Sequence, sources: Sequence[str], *, max_per_sentence: int = 2, min_gap_s: float = 0.9,
                 min_word_s: float = 0.14, max_word_s: float = 1.4) -> list[Target]:
    """Choose the words to stress. ``words`` carry ``word``, ``start``, ``end`` and ``hl`` (highlight); ``sources`` says how each was timed.
    A word timed by an estimate is never touched: the audio under a guessed time is probably another word."""
    if len(words) != len(sources):
        return []
    sentences: list[list[int]] = []
    current: list[int] = []
    for index, word in enumerate(words):
        current.append(index)
        if word.word.rstrip().endswith(SENTENCE_END) or (index + 1 < len(words) and words[index + 1].scene != word.scene):
            sentences.append(current)
            current = []
    if current:
        sentences.append(current)
    chosen: list[Target] = []
    for sentence in sentences:
        picks: list[Target] = []
        for kind, test in (("question", lambda w: _core(w.word) in QUESTION_WORDS), ("key", lambda w: bool(w.hl))):
            for index in sentence:
                word = words[index]
                if sources[index] != "whisper" or not min_word_s <= word.end - word.start <= max_word_s or not test(word):
                    continue
                if any(p.index == index for p in picks):
                    continue
                st, gain = (QUESTION_SEMITONES, QUESTION_GAIN_DB) if kind == "question" else (KEY_SEMITONES, KEY_GAIN_DB)
                picks.append(Target(index, word.word, float(word.start), float(word.end), kind, st, gain))
        chosen += picks[:max_per_sentence]
    chosen.sort(key=lambda t: t.start)
    spaced: list[Target] = []
    for target in chosen:
        if spaced and target.start - spaced[-1].end < min_gap_s:
            if target.kind == "question" and spaced[-1].kind != "question":
                spaced[-1] = target                     # a question word beats a neighbouring key word
            continue
        spaced.append(target)
    return spaced


def accent_curve(start: float, end: float, peak_semitones: float, *, peak_at: float = ACCENT_PEAK_AT, steps: int = ACCENT_STEPS) -> list[tuple[float, float]]:
    """(time, semitones) points of a pitch accent over a word: zero before ``start``, a rise to the peak ``peak_at`` of the way through, a fall to zero at ``end``."""
    points = [(0.0, 0.0), (start, 0.0)]
    length = max(end - start, 1e-3)
    for i in range(1, steps + 1):
        x = i / steps
        shape = np.sin(0.5 * np.pi * x / peak_at) if x < peak_at else np.cos(0.5 * np.pi * (x - peak_at) / (1 - peak_at))
        points.append((start + x * length, float(peak_semitones * shape)))
    return points


def scaled(targets: Sequence[Target], percent: int) -> list[Target]:
    """The targets with their pitch lift and level lift scaled by ``percent`` (100 leaves them as picked; 0 returns none)."""
    if percent <= 0:
        return []
    factor = percent / 100.0
    return [Target(t.index, t.word, t.start, t.end, t.kind, round(t.semitones * factor, 3), round(t.gain_db * factor, 3)) for t in targets]


def pitch_shift(segment: np.ndarray, rate: int, semitones: float, *, ffmpeg: str = "ffmpeg", timeout: float = 60.0,
                curve: list[tuple[float, float]] | None = None) -> np.ndarray:
    """The segment with its pitch moved and formants kept (rubberband, quality mode), same length as the input: by ``semitones`` throughout, or, with a
    ``curve`` of (seconds, semitones) points, following that contour in time."""
    if curve:
        commands = ";".join(f"{max(0.0, t):.3f} rubberband pitch {2.0 ** (st / 12.0):.5f}" for t, st in curve)
        graph = f"asendcmd=c='{commands}',rubberband=pitch=1.0:formant=preserved:pitchq=quality"
    else:
        graph = f"rubberband=pitch={2.0 ** (semitones / 12.0):.5f}:formant=preserved:pitchq=quality"
    result = subprocess.run([ffmpeg, "-v", "error", "-f", "f32le", "-ar", str(rate), "-ac", "1", "-i", "-", "-af",
                             graph, "-f", "f32le", "-ar", str(rate), "-ac", "1", "-"],
                            input=np.ascontiguousarray(segment, dtype=np.float32).tobytes(), capture_output=True, timeout=timeout, check=False)
    if result.returncode:
        raise ValueError(f"pitch shift failed: {result.stderr.decode(errors='replace')[-200:]}")
    shifted = np.frombuffer(result.stdout, dtype=np.float32).copy()
    if len(shifted) < len(segment):
        shifted = np.pad(shifted, (0, len(segment) - len(shifted)))
    return shifted[:len(segment)]


def apply(voice: np.ndarray, rate: int, targets: Sequence[Target], *, ffmpeg: str = "ffmpeg", cancelled: Callable[[], bool] = lambda: False) -> np.ndarray:
    """A copy of ``voice`` with each target stressed. The result has exactly the same length and timing."""
    out = voice.astype(np.float32).copy()
    pad, fade = round(PAD_S * rate), max(2, round(FADE_S * rate))
    for target in targets:
        if cancelled():
            raise RuntimeError("emphasis cancelled")
        a, b = max(0, round(target.start * rate) - pad), min(len(voice), round(target.end * rate) + pad)
        if b - a < 4 * fade:
            continue
        segment = out[a:b]
        curve = accent_curve(target.start - a / rate, target.end - a / rate, target.semitones)
        processed = pitch_shift(segment, rate, target.semitones, ffmpeg=ffmpeg, curve=curve) * float(10 ** (target.gain_db / 20.0))
        weight = np.ones(len(segment), np.float32)
        weight[:pad + fade] = np.concatenate([np.zeros(pad, np.float32), np.sin(np.linspace(0, np.pi / 2, fade, dtype=np.float32)) ** 2])
        weight[-(pad + fade):] = weight[-(pad + fade):] * np.concatenate([np.cos(np.linspace(0, np.pi / 2, fade, dtype=np.float32)) ** 2, np.zeros(pad, np.float32)])
        out[a:b] = segment * (1 - weight) + processed * weight
    return out


# --- measurement ------------------------------------------------------------------------------------------------------

def f0_hz(segment: np.ndarray, rate: int, *, fmin: float = 70.0, fmax: float = 420.0) -> float | None:
    """Median pitch of the voiced frames of a short segment (YIN on a 16 kHz copy), or ``None`` when nothing is voiced."""
    step = max(1, round(rate / 16000))
    x = np.asarray(segment, np.float32)[:len(segment) // step * step].reshape(-1, step).mean(axis=1)
    fs = rate / step
    frame, hop = 1024, 160
    tau_min, tau_max = int(fs / fmax), int(fs / fmin)
    if len(x) < frame + tau_max:
        return None
    values = []
    for start in range(0, len(x) - frame - tau_max, hop):
        w = x[start:start + frame + tau_max]
        if np.sqrt(np.mean(w[:frame] ** 2)) < 1e-3:
            continue
        a = w[:frame].astype(np.float64)
        squares = np.concatenate([[0.0], np.cumsum(w.astype(np.float64) ** 2)])
        energy = squares[frame:frame + tau_max] - squares[:tau_max]           # energy of the lagged window for each lag
        cross = np.correlate(w.astype(np.float64), a, mode="valid")[:tau_max]
        diff = float(np.dot(a, a)) + energy - 2 * cross
        diff[0] = 0
        cumulative = np.cumsum(diff[1:]) / np.arange(1, tau_max)
        norm = np.ones(tau_max)
        norm[1:] = diff[1:] / np.maximum(cumulative, 1e-12)
        candidates = np.where(norm[tau_min:tau_max] < 0.15)[0]
        if candidates.size == 0:
            continue
        tau = tau_min + int(candidates[0])
        while tau + 1 < tau_max and norm[tau + 1] < norm[tau]:
            tau += 1
        values.append(fs / tau)
    return float(np.median(values)) if len(values) >= 3 else None


def rms_db(segment: np.ndarray) -> float:
    return float(20 * np.log10(max(1e-9, float(np.sqrt(np.mean(np.square(segment, dtype=np.float64)))))))


def measure(voice: np.ndarray, rate: int, start: float, end: float) -> dict:
    """Pitch (Hz) and level (dB) of the voice between two times."""
    segment = voice[max(0, round(start * rate)):round(end * rate)]
    return {"f0_hz": None if len(segment) < 100 else f0_hz(segment, rate), "rms_db": rms_db(segment) if len(segment) else None}


def effect(before: dict, after: dict) -> dict:
    """The change between two ``measure`` results: semitones (when both are voiced) and dB."""
    semis = None
    if before.get("f0_hz") and after.get("f0_hz"):
        semis = round(12 * float(np.log2(after["f0_hz"] / before["f0_hz"])), 2)
    db = None if before.get("rms_db") is None or after.get("rms_db") is None else round(after["rms_db"] - before["rms_db"], 2)
    return {"semitones": semis, "db": db}
