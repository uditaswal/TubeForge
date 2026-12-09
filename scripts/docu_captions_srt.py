#!/usr/bin/env python3
"""Write a documentary's spoken SRT. Supply --model-dir for offline Whisper."""
from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import textwrap
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import accumulate
from pathlib import Path

LINE_WIDTH = 42
MIN_MS = 1_000
MAX_MS = 6_000


@dataclass(frozen=True)
class Cue:
    start: int
    end: int
    lines: tuple[str, ...]


def wrap(text: str) -> tuple[str, ...]:
    return tuple(textwrap.wrap(text, LINE_WIDTH, break_long_words=False, break_on_hyphens=False))


def ass_ms(timestamp: str) -> int:
    hours, minutes, seconds = timestamp.split(":")
    seconds, centiseconds = seconds.split(".")
    return ((int(hours) * 60 + int(minutes)) * 60 + int(seconds)) * 1000 + int(centiseconds) * 10


def read_ass(text: str) -> list[Cue]:
    """Read the docu renderer's Caption events, without chapter cards or artwork."""
    cues = []
    for line in text.splitlines():
        if line.startswith("Dialogue:"):
            _, start, end, style, _, _, _, _, _, caption = line.split(",", 9)
            if style.strip() == "Caption":
                plain = re.sub(r"\{\\[^}]*\}", "", caption).replace(r"\N", "\n").replace(r"\n", "\n").replace(r"\h", " ")
                lines = tuple(wrapped for row in plain.splitlines() for wrapped in wrap(row))
                if len(lines) > 2:
                    lines = wrap(" ".join(plain.split()))
                cues.append(Cue(ass_ms(start), ass_ms(end), lines))
    return sorted(cues, key=lambda cue: cue.start)


def validate(cues: list[Cue], duration_ms: int) -> None:
    if not cues:
        raise ValueError("No spoken captions")
    previous_end = 0
    for number, cue in enumerate(cues, 1):
        if not previous_end <= cue.start < cue.end <= duration_ms:
            raise ValueError(f"Cue {number} overlaps, is out of order, or exceeds the video")
        if not MIN_MS <= cue.end - cue.start <= MAX_MS:
            raise ValueError(f"Cue {number} must last 1–6 seconds")
        if not 1 <= len(cue.lines) <= 2 or any(not 1 <= len(line) <= LINE_WIDTH for line in cue.lines):
            raise ValueError(f"Cue {number} exceeds the line limits")
        previous_end = cue.end


def clock(ms: int) -> str:
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def srt_document(cues: list[Cue], duration_ms: int) -> str:
    validate(cues, duration_ms)
    return "\n".join(
        f"{index}\n{clock(cue.start)} --> {clock(cue.end)}\n" + "\n".join(cue.lines) + "\n"
        for index, cue in enumerate(cues, 1)
    )


def scene_cues(text: str, start: int, end: int, aligned=()) -> list[Cue]:
    """Fit cue breaks around measured words or character-proportional word times."""
    words = text.split()
    if not words or any(len(word) > LINE_WIDTH for word in words):
        raise ValueError("Scene text needs words that fit the caption line width")
    weights = list(accumulate(map(len, words), initial=0))
    boundaries = [start + round((end - start) * weight / weights[-1]) for weight in weights]
    timings = [(a, b) for a, b in zip(boundaries, boundaries[1:])]
    if aligned:
        timings = [(max(start, round(word.start * 1000)), min(end, round(word.end * 1000))) for word in aligned]

    # Prefer a readable two-line block and leave room to split slowly spoken text.
    ranges = []
    first = 0
    for index, word in enumerate(words):
        if index > first and (
            len(wrap(" ".join(words[first:index + 1]))) > 2
            or timings[index][1] - timings[first][0] > MAX_MS
            or words[index - 1].endswith(("।", "?", "!", "॥"))
            and timings[index - 1][1] - timings[first][0] >= 1800
        ):
            ranges.append((first, index))
            first = index
    ranges.append((first, len(words)))

    # Merge short neighbouring blocks when the constraints or scene window require it.
    merged = []
    for first, last in ranges:
        if merged:
            previous_first, previous_last = merged[-1]
            duration = timings[last - 1][1] - timings[previous_first][0]
            short = min(timings[previous_last - 1][1] - timings[previous_first][0],
                        timings[last - 1][1] - timings[first][0]) < MIN_MS
            if short and duration <= MAX_MS and len(wrap(" ".join(words[previous_first:last]))) <= 2:
                merged[-1] = (previous_first, last)
                continue
        merged.append((first, last))
    if end - start < MIN_MS * len(merged):
        raise ValueError("Scene window is too short for its caption blocks")

    cues = []
    cursor = start
    for index, (first, last) in enumerate(merged):
        latest = end - MIN_MS * (len(merged) - index)
        begin = min(max(cursor, timings[first][0]), latest)
        next_start = timings[merged[index + 1][0]][0] if index + 1 < len(merged) else end
        stop = max(begin + MIN_MS, min(timings[last - 1][1], next_start, begin + MAX_MS, latest + MIN_MS))
        cues.append(Cue(begin, stop, wrap(" ".join(words[first:last]))))
        cursor = stop
    return cues


