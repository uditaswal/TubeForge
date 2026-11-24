"""Automatic moment capture: opt-in loudness, spoken-phrase and chat-spike triggers.

Everything here is off until the operator turns a trigger on for a creator. Work is bounded: each pass analyses at most
``analysis_budget_seconds`` of newly recorded media, one recording at a time, and transcription (the expensive part)
takes the shared heavy-work lease and a per-hour budget. When it cannot keep up, or a trigger cannot work at all (no
transcriber installed, no chat for the platform), the status says so instead of staying silent.

A trigger only asks for a capture; the capture then goes through the same path as a manual one. Nothing is approved or
published, and no AI selection call is made.
"""
from __future__ import annotations

import importlib.util
import json
import logging
import math
import os
import subprocess
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median
from typing import Any, Callable, Protocol

import numpy as np
from sqlalchemy import func, select

from tubeforge.db.live_clips import LiveCaptureRecord, LiveCreatorRecord, LiveRecordingRecord, LiveSegmentRecord
from tubeforge.live_clips.limits import LiveLimits, current_limits
from tubeforge.live_clips.store import LiveConflict, LiveError, LiveStore

log = logging.getLogger("tubeforge.live_clips.analysis")
SAMPLE = 16000
WINDOW = 0.1                      # loudness is measured in 100 ms windows
MIN_BASELINE_WINDOWS = 30         # 3 s of history before a window can count as "loud"
LOUD_FLOOR_DB = -45.0             # nothing quieter than this is ever a loud moment
REFRACTORY = 3.0                  # one burst makes one event


@dataclass(frozen=True)
class Event:
    kind: str                     # loudness | phrase | chat
    time: float                   # media seconds at which the moment happened
    reason: str


@dataclass(frozen=True)
class Word:
    text: str
    start: float
    end: float


def decode_audio(ffmpeg: str, path: Path) -> np.ndarray:
    """Mono 16 kHz samples of one segment (empty if it cannot be read)."""
    try:
        done = subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-i", str(path), "-vn", "-ac", "1", "-ar", str(SAMPLE), "-f", "s16le", "-"], capture_output=True, timeout=60, check=False)
    except (OSError, subprocess.SubprocessError):
        return np.zeros(0, dtype=np.float32)
    return np.frombuffer(done.stdout, dtype=np.int16).astype(np.float32) / 32768.0 if done.returncode == 0 else np.zeros(0, dtype=np.float32)


def window_levels(samples: np.ndarray) -> list[float]:
    size = int(SAMPLE * WINDOW)
    count = len(samples) // size
    if count == 0:
        return []
    rms = np.sqrt((samples[: count * size].reshape(count, size) ** 2).mean(axis=1))
    return [float(20 * math.log10(max(value, 1e-5))) for value in rms]


# ---- loudness -----------------------------------------------------------------------------------------------
class LoudnessDetector:
    """A sustained jump well above the recent level. A single click (shorter than the hold time) is ignored."""

    def __init__(self, delta_db: float, hold_ms: int, baseline_seconds: int = 60) -> None:
        self.delta, self.hold, self.history = float(delta_db), hold_ms / 1000.0, deque(maxlen=max(MIN_BASELINE_WINDOWS, int(baseline_seconds / WINDOW)))
        self.run, self.refractory_until = 0, -1.0

    def feed(self, samples: np.ndarray, start_offset: float) -> list[Event]:
        events: list[Event] = []
        for index, level in enumerate(window_levels(samples)):
            t = start_offset + index * WINDOW
            if len(self.history) < MIN_BASELINE_WINDOWS:
                self.history.append(level)
                continue
            baseline = median(self.history)
            if level >= baseline + self.delta and level > LOUD_FLOOR_DB:
                self.run += 1
                onset = t - (self.run - 1) * WINDOW
                if self.run * WINDOW >= self.hold - 1e-9 and onset > self.refractory_until:
                    events.append(Event("loudness", onset, f"Loud moment ({level - baseline:.0f} dB above the recent level)"))
                    self.refractory_until = t + REFRACTORY
            else:
                self.run = 0
                self.history.append(level)
        return events


