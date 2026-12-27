#!/usr/bin/env python3
"""Make a tech Short from a spec in one command (Chirp 3 HD voice, Codex accent art, Chromium scenes, mix/master/mux from the media spine).

    PYTHONPATH=src .venv-benchmark/bin/python scripts/tech_short/make_short.py config/tech-shorts/jwt-localstorage/spec.json OUT_DIR \\
        [--music-root data/music] [--stages audio art frames mux thumbs bundle] [--max-images 3] [--import-into REPO_ROOT]

Needs GOOGLE_TTS_API_KEY (export it from .env) and, for art, the signed-in codex CLI. Paid steps: the voice (per character, cached) and up to
--max-images Codex pictures (catalogued, so a re-run is free). Re-runs skip finished stages. Guide: docs/tech-short.md
    --stills   voice + art, then one still per scene and a contact sheet, and stop (cheap layout check before the long render)
    --import-into REPO_ROOT   track the bundle in that checkout's Generations (read-only entry; the database is backed up first)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from tubeforge.pipeline import tech_short as ts  # noqa: E402
from tubeforge.rendering.tech import frames  # noqa: E402

STAGES = ["audio", "art", "frames", "mux", "thumbs", "bundle"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("spec", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--music-root", type=Path, action="append", default=[], help="folder searched for the spec's music file (repeatable)")
    ap.add_argument("--stages", nargs="+", default=STAGES, choices=STAGES)
    ap.add_argument("--max-images", type=int, default=ts.MAX_IMAGES)
    ap.add_argument("--stills", action="store_true")
    ap.add_argument("--import-into", type=Path)
    a = ap.parse_args(argv)
    roots = a.music_root or [Path("data/music")]
    if a.stills:
        spec = ts.load_spec(a.spec)
        work = a.out.resolve()
        ts.run(a.spec, a.out, music_roots=roots, stages=("audio", "art"), max_images=a.max_images)
        page = frames.stage_page(spec.folder / spec.data["scenes"], work, "scenes.html")
        shots = frames.render_stills(page, json.loads((work / "timeline.json").read_text()), work / "stills")
        print(frames.contact_sheet(shots, work / "sheet.png"))
        return 0
    result = ts.run(a.spec, a.out, music_roots=roots, stages=tuple(a.stages), max_images=a.max_images)
    print(result)
    if result["qa"] == "PASS" and "bundle" in a.stages and (a.out / "manifest.json").is_file():
        print(ts.import_to_generations(a.out.resolve() / "manifest.json", (a.import_into or Path.cwd()).resolve()))
    elif a.import_into:
        print("not imported: a passing QA result and complete bundle are required")
    return 0 if result["qa"] in (None, "PASS") else 1


if __name__ == "__main__":
    sys.exit(main())
