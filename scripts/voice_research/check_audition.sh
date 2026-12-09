#!/usr/bin/env bash
set -euo pipefail
worktree="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
lab="$worktree/voice-lab"
review="$lab/review"
root="$(cd -- "$lab/../../Youtube_Video_Producer" && pwd)"
file="$lab/shantanu-voice-audition.mp4"
ffprobe -v error -show_format -show_streams -of json "$file" > "$review/probe.json"
ffmpeg -nostdin -v error -xerror -threads 2 -i "$file" -f null -
ffmpeg -nostdin -hide_banner -i "$file" -vn -af loudnorm=I=-14:TP=-2:LRA=11:print_format=json -f null - 2> "$review/encoded-loudness.txt"
ffmpeg -nostdin -v error -y -threads 2 -i "$file" -an \
    -vf 'fps=12/54.5,scale=180:320,tile=6x2' -frames:v 1 "$review/contact-sheet.png"
python3 - "$review/encoded-loudness.txt" <<'PYQA'
import json
import sys
from pathlib import Path

report = Path(sys.argv[1]).read_text()
stats, _ = json.JSONDecoder().raw_decode(report[report.rfind("{"):])
integrated, true_peak = float(stats["input_i"]), float(stats["input_tp"])
print(f"Encoded audition: {integrated:.2f} LUFS, {true_peak:.2f} dBTP")
if not -15.0 <= integrated <= -13.0 or true_peak > -1.5:
    raise SystemExit("Encoded audition falls outside -15 to -13 LUFS or exceeds -1.5 dBTP")
PYQA
# The content-package check is intentionally recorded as a standalone proof limitation.
python3 "$root/.agents/skills/om-video-quality/qa_check.py" "$lab" --json > "$review/job-qa.json"
