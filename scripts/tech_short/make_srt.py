#!/usr/bin/env python3
"""SRT for a tech Short: each narration line is split into short cues timed across that line's measured voice window (estimated within the line, exact at line edges).

    python scripts/tech_short/make_srt.py SPEC.json WORK_DIR   # writes WORK_DIR/captions.srt
"""
import json
import sys
from pathlib import Path


def stamp(t: float) -> str:
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def cues(lines, scenes, per=7):
    out = []
    for text, sc in zip(lines, scenes):
        words = text.split()
        chunks = [words[i:i + per] for i in range(0, len(words), per)]
        if len(chunks) > 1 and len(chunks[-1]) < 3:
            tail = chunks.pop()
            chunks[-1] = chunks[-1] + tail
        total = sum(len(" ".join(c)) for c in chunks) or 1
        a, span, pos = sc["voice_start"], sc["voice_end"] - sc["voice_start"], 0
        for c in chunks:
            n = len(" ".join(c))
            out.append((a + span * pos / total, a + span * (pos + n) / total, " ".join(c)))
            pos += n
    return out


def main(spec, work):
    lines = json.loads(Path(spec).read_text())["lines"]
    scenes = json.loads((Path(work) / "timeline.json").read_text())["scenes"]
    body = "\n".join(f"{i}\n{stamp(a)} --> {stamp(b)}\n{t}\n" for i, (a, b, t) in enumerate(cues(lines, scenes), 1))
    (Path(work) / "captions.srt").write_text(body, encoding="utf-8")
    print(len(body.split("\n\n")) - 1, "cues")


if __name__ == "__main__":
    main(*sys.argv[1:3])
