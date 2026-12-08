#!/usr/bin/env python3
"""Publishing package for any finished video (long-form, documentary, tech explainer): gathers the description, credits,
captions, chapters, research, storyboard, audio with and without music, a thumbnail and style notes into OUT, adds the
style-ledger row and merges an entry for scripts/attach_generation_files.py into --manifest. No AI call.

    PYTHONPATH=src .venv-benchmark/bin/python scripts/package_video.py --job 7f293f7c9186 --final data/artifacts/<job>/final.mp4 \
        --out data/docu/mahabharat-krishna-yug/package --slug mahabharat-krishna-yug --style style.json \
        --description data/docu/.../description.txt --captions data/docu/.../captions.ass --voice data/docu/.../voice.wav \
        --research docs/epics-history/hindi-mahabharat/research.md --storyboard-dir data/docu/.../images --thumbnail thumb.jpg \
        --manifest docs/generation-files/longform.json

--style is a JSON file with the style_notes() fields: title, template, recipe, traits[], palette, audio, avoid_next[], signature.
Captions may be .srt or .ass/.vtt (converted with ffmpeg). Chapters are read from a "Chapters" block in the description
when --chapters is not given. Guide: docs/generation-details.md
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tubeforge.reference import video_package as vp  # noqa: E402

STAMP = re.compile(r"^\s*(\d{1,2}:)?\d{1,2}:\d{2}\s+\S")


def chapters_from(description: str) -> str:
    return "\n".join(line.strip() for line in description.splitlines() if STAMP.match(line)) + "\n"


def credits_from(description: str) -> str:
    keep = [line for line in description.splitlines() if re.search(r"(?i)music:|licen[cs]e|credit|pixabay|creative commons|AI voice|AI-generated|cc0|cc by|simple icons|wikimedia|free download|promoted by|audio library", line)]
    return "\n".join(keep).strip() + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--job", required=True)
    ap.add_argument("--final", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--slug", required=True)
    ap.add_argument("--style", type=Path, required=True)
    ap.add_argument("--description", type=Path, required=True)
    ap.add_argument("--credits", type=Path)
    ap.add_argument("--captions", type=Path)
    ap.add_argument("--chapters", type=Path)
    ap.add_argument("--transcript", type=Path, help="the script or a timed transcript")
    ap.add_argument("--research", type=Path, nargs="*", default=[])
    ap.add_argument("--voice", type=Path, help="narration without music")
    ap.add_argument("--storyboard-dir", type=Path, help="folder of generated stills for the AI storyboard sheet")
    ap.add_argument("--storyboard", type=Path, help="a ready storyboard image")
    ap.add_argument("--thumbnail", type=Path)
    ap.add_argument("--manifest", type=Path)
    a = ap.parse_args(argv)

    out: Path = a.out
    out.mkdir(parents=True, exist_ok=True)
    description = a.description.read_text(encoding="utf-8")
    files: dict[str, Path] = {"description": a.description}
    credits = out / "credits.txt"
    if a.credits:
        shutil.copyfile(a.credits, credits)
    else:
        credits.write_text(credits_from(description), encoding="utf-8")
    files["credits"] = credits
    if a.captions:
        if a.captions.suffix.lower() == ".srt":
            files["captions"] = a.captions
        else:
            srt = out / "captions.srt"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(a.captions), str(srt)], check=True, timeout=120)
            files["captions"] = srt
    chapters = a.chapters
    if chapters is None and chapters_from(description).strip():
        chapters = out / "chapters.txt"
        chapters.write_text(chapters_from(description), encoding="utf-8")
    if chapters:
        files["chapters"] = chapters
    if a.transcript:
        files["transcript"] = a.transcript
    if a.research:
        research = out / "research.md"
        research.write_text("\n\n---\n\n".join(p.read_text(encoding="utf-8") for p in a.research), encoding="utf-8")
        files["research"] = research
    if a.storyboard:
        files["storyboard_ai"] = a.storyboard
    elif a.storyboard_dir:
        stills = sorted(p for p in a.storyboard_dir.iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"))
        files["storyboard_ai"] = vp.images_grid(stills[:48], out / "storyboard_ai.jpg", cols=8, width=240)
    files["audio_mix"] = vp.extract_audio(a.final, out / "audio_mix.mp3")
    if a.voice:
        files["audio_voice"] = a.voice
    if a.thumbnail:
        files["thumbnail"] = a.thumbnail
    style = json.loads(a.style.read_text(encoding="utf-8"))
    frames = vp.LEDGER_DATA / a.slug / "frames.jpg"
    vp.frames_strip(a.final, frames)
    notes = out / "style_notes.md"
    notes.write_text(vp.style_notes(style["title"], template=style["template"], recipe=style["recipe"], traits=style["traits"],
                                    palette=style["palette"], audio=style["audio"], avoid_next=style["avoid_next"], frames=str(frames)),
                     encoding="utf-8")
    files["style_notes"], files["style_frames"] = notes, frames
    vp.add_to_ledger(vp.ledger_row(a.slug, style["title"], style["template"], style["signature"], str(frames)), a.slug)
    print(f"package -> {out}")
    if a.manifest:
        data = json.loads(a.manifest.read_text(encoding="utf-8")) if a.manifest.is_file() else {"jobs": []}
        data["jobs"] = [j for j in data["jobs"] if j["job_id"] != a.job] + [{"job_id": a.job, "files": {k: str(v) for k, v in files.items()}}]
        a.manifest.parent.mkdir(parents=True, exist_ok=True)
        a.manifest.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"manifest -> {a.manifest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
