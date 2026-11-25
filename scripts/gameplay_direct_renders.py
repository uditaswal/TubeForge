#!/usr/bin/env python
"""Detect on a source with the real detector, then render the gameplay composition for a few seconds (no worker, no captions).
    gameplay_direct_renders.py <source.mp4> <out-dir> [seconds]
Writes <name>.json (the detection) and <name>.mp4 (the composition; no camera when none was proposed)."""
import json, subprocess, sys
from pathlib import Path
repo = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(repo / "src"))
from tubeforge.clips.media.gameplay_camera import detect_camera_in_file
from tubeforge.clips.media.gameplay_layout import build_gameplay_layout
src, out = Path(sys.argv[1]), Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
seconds = float(sys.argv[3]) if len(sys.argv) > 3 else 12
result = detect_camera_in_file(src, [(2.0, 38.0)])
(out / f"{src.stem}.json").write_text(json.dumps(result, indent=1))
size = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(src)], capture_output=True, text=True, check=True).stdout.strip().split(",")
spec = {"camera": result["camera"], "hide_camera_in_gameplay": True} if result["camera"] else {"hide_camera_in_gameplay": True}
layout = build_gameplay_layout(int(size[0]), int(size[1]), spec)
subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "4", "-t", str(seconds), "-i", str(src), "-filter_complex", layout["video_filter"], "-map", "[vout]", "-map", "0:a?", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(out / f"{src.stem}.mp4")], check=True)
print(src.stem, result["outcome"], result["camera"], "->", layout["plan"]["game_view_out"], "caption_y", layout["caption_y"])