# ---- spoken phrases -----------------------------------------------------------------------------------------
class Transcriber(Protocol):
    def available(self) -> tuple[bool, str]: ...
    def transcribe(self, samples: np.ndarray, start_offset: float) -> list[Word]: ...


class ToneTranscriber:
    """The controlled stand-in for speech recognition used by tests and the acceptance run: a 2 kHz tone burst in the audio
    "says" its configured phrase. It exercises everything around a transcriber (batching, the heavy lease, phrase matching,
    budgets, merging) without a speech model. It is not a speech recogniser and is never used on a real stack."""

    def __init__(self, phrases: dict[int, str] | None = None, frequency: int = 2000) -> None:
        self.phrases, self.frequency = phrases or {2000: "clip that"}, frequency

    def available(self) -> tuple[bool, str]:
        return True, ""

    def transcribe(self, samples: np.ndarray, start_offset: float) -> list[Word]:
        size, words, run = int(SAMPLE * WINDOW), [], 0
        count = len(samples) // size
        tone = np.exp(-2j * np.pi * self.frequency * np.arange(size) / SAMPLE)
        levels = [abs(np.dot(samples[i * size:(i + 1) * size], tone)) / size for i in range(count)]
        marked = [level > 0.1 for level in levels]
        i = 0
        while i < count:
            if marked[i]:
                j = i
                while j < count and marked[j]:
                    j += 1
                if (j - i) * WINDOW >= 0.3:
                    text = self.phrases.get(self.frequency, "clip that").split()
                    step = ((j - i) * WINDOW) / len(text)
                    for n, word in enumerate(text):
                        begin = start_offset + i * WINDOW + n * step
                        words.append(Word(word, begin, begin + step))
                i = j
            else:
                i += 1
        return words


class FasterWhisperTranscriber:
    """Local transcription with faster-whisper when it (and a model) is installed; otherwise it says it is unavailable."""

    def __init__(self, model: str | None = None) -> None:
        self.model_name, self._model, self._reason = model or os.environ.get("TUBEFORGE_LIVE_WHISPER_MODEL") or "tiny", None, ""

    def available(self) -> tuple[bool, str]:
        if importlib.util.find_spec("faster_whisper") is None:
            return False, "no speech-to-text engine (faster-whisper) is installed on the recorder"
        return True, ""

    def transcribe(self, samples: np.ndarray, start_offset: float) -> list[Word]:  # pragma: no cover - needs the model
        from faster_whisper import WhisperModel
        if self._model is None:
            self._model = WhisperModel(self.model_name, device="cpu", compute_type="int8")
        segments, _ = self._model.transcribe(samples, word_timestamps=True, language=None, vad_filter=True)
        return [Word(w.word.strip(), start_offset + w.start, start_offset + w.end) for s in segments for w in (s.words or [])]


def find_phrase(words: list[Word], phrases: list[str]) -> list[Event]:
    tokens = [(w.text.lower().strip(" .,!?'\"-"), w) for w in words]
    events: list[Event] = []
    for phrase in phrases:
        wanted = [t.lower().strip(" .,!?'\"-") for t in phrase.split()]
        for i in range(len(tokens) - len(wanted) + 1):
            if [tokens[i + n][0] for n in range(len(wanted))] == wanted:
                events.append(Event("phrase", tokens[i][1].start, f'Spoken phrase: "{phrase}"'))
    return events


# ---- chat -----------------------------------------------------------------------------------------------------
class ChatSource(Protocol):
    def available(self) -> tuple[bool, str]: ...
    def messages(self, start: float, end: float) -> list[tuple[float, str]]: ...


