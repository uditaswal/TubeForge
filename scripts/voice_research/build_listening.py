"""Build the local blind Shantanu audition from rendered line WAVs."""
from __future__ import annotations

import argparse
import html
import json
import shutil
import subprocess
from pathlib import Path

LAB = Path(__file__).resolve().parents[2] / "voice-lab"
SOURCE = LAB.parent.parent / "Youtube_Video_Producer"
ORIGINAL = SOURCE / "data/proofs/shantanu_v2/shantanu_ganga_v3.mp4"
REFERENCE = SOURCE / "data/reference-reels/Dd_b2hahISJ/stems/htdemucs/Dd_b2hahISJ/vocals.wav"
LINE_NUMBERS = (1, 3, 6)
LOUDNESS = "loudnorm=I=-16:TP=-2:LRA=11"
STYLE = """
:root { color-scheme:dark; font: 1rem/1.5 system-ui,sans-serif; background:#121824; color:#edf0f5; }
body { margin:0; }
main { max-width:44rem; margin:auto; padding:clamp(1rem,5vw,3rem); }
h1 { font-size:clamp(1.85rem,5vw,3rem); line-height:1.1; margin:0 0 1rem; }
h2 { font-size:1.05rem; margin:0 0 .55rem; }
p { color:#c1cad8; }
audio, video { display:block; width:100%; }
video { max-height:70vh; background:#080c12; }
section { padding:1rem 0; border-top:1px solid #3b475c; }
a { color:#9fc8ff; }
:focus-visible { outline:3px solid #9fc8ff; outline-offset:4px; }
"""


def ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", *args], check=True)


def player(title: str, src: str, *, video: bool = False) -> str:
    tag = "video" if video else "audio"
    name = html.escape(title)
    return (
        f'<section><h2>{name}</h2><{tag} controls preload="none" '
        f'aria-label="{name}" src="{html.escape(src, quote=True)}"></{tag}></section>'
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", type=Path)
    parser.add_argument("candidates", nargs="+")
    args = parser.parse_args()
    if not 3 <= len(set(args.candidates)) == len(args.candidates) <= 5:
        parser.error("provide three to five distinct candidates")

    clips = LAB / "clips"
    clips.mkdir(exist_ok=True)
    key = dict(zip("ABCDE", args.candidates))
    players = []
    for label, candidate in key.items():
        folder = LAB / "candidates" / candidate
        inputs = [folder / f"{number:02}.wav" for number in LINE_NUMBERS]
        input_flags = [flag for path in inputs for flag in ("-i", str(path))]
        stages = [
            f"[{index}:a]aresample=24000,aformat=channel_layouts=mono,"
            f"apad=pad_dur=0.45[line{index}]"
            for index in range(len(inputs))
        ]
        joined = "".join(f"[line{index}]" for index in range(len(inputs)))
        stages.append(f"{joined}concat=n={len(inputs)}:v=0:a=1,{LOUDNESS},apad=whole_dur=20[out]")
        target = clips / f"{label}.mp3"
        ffmpeg(*input_flags, "-filter_complex", ";".join(stages), "-map", "[out]",
               "-ac", "1", "-ar", "24000", "-c:a", "libmp3lame", "-b:a", "96k", str(target))
        players.append(player(f"Voice {label}", f"clips/{target.name}"))

    ffmpeg("-i", str(REFERENCE), "-vn", "-af", f"atrim=duration=10,afade=t=out:st=9.85:d=0.15,{LOUDNESS}", "-ac", "1",
           "-ar", "24000", "-c:a", "libmp3lame", "-b:a", "96k", str(clips / "reference.mp3"))
    reference = player("Human reference · Rani Abbakka", "clips/reference.mp3")
    video = ""
    if args.video:
        target = LAB / "shantanu-voice-audition.mp4"
        if args.video.resolve() != target:
            shutil.copyfile(args.video, target)
        original = LAB / "shantanu-original-v3.mp4"
        if not original.exists():
            original.symlink_to(ORIGINAL)
        video = player("Shantanu · original v3", original.name, video=True)
        video += player("Shantanu · v4 voice audition", target.name, video=True)
    (LAB / "blind-key.json").write_text(json.dumps(key, indent=2) + "\n")
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Shantanu voice listening test</title><style>{STYLE}</style></head>
<body><main><h1>Shantanu voice listening test</h1>
<p>Each voice reads lines 1, 3 and 6. Listen for clear consonants, natural emphasis and pauses.</p>
{''.join(players)}{reference}
<p><a href="blind-key.json">Reveal the voice key</a> after choosing a favorite.</p>
{video}
</main><script>
document.addEventListener('play', event => {{
  if (!(event.target instanceof HTMLMediaElement)) return;
  document.querySelectorAll('audio, video').forEach(player => {{
    if (player !== event.target) player.pause();
  }});
}}, true);
</script></body></html>
"""
    (LAB / "index.html").write_text(page)


if __name__ == "__main__":
    main()
