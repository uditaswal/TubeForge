"""Ground truth for the controlled stream (see ``controlled_stream_args``): read a saved clip's own frames and audio.

Video: a flash frame every 5 s of stream time and a bar sweeping once per 10 s. Audio: a 880 Hz beep at each flash. So a
clip's flash times, its first frame's bar position and the beep times together say which part of the stream it holds and
whether picture and sound are still in sync.
"""
from __future__ import annotations

import subprocess
import csv
import shutil
from types import SimpleNamespace
from pathlib import Path

import numpy as np

W, H, RATE, SAMPLE = 320, 180, 25, 16000


class RecordedSegments:
    """Real FFmpeg packets with an explicit producer barrier, independent of host speed.

    Only the recorder's process clock is controlled. Segment collection, fencing,
    pruning, analysis and capture assembly use their ordinary implementation.
    Other tests exercise the real-time recorder process and its crash behaviour.
    """

    def __init__(self, root, monkeypatch, *, seconds, bursts=None, tones=None):
        from tubeforge.live_clips import recorder
        from tubeforge.live_clips.media import record_command, read_segment_list
        from tubeforge.live_clips.sources import StreamHandle, controlled_stream_args
        self.root = root / "producer"
        self.root.mkdir()
        inputs, codecs = controlled_stream_args(seconds=seconds, bursts=bursts, tones=tones)
        handle = StreamHandle(tuple(x for x in inputs if x != "-re"), codecs,
                              ("-map", "0:v:0", "-map", "1:a:0"))
        subprocess.run(record_command("ffmpeg", handle, self.root, segment_seconds=2, start_number=0, run=1),
                       capture_output=True, check=True, timeout=120)
        self.rows = read_segment_list(self.root / "list-001.csv")
        assert self.rows and self.rows[-1][2] >= seconds
        self.runs = []
        # Do not patch the shared subprocess module: assembly must run real FFmpeg.
        monkeypatch.setattr(recorder, "subprocess", SimpleNamespace(
            Popen=self.start, PIPE=subprocess.PIPE, DEVNULL=subprocess.DEVNULL,
            TimeoutExpired=subprocess.TimeoutExpired))

    def start(self, command, **kwargs):
        listing = Path(command[command.index("-segment_list") + 1])
        base = int(command[command.index("-segment_start_number") + 1])
        run = _SegmentRun(self, listing, base)
        self.runs.append(run)
        return run


class _SegmentRun:
    def __init__(self, source, listing, base):
        self.source, self.listing, self.base = source, listing, base
        self.count, self.returncode = 0, None
        self.stdin = None

    def publish(self, count):
        assert self.count <= count <= len(self.source.rows)
        for index in range(self.count, count):
            name = self.source.rows[index][0]
            shutil.copyfile(self.source.root / name, self.listing.parent / f"seg-{self.base + index:06d}.ts")
        self.count = count
        pending = self.listing.with_suffix(".part")
        with pending.open("w", newline="") as stream:
            csv.writer(stream).writerows((f"seg-{self.base + i:06d}.ts", a, b)
                                        for i, (_, a, b) in enumerate(self.source.rows[:count]))
        pending.replace(self.listing)

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        self.returncode = 0
        return 0

    def terminate(self):
        self.returncode = 0

    kill = terminate


def _raw(args: list[str]) -> bytes:
    return subprocess.run(["ffmpeg", "-v", "error", "-nostdin", *args], capture_output=True, check=True, timeout=120).stdout


def video_frames(path: Path) -> np.ndarray:
    raw = _raw(["-i", str(path), "-an", "-vf", f"fps={RATE},scale={W}:{H},format=gray", "-f", "rawvideo", "-"])
    return np.frombuffer(raw, dtype=np.uint8).reshape(-1, H, W)


def audio_samples(path: Path) -> np.ndarray:
    raw = _raw(["-i", str(path), "-vn", "-ac", "1", "-ar", str(SAMPLE), "-f", "s16le", "-"])
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def flash_times(frames: np.ndarray) -> list[float]:
    """Clip times at which a flash begins."""
    bright = frames.mean(axis=(1, 2)) > 150
    return [i / RATE for i in range(len(bright)) if bright[i] and (i == 0 or not bright[i - 1])]


def beep_times(samples: np.ndarray) -> list[float]:
    window = SAMPLE // 50
    count = len(samples) // window
    energy = np.sqrt((samples[: count * window].reshape(count, window) ** 2).mean(axis=1))
    on = energy > 0.15
    return [i * window / SAMPLE for i in range(count) if on[i] and (i == 0 or not on[i - 1])]


def sweep_phase(frames: np.ndarray, index: int = 0) -> float | None:
    """Stream time modulo 10 s shown by the bar in a non-flash frame (None if that frame is a flash)."""
    frame = frames[index]
    if frame.mean() > 150:
        return None
    columns = frame.mean(axis=0)
    bright = np.where(columns > 100)[0]
    if bright.size == 0:
        return None
    return float(bright.mean() / W * 10.0)


def expected_flashes(start: float, duration: float) -> list[float]:
    """Where flashes must fall in a clip that holds stream time [start, start + duration)."""
    first = int(np.ceil(start / 5.0 - 1e-9))
    times = []
    t = first * 5.0
    while t < start + duration - 0.05:
        times.append(round(t - start, 3))
        t += 5.0
    return times


def describe(path: Path) -> dict:
    frames, samples = video_frames(path), audio_samples(path)
    return {"frames": len(frames), "duration": len(frames) / RATE, "audio_seconds": len(samples) / SAMPLE, "flashes": flash_times(frames),
            "beeps": beep_times(samples), "phase0": next((sweep_phase(frames, i) for i in range(min(6, len(frames))) if sweep_phase(frames, i) is not None), None)}