class FixtureChat:
    """A controlled chat log (``<name>.chat.jsonl``: ``{"t": media seconds, "user": "..."}`` per line) for tests."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def available(self) -> tuple[bool, str]:
        return (True, "") if self.path.is_file() else (False, "the chat log for this source is missing")

    def messages(self, start: float, end: float) -> list[tuple[float, str]]:
        out = []
        try:
            for line in self.path.read_text(encoding="utf-8").splitlines():
                row = json.loads(line)
                if start <= float(row["t"]) < end:
                    out.append((float(row["t"]), str(row["user"])))
        except (OSError, ValueError, KeyError):
            return []
        return out


def chat_source_for(provider: str, ref: str) -> ChatSource | None:
    """Chat is only wired for controlled fixture sources in this build; Twitch and Kick chat readers are not built, and the
    panel says so rather than pretending. (See docs/clip-live-handoff.md.)"""
    folder = os.environ.get("TUBEFORGE_LIVE_FIXTURES")
    if provider == "fixture" and folder and ":" in ref:
        return FixtureChat(Path(folder) / f"{ref.split(':', 1)[1]}.chat.jsonl")
    return None


def _noop() -> None:  # pragma: no cover
    return None


class ChatSpikeDetector:
    """Many different people typing at once. Messages from one person never count more than once, so a single noisy chatter
    cannot trigger it however fast they post."""

    def __init__(self, source: ChatSource, distinct: int, window_seconds: int, baseline_seconds: int) -> None:
        self.source, self.distinct, self.window, self.baseline = source, distinct, window_seconds, baseline_seconds
        self.refractory_until = -1.0

    def crowd_start(self, window_messages: list[tuple[float, str]]) -> float:
        """When the crowd began: walking back from the newest message, the time at which the threshold number of different
        people had been reached (background chatters who are always there are counted too, but they cannot pull it earlier
        than the crowd itself)."""
        seen: set[str] = set()
        for at, user in sorted(window_messages, reverse=True):
            seen.add(user)
            if len(seen) >= self.distinct:
                return at
        return min(at for at, _ in window_messages)

    def feed(self, upto: float, since: float) -> list[Event]:
        events: list[Event] = []
        messages = self.source.messages(max(0.0, since - self.window - self.baseline), upto)
        t = since
        while t <= upto - 1:
            t += 1.0
            now = [user for at, user in messages if t - self.window <= at < t]
            seen = len(set(now))
            earlier = [len({user for at, user in messages if s - self.window <= at < s}) for s in np.arange(t - self.window - self.baseline, t - self.window, 5.0)]
            usual = float(np.mean(earlier)) if earlier else 0.0
            if seen >= self.distinct and seen >= 2 * usual + 3 and len(now) >= seen and t > self.refractory_until:
                events.append(Event("chat", self.crowd_start([m for m in messages if t - self.window <= m[0] < t]), f"Chat spike ({seen} different chatters in {self.window} s)"))
                self.refractory_until = t + REFRACTORY + self.window
        return events


# ---- the worker -----------------------------------------------------------------------------------------------
@dataclass
class _State:
    loudness: LoudnessDetector | None = None
    chat: ChatSpikeDetector | None = None
    batch: list[np.ndarray] = field(default_factory=list)
    batch_start: float | None = None
    spent: deque = field(default_factory=deque)       # (wall time, seconds transcribed) over the last hour
    last_chat_to: float = 0.0
    pending: list = field(default_factory=list)       # events waiting for slower analysis (transcription) before a capture is made
    horizon: float = 0.0                              # how far into the recording the triggers have looked
    counts: dict[str, int] = field(default_factory=lambda: {"saved": 0, "suppressed": 0, "merged": 0})


class AnalysisWorker:
    def __init__(self, store: LiveStore, ffmpeg: str = "ffmpeg", *, heavy=None, transcriber: Transcriber | None = None,
                 chat_lookup: Callable[[str, str], ChatSource | None] = chat_source_for, owner: str = "live-analysis") -> None:
        self.store, self.ffmpeg, self.heavy, self.owner = store, ffmpeg, heavy, owner
        self.transcriber = transcriber or FasterWhisperTranscriber()
        self.chat_lookup = chat_lookup
        self.state: dict[str, _State] = {}

    # -- selection ---------------------------------------------------------------------------------------------
    def candidates(self) -> list[dict[str, Any]]:
        with self.store.sessions() as db:
            rows = db.execute(select(LiveRecordingRecord, LiveCreatorRecord).join(LiveCreatorRecord, LiveCreatorRecord.id == LiveRecordingRecord.creator_id)
                              .where(LiveRecordingRecord.state == "recording")).all()
            out = []
            for rec, creator in rows:
                prefs = json.loads(creator.prefs_json or "{}")
                auto = prefs.get("auto", {})
                out.append({"id": rec.id, "provider": rec.provider, "ref": rec.source_ref, "analyzed_seq": rec.analyzed_seq, "media_end": rec.media_end,
                            "auto": {k: v for k, v in auto.items() if v.get("enabled")}, "all_auto": auto})
            return out

    def tick(self) -> int:
        limits, handled = current_limits(), 0
        for rec in self.candidates():
            if not rec["auto"]:
                continue
            try:
                handled += self.analyse(rec, limits)
            except Exception:  # noqa: BLE001 - one recording's trouble must not stop the others
                log.exception("analysis of %s failed", rec["id"])
        return handled

    # -- one recording -----------------------------------------------------------------------------------------
    def analyse(self, rec: dict[str, Any], limits: LiveLimits) -> int:
        state = self.state.setdefault(rec["id"], _State())
        auto, status = rec["auto"], {}
        if "loudness" in auto:
            cfg = auto["loudness"]
            if state.loudness is None:
                state.loudness = LoudnessDetector(cfg.get("delta_db", 10), limits.loudness_hold_ms)
            status["loudness"] = {"state": "on", "detail": f"{cfg.get('delta_db', 10):.0f} dB over the recent level, held {limits.loudness_hold_ms} ms"}
        if "chat" in auto:
            source = self.chat_lookup(rec["provider"], rec["ref"])
            ok, why = source.available() if source else (False, f"chat is not available for {rec['provider']} in this build")
            if ok:
                cfg = auto["chat"]
                if state.chat is None:
                    state.chat = ChatSpikeDetector(source, cfg.get("distinct", 8), cfg.get("window_seconds", 10), limits.chat_baseline_seconds)
                status["chat"] = {"state": "on", "detail": f"{cfg.get('distinct', 8)} different chatters within {cfg.get('window_seconds', 10)} s"}
            else:
                status["chat"] = {"state": "unavailable", "detail": why[:200]}
        if "phrases" in auto:
            ok, why = self.transcriber.available()
            status["phrases"] = {"state": "on", "detail": f"{len(auto['phrases'].get('list', []))} phrase(s)"} if ok and auto["phrases"].get("list") else {"state": "unavailable", "detail": why or "no phrases are configured"}
        with self.store.sessions() as db:
            pending = [(s.seq, s.filename, s.start_offset, s.duration) for s in db.scalars(select(LiveSegmentRecord).where(
                LiveSegmentRecord.recording_id == rec["id"], LiveSegmentRecord.seq > rec["analyzed_seq"]).order_by(LiveSegmentRecord.seq))]
        budget, events, last_seq, analysed_to = float(limits.analysis_budget_seconds), [], rec["analyzed_seq"], None
        directory = self.store.recording_dir(rec["id"])
        for seq, filename, start, duration in pending:
            if budget <= 0:
                break
            samples = decode_audio(self.ffmpeg, directory / filename)
            budget -= duration
            if state.loudness is not None:
                events += state.loudness.feed(samples, start)
            if "phrases" in auto and status.get("phrases", {}).get("state") == "on":
                if state.batch_start is None:
                    state.batch_start = start
                state.batch.append(samples)
                if sum(len(b) for b in state.batch) / SAMPLE >= limits.phrase_window_seconds:
                    events += self.transcribe_batch(rec, state, auto["phrases"]["list"], limits, status)
            last_seq, analysed_to = seq, start + duration
        if state.chat is not None and analysed_to is not None:
            events += state.chat.feed(analysed_to, max(state.last_chat_to, analysed_to - 30.0))
            state.last_chat_to = analysed_to
        if analysed_to is not None:
            state.horizon = analysed_to
        # A spoken phrase is only recognised once its batch of audio has been transcribed, up to two batch lengths after it was
        # said. Waiting that long before saving a moment lets the phrase join the loud moment it belongs to instead of arriving
        # after the clip was already saved. (If analysis is badly behind, the wait is cut short and the status says delayed.)
        state.pending.extend(events)
        before = min(limits.moment_before_seconds, limits.max_capture_seconds - 2)
        after = max(2, min(limits.moment_after_seconds, limits.max_capture_seconds - before))
        hold = (after + 2.0 * limits.phrase_window_seconds) if status.get("phrases", {}).get("state") in ("on", "delayed") else 0.0
        due = [e for e in state.pending if state.horizon >= e.time + hold or rec["media_end"] >= e.time + hold + limits.analysis_backlog_seconds]
        # once one moment is due, every pending trigger inside it is judged with it (so a phrase said just after a loud burst
        # joins that moment's capture instead of becoming a second one)
        ready = [e for e in state.pending if any(abs(e.time - d.time) <= before + after for d in due)]
        state.pending = [e for e in state.pending if e not in ready]
        for event in sorted(ready, key=lambda e: e.time):
            self.consider(rec, state, event, limits)
        lag = max(0.0, rec["media_end"] - (analysed_to if analysed_to is not None else self.analysed_end(rec, rec["analyzed_seq"])))
        delayed = lag > limits.analysis_backlog_seconds
        for kind in status:
            if delayed and status[kind]["state"] == "on":
                status[kind] = {"state": "delayed", "detail": f"analysis is {lag:.0f} s behind the recording; moments are still found, later than usual"}
        self.save_status(rec["id"], last_seq, status, lag, {**state.counts, "waiting": len(state.pending)})
        return len(pending)

    def analysed_end(self, rec: dict[str, Any], seq: int) -> float:
        with self.store.sessions() as db:
            row = db.scalar(select(LiveSegmentRecord).where(LiveSegmentRecord.recording_id == rec["id"], LiveSegmentRecord.seq == seq))
            return row.start_offset + row.duration if row else 0.0

    # -- transcription (heavy, bounded) --------------------------------------------------------------------------
    def transcribe_batch(self, rec: dict[str, Any], state: _State, phrases: list[str], limits: LiveLimits, status: dict[str, Any]) -> list[Event]:
        seconds = sum(len(b) for b in state.batch) / SAMPLE
        now = time.time()
        while state.spent and now - state.spent[0][0] > 3600:
            state.spent.popleft()
        used = sum(s for _, s in state.spent) / 60.0
        if used + seconds / 60.0 > limits.phrase_max_minutes_per_hour:
            status["phrases"] = {"state": "delayed", "detail": f"paused: {limits.phrase_max_minutes_per_hour} minutes of transcription per hour are used"}
            state.batch, state.batch_start = [], None            # skip this audio rather than fall ever further behind
            return []
        owner = f"{self.owner}:{rec['id'][:8]}"
        if self.heavy is not None and not self.heavy.acquire(owner, now=self.store.now(), lease_seconds=120):
            status["phrases"] = {"state": "delayed", "detail": "waiting for a render to finish before transcribing"}
            return []                                              # keep the batch; try again on the next pass
        try:
            words = self.transcriber.transcribe(np.concatenate(state.batch), state.batch_start or 0.0)
        finally:
            if self.heavy is not None:
                self.heavy.release(owner)
        state.spent.append((now, seconds))
        state.batch, state.batch_start = [], None
        return find_phrase(words, phrases)

    # -- from event to capture -----------------------------------------------------------------------------------
    def consider(self, rec: dict[str, Any], state: _State, event: Event, limits: LiveLimits) -> None:
        before = min(limits.moment_before_seconds, limits.max_capture_seconds - 2)
        after = max(2, min(limits.moment_after_seconds, limits.max_capture_seconds - before))
        start, end = max(0.0, event.time - before), event.time + after
        merged = self.store.merge_into_overlapping(rec["id"], start, end, event.reason)
        if merged:
            state.counts["merged"] += 1
            return
        if self.store.auto_gate(rec["id"], event.time, after, limits) is not None:
            state.counts["suppressed"] += 1
            return
        try:
            self.store.create_capture("system", rec["id"], int(round(before + after)), f"auto-{rec['id'][:8]}-{event.kind}-{int(event.time * 10)}", reason=event.reason,
                                      trigger_kind=event.kind, limits=limits, end_offset=end)
            state.counts["saved"] += 1
        except LiveConflict:
            state.counts["suppressed"] += 1
        except LiveError:
            log.exception("automatic capture refused")

    def save_status(self, recording_id: str, seq: int, status: dict[str, Any], lag: float, counts: dict[str, int]) -> None:
        self.store.save_analysis(recording_id, seq, {**status, "lag_seconds": round(lag, 1), "counts": dict(counts), "updated": self.store.now().isoformat()})
