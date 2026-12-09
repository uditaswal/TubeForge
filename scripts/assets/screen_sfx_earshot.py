#!/usr/bin/env python3
"""Screen the curated SFX takes with earshot's listening models (docs/assets-library.md). Run with earshot's own Python, not the project env:

    ~/.local/share/uv/tools/earshot/bin/python scripts/assets/screen_sfx_earshot.py

Needs the earshot ``listen`` extra and its models (``earshot doctor --fetch``). For every take in data/assets-library/curated-sfx.json it keeps the
description (top tags, AudioSet labels, loudness) in data/assets-library/sfx-screen.json and adds a take to data/assets-library/sfx-rejected.json when it
reads as distorted or clipped, is very loud, or sounds like something that does not belong in a tech explainer. This is a model's opinion, not a person
listening: the list is a first filter, and the operator's listening pass (listen_page.py) still decides.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "data/assets-library"
BANNED = ("squelch", "scream", "shouting", "laughing", "explosion", "gunshot", "siren", "crowd", "vomit", "cough", "burp", "fart", "moan")
LOUD_LUFS = -9.0
DISTORTED_Z = 2.5


def verdict(info: dict) -> list[str]:
    reasons = []
    for tag in info.get("tags", {}).get("production", []):
        if "distorted" in tag["term"] and tag["z"] >= DISTORTED_Z:
            reasons.append(f"distorted/clipped (z {tag['z']})")
    lufs = info.get("measurements", {}).get("lufs")
    if lufs is not None and lufs > LOUD_LUFS:
        reasons.append(f"very loud ({lufs} LUFS)")
    for tag in info.get("top_tags", [])[:2]:
        if tag["z"] >= 2.5 and any(word in tag["term"] for word in BANNED):
            reasons.append(f"reads as '{tag['term']}' (z {tag['z']})")
    for label in info.get("audioset", [])[:2]:
        if label["p"] >= 0.3 and any(word in label["label"].lower() for word in BANNED):
            reasons.append(f"AudioSet '{label['label']}' ({label['p']})")
    return reasons


def main() -> int:
    from earshot.describe import describe
    catalogue = json.loads((BASE / "curated-sfx.json").read_text(encoding="utf-8"))
    library = ROOT / catalogue.get("library", "data/assets-library/library")
    cache_path, rej_path = BASE / "sfx-screen.json", BASE / "sfx-rejected.json"
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.is_file() else {}
    rejected = set(json.loads(rej_path.read_text(encoding="utf-8"))) if rej_path.is_file() else set()
    fresh = 0
    for family, takes in catalogue["families"].items():
        for take in takes:
            rel = take["path"]
            if rel in cache:
                continue
            info = describe(str(library / rel), top=3)
            reasons = verdict(info)
            cache[rel] = {"family": family, "top": [t["term"] for t in info.get("top_tags", [])[:3]],
                          "audioset": [a["label"] for a in info.get("audioset", [])[:2]], "lufs": info.get("measurements", {}).get("lufs"), "reasons": reasons}
            if reasons:
                rejected.add(rel)
            fresh += 1
            print(f"{family:7s} {'REJECT' if reasons else 'ok    '} {rel.rsplit('/', 1)[-1][:42]:42s} {cache[rel]['top'][:2]} {reasons}", flush=True)
            cache_path.write_text(json.dumps(cache, indent=1, ensure_ascii=False), encoding="utf-8")
            rej_path.write_text(json.dumps(sorted(rejected), indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"screened {fresh} new takes; {len(rejected)} rejected in total")
    return 0 if fresh else 3  # 3 = nothing new, the catalogue is fully screened


if __name__ == "__main__":
    sys.exit(main())