def video_duration_ms(path: Path) -> int:
    output = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=duration",
        "-of", "default=nw=1:nk=1", str(path),
    ], text=True, timeout=30)
    return math.floor(float(output) * 1000)


def from_narration(directory: Path, duration_ms: int, model_dir: Path | None, budget: float):
    from tubeforge.docu.schema import GAP_SECONDS
    from tubeforge.docu.timeline import TAIL_S
    from tubeforge.media.word_timing import LineSpan, WhisperLineAligner, align_lines

    plan = json.loads((directory / "plan.json").read_text(encoding="utf-8"))
    timeline = json.loads((directory / "timeline.json").read_text(encoding="utf-8"))
    starts = timeline["scene_starts"]
    scenes = sorted((scene for chapter in plan["chapters"] for scene in chapter["scenes"]),
                    key=lambda scene: starts[scene["id"]])
    spans = []
    for index, scene in enumerate(scenes):
        end = (starts[scenes[index + 1]["id"]] - GAP_SECONDS if index + 1 < len(scenes)
               else timeline["duration"] - TAIL_S)
        spans.append(LineSpan(scene["narration"], starts[scene["id"]], min(duration_ms / 1000, end), index))

    measured = defaultdict(list)
    fallback = Counter()
    elapsed = 0.0
    if model_dir is not None:
        try:
            model = model_dir.resolve()
            if not all((model / name).is_file() for name in ("model.bin", "tokenizer.json", "config.json")):
                raise ValueError("incomplete offline Whisper snapshot")
            aligner = WhisperLineAligner(str(model), language=plan.get("language", "hi"))
        except (ImportError, OSError, RuntimeError, ValueError) as error:
            fallback[f"aligner unavailable ({error})"] = len(spans)
        else:
            result = align_lines(directory / "voice.wav", spans, aligner=aligner, budget_seconds=budget)
            elapsed = result.seconds
            fallback.update(reason.partition(": ")[2].split(":")[0] for reason in result.fallback_reasons)
            for word in result.words:
                if word.source == "whisper":
                    measured[word.scene].append(word)
    else:
        fallback["no offline model requested"] = len(spans)

    cues = []
    for span in spans:
        words = measured.get(span.scene)
        if words and any(word.end <= word.start for word in words):
            fallback["zero-length aligned word after clipping"] += 1
            del measured[span.scene]
            words = None
        cues.extend(scene_cues(span.text, round(span.start * 1000), math.floor(span.end * 1000), words))
    note = f"Offline Whisper forced alignment for {len(measured)}/{len(spans)} scenes"
    if fallback:
        reasons = ", ".join(f"{reason}: {count}" for reason, count in fallback.items())
        note += f". Character-proportional timing estimated within scene narration windows for the remainder ({reasons})"
    return cues, f"{note}. Alignment stage: {elapsed:.2f} s."


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--model-dir", type=Path, help="Local multilingual faster-whisper snapshot")
    parser.add_argument("--alignment-budget", type=float, default=120, help="Seconds to spend aligning scenes")
    args = parser.parse_args()
    directory = args.directory
    duration_ms = video_duration_ms(directory / "final.mp4")
    ass = directory / "captions.ass"
    cues = read_ass(ass.read_text(encoding="utf-8-sig")) if ass.is_file() else []
    if cues:
        document = srt_document(cues, duration_ms)
        print("Converted spoken ASS captions with original text and timestamps.")
    else:
        if ass.is_file():
            print("ASS has no spoken Caption events.")
        cues, note = from_narration(directory, duration_ms, args.model_dir, args.alignment_budget)
        document = srt_document(cues, duration_ms)
        print(note)
    (directory / "captions.srt").write_text(document, encoding="utf-8")
    print(f"{len(cues)} cues; last end {clock(cues[-1].end)}; video {clock(duration_ms)}")


if __name__ == "__main__":
    main()
