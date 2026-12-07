#!/usr/bin/env python3
"""Turn an authored long-form folder (script.txt + images.json) into a validated documentary plan.json.

script.txt: `# chapter title` starts a chapter; each scene is a line `@ image_id [image_id ...]`, optional `> place|calc|list|stat A | B | C` card lines or `> fx id`, then one paragraph of narration.
images.json: title, topic, hook_question, voice, language, style, sources, images {id: [kind, prompt]}.
No model call, no spending. Prints the length estimate and every problem; exits 1 on any.

    PYTHONPATH=src .venv-benchmark/bin/python scripts/longform/build_plan.py config/longform/<name> --out data/docu/<name>
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))

from tubeforge.docu import schema  # noqa: E402

MOTIONS = ["zoom_in", "pan_right", "zoom_out", "pan_left", "zoom_in", "pan_up", "zoom_out", "pan_down"]


def parse_script(text: str) -> list[dict]:
    chapters: list[dict] = []
    pending: list[str] | None = None
    extras: dict = {"overlays": [], "fx": []}
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("# "):
            chapters.append({"title": line[2:].strip(), "scenes": []})
        elif line.startswith("@"):
            pending = line[1:].split()
            extras = {"overlays": [], "fx": []}
        elif line.startswith(">"):   # on-screen card: `> place|calc|list|stat A | B | C`, or `> fx name`
            kind, _, rest = line[1:].strip().partition(" ")
            if kind == "fx":
                extras["fx"].extend(rest.split())
            else:
                extras["overlays"].append({"kind": kind, "lines": [part.strip() for part in rest.split("|") if part.strip()]})
        else:
            if not chapters or pending is None:
                raise SystemExit(f"narration without a chapter and an @ image line: {line[:40]}")
            chapters[-1]["scenes"].append({"images": pending, "narration": line, **{k: v for k, v in extras.items() if v}})
            pending = None
    if pending is not None:
        raise SystemExit("an @ image line has no narration after it")
    return chapters


def build(folder: Path) -> schema.DocuPlan:
    spec = json.loads((folder / "images.json").read_text(encoding="utf-8"))
    chapters = parse_script((folder / "script.txt").read_text(encoding="utf-8"))
    for chapter in chapters:   # a scene holds at most 55 words: split long paragraphs at a sentence end, cards stay on the first part
        split: list[dict] = []
        for scene in chapter["scenes"]:
            while len(scene["narration"].split()) > 55:
                sentences = [p.strip() + "।" for p in scene["narration"].split("।") if p.strip()]
                total, running, cut, best = len(scene["narration"].split()), 0, 0, None
                for index, sentence in enumerate(sentences[:-1], 1):
                    running += len(sentence.split())
                    if running >= 12 and total - running >= 12 and (best is None or abs(running - total / 2) < best):
                        best, cut = abs(running - total / 2), index
                if cut == 0 or cut >= len(sentences):
                    raise SystemExit(f"cannot split a long scene: {scene['narration'][:40]}")
                images = scene["images"]
                rest_images = images[1:] if len(images) > 1 else images
                split.append({**scene, "narration": " ".join(sentences[:cut]), "images": images[:1] if len(images) > 1 else images})
                scene = {"images": rest_images, "narration": " ".join(sentences[cut:])}
            split.append(scene)
        chapter["scenes"] = split
    number = 0
    for chapter in chapters:
        for scene in chapter["scenes"]:
            number += 1
            scene["id"] = f"s{number:03d}"
            scene["motion"] = MOTIONS[(number - 1) % len(MOTIONS)]
    for chapter in chapters:   # a shot may not stay on screen over 12 s: lend a scene the pictures of its neighbours in the chapter
        pool = [ref for scene in chapter["scenes"] for ref in scene["images"]]
        for scene in chapter["scenes"]:
            seconds = len(scene["narration"].split()) / schema.WORDS_PER_SECOND
            for ref in pool:
                if len(scene["images"]) >= 4 or seconds / len(scene["images"]) <= schema.MAX_SHOT_SECONDS - 1:
                    break
                if ref not in scene["images"]:
                    scene["images"].append(ref)
    used = {ref for c in chapters for s in c["scenes"] for ref in s["images"]}
    data = {
        "topic": spec["topic"], "title": spec["title"], "hook_question": spec["hook_question"], "voice": spec["voice"],
        "language": spec["language"], "style": spec["style"], "sources": spec["sources"],
        "images": [{"id": key, "kind": kind, "prompt": prompt} for key, (kind, prompt) in spec["images"].items() if key in used],
        "chapters": chapters,
    }
    if spec.get("zoom") is not None:   # a smaller Ken Burns zoom keeps picture edges in frame
        data["zoom"] = spec["zoom"]
    unknown = used - set(spec["images"])
    if unknown:
        raise SystemExit(f"script uses images that images.json does not define: {sorted(unknown)}")
    unused = set(spec["images"]) - used
    if unused:
        print(f"note: images defined but not used (dropped): {sorted(unused)}")
    return schema.DocuPlan.model_validate(data)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    plan = build(args.folder)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "plan.json").write_text(plan.model_dump_json(indent=2), encoding="utf-8")
    chars = sum(len(s.narration) for s in plan.scenes)
    print(f"{len(plan.scenes)} scenes, {plan.words} words, {chars} characters to voice, {len(plan.images)} images, estimate {plan.estimated_seconds:.0f}s")
    problems = [p for p in schema.length_problems(plan, minimum=0, maximum=10 ** 6)]
    print(*(problems or ["plan ok"]), sep="\n  ")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
