"""Publishing package for a finished series episode: Hinglish description, credits, SRT captions, research notes,
AI storyboard (the Codex stills), audio with and without music, style notes + frames for the style ledger.

    PYTHONPATH=src .venv-benchmark/bin/python -m scripts.series.package_episode data/series/mahabharata/ep07 --job cdb00d1f412f \
        --final data/artifacts/<job>/final.mp4 --manifest docs/generation-files/mahabharata.json

Writes epNN/package/*, adds a row to docs/style-ledger.md and merges an entry into --manifest for
scripts/attach_generation_files.py. No AI call: everything comes from episode.json, the timeline and the credits file.
Run by finish_episode.py for new episodes (the job id is added when the episode is imported).
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from tubeforge.reference import video_package as vp

GUTENBERG = "https://www.gutenberg.org/ebooks/15474"
NAMES = ["Shantanu", "Ganga", "Devavrat", "Devvrat", "Bhishm", "Satyavati", "Amba", "Ambika", "Ambalika", "Vichitravirya", "Chitrangada",
         "Parashuram", "Kashi", "Vasu", "Hastinapur", "Kuru"]


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("|", " ")).strip()


def sentences(captions: list[list[str]]) -> list[str]:
    return [clean(" ".join(pair)) for pair in captions]


def describe(spec: dict, credits: str, number: int) -> str:
    said = sentences(spec["captions"])
    roman = spec.get("thumbnail", {}).get("headline_roman") or ""
    hook, middle, cliff = said[0], said[1:-1], said[-1]
    found = [n for n in NAMES if any(n.lower() in s.lower() for s in said)]
    tags = ["#Mahabharat", "#MahabharatKatha", f"#MahabharatPart{number}"] + [f"#{'Bhishma' if n == 'Bhishm' else n}" for n in found[:4]] + ["#HinduMythology", "#Shorts"]
    parts = [
        hook,
        "",
        f"Mahabharat Katha, Bhaag {number}: {spec['title']}" + (f" ({roman})" if roman else ""),
        "",
        "Is bhaag mein: " + " ".join(middle[:3]) + (" …" if len(middle) > 3 else ""),
        "",
        cliff,
        "",
        "Poori series shuru se dekhein: Mahabharat Katha playlist. Agla bhaag jald.",
        "",
        "Kahani ka aadhaar (source):",
        f"- {spec.get('source', 'K. M. Ganguli translation of the Mahabharata')}",
        f"- Public-domain text: {GUTENBERG}",
        "",
        "Credits:",
        credits.strip(),
        "Narration: Google Cloud Text-to-Speech (Chirp 3 HD, AI voice).",
        "Pictures: AI-generated illustrations, made for this channel.",
        "",
        "Is video mein AI se bani awaaz aur chitra hain; kahani mool granth par aadharit hai.",
        "",
        " ".join(tags),
    ]
    return "\n".join(parts).strip() + "\n"


def research(spec: dict, number: int) -> str:
    lines = [f"# Research: Mahabharat Katha part {number}", "", f"Title: {spec['title']}", "", "## Source read before writing",
             f"- {spec.get('source')}", f"- Text: {GUTENBERG} (K. M. Ganguli, public domain)",
             "- Method (docs/series-production.md): read the cited sections first; every narrated line must be in them; hooks reviewed in docs/series-hook-review.md.",
             "", "## Narrated lines (Hindi) and the Roman captions", ""]
    for hindi, pair in zip(spec["lines"], spec["captions"]):
        lines += [f"- {hindi}", f"  - {clean(' '.join(pair))}"]
    lines += ["", "## Picture prompts (Codex stills)", ""] + [f"- {s['id']}: {s['prompt']}" for s in spec.get("stills", [])]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("episode", type=Path, help="data/series/<series>/epNN")
    ap.add_argument("--job", help="Generations job id (or prefix) the package belongs to")
    ap.add_argument("--final", type=Path, help="the final video exactly as imported (default: EP/final.mp4)")
    ap.add_argument("--manifest", type=Path, help="attach manifest to create or update")
    a = ap.parse_args(argv)

    ep: Path = a.episode
    spec = json.loads((ep / "episode.json").read_text(encoding="utf-8"))
    number = int(spec["episode"])
    music2 = ep.with_name(ep.name + "_music2")
    credits_file = music2 / "credits.txt"
    credits = credits_file.read_text(encoding="utf-8") if credits_file.is_file() else ""
    final = a.final or ep / "final.mp4"
    out = ep / "package"
    out.mkdir(exist_ok=True)

    (out / "description.txt").write_text(describe(spec, credits, number), encoding="utf-8")
    (out / "credits.txt").write_text((credits.strip() + "\n\nNarration: Google Cloud Text-to-Speech (Chirp 3 HD).\n"
                                      "Pictures: AI-generated (Codex) illustrations.\nStory source: " + spec.get("source", "") + "\n"), encoding="utf-8")
    timeline = json.loads((ep / "work" / "timeline.json").read_text(encoding="utf-8"))
    (out / "captions.srt").write_text(vp.srt([(c["start"], c["end"], c["text"]) for c in timeline["captions"]]), encoding="utf-8")
    (out / "research.md").write_text(research(spec, number), encoding="utf-8")
    stills = sorted((ep / "stills").glob("s*.png"), key=lambda p: int(re.sub(r"\D", "", p.stem) or 0))
    vp.images_grid(stills, out / "storyboard_ai.jpg", cols=4, width=300)
    vp.extract_audio(final, out / "audio_mix.mp3")
    voice = ep / "work" / "voice.wav"
    slug = f"{spec.get('series', 'series')}-ep{number:02d}"
    frames = vp.LEDGER_DATA / slug / "frames.jpg"
    vp.frames_strip(final, frames)
    music = json.loads((music2 / "music_plan.json").read_text(encoding="utf-8")).get("summary", "") if (music2 / "music_plan.json").is_file() else ""
    notes = vp.style_notes(
        f"Mahabharat Katha part {number}: {spec['title']}", template="Series Shorts (scripts/series), 9:16 vertical",
        recipe="docs/series-production.md; episode.json -> Chirp voice -> Codex stills -> depth parallax -> Roman Hinglish captions -> music2 plan",
        traits=["One painted still per narrated line, slow depth-parallax push", "Two-line Roman Hinglish captions, bottom third",
                "Cold open on the stake (line 1), cliffhanger last line, 'Next part' promise",
                "Cues: " + ", ".join(f"{c['kind']} on line {c['line'] + 1}" for c in spec.get("cues", [])),
                "Thumbnail: Devanagari headline + Roman line over one still"],
        palette="Painted Indian epic stills (Codex), warm dawn/river light", audio=f"Hindi Chirp 3 HD ({spec.get('voice')}); {music}",
        avoid_next=["Same still-per-line parallax for every part reads as a template: vary with a map, a family-tree card or a split-screen in some parts",
                    "Rotate the music bed; avoid the same three Kevin MacLeod tracks in consecutive parts",
                    "Change caption position/style per arc (e.g. Bhishma arc vs. Amba arc)"],
        frames=str(frames))
    (out / "style_notes.md").write_text(notes, encoding="utf-8")
    vp.add_to_ledger(vp.ledger_row(slug, f"Mahabharat Katha {number}", "Series Shorts 9:16", "painted stills + parallax, Roman captions, MacLeod bed",
                                   str(frames)), slug)
    files = {"description": out / "description.txt", "credits": out / "credits.txt", "captions": out / "captions.srt",
             "research": out / "research.md", "storyboard_ai": out / "storyboard_ai.jpg", "audio_mix": out / "audio_mix.mp3",
             "style_notes": out / "style_notes.md", "style_frames": frames}
    for thumb in ("thumb_1080x1920.jpg", "thumb_1280x720.jpg"):
        if (ep / thumb).is_file():
            files["thumbnail"] = ep / thumb
            break
    if voice.is_file():
        files["audio_voice"] = voice
    print(f"package -> {out}")
    if a.manifest and a.job:
        data = json.loads(a.manifest.read_text(encoding="utf-8")) if a.manifest.is_file() else {"jobs": []}
        data["jobs"] = [j for j in data["jobs"] if j["job_id"] != a.job] + [{"job_id": a.job, "files": {k: str(v) for k, v in files.items()}}]
        a.manifest.parent.mkdir(parents=True, exist_ok=True)
        a.manifest.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"manifest -> {a.manifest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
