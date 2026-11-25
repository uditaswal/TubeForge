#!/usr/bin/env python
"""Build CONTROLLED COMPOSITES for gameplay-layout checks. These are not creator footage.

Gameplay is generated (moving test pattern + static HUD boxes). The "webcam" is a crop of a real person from a
locally cached interview video (face footage and speech come from that source). Usage:
    make_gameplay_fixtures.py <real-face-video> <offset-seconds> <out-dir> [seconds]
"""
import subprocess, sys
from pathlib import Path

def run(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], check=True)

def main():
    only = set(sys.argv[5].split(",")) if len(sys.argv) > 5 else None
    face, offset, out = sys.argv[1], float(sys.argv[2]), Path(sys.argv[3])
    seconds = float(sys.argv[4]) if len(sys.argv) > 4 else 40
    out.mkdir(parents=True, exist_ok=True)
    W, H = 1920, 1080
    # Moving "game" with a static HUD (health bar, minimap box, scoreboard text) – persistent edges that are not a camera.
    game = (f"testsrc2=s={W}x{H}:r=30:d={seconds},eq=saturation=1.4,"
            f"drawbox=x=30:y={H-90}:w=420:h=36:color=red@0.9:t=fill,drawbox=x=30:y={H-90}:w=420:h=36:color=white:t=3,"
            f"drawbox=x=30:y=30:w=300:h=300:color=black@0.55:t=fill,drawbox=x=30:y=30:w=300:h=300:color=white:t=3")
    # presenter crop (left person of the interview) as the camera feed, 4:3
    feed = "crop=iw*0.36:ih*0.5:iw*0.17:ih*0.04"
    base = ["-f", "lavfi", "-i", game, "-ss", offset, "-t", seconds, "-i", face]
    def comp(name, overlay_xy, size=(480, 360), enable="1", scale_to=None, hud_face=False, camera=True):
        w, h = size
        parts = []
        if camera:
            parts.append(f"[1:v]{feed},scale={w}:{h},drawbox=x=0:y=0:w={w}:h={h}:color=white:t=4[cam]")
            parts.append(f"[0:v][cam]overlay={overlay_xy}:enable='{enable}'[v]")
        else:
            parts.append("[0:v]null[v]")
        graph = ";".join(parts)
        dest = out / f"{name}.mp4"
        run(*base, "-filter_complex", graph, "-map", "[v]", "-map", "1:a", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", dest)
        return dest
    want = lambda n: only is None or n in only
    if want("webcam_over_gameplay"): comp("webcam_over_gameplay", f"{W-480-40}:40")
    if want("small_camera_off_centre"): comp("small_camera_off_centre", "60:420", (320, 240))
    if want("camera_disappears"): comp("camera_disappears", f"{W-480-40}:40", enable=f"lt(t,{seconds/2})")
    if want("gameplay_no_webcam"): comp("gameplay_no_webcam", "0:0", camera=False)
    # misleading: scoreboard panel with a STILL portrait icon cut from the same feed; no live camera
    if want("hud_scoreboard_no_webcam"): run(*base, "-filter_complex",
        f"[1:v]{feed},select='eq(n,40)',scale=260:195,loop=loop=-1:size=1,setpts=N/FRAME_RATE/TB[still];"
        f"[0:v]drawbox=x={W-480-40}:y=40:w=480:h=260:color=black@0.7:t=fill,"
        f"drawtext=text='SCOREBOARD  TEAM A 12   TEAM B 9':x={W-470-40}:y=60:fontsize=26:fontcolor=white[b];"
        f"[b][still]overlay={W-300-40}:y=70:shortest=1[v]",
        "-map", "[v]", "-map", "1:a", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-t", seconds, out / "hud_scoreboard_no_webcam.mp4")
    if want("webcam_over_gameplay_720p"): run("-i", out / "webcam_over_gameplay.mp4", "-vf", "scale=1280:720", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "copy", out / "webcam_over_gameplay_720p.mp4")
    print("written", sorted(p.name for p in out.glob("*.mp4")))

main()
