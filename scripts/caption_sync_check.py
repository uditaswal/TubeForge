"""Compare scheduled caption edges with forced-aligned narration words (seconds on the WAV clock)."""
import argparse
import json
import math
from pathlib import Path

import soundfile as sf

from tubeforge.media import word_timing
from tubeforge.rendering.illustrated.renderer import phrase_timings


def check(wav, captions, model_dir=None):
    duration = sf.info(wav).duration
    if isinstance(captions, list):
        rows = [dict(text=item) if isinstance(item, str) else item for item in captions]
        if not rows:
            raise ValueError("empty caption list")
        spoken = " ".join(row.get("spoken", row["text"]).replace("|", " ") for row in rows)
        scenes = [{"id": 1, "start": 0, "end": duration}]
        lines = [word_timing.LineSpan(spoken, 0, duration, 1)]
        rows = [dict(row, scene=1) for row in rows]
    else:
        scenes, rows = captions["scenes"], captions["captions"]
        lines = [word_timing.LineSpan(row["text"], row["start"], row["end"], row["scene"])
                 for row in captions["voice_lines"]]
    scene_ids = {scene["id"] for scene in scenes}
    if not rows or len(scene_ids) != len(scenes) or any(row["scene"] not in scene_ids for row in rows):
        raise ValueError("captions need a matching scene")
    if any(not (0 <= line.start < line.end <= duration + 0.001) for line in lines):
        raise ValueError("voice line outside narration WAV")
    aligned = word_timing.align_local_lines(wav, lines, model_dir=model_dir)
    drifts = []
    print("caption_s\tword_s\tstart_delta_ms\tend_delta_ms\ttiming\tcaption\taligned_words")
    for scene in scenes:
        scene_id = scene["id"]
        items = [row for row in rows if row["scene"] == scene_id]
        cues = phrase_timings([row.get("spoken", row["text"]) for row in items], scene["start"], scene["end"],
                              [w for w in aligned.words if w.scene == scene_id], scene=scene_id - 1)
        for row, cue in zip(items, cues, strict=True):
            if ("start" in row) != ("end" in row):
                raise ValueError("give both caption edges or neither")
            a, b = row.get("start", cue.start), row.get("end", cue.end)
            if not (math.isfinite(a) and math.isfinite(b) and 0 <= a <= b):
                raise ValueError("invalid caption times")
            origin = "supplied" if "start" in row else "derived"
            if cue.timing_source == "aligned":
                first, last = cue.words[0].start, cue.words[-1].end
                da, db = (a - first) * 1000, (b - last) * 1000
                drifts.append(max(abs(da), abs(db)))
                comparison = f"{first:.3f}-{last:.3f}\t{da:+.0f}\t{db:+.0f}"
            else:
                comparison = "unavailable\tNA\tNA"
            words = " ".join(w.word for w in cue.words if w.source != "estimate")
            print(f"{a:.3f}-{b:.3f}\t{comparison}\t{origin}\t{row['text']}\t{words}")
    maximum = f"{max(drifts):.0f}" if drifts else "unavailable"
    print(f"max_drift_ms={maximum} measured_phrases={len(drifts)}/{len(rows)}")
    return 0 if len(drifts) == len(rows) else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wav", type=Path)
    parser.add_argument("captions", type=Path, help="Illustrated timeline.json or a JSON phrase list")
    parser.add_argument("--model", type=Path, help="Installed multilingual faster-whisper model directory")
    args = parser.parse_args()
    try:
        return check(args.wav, json.loads(args.captions.read_text()), args.model)
    except (ValueError, KeyError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    raise SystemExit(main())
